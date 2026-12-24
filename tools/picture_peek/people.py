"""Candidate public domain portraits for the Historical People pack.

    python people.py <list.tsv> <out folder>
list.tsv rows: answer<TAB>name to search<TAB>word the title must hold. Looks in the Library of Congress (items marked
"No known restrictions on publication") and the Met's open collection (public domain, CC0). Keeps up to 3 + 2 a person
in <out>/<slug>/<n>.jpg with <out>/found.json (page, source, rights, maker, date, picture address).
"""
import json, pathlib, re, sys, time, urllib.parse, urllib.request

LIST, OUT = sys.argv[1], pathlib.Path(sys.argv[2])
UA = {"User-Agent": "PicturePackFetch/1.0"}


def get(url, raw=False):
    for wait in (0.4, 5, 15):
        time.sleep(wait)
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read()
            return data if raw else json.loads(data)
        except Exception as e:  # noqa: BLE001
            err = e
    print("failed", url[:110], err, flush=True)
    return None


found_file = OUT / "found.json"
found = json.loads(found_file.read_text()) if found_file.exists() else {}
for row in pathlib.Path(LIST).read_text().splitlines():
    if not row.strip() or row.startswith("#"):
        continue
    answer, name, key = (row.split("\t") + ["", ""])[:3]
    key = (key or name.split()[-1]).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", answer.split("(")[0].strip().lower()).strip("-")
    if slug in found:
        continue
    rows = []
    loc = get("https://www.loc.gov/photos/?fo=json&c=25&at=results&q=" + urllib.parse.quote(name + " portrait")) or {}
    for r in loc.get("results", []):
        it = r.get("item") or {}
        rights = str(it.get("rights_advisory") or "")
        url = next((u for u in reversed(r.get("image_url") or []) if "storage-services" in u and ".jpg" in u), "")
        if not rights.lower().startswith("no known restrictions") or not url or key not in str(r.get("title", "")).lower():
            continue
        if any(w in str(r.get("title", "")).lower() for w in ("statue", "monument", "memorial", "home", "house", "tomb", "grave", "cartoon", "funeral")):
            continue
        rows.append({"source": "Library of Congress", "page": r.get("id", "").replace("http://", "https://"), "title": str(r.get("title"))[:120],
                     "rights": rights[:80], "maker": ", ".join(str(c.get("title") if isinstance(c, dict) else c) for c in (it.get("creators") or []))[:80],
                     "date": str(r.get("date") or it.get("created_published") or "")[:40], "url": url.split("#")[0]})
        if len(rows) == 3:
            break
    import os
    met = {} if os.environ.get("NOMET") else get("https://collectionapi.metmuseum.org/public/collection/v1.1/search?hasImages=true&isPublicDomain=true&limit=6&q=" + urllib.parse.quote(name)) or {}
    met = met or {}
    n = 0
    for oid in (met.get("objectIDs") or [])[:6]:
        o = get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}") or {}
        if not o.get("isPublicDomain") or not o.get("primaryImageSmall") or key not in str(o.get("title", "")).lower():
            continue
        if o.get("classification") not in ("Paintings", "Prints", "Photographs", "Drawings", "Miniatures"):
            continue
        rows.append({"source": "The Metropolitan Museum of Art", "page": o.get("objectURL", ""), "title": str(o.get("title"))[:120], "rights": "Public domain (CC0, Open Access)",
                     "maker": str(o.get("artistDisplayName") or "")[:80], "date": str(o.get("objectDate") or "")[:40], "url": o["primaryImageSmall"]})
        n += 1
        if n == 2:
            break
    (OUT / slug).mkdir(parents=True, exist_ok=True)
    kept = []
    for r in rows:
        data = get(r["url"], raw=True)
        if data:
            (OUT / slug / f"{len(kept)}.jpg").write_bytes(data)
            kept.append(r)
    found[slug] = {"answer": answer, "name": name, "files": kept}
    found_file.write_text(json.dumps(found, indent=1))
    print(slug, [r["source"][:3] for r in kept], flush=True)
