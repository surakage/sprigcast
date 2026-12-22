#!/bin/bash
# Scratch, never merged: the lock screen card and the app's first screen on two simulators, dark and light.
OUT=$1; mkdir -p "$OUT"
ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
echo "$RT"; xcrun simctl list devicetypes | grep iPhone | tail -12
keys() { osascript -e 'tell application "Simulator" to activate' -e 'delay 1' -e "tell application \"System Events\" to $1" || echo "keys refused: $1"; }
shot() { sleep "${2:-3}"; xcrun simctl io "$D" screenshot "$OUT/$1.png"; }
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
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    for state in fresh phone stale; do
      S=600; P=0; [ $state = stale ] && S=15; [ $state = phone ] && P=1
      SIMCTL_CHILD_STALE=$S SIMCTL_CHILD_PHONE=$P xcrun simctl launch --terminate-running-process "$D" $ID
      shot "$kind-$look-$state-app" 9
      keys 'keystroke "h" using {command down, shift down}'
      [ $kind = big ] && [ $state = fresh ] && shot "$kind-$look-island" 3
      [ $state = stale ] && sleep 20
      keys 'keystroke "l" using command down'; shot "$kind-$look-$state-lock1" 3
      keys 'keystroke "h" using {command down, shift down}'; shot "$kind-$look-$state-lock2" 2
      keys 'keystroke "h" using {command down, shift down}'; sleep 2
    done
  done
  xcrun simctl terminate "$D" $ID; xcrun simctl uninstall "$D" $ID; xcrun simctl install "$D" /tmp/Real.app
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    xcrun simctl launch --terminate-running-process "$D" $ID; shot "$kind-$look-realapp" 14
  done
  xcrun simctl shutdown "$D"
done
ls "$OUT"
