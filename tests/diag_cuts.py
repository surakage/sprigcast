"""Temporary: how far a cut canvas is from a whole one on this machine, and a whole one from another whole one."""
import random, sys
import numpy as np
sys.path.insert(0, ".")
from sprigcast import sprigcore
from sprigcast.core.scene import Transition
from tests import test_native_cuts as t

def far(a, b):
    d = np.abs(a.astype(int) - b.astype(int)).max(axis=-1)
    ys, xs = np.nonzero(d)
    if not len(ys): return None
    return f"{len(ys)} px, most {d.max()}, mean {d[d > 0].mean():.2f}, over 2: {(d > 2).sum()}, box x{xs.min()}-{xs.max()} y{ys.min()}-{ys.max()}"

dev = sprigcore.Device(); print(dev.info())
for seed in range(6):
    b = t.Bloom(dev, seed); rng = random.Random(seed + 100)
    spec = sprigcore.transition_spec(Transition(kind="fade"), None)
    bad = whole_bad = 0
    with sprigcore.Canvas(dev, t.W, t.H) as kept:
        for n in range(90):
            did = []
            for _ in range(rng.choice((0, 1, 1, 1, 2, 3))):
                w = rng.random()
                if w < .55:
                    nm = rng.choice(["camera", "badge", "turned", "inside", "laid", "scroll", "tilted"]); b.new_picture(nm); did.append(nm)
                elif w < .75: b.new_list(); did.append("list")
                elif w < .82: b.new_picture("turned", rng.choice([(60, 30), (90, 50), (20, 20)])); did.append("turned-size")
                elif w < .88: b.list_size = rng.choice([(100, 24), (60, 50)]); b.new_list(); did.append("list-size")
                elif w < .92: dev.forget("laid"); b.changed.add("laid"); did.append("laid-gone")
                elif w < .96: b.x, b.scrolls = rng.randrange(0, 200), rng.random() < .5; b.place(); did.append("place")
                else: kept.render_transition("over", "main", spec, 0.5, n / 60); did.append("transition")
            cut0 = b.frame()
            if rng.random() < .15: continue
            kept.render("main", n / 60)
            shots = []
            for _ in range(2):
                with sprigcore.Canvas(dev, t.W, t.H) as c:
                    c.render("main", n / 60); shots.append(t._shown(c).copy())
            got = t._shown(kept).copy()
            r, w = far(got, shots[0]), far(shots[1], shots[0])
            if w: whole_bad += 1; print(f"seed {seed} frame {n} WHOLE vs WHOLE: {w}")
            if r: bad += 1; print(f"seed {seed} frame {n} cuts {cut0} {did}: {r}")
    print(f"seed {seed}: {bad} cut pictures differ, {whole_bad} whole ones do")
