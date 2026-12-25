#!/bin/bash
# cship.sh <module> <kind> <frames dir> [bug]: a critter's Chat Walkers pictures made ready and packed into the app
# (a copy in SHIP/<kind>: ko 07-13 = ko 06, tidied, head points, shiny pairs; then the repo's pack_rigged.py)
set -e
cd /tmp/ck
M=$1; K=$2; SRC=$3; B=${4:-beetle}
mkdir -p SHIP/$K
cp $SRC/$K-*.png SHIP/$K/
for i in 07 08 09 10 11 12 13; do cp SHIP/$K/$K-ko-06.png SHIP/$K/$K-ko-$i.png; done
/tmp/b3venv/bin/python /home/user/sprigcast/tools/critter_art/rigged/frog_clean.py SHIP/$K $K
BUG=$B CRITTER=$M KIND=$K PX=112 /tmp/b3venv/bin/python cheads.py SHIP/$K $K | tail -1
[ -f $SRC/$K-glimmer.json ] && cp $SRC/$K-glimmer.json SHIP/$K/
cd /home/user/sprigcast && /tmp/appvenv/bin/python tools/critter_art/rigged/pack_rigged.py /tmp/ck/SHIP/$K $K
