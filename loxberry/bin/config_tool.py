#!/usr/bin/env python3
import base64
import json
import os
import pathlib
import re
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml


ROOM_IDS = [f"Raum{i}" for i in range(1, 13)]
MASK = "******"
MAX_FWDAYS = 366
DEFAULT_MAX_ICS_BYTES = 5 * 1024 * 1024
GENERATED_GROUPS = {
    "Alle": ROOM_IDS,
    "AlleOben": ROOM_IDS[6:],
    "AlleUnten": ROOM_IDS[:6],
}


def comparable_key(value):
    text = str(value or "").strip().lower().replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    key = re.sub(r"[^a-z0-9]+", "", text)
    return re.sub(r"^all+e[nm]?", "alle", key)


def split_values(text):
    if isinstance(text, list):
        return [str(v).strip() for v in text if str(v).strip()]
    values = []
    for raw in str(text or "").replace(",", "\n").replace("|", "\n").splitlines():
        value = raw.strip()
        if value:
            values.append(value)
    return values


def bounded_int(value, default, minimum, maximum):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def bounded_float(value, default, minimum, maximum):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def valid_http_url(value):
    try:
        parts = urllib.parse.urlsplit(str(value or ""))
    except ValueError:
        return False
    return (parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
            and parts.username is None and parts.password is None)


class SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlsplit(req.full_url)
        new = urllib.parse.urlsplit(newurl)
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


def default_rooms():
    return {}


def default_config():
    return {
        "service": {
            "host": "0.0.0.0",
            "port": 5000,
            "cache_ttl_seconds": 60,
            "timezone": "Europe/Berlin",
            "dashboard_fwdays": 7,
            "dashboard_options": [7, 14, 30],
            "dashboard_refresh_seconds": 60,
            "loxone_default_fwdays": 30,
            "gunicorn_workers": 1,
            "gunicorn_timeout": 120,
            "max_ics_bytes": DEFAULT_MAX_ICS_BYTES,
            "api_user": "",
            "api_pass": "",
            "allow_unauthenticated": False,
        },
        "calendar": {
            "name": "Default",
            "ics_url": "",
            "username": "",
            "password": "",
            "timeout_seconds": 30,
        },
        "calendars": [{
            "name": "Default",
            "enabled": True,
            "ics_url": "",
            "username": "",
            "password": "",
            "timeout_seconds": 30,
        }],
        "rooms": {},
        "groups": {},
        "parsing": {
            "use_prefixes": False,
            "match_fields": ["summary", "location"],
        },
    }


def normalize_rooms(raw):
    rooms = {}
    if isinstance(raw, dict):
        for room_id, value in raw.items():
            rid = str(room_id).strip()
            if not rid:
                continue
            if isinstance(value, dict):
                rooms[rid] = {
                    "name": str(value.get("name") or value.get("label") or rid),
                    "aliases": split_values(value.get("aliases", [])),
                }
            else:
                rooms[rid] = {"name": str(value or rid), "aliases": []}
    return rooms


def normalize_groups(raw):
    groups = {}
    if isinstance(raw, dict):
        for name, values in raw.items():
            key = str(name).strip()
            if key:
                groups[key] = split_values(values)
    return groups


def normalize_calendars(cfg):
    calendars = []
    raw = cfg.get("calendars")
    if isinstance(raw, list):
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                continue
            calendars.append({
                "name": str(item.get("name") or f"Kalender {idx + 1}"),
                "enabled": bool(item.get("enabled", True)),
                "ics_url": str(item.get("ics_url") or ""),
                "username": str(item.get("username") or ""),
                "password": str(item.get("password") or ""),
                "timeout_seconds": bounded_float(
                    item.get("timeout_seconds", 30), 30.0, 1.0, 120.0),
            })

    legacy = cfg.get("calendar") if isinstance(cfg.get("calendar"), dict) else {}
    if not calendars:
        calendars = [{
            "name": str(legacy.get("name") or "Default"),
            "enabled": True,
            "ics_url": str(legacy.get("ics_url") or ""),
            "username": str(legacy.get("username") or ""),
            "password": str(legacy.get("password") or ""),
            "timeout_seconds": bounded_float(
                legacy.get("timeout_seconds", 30), 30.0, 1.0, 120.0),
        }]
    return calendars


def merge_defaults(cfg):
    merged = default_config()
    if isinstance(cfg.get("service"), dict):
        merged["service"].update(cfg["service"])
    if isinstance(cfg.get("calendar"), dict):
        merged["calendar"].update(cfg["calendar"])
    if isinstance(cfg.get("parsing"), dict):
        merged["parsing"].update(cfg["parsing"])
    merged["rooms"] = normalize_rooms(cfg.get("rooms"))
    groups = normalize_groups(cfg.get("groups"))
    if groups:
        merged["groups"] = groups
    merged["calendars"] = normalize_calendars(cfg)
    if merged["calendars"]:
        first = merged["calendars"][0]
        merged["calendar"].update({
            "name": first.get("name", "Default"),
            "ics_url": first.get("ics_url", ""),
            "username": first.get("username", ""),
            "password": first.get("password", ""),
            "timeout_seconds": first.get("timeout_seconds", 30),
        })
    merged["service"]["dashboard_options"] = [
        bounded_int(v, 7, 0, MAX_FWDAYS)
        for v in split_values(merged["service"].get("dashboard_options", [7, 14, 30]))
    ] or [7, 14, 30]
    service = merged["service"]
    service["port"] = bounded_int(service.get("port"), 5000, 1, 65535)
    service["cache_ttl_seconds"] = bounded_int(
        service.get("cache_ttl_seconds"), 60, 5, 86400)
    service["dashboard_fwdays"] = bounded_int(
        service.get("dashboard_fwdays"), 7, 0, MAX_FWDAYS)
    refresh = bounded_int(service.get("dashboard_refresh_seconds"), 60, 0, 86400)
    service["dashboard_refresh_seconds"] = 0 if refresh == 0 else max(10, refresh)
    service["loxone_default_fwdays"] = bounded_int(
        service.get("loxone_default_fwdays"), 30, 0, MAX_FWDAYS)
    service["gunicorn_workers"] = bounded_int(
        service.get("gunicorn_workers"), 1, 1, 2)
    service["gunicorn_timeout"] = bounded_int(
        service.get("gunicorn_timeout"), 120, 10, 300)
    service["max_ics_bytes"] = bounded_int(
        service.get("max_ics_bytes"), DEFAULT_MAX_ICS_BYTES,
        64 * 1024, 50 * 1024 * 1024)
    merged["parsing"]["match_fields"] = split_values(
        merged["parsing"].get("match_fields", ["summary", "location"])
    ) or ["summary"]
    return merged


def load_config(path):
    p = pathlib.Path(path)
    if not p.exists():
        return default_config()
    with p.open("r", encoding="utf-8") as f:
        loaded = yaml.safe_load(f) or {}
    return merge_defaults(loaded)


def mask_public(cfg):
    out = json.loads(json.dumps(cfg))
    service = out.setdefault("service", {})
    service["api_pass_set"] = bool(service.get("api_pass"))
    service["api_pass"] = ""
    for cal in out.get("calendars", []):
        cal["password_set"] = bool(cal.get("password"))
        cal["password"] = MASK if cal["password_set"] else ""
    if out.get("calendar"):
        out["calendar"]["password_set"] = bool(out["calendar"].get("password"))
        out["calendar"]["password"] = ""
    return out


def preserve_secrets(old, new, payload):
    old_service = old.get("service", {})
    new_service = new.setdefault("service", {})
    payload_service = payload.get("service", {}) if isinstance(payload.get("service"), dict) else {}
    if payload_service.get("keep_api_pass") and not payload_service.get("api_pass"):
        new_service["api_pass"] = old_service.get("api_pass", "")

    old_by_name = {str(c.get("name")): c.get("password", "")
                   for c in old.get("calendars", []) if isinstance(c, dict)}
    old_calendars = [c for c in old.get("calendars", []) if isinstance(c, dict)]
    payload_calendars = payload.get("calendars", [])
    if not isinstance(payload_calendars, list):
        payload_calendars = []
    for idx, cal in enumerate(new.get("calendars", [])):
        password = str(cal.get("password") or "")
        if password == MASK:
            payload_cal = payload_calendars[idx] if idx < len(payload_calendars) else {}
            old_name = str(payload_cal.get("old_name", "")) if isinstance(payload_cal, dict) else ""
            fallback_by_index = (
                old_calendars[idx].get("password", "") if idx < len(old_calendars) else ""
            )
            cal["password"] = (
                old_by_name.get(str(cal.get("name")), "")
                or old_by_name.get(old_name, "")
                or fallback_by_index
            )

    if new.get("calendars"):
        first = new["calendars"][0]
        new["calendar"].update({
            "name": first.get("name", "Default"),
            "ics_url": first.get("ics_url", ""),
            "username": first.get("username", ""),
            "password": first.get("password", ""),
            "timeout_seconds": first.get("timeout_seconds", 30),
        })
    return new


def save_config(path, payload):
    old = load_config(path)
    cfg = preserve_secrets(old, merge_defaults(payload), payload)
    timezone_name = str(cfg.get("service", {}).get("timezone", "Europe/Berlin"))
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unbekannte Zeitzone: {timezone_name}") from exc
    for cal in cfg.get("calendars", []):
        url = str(cal.get("ics_url") or "")
        if url and not valid_http_url(url):
            raise ValueError(
                f"Kalender '{cal.get('name', 'Kalender')}' braucht eine gueltige HTTP(S)-URL")
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, sort_keys=False, allow_unicode=True)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, p)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return cfg


def generated_example_room(room_id, value):
    match = re.fullmatch(r"Raum(\d+)", str(room_id).strip())
    if not match:
        return False
    expected_name = f"Raum {int(match.group(1))}"
    if isinstance(value, dict):
        name = str(value.get("name") or value.get("label") or "").strip()
        aliases = split_values(value.get("aliases", []))
        return name == expected_name and aliases == ["Wohnzimmer", "Living"]
    return str(value or "").strip() == expected_name


def remove_generated_examples(path):
    p = pathlib.Path(path)
    if not p.exists():
        return False
    with p.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    if not isinstance(cfg, dict):
        return False

    changed = False
    rooms = cfg.get("rooms")
    if isinstance(rooms, dict):
        for room_id in list(rooms.keys()):
            if generated_example_room(room_id, rooms[room_id]):
                del rooms[room_id]
                changed = True
        cfg["rooms"] = rooms

    groups = cfg.get("groups")
    if isinstance(groups, dict):
        for group_name, expected_rooms in GENERATED_GROUPS.items():
            if group_name in groups and split_values(groups[group_name]) == expected_rooms:
                del groups[group_name]
                changed = True
        cfg["groups"] = groups

    if changed:
        with p.open("w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, sort_keys=False, allow_unicode=True)
    return changed


def test_calendar(path):
    cfg = load_config(path)
    results = []
    detected = {"rooms": {}, "groups": {}, "labels": {}}
    for cal in cfg.get("calendars", []):
        if not cal.get("enabled") or not cal.get("ics_url"):
            continue
        timeout = bounded_float(cal.get("timeout_seconds", 30), 30.0, 1.0, 120.0)
        if not valid_http_url(cal["ics_url"]):
            return {"ok": False, "calendars": results, "events": 0, "bytes": 0,
                    "detected": detected_as_lists(detected),
                    "error": f"Kalender '{cal.get('name', 'Kalender')}' hat keine gueltige HTTP(S)-URL"}
        req = urllib.request.Request(
            cal["ics_url"], headers={"User-Agent": "loxcode-caldav-ext/1.0.34"})
        user = cal.get("username") or ""
        password = cal.get("password") or ""
        if user and password:
            token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
            req.add_header("Authorization", f"Basic {token}")
        try:
            opener = urllib.request.build_opener(SameOriginRedirectHandler())
            with opener.open(req, timeout=timeout) as resp:
                data = resp.read(cfg["service"]["max_ics_bytes"] + 1)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            return {"ok": False, "calendars": results, "events": 0, "bytes": 0,
                    "detected": detected_as_lists(detected),
                    "error": f"Kalender '{cal.get('name', 'Kalender')}' nicht erreichbar ({type(exc).__name__})"}
        if len(data) > cfg["service"]["max_ics_bytes"]:
            return {"ok": False, "calendars": results, "events": 0, "bytes": 0,
                    "detected": detected_as_lists(detected),
                    "error": f"Kalender '{cal.get('name', 'Kalender')}' ist groesser als erlaubt"}
        text = data.decode("utf-8", errors="replace")
        merge_detected(detected, detect_calendar_labels(text))
        results.append({
            "name": cal.get("name", "Kalender"),
            "bytes": len(data),
            "events": text.count("BEGIN:VEVENT"),
        })
    return {
        "ok": bool(results),
        "calendars": results,
        "events": sum(r["events"] for r in results),
        "bytes": sum(r["bytes"] for r in results),
        "detected": detected_as_lists(detected),
        "error": "" if results else "Kein aktiver Kalender mit ICS-URL konfiguriert",
    }


def unfold_ics_lines(text):
    lines = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def decode_ics_value(value):
    value = str(value or "")
    value = value.replace("\\n", " ").replace("\\N", " ")
    value = value.replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    return re.sub(r"\s+", " ", value).strip()


def collect_ics_fields(text):
    values = []
    for line in unfold_ics_lines(text):
        upper = line.upper()
        if not (upper.startswith("SUMMARY") or upper.startswith("LOCATION") or upper.startswith("DESCRIPTION")):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key_name = key.split(";", 1)[0].upper()
        if key_name not in ("SUMMARY", "LOCATION", "DESCRIPTION"):
            continue
        decoded = decode_ics_value(value)
        if decoded:
            values.append((key_name.lower(), decoded))
    return values


def split_detectable_tokens(value):
    text = str(value or "")
    parts = [
        re.sub(r"\s+", " ", part).strip(" -_:\t")
        for part in re.split(r"[,;|/\\\\]+", text)
    ]
    parts = [part for part in parts if part]
    tokens = parts if len(parts) > 1 else [re.sub(r"\s+", " ", text).strip(" -_:\t")]
    for word in re.findall(r"\b[A-Za-zÄÖÜäöüß]+[A-Za-zÄÖÜäöüß0-9_-]*\d*\b", text):
        if detection_kind(word) != "labels" and word not in tokens:
            tokens.append(word)
    return [token for token in tokens if token]


def detection_kind(label):
    key = comparable_key(label)
    if re.fullmatch(r"raum\d+", key) or re.fullmatch(r"r\d+", key):
        return "rooms"
    if key.startswith("alle") or "gruppe" in key:
        return "groups"
    return "labels"


def display_detected_label(kind, label):
    key = comparable_key(label)
    if kind == "rooms":
        match = re.fullmatch(r"raum(\d+)", key)
        if match:
            return f"Raum{match.group(1)}"
    if kind == "groups":
        if key == "alle":
            return "Alle"
        if key == "alleoben":
            return "AlleOben"
        if key == "alleunten":
            return "AlleUnten"
    return str(label or "").strip()


def add_detected(target, kind, label, source):
    if not label or len(label) > 60:
        return
    if len(label) < 2:
        return
    key = comparable_key(label)
    if not key:
        return
    item = target[kind].setdefault(
        key, {"name": display_detected_label(kind, label), "count": 0, "sources": set()})
    item["count"] += 1
    item["sources"].add(source)


def detect_calendar_labels(text):
    detected = {"rooms": {}, "groups": {}, "labels": {}}
    for field, value in collect_ics_fields(text):
        if field == "description" and len(value) > 80:
            continue
        candidates = split_detectable_tokens(value)
        has_structured_candidate = any(
            detection_kind(candidate) != "labels" for candidate in candidates
        )
        seen = set()
        for candidate in candidates:
            label = candidate.strip()
            key = comparable_key(label)
            if not label or key in seen:
                continue
            seen.add(key)
            kind = detection_kind(label)
            if kind == "labels" and has_structured_candidate:
                continue
            add_detected(detected, kind, label, field)
    return detected


def merge_detected(target, source):
    for kind in ("rooms", "groups", "labels"):
        for label, item in source.get(kind, {}).items():
            display_name = item.get("name", label)
            key = comparable_key(display_name)
            if not key:
                continue
            current = target[kind].setdefault(
                key, {"name": display_detected_label(kind, display_name), "count": 0, "sources": set()})
            current["count"] += int(item.get("count", 0))
            current["sources"].update(item.get("sources", set()))


def detected_as_lists(detected):
    result = {}
    for kind in ("rooms", "groups", "labels"):
        items = []
        for label, item in detected.get(kind, {}).items():
            items.append({
                "name": item.get("name", label),
                "count": int(item.get("count", 0)),
                "sources": sorted(item.get("sources", [])),
            })
        items.sort(key=lambda entry: (-entry["count"], entry["name"].lower()))
        result[kind] = items[:50]
    return result


def main(argv):
    if len(argv) < 3:
        raise SystemExit(
            "usage: config_tool.py get|save|test|service|clean-examples <config-path>")
    command, path = argv[1], argv[2]
    if command == "get":
        print(json.dumps(mask_public(load_config(path)), ensure_ascii=False))
    elif command == "service":
        cfg = load_config(path)
        print(json.dumps(mask_public({"service": cfg.get("service", {})})["service"],
                         ensure_ascii=False))
    elif command == "save":
        payload = json.load(sys.stdin)
        print(json.dumps(mask_public(save_config(path, payload)), ensure_ascii=False))
    elif command == "test":
        print(json.dumps(test_calendar(path), ensure_ascii=False))
    elif command == "clean-examples":
        print(json.dumps({"changed": remove_generated_examples(path)}, ensure_ascii=False))
    else:
        raise SystemExit(f"unknown command: {command}")


if __name__ == "__main__":
    try:
        main(sys.argv)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
