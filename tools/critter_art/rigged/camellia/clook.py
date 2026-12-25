"""clook.py <module> <out.png>: five views of a critter (front, three quarters, side, behind, a paw up). KIND picks the
family member. The sculpt cache is keyed on the source, so an edit always rebuilds."""
import hashlib, importlib, math, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage import Stage
from PIL import Image
import film
HERE = os.path.dirname(os.path.abspath(__file__))


def cache(R):
    src = b"".join(open(f"{HERE}/{n}.py", "rb").read() for n in tuple(getattr(R, "SCULPT", (R.__name__,))) + ("ckit",))
    return f"{HERE}/cache/{R.NAME}-{hashlib.md5(src).hexdigest()[:10]}.npz"


if __name__ == "__main__":
    R = importlib.import_module(sys.argv[1])
    PX = int(os.environ.get("PX", "150"))
    W, H = int(3.2 * PX), int(3.3 * PX)
    m = R.build(cache=cache(R))
    print("verts", len(m.V), flush=True)
    st = Stage(m, res=(W, H), ss=1, samples=int(os.environ.get("S", "12")), fur=R.FUR, shadow=False)
    st.camera((0, 0, 1.22), (0, -10, 2.35), W / PX)
    k = R.TALL / m.tall
    views = getattr(R, "VIEWS", ((0.0, 0), (.55, 0), (1.45, 0), (math.pi * .85, 0), (.35, 1)))
    pick = os.environ.get("VIEW")
    if pick:
        views = [views[int(v)] for v in pick.split(",")]
    shots = []
    for j, (yaw, up) in enumerate(views):
        p = {}
        if up:
            if hasattr(R, "HELLO"):
                p = R.HELLO(m)
            else:
                h, po = film.raised(m, -1, 1.0, .2)
                p = {"hand": {-1: h}, "pole": {-1: po}, "roll": {-1: math.pi}, "open": {-1: 1.0, 1: .45}, "mouth": "open", "eyes": "happy", "head": (0, 0, .08)}
        V, A = R.pose(m, p)
        M = (film.rotz(yaw) * k).astype(np.float32)
        f = f"{HERE}/cache/_look-{R.NAME}-{j}.png"
        st.shot(V @ M.T, np.einsum("ij,vjk->vik", M, A), f, bg=None)
        shots.append(Image.open(f).convert("RGBA"))
    o = Image.new("RGBA", (W * len(shots), H), "#2c3442")
    for j, im in enumerate(shots):
        o.alpha_composite(im, (j * W, 0))
        al = np.asarray(im)[..., 3]
        if al[0].max() > 8 or al[-1].max() > 8 or al[:, 0].max() > 8 or al[:, -1].max() > 8:
            print("TOUCHES BORDER view", j, flush=True)
    o.convert("RGB").save(sys.argv[2])
