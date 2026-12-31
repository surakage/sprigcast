#!/bin/sh
# Writes the face finder's two models as face_models.h (what native/core/CMakeLists.txt does for the PC). Xcode runs it
# before it compiles; by hand: tools/face_models.sh out/face_models.h
set -e
models="$(cd "$(dirname "$0")/../../../native/core/models" && pwd)"
mkdir -p "$(dirname "$1")"
{
  echo "// Made from native/core/models when the phone app is built. Don't edit."
  echo "#pragma once"
  for part in detect mesh; do
    echo "static const unsigned char FACE_$(echo $part | tr a-z A-Z)_MODEL[] = {"
    xxd -i < "$models/face-$part.scface"
    echo "};"
  done
} > "$1.tmp"
mv "$1.tmp" "$1"
