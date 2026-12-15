"""Leaf Record (user 2026-12-15, in place of Source record's canvas copy): a leaf records its own file next to the
recording, and the sounds you send to it go in that file, so an editor gets the capture card and the webcam apart.

Set in one place each (user: "would this not be doubling it up"):
- the leaf: its right-click Leaf Record switch, settings["leaf_record"]
- a sound: a pill for each recorded leaf under its Goes To, settings["leaf_records"] = [leaf ids]
Settings > Recording only lists what records. Root's output/source_record.py reads both keys and makes the files.
"""

from __future__ import annotations

from sprigcast.output.source_record import ON, SENT, iso_max, recorded_leaves, sounds_for
# What can record on its own: cameras and capture cards, screens and windows, phones (each sends its own picture)
KINDS = ("camera", "android_screen", "display_capture", "window_capture", "game_capture")


def most(encoder=None) -> int:
    """How many leaves can record on their own with this garden's recording encoder (3, or 1 on the CPU)."""
    return int(iso_max(encoder))


def can_record(config) -> bool:
    if config is None:
        return False
    if config.kind in KINDS:
        return True
    from sprigcast.app import phone_camera

    return phone_camera.is_phone(config)


def is_on(config) -> bool:
    return bool(config is not None and (config.settings or {}).get(ON))


def set_on(config, on: bool) -> None:
    config.settings = {**(config.settings or {}), ON: bool(on)}


def recorded(collection) -> list:
    """The leaves that record on their own, in the garden's order."""
    return [s for s in recorded_leaves(collection) if can_record(s)]


def room_for_one_more(collection) -> bool:
    return len(recorded(collection)) < most(collection.recording.encoder)


def sent_to(config) -> list[str]:
    """The leaf ids a sound goes to (its own pills)."""
    return [str(i) for i in (config.settings or {}).get(SENT, []) or []]


def sounds_in(collection, leaf_id: str) -> list:
    """The sounds in a leaf's file: those sent to it, else its own sound (a capture card's)."""
    return sounds_for(collection, leaf_id)


def summary(collection) -> list[tuple[str, str]]:
    """(leaf name, what's heard in it) per leaf that records, for Settings > Recording."""
    from sprigcast.core.lang import tr

    rows = []
    for leaf in recorded(collection):
        sounds = sounds_in(collection, leaf.id)
        rows.append((leaf.name, " + ".join(s.name for s in sounds) if sounds else tr("no sound")))
    return rows
