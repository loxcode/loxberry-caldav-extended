#!/usr/bin/env bash
# Restart CalDAV Extended service. This script lives in
# <LBHOME>/bin/plugins/<folder>/restart.sh.
set -e

BIN="$(cd "$(dirname "$0")" && pwd)"
FOLDER="$(basename "$BIN")"
LBHOME="$(dirname "$(dirname "$(dirname "$BIN")")")"
CONFIG="$LBHOME/config/plugins/$FOLDER/config.yaml"
DATA="$LBHOME/data/plugins/$FOLDER"
LOGDIR="$LBHOME/log/plugins/$FOLDER"
LOG="$LOGDIR/service.log"
PID="$DATA/service.pid"
VENV="$DATA/venv"
PY="$VENV/bin/python"
GUNICORN="$VENV/bin/gunicorn"

mkdir -p "$DATA" "$LOGDIR"

if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 5242880 ]; then
    mv -f "$LOG" "$LOG.1"
fi

stop_service_pid() {
    candidate="$1"
    case "$candidate" in ''|*[!0-9]*) return 0 ;; esac
    kill -0 "$candidate" 2>/dev/null || return 0
    cmdline="$(tr '\0' ' ' < "/proc/$candidate/cmdline" 2>/dev/null || true)"
    case "$cmdline" in
        *gunicorn*"$BIN"*app:app*)
            kill "$candidate" 2>/dev/null || true
            for _ in 1 2 3 4 5 6 7 8 9 10; do
                kill -0 "$candidate" 2>/dev/null || return 0
                sleep 0.2
            done
            kill -KILL "$candidate" 2>/dev/null || true
            ;;
        *) echo "PID $candidate gehoert nicht zu CalDAV Extended; Prozess bleibt unangetastet." >&2 ;;
    esac
}

if [ -f "$PID" ]; then
    OLD_PID="$(cat "$PID" 2>/dev/null || true)"
    stop_service_pid "$OLD_PID"
    rm -f "$PID"
fi

# Alte Versionen hatten teilweise keine PID-Datei. Nur exakt auf diesen
# Plugin-Pfad passende Gunicorn-Master werden als Migration beendet.
for old_pid in $(pgrep -f "gunicorn.*$BIN.*app:app" 2>/dev/null || true); do
    stop_service_pid "$old_pid"
done

if [ ! -x "$GUNICORN" ]; then
    echo "Python-Umgebung fehlt: $VENV" >&2
    echo "Bitte Plugin-Installation pruefen oder postinstall.sh erneut ausfuehren." >&2
    exit 1
fi

if [ ! -f "$CONFIG" ]; then
    echo "Konfiguration fehlt: $CONFIG" >&2
    exit 1
fi

SERVICE_JSON="$("$PY" "$BIN/config_tool.py" service "$CONFIG")"
PORT="$(printf '%s' "$SERVICE_JSON" | "$PY" -c 'import json,sys; print(json.load(sys.stdin).get("port", 5000))')"
WORKERS="$(printf '%s' "$SERVICE_JSON" | "$PY" -c 'import json,sys; print(json.load(sys.stdin).get("gunicorn_workers", 1))')"
TIMEOUT="$(printf '%s' "$SERVICE_JSON" | "$PY" -c 'import json,sys; print(json.load(sys.stdin).get("gunicorn_timeout", 120))')"

CALDAV_CONFIG="$CONFIG" CALDAV_PORT="$PORT" "$GUNICORN" \
    --chdir "$BIN" \
    --bind "0.0.0.0:$PORT" \
    --workers "$WORKERS" \
    --timeout "$TIMEOUT" \
    --access-logfile /dev/null \
    --error-logfile "$LOG" \
    --pid "$PID" \
    --daemon \
    app:app

if ! "$PY" - "$PORT" <<'PY'
import json
import sys
import time
import urllib.request

port = sys.argv[1]
last_error = ""
for _ in range(20):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("service") != "caldav_extended_service":
            print(
                "Auf Port %s antwortet ein anderer Dienst: %s"
                % (port, data.get("service", "unbekannt")),
                file=sys.stderr,
            )
            sys.exit(1)
        if data.get("status") == "ok":
            sys.exit(0)
        last_error = "health status ist %r" % (data.get("status"),)
    except Exception as exc:
        last_error = str(exc)
    time.sleep(0.25)

print("Healthcheck fehlgeschlagen: %s" % last_error, file=sys.stderr)
sys.exit(1)
PY
then
    echo "Service konnte auf Port $PORT nicht korrekt gestartet werden." >&2
    echo "Pruefe, ob der Port bereits durch Docker oder einen anderen Dienst belegt ist." >&2
    tail -n 40 "$LOG" >&2 2>/dev/null || true
    exit 1
fi

echo "restarted on port $PORT (Log: $LOG)"
