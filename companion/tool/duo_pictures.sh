#!/bin/bash
# Scratch, never merged: every tab of the new design on an iPhone Duo (closed, open, open upright), two iPhones and an iPad.
OUT=$1; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
HUB=$(find "$(xcode-select -p)/.." -maxdepth 5 -iname "*Device*Hub*.app" 2>/dev/null | head -1); echo "hub: $HUB"
swiftc "$(dirname "$0")/hold.swift" -o /tmp/hold
press() { # a button under the phone in Device Hub. Its window has no names to look for, so by place (1024x768 screen)
  osascript -e 'tell application "DeviceHub" to activate' 2>/dev/null || open "$HUB"; sleep 1
  case $1 in half) X=708;; open) X=743;; turn) X=638;; esac
  /tmp/hold $X 680 0.1; sleep 10; screencapture -x "$OUT/hub-$1.png"
}
tabs() { # name display
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    for tab in home chat deck share me; do
      xcrun simctl launch --terminate-running-process "$D" $ID >/dev/null; sleep 7
      xcrun simctl io "$D" screenshot ${2:+--display=$2} "$OUT/$1-$tab-$look.png" 2>&1 | grep -v Wrote
    done
  done
}
make() { # name, device type to look for
  T=$(xcrun simctl list devicetypes | grep -E "$2" | tail -1 | sed -E 's/.*\((com[^)]*)\).*/\1/'); [ -z "$T" ] && { echo "no $2"; return 1; }
  D=$(xcrun simctl create "$1" "$T") || return 1
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1; xcrun simctl install "$D" /tmp/Home.app
}
put() { xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" "$1"; }  # (a new install starts at Home again)
sizes() { put /tmp/Demo.app; xcrun simctl launch "$D" $ID; sleep 7; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-$1-sizes.png"; put /tmp/Home.app; }
make duo "Duo" || exit 1
open "$HUB"; sleep 25; screencapture -x "$OUT/hub.png"
press open; sizes open; tabs duo-open 3
press half; sizes half; xcrun simctl launch "$D" $ID; sleep 7; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-half-home.png"
press open; press turn; sizes upright; put /tmp/Home.app; tabs duo-upright 3
xcrun simctl shutdown "$D"
ls "$OUT"
