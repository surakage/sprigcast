"""Filters that used to be store plugins, built into SprigCast (user 2026-12-27: "Rename them properly and add them
as a part of the base so no more filter plug-ins", "Make sure it is lightweight").

Each file still registers its filters, actions, hotkeys and menus the way it did as a plugin, and is loaded the same
way (plugins.load_plugin_file, module "sprigcast_plugin_<id>"), so saved gardens, hotkeys and apps that name them
keep working. They are loaded at start with the other plugins; a copy someone added from the store before is
deleted at start (plugin_store.refresh_installed), so there is only ever one.

Their drawing was always the engine's: loading all seven costs about 3 ms and 0.7 MB of Python (Oak, 2026-12-27).
"""

from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)

FOLDER = Path(__file__).parent
# Each old plugin id and the filter kinds it registers (the kinds saved in gardens never change).
BUILT_IN: dict[str, tuple[str, ...]] = {
    "barrel_roll": ("barrel_roll",),
    "freeze": ("freeze",),
    "hang": ("hang",),
    "hide_it": ("pixelate", "blackout"),
    "move": ("move", "move_value", "move_sound", "move_camera"),
    "tilt": ("tilt",),
    "prism": ("shader",),
}
KINDS = frozenset(k for kinds in BUILT_IN.values() for k in kinds)


def path(plugin_id: str) -> Path:
    return FOLDER / f"{plugin_id}.py"


def load(plugin_id: str) -> str | None:
    """Load one (again): an error, or None when it worked."""
    from sprigcast.plugins import load_plugin_file

    return load_plugin_file(path(plugin_id))


def load_all() -> dict[str, str]:
    """Load every built-in filter; {id: error} for any that failed (each is logged, none stops the others)."""
    failed = {}
    for plugin_id in BUILT_IN:
        try:
            error = load(plugin_id)
        except Exception as exc:  # noqa: BLE001 - one filter failing never stops SprigCast from opening
            error = str(exc)
        if error:
            log.warning("built-in filter %s didn't load: %s", plugin_id, error)
            failed[plugin_id] = error
    return failed


def unload(plugin_id: str) -> None:
    """Forget one's filters, actions, hotkeys and menus (tests; the app never does)."""
    from sprigcast.plugin_store import forget

    forget(plugin_id)
