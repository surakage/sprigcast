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
    shim, media, css, net = spec["scripts"]
    assert "window.obsstudio" in shim and shim.startswith("if (window.top === window)")
    assert media == browser_host.MEDIA_JS  # every frame: a clip player may sit in an iframe
    assert "color: red" in css and css.startswith("if (window.top === window)")
    assert "__sprigcastNet" in net
    assert not any("sprigcastAudio" in s for s in spec["scripts"])  # sound comes from Chromium, not a script


def test_no_css_means_no_css_script_and_the_same_scripts_each_time():
    a, b = cef_pages.page_spec({"url": "https://a.test"}), cef_pages.page_spec({"url": "https://a.test", "css": " "})
    assert len(a["scripts"]) == 3 and a["scripts"] == b["scripts"]  # same scripts: the page isn't made again


def test_the_program_starts_with_its_cache_and_the_card(helper_named, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_PAGES_FLAGS", "--disable-gpu")
    line = cef_pages.command(helper_named, card=(0x1234, 7))
    assert line[0] == str(helper_named)
    assert any(arg.startswith("--sprigcast-cache=") and arg.endswith("pages") for arg in line)
    assert "--use-adapter-luid=7,4660" in line
    assert line[-1] == "--disable-gpu"


def test_open_sends_the_page_spec_to_the_cef_program(helper_named):
    host = RemoteHost()
    assert host.cef == helper_named
    message = host._open_message("browser-1", {"url": "https://a.test", "width": 300, "height": 200})
    assert message["op"] == "open" and message["page"]["url"] == "https://a.test"
    assert message["page"]["width"] == 300
    json.dumps(message)  # all of it goes down the pipe


def test_open_sends_no_spec_to_the_qt_helper(monkeypatch):
    monkeypatch.delenv(cef_pages.HELPER_ENV, raising=False)
    host = RemoteHost(command=["python"])
    assert "page" not in host._open_message("browser-1", {"url": "https://a.test"})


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
