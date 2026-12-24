"""frog_pack.py <frames dir> <kind>: packs Glowpole, Lumipad or Lanterntoad into the app with pack_rigged.py (after
frog_heads.py). Lanterntoad's fireflies fly above its head, and the packer would take them for its height and the app
would draw the toad that much smaller, so its "tall" is set again from the top of its head."""
import json, os, subprocess, sys
from pathlib import Path
folder, kind = sys.argv[1], sys.argv[2]
here = Path(__file__).resolve().parent
subprocess.run([sys.executable, str(here / "pack_rigged.py"), folder, kind], check=True, env={**os.environ, "POSES": f"{folder}/{kind}-poses.json"})
if kind == "lanterntoad":
    index = here.parents[2] / "src/sprigcast/store/assets/critters/models/models.json"
    made = json.loads(index.read_text())
    e = made[kind]
    e["tall"] = round(e["heads"][0][1] * 1.053, 1)  # (the eyes stand a little above the crown, as on Lumipad)
    index.write_text(json.dumps({k: made[k] for k in sorted(made)}, separators=(",", ":")))
    print(kind, "tall", e["tall"])
