#!/bin/sh
# Builds and runs the direct stream check on a Mac, then decodes the result with PyAV (repo .venv).
set -e
cd "$(dirname "$0")"
D=../../ScreenShare/Direct
xcrun swiftc -O -o /tmp/direct_stream_check main.swift $D/TSMuxer.swift $D/VideoEncoder.swift $D/AudioEncoder.swift
/tmp/direct_stream_check
PY=${PY:-../../../../.venv/bin/python}
"$PY" check.py out.ts
