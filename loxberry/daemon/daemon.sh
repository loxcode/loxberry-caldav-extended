#!/usr/bin/env bash
# LoxBerry starts this script at boot as root.
LBHOME="${LBHOMEDIR:-/opt/loxberry}"
BIN=""
for candidate in "$LBHOME/bin/plugins/caldav_extended_service" "$LBHOME"/bin/plugins/caldav_extended_service_*; do
  [ -d "$candidate" ] || continue
  folder=$(basename "$candidate")
  [ -f "$LBHOME/config/plugins/$folder/config.yaml" ] || continue
  BIN="$candidate"
  break
done
[ -n "$BIN" ] || { echo "caldav_extended_service: bin-Ordner nicht gefunden"; exit 0; }
FOLDER=$(basename "$BIN")
CONFIG="$LBHOME/config/plugins/$FOLDER/config.yaml"
[ -f "$CONFIG" ] || { echo "caldav_extended_service: keine config.yaml - Dienst nicht gestartet"; exit 0; }

mkdir -p "$LBHOME/log/plugins/$FOLDER" "$LBHOME/data/plugins/$FOLDER"
chown -R loxberry:loxberry "$LBHOME/log/plugins/$FOLDER" "$LBHOME/data/plugins/$FOLDER" 2>/dev/null || true

su loxberry -s /bin/bash -c "bash '$BIN/restart.sh'"
exit 0
