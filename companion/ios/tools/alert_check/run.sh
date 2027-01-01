#!/bin/sh
# Checks that the iPhone opens the PC's alerts and writes the right words. Any Mac with Xcode: tools/alert_check/run.sh
set -e
here="$(cd "$(dirname "$0")" && pwd)"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
xcrun swiftc "$here/main.swift" "$here/../../Alerts/AlertNote.swift" -o "$out/alert_check"
"$out/alert_check"
