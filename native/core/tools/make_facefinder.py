"""Turns MediaPipe's face models (TensorFlow Lite) into the engine's own small programs (face_finder.cpp).

The face finder runs both models itself, on the processor, so no AI library ships with SprigCast. This reads the
.tflite graph, folds each activation (ReLU, PReLU) into the layer before it and each channel padding into the add
after it, lays every tensor out in one buffer (rows, columns, channels; buffers are reused once a tensor is no
longer read) and writes:

    magic "SCFACE1\\0", u32 version 1, u32 input width, u32 input height, u32 arena floats, u32 op count,
    u32 weight floats, u32 output count, outputs: output count x (u32 arena offset, u32 floats),
    ops: op count x 18 i32 (see OP_FIELDS), then the weights as float16.

Weights are laid out so the innermost loop runs over output channels: a convolution's are [ky][kx][cin][cout],
a depthwise one's [ky][kx][c].

Models (Apache License 2.0, Google; see native/core/models/README.md):

    curl -O https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite
    curl -O https://storage.googleapis.com/mediapipe-assets/face_landmark.tflite
    pip install numpy tflite ai-edge-litert
    python native/core/tools/make_facefinder.py blaze_face_short_range.tflite native/core/models/face-detect.scface --check
    python native/core/tools/make_facefinder.py face_landmark.tflite native/core/models/face-mesh.scface --check

`--check` runs the program in numpy (run_program) and compares it with LiteRT on a few pictures.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np

# Op kinds (face_finder.cpp uses the same numbers).
CONV, DWCONV, ADD, MAXPOOL2 = 1, 2, 3, 4
ACT_NONE, ACT_RELU, ACT_PRELU, ACT_SIGMOID = 0, 1, 2, 3
OP_FIELDS = ("kind", "src", "src2", "dst", "weights", "bias", "cin", "cout", "h", "w", "oh", "ow", "k", "stride",
             "pad_t", "pad_l", "act", "alpha")
MAGIC = b"SCFACE1\0"


def _builtin(model, op) -> str:
    import tflite

    names = {v: k for k, v in tflite.BuiltinOperator.__dict__.items() if not k.startswith("_")}
    code = model.OperatorCodes(op.OpcodeIndex())
    return names[max(code.BuiltinCode(), code.DeprecatedBuiltinCode())]


def _tensor_array(model, graph, index, consts) -> np.ndarray | None:
    if index in consts:
        return consts[index]
    t = graph.Tensors(index)
    buf = model.Buffers(t.Buffer())
    if buf is None or buf.DataLength() == 0:
        return None
    import tflite

    dtype = {tflite.TensorType.FLOAT32: np.float32, tflite.TensorType.FLOAT16: np.float16,
             tflite.TensorType.INT32: np.int32}[t.Type()]
    return np.frombuffer(buf.DataAsNumpy().tobytes(), dtype=dtype).reshape(t.ShapeAsNumpy())


def _same_pad(size: int, k: int, stride: int) -> tuple[int, int]:
    out = -(-size // stride)
    total = max((out - 1) * stride + k - size, 0)
    return out, total // 2


def compile_model(path: str):
    import tflite

    buf = Path(path).read_bytes()
    model = tflite.Model.GetRootAsModel(buf, 0)
    g = model.Subgraphs(0)
    shape = {i: tuple(int(v) for v in g.Tensors(i).ShapeAsNumpy()) for i in range(g.TensorsLength())
             if g.Tensors(i).ShapeLength()}

    # Constants, with DEQUANTIZE (float16 -> float32) taken as the constant it makes.
    consts: dict[int, np.ndarray] = {}
    ops = []
    for i in range(g.OperatorsLength()):
        op = g.Operators(i)
        kind = _builtin(model, op)
        ins = [op.Inputs(j) for j in range(op.InputsLength())]
        outs = [op.Outputs(j) for j in range(op.OutputsLength())]
        if kind == "DEQUANTIZE":
            consts[outs[0]] = _tensor_array(model, g, ins[0], consts).astype(np.float32)
            continue
        ops.append((kind, op, ins, outs))
    for kind, op, ins, outs in ops:
        for t in ins:
            if t >= 0 and t not in consts and (a := _tensor_array(model, g, t, consts)) is not None:
                consts[t] = a.astype(np.float32) if a.dtype != np.int32 else a

    (inp,) = [g.Inputs(j) for j in range(g.InputsLength())]
    _, in_h, in_w, _ = shape[inp]
    graph_outputs = [g.Outputs(j) for j in range(g.OutputsLength())]

    consumers: dict[int, int] = {}
    for kind, op, ins, outs in ops:
        for t in ins:
            if t >= 0 and t not in consts:
                consumers[t] = consumers.get(t, 0) + 1

    # Reshape/concatenate at the very end only regroup the heads: keep the heads themselves as outputs.
    alias: dict[int, list[int]] = {}
    for kind, op, ins, outs in ops:
        if kind == "RESHAPE":
            alias[outs[0]] = alias.get(ins[0], [ins[0]])
        elif kind == "CONCATENATION":
            alias[outs[0]] = [h for t in ins for h in alias.get(t, [t])]
    heads = [h for t in graph_outputs for h in alias.get(t, [t])]

    weights: list[np.ndarray] = []
    wsize = [0]

    def put(a: np.ndarray) -> int:
        at = wsize[0]
        weights.append(a.astype(np.float32).ravel())
        wsize[0] += a.size
        return at

    prog = []  # dicts with tensor ids in src/src2/dst
    pads: dict[int, int] = {}  # PAD output -> its input (channel padding only)
    by_dst: dict[int, dict] = {}
    for kind, op, ins, outs in ops:
        o = op.BuiltinOptions()
        if kind in ("CONV_2D", "DEPTHWISE_CONV_2D"):
            cls = tflite.Conv2DOptions if kind == "CONV_2D" else tflite.DepthwiseConv2DOptions
            x = cls()
            x.Init(o.Bytes, o.Pos)
            assert x.DilationHFactor() == 1 and x.DilationWFactor() == 1 and x.StrideH() == x.StrideW()
            w = consts[ins[1]]
            b = consts[ins[2]] if len(ins) > 2 and ins[2] >= 0 else np.zeros(w.shape[0 if kind == "CONV_2D" else 3])
            _, h, wd, cin = shape[ins[0]]
            _, oh, ow, cout = shape[outs[0]]
            k = w.shape[1]
            assert w.shape[2] == k
            if x.Padding() == tflite.Padding.SAME:
                _, pt = _same_pad(h, k, x.StrideH())
                _, pl = _same_pad(wd, k, x.StrideW())
            else:
                pt = pl = 0
            if kind == "CONV_2D":
                wl = np.transpose(w, (1, 2, 3, 0))  # O,kh,kw,I -> kh,kw,I,O
                okind = CONV
            else:
                assert w.shape[0] == 1 and w.shape[3] == cin == cout
                wl = w[0]  # kh,kw,C
                okind = DWCONV
            act = {0: ACT_NONE, 1: ACT_RELU}[x.FusedActivationFunction()]
            p = dict(kind=okind, src=ins[0], src2=-1, dst=outs[0], weights=put(wl), bias=put(b), cin=cin, cout=cout,
                     h=h, w=wd, oh=oh, ow=ow, k=k, stride=x.StrideH(), pad_t=pt, pad_l=pl, act=act, alpha=0)
        elif kind == "ADD":
            x = tflite.AddOptions()
            x.Init(o.Bytes, o.Pos)
            a, b = ins
            a, b = pads.get(a, a), pads.get(b, b)
            _, h, wd, c = shape[outs[0]]
            ca, cb = shape[a][3], shape[b][3]
            if ca > cb:
                a, b, ca, cb = b, a, cb, ca
            assert cb == c, "the wider side of an add must be full width"
            act = {0: ACT_NONE, 1: ACT_RELU}[x.FusedActivationFunction()]
            # src2 is the full-width side, src the (maybe channel-padded) other: out = src2 + pad(src)
            p = dict(kind=ADD, src=a, src2=b, dst=outs[0], weights=0, bias=0, cin=ca, cout=c, h=h, w=wd, oh=h,
                     ow=wd, k=0, stride=1, pad_t=0, pad_l=0, act=act, alpha=0)
        elif kind == "PAD":
            pv = consts[ins[1]]
            assert pv[:3].sum() == 0 and pv[3, 0] == 0, "only channel padding at the end is folded"
            pads[outs[0]] = pads.get(ins[0], ins[0])
            continue
        elif kind == "MAX_POOL_2D":
            x = tflite.Pool2DOptions()
            x.Init(o.Bytes, o.Pos)
            assert x.FilterHeight() == x.FilterWidth() == 2 and x.StrideH() == x.StrideW() == 2
            _, h, wd, c = shape[ins[0]]
            _, oh, ow, _ = shape[outs[0]]
            assert oh == h // 2 and ow == wd // 2
            p = dict(kind=MAXPOOL2, src=ins[0], src2=-1, dst=outs[0], weights=0, bias=0, cin=c, cout=c, h=h, w=wd,
                     oh=oh, ow=ow, k=2, stride=2, pad_t=0, pad_l=0, act=ACT_NONE, alpha=0)
        elif kind in ("RELU", "PRELU", "LOGISTIC"):
            src = ins[0]
            prev = by_dst.get(src)
            assert prev is not None and prev["act"] == ACT_NONE and consumers.get(src) == 1, \
                f"{kind} on tensor {src} can't be folded"
            if kind == "RELU":
                prev["act"] = ACT_RELU
            elif kind == "LOGISTIC":
                prev["act"] = ACT_SIGMOID
            else:
                prev["act"] = ACT_PRELU
                prev["alpha"] = put(consts[ins[1]].reshape(-1))
            del by_dst[src]
            prev["dst"] = outs[0]
            by_dst[outs[0]] = prev
            continue
        elif kind in ("RESHAPE", "CONCATENATION"):
            continue
        else:
            raise SystemExit(f"op {kind} is not supported")
        prog.append(p)
        by_dst[p["dst"]] = p

    # Lay tensors out in one arena, reusing a buffer once its tensor is no longer read.
    def floats(t: int) -> int:
        s = shape[t]
        return int(np.prod(s))

    last: dict[int, int] = {}
    for i, p in enumerate(prog):
        for t in (p["src"], p["src2"]):
            if t >= 0:
                last[t] = i
    for h in heads:
        last[h] = len(prog)
    offset: dict[int, int] = {inp: 0}
    free: list[tuple[int, int]] = []  # (offset, floats)
    top = [floats(inp)]

    def alloc(n: int) -> int:
        for j, (at, size) in enumerate(free):
            if size >= n:
                if size > n:
                    free[j] = (at + n, size - n)
                else:
                    free.pop(j)
                return at
        at = top[0]
        top[0] += n
        return at

    def release(t: int) -> None:
        free.append((offset[t], floats(t)))
        free.sort()
        merged: list[tuple[int, int]] = []
        for at, size in free:
            if merged and merged[-1][0] + merged[-1][1] == at:
                merged[-1] = (merged[-1][0], merged[-1][1] + size)
            else:
                merged.append((at, size))
        free[:] = merged

    for i, p in enumerate(prog):
        offset[p["dst"]] = alloc(floats(p["dst"]))
        for t in {p["src"], p["src2"]} - {-1}:
            if last.get(t) == i:
                release(t)
    for p in prog:
        p["dst_id"] = p["dst"]
        for f in ("src", "src2", "dst"):
            p[f] = offset[p[f]] if p[f] >= 0 else -1
    outputs = [(offset[h], floats(h)) for h in heads]
    return dict(in_w=in_w, in_h=in_h, arena=top[0], ops=prog, weights=np.concatenate(weights), outputs=outputs)


def write(prog: dict, path: str) -> None:
    w16 = prog["weights"].astype(np.float16)
    with open(path, "wb") as f:
        f.write(MAGIC)
        f.write(struct.pack("<7I", 1, prog["in_w"], prog["in_h"], prog["arena"], len(prog["ops"]), w16.size,
                            len(prog["outputs"])))
        f.writelines(struct.pack("<2I", at, n) for at, n in prog["outputs"])
        f.writelines(struct.pack(f"<{len(OP_FIELDS)}i", *(int(p[k]) for k in OP_FIELDS)) for p in prog["ops"])
        f.write(w16.tobytes())


def read(path: str) -> dict:
    data = Path(path).read_bytes()
    assert data[:8] == MAGIC
    version, in_w, in_h, arena, nops, nw, nout = struct.unpack_from("<7I", data, 8)
    at = 8 + 28
    outputs = [struct.unpack_from("<2I", data, at + 8 * i) for i in range(nout)]
    at += 8 * nout
    n = len(OP_FIELDS)
    ops = [dict(zip(OP_FIELDS, struct.unpack_from(f"<{n}i", data, at + 4 * n * i))) for i in range(nops)]
    at += 4 * n * nops
    weights = np.frombuffer(data, dtype=np.float16, count=nw, offset=at).astype(np.float32)
    return dict(in_w=in_w, in_h=in_h, arena=arena, ops=ops, weights=weights, outputs=outputs)


def _act(x: np.ndarray, act: int, alpha: np.ndarray | None) -> np.ndarray:
    if act == ACT_RELU:
        return np.maximum(x, 0)
    if act == ACT_PRELU:
        return np.where(x >= 0, x, x * alpha)
    if act == ACT_SIGMOID:
        return 1 / (1 + np.exp(-x))
    return x


def run_program(prog: dict, image: np.ndarray) -> list[np.ndarray]:
    """image: in_h x in_w x 3 floats, as the model wants them. Returns the output heads, flat."""
    arena = np.zeros(prog["arena"], np.float32)
    arena[: image.size] = image.ravel()
    W = prog["weights"]
    for p in prog["ops"]:
        h, w, oh, ow, cin, cout = p["h"], p["w"], p["oh"], p["ow"], p["cin"], p["cout"]
        x = arena[p["src"]: p["src"] + h * w * cin].reshape(h, w, cin)
        alpha = W[p["alpha"]: p["alpha"] + cout] if p["act"] == ACT_PRELU else None
        if p["kind"] in (CONV, DWCONV):
            k, s = p["k"], p["stride"]
            pt, pl = p["pad_t"], p["pad_l"]
            ph = max((oh - 1) * s + k - h - pt, 0)
            pw = max((ow - 1) * s + k - w - pl, 0)
            xp = np.pad(x, ((pt, ph), (pl, pw), (0, 0)))
            bias = W[p["bias"]: p["bias"] + cout]
            if p["kind"] == CONV:
                wt = W[p["weights"]: p["weights"] + k * k * cin * cout].reshape(k, k, cin, cout)
                y = np.zeros((oh, ow, cout), np.float32) + bias
                for ky in range(k):
                    for kx in range(k):
                        y += xp[ky: ky + s * oh: s, kx: kx + s * ow: s, :] @ wt[ky, kx]
            else:
                wt = W[p["weights"]: p["weights"] + k * k * cin].reshape(k, k, cin)
                y = np.zeros((oh, ow, cout), np.float32) + bias
                for ky in range(k):
                    for kx in range(k):
                        y += xp[ky: ky + s * oh: s, kx: kx + s * ow: s, :] * wt[ky, kx]
        elif p["kind"] == ADD:
            y = arena[p["src2"]: p["src2"] + h * w * cout].reshape(h, w, cout).copy()
            y[:, :, :cin] += x
        elif p["kind"] == MAXPOOL2:
            y = x[: oh * 2, : ow * 2].reshape(oh, 2, ow, 2, cin).max(axis=(1, 3))
        else:
            raise ValueError(p["kind"])
        y = _act(y, p["act"], alpha)
        arena[p["dst"]: p["dst"] + y.size] = y.ravel()
    return [arena[at: at + n].copy() for at, n in prog["outputs"]]


def _check(tflite_path: str, prog: dict) -> float:
    from ai_edge_litert.interpreter import Interpreter

    it = Interpreter(model_path=tflite_path)
    it.allocate_tensors()
    (inp,) = it.get_input_details()
    rng = np.random.default_rng(7)
    worst = 0.0
    for trial in range(3):
        img = rng.uniform(-1, 1, (prog["in_h"], prog["in_w"], 3)).astype(np.float32)
        if trial == 2:  # smooth picture, closer to a real face than noise
            yy, xx = np.mgrid[0:prog["in_h"], 0:prog["in_w"]] / prog["in_h"]
            img = np.stack([np.sin(xx * 6), np.cos(yy * 5), np.sin((xx + yy) * 3)], -1).astype(np.float32)
        it.set_tensor(inp["index"], img[None])
        it.invoke()
        ref = np.concatenate([it.get_tensor(o["index"]).ravel() for o in it.get_output_details()])
        ours = run_program(prog, img)
        mine = np.concatenate(ours)
        if ref.size != mine.size:
            raise SystemExit(f"size differs: {ref.size} vs {mine.size}")
        scale = max(1.0, float(np.abs(ref).max()))
        diff = float(np.abs(ref - mine).max()) / scale
        worst = max(worst, diff)
    return worst


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    src, dst = argv[0], argv[1]
    prog = compile_model(src)
    write(prog, dst)
    back = read(dst)
    macs = sum(p["oh"] * p["ow"] * p["cout"] * p["k"] * p["k"] * (p["cin"] if p["kind"] == CONV else 1)
               for p in back["ops"] if p["kind"] in (CONV, DWCONV))
    print(f"{dst}: {back['in_w']}x{back['in_h']} in, {len(back['ops'])} ops, {back['weights'].size} weights, "
          f"arena {back['arena'] * 4 / 1024:.0f} KB, {macs / 1e6:.1f} M multiply-adds, "
          f"outputs {[n for _, n in back['outputs']]}")
    if "--check" in argv:
        print(f"largest difference from LiteRT (share of the largest value): {_check(src, back):.5f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
