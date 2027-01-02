"""Web page settings (its own card), its frame rate, reload when on air, and the SFX sound's name."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.sources.browser import STANDARD_FPS, page_fps


def test_frame_rate_is_standard_unless_custom():
    assert page_fps({}) == STANDARD_FPS
    assert page_fps({"custom_fps": False, "fps": 60}) == STANDARD_FPS
    assert page_fps({"custom_fps": True, "fps": 60}) == 60
    assert page_fps({"fps": 60}) == 60  # an older page set to 60 keeps it
    assert page_fps({"custom_fps": True, "fps": 500}) == 120


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="alerts", kind="browser", name="Alerts", settings={"reload_on_air": True}),
                 SourceConfig(id="chat", kind="browser", name="Chat"),
                 SourceConfig(id="sfx", kind="app_audio", name="SFX & alerts", settings={"preset": "sfx"}),
                 SourceConfig(id="mine", kind="app_audio", name="SFX & alerts", settings={"preset": "custom"})],
        scenes=[Scene(id="game", name="Gaming", canvas="horizontal", items=[SceneItem(source="alerts"),
                                                                            SceneItem(source="chat")]),
                Scene(id="soon", name="Starting soon", canvas="horizontal", items=[SceneItem(source="chat")])],
        active_scenes={"horizontal": "soon"},
    )


def test_sfx_and_alerts_is_just_sfx_now():
    from sprigcast.sources.app_audio import TYPES

    assert TYPES["sfx"].name == "SFX"
    col = SceneCollection.from_json(_collection().model_dump_json())
    assert col.source("sfx").name == "SFX"
    assert col.source("mine").name == "SFX & alerts"  # not the SFX type: a name you chose stays


def test_pages_reload_when_their_bloom_goes_on_air():
    from sprigcast.render.engine import Engine

    class Page:
        def __init__(self, settings):
            self.settings, self.reloads = settings, 0

        def reload(self):
            self.reloads += 1

    old = _collection()
    new = old.model_copy(deep=True)
    new.set_active("game")
    engine = Engine.__new__(Engine)
    engine._sources = {"alerts": Page({"reload_on_air": True}), "chat": Page({"reload_on_air": True})}
    went = engine._went_on_air(old, new)
    assert went == {"alerts"}  # chat was on air already
    engine._reload_on_air(went)
    assert engine._sources["alerts"].reloads == 1 and engine._sources["chat"].reloads == 0
    assert engine._went_on_air(new, new) == set()


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def app():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_web_page_card_keeps_every_setting(app):
    from sprigcast.app.web_page_dialog import WebPageDialog

    reloads = []
    d = WebPageDialog("Alerts", {"url": "https://example.com/alerts", "width": 1920, "height": 1080, "fps": 60,
                                 "keep_running": True}, on_reload=lambda: reloads.append(1))
    v = d.values()
    assert v["url"] == "https://example.com/alerts" and v["file"] == ""
    assert (v["width"], v["height"]) == (1920, 1080)
    assert v["custom_fps"] and v["fps"] == 60  # an older page at 60 stays custom
    assert v["keep_running"] and v["audio_to_mixer"] and not v["reload_on_air"]
    d.custom_fps.setChecked(False)
    d.switches["sleep"].setChecked(True)
    d.switches["reload_on_air"].setChecked(True)
    d.file_tab.setChecked(True)
    d.file.setText("C:/overlays/alerts.html")
    v = d.values()
    assert not v["custom_fps"] and v["fps"] == STANDARD_FPS
    assert not v["keep_running"] and v["reload_on_air"]
    assert v["file"] == "C:/overlays/alerts.html"
    d.reload_button.click()
    assert reloads == [1]


def test_new_web_page_starts_light(app):
    from sprigcast.app.web_page_dialog import WebPageDialog
    from sprigcast.sources.browser import DEFAULTS

    d = WebPageDialog("New web page", DEFAULTS, primary="Add")
    v = d.values()
    assert v["audio_to_mixer"] and not v["keep_running"] and not v["custom_fps"]  # sound in SprigCast, sleeps
    assert d.url.text() == "" and not d.css.isVisibleTo(d)  # the usual CSS stays folded away
    assert not hasattr(d, "reload_button")
    assert not hasattr(d, "interact_button")  # nothing to click in until it exists


def test_interact_from_the_page_card_closes_with_it(app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.web_page_dialog import WebPageDialog

    opened = []

    def interact(card):
        window = QWidget(card, Qt.WindowType.Window)  # like the interact window
        opened.append((card, window))
        window.show()
        return window

    d = WebPageDialog("Alerts", {"url": "https://example.com/alerts"}, on_interact=interact)
    d.interact_button.click()
    d.interact_button.click()  # the same window again: closed once
    assert len(opened) == 2 and opened[0][0] is d
    window = opened[-1][1]
    assert window.isVisible()
    d.done(0)
    # It stays open after the card goes, until it's closed itself (user 2027-01-01: a keyboard game closed with
    # the card when they clicked outside it); SprigCast's window takes it over (main_window._keep_interact)
    assert window.isVisible()
    window.close()


def test_a_sprig_holding_only_a_web_page_offers_refresh_and_interact():
    """User 2027-01-01: a game page in its own sprig had no Interact on right-click: the menu only looked at the
    sprig, not the one page it shows."""
    from types import SimpleNamespace as NS

    from sprigcast.app.main_window import MainWindow

    page, sprig, cam = NS(id="p", kind="browser"), NS(id="s", kind="part"), NS(id="c", kind="camera")
    things = {"p": page, "s": sprig, "c": cam}
    me = NS(collection=NS(source=things.get), _only_thing=lambda c: page if c is sprig else None)
    assert MainWindow._page_of(me, NS(source="p")) is page  # the page itself
    assert MainWindow._page_of(me, NS(source="s")) is page  # a sprig showing only that page
    assert MainWindow._page_of(me, NS(source="c")) is None


def test_a_page_loads_again_when_its_leaf_is_shown_again():
    """User 2026-11-28: hiding a leaf and showing it again refreshes the source, whatever "Reload when on air"
    says. Only the leaf whose eye came back on; a video follows its own "When shown" setting."""
    from sprigcast.render.engine import Engine

    class Page:
        def __init__(self):
            self.reloads = 0

        def reload(self):
            self.reloads += 1

    shown = _collection()
    hidden = shown.model_copy(deep=True)
    scene = next(s for s in hidden.scenes if any(i.source == "chat" for i in s.items))
    next(i for i in scene.items if i.source == "chat").visible = False
    engine = Engine.__new__(Engine)
    engine._sources = {"alerts": Page(), "chat": Page(), "video": object()}
    assert engine._eye_opened(shown, hidden) == set()  # hiding refreshes nothing
    opened = engine._eye_opened(hidden, shown)
    assert opened == {"chat"}
    engine._refresh_shown(opened | {"video", "gone"})  # one with no reload, one that isn't there: left alone
    assert engine._sources["chat"].reloads == 1 and engine._sources["alerts"].reloads == 0
    assert engine._eye_opened(shown, shown) == set()


def test_web_page_card_sound_is_one_pick_of_three(app):
    from sprigcast.app.web_page_dialog import WebPageDialog

    d = WebPageDialog("Alerts", {"url": "https://example.com"})
    assert d.sound_tabs["sprigcast"].isChecked()
    d.sound_tabs["speakers"].setChecked(True)
    v = d.values()
    assert not v["audio_to_mixer"] and not v["mute"]
    d.sound_tabs["off"].setChecked(True)
    assert d.values()["mute"]
    # A page made Silent before keeps where its sound went, for when it's turned back on.
    d = WebPageDialog("Alerts", {"url": "https://example.com", "mute": True, "audio_to_mixer": True})
    assert d.sound_tabs["off"].isChecked() and d.values()["audio_to_mixer"]


def test_web_page_card_common_sizes_and_zoom(app):
    from sprigcast.app.web_page_dialog import WebPageDialog

    d = WebPageDialog("Chat", {"url": "https://example.com", "zoom": 1.25})
    assert d.values()["zoom"] == 1.25
    at = next(i for i in range(d.size_pick.count()) if d.size_pick.itemData(i) == (400, 700))
    d.size_pick.setCurrentIndex(at)
    d.size_pick.activated.emit(at)
    v = d.values()
    assert (v["width"], v["height"]) == (400, 700) and d.size_pick.currentIndex() == 0
    assert WebPageDialog("New", {"url": "https://"}).values()["zoom"] == 1.0


def test_a_pasted_link_gets_https():
    from sprigcast.app.web_page_dialog import link_text

    assert link_text("  streamelements.com/overlay/abc ") == "https://streamelements.com/overlay/abc"
    assert link_text("http://127.0.0.1:8080/x") == "http://127.0.0.1:8080/x"
    assert link_text("") == "" and link_text("about:blank") == "about:blank"


def test_page_zoom_goes_in_as_css():
    from sprigcast.sources.browser import page_css

    assert page_css({"css": "body { color: red }"}) == "body { color: red }"
    assert "zoom: 1.5" in page_css({"css": "", "zoom": 1.5})
    assert page_css({"zoom": "bad"}) == ""


def test_common_sizes_follow_the_canvas_the_page_goes_on():
    """(user 2026-12-16) a new page starts at the canvas's size; Whole canvas means this canvas."""
    from sprigcast.app.web_page_dialog import SIZES, sizes_for

    assert sizes_for(None) == SIZES
    wide = dict((name, (w, h)) for name, w, h in sizes_for((2560, 1440)))
    assert wide["Whole canvas"] == (2560, 1440) and wide["Bar across the bottom"] == (2560, 120)
    assert wide["Vertical canvas"] == (1080, 1920)
    tall = dict((name, (w, h)) for name, w, h in sizes_for((720, 1280)))
    assert tall["Whole canvas"] == (720, 1280) and "Vertical canvas" not in tall


def test_interact_stays_open_when_its_settings_card_goes(qapp, caplog):
    """User 2027-01-01: Interact opened from a page's settings card closed with the card. SprigCast's window takes
    it over instead, and it stays open until it's closed itself."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QWidget

    from sprigcast.app.main_window import MainWindow

    main = QWidget()
    card = QDialog(main)
    card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    window = QWidget(card, Qt.WindowType.Window)
    window.source_id = "browser-3"
    card.finished.connect(lambda *_: MainWindow._keep_interact(main, window))
    card.show()
    window.show()
    import logging

    with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
        card.done(0)
        qapp.processEvents()
    assert window.parent() is main and window.isVisible()
    assert "interact: browser-3 kept open after its settings card closed" in caplog.text
    window.close()
    main.close()


def test_text_that_isnt_a_link_loads_nothing_and_says_so(caplog):
    """Dew, 0.7 build 18 overnight (C18): "not a link at all" was tried again every 3 s for ever (40 warnings in
    2 min) and then said "Reloaded itself". Now nothing loads and the status says it isn't a link, once."""
    import logging

    from sprigcast.sources import browser

    assert browser.page_url({"url": "not a link at all"}) == ""
    assert browser.not_a_link({"url": "not a link at all"})
    for good in ("streamelements.com/overlay/abc", "http://localhost:8080/x", "https://127.0.0.1:5000/",
                 "https://[::1]:8080/", "about:blank", "data:text/html,hi"):
        assert browser.page_url({"url": good}), good
    for bad in ("hello", "https://not a link", "https://host:abc/", "ftp://example.com/"):
        assert browser.page_url({"url": bad}) == "", bad
    assert not browser.not_a_link({"url": ""}) and not browser.not_a_link({"url": "https://"})

    class Host:
        opened = 0

        def open(self, *a):
            Host.opened += 1

        def close(self, *a):
            pass

    was = browser._host
    browser._host = Host()
    try:
        src = browser.BrowserSource("browser-9", {"url": "not a link at all"})
        with caplog.at_level(logging.WARNING, logger="sprigcast.sources.browser"):
            src._start_page()
            src._start_page()
        assert src.status == browser.NOT_A_LINK and Host.opened == 0
        assert caplog.text.count("browser source browser-9: its address isn't a link") == 1
        src.update({"url": "https://example.com/alerts"})
        assert Host.opened == 1 and src.status == "ok"
    finally:
        browser._host = was
