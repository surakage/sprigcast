"""Writes poses.json beside this file: every pose of every critter, from the app's own critter_rig (run it with the
app's Python; render.py runs in Blender's, which hasn't got the app)."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))

from sprigcast import critter_rig  # noqa: E402

made = {}
critter_rig.rig("burrbit")
for name in critter_rig._RAW:
    r = critter_rig.rig(name)
    made[name] = {"style": r.style, "actions": {a: [asdict(p) for p in critter_rig.poses(r, a)] for a in critter_rig.ACTIONS}}
(HERE / "poses.json").write_text(json.dumps(made))
print(len(made), "critters")
