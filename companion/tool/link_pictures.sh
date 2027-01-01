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
one small "en:me en:pc-off en:join-wifi en:bot-mod en:phone-stream fr:pc-off fr:join-wifi fr:bot-mod" "en:me en:pc-off en:join-wifi en:bot-mod en:phone-stream" iPhone-SE-3rd-generation iPhone-16e
one big "en:pc-off en:join-wifi en:bot-mod" "en:pc-off en:join-wifi en:bot-mod" iPhone-17-Pro-Max iPhone-16-Pro-Max
one pad "en:settings en:me en:pc-off en:join-wifi en:bot-mod" "en:pc-off en:join-wifi en:bot-mod" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
ls "$OUT"
