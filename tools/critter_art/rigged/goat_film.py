"""goat_film.py <kind> <out> [moves]: Cragkid and Summitgoat's films: quad_film's moves on goat.py."""
import os, sys
sys.path.insert(0, "/tmp/jk")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["QUAD"] = "goat"
import quad_film
from quad_film import *  # noqa: F401,F403

if __name__ == "__main__":
    quad_film.main()
