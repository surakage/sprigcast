"""Tilt: lean a picture back, turn it sideways or roll it, in real depth.

Add Tilt in a source's Filters window (or on one thing in a bloom). Tilt leans the top away or toward you, Turn
swings a side away like a door, Roll turns it flat like a wheel, and Depth says how strong the near-and-far
look is (0 = none). Spin keeps it turning by itself, that many turns a second.

A camera leaned a little with a Shape and a Shadow reads as a card standing in the scene.

Built into SprigCast (user 2026-12-27): it sits in every leaf's Filters list, no plugin to add.
"""

from __future__ import annotations

from sprigcast.core.filters import Field, register_filter

PLUGIN = {"id": "tilt", "name": "Tilt", "version": 70, "adds": "Effect",
          "works_with": "Any Leaf or sprig",
          "about": "Lean, turn and roll a picture in real depth, or keep it turning by itself.",
          "new": "Tidier names, the same as every 0.7 plugin (version 70)."}

register_filter("tilt", "Tilt", "video", [
    Field("tilt", "Tilt", 0.0, -180.0, 180.0, 1.0, "°"),
    Field("turn", "Turn", 25.0, -180.0, 180.0, 1.0, "°"),
    Field("roll", "Roll", 0.0, -180.0, 180.0, 1.0, "°"),
    Field("depth", "Depth", 50.0, 0.0, 100.0, 1.0),
    Field("spin", "Spin", 0.0, -2.0, 2.0, 0.05, " turns/s"),
])(None)
