#!/bin/bash
# cstage.sh <kind> [frames dir]: Critter Catch pictures tidied (a copy in SHIPS/<kind>) and packed with stage_pack.py
set -e
K=$1; SRC=${2:-/tmp/ck/S/$K}
mkdir -p /tmp/ck/SHIPS/$K && cp $SRC/$K-*.png /tmp/ck/SHIPS/$K/
[ $(ls /tmp/ck/SHIPS/$K | grep -c png) = 188 ] || { echo "$K: not 188 pictures"; exit 1; }
/tmp/b3venv/bin/python /home/user/sprigcast/tools/critter_art/rigged/frog_clean.py /tmp/ck/SHIPS/$K $K
/tmp/b3venv/bin/python /tmp/ck/cstage.py /tmp/ck/SHIPS/$K $K $3
cd /home/user/sprigcast && /tmp/appvenv/bin/python tools/critter_art/models/stage_pack.py /tmp/ck/SHIPS/$K $K
