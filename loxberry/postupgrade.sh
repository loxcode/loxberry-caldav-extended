#!/usr/bin/env bash
# postupgrade.sh - restores user config after postinstall has run.
PTEMPDIR="${1:-}"
PSHNAME="${2:-caldav_extended_service}"
PDIR="${3:-$PSHNAME}"
LBHOME="${5:-${LBHOMEDIR:-/opt/loxberry}}"
PTEMPPATH="${6:-}"

if [ -z "$PDIR" ]; then
    PDIR="caldav_extended_service"
fi
if [ -z "$PTEMPPATH" ]; then
    if [ -n "$PTEMPDIR" ]; then
        PTEMPPATH="/tmp/${PTEMPDIR}_upgrade"
    else
        PTEMPPATH="/tmp/caldav_extended_service_upgrade"
    fi
fi

CONFIG_BASE="${LBPCONFIG:-$LBHOME/config/plugins}"
BIN_BASE="${LBPBIN:-$LBHOME/bin/plugins}"
DATA_BASE="${LBPDATA:-$LBHOME/data/plugins}"
PCONFIG="$CONFIG_BASE/$PDIR"
PBIN="$BIN_BASE/$PDIR"
PDATA="$DATA_BASE/$PDIR"
VENV="$PDATA/venv"
BACKUP="$PTEMPPATH/config/$PDIR"

mkdir -p "$PCONFIG" || exit 1

if [ -d "$BACKUP" ]; then
    cp -pR "$BACKUP/." "$PCONFIG/" || exit 1
    echo "<OK> Bestehende Konfiguration wiederhergestellt: $PCONFIG"
elif [ ! -f "$PCONFIG/config.yaml" ] && [ -f "$PBIN/config.default.yaml" ]; then
    cp "$PBIN/config.default.yaml" "$PCONFIG/config.yaml" || exit 1
    echo "<INFO> Keine Backup-Konfiguration gefunden; Standard-Konfiguration angelegt."
else
    echo "<OK> Keine Backup-Konfiguration gefunden; vorhandene Konfiguration beibehalten."
fi

chmod +x "$PBIN/restart.sh" "$PBIN/config_tool.py" 2>/dev/null
chown -R loxberry:loxberry "$PCONFIG" "$PDATA" 2>/dev/null || true
chmod 0700 "$PCONFIG" 2>/dev/null || true
chmod 0600 "$PCONFIG/config.yaml" 2>/dev/null || true

if [ -n "$PTEMPPATH" ] && [ -d "$PTEMPPATH" ]; then
    SAFE_TEMP="$(realpath -m "$PTEMPPATH" 2>/dev/null || true)"
    case "$SAFE_TEMP" in
        /tmp/*|/var/tmp/*) rm -rf "$SAFE_TEMP" ;;
        *) echo "<INFO> Temp-Ordner wird aus Sicherheitsgruenden nicht geloescht: $PTEMPPATH" ;;
    esac
fi

exit 0
