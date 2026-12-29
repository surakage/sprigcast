# Sound board icons

`icons3d.py OUT [id ...]` models and renders each sound's icon for the phone's Go Live sound board, in the same
prop finish as the voice icons (it loads `../voice_icons/icons3d.py` for the lights, camera, materials and shapes).
One function per sound, named as its id in `companion/assets/fun/sounds.json` with `-` as `_`.

Needs Blender as a Python module: Python 3.13 and `pip install bpy==5.3.1`. `PX=224 SAMPLES=160` are the shipped
settings; the phone's copies in `companion/assets/fun/sound-art/` are those cropped to the drawing (8% margin), shrunk to 112 px and saved as WebP
(quality 92).

Finish (user 12-29): true to life, no fur except on things that really have it (`mat(fur=True)`). Lit by Poly
Haven's CC0 studio_small_09 HDRI at .6 (reflections at 35% of that) with the voice lights at .35 and a warm rim
light; 85 mm camera; Standard view. Real CC0 scans come from Poly Haven through `scan()` where one exists (see
CREDITS.md). The Stream Deck keys use the same settings.
