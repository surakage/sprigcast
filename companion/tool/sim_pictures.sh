#!/bin/bash
# Scratch, never merged: the lock screen card and the app's first screen on two simulators, dark and light.
OUT=$1; mkdir -p "$OUT"
ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
echo "$RT"; xcrun simctl list devicetypes | grep iPhone | tail -12
keys() { osascript -e 'tell application "Simulator" to activate' -e 'delay 1' -e "tell application \"System Events\" to $1" || echo "keys refused: $1"; }
shot() { sleep "${2:-3}"; xcrun simctl io "$D" screenshot "$OUT/$1.png"; }
swiftc "$(dirname "$0")/drag.swift" -o /tmp/drag
defaults write com.apple.iphonesimulator ShowChrome -bool false  # the window is then only its title bar and the screen
# pulls the lock screen down over the Home Screen: the card in full brightness, on phones with and without always-on
cover() {
  R=$(osascript -e 'tell application "Simulator" to activate' -e 'tell application "System Events" to tell process "Simulator" to get {position, size} of window 1')
  xcrun simctl io "$D" screenshot /tmp/now.png >/dev/null 2>&1
  read -r PW PH <<< "$(sips -g pixelWidth -g pixelHeight /tmp/now.png | awk '/pixel/{print $2}' | tr '\n' ' ')"
  P=$(python3 -c "
x,y,w,h=map(int,'$R'.split(','))
s=w*$PH/$PW; top=y+h-s
print(x+w*.2, top+3, x+w*.2, top+s*.85)")
  echo "window $R, drag $P"; /tmp/drag $P; sleep 2
  xcrun simctl io "$D" screenshot "$OUT/$1.png"; screencapture -x "$OUT/desktop-$1.png"
}
for kind in big small; do
  T=$(xcrun simctl list devicetypes -j | python3 -c "
import json,sys
ids=[d['identifier'] for d in json.load(sys.stdin)['devicetypes']]
want=['iPhone-17-Pro-Max','iPhone-16-Pro-Max'] if '$kind'=='big' else ['iPhone-SE-3rd-generation','iPhone-16e']
print(next(i for w in want for i in ids if i.endswith(w)))")
  D=$(xcrun simctl create "$kind" "$T" "$RT") || continue
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b >/dev/null
  open -a Simulator --args -CurrentDeviceUDID "$D"; sleep 15
  xcrun simctl install "$D" /tmp/Demo.app
  for turn in dark-fresh dark-phone dark-stale light-fresh; do
    xcrun simctl ui "$D" appearance "${turn%-*}"
    xcrun simctl launch --terminate-running-process "$D" $ID; sleep 9
    keys 'keystroke "h" using {command down, shift down}'; sleep 2
    # iOS turns a card old about 2 minutes after its last word at the earliest, however short staleAfter is
    [ $turn = dark-stale ] && sleep 150
    cover "$kind-$turn-bright"
    keys 'keystroke "h" using {command down, shift down}'; sleep 2
  done
  xcrun simctl shutdown "$D"
done
ls "$OUT"
