"""Voice Changer: set up SprigCast's voices from Tools → Plugins, with the mic they change and one on/off switch.

Add it from Tools → Plugin store. Its page in Tools → Plugins then has:

    Settings   Voice Changer On: one switch. Off is your normal voice, and the voice you picked is kept for the
               next time it goes on.
               Mic: the mic your voice changes on. "Every Voice Mic" is every mic of type Voice.
    Voices     opens Tools → Voices: the Voice Store, Your Voices and Make a Voice.

It puts nothing on screen and adds no leaf. The voices themselves, and what they cost your PC, are SprigCast's own
(Tools → Voices works without this plugin too): a voice is a sound filter on the mic, about 32 ms later when the
pitch moves, nothing when it is switched off. Viewers' voices (a chat command's "Change Voice") go on the same mic.

From an app, a hotkey or the Stream Deck:
    {"do": "voice_changer.switch", "on": true}   on, off, or leave "on" out to flip it
    {"do": "voice_changer.get"}                  {"on", "voice", "mic"}

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
from typing import Any

from sprigcast.control.native import ApiError, register_action

log = logging.getLogger(__name__)

PLUGIN = {"id": "voice_changer", "name": "Voice Changer", "version": 3, "adds": "Tool",
          "works_with": "Works on its own",
          "about": "Change your voice on stream: pick the mic, flip one switch, and choose from 67 voices.",
          "new": "Its On switch is on its card and at the top of its settings. Voices opens from the mic it changes: "
                 "right-click it in Sound. Before: it was a row inside them."}


def _window():
    """The main window: it has the garden, and saves it."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for widget in app.topLevelWidgets() if app is not None else ():
        if hasattr(widget, "collection") and hasattr(widget, "open_voices"):
            return widget
    return None


def _mic_list(collection=None) -> list[tuple[str, str]]:
    from sprigcast import voice_actions

    found = [("", "Every Voice Mic")]
    if collection is not None:
        found += [(s.id, s.name) for s in voice_actions.mics(collection)]
    return found


def state(collection) -> dict[str, Any]:
    from sprigcast import voice_actions
    from sprigcast.app import voices_window

    on, kept = voices_window.voice_on(collection), voices_window.voice_kept(collection)
    return {"on": on is not None, "voice": kept.id if kept is not None else "", "mic": voice_actions.linked_mic()}


def set_state(collection, on: bool | None = None, mic: str | None = None) -> bool:
    """The switch and the mic. True: the garden changed (save it)."""
    from sprigcast import voice_actions
    from sprigcast.app import voices_window

    changed = False
    if mic is not None and mic != voice_actions.linked_mic():
        changed = voice_actions.link_mic(collection, mic) or changed
    if on is not None and on != state(collection)["on"]:
        changed = voices_window.switch(collection, on) or changed
    return changed


class VoiceChanger:
    """Its Settings on the plugin's page in Tools → Plugins (a Tool plugin: nothing on screen)."""

    kind = "voice_changer"
    label = "Voice Changer"
    on_key = "on"  # the switch on its card and in its pop-up's head (Petal 01-02: every plugin has one)
    unshown = ("on",)
    defaults = {"on": False, "mic": ""}
    labels = {"on": "Voice Changer On", "mic": "Mic"}
    cards = (("Voice Changer", ("on", "mic")),)
    choices = {"mic": _mic_list}
    page_buttons = (("Voices", "open_voices"),)

    @classmethod
    def load_settings(cls) -> dict[str, Any]:
        window = _window()
        if window is None:
            return dict(cls.defaults)
        now = state(window.collection)
        return {"on": now["on"], "mic": now["mic"]}

    @classmethod
    def save_settings(cls, values: dict[str, Any]) -> None:
        window = _window()
        if window is None:
            return
        if set_state(window.collection, bool(values.get("on")), str(values.get("mic") or "")):
            window._changed()

    @classmethod
    def linked_to(cls, collection) -> list[str]:
        """The mics it changes (app/plugin_links.py: their right-click opens Voices)."""
        from sprigcast import voice_actions

        return [s.id for s in voice_actions.mic_targets(collection)]

    @classmethod
    def open_voices(cls, window) -> None:
        window.open_voices("store")


TOOL = VoiceChanger


def _switch(api, args: dict) -> dict:
    on = args.get("on")
    if on is not None and not isinstance(on, bool):
        raise ApiError("bad_request", '"on" is true or false')
    now = state(api.col)
    if not now["voice"]:
        raise ApiError("not_found", "Pick a voice first (Tools > Voices).")
    if set_state(api.col, (not now["on"]) if on is None else on):
        api.host.commit("filters")
    return state(api.col)


def _get(api, args: dict) -> dict:
    return state(api.col)


register_action("voice_changer.switch", "Switch the voice changer on or off (on: true or false; left out, it flips). "
                "The voice picked is kept.", {"on": "?true or false (left out: the other way)"}, _switch)
register_action("voice_changer.get", "Whether the voice changer is on, the voice picked and the mic it is linked to.",
                {}, _get)
