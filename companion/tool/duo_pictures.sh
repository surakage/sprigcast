#!/bin/bash
# Scratch, never merged: the app's first screen on both iPhone Duo displays and on two iPads.
OUT=$1; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
xcrun devicehubctl --help 2>&1 | head -60; for c in $(xcrun devicehubctl --help 2>&1 | awk '/SUBCOMMANDS/{f=1;next} f&&NF{print $1}' | head -15); do echo "== $c"; xcrun devicehubctl "$c" --help 2>&1 | head -40; done
pics() { # name
  for d in $(xcrun simctl io "$D" screenshot /tmp/x.png 2>&1 | sed -nE 's/.*--display=([0-9]+).*/\1/p'); do
    xcrun simctl io "$D" screenshot --display="$d" "$OUT/$1-display$d.png" 2>&1 | tail -1
  done
  [ -f /tmp/x.png ] && mv /tmp/x.png "$OUT/$1.png"
}
for want in Duo "iPad Pro 13" "iPad mini"; do
  T=$(xcrun simctl list devicetypes | grep "$want" | tail -1 | sed -E 's/.*\((com[^)]*)\).*/\1/'); [ -z "$T" ] && { echo "no $want"; continue; }
  n=$(echo "$want" | tr ' ' '-'); D=$(xcrun simctl create "$n" "$T") || continue
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
  xcrun simctl install "$D" /tmp/Demo.app; xcrun simctl launch "$D" $ID; sleep 12; pics "$n-sizes"; xcrun simctl terminate "$D" $ID
  xcrun simctl install "$D" build/ios/iphonesimulator/Runner.app
  for look in light dark; do
    xcrun simctl ui "$D" appearance $look
    xcrun simctl launch --terminate-running-process "$D" $ID; sleep 20; pics "$n-$look"
  done
  xcrun simctl shutdown "$D"
done
ls "$OUT"
