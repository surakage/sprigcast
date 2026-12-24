"""The letter board's two tiles (an empty felt one and a lacquered face) for Lucky Leaf Wheel: python tiles.py OUTDIR"""
import bpy, sys, math
from pathlib import Path
exec(Path(__file__).with_name("wheel.py").read_text().replace('disc("wedges"); disc("top"); still()', ""))
def tile(name, col, rough, coat, felt=False):
    s = scene(320); bpy.data.objects["c"].data.ortho_scale = 1.25
    bpy.data.objects["c"].location = (0, 0, 5)
    light("key", (-2, 3, 5), 220, 3); light("fill", (2, -2, 4), 50, 4)
    walnut = mat("walnut", "#5a3820", wood=True, rough=.35, coat=.45)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0)); fr = bpy.context.object; fr.scale = (1.0, 1.18, .12)
    fr.data.materials.clear(); fr.data.materials.append(walnut); bevel(fr, .09, 6)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, .07)); f = bpy.context.object; f.scale = (.84, 1.02, .06)
    f.data.materials.clear(); f.data.materials.append(mat("face", col, rough=rough, coat=coat, bump=.25 if felt else .04, grain=220 if felt else 60)); bevel(f, .06, 6)
    s.render.resolution_x = int(320*1.0/1.18); s.render.resolution_y = 320
    s.render.filepath = f"{OUT}/{name}.png"; bpy.ops.render.render(write_still=True)
tile("tile_empty", "#2d6a43", .85, 0, felt=True)
tile("tile_face", "#f7f1e3", .3, .5)
