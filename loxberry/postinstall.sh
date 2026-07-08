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

if [ "${CALDAV_SKIP_PIP_INSTALL:-0}" = "1" ]; then
    echo "<INFO> Python-Dependency-Installation uebersprungen."
    exit 0
fi

if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV" || exit 1
fi

"$VENV/bin/python" -m pip install --upgrade pip wheel || exit 1
"$VENV/bin/python" -m pip install -r "$PBIN/requirements.txt" || exit 1

echo "<OK> Python-Dependencies installiert: $VENV"
exit 0
