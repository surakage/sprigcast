"""fawn_film.py <kind> <out> [moves]: the films of fawn.py's family (quad_film's moves with lq_film's changes)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "fawn"
import lq_film  # noqa: F401
import quad_film
from quad_film import *  # noqa: F401,F403

if __name__ == "__main__":
    quad_film.main()
