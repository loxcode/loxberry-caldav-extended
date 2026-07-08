#!/usr/bin/env bash
# preupgrade.sh - backs up user config before LoxBerry replaces plugin files.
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
PCONFIG="$CONFIG_BASE/$PDIR"
BACKUP="$PTEMPPATH/config/$PDIR"

echo "<INFO> Sichere bestehende Konfiguration aus $PCONFIG"

if [ ! -d "$PCONFIG" ]; then
    echo "<INFO> Keine bestehende Konfiguration gefunden."
    exit 0
fi

mkdir -p "$BACKUP" || exit 1
cp -pR "$PCONFIG/." "$BACKUP/" || exit 1

echo "<OK> Konfiguration gesichert: $BACKUP"
exit 0
