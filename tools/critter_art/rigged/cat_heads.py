"""cat_heads.py <frames dir> <kind>: quad_heads.py for the cats (catfilm's own moves patched into quad_film first)."""
import os, runpy, sys
sys.path.insert(0, "/tmp/jk"); sys.path.insert(0, "/tmp/c1")
os.environ["QUAD"] = "cat"
import catfilm  # noqa: F401  patches quad_film.move / stand_move
runpy.run_path("/tmp/jk/quad_heads.py", run_name="__main__")
