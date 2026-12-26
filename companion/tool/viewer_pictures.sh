#!/bin/bash
# Scratch, never merged: the viewer's pages, the places' real sign-in pages (nobody signs in) and the real app's first screen.
OUT=$1; mkdir -p "$OUT"; git rev-parse HEAD > "$OUT/built-from.txt"; ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
one() {
  KIND=$1; shift; D=
  for w in "$@"; do
    T=$(xcrun simctl list devicetypes | grep -oE "com[^)]*\.$w" | head -1)
    [ -n "$T" ] && D=$(xcrun simctl create "$KIND" "$T" "$RT") && echo "$T on $RT" && break
  done
  [ -n "$D" ] || { echo "no $KIND"; return 1; }
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
  shot() { xcrun simctl io "$D" screenshot "/tmp/$KIND.png" >/dev/null 2>&1 && sips -s format jpeg -s formatOptions 85 "/tmp/$KIND.png" --out "$OUT/$KIND-$1.jpg" >/dev/null; }
  page() { echo "$1" > "$(xcrun simctl get_app_container "$D" $ID data)/tmp/page"; xcrun simctl launch --terminate-running-process "$D" $ID >/dev/null; sleep "$2"; }
  xcrun simctl ui "$D" appearance dark
  xcrun simctl install "$D" /tmp/Real.app; xcrun simctl launch "$D" $ID >/dev/null; sleep 20; shot "realapp-dark"
  xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Viewer.app
  page welcome 12
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    P="welcome signin starter partner moves watching switch critters critter stream nobody caught bag shop buy hurt delete"
    [ $look = light ] && P="welcome partner critters stream caught bag"
    for p in $P; do page "$p" 8; shot "$p-$look"; done
  done
  xcrun simctl ui "$D" appearance dark
  for s in twitch kick; do page "real-$s" 13; shot "real-$s"; sleep 12; shot "real-$s-after-cancel"; done
  xcrun simctl shutdown "$D"
}
one small iPhone-SE-3rd-generation iPhone-16e
one big iPhone-17-Pro-Max iPhone-16-Pro-Max
one ipad iPad-Pro-13-inch-M5-12GB iPad-Pro-13-inch-M5 iPad-Pro-13-inch-M4-8GB
ls "$OUT"
