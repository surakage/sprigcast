#!/bin/bash
# Scratch, never merged: the Deck on simulators.
OUT=$1; mkdir -p "$OUT"; git rev-parse HEAD > "$OUT/built-from.txt"; ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
one() {
  KIND=$1; PAGES=$2; shift 2; D=
  for w in "$@"; do
    T=$(xcrun simctl list devicetypes | grep -oE "com[^)]*\.$w" | head -1)
    [ -n "$T" ] && D=$(xcrun simctl create "$KIND" "$T" "$RT") && echo "$T on $RT" && break
  done
  [ -n "$D" ] || { echo "no $KIND"; return 1; }
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
  xcrun simctl install "$D" /tmp/Deck.app; xcrun simctl launch "$D" $ID >/dev/null; sleep 25
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    for p in $PAGES; do
      L=${p%%-*}; W=${p#*-}
      [ $look = light ] && [ $L != en ] && continue
      echo "$L $W" > "$(xcrun simctl get_app_container "$D" $ID data)/tmp/page"
      xcrun simctl launch --terminate-running-process "$D" $ID >/dev/null; sleep 13
      xcrun simctl io "$D" screenshot "/tmp/s.png" >/dev/null 2>&1
      sips -s format jpeg -s formatOptions 85 /tmp/s.png --out "$OUT/$KIND-$look-$p.jpg" >/dev/null
    done
  done
  xcrun simctl shutdown "$D"
}
ALL="en-keys es-keys fr-keys en-side es-side fr-side en-chat fr-chat en-sidechat"
one small "$ALL" iPhone-SE-3rd-generation iPhone-16e
one big "$ALL" iPhone-17-Pro-Max iPhone-16-Pro-Max
one ipad "en-keys es-keys fr-keys en-chat" iPad-Pro-13-inch-M5-12GB iPad-Pro-13-inch-M5 iPad-Pro-13-inch-M4-8GB
ls "$OUT"
