#!/usr/bin/env bash
# postinstall.sh - runs after plugin files are copied on install and update.
PSHNAME="${2:-caldav_extended_service}"
PDIR="${3:-$PSHNAME}"
LBHOME="${5:-${LBHOMEDIR:-/opt/loxberry}}"

if [ -z "$PDIR" ]; then
    PDIR="caldav_extended_service"
fi

CONFIG_BASE="${LBPCONFIG:-$LBHOME/config/plugins}"
BIN_BASE="${LBPBIN:-$LBHOME/bin/plugins}"
DATA_BASE="${LBPDATA:-$LBHOME/data/plugins}"
PCONFIG="$CONFIG_BASE/$PDIR"
PBIN="$BIN_BASE/$PDIR"
PDATA="$DATA_BASE/$PDIR"
VENV="$PDATA/venv"

mkdir -p "$PCONFIG" "$PDATA"

if [ ! -f "$PCONFIG/config.yaml" ]; then
    cp "$PBIN/config.default.yaml" "$PCONFIG/config.yaml" || exit 1
    echo "<INFO> Standard-Konfiguration angelegt: $PCONFIG/config.yaml"
else
    echo "<OK> Bestehende Konfiguration beibehalten: $PCONFIG/config.yaml"
fi

chmod +x "$PBIN/restart.sh" "$PBIN/config_tool.py" 2>/dev/null
chown -R loxberry:loxberry "$PCONFIG" "$PDATA" 2>/dev/null || true
chmod 0700 "$PCONFIG" 2>/dev/null || true
chmod 0600 "$PCONFIG/config.yaml" 2>/dev/null || true

if [ "${CALDAV_SKIP_PIP_INSTALL:-0}" = "1" ]; then
    echo "<INFO> Python-Dependency-Installation uebersprungen."
    exit 0
fi

python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' || {
    echo "<ERROR> CalDAV Extended benoetigt Python 3.9 oder neuer." >&2
    exit 1
}

if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV" || exit 1
fi

REQ_HASH="$(sha256sum "$PBIN/requirements.txt" | awk '{print $1}')"
STAMP="$VENV/.requirements.sha256"
if [ -f "$STAMP" ] && [ "$(cat "$STAMP")" = "$REQ_HASH" ] \
   && "$VENV/bin/python" -c 'import flask, icalendar, yaml, recurring_ical_events, gunicorn' 2>/dev/null; then
    echo "<OK> Python-Abhaengigkeiten sind bereits aktuell."
    chown -R loxberry:loxberry "$PDATA" 2>/dev/null || true
    exit 0
fi

"$VENV/bin/python" -m pip install --disable-pip-version-check --no-cache-dir \
    -r "$PBIN/requirements.txt" || exit 1
printf '%s\n' "$REQ_HASH" > "$STAMP"

chown -R loxberry:loxberry "$PDATA" 2>/dev/null || true

echo "<OK> Python-Dependencies installiert: $VENV"
exit 0
