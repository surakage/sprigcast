"""Plugins that aren't a sprig but link to one (user 2027-01-02: "plugins that does not show up as a sprig like face
critter make a simple way to access it from the sprig it links to"): the camera Critter Faces is worn on, the mic
Voice Changer changes. Each linked leaf gets a row on its card (and a line in its right-click menu) named after the
plugin, opening its first page button (Filter Gallery, Voices), else its Settings.

A Tool plugin says what it links to with an optional classmethod `linked_to(collection) -> [source ids]`. One that
only declares `camera_keys` (cameras_pick) links to its picked cameras, none picked: every camera. Shown whenever the
plugin is added, on or off: turning it back on is a reason to go there (Thyme)."""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)


def _tools() -> list:
    """Every added Tool plugin's TOOL, once each."""
    seen, out = set(), []
    for name, module in list(sys.modules.items()):
        if not (name.startswith("sprigcast_plugin_") or name.startswith("sprigcast.store.")):
            continue
        tool = getattr(module, "TOOL", None)
        if tool is not None and id(tool) not in seen:
            seen.add(id(tool))
            out.append(tool)
    return out


def _camera_links(tool, collection) -> list[str]:
    try:
        values = {**(getattr(tool, "defaults", None) or {}), **(tool.load_settings() or {})}
    except Exception:  # noqa: BLE001 (its settings unreadable: no row)
        return []
    picked = [str(c) for key in sorted(tool.camera_keys) for c in (values.get(key) or [])]
    cameras = [s.id for s in collection.sources if s.kind == "camera"]
    return [c for c in cameras if c in picked] if picked else cameras


def linked_ids(tool, collection) -> list[str]:
    """The leaves this plugin links to."""
    try:
        if hasattr(tool, "linked_to"):
            return [str(i) for i in tool.linked_to(collection) or []]
        if getattr(tool, "camera_keys", None):
            return _camera_links(tool, collection)
    except Exception:  # noqa: BLE001 (a plugin's mistake never breaks a card)
        log.debug("plugin links: %s couldn't say what it links to", getattr(tool, "kind", "?"), exc_info=True)
    return []


def linked_tools(collection, source_id: str) -> list:
    """The added plugins linked to this leaf, by name."""
    found = [tool for tool in _tools() if str(source_id) in linked_ids(tool, collection)]
    return sorted(found, key=lambda t: str(getattr(t, "label", "") or getattr(t, "kind", "")))


def label(tool) -> str:
    return str(getattr(tool, "label", "") or getattr(tool, "kind", ""))


def open_tool(tool, window, where: str) -> None:
    """Its first page button (Filter Gallery, Voices), else Tools › Plugins on it."""
    buttons = tuple(getattr(tool, "page_buttons", None) or ())
    log.info("plugin links: %s opened from the %s of the thing it links to", getattr(tool, "kind", "?"), where)
    if buttons:
        getattr(tool, buttons[0][1])(window)
        return
    from sprigcast.app.plugins_window import open_plugins

    open_plugins(window, "yours", find=label(tool))
