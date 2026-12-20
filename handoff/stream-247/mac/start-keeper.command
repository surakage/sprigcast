#!/bin/bash
# Starts the 24/7 keeper by hand: it GOES LIVE now (public unless test_only is on in keeper-247.json).
# It is loaded from the keeper folder, never ~/Library/LaunchAgents, so nothing starts at login or after a restart.
P=com.slothbloom.sprigcast247; U="gui/$(id -u)"
/Applications/SprigCast.app/Contents/Resources/python/bin/python3.12 -B "$(dirname "$0")/check.py" || { echo "Not started."; exit 1; }
# The last YouTube stream page can't be used again once it ends: make the public one (low latency), or update the one that's live.
/Applications/SprigCast.app/Contents/Resources/python/bin/python3.12 -B "$HOME/SprigCast-247/ready-for-youtube/broadcast.py" --apply || { echo "YouTube's stream page wasn't made. Not started."; exit 1; }
launchctl enable "$U/$P" && launchctl bootstrap "$U" "$HOME/SprigCast-247/SlothBloom 24-7/keeper/$P.plist" && echo "Keeper started (it won't start by itself after a restart)."
