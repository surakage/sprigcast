"""Stream health: the reconnect / bitrate banner on Live, and the last stream's health page."""

import os
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.output.autopilot import Autopilot  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("HealthTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _streamer(name, **kw):
    base = dict(name=name, connected=True, status="live", frames=0, dropped=0, reconnects=0, autopilot=None,
                bitrate_kbps=6000)
    return types.SimpleNamespace(**{**base, **kw})


def test_notice_says_when_a_place_reconnects_or_its_bitrate_is_lowered():
    from sprigcast.app.health import notice

    assert notice([("horizontal", _streamer("Twitch"))]) == ("", "")
    pilot = Autopilot(6000)
    pilot.update(0.0, 2.0)
    pilot.update(1.0, 2.0)  # behind two readings in a row: a step down
    lowered = _streamer("YouTube", autopilot=pilot)
    assert notice([("horizontal", lowered)]) == ("warning", f"Bitrate lowered to {pilot.current_kbps} kbps: YouTube")
    dropped = _streamer("Twitch", connected=False, reconnects=2, status="reconnecting (try 2)")
    level, text = notice([("horizontal", dropped), ("horizontal", lowered)])
    assert level == "bad" and text.startswith("Reconnecting to Twitch… try 2  ·  Bitrate lowered to")
    shared = [("horizontal", _streamer(f"{name} (horizontal)", autopilot=pilot)) for name in ("Twitch", "Kick", "YouTube")]
    assert notice(shared) == ("warning", f"Bitrate lowered to {pilot.current_kbps} kbps: Twitch, Kick and YouTube"
                                         " (horizontal)")  # one phrase for a shared encoder, the canvas said once
    first = _streamer("Kick", connected=False, status="connecting")  # going live, not a reconnect
    assert notice([("vertical", first)]) == ("", "")


def test_session_health_counts_drops_reconnects_memory_and_hitches(app):
    from sprigcast.app import health

    pilot = Autopilot(6000)
    pilot.update(0.0, 2.0)
    pilot.update(1.0, 2.0)
    st = _streamer("Twitch", frames=3600, dropped=12, reconnects=1, autopilot=pilot)
    session = types.SimpleNamespace(streamers=[("horizontal", st)])
    t = [100.0]
    memory = iter([300.0, 480.0, 410.0, 410.0])
    watch = health.SessionHealth(session, clock=lambda: t[0], memory_mb=lambda: next(memory))
    for late in (0, 0, 5, 6, 40):  # the first event only sets the start; +1 isn't a hitch, +34 is
        watch.render(types.SimpleNamespace(dropped_ticks=late))
    for _ in range(3):
        t[0] += 60
        watch.tick()
    record = watch.finish(QSettings())
    assert record.seconds == 180 and record.peak_mb == 480 and record.hitches == 2 and record.late_frames == 40
    place = record.places[0]
    assert (place.dropped, place.reconnects, place.steps_down) == (12, 1, 1)
    assert place.lowest_kbps == pilot.current_kbps and place.target_kbps == 6000
    assert record.verdict()[0] == "bad"  # a reconnect
    saved = health.load(QSettings())
    assert len(saved) == 1 and saved[0].places[0].name == "Twitch" and saved[0].peak_mb == 480
    for _ in range(7):
        health.save(QSettings(), health.HealthRecord(started="2026-11-15 20:00", seconds=60))
    assert len(health.load(QSettings())) == health.KEEP  # only the last few are kept


def test_health_page_shows_tiles_per_place_lines_and_an_empty_state(app):
    from sprigcast.app.health import HealthRecord, PlaceHealth
    from sprigcast.app.health_page import HealthPage, health_popup

    empty = HealthPage([])
    assert not hasattr(empty, "pick")
    smooth = HealthRecord(started="2026-11-14 19:00", seconds=3600 * 2 + 300, peak_mb=512,
                          places=[PlaceHealth(name="Twitch", frames=432000, target_kbps=6000)])
    rough = HealthRecord(started="2026-11-15 20:10", seconds=1200, peak_mb=620, hitches=4,
                         places=[PlaceHealth(name="Twitch", frames=72000, dropped=900, reconnects=6,
                                             lowest_kbps=1400, target_kbps=6000, steps_down=3)])
    pop = health_popup([rough, smooth])
    page = pop.page
    assert page.pick.count() == 2 and "Rough" in page.verdict.text()
    texts = [page.tiles.itemAt(i).widget().findChildren(type(page.verdict))[0].text() for i in range(page.tiles.count())]
    assert texts == ["20 min", "900", "6", "620 MB", "4"]
    line = page.places.itemAt(0).widget().findChild(type(page.verdict), "healthNote").text()
    assert "6 reconnect tries" in line and "dipped to 1400 of 6000 kbps" in line  # kept before come-backs were
    page.pick.setCurrentIndex(1)
    assert "Smooth" in page.verdict.text()


def test_live_shows_the_banner_and_the_garden_check_opens_the_last_stream(app, tmp_path, monkeypatch):
    import keyring

    from sprigcast.app import health
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w.show()
        w._set_mode("live")
        card, side = w.live_stage.card, w.live_side
        card.set_notice("Reconnecting to Twitch… try 2", "bad")
        assert card.notice.isVisible() and "try 2" in card.notice.text()
        card.set_notice("")
        assert not card.notice.isVisible()
        w.meter_timer.stop()  # the numbers below are ours: on a slow run the 2 s sample replaced them mid-test
        w.last_resources = {"cpu": 4.6, "ram_mb": 209}
        w._refresh_garden()
        assert side.garden.numbers.text() == "CPU 4.6%  ·  209 MB  ·  0 Dropped" and side.garden.level == "good"
        w._disk_free_gb(w._recordings_folder())  # measured on a worker (as the window does at start)
        w._disk_job.result(timeout=10)
        health.save(QSettings(), health.HealthRecord(started="2026-11-15 20:10", seconds=600))
        pop = w._open_health()  # Stream health: the Garden check, on the last streams
        assert pop.garden.page.records[0].seconds == 600 and pop.garden.stack.currentWidget().widget() is pop.garden.page  # (in its scroll)
        pop.close()
        side.garden.click()  # (0.8, Petal set 6) the pill opens the status drop-down first
        drop = w._status_drop
        assert drop.isVisible() and drop.numbers["Memory"].text() == "209 MB"
        assert drop.word.text() == w.mode_clock.text()  # offline: the pill's own words, never a second state
        from PySide6.QtWidgets import QPushButton

        go = next(b for b in drop.findChildren(QPushButton) if b.text() == "Open Garden Check")
        go.click()  # ... and its Open Garden Check the whole picture
        assert not drop.isVisible()
        pop = w.findChildren(type(pop))[-1]
        garden = pop.garden
        assert garden.stack.currentIndex() == 0  # now: tiles, stream health and checks
        app.processEvents()  # (filled a tick after it opens)
        app.processEvents()  # its rows a tick later
        app.processEvents()  # and its chips a tick after that
        assert garden.values["cpu"].text() == "4.6%" and garden.values["ram"].text() == "209 MB"
        assert garden.values["recording"].text() == "Off" and garden.values["upload"].text() == "Not live"
        labels = [garden.checks.itemAt(i).widget().text() for i in range(garden.checks.count())]
        from sprigcast.output.recorder import is_hardware, pick_codec

        encoding = "GPU Encoder" if is_hardware(pick_codec()) else "CPU Encoding"  # (no "GPU Encoder" without one)
        assert any(encoding in t for t in labels) and any("Disk Has Room" in t for t in labels)
        garden.history.click()
        assert garden.stack.currentWidget().widget() is pop.garden.page
        garden.done.click()
        assert not pop.isVisible()
    finally:
        w.close()


def test_live_canvases_have_no_caption_above_them(app, tmp_path, monkeypatch):
    import keyring

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w.show()
        w._set_mode("live")
        w._refresh_previews()
        assert not any(p.show_title for p in w.previews.values())  # just the picture
        w._set_mode("build")
        w._refresh_previews()
        assert all(p.show_title == p.twin for p in w.previews.values())
    finally:
        w.close()


def test_header_shows_one_clock_and_the_details_beside_it(app, tmp_path, monkeypatch):
    """Streaming and recording at once: one unlabelled clock (the longer one), then both sets of details."""
    import keyring

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w.show()
        w._set_mode("live")
        w._side_status("rec", 2299, "1473 frames dropped: encoder busy", True)
        assert "0:38:19" in w.mode_clock.text() and "REC" not in w.mode_clock.text()
        w._live_destinations()  # an offline refresh doesn't replace the clock while recording
        assert "0:38:19" in w.mode_clock.text()
        w._side_status("live", 2400, "2 of 2 sending")
        text = w.mode_clock.text()
        # The details show beside the clock unless the window is too narrow for them (then only the clock: a
        # real screen at its own size and font can be, so look at what's offered as well as what's shown).
        assert "0:40:00" in text and "2 of 2 sending" in w._clock_details
        assert ("2 of 2 sending" in text) == (getattr(w, "_header_level", 0) < 1)
        # The recording's warning turns the Garden check amber instead of making the header longer.
        assert "1473 frames dropped" not in text and "1473 frames dropped" in w._rec_warning
        w._side_status("live", None)
        w._side_status("rec", None)
        assert w.mode_clock.text().startswith(("Offline", "Ready to go live"))
    finally:
        w.close()


def test_stream_health_rows_keep_name_and_detail_apart(app):
    from PySide6.QtWidgets import QFrame

    from sprigcast.app.garden_check import GardenSnapshot, garden_check_popup
    from sprigcast.app.live_stage import Elided

    long = "6000 kbps · 0 dropped · reconnected 3 times in the last hour, bitrate lowered by auto-pilot"
    snap = GardenSnapshot(rows=[("Twitch · horizontal", long, "warning", "bumpy"), ("Kick", "6000 kbps", "good", "steady")])
    pop = garden_check_popup(lambda: snap, [], None)
    pop.show()
    app.processEvents()  # filled a tick after it opens
    app.processEvents()  # and its rows shown and laid out together on the next
    app.processEvents()
    app.processEvents()
    rows = pop.findChildren(QFrame, "healthRow")
    assert len(rows) == 2
    for row in rows:
        name, detail = row.findChildren(Elided)
        assert 60 <= name.width() <= 170 and name.geometry().right() < detail.x()  # the name never sits over its detail
    assert rows[0].findChildren(Elided)[1].toolTip() == long  # cut short on screen, whole on hover
    pop.close()


def test_a_busy_pcs_long_cause_wraps_inside_the_garden_check(app):
    """The cause was one line: on a slow PC the page was wider than the pop-up (size check on Windows, 841 of 702)."""
    from sprigcast.app.garden_check import GardenSnapshot, garden_check_popup

    cause = ("312 frames drawn late in the last 10 s (the graphics card only 14% used, the CPU 71% busy); each frame "
             "takes 24.3 ms of its 16.7")
    pop = garden_check_popup(lambda: GardenSnapshot(word="Busy", word_cause=cause), [], None)
    pop.show()
    for _ in range(4):
        app.processEvents()
    garden = pop.garden
    assert garden.mood.text().startswith("312 frames drawn late")
    assert garden._now.minimumSizeHint().width() <= garden._now_scroll.viewport().width()
    pop.close()


def test_garden_check_reuses_rows_and_goes_away_when_closed(app):
    """Kept open, it redrew every row each second; closed, it stayed with its timer running (handles crept up)."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QFrame, QWidget

    from sprigcast.app.garden_check import GardenSnapshot, garden_check_popup

    snap = GardenSnapshot(rows=[("Twitch", "6000 kbps", "good", "steady")], checks=[("Mic heard", True, "")])
    parent = QWidget()
    pop = garden_check_popup(lambda: snap, [], parent)
    pop.show()
    for _ in range(3):  # tiles, then rows, then chips: a tick apart
        app.processEvents()
    row = pop.findChildren(QFrame, "healthRow")[0]
    pop.garden.refresh()
    assert pop.findChildren(QFrame, "healthRow")[0] is row  # same words: the same row
    snap.cpu = 7.5
    pop.garden.refresh()
    assert pop.garden.values["cpu"].text() == "7.5%"
    pop.accept()

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not [c for c in parent.children() if type(c).__name__ == "PopUp"]
    parent.deleteLater()


def test_garden_rows_change_in_place_while_live(app):
    """Live, a place's line says its kbps each second: the row's words change, the row isn't made again, and a tile's
    colour is a property the page's style picks (no style sheet of its own)."""
    from sprigcast.app.garden_check import GardenCheckPage, GardenSnapshot

    snaps = [GardenSnapshot(cpu=5.0, ram_mb=200, rows=[("Twitch", "Main · 6000 kbps", "good", "Good")])]
    page = GardenCheckPage(lambda: snaps[-1], [])
    row = page.rows.itemAt(0).widget()
    dot, title, info, state = row.parts
    snaps.append(GardenSnapshot(cpu=6.0, ram_mb=200, dropped=3, due=100,
                                rows=[("Twitch", "Main · 5800 kbps", "warning", "Slow")]))
    page.refresh()
    assert page.rows.itemAt(0).widget() is row and info.text() == "Main · 5800 kbps" and state.text() == "Slow"
    assert state.property("level") == "warning" and dot.property("level") == "warning"
    assert page.values["dropped"].property("tone") == "warn" and page.values["dropped"].styleSheet() == ""
    snaps.append(GardenSnapshot(rows=[]))
    page.refresh()
    assert page.rows.count() == 1 and page.rows.itemAt(0).widget().text() == "No places to stream yet."


def test_the_live_banner_keeps_its_size_however_often_it_is_asked(app):
    """Live 2026-11-22: a wrapped banner grew 12 px every second until it covered the preview."""
    from sprigcast.app.live_stage import StageCard

    card = StageCard()
    card.resize(700, 420)
    card.show()
    text = "Bitrate lowered to 3,600 kbps: Twitch, Kick, Facebook and YouTube (horizontal)  ·  Reconnecting to Kick… try 2"
    card.set_notice(text, "bad")
    first = card.notice.size()
    for _ in range(10):
        card.set_notice(text, "bad")
        card._notice_shown = None  # measured again each time, as a new text would be
        card.set_notice(text, "bad")
    assert card.notice.size() == first and first.height() < 100
    card.close()


def test_the_live_banner_wraps_and_keeps_its_size_in_a_narrow_window(app):
    """Live 2026-11-22: snapping SprigCast to half the screen made the banner wrap, and then grow with every resize."""
    from sprigcast.app.live_stage import StageCard

    card = StageCard()
    card.resize(900, 420)
    card.show()
    text = "Bitrate lowered to 3,600 kbps: Twitch, Kick, Facebook and YouTube (horizontal)"
    card.set_notice(text)
    sizes = []
    for width in (420, 380, 420, 380, 420, 380, 420):
        card.resize(width, 420)
        app.processEvents()
        card.set_notice(text)
        sizes.append((width, card.notice.height()))
    narrow = {h for w, h in sizes if w == 380}
    wide = {h for w, h in sizes if w == 420}
    assert len(narrow) == 1 and len(wide) == 1  # the same size each time it comes back to a width
    assert card.notice.width() <= 380 - 40 and 32 < max(narrow) < 120  # wrapped onto a few lines, inside the card
    card.resize(900, 420)
    app.processEvents()
    assert card.notice.height() == 32  # wide again: one line
    card.close()


def test_last_streams_tiles_are_never_squashed_in_the_garden_check(app):
    """User 2026-11-28: the number tiles of Last streams were squashed to thin bars, their numbers cut in half.
    The pop-up was sized before the tiles were made, and never grew for them."""
    from sprigcast.app.garden_check import GardenSnapshot, garden_check_popup
    from sprigcast.app.health import HealthRecord, PlaceHealth

    rough = HealthRecord(started="2026-11-27 20:04", seconds=7380, peak_mb=1535, hitches=774,
                         places=[PlaceHealth(name="Kick (horizontal)", frames=442800, dropped=2227, reconnects=38),
                                 PlaceHealth(name="Twitch Enhanced (2 qualities, + vertical)", frames=442800,
                                             dropped=3857, reconnects=39)])

    def tiles(pop):
        for _ in range(8):
            app.processEvents()
        page = pop.garden.page
        return [page.tiles.itemAt(i).widget() for i in range(page.tiles.count())]

    pop = garden_check_popup(lambda: GardenSnapshot(), [rough, rough], None, view="health")
    pop.show()
    made = tiles(pop)
    assert len(made) == 5
    assert all(t.height() >= t.sizeHint().height() >= 60 for t in made), [t.height() for t in made]
    pop.close()

    pop = garden_check_popup(lambda: GardenSnapshot(), [rough, rough], None)  # opened on "now", then Last streams
    pop.show()
    for _ in range(8):
        app.processEvents()
    pop.garden.show_view("health")
    made = tiles(pop)
    assert all(t.height() >= t.sizeHint().height() >= 60 for t in made), [t.height() for t in made]
    pop.close()


def test_a_streams_report_keeps_every_place_that_was_live_and_counts_real_reconnects(app):
    """User's stream 2026-11-27: five places went live, three stopped mid-stream and were left out (6084 dropped
    shown of about 10,045), and 77 tries over two outages read as 77 reconnects where 5 came back."""
    from types import SimpleNamespace

    from sprigcast.app.health import HealthRecord, SessionHealth
    from sprigcast.app.health_page import HealthPage

    def place(name, **numbers):
        return SimpleNamespace(name=name, frames=0, dropped=0, reconnects=0, **numbers)

    kick, facebook, youtube = place("Kick"), place("Facebook"), place("YouTube")
    session = SimpleNamespace(streamers=[(None, kick), (None, facebook), (None, youtube)])
    now = [0.0]
    watch = SessionHealth(session, clock=lambda: now[0], memory_mb=lambda: 500)
    now[0] = 600
    kick.frames, kick.dropped, kick.reconnects, kick.comebacks = 36000, 20, 33, 1
    facebook.frames, facebook.dropped = 36000, 75
    youtube.frames, youtube.dropped = 36000, 1000
    watch.tick()
    session.streamers = [(None, kick)]  # Facebook and YouTube stopped
    now[0] = 700
    watch.tick()
    again = place("YouTube")  # YouTube switched on again: a new streamer, counting from 0
    session.streamers = [(None, kick), (None, again)]
    now[0] = 1200
    again.frames, again.dropped = 30000, 231
    kick.frames, kick.reconnects, kick.comebacks = 72000, 38, 3
    watch.tick()
    record = watch.record
    by_name = {p.name: p for p in record.places}
    assert list(by_name) == ["Kick", "Facebook", "YouTube"]  # all three, in the order they went live
    assert by_name["Facebook"].dropped == 75 and by_name["Facebook"].stopped_after == 700
    assert (by_name["YouTube"].frames, by_name["YouTube"].dropped) == (66000, 1231)  # both of its runs
    assert by_name["YouTube"].stopped_after == 0 and by_name["Kick"].stopped_after == 0
    assert record.dropped == 20 + 75 + 1231
    assert (record.reconnects, record.comebacks) == (38, 3)  # tries, and times it came back

    record = HealthRecord.from_dict(__import__("json").loads(__import__("json").dumps(
        __import__("dataclasses").asdict(record))))  # as saved and read again
    page = HealthPage([record])
    tiles = {}
    for i in range(page.tiles.count()):
        big, small = page.tiles.itemAt(i).widget().findChildren(type(page.verdict))
        tiles[small.text()] = (big.text(), page.tiles.itemAt(i).widget().toolTip())
    assert tiles["Reconnects"][0] == "3" and "38 tries" in tiles["Reconnects"][1]
    assert tiles["Dropped frames"][0] == "1326"
    lines = [page.places.itemAt(i).widget().findChild(type(page.verdict), "healthNote").text() for i in range(3)]
    assert "3 reconnects (38 tries)" in lines[0]
    assert "stopped after 11 min" in lines[1]

    old = HealthRecord.from_dict({"started": "2026-11-27 20:04", "seconds": 7380, "places": [
        {"name": "Kick", "frames": 422202, "dropped": 2227, "reconnects": 38}]})  # kept by an earlier build
    assert old.comebacks is None
    page = HealthPage([old])
    names = [page.tiles.itemAt(i).widget().findChildren(type(page.verdict))[1].text() for i in range(page.tiles.count())]
    assert "Reconnect tries" in names and "Reconnects" not in names  # says what it has


def test_coming_back_live_is_counted_apart_from_the_tries():
    from types import SimpleNamespace

    from sprigcast.output.stream import log_live

    st = SimpleNamespace(name="Kick", reconnects=0, _url="")
    log_live(st)
    assert getattr(st, "comebacks", 0) == 0  # the first time live is no come-back
    st.reconnects = 33
    log_live(st)
    st.reconnects = 38
    log_live(st)
    assert st.comebacks == 2


def test_a_quiet_or_muted_mic_is_not_a_bump_on_a_recording_going_fine():
    """User 2026-12-03: a clean one-minute recording read "A few bumps" because the mic had been quiet half a
    minute. Muted on purpose is said as it is; quiet counts only after MIC_QUIET_S on air."""
    import time
    from types import SimpleNamespace

    from sprigcast.app import main_window
    from sprigcast.app.garden_check import GardenSnapshot

    def checks(muted, quiet_for):
        mic = SimpleNamespace(id="mic", kind="audio_input", settings={"muted": muted})
        me = SimpleNamespace(collection=SimpleNamespace(sources=[mic]), streaming=None, recording=object(),
                             _heard_at={"mic": time.monotonic() - quiet_for}, _encode_sessions=lambda: [])
        got = main_window.MainWindow._garden_checks(me, SimpleNamespace(disk_gb=None))
        return [c for c in got if c[0].startswith("Mic ")][0]

    assert checks(False, 40)[1] is True  # half a minute without talking: still heard
    assert checks(False, 40)[0] == "Mic heard"
    assert checks(True, 600)[1] is None and "muted" in checks(True, 600)[2]
    assert checks(True, 600)[0] == "Mic muted"  # (Dew, 0.7 build 5) never "Mic Heard" for a mic not heard
    assert checks(False, main_window.MIC_QUIET_S + 5)[1] is False
    assert GardenSnapshot(checks=[checks(True, 600)]).level() == "good"


def test_a_few_late_frames_a_second_are_not_hitches_and_dont_make_a_stream_bumpy():
    """Maple, build 14 Mac: "Last stream: 499 PC hitches" with 0 frames dropped in 28 minutes."""
    from sprigcast.app import health

    watch = health.SessionHealth(types.SimpleNamespace(streamers=[]), clock=lambda: 0.0, memory_mb=lambda: 0)
    total = 0
    watch.render(types.SimpleNamespace(dropped_ticks=0, fps=60))
    for late in (2, 3, 5, 6, 20):  # at 60 fps a hitch is 6 or more late in a second
        total += late
        watch.render(types.SimpleNamespace(dropped_ticks=total, fps=60))
    assert watch.record.hitches == 2
    calm = health.HealthRecord(started="2026-12-15 17:00", seconds=1680, hitches=20)
    assert calm.verdict()[0] == "good"  # under one a minute
    assert health.HealthRecord(started="x", seconds=1680, hitches=40).verdict()[0] == "warning"


def _dec16():
    """The user's 12-16 stream (1 h 4 min): nothing dropped, one 3 s YouTube blip that came back by itself, auto-pilot
    at 4800 of 6000 kbps everywhere, one hitch. It read "Rough" and "Last stream: bumpy" in red (user, 12-17)."""
    from sprigcast.app.health import HealthRecord, PlaceHealth

    dip = {"frames": 230_000, "lowest_kbps": 4800, "target_kbps": 6000, "steps_down": 1, "comebacks": 0}
    return HealthRecord(started="2026-12-16 23:51", seconds=3840, hitches=1, places=[
        PlaceHealth(name="Twitch (horizontal)", **dip),
        PlaceHealth(name="YouTube (horizontal)", **{**dip, "reconnects": 1, "comebacks": 1}),
        PlaceHealth(name="Kick (horizontal)", **dip), PlaceHealth(name="TikTok (vertical)", **dip)])


def test_a_quick_reconnect_that_came_back_by_itself_is_a_note_not_rough(app):
    level, line = _dec16().verdict()
    assert level == "warning"
    assert line == "Mostly smooth: YouTube reconnected by itself in moments."


def test_shallow_bitrate_dips_are_no_bump_and_deep_ones_are():
    from sprigcast.app.health import HealthRecord, PlaceHealth

    shallow = PlaceHealth(name="Twitch", frames=1000, lowest_kbps=4800, target_kbps=6000, steps_down=1)
    assert HealthRecord(started="x", seconds=600, places=[shallow]).verdict()[0] == "good"
    deep = PlaceHealth(name="Twitch", frames=1000, lowest_kbps=1400, target_kbps=6000, steps_down=3)
    assert HealthRecord(started="x", seconds=600, places=[deep]).verdict()[0] == "warning"


def test_long_or_many_outages_are_still_rough():
    from sprigcast.app.health import HealthRecord, PlaceHealth

    def verdict(**kw):
        place = PlaceHealth(name="YouTube (horizontal)", frames=1000, **kw)
        return HealthRecord(started="x", seconds=3600, places=[place]).verdict()

    assert verdict(reconnects=1, comebacks=1, offline_s=3)[0] == "warning"
    assert verdict(reconnects=2, comebacks=1, offline_s=45) == ("bad", "Rough: a place lost its connection.")
    assert verdict(reconnects=5, comebacks=5, offline_s=10)[1] == "Rough: places lost their connection 5 times."
    assert verdict(reconnects=1, comebacks=1, offline_s=3, stopped_after=600)[0] == "bad"  # it never ran on
    assert verdict(reconnects=9, comebacks=1)[0] == "bad"  # kept before downtime was: many tries for one comeback


def test_downtime_is_counted_while_a_place_is_down(app):
    from sprigcast.app import health

    st = _streamer("YouTube (horizontal)", frames=100)
    session = types.SimpleNamespace(streamers=[("horizontal", st)])
    t = [0.0]
    watch = health.SessionHealth(session, clock=lambda: t[0], memory_mb=lambda: 100.0)
    for second in range(1, 11):
        t[0] = float(second)
        st.connected, st.reconnects, st.comebacks = (False, 1, 0) if 4 <= second <= 6 else (True, st.reconnects,
                                                                                           1 if second > 6 else 0)
        watch.tick()
    place = watch.record.places[0]
    assert place.offline_s == 3 and place.quick_comeback


def test_the_destinations_chip_says_quick_reconnect_in_amber(app):
    from sprigcast.app import theme
    from sprigcast.app.live_stage import LiveSide

    side = LiveSide(*(lambda *a: None for _ in range(9)))
    side.set_last_stream(_dec16())
    assert side.last_stream.text().strip() == "Last stream: 1 quick reconnect"
    assert theme.WARN  # (the dot is the warning colour, not BAD)


def test_the_garden_check_colours_say_what_happened(app):
    """User 2026-12-17 "make sure it is accurate, cause it is misleading": the 12-16 stream's tiles."""
    from sprigcast.app.health_page import health_popup

    page = health_popup([_dec16()]).page
    assert "Mostly smooth: YouTube" in page.verdict.text()
    levels = {page.tiles.itemAt(i).widget().findChildren(type(page.verdict))[1].text():
              page.tiles.itemAt(i).widget().findChildren(type(page.verdict))[0].property("level")
              for i in range(page.tiles.count()) if page.tiles.itemAt(i).widget() is not page.more}
    assert levels["Dropped frames"] == "good" and levels["Reconnects"] == "warning"
    assert levels["Hitches"] in (None, "")  # one stutter in an hour: neither amber nor a tick


def test_a_place_line_says_how_long_the_picture_was_softer(app):
    """Owner's stream, build 19: "0 dropped" hid auto-pilot under 6000 kbps for about 9 min in 15 dips."""
    from sprigcast.app.health import HealthRecord, PlaceHealth, _sum
    from sprigcast.app.health_page import HealthPage

    place = PlaceHealth(name="Twitch", frames=232568, lowest_kbps=2880, target_kbps=6000, steps_down=15,
                        lowered_s=552)
    page = HealthPage([HealthRecord(started="2026-12-18 17:19", seconds=3877, places=[place])])
    line = page.places.itemAt(0).widget().findChild(type(page.verdict), "healthNote").text()
    assert "dipped to 2880 of 6000 kbps, picture softer for 9 min (the connection)" in line
    assert _sum(place, PlaceHealth(name="Twitch", lowered_s=8)).lowered_s == 560


def test_auto_pilot_counts_the_time_under_the_set_bitrate():
    from sprigcast.output.autopilot import Autopilot

    pilot = Autopilot(target_kbps=6000)
    pilot.update(0.0, 0.0)
    pilot.current_kbps = 4000  # stepped down
    for second in range(1, 61):
        pilot.update(float(second), 10.0, sending=0.0)  # behind, but this PC busy: the bitrate stays where it is
    assert 59 <= pilot.lowered_s <= 60
    pilot.update(1000.0, 10.0, sending=0.0)  # a long gap, and back up: neither counts more than a few seconds
    assert pilot.lowered_s <= 65


def test_the_garden_check_pill_keeps_its_width_as_the_numbers_change():
    """(Dew, 0.7 test build 4: the Live screen moved "like it's breathing") the numbers change width every 2 s,
    and the centred header moved with them: the pill and its numbers keep their widest width."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.live_stage import GardenCheck

    pill = GardenCheck()
    pill.set_numbers("CPU 14%  ·  1,209 MB  ·  0 dropped", "warning", 14.0)
    wide, numbers = pill.minimumWidth(), pill.numbers.minimumWidth()
    pill.set_numbers("CPU 4%  ·  209 MB  ·  0 dropped", "warning", 4.0)
    assert pill.minimumWidth() == wide and pill.numbers.minimumWidth() == numbers


def test_all_good_never_lists_what_needs_a_look_says_or_a_gpu_encoder_there_is_not(app):
    """(Lichen, Linux build 15) "Mic Quiet" sat under All Good while Needs a Look said the mic had heard nothing, and
    "GPU Encoder" was listed (with a grey dot) on a computer with none."""
    from types import SimpleNamespace

    from sprigcast.app.garden_check import GardenCheckPage, GardenSnapshot

    checks = [("Mic quiet", None, "Your mic heard nothing in the last two minutes."),
              ("Disk has room", True, "200 GB free"), ("CPU encoding", None, "No graphics-card encoder")]
    page = GardenCheckPage(lambda: GardenSnapshot(checks=checks), [])

    def chips():
        return [page.checks.itemAt(i).widget().accessibleName() for i in range(page.checks.count())
                if page.checks.itemAt(i).widget().accessibleName()]

    assert chips() == ["Mic quiet", "Disk has room", "CPU encoding"]
    page._findings = [SimpleNamespace(level="warning", area="Audio", title="Mic", text="heard nothing", fix="", act=None)]
    page._make_needs()
    assert chips() == ["Disk has room", "CPU encoding"]


def test_the_pill_bars_stay_still_where_the_cpu_draws(monkeypatch):
    """(Lichen, Linux build 15) no graphics driver: the bars moving every 2 s, filmed by a Display Capture of
    SprigCast itself, kept the CPU busy (55-83 % of a core) and the pill Busy. Still bars there; a new colour shows."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    from sprigcast.app import theme
    from sprigcast.app.live_stage import GardenCheck
    from sprigcast.render import card

    pill = GardenCheck()
    pill.set_numbers("CPU 4%", "good", 4.0)
    assert pill.bars.values == [4.0]
    monkeypatch.setattr(card, "RENDERER", "llvmpipe (LLVM 17.0.6, 256 bits)")
    drawn = []
    monkeypatch.setattr(pill.bars, "update", lambda *a: drawn.append(1))
    pill.set_numbers("CPU 40%", "good", 40.0)
    pill.set_numbers("CPU 9%", "good", 9.0)
    assert pill.bars.values == [4.0] and not drawn  # still
    pill.set_numbers("CPU 90%", "warning", 90.0)
    assert pill.bars.colour == theme.WARN and len(drawn) == 1  # only the colour changed
    monkeypatch.setattr(card, "RENDERER", "NVIDIA GeForce RTX 3060")
    pill.set_numbers("CPU 5%", "good", 5.0)
    assert pill.bars.values == [4.0, 5.0]

def test_mostly_smooth_names_the_place_and_its_own_share():
    """TikTok lost 354 of its 211,472 frames (0.17%) while Twitch lost none: the verdict said "under 0.1%" by
    counting Twitch's frames too (user's PC, build 18). It names the place and its own share now."""
    from sprigcast.app.health import HealthRecord, PlaceHealth

    twitch = PlaceHealth(name="Twitch (horizontal)", frames=211470)
    tiktok = PlaceHealth(name="TikTok (vertical)", frames=211118, dropped=354)
    assert HealthRecord(started="x", seconds=3525, places=[twitch, tiktok]).verdict() == (
        "warning", "Mostly smooth: TikTok dropped 354 frames (0.2%).")
    twitch.dropped = 20
    assert HealthRecord(started="x", seconds=3525, places=[twitch, tiktok]).verdict() == (
        "warning", "Mostly smooth: places dropped 374 frames, TikTok the most (0.2%).")


def test_stream_summary_late_frames_say_the_share_without_blaming_the_pc():
    from sprigcast.app.main_window import late_line

    assert late_line(41, 41 / 211500) == "41 frames drawn late (0.02%): each time the picture before stayed a moment longer"
    assert late_line(2432, 0.012).startswith("2,432 frames drawn late (1.2%)")
    assert late_line(1, 1e-6).startswith("1 frame drawn late (under 0.01%)")
    assert "couldn't" not in late_line(41, 0.0002)
