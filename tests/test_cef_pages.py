"""Web pages on CEF (app/cef_pages.py, native/pages SprigCastPages): what SprigCast sends it and what it does with
what comes back. The program itself is checked by native/pages/check.py in the pages workflow."""

import json
import logging
import threading

import pytest

from sprigcast.app import browser_host, cef_pages
from sprigcast.app.browser_helper import RemoteHost


@pytest.fixture
def helper_named(tmp_path, monkeypatch):
    program = tmp_path / "SprigCastPages.exe"
    program.write_bytes(b"")
    monkeypatch.setenv(cef_pages.HELPER_ENV, str(program))
    return program


def test_pages_stay_on_qt_webengine_unless_the_program_is_named(monkeypatch, tmp_path):
    monkeypatch.delenv(cef_pages.HELPER_ENV, raising=False)
    assert cef_pages.helper_path() is None
    monkeypatch.setenv(cef_pages.HELPER_ENV, str(tmp_path / "missing.exe"))
    assert cef_pages.helper_path() is None  # named but not there: Qt WebEngine, said in the log


def test_page_spec_carries_everything_the_program_goes_by():
    spec = cef_pages.page_spec({"url": "example.com/alerts", "width": 1920, "height": 1080, "fps": 120,
                                "custom_fps": True, "css": "body { color: red }", "mute": True})
    assert spec["url"] == "https://example.com/alerts"
    assert (spec["width"], spec["height"]) == (1920, 1080)
    assert spec["fps"] == cef_pages.MOST_FPS  # CEF draws off-screen pages at 60 at most
    assert spec["mute"] is True and spec["to_mixer"] is True
    shim, media, css, net, online = spec["scripts"]
    assert "window.obsstudio" in shim and shim.startswith("if (window.top === window)")
    assert media == browser_host.MEDIA_JS  # every frame: a clip player may sit in an iframe
    assert "color: red" in css and css.startswith("if (window.top === window)")
    assert "__sprigcastNet" in net
    assert "sprigcast:online-again" in online and online.startswith("if (window.top === window)")
    assert not any("sprigcastAudio" in s for s in spec["scripts"])  # sound comes from Chromium, not a script


def test_no_css_means_no_css_script_and_the_same_scripts_each_time():
    a, b = cef_pages.page_spec({"url": "https://a.test"}), cef_pages.page_spec({"url": "https://a.test", "css": " "})
    assert len(a["scripts"]) == 4 and a["scripts"] == b["scripts"]  # same scripts: the page isn't made again


def test_the_program_starts_with_its_cache_and_the_card(helper_named, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_PAGES_FLAGS", "--disable-gpu")
    line = cef_pages.command(helper_named, card=(0x1234, 7))
    assert line[0] == str(helper_named)
    assert any(arg.startswith("--sprigcast-cache=") and arg.endswith("pages") for arg in line)
    assert "--use-adapter-luid=7,4660" in line
    assert line[-1] == "--disable-gpu"


@pytest.mark.parametrize("platform,asks_keyring", [("linux", False), ("win32", True), ("darwin", True)])
def test_linux_pages_keep_their_cookie_key_without_the_desktop_keyring(helper_named, monkeypatch, platform,
                                                                        asks_keyring):
    # GNOME asked "Choose password for new keyring" at the first page on an auto-login Ubuntu (build 15) and
    # pages stayed blank until it was answered
    monkeypatch.delenv("SPRIGCAST_PAGES_FLAGS", raising=False)
    monkeypatch.setattr(cef_pages.sys, "platform", platform)
    line = cef_pages.command(helper_named)
    assert ("--password-store=basic" not in line) == asks_keyring


def test_open_sends_the_page_spec_to_the_cef_program(helper_named):
    host = RemoteHost()
    assert host.cef == helper_named
    message = host._open_message("browser-1", {"url": "https://a.test", "width": 300, "height": 200})
    assert message["op"] == "open" and message["page"]["url"] == "https://a.test"
    assert message["page"]["width"] == 300
    json.dumps(message)  # all of it goes down the pipe


def test_a_video_that_cant_play_becomes_the_page_note_once(helper_named, caplog):
    host = RemoteHost()
    line = browser_host.MEDIA_PREFIX + "h264 https://clips.test/a.mp4"
    with caplog.at_level(logging.WARNING):
        host._on_message({"kind": "console", "id": "browser-1", "level": 20, "text": line}, b"")
        host._on_message({"kind": "console", "id": "browser-1", "level": 20, "text": line}, b"")
    assert host.page_note("browser-1") == browser_host.MEDIA_NOTES["h264"]
    assert sum("can't play" in r.getMessage() for r in caplog.records) == 1
    host._on_message({"kind": "note", "id": "browser-1", "text": ""}, b"")  # loaded again
    assert host.page_note("browser-1") == ""


def test_page_errors_are_logged_with_addresses_cut_to_their_site(helper_named, caplog):
    host = RemoteHost()
    with caplog.at_level(logging.INFO):
        host._on_message({"kind": "console", "id": "browser-1", "level": 40,
                          "text": "SprigCast: a request came back 403: https://rr1.googlevideo.com/videoplayback?id=x"}, b"")
    said = [r.getMessage() for r in caplog.records if "the page says" in r.getMessage()]
    assert said and "id=x" not in said[0]


def test_eval_waits_for_the_programs_answer(helper_named):
    host = RemoteHost()
    host._wanted["browser-1"] = {}
    sent = []
    host._send = sent.append

    def answer():
        while not sent:
            pass
        ask = sent[0]["ask"]
        payload = json.dumps({"result": {"type": "number", "value": 2}}).encode()
        host._on_message({"kind": "result", "id": "browser-1", "ask": ask, "ok": True}, payload)

    threading.Thread(target=answer, daemon=True).start()
    assert host.eval("browser-1", "1 + 1", timeout=5) == (True, 2)
    assert sent[0]["op"] == "eval" and sent[0]["code"] == "1 + 1"
    assert host._answers == {}


def test_eval_says_no_for_a_page_that_isnt_open_or_a_script_that_threw(helper_named):
    host = RemoteHost()
    assert host.eval("browser-9", "1") == (False, None)
    thrown = json.dumps({"result": {}, "exceptionDetails": {"text": "Uncaught"}}).encode()
    assert cef_pages.result_value(True, thrown) == (False, "Uncaught")
    assert cef_pages.result_value(False, b"") == (False, None)


def test_start_host_needs_no_qt_webengine_when_the_cef_program_is_there(helper_named, monkeypatch):
    import importlib.util

    from sprigcast.sources import browser

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a: None if name.startswith("PySide6.QtWebEngine") else real(name, *a))
    monkeypatch.setenv("SPRIGCAST_BROWSER_IN_PROCESS", "1")  # even then: CEF is always its own program
    host = browser_host.start_host()
    try:
        assert isinstance(host, RemoteHost) and host.cef == helper_named
    finally:
        host.shutdown()
        browser.set_host(None)


def test_a_web_panel_is_a_plain_page_with_its_sound_on_the_desktop():
    spec = cef_pages.page_spec({"url": "https://dashboard.test/feed", "width": 380, "height": 700, "scale": 1.5,
                                "panel": True})
    assert spec["scripts"] == [] and spec["to_mixer"] is False and spec["popups_here"] is True
    assert spec["scale"] == 1.5 and spec["fps"] == cef_pages.PANEL_FPS


def test_the_bundled_program_is_used_unless_another_is_named(monkeypatch, tmp_path):
    monkeypatch.delenv(cef_pages.HELPER_ENV, raising=False)
    monkeypatch.setattr(cef_pages, "bundled", lambda: tmp_path / "SprigCastPages.exe")
    assert cef_pages.helper_path() == tmp_path / "SprigCastPages.exe"
    own = tmp_path / "own"
    own.write_text("")
    monkeypatch.setenv(cef_pages.HELPER_ENV, str(own))
    assert cef_pages.helper_path() == own
    monkeypatch.setenv(cef_pages.HELPER_ENV, str(tmp_path / "gone"))
    assert cef_pages.helper_path() == tmp_path / "SprigCastPages.exe"  # named but not there: the bundled one


def test_clicks_keys_and_cursors_go_by_the_pipe(helper_named):
    host = RemoteHost()
    host._wanted["browser-1"] = {}
    sent = []
    host._send = sent.append
    host.input("browser-1", {"type": "down", "x": 3, "y": 4, "button": 0, "clicks": 1, "mods": 0})
    host.input("browser-9", {"type": "down", "x": 3, "y": 4})  # not open: nothing
    assert sent == [{"op": "input", "id": "browser-1", "type": "down", "x": 3, "y": 4, "button": 0, "clicks": 1,
                     "mods": 0}]
    host._on_message({"kind": "cursor", "id": "browser-1", "type": 2}, b"")
    assert host.cursor_of("browser-1") == 2 and host.cursor_of("browser-9") == 0


def test_keys_are_told_to_chromium_as_windows_key_codes():
    from PySide6.QtCore import Qt

    from sprigcast.app import cef_view

    assert cef_view.virtual_key(Qt.Key.Key_A) == ord("A")
    assert cef_view.virtual_key(Qt.Key.Key_5) == ord("5")
    assert cef_view.virtual_key(Qt.Key.Key_F5) == 0x74
    assert cef_view.virtual_key(Qt.Key.Key_Backspace) == 0x08
    assert cef_view.virtual_key(Qt.Key.Key_Return) == 0x0D
    assert cef_view.modifiers(Qt.KeyboardModifier.ShiftModifier) == cef_view.SHIFT


def test_interact_on_cef_opens_the_same_page_in_sprigcasts_window(helper_named):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.cef_view import CefInteractWindow

    QApplication.instance() or QApplication([])

    host = RemoteHost()
    host._ensure = lambda: True
    sent = []
    host._send = sent.append
    window = host.interact("browser-1", {"url": "https://a.test", "width": 640, "height": 360}, "Alerts")
    try:
        assert isinstance(window, CefInteractWindow)
        assert window.view.size().width() == 640 and window.view.size().height() == 360
        assert host.interact("browser-1", {"url": "https://a.test"}, "Alerts") is window  # one per page
        assert not any(m.get("op") == "interact" for m in sent)  # no window in the helper
    finally:
        window.close()


def test_a_web_panel_on_cef_opens_its_page_in_the_program_and_closes_it_with_the_panel(helper_named):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import custom_docks
    from sprigcast.app.cef_view import CefView
    from sprigcast.sources import browser

    app = QApplication.instance() or QApplication([])
    host = RemoteHost()
    calls = []
    host.open = lambda page, settings: calls.append(("open", page, settings))
    host.close = lambda page: calls.append(("close", page))
    browser.set_host(host)
    try:
        assert custom_docks.web_engine_available()
        body = custom_docks.WebDockBody("https://feed.test")
        body.resize(300, 500)
        body.ensure_loaded()
        assert isinstance(body.view, CefView)
        opened = [c for c in calls if c[0] == "open"]
        assert opened and opened[-1][2]["panel"] is True and opened[-1][2]["url"] == "https://feed.test"
        body.set_url("https://other.test")
        assert calls[-1][2]["url"] == "https://other.test"
        page = opened[-1][1]
        body.deleteLater()
        del body
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        assert ("close", page) in calls
    finally:
        browser.set_host(None)


def test_chromiums_log_of_the_last_run_is_kept(monkeypatch, tmp_path):
    """Dew, build 19: chromium.log starts empty at every helper start, so a stream's page errors were gone after the
    restart of an update; the last one is kept beside it."""
    from sprigcast.app import cef_pages

    monkeypatch.setattr(cef_pages, "cache_folder", lambda: str(tmp_path))
    cef_pages.keep_log("chromium-previous.log")  # none yet: nothing happens
    assert not (tmp_path / "chromium-previous.log").exists()
    (tmp_path / "chromium.log").write_text("[ERROR] the stream's page\n")
    cef_pages.keep_log("chromium-previous.log")
    assert (tmp_path / "chromium-previous.log").read_text() == "[ERROR] the stream's page\n"
    assert not (tmp_path / "chromium.log").exists()


def test_qt_webengines_old_page_data_is_taken_away(monkeypatch, tmp_path):
    """Dew, build 19: Qt WebEngine's web-sources (53 MB) and web-sources-cache (78 MB) stayed after the move to CEF;
    they're taken away, and nothing else is."""
    from sprigcast.app import cef_pages

    monkeypatch.setattr(cef_pages, "cache_folder", lambda: str(tmp_path / "pages"))
    for name in (*cef_pages.QT_FOLDERS, "pages", "gardens"):
        (tmp_path / name / "sub").mkdir(parents=True)
        (tmp_path / name / "sub" / "f").write_bytes(b"x" * 10)
    cef_pages.forget_qt_pages(str(tmp_path))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["gardens", "pages"]
    cef_pages.forget_qt_pages(str(tmp_path))  # again: nothing left to do


def test_each_pages_script_memory_goes_in_the_log(caplog):
    """Dew, build 19: page memory grew ~7 MB/h and the log couldn't name the page."""
    import logging

    from sprigcast.app import browser_helper

    host = object.__new__(browser_helper.RemoteHost)
    host._wanted = {"a": {}, "b": {}, "c": {}}
    readings = {"a": 10e6, "b": 40e6, "c": None}
    host.eval = lambda source_id, code, timeout=5.0: (readings[source_id] is not None, readings[source_id])
    with caplog.at_level(logging.INFO, logger="sprigcast.app.browser_helper"):
        host._log_page_memory()
        readings["a"] = 17e6
        host._log_page_memory()
    lines = [r.getMessage() for r in caplog.records if "script memory" in r.getMessage()]
    assert lines == ["page script memory: b 40 MB, a 10 MB", "page script memory: b 40 MB (+0), a 17 MB (+7)"]
