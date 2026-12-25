"""gecko_film.py <kind> <out> [moves]: Gemko and Prismander's films: quad_film's moves on gecko.py."""
import os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "gecko"
import quad_film
from quad_film import *  # noqa: F401,F403

if __name__ == "__main__":
    quad_film.main()
