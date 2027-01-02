#!/bin/bash
# Scratch, never merged: the account's pages on simulators.
OUT=$1; mkdir -p "$OUT"; ID=com.slothbloom.sprigcastCompanion
RT=$(xcrun simctl list runtimes -j | python3 -c "import json,sys;print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['platform']=='iOS' and r['isAvailable']][-1])")
page() { echo "$2" > "$(xcrun simctl get_app_container "$1" $ID data)/tmp/page"; xcrun simctl launch --terminate-running-process "$1" $ID >/dev/null; }
one() {
  local KIND=$1 DARK=$2 LIGHT=$3 D=; shift 3
  for w in "$@"; do
    T=$(xcrun simctl list devicetypes | grep -oE "com[^)]*\.$w" | head -1)
    [ -n "$T" ] && D=$(xcrun simctl create "$KIND" "$T" "$RT") && echo "$T on $RT" && break
  done
  [ -n "$D" ] || { echo "no $KIND"; return 1; }
  xcrun simctl boot "$D"; xcrun simctl bootstatus "$D" -b | tail -1
  xcrun simctl install "$D" "${APP:-/tmp/Acc.app}"; xcrun simctl privacy "$D" grant camera $ID; xcrun simctl launch "$D" $ID >/dev/null; sleep 25
  for look in dark light; do
    xcrun simctl ui "$D" appearance $look
    [ $look = dark ] && P=$DARK || P=$LIGHT
    for p in $P; do
      page "$D" "${p%%:*} ${p#*:}"; sleep 9
      xcrun simctl io "$D" screenshot /tmp/s-$KIND.png >/dev/null 2>&1
      sips -s format jpeg -s formatOptions 85 /tmp/s-$KIND.png --out "$OUT/$KIND-$look-${p/:/-}.jpg" >/dev/null
    done
  done
  xcrun simctl shutdown "$D"
}
one small "en:stream-screen en:stream-phone en:stream-pc en:tiktok-new-tile fr:stream-screen es:stream-screen" "en:stream-screen" iPhone-SE-3rd-generation iPhone-16e
one pad "en:stream-phone en:stream-pc en:stream-live en:me en:no-pc en:no-pc-me en:tiktok-new-tile" "en:stream-phone en:stream-pc en:no-pc" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
# sideways: simctl can't turn an iPad, so a copy of the app that only knows landscape
cp -R /tmp/Acc.app /tmp/Wide.app; P=/tmp/Wide.app/Info.plist; B=/usr/libexec/PlistBuddy
$B -c "Delete :UISupportedInterfaceOrientations~ipad" $P; $B -c "Add :UISupportedInterfaceOrientations~ipad array" -c "Add :UISupportedInterfaceOrientations~ipad:0 string UIInterfaceOrientationLandscapeRight" $P
$B -c "Delete :UIRequiresFullScreen" $P; $B -c "Add :UIRequiresFullScreen bool true" $P
codesign -f -s - --preserve-metadata=entitlements /tmp/Wide.app
APP=/tmp/Wide.app one wide "en:stream-phone en:stream-pc en:stream-live en:me en:no-pc en:no-pc-me" "en:stream-phone" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
ls "$OUT"
