"""Stand By in a camera's right-click menu: swap the camera for the joke "PLEASE STAND BY" card on stream.

The leaf's settings carry it (Root's backend reads them and shows core.stand_by's card in the leaf's box):
- stand_by: on / off
- stand_by_style: "bars" | "dark" | "light"
- stand_by_line: the small bottom line; empty = a random joke each time Stand By goes on
The camera stays open while the card shows (so it comes back at once), so its light stays on.
"""

from __future__ import annotations

from typing import Callable

from sprigcast.core import stand_by

KINDS = ("camera", "android_screen")  # cameras, capture cards, the USB phone screen; Wi-Fi phone leaves below


def can_stand_by(config) -> bool:
    if config is None:
        return False
    if config.kind in KINDS:
        return True
    from sprigcast.app import phone_camera

    return phone_camera.is_phone(config)


def is_on(config) -> bool:
    return bool(config is not None and (config.settings or {}).get("stand_by"))


def set_on(config, on: bool) -> None:
    """Stand By on or off. Going on with no line of the streamer's own picks the joke shown this time."""
    settings = dict(config.settings or {})
    settings["stand_by"] = bool(on)
    if on and not settings.get("stand_by_own"):
        settings["stand_by_line"] = stand_by.next_joke()
    config.settings = settings


def fill(menu, config, changed: Callable[[], None], ask_text: Callable[[str], tuple[str, bool]]) -> None:
    """Stand By's entries in a leaf's right-click menu: the switch, then a Card submenu (style, bottom line)."""
    from sprigcast.core.lang import tt

    toggle = menu.addAction(tt("Stand By"))
    toggle.setCheckable(True)
    toggle.setChecked(is_on(config))
    toggle.setToolTip(tt("Show a joke \"Please Stand By\" card instead of this camera. The stream keeps going."))

    def flip(on: bool) -> None:
        set_on(config, on)
        changed()

    toggle.toggled.connect(flip)
    card = menu.addMenu(tt("Stand By Card"))
    style_now = (config.settings or {}).get("stand_by_style", "bars")
    for key in stand_by.STYLES:
        pick = card.addAction(tt(stand_by.STYLE_NAMES[key]))
        pick.setCheckable(True)
        pick.setChecked(style_now == key)
        pick.triggered.connect(lambda _=False, k=key: (_put(config, stand_by_style=k), changed()))
    card.addSeparator()
    own = bool((config.settings or {}).get("stand_by_own"))
    jokes = card.addAction(tt("Random Joke Line"))
    jokes.setCheckable(True)
    jokes.setChecked(not own)
    jokes.triggered.connect(lambda _=False: (_put(config, stand_by_own=False, stand_by_line=stand_by.next_joke()),
                                             changed()))
    words = card.addAction(tt("Your Own Line…"))
    words.setCheckable(True)
    words.setChecked(own)

    def ask() -> None:
        text, ok = ask_text((config.settings or {}).get("stand_by_line", "") if own else "")
        if ok and text.strip():
            _put(config, stand_by_own=True, stand_by_line=text.strip()[:stand_by.LINE_MOST])
            changed()

    words.triggered.connect(ask)
    card.addSeparator()
    note = card.addAction(tt("The camera light stays on while the card shows"))
    note.setEnabled(False)


def _put(config, **values) -> None:
    config.settings = {**(config.settings or {}), **values}
