#!/bin/bash
# Scratch, never merged: the account's pages on simulators.
OUT=$1; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
page() { echo "$2" > "$(xcrun simctl get_app_container "$1" $ID data)/tmp/page"; xcrun simctl launch --terminate-running-process "$1" $ID >/dev/null; }
one() {
  KIND=$1; DARK=$2; LIGHT=$3; shift 3; D=
  for w in "$@"; do
    T=$(xcrun simctl list devicetypes | grep -oE "com[^)]*\.$w" | head -1)
    [ -n "$T" ] && D=$(xcrun simctl create "$KIND" "$T" "$RT") && echo "$T on $RT" && break
  done
  [ -n "$D" ] || { echo "no $KIND"; return 1; }
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
  xcrun simctl install "$D" /tmp/Acc.app; xcrun simctl launch "$D" $ID >/dev/null; sleep 25
  if [ $KIND = big ]; then
    page "$D" "en keep-write"; sleep 10; echo "-- Keychain"; cat "$(xcrun simctl get_app_container "$D" $ID data)/tmp/said"
    xcrun simctl terminate "$D" $ID; xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Acc.app
    xcrun simctl launch "$D" $ID >/dev/null; sleep 6
    page "$D" "en keep-read"; sleep 10; echo "-- after deleting the app and putting it back"; cat "$(xcrun simctl get_app_container "$D" $ID data)/tmp/said"
  fi
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    [ $look = dark ] && P=$DARK || P=$LIGHT
    for p in $P; do
      page "$D" "${p%%:*} ${p#*:}"; sleep 12
      xcrun simctl io "$D" screenshot /tmp/s.png >/dev/null 2>&1
      sips -s format jpeg -s formatOptions 85 /tmp/s.png --out "$OUT/$KIND-$look-${p/:/-}.jpg" >/dev/null
    done
  done
  xcrun simctl shutdown "$D"
}
ALL="en:me-out en:intro en:scan en:wait en:me-in en:account en:backup en:pcbackups en:security en:devices en:privacy en:delete-two en:delete-typed en:deleting en:deleted"
LIGHT="en:me-in en:scan en:account en:backup en:devices en:delete-two"
one big "$ALL" "$LIGHT" iPhone-17-Pro-Max iPhone-16-Pro-Max
one small "$ALL fr:account fr:backup fr:delete-typed es:devices" "en:account" iPhone-SE-3rd-generation iPhone-16e
one ipad "$ALL" "$LIGHT" iPad-Pro-13-inch-M5-12GB iPad-Pro-13-inch-M5 iPad-Pro-13-inch-M4-8GB
ls "$OUT"
