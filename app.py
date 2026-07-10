import base64
import hmac
import logging
import os
import re
import threading
import unicodedata
from collections import OrderedDict
from datetime import datetime, timedelta, time
from typing import Dict, List, Tuple, Optional, Any
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from flask import Flask, jsonify, request, render_template_string, Response
from icalendar import Calendar
import recurring_ical_events

# -----------------------------------------------------------------------------
# Konfiguration laden
# -----------------------------------------------------------------------------

CONFIG_PATH = os.getenv("CALDAV_CONFIG", "config.yaml")
APP_VERSION = "1.0.34"
SERVICE_NAME = "caldav_extended_service"
MAX_FWDAYS = 366
MAX_REQUESTED_ROOMS = 128
DEFAULT_MAX_ICS_BYTES = 5 * 1024 * 1024
MAX_PARSED_CACHE_ENTRIES = 16
DASHBOARD_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="96" fill="#69c350"/>
  <rect x="96" y="142" width="320" height="254" rx="22" fill="#ffffff"/>
  <rect x="126" y="198" width="260" height="24" rx="8" fill="#cfe9c2"/>
  <rect x="154" y="104" width="28" height="84" rx="8" fill="#17324d"/>
  <rect x="330" y="104" width="28" height="84" rx="8" fill="#17324d"/>
  <circle cx="166" cy="266" r="18" fill="#69c350"/>
  <circle cx="226" cy="266" r="18" fill="#69c350"/>
  <circle cx="286" cy="266" r="18" fill="#f2a900"/>
  <circle cx="166" cy="326" r="18" fill="#69c350"/>
  <circle cx="226" cy="326" r="18" fill="#69c350"/>
  <path d="M284 334h72" stroke="#69c350" stroke-width="22" stroke-linecap="round"/>
  <circle cx="356" cy="334" r="11" fill="#17324d"/>
</svg>"""


def load_config(path: str) -> Dict:
    if not os.path.exists(path):
        raise RuntimeError(f"Konfigurationsdatei fehlt: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on", "ja")


def split_values(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value or "")
    parts = text.replace("|", "\n").replace(",", "\n").splitlines()
    return [p.strip() for p in parts if p.strip()]


def int_values(value: Any, fallback: List[int]) -> List[int]:
    values = []
    for item in split_values(value):
        try:
            values.append(int(item))
        except (TypeError, ValueError):
            continue
    return values or fallback


def bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def bounded_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def normalize_match_fields(value: Any) -> List[str]:
    aliases = {
        "summary": "summary",
        "title": "summary",
        "titel": "summary",
        "location": "location",
        "ort": "location",
        "description": "description",
        "beschreibung": "description",
    }
    fields = []
    for item in split_values(value):
        key = str(item or "").strip().lower().replace("ß", "ss")
        key = unicodedata.normalize("NFKD", key)
        key = "".join(char for char in key if not unicodedata.combining(char))
        key = re.sub(r"[^a-z0-9]+", "", key)
        field = aliases.get(key)
        if field and field not in fields:
            fields.append(field)
    return fields or ["summary"]


CONFIG = load_config(CONFIG_PATH)

SERVICE_CONF = CONFIG.get("service", {})
CAL_CONF = CONFIG.get("calendar", {})
RAW_ROOMS = CONFIG.get("rooms", {})
RAW_GROUPS = CONFIG.get("groups", {})

USE_PREFIXES: bool = CONFIG.get("parsing", {}).get("use_prefixes", False)
try:
    LOCAL_TZ = ZoneInfo(str(SERVICE_CONF.get("timezone", "Europe/Berlin")))
except ZoneInfoNotFoundError:
    LOCAL_TZ = ZoneInfo("Europe/Berlin")
CACHE_TTL_SECONDS = bounded_int(
    SERVICE_CONF.get("cache_ttl_seconds", 60), 60, 5, 86400)
REQUEST_TIMEOUT_SECONDS = bounded_float(
    CAL_CONF.get("timeout_seconds", 30), 30.0, 1.0, 120.0)
DASHBOARD_FWDAYS = bounded_int(
    SERVICE_CONF.get("dashboard_fwdays", 7), 7, 0, MAX_FWDAYS)
DASHBOARD_OPTIONS = [
    bounded_int(value, 7, 0, MAX_FWDAYS)
    for value in int_values(
        SERVICE_CONF.get("dashboard_options", [7, 14, 30]), [7, 14, 30])
]
_refresh = bounded_int(
    SERVICE_CONF.get("dashboard_refresh_seconds", 60), 60, 0, 86400)
DASHBOARD_REFRESH_SECONDS = 0 if _refresh == 0 else max(10, _refresh)
LOXONE_DEFAULT_FWDAYS = bounded_int(
    SERVICE_CONF.get("loxone_default_fwdays", 30), 30, 0, MAX_FWDAYS)
MAX_ICS_BYTES = bounded_int(
    SERVICE_CONF.get("max_ics_bytes", DEFAULT_MAX_ICS_BYTES),
    DEFAULT_MAX_ICS_BYTES,
    64 * 1024,
    50 * 1024 * 1024,
)
API_USER = str(SERVICE_CONF.get("api_user", "") or "")
API_PASS = str(SERVICE_CONF.get("api_pass", "") or "")
AUTH_CONFIGURED = bool(API_USER and API_PASS)
ALLOW_UNAUTHENTICATED = (
    as_bool(SERVICE_CONF["allow_unauthenticated"])
    if "allow_unauthenticated" in SERVICE_CONF
    else True  # Kompatibilitaet fuer bestehende Configs vor 1.0.33
)
AUTH_REQUIRED = AUTH_CONFIGURED
MATCH_FIELDS = normalize_match_fields(CONFIG.get("parsing", {}).get("match_fields", ["summary"]))


def normalize_rooms(raw_rooms: Any) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    rooms: Dict[str, str] = {}
    aliases: Dict[str, List[str]] = {}
    if isinstance(raw_rooms, dict):
        for room_id, value in raw_rooms.items():
            rid = str(room_id).strip()
            if not rid:
                continue
            if isinstance(value, dict):
                rooms[rid] = str(value.get("name") or value.get("label") or rid).strip()
                aliases[rid] = split_values(value.get("aliases", []))
            else:
                rooms[rid] = str(value or rid).strip()
                aliases[rid] = []
    return rooms, aliases


def normalize_groups(raw_groups: Any) -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    if isinstance(raw_groups, dict):
        for group_name, values in raw_groups.items():
            name = str(group_name).strip()
            if name:
                groups[name] = split_values(values)
    return groups


def configured_calendars() -> List[Dict[str, Any]]:
    calendars = CONFIG.get("calendars")
    if isinstance(calendars, list) and calendars:
        result = []
        for idx, cal in enumerate(calendars):
            if not isinstance(cal, dict):
                continue
            merged = {
                "name": str(cal.get("name") or f"Kalender {idx + 1}"),
                "enabled": as_bool(cal.get("enabled", True)),
                "ics_url": str(cal.get("ics_url", "") or ""),
                "username": str(cal.get("username", "") or ""),
                "password": str(cal.get("password", "") or ""),
                "timeout_seconds": bounded_float(
                    cal.get("timeout_seconds", REQUEST_TIMEOUT_SECONDS),
                    REQUEST_TIMEOUT_SECONDS, 1.0, 120.0),
            }
            if merged["enabled"] and merged["ics_url"]:
                result.append(merged)
        return result

    if CAL_CONF.get("ics_url"):
        return [{
            "name": str(CAL_CONF.get("name") or "Default"),
            "enabled": True,
            "ics_url": str(CAL_CONF.get("ics_url", "") or ""),
            "username": str(CAL_CONF.get("username", "") or ""),
            "password": str(CAL_CONF.get("password", "") or ""),
            "timeout_seconds": bounded_float(
                CAL_CONF.get("timeout_seconds", REQUEST_TIMEOUT_SECONDS),
                REQUEST_TIMEOUT_SECONDS, 1.0, 120.0),
        }]
    return []


ROOMS, ROOM_ALIASES = normalize_rooms(RAW_ROOMS)
GROUPS: Dict[str, List[str]] = normalize_groups(RAW_GROUPS)
CALENDARS = configured_calendars()

# -----------------------------------------------------------------------------
# ICS Cache
# -----------------------------------------------------------------------------

_ics_cache: Dict[str, Any] = {
    "data": None,
    "timestamp": None,
    "generation": 0,
    "lock": threading.Lock()
}
_parsed_cache = {
    "data": OrderedDict(),
    "lock": threading.Lock(),
}


class CalendarFetchError(RuntimeError):
    pass


class SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Erlaubt Redirects nur auf demselben Host und nie von HTTPS zu HTTP."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urlsplit(req.full_url)
        new = urlsplit(newurl)
        old_port = old.port or (443 if old.scheme == "https" else 80)
        new_port = new.port or (443 if new.scheme == "https" else 80)
        same_host = old.hostname == new.hostname
        secure_transition = old.scheme == new.scheme or (
            old.scheme == "http" and new.scheme == "https")
        same_endpoint = same_host and (
            (old.scheme == new.scheme and old_port == new_port)
            or (old.scheme == "http" and new.scheme == "https"
                and old_port == 80 and new_port == 443)
        )
        if not same_endpoint or not secure_transition:
            raise urllib.error.HTTPError(
                req.full_url, code, "unsafe calendar redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get_cached_ics_sources() -> List[Tuple[str, str]]:
    """Lädt ICS-Daten mit Caching (1 Minute TTL)."""
    with _ics_cache["lock"]:
        now = datetime.now(LOCAL_TZ)

        # Prüfe ob Cache gültig ist
        if (_ics_cache["data"] is not None
            and _ics_cache["timestamp"] is not None
            and (now - _ics_cache["timestamp"]).total_seconds() < CACHE_TTL_SECONDS):
            return _ics_cache["data"]

        # Cache ist abgelaufen oder leer - neu laden. Bei einem temporaeren
        # Fehler bleiben die zuletzt erfolgreich geladenen Daten nutzbar.
        try:
            ics_data = fetch_ics_sources_uncached()
        except CalendarFetchError:
            if _ics_cache["data"] is not None:
                logger.warning("Kalenderabruf fehlgeschlagen; verwende letzten Cache-Stand")
                return _ics_cache["data"]
            raise
        _ics_cache["data"] = ics_data
        _ics_cache["timestamp"] = now
        _ics_cache["generation"] += 1
        with _parsed_cache["lock"]:
            _parsed_cache["data"].clear()

        return ics_data


# -----------------------------------------------------------------------------
# Logging
# -----------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# Loxone Zeitfunktionen
# -----------------------------------------------------------------------------

LOXONE_EPOCH = datetime(2009, 1, 1, 0, 0, 0, tzinfo=LOCAL_TZ)


def to_loxone_seconds(dt: datetime) -> int:
    """Konvertiert ein datetime in Sekunden seit 01.01.2009 00:00 Lokalzeit."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    else:
        dt = dt.astimezone(LOCAL_TZ)
    return int((dt - LOXONE_EPOCH).total_seconds())


def calc_fwday(start_sec: int, end_sec: int, now_sec: int) -> int:
    """Kalendertage bis Start, aber 0 wenn Termin gerade läuft."""
    if start_sec <= now_sec < end_sec:
        return 0  # Termin läuft gerade
    start_day = start_sec // 86400
    now_day = now_sec // 86400
    return start_day - now_day


def calc_wkday(sec: int) -> int:
    """Wochentagszahl wie im CalDAV4Lox-Plugin (0–6)."""
    days_since_2009 = sec // 86400
    return int(days_since_2009 % 7)


# -----------------------------------------------------------------------------
# ICS holen und Events filtern
# -----------------------------------------------------------------------------

def fetch_ics_sources_uncached() -> List[Tuple[str, str]]:
    """Lädt alle aktiv konfigurierten ICS-Kalender direkt von der Quelle."""
    if not CALENDARS:
        raise RuntimeError("Es ist kein aktiver Kalender mit ICS-URL konfiguriert")

    results: List[Tuple[str, str]] = []
    for cal in CALENDARS:
        url = cal.get("ics_url")
        user = cal.get("username")
        pw = cal.get("password")
        timeout = bounded_float(
            cal.get("timeout_seconds", REQUEST_TIMEOUT_SECONDS),
            REQUEST_TIMEOUT_SECONDS, 1.0, 120.0)
        name = str(cal.get("name") or "Kalender")

        logger.info("Lade ICS '%s' von %s (Cache-Refresh)", name, safe_url_for_log(url))
        try:
            parts = urlsplit(str(url or ""))
            if (parts.scheme.lower() not in ("http", "https") or not parts.hostname
                    or parts.username is not None or parts.password is not None):
                raise CalendarFetchError(f"Kalender '{name}' hat keine gueltige HTTP(S)-URL")
            req = urllib.request.Request(
                url,
                headers={"User-Agent": f"loxcode-caldav-ext/{APP_VERSION}"},
            )
            if user and pw:
                token = base64.b64encode(
                    f"{user}:{pw}".encode("utf-8")).decode("ascii")
                req.add_header("Authorization", f"Basic {token}")
            opener = urllib.request.build_opener(SameOriginRedirectHandler())
            with opener.open(req, timeout=timeout) as resp:
                declared_size = int(resp.headers.get("Content-Length", "0") or 0)
                if declared_size > MAX_ICS_BYTES:
                    raise CalendarFetchError(f"Kalender '{name}' ist groesser als erlaubt")
                chunks = []
                total = 0
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_ICS_BYTES:
                        raise CalendarFetchError(f"Kalender '{name}' ist groesser als erlaubt")
                    chunks.append(chunk)
                encoding = resp.headers.get_content_charset() or "utf-8"
                text = b"".join(chunks).decode(encoding, errors="replace")
        except CalendarFetchError:
            raise
        except (OSError, urllib.error.URLError, ValueError) as exc:
            status = getattr(exc, "code", None)
            logger.warning(
                "ICS '%s' von %s nicht abrufbar (%s%s)",
                name,
                safe_url_for_log(url),
                type(exc).__name__,
                f", HTTP {status}" if status else "",
            )
            raise CalendarFetchError(f"Kalender '{name}' ist nicht erreichbar") from None
        results.append((name, text))
    return results


def safe_url_for_log(url: str) -> str:
    """Loggt keine Query-Parameter, weil ICS-Links oft Tokens enthalten."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        if parts.port:
            host += f":{parts.port}"
        return urlunsplit((parts.scheme, host, parts.path, "", ""))
    except Exception:
        return "<invalid-url>"


def fetch_ics_sources() -> List[Tuple[str, str]]:
    """Lädt die ICS-Dateien mit Caching."""
    return get_cached_ics_sources()


def parse_events_for_range(start_date, end_date) -> List[Dict]:
    """
    Parsed die ICS-Daten und liefert Events, die sich mit dem
    Zeitraum [start_date, end_date] überschneiden.
    Unterstützt auch wiederkehrende Events (RRULE).
    """
    # Zeitraum in Datetimes (Lokalzeit, voller Tag)
    day_start = datetime.combine(start_date, time(0, 0, 0, tzinfo=LOCAL_TZ))
    day_end = datetime.combine(end_date, time(23, 59, 59, tzinfo=LOCAL_TZ))

    sources = fetch_ics_sources()
    generation = _ics_cache["generation"]
    cache_key = (start_date.isoformat(), end_date.isoformat(), generation)
    with _parsed_cache["lock"]:
        cached = _parsed_cache["data"].get(cache_key)
        if cached is not None:
            _parsed_cache["data"].move_to_end(cache_key)
            return cached

    events: List[Dict] = []

    for source_name, ics_text in sources:
        cal = Calendar.from_ical(ics_text)

        # recurring_ical_events expandiert wiederkehrende Events
        recurring_events = recurring_ical_events.of(cal).between(day_start, day_end)

        for component in recurring_events:
            dtstart = component.get("dtstart").dt
            dtend = component.get("dtend").dt

            # Ganztägige Events (date statt datetime)
            if not isinstance(dtstart, datetime):
                dtstart = datetime.combine(dtstart, time(0, 0, 0))
            if not isinstance(dtend, datetime):
                # iCal end ist exklusiv, für Ganztag z.B. +1 Tag
                dtend = datetime.combine(dtend, time(0, 0, 0))

            # Zeitzonen vereinheitlichen (in Lokalzeit konvertieren)
            if dtstart.tzinfo is None:
                dtstart = dtstart.replace(tzinfo=LOCAL_TZ)
            else:
                dtstart = dtstart.astimezone(LOCAL_TZ)

            if dtend.tzinfo is None:
                dtend = dtend.replace(tzinfo=LOCAL_TZ)
            else:
                dtend = dtend.astimezone(LOCAL_TZ)

            start = max(dtstart, day_start)
            end = min(dtend, day_end)

            summary = str(component.get("summary", "") or "").strip()
            description = str(component.get("description", "") or "").strip()
            location = str(component.get("location", "") or "").strip()

            meta = {
                "summary": summary,
                "description": description,
                "location": location,
                "calendar": source_name,
            }

            # Mehrtägige Events in Tagesblöcke aufteilen
            split_events = split_multiday_event(start, end, meta)
            events.extend(split_events)

    logger.info("Gefundene Events im Zeitraum: %d", len(events))
    with _parsed_cache["lock"]:
        _parsed_cache["data"][cache_key] = events
        _parsed_cache["data"].move_to_end(cache_key)
        while len(_parsed_cache["data"]) > MAX_PARSED_CACHE_ENTRIES:
            _parsed_cache["data"].popitem(last=False)
    return events


# -----------------------------------------------------------------------------
# Mapping: Summary -> Räume
# -----------------------------------------------------------------------------

def comparable_key(value: str) -> str:
    text = str(value or "").strip().lower().replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    key = re.sub(r"[^a-z0-9]+", "", text)
    return re.sub(r"^all+e[nm]?", "alle", key)


def normalize_room_id(room_input: str) -> Optional[str]:
    """
    Normalisiert eine Raum-ID auf die korrekte Schreibweise aus ROOMS.
    Matching ist case-insensitive und ignoriert Leerzeichen/Sonderzeichen.
    """
    room_key = comparable_key(room_input)
    if not room_key:
        return None
    for room_id, display_name in ROOMS.items():
        names = [room_id, display_name] + ROOM_ALIASES.get(room_id, [])
        if any(comparable_key(name) == room_key for name in names):
            return room_id
    return None


def match_text_to_targets(text: str) -> List[str]:
    """Mappt einen einzelnen Text gegen Gruppen, Raum-IDs, Anzeigenamen und Aliase."""
    raw_text = str(text or "").strip()
    text_lower = raw_text.lower()
    text_key = comparable_key(raw_text)
    targets = set()

    if not raw_text:
        return []

    prefix_text = text_lower
    for sep in (":", ";", ",", "|", "/", "\\", "-", "_"):
        prefix_text = prefix_text.replace(sep, " ")
    prefix_tokens = [comparable_key(token) for token in prefix_text.split()]
    plain_tokens = [comparable_key(token) for token in text_lower.split()]
    prefix_segment = re.split(r"[:;,|/\\\-_]", raw_text, maxsplit=1)[0]
    prefix_segment_key = comparable_key(prefix_segment)

    def matches_name(name: str) -> bool:
        n_key = comparable_key(name)
        if not n_key:
            return False
        if text_key == n_key:
            return True
        if n_key in plain_tokens or n_key in prefix_tokens:
            return True
        if USE_PREFIXES and (prefix_segment_key == n_key or (prefix_tokens and prefix_tokens[0] == n_key)):
            return True
        return False

    # Gruppen zuerst, laengere Namen zuerst ("AlleOben" vor "Alle").
    for group_name in sorted(GROUPS.keys(), key=len, reverse=True):
        if matches_name(group_name):
            for room_id in GROUPS[group_name]:
                normalized = normalize_room_id(room_id)
                if normalized:
                    targets.add(normalized)

    for room_id, display_name in ROOMS.items():
        names = [room_id, display_name] + ROOM_ALIASES.get(room_id, [])
        if any(matches_name(name) for name in names):
            targets.add(room_id)

    return list(targets)


def extract_targets(event_or_summary) -> List[str]:
    """
    Ermittelt alle Räume, die durch diesen Termin betroffen sind.

    Logik:
    - Match auf konfigurierte Felder (summary/location/description)
    - Gruppen, Raum-IDs, Anzeigenamen und Aliase
    - mehrere Räume im Titel (z.B. "Raum1 Raum2 Raum5")
    """
    targets = set()
    if isinstance(event_or_summary, dict):
        for field in MATCH_FIELDS:
            for room_id in match_text_to_targets(str(event_or_summary.get(field, "") or "")):
                targets.add(room_id)
    else:
        for room_id in match_text_to_targets(str(event_or_summary or "")):
            targets.add(room_id)
    logger.debug("extract_targets: %s -> %s", event_or_summary, list(targets))
    return list(targets)


def split_multiday_event(start: datetime, end: datetime, meta: Dict) -> List[Dict]:
    """
    Teilt mehrtägige Events in einzelne Tagesblöcke auf.

    - Tag 1: Original-Start bis 23:59:59
    - Zwischentage: 00:00:00 bis 23:59:59
    - Letzter Tag: 00:00:00 bis Original-Ende
    """
    events = []
    current_date = start.date()
    end_date = end.date()

    while current_date <= end_date:
        if current_date == start.date() and current_date == end_date:
            # Einziger Tag - keine Aufteilung nötig
            events.append({
                "start": start,
                "end": end,
                "summary": meta.get("summary", ""),
                "description": meta.get("description", ""),
                "location": meta.get("location", ""),
                "calendar": meta.get("calendar", ""),
            })
        elif current_date == start.date():
            # Erster Tag: Original-Start bis 23:59:59
            day_end = datetime.combine(current_date, time(23, 59, 59, tzinfo=LOCAL_TZ))
            events.append({
                "start": start,
                "end": day_end,
                "summary": meta.get("summary", ""),
                "description": meta.get("description", ""),
                "location": meta.get("location", ""),
                "calendar": meta.get("calendar", ""),
            })
        elif current_date == end_date:
            # Letzter Tag: 00:00:00 bis Original-Ende
            day_start = datetime.combine(current_date, time(0, 0, 0, tzinfo=LOCAL_TZ))
            events.append({
                "start": day_start,
                "end": end,
                "summary": meta.get("summary", ""),
                "description": meta.get("description", ""),
                "location": meta.get("location", ""),
                "calendar": meta.get("calendar", ""),
            })
        else:
            # Zwischentag: 00:00:00 bis 23:59:59
            day_start = datetime.combine(current_date, time(0, 0, 0, tzinfo=LOCAL_TZ))
            day_end = datetime.combine(current_date, time(23, 59, 59, tzinfo=LOCAL_TZ))
            events.append({
                "start": day_start,
                "end": day_end,
                "summary": meta.get("summary", ""),
                "description": meta.get("description", ""),
                "location": meta.get("location", ""),
                "calendar": meta.get("calendar", ""),
            })

        current_date += timedelta(days=1)

    return events


def merge_intervals(intervals: List[Tuple[datetime, datetime]]) -> List[Tuple[datetime, datetime]]:
    """
    Führt überlappende/angrenzende Intervalle zusammen.
    """
    if not intervals:
        return []

    intervals.sort(key=lambda x: x[0])
    merged: List[Tuple[datetime, datetime]] = [intervals[0]]

    for current in intervals[1:]:
        last_start, last_end = merged[-1]
        cur_start, cur_end = current

        if cur_start <= last_end:
            # überlappend oder direkt anschließend
            merged[-1] = (last_start, max(last_end, cur_end))
        else:
            merged.append(current)

    return merged


# -----------------------------------------------------------------------------
# Flask-App
# -----------------------------------------------------------------------------

app = Flask(__name__)
app.json.sort_keys = False
app.json.compact = False


def request_is_authorized() -> bool:
    if not AUTH_CONFIGURED:
        return ALLOW_UNAUTHENTICATED
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
    except Exception:
        return False
    user, sep, password = decoded.partition(":")
    return bool(
        sep
        and hmac.compare_digest(user.encode("utf-8"), API_USER.encode("utf-8"))
        and hmac.compare_digest(password.encode("utf-8"), API_PASS.encode("utf-8"))
    )


@app.before_request
def enforce_api_auth():
    # Health bleibt offen, damit LoxBerry und Monitoring den Dienst pruefen koennen.
    if request.path in ("/health", "/favicon.svg", "/favicon.ico"):
        return None
    if not AUTH_CONFIGURED and not ALLOW_UNAUTHENTICATED:
        return Response("api credentials not configured\n", 503)
    if request_is_authorized():
        return None
    return Response("auth required\n", 401, {"WWW-Authenticate": 'Basic realm="CalDAV Extended"'})

# -----------------------------------------------------------------------------
# Dashboard HTML Template
# -----------------------------------------------------------------------------

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="de">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CalDAV Extended Dashboard</title>
    <link rel="icon" type="image/svg+xml" href="/favicon.svg">
    <link rel="shortcut icon" href="/favicon.ico">
    <style>
        :root {
            --page: #f4f6f1;
            --surface: #fffefa;
            --surface-soft: #f8f8f2;
            --ink: #20251f;
            --muted: #687268;
            --faint: #8c978b;
            --line: #d8dfd2;
            --line-strong: #b9c4b4;
            --heat: #9a4f1f;
            --heat-soft: #fff0e4;
            --ok: #2f7d59;
            --ok-soft: #e9f5ee;
            --planned: #6f5d1f;
            --planned-soft: #f7f0d8;
            --idle: #67736b;
            --danger: #a23d32;
            --shadow: 0 1px 2px rgba(32, 37, 31, 0.05), 0 8px 20px rgba(32, 37, 31, 0.06);
        }

        * { box-sizing: border-box; }

        html { background: var(--page); }

        body {
            margin: 0;
            min-height: 100vh;
            background: var(--page);
            color: var(--ink);
            font-family: Aptos, "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 15px;
            line-height: 1.45;
        }

        a { color: inherit; }

        .layout {
            display: grid;
            grid-template-columns: 238px minmax(0, 1fr);
            min-height: 100vh;
        }

        .sidebar {
            position: sticky;
            top: 0;
            height: 100vh;
            padding: 24px 18px;
            border-right: 1px solid var(--line);
            background: #fbfcf7;
            display: flex;
            flex-direction: column;
            gap: 28px;
        }

        .brand {
            display: flex;
            gap: 12px;
            align-items: center;
            padding: 0 4px;
        }

        .brand-mark {
            width: 40px;
            height: 40px;
            border-radius: 8px;
            display: grid;
            place-items: center;
            overflow: hidden;
            flex: 0 0 40px;
        }

        .brand-mark svg {
            display: block;
            width: 40px;
            height: 40px;
        }

        .brand-title {
            font-weight: 800;
            letter-spacing: -0.01em;
        }

        .brand-subtitle {
            margin-top: 1px;
            color: var(--muted);
            font-size: 12px;
        }

        .nav-group { display: grid; gap: 8px; }

        .nav-label {
            padding: 0 4px;
            color: var(--faint);
            font-size: 11px;
            font-weight: 800;
            letter-spacing: 0.08em;
            text-transform: uppercase;
        }

        .nav-item {
            min-height: 38px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 8px 10px;
            border: 1px solid transparent;
            border-radius: 8px;
            color: var(--muted);
            text-decoration: none;
            font-weight: 700;
            font-size: 14px;
        }

        .nav-item:hover,
        .nav-item.active {
            color: var(--ink);
            background: var(--surface);
            border-color: var(--line);
        }

        .nav-count {
            color: var(--faint);
            font-size: 12px;
            font-weight: 700;
        }

        .sidebar-meta {
            margin-top: auto;
            padding: 14px 4px 0;
            border-top: 1px solid var(--line);
            color: var(--muted);
            font-size: 12px;
        }

        .sidebar-meta strong {
            display: block;
            color: var(--ink);
            font-size: 13px;
            margin-bottom: 3px;
        }

        .main {
            min-width: 0;
            padding: 28px clamp(20px, 3vw, 40px) 34px;
        }

        .topbar {
            display: grid;
            grid-template-columns: minmax(0, 1fr) auto;
            gap: 18px;
            align-items: start;
            margin-bottom: 22px;
        }

        .eyebrow {
            color: var(--muted);
            font-size: 13px;
            font-weight: 700;
            margin-bottom: 2px;
        }

        h1 {
            margin: 0;
            color: var(--ink);
            font-size: 30px;
            line-height: 1.1;
            letter-spacing: -0.03em;
        }

        .topbar-subtitle {
            margin-top: 7px;
            color: var(--muted);
            font-size: 14px;
        }

        .actions {
            display: flex;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
            justify-content: flex-end;
        }

        .search-box input {
            width: min(280px, 38vw);
            height: 38px;
            border: 1px solid var(--line);
            border-radius: 8px;
            background: var(--surface);
            color: var(--ink);
            padding: 8px 12px;
            font: inherit;
            font-size: 14px;
            outline: none;
        }

        .search-box input:focus {
            border-color: var(--line-strong);
            box-shadow: 0 0 0 3px rgba(47, 125, 89, 0.12);
        }

        .search-box input::placeholder { color: var(--faint); }

        .btn {
            min-height: 38px;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            border: 1px solid var(--line-strong);
            border-radius: 8px;
            background: var(--ink);
            color: #fffefa;
            padding: 8px 14px;
            font: inherit;
            font-size: 14px;
            font-weight: 800;
            cursor: pointer;
        }

        .btn:hover { background: #11150f; }

        .overview {
            display: grid;
            grid-template-columns: repeat(4, minmax(140px, 1fr));
            border: 1px solid var(--line);
            border-radius: 8px;
            background: var(--surface);
            box-shadow: var(--shadow);
            overflow: hidden;
            margin-bottom: 28px;
        }

        .overview-item {
            padding: 16px 18px;
            border-right: 1px solid var(--line);
        }

        .overview-item:last-child { border-right: 0; }

        .overview-label {
            color: var(--muted);
            font-size: 12px;
            font-weight: 800;
            letter-spacing: 0.04em;
            text-transform: uppercase;
        }

        .overview-value {
            margin-top: 4px;
            color: var(--ink);
            font-size: 28px;
            font-weight: 800;
            line-height: 1;
            letter-spacing: -0.03em;
        }

        .overview-hint {
            margin-top: 6px;
            color: var(--faint);
            font-size: 12px;
        }

        .section-head {
            display: flex;
            align-items: end;
            justify-content: space-between;
            gap: 16px;
            margin-bottom: 14px;
        }

        .section-title {
            margin: 0;
            font-size: 18px;
            line-height: 1.2;
            letter-spacing: -0.01em;
        }

        .section-note {
            color: var(--muted);
            font-size: 13px;
        }

        .rooms-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(318px, 1fr));
            gap: 14px;
        }

        .room-card {
            border: 1px solid var(--line);
            border-radius: 8px;
            background: var(--surface);
            min-height: 188px;
            padding: 16px;
            box-shadow: 0 1px 1px rgba(32, 37, 31, 0.03);
            transition: border-color 160ms ease, box-shadow 160ms ease, transform 160ms ease;
        }

        .room-card:hover {
            border-color: var(--line-strong);
            box-shadow: var(--shadow);
            transform: translateY(-1px);
        }

        .room-card.active {
            border-color: color-mix(in srgb, var(--ok) 70%, var(--line));
            background: var(--ok-soft);
        }

        .room-card.upcoming {
            border-color: color-mix(in srgb, var(--planned) 58%, var(--line));
            background: #fffdf6;
        }

        .room-header {
            display: flex;
            align-items: start;
            justify-content: space-between;
            gap: 12px;
            padding-bottom: 12px;
            border-bottom: 1px solid var(--line);
            margin-bottom: 12px;
        }

        .room-name {
            color: var(--ink);
            font-size: 17px;
            font-weight: 800;
            letter-spacing: -0.01em;
        }

        .room-subtitle {
            margin-top: 2px;
            color: var(--muted);
            font-size: 13px;
        }

        .room-status {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            min-height: 26px;
            padding: 4px 9px;
            border-radius: 999px;
            border: 1px solid var(--line);
            background: var(--surface);
            color: var(--idle);
            font-size: 12px;
            font-weight: 800;
            white-space: nowrap;
        }

        .status-active { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 35%, var(--line)); }
        .status-upcoming { color: var(--planned); border-color: color-mix(in srgb, var(--planned) 35%, var(--line)); }
        .status-inactive { color: var(--idle); }

        .status-dot {
            width: 7px;
            height: 7px;
            border-radius: 999px;
            background: currentColor;
        }

        .event-list {
            display: grid;
            gap: 8px;
        }

        .event-item {
            display: grid;
            grid-template-columns: 58px minmax(0, 1fr);
            gap: 12px;
            align-items: center;
            padding: 9px 10px;
            border: 1px solid #e7ebdf;
            border-radius: 8px;
            background: rgba(255, 254, 250, 0.72);
        }

        .event-date {
            color: var(--heat);
            font-weight: 800;
            line-height: 1.1;
        }

        .event-date .day { font-size: 15px; }

        .event-date .weekday {
            margin-top: 2px;
            color: var(--muted);
            font-size: 11px;
            letter-spacing: 0.05em;
            text-transform: uppercase;
        }

        .event-time {
            color: var(--ink);
            font-size: 14px;
            font-weight: 800;
        }

        .event-title {
            color: var(--muted);
            font-size: 12px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        .no-events {
            min-height: 88px;
            display: grid;
            place-items: center;
            color: var(--faint);
            text-align: center;
            border: 1px dashed var(--line);
            border-radius: 8px;
            background: var(--surface-soft);
            font-size: 13px;
        }

        .no-events-mark {
            display: block;
            color: var(--line-strong);
            font-size: 22px;
            line-height: 1;
            margin-bottom: 5px;
        }

        .more-events {
            margin-top: 2px;
            padding: 9px 10px;
            border: 1px solid var(--line);
            border-radius: 8px;
            background: var(--surface-soft);
            color: var(--ink);
            cursor: pointer;
            font-size: 13px;
            font-weight: 800;
            text-align: center;
        }

        .more-events:hover {
            border-color: var(--line-strong);
            background: var(--surface);
        }

        .footer-meta {
            display: flex;
            justify-content: center;
            gap: 22px;
            flex-wrap: wrap;
            margin-top: 28px;
            padding-top: 20px;
            border-top: 1px solid var(--line);
            color: var(--muted);
            font-size: 12px;
        }

        .modal-overlay {
            display: none;
            position: fixed;
            inset: 0;
            z-index: 1000;
            align-items: center;
            justify-content: center;
            padding: 20px;
            background: rgba(32, 37, 31, 0.48);
        }

        .modal-overlay.active { display: flex; }

        .modal {
            width: min(540px, 100%);
            max-height: 80vh;
            overflow: hidden;
            border: 1px solid var(--line-strong);
            border-radius: 8px;
            background: var(--surface);
            box-shadow: 0 24px 60px rgba(32, 37, 31, 0.22);
        }

        .modal-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 16px 18px;
            border-bottom: 1px solid var(--line);
        }

        .modal-title h3 {
            margin: 0;
            font-size: 18px;
            letter-spacing: -0.01em;
        }

        .modal-title span {
            display: block;
            margin-top: 2px;
            color: var(--muted);
            font-size: 13px;
        }

        .modal-close {
            width: 36px;
            height: 36px;
            border: 1px solid var(--line);
            border-radius: 8px;
            background: var(--surface-soft);
            color: var(--ink);
            cursor: pointer;
            font-size: 20px;
            line-height: 1;
        }

        .modal-close:hover { color: var(--danger); border-color: #d5aaa3; }

        .modal-body {
            padding: 14px 18px 18px;
            max-height: 60vh;
            overflow-y: auto;
            display: grid;
            gap: 8px;
        }

        @media (max-width: 980px) {
            .layout { grid-template-columns: 1fr; }
            .sidebar {
                position: static;
                height: auto;
                padding: 16px 18px;
                border-right: 0;
                border-bottom: 1px solid var(--line);
            }
            .sidebar-meta { display: none; }
            .main { padding: 20px 16px 28px; }
            .topbar { grid-template-columns: 1fr; }
            .actions { justify-content: flex-start; }
            .search-box input { width: min(100%, 340px); }
            .overview { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .overview-item:nth-child(2) { border-right: 0; }
            .overview-item:nth-child(-n+2) { border-bottom: 1px solid var(--line); }
        }

        @media (max-width: 640px) {
            h1 { font-size: 25px; }
            .overview { grid-template-columns: 1fr; }
            .overview-item { border-right: 0; border-bottom: 1px solid var(--line); }
            .overview-item:last-child { border-bottom: 0; }
            .rooms-grid { grid-template-columns: 1fr; }
            .event-item { grid-template-columns: 52px minmax(0, 1fr); }
        }
    </style>
</head>
<body>
    <div class="layout">
        <aside class="sidebar">
            <div class="brand">
                <div class="brand-mark" aria-hidden="true">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
                        <rect width="512" height="512" rx="96" fill="#69c350"/>
                        <rect x="96" y="142" width="320" height="254" rx="22" fill="#ffffff"/>
                        <rect x="126" y="198" width="260" height="24" rx="8" fill="#cfe9c2"/>
                        <rect x="154" y="104" width="28" height="84" rx="8" fill="#17324d"/>
                        <rect x="330" y="104" width="28" height="84" rx="8" fill="#17324d"/>
                        <circle cx="166" cy="266" r="18" fill="#69c350"/>
                        <circle cx="226" cy="266" r="18" fill="#69c350"/>
                        <circle cx="286" cy="266" r="18" fill="#f2a900"/>
                        <circle cx="166" cy="326" r="18" fill="#69c350"/>
                        <circle cx="226" cy="326" r="18" fill="#69c350"/>
                        <path d="M284 334h72" stroke="#69c350" stroke-width="22" stroke-linecap="round"/>
                        <circle cx="356" cy="334" r="11" fill="#17324d"/>
                    </svg>
                </div>
                <div>
                    <div class="brand-title">CalDAV Extended</div>
                    <div class="brand-subtitle">by LOXCODE</div>
                </div>
            </div>

            <nav class="nav-group" aria-label="Navigation">
                <div class="nav-label">Ansicht</div>
                <a class="nav-item active" href="/">
                    <span>Dashboard</span>
                    <span class="nav-count">{{ rooms|length }}</span>
                </a>
                <a class="nav-item" href="{{ api_path }}">
                    <span>API Endpoint</span>
                    <span class="nav-count">JSON</span>
                </a>
                <a class="nav-item" href="/health">
                    <span>Health Check</span>
                    <span class="nav-count">OK</span>
                </a>
            </nav>

            <nav class="nav-group" aria-label="Zeitraum">
                <div class="nav-label">Zeitraum</div>
                {% for option in dashboard_options %}
                <a class="nav-item{% if fwdays == option %} active{% endif %}" href="/?fwdays={{ option }}">
                    <span>{{ option }} Tage</span>
                    {% if fwdays == option %}<span class="nav-count">aktiv</span>{% endif %}
                </a>
                {% endfor %}
            </nav>

            <div class="sidebar-meta">
                <strong>Service</strong>
                Cache {{ cache_age }}s alt<br>
                Auto-Refresh {{ dashboard_refresh_seconds }}s
            </div>
        </aside>

        <main class="main">
            <header class="topbar">
                <div>
                    <div class="eyebrow">{{ today }}</div>
                    <h1>Raumübersicht</h1>
                    <div class="topbar-subtitle">Nächste {{ fwdays }} Tage aus {{ rooms|length }} konfigurierten Räumen.</div>
                </div>
                <div class="actions">
                    <label class="search-box" for="searchInput">
                        <input type="text" placeholder="Raum suchen" id="searchInput" onkeyup="filterRooms()">
                    </label>
                    <button class="btn" onclick="location.reload()">Aktualisieren</button>
                </div>
            </header>

            <section class="overview" aria-label="Zusammenfassung">
                <div class="overview-item">
                    <div class="overview-label">Jetzt aktiv</div>
                    <div class="overview-value">{{ stats.active }}</div>
                    <div class="overview-hint">laufende Heizfenster</div>
                </div>
                <div class="overview-item">
                    <div class="overview-label">Geplant</div>
                    <div class="overview-value">{{ stats.upcoming }}</div>
                    <div class="overview-hint">Räume mit Termin</div>
                </div>
                <div class="overview-item">
                    <div class="overview-label">Termine</div>
                    <div class="overview-value">{{ stats.total_events }}</div>
                    <div class="overview-hint">im gewählten Zeitraum</div>
                </div>
                <div class="overview-item">
                    <div class="overview-label">Räume</div>
                    <div class="overview-value">{{ rooms|length }}</div>
                    <div class="overview-hint">in der Konfiguration</div>
                </div>
            </section>

            <section>
                <div class="section-head">
                    <h2 class="section-title">Alle Räume</h2>
                    <div class="section-note">Status wird aus Kalenderterminen berechnet</div>
                </div>

                <div class="rooms-grid" id="roomsGrid">
                    {% for room_id, room_data in rooms.items() %}
                    <article class="room-card {{ room_data.status_class }}" data-room="{{ room_data.display_name|lower }}" data-room-name="{{ room_data.display_name }}" data-events='{{ room_data.events | tojson }}'>
                        <div class="room-header">
                            <div>
                                <div class="room-name">{{ room_data.display_name }}</div>
                                <div class="room-subtitle">{{ room_data.events|length }} Termine</div>
                            </div>
                            <span class="room-status {{ room_data.status_badge }}">
                                <span class="status-dot"></span>
                                {{ room_data.status_text }}
                            </span>
                        </div>

                        <div class="event-list">
                            {% if room_data.events %}
                                {% for event in room_data.events[:3] %}
                                <div class="event-item">
                                    <div class="event-date">
                                        <div class="day">{{ event.day }}</div>
                                        <div class="weekday">{{ event.weekday }}</div>
                                    </div>
                                    <div class="event-details">
                                        <div class="event-time">{{ event.start_time }} - {{ event.end_time }}</div>
                                        <div class="event-title">{{ event.summary }}</div>
                                    </div>
                                </div>
                                {% endfor %}
                                {% if room_data.events|length > 3 %}
                                <button class="more-events" type="button" onclick="openModal(this.closest('.room-card'))">{{ room_data.events|length - 3 }} weitere Termine</button>
                                {% endif %}
                            {% else %}
                                <div class="no-events">
                                    <div>
                                        <span class="no-events-mark">-</span>
                                        Keine Heizzeiten geplant
                                    </div>
                                </div>
                            {% endif %}
                        </div>
                    </article>
                    {% endfor %}
                </div>
            </section>

            <div class="modal-overlay" id="eventModal" onclick="closeModal(event)">
                <div class="modal" onclick="event.stopPropagation()">
                    <div class="modal-header">
                        <div class="modal-title">
                            <h3 id="modalRoomName">Raum</h3>
                            <span id="modalEventCount"></span>
                        </div>
                        <button class="modal-close" type="button" onclick="closeModal()" aria-label="Schließen">x</button>
                    </div>
                    <div class="modal-body" id="modalBody"></div>
                </div>
            </div>

            <footer class="footer-meta">
                <span>Cache: {{ cache_age }}s alt</span>
                <span>Auto-Refresh: {{ dashboard_refresh_seconds }}s</span>
            </footer>
        </main>
    </div>

    <script>
        function filterRooms() {
            const query = document.getElementById('searchInput').value.toLowerCase();
            const cards = document.querySelectorAll('.room-card');
            cards.forEach(card => {
                const name = card.getAttribute('data-room');
                card.style.display = name.includes(query) ? '' : 'none';
            });
        }

        function escapeHtml(value) {
            return String(value || '').replace(/[&<>"']/g, function (char) {
                return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#039;'})[char];
            });
        }

        function openModal(roomCard) {
            const roomName = roomCard.getAttribute('data-room-name');
            const events = JSON.parse(roomCard.getAttribute('data-events'));
            document.getElementById('modalRoomName').textContent = roomName;
            document.getElementById('modalEventCount').textContent = events.length + ' Termine';
            const modalBody = document.getElementById('modalBody');
            modalBody.innerHTML = events.map(event => `
                <div class="event-item">
                    <div class="event-date">
                        <div class="day">${escapeHtml(event.day)}</div>
                        <div class="weekday">${escapeHtml(event.weekday)}</div>
                    </div>
                    <div class="event-details">
                        <div class="event-time">${escapeHtml(event.start_time)} - ${escapeHtml(event.end_time)}</div>
                        <div class="event-title">${escapeHtml(event.summary)}</div>
                    </div>
                </div>
            `).join('');
            document.getElementById('eventModal').classList.add('active');
            document.body.style.overflow = 'hidden';
        }

        function closeModal(event) {
            if (event && event.target !== event.currentTarget) return;
            document.getElementById('eventModal').classList.remove('active');
            document.body.style.overflow = '';
        }

        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') closeModal();
        });

        {% if refresh_ms > 0 %}
        setTimeout(() => location.reload(), {{ refresh_ms }});
        {% endif %}
    </script>
</body>
</html>
"""


@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "service": SERVICE_NAME,
        "version": APP_VERSION,
        "configured": bool(CALENDARS),
        "calendars": len(CALENDARS),
        "rooms": len(ROOMS),
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "timezone": str(LOCAL_TZ),
        "auth_required": AUTH_REQUIRED,
        "allow_unauthenticated": ALLOW_UNAUTHENTICATED,
        "routes": ["/", "/health", "/caldav4lox_clone", "/txt/<room_id>/<field>"],
    })


@app.route("/favicon.svg", methods=["GET"])
@app.route("/favicon.ico", methods=["GET"])
def favicon():
    return Response(DASHBOARD_ICON_SVG, mimetype="image/svg+xml")


@app.route("/", methods=["GET"])
def dashboard():
    """Dashboard-Seite mit Übersicht aller Heizzeiten."""
    fwdays = DASHBOARD_FWDAYS
    fwdays_param = request.args.get("fwdays", str(DASHBOARD_FWDAYS))
    fwdays = parse_fwdays_value(fwdays_param, DASHBOARD_FWDAYS)

    now_dt = datetime.now(LOCAL_TZ)
    start_date = now_dt.date()
    end_date = start_date + timedelta(days=fwdays)

    # Cache-Alter berechnen
    cache_age = 0
    if _ics_cache["timestamp"]:
        cache_age = int((now_dt - _ics_cache["timestamp"]).total_seconds())

    try:
        events = parse_events_for_range(start_date, end_date)
    except Exception as exc:
        logger.error("Dashboard: Fehler beim Laden der Events (%s)", type(exc).__name__)
        events = []

    # Events pro Raum sammeln
    room_events: Dict[str, List[Dict]] = {room_id: [] for room_id in ROOMS.keys()}

    for ev in events:
        targets = extract_targets(ev)
        for room_id in targets:
            if room_id in room_events:
                room_events[room_id].append(ev)

    # Statistiken
    stats = {"active": 0, "upcoming": 0, "total_events": len(events)}

    # Wochentag-Mapping für deutsche Abkürzungen
    weekday_names = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

    # Daten für Template aufbereiten
    rooms_data = {}
    for room_id, display_name in ROOMS.items():
        events_list = room_events.get(room_id, [])

        # Intervalle extrahieren und mergen
        intervals = [(ev["start"], ev["end"]) for ev in events_list]
        merged = merge_intervals(intervals)

        # Status ermitteln (basierend auf gemergten Intervallen)
        is_active = False
        is_upcoming = False
        for iv_start, iv_end in merged:
            if iv_start <= now_dt <= iv_end:
                is_active = True
                break
            elif iv_start > now_dt:
                is_upcoming = True

        if is_active:
            status_class = "active"
            status_badge = "status-active"
            status_text = "Aktiv"
            stats["active"] += 1
        elif is_upcoming:
            status_class = "upcoming"
            status_badge = "status-upcoming"
            status_text = "Geplant"
            stats["upcoming"] += 1
        else:
            status_class = "inactive"
            status_badge = "status-inactive"
            status_text = "Keine"

        # Gemergte Events formatieren
        formatted_events = []
        for iv_start, iv_end in merged:
            # Summaries der Original-Events sammeln, die in dieses Intervall fallen
            summaries = set()
            for ev in events_list:
                # Event überschneidet sich mit dem gemergten Intervall
                if ev["start"] <= iv_end and ev["end"] >= iv_start:
                    if ev["summary"]:
                        summaries.add(ev["summary"])
            summary_text = ", ".join(sorted(summaries)) if summaries else room_id

            formatted_events.append({
                "day": iv_start.strftime("%d.%m."),
                "weekday": weekday_names[iv_start.weekday()],
                "start_time": iv_start.strftime("%H:%M"),
                "end_time": iv_end.strftime("%H:%M"),
                "summary": summary_text
            })

        rooms_data[room_id] = {
            "display_name": display_name,
            "status_class": status_class,
            "status_badge": status_badge,
            "status_text": status_text,
            "events": formatted_events
        }

    return render_template_string(
        DASHBOARD_HTML,
        rooms=rooms_data,
        stats=stats,
        today=now_dt.strftime("%d.%m.%Y %H:%M"),
        cache_age=cache_age,
        fwdays=fwdays,
        dashboard_options=DASHBOARD_OPTIONS,
        dashboard_refresh_seconds=DASHBOARD_REFRESH_SECONDS,
        refresh_ms=DASHBOARD_REFRESH_SECONDS * 1000,
        api_path="/caldav4lox_clone?fwdays="
                 + str(LOXONE_DEFAULT_FWDAYS)
                 + "&events=" + "|".join(ROOMS.keys()),
    )


def normalize_requested_rooms(events_param: str) -> List[str]:
    requested_rooms_raw = [e.strip() for e in str(events_param or "").split("|") if e.strip()]
    if not requested_rooms_raw:
        return list(ROOMS.keys())
    requested_rooms = []
    for room in requested_rooms_raw:
        normalized = normalize_room_id(room) or room[:64]
        if normalized not in requested_rooms:
            requested_rooms.append(normalized)
        if len(requested_rooms) >= MAX_REQUESTED_ROOMS:
            break
    return requested_rooms


def build_loxone_payload(fwdays: int, requested_rooms: List[str]) -> Dict:
    now_dt = datetime.now(LOCAL_TZ)
    now_sec = to_loxone_seconds(now_dt)

    start_date = now_dt.date()
    end_date = start_date + timedelta(days=fwdays)

    events = parse_events_for_range(start_date, end_date)

    # Intervalle pro Raum sammeln
    room_intervals: Dict[str, List[Tuple[datetime, datetime]]] = {
        room_id: [] for room_id in ROOMS.keys()
    }
    room_meta: Dict[str, List[Dict]] = {room_id: [] for room_id in ROOMS.keys()}

    for ev in events:
        targets = extract_targets(ev)
        logger.debug("Event '%s' -> Räume: %s", ev["summary"], targets)
        for room_id in targets:
            if room_id in room_intervals:
                room_intervals[room_id].append((ev["start"], ev["end"]))
                room_meta[room_id].append(ev)

    # Intervalle mergen
    merged_per_room: Dict[str, List[Tuple[datetime, datetime]]] = {}
    for room_id, intervals in room_intervals.items():
        if intervals:
            logger.debug("Raum %s - Vor Merge: %d Intervalle", room_id, len(intervals))
            for iv in sorted(intervals, key=lambda x: x[0]):
                logger.debug("  %s - %s", iv[0], iv[1])
        merged_per_room[room_id] = merge_intervals(intervals)
        if merged_per_room[room_id]:
            logger.debug("Raum %s - Nach Merge: %d Intervalle", room_id, len(merged_per_room[room_id]))
            for iv in merged_per_room[room_id]:
                logger.debug("  %s - %s", iv[0], iv[1])

    # JSON-Ergebnis aufbauen
    result = {}

    for room_id in requested_rooms:
        merged = merged_per_room.get(room_id, [])

        if not merged:
            # Kein Intervall gefunden
            result[room_id] = {
                "Start": -1,
                "End": -1,
                "Summary": "",
                "Description": "",
                "Location": "",
                "fwDay": -1,
                "wkDay": -1,
                "now": now_sec,
            }
            continue

        # nächstes Intervall relativ zu now_dt
        future_intervals = [iv for iv in merged if iv[1] >= now_dt]
        if future_intervals:
            future_intervals.sort(key=lambda x: x[0])
            iv_start, iv_end = future_intervals[0]
        else:
            # falls alle in der Vergangenheit liegen: letztes Intervall
            iv_start, iv_end = merged[-1]

        start_sec = to_loxone_seconds(iv_start)
        end_sec = to_loxone_seconds(iv_end)

        fwday = calc_fwday(start_sec, end_sec, now_sec)
        wkday = calc_wkday(start_sec)

        # passenden Meta-Eintrag finden (optional)
        chosen_meta = None
        for meta in room_meta.get(room_id, []):
            if meta["start"] >= iv_start and meta["end"] <= iv_end:
                chosen_meta = meta
                break
        if chosen_meta is None and room_meta.get(room_id):
            chosen_meta = room_meta[room_id][0]
        if chosen_meta is None:
            chosen_meta = {"summary": "", "description": "", "location": "", "calendar": ""}

        # Summary: Originaltitel wenn Gruppe oder Multi-Raum, sonst Raum-ID
        original_summary = chosen_meta.get("summary", "")
        # Gruppe?
        original_key = comparable_key(original_summary)
        is_group = original_key in [comparable_key(g) for g in GROUPS.keys()]
        # Multi-Raum? (enthält mehrere Raum-IDs)
        room_count = len(extract_targets(chosen_meta))
        is_multi_room = room_count > 1

        if is_group or is_multi_room:
            summary_out = original_summary
        else:
            summary_out = room_id

        result[room_id] = {
            "Start": start_sec,
            "End": end_sec,
            "Summary": summary_out,
            "Description": chosen_meta.get("description", ""),
            "Location": chosen_meta.get("location", ""),
            "Calendar": chosen_meta.get("calendar", ""),
            "fwDay": fwday,
            "wkDay": wkday,
            "now": now_sec,
        }

    # globales "now"
    result["now"] = now_sec

    return result


def parse_fwdays_value(value: Any, default: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(MAX_FWDAYS, parsed))


def parse_fwdays(default: int) -> int:
    return parse_fwdays_value(request.args.get("fwdays", str(default)), default)


@app.route("/caldav4lox_clone", methods=["GET"])
@app.route("/caldav4lox_clone/", methods=["GET"])
@app.route("/caldav4lox", methods=["GET"])
@app.route("/caldav4lox/", methods=["GET"])
def caldav4lox_clone():
    """
    Kompatibler HTTP-Service für Loxone / CalDAV4Lox.

    Beispiel:
    GET /caldav4lox_clone?fwdays=30&events=Raum1|Raum2|Raum3
    """
    fwdays = parse_fwdays(LOXONE_DEFAULT_FWDAYS)
    requested_rooms = normalize_requested_rooms(request.args.get("events", ""))

    logger.debug("Request /caldav4lox_clone: fwdays=%s, events=%s", fwdays, requested_rooms)

    try:
        result = build_loxone_payload(fwdays, requested_rooms)
    except CalendarFetchError as exc:
        logger.warning("Kalenderdaten nicht verfuegbar: %s", exc)
        return jsonify({"error": "calendar unavailable"}), 502
    except Exception as exc:
        logger.error("Fehler beim Laden/Parsen der ICS-Daten (%s)", type(exc).__name__)
        return jsonify({"error": "calendar processing failed"}), 500

    return jsonify(result)


def field_to_text(data: Dict, field: str) -> str:
    f = str(field or "").lower()
    if f in ("active", "aktiv", "state"):
        try:
            return "1" if int(data.get("Start", -1)) <= int(data.get("now", 0)) < int(data.get("End", -1)) else "0"
        except Exception:
            return "0"
    mapping = {
        "start": "Start",
        "end": "End",
        "summary": "Summary",
        "description": "Description",
        "location": "Location",
        "calendar": "Calendar",
        "fwday": "fwDay",
        "wkday": "wkDay",
        "now": "now",
    }
    key = mapping.get(f, field)
    return str(data.get(key, ""))


@app.route("/txt/<room_id>/<field>", methods=["GET"])
def txt_value(room_id, field):
    fwdays = parse_fwdays(LOXONE_DEFAULT_FWDAYS)
    normalized = normalize_room_id(room_id) or room_id
    try:
        result = build_loxone_payload(fwdays, [normalized])
    except Exception as exc:
        logger.error("TXT-Endpoint fehlgeschlagen (%s)", type(exc).__name__)
        return Response("ERR\n", 500, mimetype="text/plain")
    return Response(field_to_text(result.get(normalized, {}), field) + "\n",
                    mimetype="text/plain")


if __name__ == "__main__":
    # Für lokalen Testbetrieb
    host = os.getenv("CALDAV_HOST", str(SERVICE_CONF.get("host", "0.0.0.0")))
    port = int(os.getenv("CALDAV_PORT", SERVICE_CONF.get("port", 5000)))
    app.run(host=host, port=port)
