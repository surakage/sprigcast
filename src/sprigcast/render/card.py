"""The graphics card SprigCast draws on, by name, for whoever shows it or asks whether the CPU draws instead
(app/lowend.py software_drawing). Empty until the engine has started."""

from __future__ import annotations

RENDERER = ""


def name_card(name: str) -> None:
    global RENDERER
    if name:
        RENDERER = name
