"""What theme.py's helpers were asked for and gave back this run (restyle.py reads it to paint a new theme in place).

theme.py wraps its own helpers with `remember` as it finishes loading. Each style sheet or color a helper returns is
kept with the arguments it was asked with, so a new theme can ask the same again and pair old colors with new ones
(a rim, a shade, a pick's fill), and each icon it returns is kept by its cache key, so an open button's icon can be
drawn again. Kept apart from theme.py so a reload of theme.py keeps what was recorded.
"""

from __future__ import annotations

import functools

LIMIT = 20_000  # distinct calls kept (a run asks a few thousand)
styles: dict[tuple, str] = {}  # (helper, args, kwargs) -> the string it gave
icons: dict[int, tuple] = {}  # an icon's cache key -> (helper, args, kwargs)


_PLAIN = (str, int, float, bool, type(None))


def _plain(value) -> bool:
    if isinstance(value, _PLAIN):
        return True
    return isinstance(value, tuple) and all(_plain(v) for v in value)


def remember(name: str, fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        out = fn(*args, **kwargs)
        if not (all(_plain(a) for a in args) and all(_plain(v) for v in kwargs.values())):
            return out  # (a widget or color object: never kept alive here)
        try:
            if isinstance(out, str):
                if "#" in out and len(styles) < LIMIT:
                    key = (name, args, tuple(sorted(kwargs.items())))
                    hash(key)
                    styles.setdefault(key, out)
            elif hasattr(out, "cacheKey") and len(icons) < LIMIT:
                icons[out.cacheKey()] = (name, args, kwargs, out, fn)  # (held: its key is never handed on)
        except TypeError:  # unhashable arguments: not kept
            pass
        return out

    wrapper.__remembered__ = True
    return wrapper


def wrap_module(module) -> None:
    """Every public helper defined in `module` (not imported ones, not classes), wrapped once."""
    for key, value in list(vars(module).items()):
        if key.startswith("__") or not callable(value) or isinstance(value, type):
            continue
        if getattr(value, "__module__", None) != module.__name__ or getattr(value, "__remembered__", False):
            continue
        setattr(module, key, remember(key, value))
