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
  xcrun simctl install "$D" /tmp/Acc.app; xcrun simctl privacy "$D" grant camera $ID; xcrun simctl launch "$D" $ID >/dev/null; sleep 25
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
one small "en:stream-pc en:stream-phone en:stream-live en:stream-off en:stream-screen en:mode en:while-live en:tiktok en:tiktok-saved en:tiktok-new-key en:tiktok-new-tile en:tiktok-no-pc en:tiktok-busy en:share en:me en:home-idle en:home en:no-pc en:no-pc-me fr:stream-pc fr:stream-phone fr:stream-live fr:stream-screen fr:tiktok fr:tiktok-new-key fr:tiktok-busy fr:me es:stream-pc es:stream-phone es:stream-live es:tiktok-new-key es:me" "en:stream-pc en:stream-phone en:stream-live en:tiktok-new-tile en:me en:no-pc" iPhone-SE-3rd-generation iPhone-16e
one pad "en:stream-pc en:stream-phone en:stream-live en:stream-off en:mode en:tiktok en:tiktok-new-key en:tiktok-busy en:while-live en:chat-more en:share en:me en:no-pc en:no-pc-me" "en:stream-pc en:stream-phone en:me" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
one big "en:stream-pc en:stream-phone en:stream-live en:me fr:stream-phone" "en:stream-phone" iPhone-17-Pro iPhone-16-Pro
ls "$OUT"
