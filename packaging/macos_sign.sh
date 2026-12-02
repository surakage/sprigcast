#!/usr/bin/env bash
# Signs SprigCast.app with the Developer ID Application certificate and has Apple notarize it, so macOS opens it
# without the "can't be opened" warning. build_unix.sh runs this when MACOS_SIGN_IDENTITY is set; the workflow
# (desktop-builds.yml) puts the certificate in a keychain of its own and passes the notary API key.
#
#   macos_sign.sh <SprigCast.app>
#   macos_sign.sh <SprigCast-....dmg>    the disk image around the (already signed) app: signed, notarized, stapled
#
# Needs: MACOS_SIGN_IDENTITY (the certificate's name, "Developer ID Application: ... (TEAMID)", or its SHA-1), and for
# notarizing NOTARY_KEY_FILE (the .p8 key), NOTARY_KEY_ID and NOTARY_ISSUER. Without the notary values the app
# is signed only (macOS still warns once).
set -euo pipefail

app="$1"
here="$(cd "$(dirname "$0")" && pwd)"
entitlements="$here/unix/entitlements.plist"
identity="$MACOS_SIGN_IDENTITY"
sign=(codesign --force --timestamp --options runtime --entitlements "$entitlements" --sign "$identity")

# Notarize and staple, so the first open works even offline. Apple usually answers in minutes, but a new
# developer account's first submissions can take hours: after NOTARY_WAIT_MINUTES (20) the download ships
# signed but not stapled. Gatekeeper then asks Apple online, which passes once Apple has finished.
#   notarize <file to send> <what to staple> <spctl check...>
notarize() {
  local send="$1" target="$2"
  shift 2
  if [ -z "${NOTARY_KEY_FILE:-}" ] || [ -z "${NOTARY_KEY_ID:-}" ] || [ -z "${NOTARY_ISSUER:-}" ]; then
    echo "no notary key: signed only, not notarized"
    return 0
  fi
  local auth=(--key "$NOTARY_KEY_FILE" --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER")
  json() { /usr/bin/python3 -c 'import json, sys; print(json.load(sys.stdin).get(sys.argv[1], ""))' "$1"; }
  local sent id status minute
  sent="$(xcrun notarytool submit "$send" "${auth[@]}" --output-format json)" || { echo "$sent"; echo "couldn't send $(basename "$target") to Apple" >&2; exit 1; }
  echo "$sent"
  id="$(printf '%s' "$sent" | json id)"
  [ -n "$id" ] || { echo "Apple gave no submission id" >&2; exit 1; }
  status="In Progress"
  for minute in $(seq 1 "${NOTARY_WAIT_MINUTES:-20}"); do
    sleep 60
    status="$(xcrun notarytool info "$id" "${auth[@]}" --output-format json 2>/dev/null | json status || true)"
    echo "Apple, after $minute min: ${status:-no answer}"
    [ "$status" = "In Progress" ] || [ -z "$status" ] || break
  done
  case "$status" in
    Accepted)
      xcrun stapler staple "$target"
      xcrun stapler validate "$target"
      spctl --assess --verbose=2 "$@" "$target"
      echo "notarized and stapled: $(basename "$target")"
      ;;
    "In Progress" | "")
      echo "::warning::Apple is still checking $(basename "$target") (submission $id). It is signed; macOS accepts it once Apple finishes, but this download isn't stapled."
      ;;
    *)
      xcrun notarytool log "$id" "${auth[@]}" || true
      echo "Apple didn't accept $(basename "$target") for notarizing ($status)" >&2
      exit 1
      ;;
  esac
}

# A disk image: the app inside was signed and notarized first, so the image itself only needs its own
# signature and ticket (Gatekeeper checks it when it is opened from Downloads).
if [[ "$app" == *.dmg ]]; then
  codesign --force --timestamp --sign "$identity" "$app"
  codesign --verify --strict --verbose=2 "$app"
  echo "signed $(basename "$app") as $identity"
  notarize "$app" "$app" --type open --context context:primary-signature
  exit 0
fi

# Paths under Contents/Resources, deepest first, NUL-separated: "files" lists every Mach-O file (by its magic
# bytes), "bundles" every .framework and .app. Python, since the Mac's own awk and cut can't handle
# NUL-separated lists.
deepest_first() {
  /usr/bin/python3 - "$app/Contents/Resources" "$1" <<'PY'
import os, sys
root, kind = sys.argv[1], sys.argv[2]
THIN = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce"}
FAT = {b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}
found = []
for d, dirs, files in os.walk(root):
    if kind == "bundles":
        found += [os.path.join(d, n) for n in dirs
                  if n.endswith((".framework", ".app")) and not os.path.islink(os.path.join(d, n))]
        continue
    for n in files:
        p = os.path.join(d, n)
        if os.path.islink(p):
            continue
        try:
            with open(p, "rb") as f:
                head = f.read(8)
        except OSError:
            continue
        # A fat Mach-O and a Java class file share 0xCAFEBABE: a fat file holds a handful of architectures.
        if head[:4] in THIN or (head[:4] in FAT and int.from_bytes(head[4:8], "big") < 30):
            found.append(p)
found.sort(key=lambda p: p.count(os.sep), reverse=True)
sys.stdout.write("".join(p + "\0" for p in found))
PY
}

# 1. Every Mach-O file inside, deepest first: Python, its extension modules, Qt's libraries and helpers.
count=0
while IFS= read -r -d '' f; do
  "${sign[@]}" "$f" >/dev/null
  count=$((count + 1))
done < <(deepest_first files)
echo "signed $count files"
[ "$count" -gt 100 ] || { echo "only $count Mach-O files found under $app/Contents/Resources: the list is wrong" >&2; exit 1; }

# 2. Nested bundles (Qt's frameworks, QtWebEngineProcess.app), deepest first, then the app itself.
bundles=0
while IFS= read -r -d '' b; do
  "${sign[@]}" "$b" >/dev/null
  bundles=$((bundles + 1))
done < <(deepest_first bundles)
echo "signed $bundles bundles"
# 3. Helper programs next to the launcher in Contents/MacOS (the desktop sound helper): each runs as its own
#    process, so each gets the hardened runtime and its own signature before the app's.
main="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$app/Contents/Info.plist")"
for helper in "$app/Contents/MacOS/"*; do
  [ -f "$helper" ] && [ "$(basename "$helper")" != "$main" ] || continue
  "${sign[@]}" "$helper" >/dev/null
  echo "signed helper $(basename "$helper")"
done
# Helper apps in Contents/Helpers (SprigCastScreen.app: background-only, no Dock icon): signed as bundles,
# after their program inside, before the app that holds them.
for helper_app in "$app/Contents/Helpers/"*.app; do
  [ -d "$helper_app" ] || continue
  "${sign[@]}" "$helper_app/Contents/MacOS/"* >/dev/null
  "${sign[@]}" "$helper_app" >/dev/null
  echo "signed helper app $(basename "$helper_app")"
done
# The camera's entitlements name the team (@TEAM_ID@: a team-prefixed app group works on macOS 14 with no profile
# entry, and the camera's Mach service): a copy with the team filled in, from the app's profile, else from the
# certificate's name ("Developer ID Application: … (TEAMID)").
team_id=""
if [ -n "${MACOS_PROFILE_APP_FILE:-}" ] && [ -f "$MACOS_PROFILE_APP_FILE" ]; then
  profile_plist="$(mktemp)"
  security cms -D -i "$MACOS_PROFILE_APP_FILE" > "$profile_plist" 2>/dev/null || true
  team_id="$(/usr/libexec/PlistBuddy -c 'Print :TeamIdentifier:0' "$profile_plist" 2>/dev/null || true)"
fi
if [ -z "$team_id" ]; then
  team_id="$(security find-identity -v -p codesigning | grep -F "$identity" | sed -nE 's/.*\(([A-Z0-9]{10})\)".*/\1/p' | head -1 || true)"
fi
with_team() {  # <plist> -> path of a copy with @TEAM_ID@ filled in
  local out
  out="$(mktemp -d)/$(basename "$1")"
  if grep -q '@TEAM_ID@' "$1"; then
    [ -n "$team_id" ] || { echo "no team ID for $(basename "$1")" >&2; exit 1; }
    sed "s/@TEAM_ID@/$team_id/g" "$1" > "$out"
  else
    cp "$1" "$out"
  fi
  echo "$out"
}

# The Mac virtual camera (a system extension, built only with its provisioning profile inside): sandboxed, in
# the app group it shares with the app (camera_extension.entitlements). Signed before the app that holds it.
for ext in "$app/Contents/Library/SystemExtensions/"*.systemextension; do
  [ -d "$ext" ] || continue
  [ -f "$ext/Contents/embedded.provisionprofile" ] || { echo "$(basename "$ext") has no provisioning profile" >&2; exit 1; }
  codesign --force --timestamp --options runtime \
    --entitlements "$(with_team "$here/unix/camera_extension.entitlements")" --sign "$identity" "$ext" >/dev/null
  echo "signed camera extension $(basename "$ext")"
done
# The app's own signature. With the Developer ID provisioning profile (the Mac virtual camera's system extension
# and app group), the profile goes inside and the main program gets the extra rights it grants
# (entitlements_camera_install.plist, when the camera is built); the other helpers keep the usual ones. Without
# the profile, the plain entitlements: rights a profile grants make an app without one refuse to start.
app_sign=("${sign[@]}")
if [ -n "${MACOS_PROFILE_APP_FILE:-}" ] && [ -f "$MACOS_PROFILE_APP_FILE" ]; then
  cp "$MACOS_PROFILE_APP_FILE" "$app/Contents/embedded.provisionprofile"
  echo "app provisioning profile embedded"
  if [ -f "$here/unix/entitlements_camera_install.plist" ]; then
    app_sign=(codesign --force --timestamp --options runtime
              --entitlements "$(with_team "$here/unix/entitlements_camera_install.plist")" --sign "$identity")
    echo "app signed with the camera host's entitlements"
  fi
fi
"${app_sign[@]}" "$app"
codesign --verify --deep --strict --verbose=2 "$app"
echo "signed $app as $identity"

# 4. Notarize and staple the app (sent as a zip; the ticket is stapled onto the app itself).
zip="$(mktemp -d)/SprigCast-notarize.zip"
ditto -c -k --keepParent "$app" "$zip"
notarize "$zip" "$app" --type execute
