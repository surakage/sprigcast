"""Candidate CC0 photos from iNaturalist for a picture pack.

    python inat.py <list.tsv> <out folder> [per kind]
list.tsv rows: answer<TAB>species (scientific name). Keeps, for each, the best-liked confirmed observations whose photo
its taker gave as CC0, in <out>/<slug>/<n>.jpg with <out>/found.json (observation, photo id, taker, licence).
"""
import json
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

LIST, OUT = sys.argv[1], pathlib.Path(sys.argv[2])
PER = int(sys.argv[3]) if len(sys.argv) > 3 else 4
API = "https://api.inaturalist.org/v1"
import os
LICENCES = os.environ.get("LICENCES", "cc0").split(",")  # cc0, cc-by
EXTRA = os.environ.get("EXTRA", "")  # e.g. &term_id=12&term_value_id=14 (plants in fruit), 13 = in flower


def get(url, raw=False):
    for wait in (0, 3, 10):
        time.sleep(wait)
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "picture-pack-fetch/1.0"}), timeout=40).read()
            return data if raw else json.loads(data)
        except Exception as e:  # noqa: BLE001
            err = e
    print("failed", url, err)
    return None


found_file = OUT / "found.json"
found = json.loads(found_file.read_text()) if found_file.exists() else {}
for row in pathlib.Path(LIST).read_text().splitlines():
    if not row.strip() or row.startswith("#"):
        continue
    answer, species = row.split("\t")[:2]
    slug = re.sub(r"[^a-z0-9]+", "-", answer.split("(")[0].strip().lower()).strip("-")
    if slug in found:
        continue
    taxa = get(f"{API}/taxa?q={urllib.parse.quote(species)}&rank=species&per_page=10")
    time.sleep(1)
    taxon = next((t for t in (taxa or {}).get("results", []) if t["name"].lower() == species.lower()), None)
    if not taxon:
        print("no taxon", species)
        continue
    obs = get(f"{API}/observations?taxon_id={taxon['id']}&photo_license={','.join(LICENCES)}&quality_grade=research&captive=any{EXTRA}"
              f"&order_by=votes&order=desc&per_page=20")
    time.sleep(1)
    rows = []
    for o in (obs or {}).get("results", []):
        p = next((p for p in o.get("photos", []) if p.get("license_code") in LICENCES), None)
        if not p or not p.get("original_dimensions"):
            continue
        w, h = p["original_dimensions"]["width"], p["original_dimensions"]["height"]
        if w < 1000 or w < h:  # wide enough for the frame, and not a tall picture
            continue
        rows.append({"observation": f"https://www.inaturalist.org/observations/{o['id']}", "photo": p["id"],
                     "url": p["url"].replace("square", "large"), "by": (o.get("user") or {}).get("login", ""),
                     "attribution": p.get("attribution", ""), "licence": p.get("license_code"), "name": (o.get("user") or {}).get("name") or "", "faves": o.get("faves_count", 0), "size": [w, h]})
        if len(rows) == PER:
            break
    (OUT / slug).mkdir(parents=True, exist_ok=True)
    for n, r in enumerate(rows):
        data = get(r["url"].replace("large", "medium"), raw=True)
        if data:
            (OUT / slug / f"{n}.jpg").write_bytes(data)
    found[slug] = {"answer": answer, "species": species, "taxon": taxon["id"], "photos": rows}
    found_file.write_text(json.dumps(found, indent=1))
    print(slug, len(rows), flush=True)
