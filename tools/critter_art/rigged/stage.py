"""One Blender scene kept for a whole run: the skin goes in once (with its fur), each picture only moves its points.
Three renders a picture, as before: light (D), shine (G), where each pixel is (P); the paint is then looked up where
that bit of skin was at rest."""
import os
import bpy
import numpy as np
from mathutils import Vector
from scipy.spatial import cKDTree
import studio
from base import hexc


class Stage:
    def __init__(self, m, res=(640, 640), ss=2, samples=24, fur=None, grain=(70, .22), wall=None, shadow=True):
        self.m, self.res, self.ss, self.samples, self.wall, self.shadow = m, res, ss, samples, wall, shadow
        s = self.s = studio._scene(res[0] * ss, samples)
        s.render.resolution_x, s.render.resolution_y = res[0] * ss, res[1] * ss
        me = self.me = bpy.data.meshes.new("m")
        V, Fc = m.V, m.Fc
        me.vertices.add(len(V))
        me.vertices.foreach_set("co", V.ravel())
        me.loops.add(Fc.size)
        me.loops.foreach_set("vertex_index", Fc.ravel())
        me.polygons.add(len(Fc))
        me.polygons.foreach_set("loop_start", np.arange(0, Fc.size, 3, dtype=np.int32))
        me.update()
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        a = me.color_attributes.new("gloss", "FLOAT_COLOR", "POINT")
        a.data.foreach_set("color", np.repeat(m.gloss[:, None], 4, 1).astype(np.float32).ravel())
        o = self.o = bpy.data.objects.new("m", me)
        s.collection.objects.link(o)
        if fur is not None:
            studio._fur(o, me, np.clip(1 - m.gloss / .04, 0, 1), fur, V, m.sc.short)
        studio.GRAIN[:] = grain
        self.mats = {k: studio._mat(k) for k in "DGP"}
        me.materials.append(self.mats["D"])
        self.floor = None
        if shadow:
            if wall:
                n = 24
                prof = [(-14, 0)] + [(4 + 3 * np.sin(a * np.pi / 2 / n), 3 - 3 * np.cos(a * np.pi / 2 / n)) for a in range(n + 1)] + [(7, 16)]
                vs = []
                for y, z in prof:
                    vs += [(-18, y, z), (18, y, z)]
                sm = bpy.data.meshes.new("sweep")
                sm.from_pydata(vs, [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)])
                sm.polygons.foreach_set("use_smooth", [True] * len(sm.polygons))
                self.floor = bpy.data.objects.new("sweep", sm)
                s.collection.objects.link(self.floor)
                wm = bpy.data.materials.new("wall")
                wm.use_nodes = True
                wb = next(n_ for n_ in wm.node_tree.nodes if n_.type == "BSDF_PRINCIPLED")
                wb.inputs["Base Color"].default_value = (1, 1, 1, 1)
                wb.inputs["Roughness"].default_value = .9
                sm.materials.append(wm)
            else:
                bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
                self.floor = bpy.context.object
                self.floor.is_shadow_catcher = True

    def camera(self, at, frm, scale):
        cam = self.s.camera
        cam.data.ortho_scale = scale
        cam.location = frm
        cam.rotation_euler = (Vector(at) - Vector(frm)).to_track_quat("-Z", "Y").to_euler()

    def shot(self, V, A, out, bg=None):
        """V: the posed skin; A: each point's own turn (from Model.skin)."""
        s, me, m, ss = self.s, self.me, self.m, self.ss
        RW, RH = self.res
        me.vertices.foreach_set("co", np.ascontiguousarray(V, np.float32).ravel())
        me.update()
        bg_ = s.world.node_tree.nodes["Background"].inputs[1]

        def go(kind, n, denoise=True):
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
        Ai = np.linalg.inv(A[np.unique(idx)])
        lut = np.zeros(len(V), np.int64)
        lut[np.unique(idx)] = np.arange(len(Ai))
        Pm = (m.V[idx] + np.einsum("nij,nj->ni", Ai[lut[idx]], Pw - V[idx])).astype(np.float32)
        pc = m.sc.colour(Pm)
        paint = pc[:, :3]
        q = Pm * 95
        mot = np.sin(q[:, 0] * 1.3 + np.sin(q[:, 1] * 1.7) * 2) * np.sin(q[:, 1] * 1.1 + np.sin(q[:, 2] * 1.9) * 2) * np.sin(q[:, 2] * 1.5 + np.sin(q[:, 0]) * 2)
        paint = paint * (1 + (.07 * mot * (1 - np.clip(pc[:, 3] * 2, 0, 1)))[:, None])
        img = np.zeros((RH * ss, RW * ss, 4), np.float32)
        if self.wall:
            img[..., :3] = D[..., :3] * hexc(self.wall) * studio.EXPO
            img[..., 3] = 1
        elif self.shadow:
            sh = np.clip(D[..., 3], 0, 1) * .55
            img[..., 3] = sh
            img[..., :3] = np.array([.05, .06, .12], np.float32) * sh[..., None]
        Dm = D[mk][:, :3]
        img[mk, :3] = (paint * (Dm + .10 * np.sqrt(paint) * np.clip(1.2 - Dm, 0, 1)) + G[mk][:, :3]) * studio.EXPO
        img[mk, 3] = 1
        img = img.reshape(RH, ss, RW, ss, 4).mean((1, 3))
        al = img[..., 3:]
        rgb = np.clip(np.where(al > 1e-5, img[..., :3] / np.maximum(al, 1e-5), 0), 0, None)
        rgb = rgb / (1 + .12 * rgb)
        srgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.clip(rgb, 1e-6, None) ** (1 / 2.4) - .055)
        o8 = (np.clip(np.concatenate([srgb, al], 2), 0, 1) * 255 + .5).astype(np.uint8)
        from PIL import Image
        im = Image.fromarray(o8, "RGBA")
        if bg:
            b = Image.new("RGBA", im.size, bg)
            b.alpha_composite(im)
            im = b.convert("RGB")
        im.save(out)
        return im
