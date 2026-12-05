"""A new theme or colors on Apply, with no restart (user 2026-12-04: "theme/text size/colors apply live on Apply").

Every window's look is written into style sheets and icons as it is built, from theme.py's colors. A new theme is
therefore applied in four steps, all in a moment and with the engine, stream and recording untouched:

1. theme.py is read again (importlib.reload keeps the same module object, so every `theme.X` read from now on
   gets the new colors: everything painted by hand follows at its next paint).
2. A map from each old color to its new one: the palette's names side by side, and every color string or style
   sheet theme.py works out from them, compared token by token (so its shades and rims map too).
3. The app's palette and style sheet are applied again (theme.apply_theme).
4. Every open widget's style sheet, and every color constant other modules worked out at their import, has its
   colors swapped through the map; icons drawn by icons.icon in an old color are drawn again in the new one.

Text size and spacing are measured into every layout as it is built, so those still reopen SprigCast.
"""

from __future__ import annotations

import importlib
import logging
import re
import sys
import time
import weakref
from collections import Counter

log = logging.getLogger(__name__)

_HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def _colors_in(value) -> list[str]:
    if isinstance(value, str):
        return [c.lower() for c in _HEX.findall(value)]
    if isinstance(value, (tuple, list)):
        return [c for v in value for c in _colors_in(v)]
    if isinstance(value, dict):
        return [c for v in value.values() for c in _colors_in(v)]
    return []


def _snapshot(module) -> dict[str, list[str]]:
    """Every public name in `module` that holds colors, and the colors in it, in order."""
    out = {}
    for name, value in vars(module).items():
        if name.startswith("__") or callable(value):
            continue
        found = _colors_in(value)
        if found:
            out[name] = found
    return out


def _type_dots(theme) -> dict[str, list[str]]:
    """The sound type colors (Game, Voice ...) this look draws with: worked out per theme, not kept in a name."""
    try:
        return {f"type {k}": [v.lower()] for k, v in theme.type_colors().items()}
    except Exception:  # noqa: BLE001
        return {}


def color_votes(before: dict[str, list[str]], after: dict[str, list[str]]) -> dict[str, Counter]:
    """Old color -> how often each new color took its place, from the same names before and after. A name that is
    one color (DISC_ICON, PANEL ...) leads: it says what that color is for; a style sheet's colors pair up
    in order and count once each."""
    votes: dict[str, Counter] = {}
    for name, old in before.items():
        new = after.get(name)
        if not new or len(new) != len(old):
            continue
        weight = 1000 if len(old) == 1 else 1
        for a, b in zip(old, new):
            votes.setdefault(a, Counter())[b] += weight
    return votes


def _winners(votes: dict[str, Counter]) -> dict[str, str]:
    from sprigcast.app import theme

    # white icons on job colors, the pearl buttons and their shades: the same in every theme
    fixed = set(theme.FIXED_COLORS) | set(_colors_in(theme.pearl_disc(38))) | set(_colors_in(theme.pearl_mute_disc(30)))
    return {a: c.most_common(1)[0][0] for a, c in votes.items()
            if a not in fixed and c and c.most_common(1)[0][0] != a}


def color_map(before: dict[str, list[str]], after: dict[str, list[str]]) -> dict[str, str]:
    """Old color -> new color (color_votes: where an old color went more than one way, the most votes win)."""
    return _winners(color_votes(before, after))


def swap(text: str, mapping: dict[str, str]) -> str:
    if not mapping or "#" not in text:
        return text
    return _HEX.sub(lambda m: mapping.get(m.group(0).lower(), m.group(0)), text)


def _swap_value(value, mapping):
    if isinstance(value, str):
        return swap(value, mapping)
    if isinstance(value, tuple):
        return tuple(_swap_value(v, mapping) for v in value)
    if isinstance(value, list):
        value[:] = [_swap_value(v, mapping) for v in value]
        return value
    if isinstance(value, dict):
        for k in list(value):
            value[k] = _swap_value(value[k], mapping)
        return value
    return value


def _swap_modules(mapping: dict[str, str]) -> int:
    """The color constants other modules worked out at import (BAR_BUTTON_STYLE, GO_STYLE ...): new pop-ups and
    rows built from now on use the new colors."""
    changed = 0
    for name, module in list(sys.modules.items()):
        if not name.startswith("sprigcast.app.") or name in ("sprigcast.app.theme", __name__) or module is None:
            continue
        for key, value in list(vars(module).items()):
            if key.startswith("__") or callable(value) or not _colors_in(value):
                continue
            new = _swap_value(value, mapping)
            if new is not value or isinstance(value, (list, dict)):
                setattr(module, key, new)
                changed += 1
    for name, module in list(sys.modules.items()):  # colors a module works out again itself (sound types ...)
        refresh = getattr(module, "restyle_refresh", None) if name.startswith("sprigcast.app.") and module else None
        if callable(refresh):
            try:
                refresh()
            except Exception:
                log.exception("restyle: %s couldn't work its colors out again", name)
    return changed


def _swap_widgets(app, mapping: dict[str, str], made: dict, theme_made: dict) -> int:
    from sprigcast.app import icons

    changed = 0
    for widget in app.allWidgets():
        sheet = widget.styleSheet()
        if sheet and "#" in sheet:
            new = swap(sheet, mapping)
            if new != sheet:
                widget.setStyleSheet(new)
                changed += 1
        icons.recolor_widget(widget, mapping, made)
        _recolor_theme_icon(widget, mapping, theme_made)
        _redraw_own(widget, mapping)
    return changed


def _swap_args(args, mapping):
    return tuple(_swap_args(a, mapping) if isinstance(a, tuple) else swap(a, mapping) if isinstance(a, str) else a
                 for a in args)


def _with_helpers(theme, votes: dict[str, Counter]) -> dict[str, str]:
    """The map widened by every style sheet or color theme.py's helpers gave this run, asked for again in the new
    theme (their arguments' colors mapped first): a pick's silver, a button's rim and shades pair up this way."""
    from sprigcast.app import style_calls

    mapping = _winners(votes)  # the helpers' arguments are mapped with the names' own map
    for (name, args, kwargs), old in list(style_calls.styles.items()):
        fn = getattr(theme, name, None)
        if fn is None:
            continue
        try:
            new = fn(*_swap_args(args, mapping), **{k: (swap(v, mapping) if isinstance(v, str) else v)
                                                    for k, v in kwargs})
        except Exception:  # noqa: BLE001, S112  (a helper that can't be asked again adds nothing)
            continue
        olds, news = _colors_in(old), _colors_in(new) if isinstance(new, str) else []
        if len(olds) != len(news):
            continue
        for a, b in zip(olds, news):
            votes.setdefault(a, Counter())[b] += 1
    return _winners(votes)


def _recolor_theme_icon(widget, mapping, made_before: dict) -> None:
    """A button's icon from a theme.py helper (cross_icon ...): asked for again with its colors mapped."""
    from PySide6.QtGui import QIcon

    getter = getattr(widget, "icon", None)
    if getter is None or not callable(getter) or not hasattr(widget, "setIcon"):
        return
    try:
        current = getter()
    except TypeError:
        return
    if not isinstance(current, QIcon) or current.isNull():
        return
    made = made_before.get(current.cacheKey())
    if made is None:
        return
    _name, args, kwargs, _out, fn = made
    try:
        widget.setIcon(fn(*_swap_args(args, mapping), **kwargs))
    except Exception:  # noqa: BLE001, S110  (its old icon stays)
        pass


def _redraw_own(widget, mapping) -> None:
    """A widget that draws its own picture from a `colour` it keeps (a sound type's dot): the color mapped, then its
    `restyle_redraw()`."""
    colour = getattr(widget, "colour", None)
    recolour = getattr(widget, "recolour", None)
    if callable(recolour):  # it knows its color's job: asked again rather than mapped
        widget.colour = recolour()
    elif isinstance(colour, str) and colour.startswith("#"):
        widget.colour = mapping.get(colour.lower(), colour)
    redraw = getattr(widget, "restyle_redraw", None)
    if callable(redraw):
        redraw()


def look_waiting() -> bool:
    """A theme or colors saved that this run isn't painted in, with the same text size and spacing (those reopen)."""
    from sprigcast.app import theme

    if theme.chosen_text_size() != theme.text_size_in_use or theme.chosen_spacing() != theme.spacing_in_use:
        return False
    picked = theme.chosen_theme()
    return theme.chosen_colors() != theme.colors_in_use or (picked != "system" and picked != theme.theme_in_use)


_hooks: list = []  # weak references to what repaints its own icons on a new look (on_new_look)


def on_new_look(callback) -> None:
    """`callback()` after a new theme is painted in place: for icons a widget builds itself (Live | Build's icons
    with their picked and unpicked inks). A bound method is held weakly, so its widget can go."""
    _hooks.append(weakref.WeakMethod(callback) if hasattr(callback, "__self__") else (lambda: callback))


def _run_hooks() -> None:
    for ref in list(_hooks):
        callback = ref()
        if callback is None:
            _hooks.remove(ref)
            continue
        try:
            callback()
        except RuntimeError:  # its widget is gone
            _hooks.remove(ref)
        except Exception:
            log.exception("restyle: a repaint hook failed")


def apply_new_look(app) -> bool:
    """Steps 1-4 above. False (and nothing changed) when the theme can't be read again."""
    from sprigcast.app import icons, theme

    started = time.perf_counter()
    from sprigcast.app import style_calls

    made, theme_made = dict(icons._made), dict(style_calls.icons)  # before any new icon is drawn
    style_calls.icons.clear()
    before = {**_snapshot(theme), **_type_dots(theme)}
    kept = {k: getattr(theme, k) for k in ("_system_style", "looks_applied", "text_size_in_use", "spacing_in_use",
                                           "_spare_holder")}
    try:
        importlib.reload(theme)
    except Exception:
        log.exception("restyle: the theme couldn't be read again")
        return False
    for key, value in kept.items():  # once per run: fonts, text size and spacing were set at start
        setattr(theme, key, value)
    votes = color_votes(before, {**_snapshot(theme), **_type_dots(theme)})
    mapping = _with_helpers(theme, votes)
    theme.apply_theme(app)
    theme.looks_applied += 1
    modules = _swap_modules(mapping)
    icons.forget_colors()
    from PySide6.QtGui import QPixmapCache

    QPixmapCache.clear()  # Qt keeps drawn icons by their cache key, and a new icon can be handed an old one's key
    widgets = _swap_widgets(app, mapping, made, theme_made)
    _run_hooks()
    for window in app.topLevelWidgets():
        window.update()
    log.info("restyle: %d colors, %d constants, %d widgets in %.0f ms", len(mapping), modules, widgets,
             (time.perf_counter() - started) * 1000)
    return True
