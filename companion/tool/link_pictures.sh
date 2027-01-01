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
      xcrun simctl io "$D" screenshot /tmp/s.png >/dev/null 2>&1
      sips -s format jpeg -s formatOptions 85 /tmp/s.png --out "$OUT/$KIND-$look-${p/:/-}.jpg" >/dev/null
    done
  done
  xcrun simctl shutdown "$D"
}
ALL="en:home en:deck en:hold-end en:hold-record en:my-pc en:pc-offline en:off en:away en:away-deck en:away-chat en:away-list en:on-air en:move en:move-nokeys en:moving"
SMALL="fr:home fr:deck fr:hold-end fr:hold-record fr:my-pc fr:pc-offline fr:off fr:away fr:away-deck fr:away-chat fr:away-list fr:on-air fr:move fr:move-nokeys fr:moving es:off es:away es:away-list es:move es:moving"
LIGHT="en:home en:deck en:hold-end en:pc-offline en:off en:away en:away-list en:move"
one big "$ALL" "$LIGHT" iPhone-17-Pro-Max iPhone-16-Pro-Max
one small "$SMALL" "" iPhone-SE-3rd-generation iPhone-16e
one pad "$ALL" "" iPad-Pro-13-inch-M4-8GB iPad-Pro-13-inch-M5
ls "$OUT"
