#!/bin/bash
# keeps the real SprigCast running; /tmp/e2e/restart kills it and starts it again
cd "$(dirname "$0")/../../.."; mkdir -p /tmp/e2e/home
export HOME=/tmp/e2e/home XDG_CONFIG_HOME=/tmp/e2e/home/.config XDG_DATA_HOME=/tmp/e2e/home/.local/share QT_QPA_PLATFORM=offscreen SPRIGCAST_ENGINE=python
n=0
while true; do
  n=$((n+1)); rm -f /tmp/e2e/pc.json
  uv run --frozen python companion/tool/live_pc/pc.py >> /tmp/e2e/pc.log 2>&1 &
  pid=$!; echo "start $n pid $pid $(date +%T)" >> /tmp/e2e/runs.log
  while kill -0 $pid 2>/dev/null; do
    if [ -f /tmp/e2e/restart ]; then rm -f /tmp/e2e/restart; kill $pid; sleep 1; kill -9 $pid 2>/dev/null; echo "killed $(date +%T.%N)" >> /tmp/e2e/runs.log; fi
    sleep 0.2
  done
  [ -f /tmp/e2e/stop ] && break
done
