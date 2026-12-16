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


def test_the_pop_up_previews_the_page_and_closes_it_after(monkeypatch):
    """(user 2026-12-16) live preview: the pop-up opens its own silent page and shows its pictures; gone with it."""
    import numpy as np
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import web_page_dialog
    from sprigcast.app.web_page_dialog import PREVIEW_ID, WebPageDialog
    from sprigcast.sources import browser
    from sprigcast.sources.browser import DEFAULTS

    class Host:
        def __init__(self):
            self.opened, self.closed = [], []

        def open(self, source_id, settings):
            self.opened.append((source_id, settings))

        def close(self, source_id):
            self.closed.append(source_id)

        def take(self, _source_id):
            return np.full((60, 80, 4), 200, dtype=np.uint8)

    host = Host()
    monkeypatch.setattr(browser, "_host", host)
    app = QApplication.instance() or QApplication([])
    dialog = WebPageDialog("New Web Page", {**DEFAULTS}, primary="Add", canvas=(1920, 1080))
    dialog.url.setText("https://example.com/alerts")
    dialog.preview.show_page(dialog.values())  # (the pop-up waits PREVIEW_WAIT_MS after the last key)
    source_id, settings = host.opened[-1]
    assert source_id == PREVIEW_ID and settings["mute"] is True and settings["fps"] == web_page_dialog.PREVIEW_FPS
    dialog.preview._show_newest()
    assert dialog.preview.pixmap() is not None and not dialog.preview.pixmap().isNull()
    dialog.reject()
    app.processEvents()
    assert host.closed == [PREVIEW_ID]


def test_style_switches_add_their_css():
    from sprigcast.sources.browser import STYLE_CSS, page_css

    css = page_css({"css": "body { color: red }", "see_through": True, "outline_text": True})
    assert "color: red" in css and STYLE_CSS["see_through"] in css and STYLE_CSS["outline_text"] in css
    assert STYLE_CSS["hide_scrollbars"] not in css
    assert page_css({"css": "x"}) == "x"  # none on: the page's CSS alone (old pages unchanged)


def test_fit_to_page_takes_what_the_preview_draws(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.web_page_dialog import WebPageDialog
    from sprigcast.sources import browser
    from sprigcast.sources.browser import DEFAULTS

    answers = {"value": [401, 699]}

    class Host:
        def open(self, *_):
            pass

        def close(self, *_):
            pass

        def take(self, _):
            return None

        def eval(self, _id, _code, timeout=5.0):
            return True, answers["value"]

    monkeypatch.setattr(browser, "_host", Host())
    app = QApplication.instance() or QApplication([])
    dialog = WebPageDialog("New Web Page", {**DEFAULTS}, primary="Add", canvas=(1920, 1080))
    dialog.url.setText("https://example.com/chat")
    dialog.preview.show_page(dialog.values())
    dialog.switches["see_through"].setChecked(True)
    dialog._fit()
    values = dialog.values()
    assert (values["width"], values["height"]) == (402, 700) and values["see_through"] is True
    answers["value"] = [0, 0]  # an alert box between alerts: nothing to fit, the size stays
    dialog._fit()
    assert dialog.values()["width"] == 402 and "Nothing on the page" in dialog.fit_note.text()
    dialog.reject()
    app.processEvents()
