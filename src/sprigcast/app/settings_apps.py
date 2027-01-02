"""The apps people link most (Settings → Connections), and what's really known about each now."""

from __future__ import annotations

from sprigcast.core.lang import tr


def known_apps() -> list[tuple[str, str, str]]:
    """(key, name, icon): the ones this system has. TikFinity's own app is Windows only."""
    from sprigcast.chat import tikfinity

    apps = [("streamdeck", "Stream Deck", "keyboard"), ("streambridge", "StreamBridge", "link"),
            ("tikfinity", "TikFinity", "tiktok"), ("streamerbot", "Streamer.bot", "refresh")]
    return [app for app in apps if app[0] != "tikfinity" or tikfinity.SUPPORTED]


def app_state(key: str, name: str, server) -> tuple[bool, str]:
    """(connected, words). An app that connects the OBS way never says its name, so it's told apart from the others
    only as "an OBS-style app": never shown as this one when it can't be known."""
    from sprigcast.app.connections_page import OBS_STYLE, connected_apps

    now = connected_apps(server)
    said = [n for n, _how in now]
    if any(_same(name, n) for n in said):
        return True, tr("Connected")
    pairing = getattr(server, "pairing", None)
    if any(_same(name, d.name) for d in (pairing.devices if pairing is not None else [])):
        return False, tr("Paired, not connected now")
    if key in ("streambridge", "streamerbot") and any(how == OBS_STYLE for _n, how in now):
        return False, tr("An OBS-style app is connected")
    if key == "streamdeck" and "SprigCast app" in said:
        return False, tr("An app is connected")  # (Dew, overnight 01-02: "An app on this PC is c..." cut in its row)
    return False, tr("Not connected")


def _same(name: str, said: str) -> bool:
    def bare(text: str) -> str:
        return "".join(c for c in text.lower() if c.isalnum())

    return bare(name) in bare(said)
