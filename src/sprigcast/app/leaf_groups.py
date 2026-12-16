"""Leaf kinds grouped the way a streamer thinks of them (user 2026-12-16: "finding everything easily"): for the
Leaves list's search and kind filter, and for Swap With (a leaf swapped for another of its group keeps its place,
size, crop and look)."""

from __future__ import annotations

from sprigcast.core.scene import PART_KIND

# (group, label): in the order the filter lists them
GROUPS = (
    ("cameras", "Cameras"),
    ("screens", "Screens and Games"),
    ("pages", "Web Pages"),
    ("pictures", "Pictures and Videos"),
    ("text", "Text and Chat"),
    ("sprigs", "Sprigs"),
    ("sounds", "Sounds"),
    ("plugins", "Plugins"),
)
_BY_KIND = {
    "camera": "cameras", "android_screen": "cameras",
    "display_capture": "screens", "window_capture": "screens", "game_capture": "screens",
    "browser": "pages",
    "image": "pictures", "media": "pictures", "color": "pictures",
    "text": "text", "chat": "text",
    PART_KIND: "sprigs",
    "audio_input": "sounds", "audio_output": "sounds", "app_audio": "sounds",
}


def group_of(kind: str) -> str:
    """The group a leaf kind is in; a kind SprigCast doesn't have built in is a plugin's."""
    return _BY_KIND.get(kind, "plugins")


def matches(config, text: str = "", group: str = "") -> bool:
    """A leaf the Leaves list shows for this search: every typed word in its name or its kind (any case), and in the
    picked group ("" for all)."""
    if group and group_of(config.kind) != group:
        return False
    words = str(text or "").casefold().split()
    if not words:
        return True
    hay = f"{config.name} {config.kind.replace('_', ' ')} {dict(GROUPS).get(group_of(config.kind), '')}".casefold()
    return all(word in hay for word in words)


def swap_choices(collection, source_id: str) -> list:
    """Other leaves this one could be swapped for (Swap With): the same group, not sounds or sprigs (those are placed
    differently), A to Z by name."""
    config = next((c for c in collection.sources if c.id == source_id), None)
    if config is None:
        return []
    group = group_of(config.kind)
    if group in ("sounds", "sprigs"):
        return []
    found = [c for c in collection.sources
             if c.id != source_id and group_of(c.kind) == group and c.settings.get("capture_of") is None]
    return sorted(found, key=lambda c: c.name.casefold())
