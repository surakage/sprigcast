#!/bin/bash
# Scratch, never merged: every tab of the flat look, the launch screen and the real app's first screen on one simulator.
OUT=$1; KIND=$2; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
case $KIND in big) W="iPhone-17-Pro-Max iPhone-16-Pro-Max";; small) W="iPhone-SE-3rd-generation iPhone-16e";; ipad) W="iPad-Pro-13-inch-M5-12GB iPad-Pro-13-inch-M5 iPad-Pro-13-inch-M4-8GB";; esac
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
make() {
  for w in $W; do
    T=$(xcrun simctl list devicetypes | grep -oE "com[^)]*\.$w" | head -1)
    [ -n "$T" ] && D=$(xcrun simctl create "$KIND" "$T" "$RT") && echo "$T on $RT" && return 0
  done
  xcrun simctl list devicetypes; return 1
}
make || exit 1
xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
shot() { xcrun simctl io "$D" screenshot "/tmp/one.png" >/dev/null 2>&1 && sips -s format jpeg -s formatOptions 85 /tmp/one.png --out "$OUT/$KIND-$1.jpg" >/dev/null; }
for look in dark light; do
  xcrun simctl ui "$D" appearance $look
  xcrun simctl uninstall "$D" $ID 2>/dev/null; xcrun simctl install "$D" /tmp/Real.app
  xcrun simctl launch "$D" $ID >/dev/null &
  for n in 1 2 3 4 5; do shot "launch$n-$look"; done
  wait $!; sleep 12; shot "first-$look"
  xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Home.app
  for tab in home chat deck share me; do
    xcrun simctl launch --terminate-running-process "$D" $ID >/dev/null; sleep 9; shot "$tab-$look"
  done
done
ls "$OUT"
