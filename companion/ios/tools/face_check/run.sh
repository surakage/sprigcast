#!/bin/sh
# Builds face_check for the iOS simulator and runs it there. Mac with Xcode only: tools/face_check/run.sh [out folder]
set -e
here="$(cd "$(dirname "$0")" && pwd)"
ios="$here/../.."
repo="$ios/../.."
out="${1:-$here/out}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
sh "$ios/tools/face_models.sh" "$out/build/face_models.h"
xcrun --sdk iphonesimulator clang++ -target "$(uname -m)-apple-ios15.0-simulator" -std=gnu++17 -O2 -fobjc-arc \
  -Wall -DGLES_SILENCE_DEPRECATION -iquote "$out/build" -iquote "$repo/native/core/src" -iquote "$repo/native/core/include" \
  -iquote "$ios/Runner/Fx" -iquote "$ios/../android/app/src/main/cpp" \
  "$here/main.mm" "$ios/Runner/Fx/PhoneFaces.mm" "$ios/../android/app/src/main/cpp/facefx.cpp" \
  "$repo/native/core/src/face_finder.cpp" \
  -framework Foundation -framework UIKit -framework CoreGraphics -framework CoreVideo -framework OpenGLES \
  -o "$out/build/face_check"
if ! xcrun simctl list devices booted | grep -q Booted; then
  phone="$(xcrun simctl list devices available | grep -m1 'iPhone' | sed -E 's/.*\(([0-9A-F-]{36})\).*/\1/')"
  xcrun simctl bootstatus "$phone" -b
fi
xcrun simctl spawn booted "$out/build/face_check" "$repo/src/sprigcast/store/assets/critter_faces/stand-in.webp" \
  "$ios/../assets/face" "$out"
rm -r "$out/build"
