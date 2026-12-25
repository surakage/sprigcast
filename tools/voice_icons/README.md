# Voice icons

`icons3d.py OUT [name ...]` models and renders each voice's icon in the props' finish (real materials, three soft
lights, no outline), one function per icon, named as the voice's `icon` in `core/voices.py`.

Needs Blender as a Python module: Python 3.13 and `pip install bpy==5.3.1`. `PX=224 SAMPLES=160` are the shipped
settings; the app's copies in `src/sprigcast/app/art/voices/` are those shrunk to 144 px and saved as WebP (quality 92).
