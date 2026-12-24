"""Checks the Fish Dex's species names (src/sprigcast/pond_facts.py) against iNaturalist's list of living things.

    python tools/fish_art/check_facts.py        (needs the network: api.inaturalist.org)

For each row it asks iNaturalist for that scientific name and prints what came back when it isn't an exact, active match,
so a misspelling or an out-of-date name shows up. It also says which real fish have no row, and which rows have no fish.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from sprigcast import pond_facts, pond_fish  # noqa: E402

real = {r["name"] for r in pond_fish.real_rows()}
print("no row:", sorted(real - set(pond_facts.FACTS)), "| no fish:", sorted(set(pond_facts.FACTS) - real))
odd = 0
for name, row in pond_facts.FACTS.items():
    species = row["species"]
    if " x " in species:
        continue  # a cross of two kinds: no name of its own
    url = "https://api.inaturalist.org/v1/taxa?per_page=5&q=" + urllib.parse.quote(species)
    request = urllib.request.Request(url, headers={"User-Agent": "fish-dex-check"})
    found = json.load(urllib.request.urlopen(request, timeout=30))["results"]
    exact = [t for t in found if t["name"].lower() == species.lower() and t.get("is_active", True)]
    if not exact:
        odd += 1
        print(f"{name}: {species} ->", [(t["name"], t.get("preferred_common_name"), t.get("is_active")) for t in found[:3]])
    time.sleep(1.0)
print("checked", len(pond_facts.FACTS), "odd", odd)
