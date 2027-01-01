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
one small "en:me en:pc-off en:join-wifi en:blocked en:settings en:phone-stream en:bot-mod en:ban fr:pc-off fr:blocked fr:bot-mod fr:ban" "en:pc-off en:join-wifi en:blocked en:settings en:phone-stream en:bot-mod en:ban" iPhone-SE-3rd-generation iPhone-16e
one pad "en:me en:pc-off en:join-wifi en:blocked en:me-settings en:me-stream en:bot-mod en:ban" "en:me en:pc-off en:join-wifi en:blocked en:me-settings en:me-stream en:bot-mod en:ban" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
ls "$OUT"
