"""Poly Haven CC0 textures (2k jpg: colour, normal, roughness) into a folder."""
import json, sys, urllib.request, pathlib
out = pathlib.Path(sys.argv[1])
for name in sys.argv[2:]:
    files = json.load(urllib.request.urlopen(urllib.request.Request(f"https://api.polyhaven.com/files/{name}", headers={"User-Agent": "texture-fetch"})))
    for want, keys in (("diff", ("Diffuse",)), ("nor", ("nor_gl",)), ("rough", ("Rough",))):
        for k in keys:
            if k in files:
                url = files[k]["2k"]["jpg"]["url"]
                to = out / f"{name}_{want}.jpg"
                if not to.exists():
                    to.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "texture-fetch"})).read())
                print(to.name, to.stat().st_size)
                break
        else:
            print("missing", name, want, list(files)[:12])
