"""Every modelled critter by name."""
import importlib
from parts import WHO
ALL = {}
for name in ("critters", "wood", "water", "bugs", "beasts", "sky", "things", "folk"):
    try:
        m = importlib.import_module(name)
    except ModuleNotFoundError as e:
        if e.name != name:
            raise
        continue
    ALL.update({k: v for k, v in vars(m).items() if callable(v) and getattr(v, "__module__", "") == name and not k.startswith("_") and k not in ("cheeks", "woolly")})
