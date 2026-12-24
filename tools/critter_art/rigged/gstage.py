"""Clementine's Stage: the shared Stage, plus light that a critter gives off itself (a glowing throat, a firefly).
m.glow(Pm) -> (N, 3) linear colour the skin shines with at its rest position; the glow is added on top of the lit
paint, and a soft halo is spread round it (worked out at quarter size)."""
import numpy as np
from PIL import Image, ImageFilter
import studio
from base import hexc
from stage import Stage
from scipy.spatial import cKDTree


class GlowStage(Stage):
    def shot(self, V, A, out, bg=None, halo=.55):
        s, me, m, ss = self.s, self.me, self.m, self.ss
        RW, RH = self.res
        me.vertices.foreach_set("co", np.ascontiguousarray(V, np.float32).ravel())
        me.update()
        bg_ = s.world.node_tree.nodes["Background"].inputs[1]

        def go(kind, n, denoise=True):
            import bpy
            me.materials[0] = self.mats[kind]
            s.cycles.samples = n
            s.cycles.use_denoising = denoise
            s.render.filepath = f"{studio.TMP}/{kind}.exr"
            bpy.ops.render.render(write_still=True)
            return studio._read(f"{studio.TMP}/{kind}.exr")
        if self.floor:
            self.floor.hide_render = False
            self.floor.location.z = float(V[:, 2].min()) + .004 if not self.wall else min(0.0, float(V[:, 2].min())) + .004
        bg_.default_value, s.cycles.filter_width = .32, 1.5
        D = go("D", self.samples)
        if self.floor:
            self.floor.hide_render = True
        bg_.default_value = .06
        G = go("G", max(self.samples // 2, 8))
        bg_.default_value, s.cycles.filter_width = 0, .01
        P = go("P", 1, False)
        mk = P[..., 3] > .5
        Pw = P[mk][:, :3]
        _d, idx = cKDTree(V).query(Pw, workers=-1)
        u = np.unique(idx)
        Ai = np.linalg.inv(A[u])
        lut = np.zeros(len(V), np.int64)
        lut[u] = np.arange(len(Ai))
        Pm = (m.V[idx] + np.einsum("nij,nj->ni", Ai[lut[idx]], Pw - V[idx])).astype(np.float32)
        pc = m.sc.colour(Pm)
        paint = pc[:, :3]
        q = Pm * 95
        mot = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2)
        paint = paint * (1 + (.05 * mot * (1 - np.clip(pc[:, 3] * 2, 0, 1)))[:, None])
        img = np.zeros((RH * ss, RW * ss, 4), np.float32)
        if self.wall:
            img[..., :3] = D[..., :3] * hexc(self.wall) * studio.EXPO
            img[..., 3] = 1
        elif self.shadow:
            sh = np.clip(D[..., 3], 0, 1) * .55
            img[..., 3] = sh
            img[..., :3] = np.array([.05, .06, .12], np.float32) * sh[..., None]
        Dm = D[mk][:, :3]
        glow = m.glow(Pm) if hasattr(m, "glow") else np.zeros_like(paint)
        img[mk, :3] = (paint * (Dm + .10 * np.sqrt(paint) * np.clip(1.2 - Dm, 0, 1)) + G[mk][:, :3]) * studio.EXPO + glow
        img[mk, 3] = 1
        img = img.reshape(RH, ss, RW, ss, 4).mean((1, 3))
        if halo and glow.max() > 0:  # light spilling round the glowing bits
            gi = np.zeros((RH * ss, RW * ss, 3), np.float32)
            gi[mk] = glow
            gi = gi.reshape(RH, ss, RW, ss, 3).mean((1, 3))
            sc = 4
            small = gi.reshape(RH // sc, sc, RW // sc, sc, 3).mean((1, 3))
            mx = max(float(small.max()), 1e-6)
            im8 = Image.fromarray((np.clip(small / mx, 0, 1) * 255).astype(np.uint8))
            bl = np.asarray(im8.filter(ImageFilter.GaussianBlur(RW / sc * .035)).resize((RW, RH), Image.BILINEAR)).astype(np.float32) / 255 * mx * halo
            a_h = np.clip(bl.max(2) * 1.6, 0, .85)
            al0 = img[..., 3]
            # premultiplied: add the halo light; where it is over nothing it brings its own (soft) alpha
            img[..., :3] += bl * (1 - al0[..., None] * .4)
            img[..., 3] = al0 + a_h * (1 - al0)
        al = img[..., 3:]
        rgb = np.clip(np.where(al > 1e-5, img[..., :3] / np.maximum(al, 1e-5), 0), 0, None)
        rgb = rgb / (1 + .12 * rgb)
        srgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.clip(rgb, 1e-6, None) ** (1 / 2.4) - .055)
        o8 = (np.clip(np.concatenate([srgb, al], 2), 0, 1) * 255 + .5).astype(np.uint8)
        im = Image.fromarray(o8, "RGBA")
        if bg:
            b = Image.new("RGBA", im.size, bg)
            b.alpha_composite(im)
            im = b.convert("RGB")
        im.save(out)
        return im
