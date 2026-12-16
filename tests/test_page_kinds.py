"""Smart links (user 2026-12-16): a known service's link names and sizes a new web page leaf."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sprigcast.app.page_kinds import ALERT_BOX, CHAT, recognise  # noqa: E402


def test_known_links_are_recognised():
    cases = {
        "https://streamlabs.com/alert-box/v3/ABC123": ("Alerts", ALERT_BOX, "sprigcast"),
        "streamlabs.com/widgets/chat-box/v1/XYZ": ("Chat", CHAT, "off"),
        "https://streamlabs.com/widgets/donation-goal?token=1": ("Goal", (600, 200), "off"),
        "https://streamelements.com/overlay/5f0/abc": ("StreamElements Overlay", None, "sprigcast"),
        "https://source.soundalerts.com/alert/abc": ("Sound Alerts", None, "sprigcast"),
        "https://www.twitch.tv/popout/suraruisuh/chat?popout=": ("Twitch Chat", CHAT, "off"),
        "https://kick.com/popout/someone/chat": ("Kick Chat", CHAT, "off"),
        "https://www.youtube.com/live_chat?v=abc&is_popout=1": ("YouTube Chat", CHAT, "off"),
        "https://www.youtube.com/watch?v=aqz-KE-bpKQ": ("YouTube Video", None, "sprigcast"),
    }
    for link, (name, size, sound) in cases.items():
        kind = recognise(link)
        assert kind is not None, link
        assert (kind.name, kind.size, kind.sound) == (name, size, sound), link


def test_other_links_are_left_alone():
    for link in ("", "https://", "https://example.com", "notalink", "https://twitch.tv/someone"):
        assert recognise(link) is None, link


def test_a_new_page_follows_its_link_until_changed_by_hand():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.web_page_dialog import WebPageDialog
    from sprigcast.sources.browser import DEFAULTS

    app = QApplication.instance() or QApplication([])
    dialog = WebPageDialog("New Web Page", {**DEFAULTS, "width": 1920, "height": 1080}, primary="Add",
                           canvas=(1920, 1080))
    dialog.url.setText("https://www.twitch.tv/popout/someone/chat")
    values = dialog.values()
    assert (values["width"], values["height"]) == CHAT and values["mute"] is True
    assert dialog.suggested_name == "Twitch Chat" and "Twitch" in dialog.kind_note.text()
    dialog.width_box.setValue(500)  # by hand: a new link no longer moves it
    dialog.url.setText("https://streamlabs.com/alert-box/v3/ABC")
    assert dialog.values()["width"] == 500 and dialog.suggested_name == "Alerts"
    dialog.close()
    app.processEvents()


def test_editing_a_page_never_changes_it_from_its_link():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.web_page_dialog import WebPageDialog
    from sprigcast.sources.browser import DEFAULTS

    app = QApplication.instance() or QApplication([])
    dialog = WebPageDialog("Web Page", {**DEFAULTS, "width": 300, "height": 300}, canvas=(1920, 1080))
    dialog.url.setText("https://www.twitch.tv/popout/someone/chat")
    assert (dialog.values()["width"], dialog.values()["height"]) == (300, 300)
    dialog.close()
    app.processEvents()
