"""fam_shiny.py <rig file.py> <frames root> <kind,kind,kind> <scheme>: writes a family's Glimmer colour pairs
(<frames root>/<kind>/<kind>-glimmer.json) from the colours named in the rig's table for each critter, all three by one
rule, so the family keeps one shiny scheme as it grows. Schemes: "hue:<degrees>" turns every colour's hue by that much;
"to:<degrees>" gives every coloured paint that hue; "tint:<hex>" also washes the near-whites with a colour (for a white
critter). Greys, blacks and whites are otherwise left alone, and so are pinks named blush. Needs only the text of the
rig file, so it runs anywhere."""
import colorsys, json, os, re, sys

rig, root, kinds, scheme = sys.argv[1], sys.argv[2], sys.argv[3].split(","), sys.argv[4].split(",")
src = open(rig).read()
hx = lambda c: "#%02x%02x%02x" % tuple(round(max(0, min(1, v)) * 255) for v in c)
KEEP = set(re.findall(r'blush="(#[0-9a-fA-F]{6})"', src)) | set(c.lower() for c in os.environ.get("KEEP", "").split(",") if c)   # KEEP=<hex,hex>: paints left as they are


def shiny(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    hh, l, s = colorsys.rgb_to_hls(r, g, b)
    for rule in scheme:
        how, v = rule.split(":")
        if how == "tint" and l > .55 and (s < .30 or max(r, g, b) - min(r, g, b) < .09):
            t = [int(v[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            w = .55 + .45 * (1 - l)
            return hx((r * (1 - w) + t[0] * w * (l / .97), g * (1 - w) + t[1] * w * (l / .97), b * (1 - w) + t[2] * w * (l / .97)))
        if s < .12 or l < .10:
            continue
        if how == "hue":
            hh = (hh + float(v) / 360) % 1
        elif how == "to":
            hh = float(v) / 360
    return hx(colorsys.hls_to_rgb(hh, l, s))


for kd in kinds:
    i = src.index(f'"{kd}": dict(')
    j = src.find('\n    "', i + 5)
    k2 = src.find("\n}", i)
    part = src[i:min(x for x in (j, k2) if x > 0)]
    cols = list(dict.fromkeys(c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}", part)))
    pairs = [[c, c if c in KEEP else shiny(c)] for c in cols]
    json.dump(pairs, open(f"{root}/{kd}/{kd}-glimmer.json", "w"))
    print(kd, pairs)
