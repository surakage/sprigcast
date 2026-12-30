import time

import numpy as np

from sprigcast.sources import browser
from sprigcast.sources.browser import BrowserSource, page_name, page_url


def test_page_url_and_name(tmp_path):
    assert page_url({"url": "https://"}) == ""
    assert page_url({"url": "tikfinity.zerody.one/widget"}) == "https://tikfinity.zerody.one/widget"
    page = tmp_path / "my_alerts.html"
    assert page_url({"url": "https://x.com", "file": str(page)}).startswith("file:")
    assert page_name({"url": "https://streamelements.com/overlay/1"}) == "Streamelements"
    assert page_name({"file": str(page)}) == "My alerts"
    assert page_name({}) == "Web Pages"


def test_without_a_host_it_says_so_and_stays_see_through():
    browser.set_host(None)
    source = BrowserSource("b", {"url": "https://example.com", "width": 640, "height": 360})
    source.start()
    assert "page helper" in source.status
    assert source.size == (640, 360)
    frame = source.video_frame()
    assert frame is not None and frame[..., 3].max() == 0
    assert source.video_frame() is None


class FakeHost:
    def __init__(self):
        self.calls = []
        self.frame = None

    def open(self, sid, settings):
        self.calls.append(("open", settings.get("url")))

    def close(self, sid):
        self.calls.append(("close",))

    def pause(self, sid, paused):
        self.calls.append(("pause", paused))

    def take(self, sid):
        frame, self.frame = self.frame, None
        return frame


def test_sleep_closes_the_page_unless_kept_running():
    host = FakeHost()
    browser.set_host(host)
    try:
        source = BrowserSource("b", {"url": "https://a.com"})
        source.start()
        source.sleep()
        source.wake()
        assert host.calls == [("open", "https://a.com"), ("close",), ("open", "https://a.com")]
        host.calls.clear()
        source.update({"url": "https://a.com", "keep_running": True})
        source.sleep()
        source.wake()
        assert host.calls == [("open", "https://a.com"), ("pause", True), ("pause", False)]
        host.frame = np.ones((4, 4, 4), np.uint8)
        assert source.video_frame().shape == (4, 4, 4)
    finally:
        browser.set_host(None)


def test_a_page_kept_running_is_loaded_at_start_even_before_its_bloom_is_on():
    """PC, build 44 (2026-12-05): the BRB pages, kept running, were loaded only when BRB first came on: black on
    both canvases for 4 s. Keep running switched on later (Control API) loaded nothing until a restart."""
    host = FakeHost()
    browser.set_host(host)
    try:
        kept = BrowserSource("b", {"url": "https://a.com", "keep_running": True})
        kept.sleep()  # not on screen at start: the engine sleeps it without starting it
        assert host.calls == [("open", "https://a.com"), ("pause", True)]
        host.calls.clear()
        kept.wake()
        assert host.calls == [("pause", False)]  # already there: no load on the switch
        host.calls.clear()
        plain = BrowserSource("c", {"url": "https://c.com"})
        plain.sleep()
        assert host.calls == []  # sleeping pages still cost nothing until shown
        plain.update({"url": "https://c.com", "keep_running": True})
        assert host.calls == [("open", "https://c.com"), ("pause", True)]
        host.calls.clear()
        BrowserSource("d", {"url": "", "keep_running": True}).sleep()
        assert host.calls == []  # no page set: nothing opened
    finally:
        browser.set_host(None)


def test_an_empty_page_opens_no_browser_until_a_link_is_added():
    host = FakeHost()
    browser.set_host(host)
    try:
        source = BrowserSource("b", {"url": "https://"})
        source.start()
        assert source.status == "No page set" and host.calls == []  # no Chromium page for nothing
        source.update({"url": "https://a.com"})
        assert host.calls == [("open", "https://a.com")] and source.status == "ok"
        source.update({"url": ""})
        assert host.calls[-1] == ("close",) and source.status == "No page set"
        source.sleep()
        source.update({"url": "https://b.com"})
        assert host.calls[-1] == ("close",)  # asleep: waits until it's on screen again
        source.wake()
        assert host.calls[-1] == ("open", "https://b.com")
    finally:
        browser.set_host(None)


def test_a_cut_to_a_closed_page_waits_for_its_first_paint():
    """The bloom switch handover: the page starts loading as the switch starts, and the old bloom stays up
    until it has drawn (the clear placeholder doesn't count), at most WAKE_WAIT_S."""
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import WAKE_WAIT_S, Engine
    from sprigcast.render.pictures import Pictures

    host = FakeHost()
    browser.set_host(host)
    try:
        col = SceneCollection(
            canvases=[Canvas(id="h", width=64, height=36)],
            sources=[SourceConfig(id="p", kind="browser", name="Alerts", settings={"url": "https://a.com"})],
            scenes=[Scene(id="one", name="One", canvas="h", items=[]),
                    Scene(id="two", name="Two", canvas="h", items=[SceneItem(source="p")])],
            active_scenes={"h": "one"},
        )
        engine = Engine(col)
        page = BrowserSource("p", {"url": "https://a.com"})
        page.asleep = True
        engine._sources = {"p": page}
        assert page.slow_wake
        new = col.model_copy(deep=True)
        new.active_scenes = {"h": "two"}
        engine._wait_for_waking("h", col.scenes[0], new, "two")
        page.asleep = False
        page.wake()  # loads as the switch starts
        assert host.calls == [("open", "https://a.com")]

        pictures = Pictures()
        assert page.video_frame() is not None  # the clear placeholder
        pictures.seen("p")
        now = time.perf_counter()
        assert engine._still_waking(pictures, "h", now) is not None  # not painted yet: the old bloom stays
        host.frame = np.ones((4, 4, 4), np.uint8)
        page.video_frame()
        assert engine._still_waking(pictures, "h", now) is None  # first paint: the cut lands

        engine._wait_for_waking("h", col.scenes[0], new, "two")
        assert "h" not in engine._waking  # awake already: nothing to wait for
        page.update({"url": "https://a.com", "keep_running": True})
        page.sleep()
        page.asleep = True
        assert not page.slow_wake  # a page kept running is back at once
        page._paused_at -= browser.RELEASE_AFTER_S  # ...until it has let go of its graphics device
        assert page.slow_wake
        page.first_picture = True
        page.wake()
        assert not page.first_picture  # its first picture back is waited for
        page.sleep()
        page.asleep = True
        page.update({"url": "https://a.com"})
        page.sleep()
        assert page.slow_wake
        page.wake()
        engine._waking["h"] = (col.scenes[0], now + WAKE_WAIT_S, {"p"})
        assert engine._still_waking(pictures, "h", now + WAKE_WAIT_S + 0.1) is None  # never later than the cap
    finally:
        browser.set_host(None)
