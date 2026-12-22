#!/bin/bash
# Scratch, never merged: every tab of the new design on an iPhone Duo (closed, open, open upright), two iPhones and an iPad.
OUT=$1; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
HUB=$(find "$(xcode-select -p)/.." -maxdepth 5 -iname "*Device*Hub*.app" 2>/dev/null | head -1); echo "hub: $HUB"
press() { # a button in Device Hub, by its name
  osascript - "$1" <<'AS'
on run argv
  set want to item 1 of argv
  tell application "System Events"
    set p to first process whose name contains "DeviceHub" or name contains "Device Hub"
    set frontmost of p to true
    delay 1
    set seen to ""
    repeat with w in windows of p
      repeat with e in (entire contents of w)
        try
          if role of e is in {"AXButton", "AXRadioButton", "AXMenuButton", "AXCheckBox"} then
            set n to ((description of e) as text) & "/" & ((name of e) as text) & "/" & ((help of e) as text)
            set seen to seen & n & " | "
            if (description of e) is want or (name of e) is want or (help of e) is want then
              click e
              return "pressed " & want
            end if
          end if
        end try
      end repeat
    end repeat
    return "no " & want & " among: " & seen
  end tell
end run
AS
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
xcrun simctl list devicetypes | grep -E "iPhone|iPad" | tail -30
if make duo "Duo"; then
  tabs duo-closed 1
  [ -n "$HUB" ] && open "$HUB"; sleep 25; screencapture -x "$OUT/hub.png"
  press "Open"; sleep 12; screencapture -x "$OUT/hub-open.png"
  xcrun simctl launch --terminate-running-process "$D" $ID; sleep 6; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-first-open.png"
  xcrun simctl install "$D" /tmp/Demo.app; xcrun simctl launch "$D" $ID; sleep 6; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-open-sizes.png"
  press "Partially Open"; sleep 12; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-half-sizes.png"
  xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Home.app
  xcrun simctl launch "$D" $ID; sleep 7; xcrun simctl io "$D" screenshot --display=3 "$OUT/duo-half-home.png"
  press "Open"; sleep 10; xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Home.app; tabs duo-open 3
  press "Rotate Right"; sleep 6; xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Home.app; tabs duo-upright 3
  xcrun simctl shutdown "$D"
fi
make big "iPhone 1[78] Pro Max" && tabs big && xcrun simctl shutdown "$D"
make small "iPhone (SE \(3rd|1[67]e)" && tabs small && xcrun simctl shutdown "$D"
make ipad "iPad Pro 13" && tabs ipad && xcrun simctl shutdown "$D"
ls "$OUT"
