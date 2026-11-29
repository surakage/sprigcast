#!/usr/bin/env bash
# Signs SprigCast.app with the Developer ID Application certificate and has Apple notarize it, so macOS opens it
# without the "can't be opened" warning. build_unix.sh runs this when MACOS_SIGN_IDENTITY is set; the workflow
# (desktop-builds.yml) puts the certificate in a keychain of its own and passes the notary API key.
#
#   macos_sign.sh <SprigCast.app>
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

# 1. Every Mach-O file inside, deepest first: Python, its extension modules, Qt's libraries and helpers.
count=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    "${sign[@]}" "$f" >/dev/null
    count=$((count + 1))
  fi
done < <(find "$app/Contents/Resources" -type f \( -perm -u+x -o -name '*.so' -o -name '*.dylib' \) -print0 \
           | awk -v RS='\0' -v ORS='\0' '{ print gsub("/", "/") "\t" $0 }' | sort -z -rn | cut -z -f2-)
echo "signed $count files"

# 2. Nested bundles (Qt's frameworks, QtWebEngineProcess.app), deepest first, then the app itself.
while IFS= read -r -d '' b; do
  "${sign[@]}" "$b" >/dev/null
done < <(find "$app/Contents/Resources" -type d \( -name '*.framework' -o -name '*.app' \) -print0 \
           | awk -v RS='\0' -v ORS='\0' '{ print gsub("/", "/") "\t" $0 }' | sort -z -rn | cut -z -f2-)
"${sign[@]}" "$app"
codesign --verify --deep --strict --verbose=2 "$app"
echo "signed $app as $identity"

# 3. Notarize and staple, so the first open works even offline.
if [ -n "${NOTARY_KEY_FILE:-}" ] && [ -n "${NOTARY_KEY_ID:-}" ] && [ -n "${NOTARY_ISSUER:-}" ]; then
  zip="$(mktemp -d)/SprigCast-notarize.zip"
  ditto -c -k --keepParent "$app" "$zip"
  if ! xcrun notarytool submit "$zip" --key "$NOTARY_KEY_FILE" --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER" \
         --wait --timeout 40m --output-format json > "$zip.json"; then
    cat "$zip.json" || true
  fi
  cat "$zip.json"
  status="$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("status",""))' "$zip.json")"
  if [ "$status" != "Accepted" ]; then
    id="$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("id",""))' "$zip.json")"
    [ -n "$id" ] && xcrun notarytool log "$id" --key "$NOTARY_KEY_FILE" --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER" || true
    echo "Apple didn't accept the app for notarizing ($status)" >&2
    exit 1
  fi
  xcrun stapler staple "$app"
  xcrun stapler validate "$app"
  spctl --assess --type execute --verbose=2 "$app"
  echo "notarized and stapled"
else
  echo "no notary key: signed only, not notarized"
fi
