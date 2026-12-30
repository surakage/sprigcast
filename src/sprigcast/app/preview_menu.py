"""Right-click > Preview (user 2026-12-22 "remove it from the plugin settings and place it as a right click with each
having its own set of previews specific to that plugin"). A plugin on the canvas, its sprig, or its row in Sprigs lists
its own moments; a pick plays that one on the canvas, at its real place and size, with made-up names.
"""
from __future__ import annotations

from typing import Callable

from sprigcast.app import platform_logos
from sprigcast.app.labels import literal
from sprigcast.app.menu_look import row_icon
from sprigcast.core.lang import tr, tt

PLACES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}
MANY = 10  # more than this many from several platforms go in a list per platform (Alerts has over twenty)


def add_previews(menu, plugins: list[tuple[str, str, list[tuple[str, str, str]]]],
                 play: Callable[[str, str], object], on_air: bool):
    """Preview, added to `menu`. plugins: (leaf id, its name, its previews [(id, label, platform)]) each; a sprig
    holding several plugins gets a list for each. on_air: grayed, saying why."""
    sub = menu.addMenu(row_icon("play"), tt("Preview"))  # (user 2026-12-23) job tiles
    sub.setToolTipsVisible(True)
    menu.setToolTipsVisible(True)
    if on_air:
        sub.menuAction().setEnabled(False)
        sub.menuAction().setToolTip(tr("Viewers would see a preview while you're live or recording"))
        return sub
    sub.menuAction().setToolTip(tr("See how it looks on stream, with made-up names"))
    for source_id, name, sims in plugins:
        home = sub if len(plugins) == 1 else sub.addMenu(literal(name))
        _fill(home, source_id, sims, play)
    return sub


def _fill(menu, source_id: str, sims, play) -> None:
    from sprigcast.chat import tikfinity

    if not tikfinity.SUPPORTED:  # (Lichen, 0.7-3) TikTok comes through TikFinity's Windows app only: no TikTok
        sims = [s for s in sims if s[2] != "tiktok"]  # previews on Mac or Linux, where it can never happen
    from sprigcast.app import shown_places

    gone = shown_places.chat_hidden()  # (user 12-30) only the platforms you're on; a plugin for others alone keeps its own
    sims = [s for s in sims if s[2] not in gone] or sims
    by_place: dict[str, list[tuple[str, str]]] = {}
    for sim, label, place in sims:
        by_place.setdefault(place, []).append((sim, label))
    nested = len(by_place) > 1 and len(sims) > MANY
    for place, entries in by_place.items():
        logo = platform_logos.icon(place, 18) if place in PLACES else None
        home = menu
        if nested and place:
            home = menu.addMenu(logo, PLACES[place]) if logo is not None else menu.addMenu(place.title())
        for sim, label in entries:
            words = tt(label)
            act = home.addAction(logo, words) if logo is not None and home is menu else home.addAction(words)
            act.triggered.connect(lambda _=False, sid=source_id, one=sim: play(sid, one))
