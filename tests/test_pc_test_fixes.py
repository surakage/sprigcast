"""Fixes from the hand test on the PC (2026-11-15): the wheel, + Add → Plugins, the header clock, crash
notes, one copy at a time and the last stream's health on Live."""

import os

import pytest
from sprigcast.core.systems import MACHINE

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wheel_event():
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    return QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, -120), QPoint(0, -120), Qt.MouseButton.NoButton,
                       Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)


def test_the_wheel_leaves_boxes_alone_until_clicked(qapp):
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QLineEdit, QVBoxLayout, QWidget

    from sprigcast.app.wheel_guard import WheelGuard

    page = QWidget()
    lay = QVBoxLayout(page)
    other, combo, spin = QLineEdit(), QComboBox(), QDoubleSpinBox()
    combo.addItems(["NVENC", "x264"])
    for w in (other, combo, spin):
        lay.addWidget(w)
    page.show()
    other.setFocus()
    qapp.processEvents()
    guard = WheelGuard()
    for box in (combo, spin):
        event = _wheel_event()
        assert guard.eventFilter(box, event) is True and not event.isAccepted()  # passed on to the page
    combo.setFocus()
    qapp.processEvents()
    if combo.hasFocus():
        assert guard.eventFilter(combo, _wheel_event()) is False  # clicked into: the wheel changes it
    assert not other.property("_sprigcast_wheel_guard")  # only drop-downs and number boxes get the guard
    page.close()


def test_a_click_opens_a_submenu(qapp):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from sprigcast.app.click_menu import ClickMenu

    menu = ClickMenu()
    menu.addAction("Chat")
    sub = menu.addMenu("Plugins")
    sub.addAction("Slide show")
    menu.popup(menu.pos())
    qapp.processEvents()
    at = QPointF(menu.actionGeometry(sub.menuAction()).center())
    release = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, at, at, Qt.MouseButton.LeftButton,
                          Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    menu.mouseReleaseEvent(release)
    qapp.processEvents()
    assert sub.isVisible()
    sub.close()
    menu.close()


def test_a_plugin_overlay_goes_on_the_bloom_even_with_a_sprig_open(tmp_path, monkeypatch, qapp):
    """Plugins are added like sprigs (user 2026-12-06): on the bloom, filed in the Plugins folder, never inside the
    sprig you have open (Dew 2026-12-07: Roll Call landed inside the Chat Walkers sprig)."""
    import keyring

    from sprigcast.app import main_window
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="ps", kind=PART_KIND, name="P", settings={"scene": "p"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal", items=[SceneItem(source="ps")]),
                Scene(id="p", name="P", canvas="horizontal", kind="part")],
        active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        class Overlay:
            label, defaults, own_sprig = "Snap", {}, (800, 1000)

        class Accept:
            def __init__(self, *_a, **_kw):
                pass

            def exec(self):
                return True

            def values(self):
                return {}

        monkeypatch.setattr(main_window, "source_class", lambda kind: Overlay)
        monkeypatch.setattr(main_window, "SettingsDialog", Accept)
        w.last_bloom_id = "a"
        w.selected_scene_id = "p"  # the sprig is open
        w._add_from_class("snap", "Snap")
        assert col.scene("p").items == []  # the open sprig is as it was
        bloom = col.scene("a")
        assert len(bloom.items) == 2 and col.source(bloom.items[1].source).kind == PART_KIND
        made = col.part_of(col.source(bloom.items[1].source))
        assert made.id != "p" and col.folder(made.folder).name == "Plugins"
        w.selected_scene_id = "a"
        w._add_from_class("snap", "Snap")  # a second one: the same Plugins folder
        assert len([f for f in col.part_folders() if f.name == "Plugins"]) == 1
    finally:
        w.close()


def test_the_header_clock_keeps_its_room_as_seconds_tick(tmp_path, monkeypatch, qapp):
    import keyring

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        widths = set()
        for seconds in (3671, 3608, 4111, 4444):  # 1:01:11 1:00:08 1:08:31 1:14:04
            w._side_status("live", seconds, "2 of 2 sending")
            widths.add(w.mode_clock.minimumWidth())
        assert len(widths) == 1
        assert "1:14:04" in w.mode_clock.text()  # shows the real time, measured as 8:88:88
    finally:
        w._side_status("live", None)
        w.close()


CRASH_LOG = """
=== SprigCast run 0.2.0 pid 4100 started 2026-11-15 18:00:00
=== SprigCast run 0.2.0 pid 5120 started 2026-11-15 19:00:00
Windows fatal exception: access violation

Thread 0x00001f44 (most recent call first):
  File "C:\\\\SprigCast\\\\sprigcast\\\\render\\\\engine.py", line 812 in _draw
  File "C:\\\\SprigCast\\\\sprigcast\\\\render\\\\engine.py", line 700 in run

=== SprigCast run 0.2.0 pid 6000 started 2026-11-15 20:00:00
"""

EVENTS = """Event[0]
  Log Name: Application
  Source: Application Error
Description:
Faulting application name: SprigCast.exe, version: 0.2.0.0, time stamp: 0x6710
Faulting module name: nvcuda64.dll, version: 32.0.15.6094, time stamp: 0x6700
Exception code: 0xc0000005
Fault offset: 0x00000000001a2b3c
Faulting process id: 0x1400
"""


def test_the_crash_log_says_what_happened_in_that_run():
    from sprigcast.app.crash_report import read_crash_log, read_windows_events

    found = read_crash_log(CRASH_LOG, 5120)
    assert found.cause == "access violation" and found.where == "engine.py, line 812 in _draw"
    assert read_crash_log(CRASH_LOG, 4100).cause == ""  # that run ended without a crash dump
    module = read_windows_events(EVENTS, 0x1400)
    assert (module.module, module.cause) == ("nvcuda64.dll", "access violation")
    assert read_windows_events(EVENTS, 999).module == ""


def test_the_next_start_notices_an_unclean_exit(tmp_path):
    import json

    from sprigcast.app import crash_report

    log = tmp_path / "crash.log"
    log.write_text(CRASH_LOG, encoding="utf-8")
    assert crash_report.check(tmp_path, log, events=lambda: "") is None  # first run: nothing to say
    crash_report.closed_cleanly(tmp_path)
    assert crash_report.check(tmp_path, log, events=lambda: "") is None  # a clean exit
    (tmp_path / "running.json").write_text(json.dumps({"pid": 5120, "started": "2026-11-15 19:00:00"}))
    found = crash_report.check(tmp_path, log, events=lambda: EVENTS.replace("0x1400", hex(5120)))
    assert found is not None and found.summary() == "Access violation in nvcuda64.dll"
    assert "closed unexpectedly: Access violation in nvcuda64.dll (at engine.py, line 812" in log.read_text()
    assert json.loads((tmp_path / "running.json").read_text())["pid"] == os.getpid()
    (tmp_path / "running.json").write_text(json.dumps({"pid": 7, "started": "x"}))
    assert crash_report.check(tmp_path, log, events=lambda: "").summary().startswith("No error was recorded")


def test_windows_signing_out_is_not_a_crash(tmp_path):
    """Dew build 13: after a Windows sign-out the next start said "closed unexpectedly" and asked about safe mode."""
    import json

    from sprigcast.app import crash_report

    log = tmp_path / "crash.log"
    log.write_text("", encoding="utf-8")
    assert crash_report.check(tmp_path, log, events=lambda: "") is None
    crash_report.session_ending(tmp_path)  # Windows asked to end the session, then ended SprigCast
    mark = json.loads((tmp_path / "running.json").read_text())
    (tmp_path / "running.json").write_text(json.dumps({**mark, "pid": 7}))
    assert crash_report.check(tmp_path, log, events=lambda: "") is None
    assert "closed unexpectedly" not in log.read_text()


def test_a_second_launch_brings_the_first_forward(qapp):
    from PySide6.QtCore import QElapsedTimer

    from sprigcast.app import single_instance

    name = f"SprigCastTest{os.getpid()}"
    asked = []
    server = single_instance.listen(lambda: asked.append(1), name=name)
    assert server is not None
    # The second launch is its own program (a thread would hold Python's lock in Qt's blocking wait).
    import subprocess
    import sys

    code = ("import time; from sprigcast.app import single_instance as s; t = time.monotonic(); "
            f"print(s.ask_running_copy({name!r}), time.monotonic() - t)")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    second = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
    clock = QElapsedTimer()
    clock.start()
    while (second.poll() is None or not asked) and clock.elapsed() < 15000:
        qapp.processEvents()
    out = second.communicate(timeout=5)[0]
    answer, took = out.split()
    assert answer == "True" and asked == [1]
    assert float(took) < 1.5  # it quit once the first copy answered, not after its whole two-second wait
    server.close()
    assert single_instance.ask_running_copy(name, wait_ms=100) is False  # nobody running: start normally


def test_live_shows_how_the_last_stream_went(qapp):
    from sprigcast.app.health import HealthRecord, PlaceHealth
    from sprigcast.app.live_stage import LiveSide

    side = LiveSide(*(lambda *a: None for _ in range(9)))
    opened = []
    side.on_health = lambda: opened.append(1)
    side.set_last_stream(None)
    assert side.last_stream.isHidden()
    side.set_last_stream(HealthRecord(started="2026-11-15 20:10", seconds=3600))
    assert side.last_stream.text().strip() == "Last stream: smooth" and not side.last_stream.isHidden()
    place = PlaceHealth(name="Twitch", frames=200_000, dropped=12)
    side.set_last_stream(HealthRecord(started="2026-11-15 21:10", seconds=3600, places=[place]))
    assert side.last_stream.text().strip() == "Last stream: 12 drops"
    lossy = PlaceHealth(name="Twitch", frames=1000, dropped=50)
    side.set_last_stream(HealthRecord(started="2026-11-15 21:10", seconds=3600, places=[lossy]))
    assert side.last_stream.text().strip() == "Last stream: bumpy  ·  50 drops"
    # Maple, build 9 Mac, 2026-12-11: 0 drops, a few late frames at Go Live, and it read "bumpy"
    clean = PlaceHealth(name="Twitch", frames=12_409)
    side.set_last_stream(HealthRecord(started="2026-12-11 09:50", seconds=210, places=[clean], hitches=5))
    assert side.last_stream.text().strip() == f"Last stream: 5 {MACHINE} hitches"
    from sprigcast.app import busy_pc

    busy_pc.MACHINE, was = "Mac", busy_pc.MACHINE  # (Maple, build 19) a Mac says Mac
    try:
        side.set_last_stream(HealthRecord(started="2026-12-11 09:51", seconds=210, places=[clean], hitches=5))
        assert side.last_stream.text().strip() == "Last stream: 5 Mac hitches"
    finally:
        busy_pc.MACHINE = was
    side.last_stream.click()
    assert opened == [1]


def test_a_wheel_over_an_unclicked_drop_down_never_changes_it(qapp):
    """PC test 2026-11-17: scrolling over a place's Resolution set it to 480p. Qt hands a WheelFocus box the
    focus before any filter sees the wheel, so the guard now takes WheelFocus away as boxes are made."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QLineEdit, QSpinBox, QVBoxLayout, QWidget

    from sprigcast.app import wheel_guard

    from sprigcast.app import theme

    wheel_guard.install(qapp)
    before = qapp.style().name()
    qapp.setStyle(theme.guarded_style(before))  # the system look: boxes still get the guard as they're made
    page = QWidget()
    lay = QVBoxLayout(page)
    other, combo, spin = QLineEdit(), QComboBox(), QSpinBox()
    combo.setFocusPolicy(Qt.FocusPolicy.WheelFocus)  # what some styles give a drop-down
    combo.addItems(["1080p", "720p", "480p"])
    for w in (other, combo, spin):
        lay.addWidget(w)
    page.show()
    other.setFocus()
    qapp.processEvents()
    wheel_guard.settle(step=None)  # (on a timer just after they're made)
    assert combo.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert spin.focusPolicy() != Qt.FocusPolicy.WheelFocus
    qapp.sendEvent(combo, _wheel_event())
    assert combo.currentIndex() == 0 and not combo.hasFocus()
    page.close()
    qapp.setStyle(before)


def test_no_app_wide_python_hooks_and_the_ui_gets_the_lock_while_building(qapp):
    """PC test 2026-11-17: opening Settings or any pop-up while live froze SprigCast for seconds. An app-wide
    wheel filter ran Python for each of ~36,000 events while worker threads held Python's lock. Now each
    drop-down and number box has its own guard, and Python hands the lock over quickly while widgets are made."""
    import sys

    from PySide6.QtWidgets import QComboBox

    from sprigcast.app import theme, wheel_guard

    the_guard = wheel_guard.install(qapp)
    combo = QComboBox()
    wheel_guard.guard(combo)
    wheel_guard.guard(combo)  # once per widget
    wheel_guard.settle(step=None)
    assert combo.property(wheel_guard.GUARDED)
    assert the_guard.eventFilter(combo, _wheel_event()) is True

    theme._burst_until = 0.0
    theme._burst_over()  # any burst left over from widgets made earlier
    usual = sys.getswitchinterval()
    theme.ui_burst()
    assert sys.getswitchinterval() <= theme.BURST_SWITCH_S
    theme._burst_until = 0.0
    theme._burst_over()
    assert sys.getswitchinterval() == usual


def test_restyling_on_the_live_screen_never_keeps_the_quick_hand_over_on(qapp, monkeypatch):
    """Build 44094725157's heavy run: any restyle (a label recoloured every second) restarted the burst, so the
    lock changed hands every 0.1 ms for good and the canvases fell to 14-41 fps. Only a pop-up opening starts
    one now (modal(), Settings), and one never lasts more than BURST_MAX_S."""
    import sys

    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget

    from sprigcast.app import theme

    theme.apply_theme(qapp)
    theme._burst_until = 0.0
    theme._burst_over()
    usual = sys.getswitchinterval()
    window = QWidget()
    QVBoxLayout(window).addWidget(label := QLabel("Live"))
    window.show()
    theme._burst_until = 0.0
    theme._burst_over()  # the window's own burst, over
    for i in range(5):
        label.setStyleSheet(f"color: #{i}{i}{i}")  # restyled while live
        chip = QLabel("Chip")  # a piece made again on a refresh, styled before it's placed
        chip.setStyleSheet("color: #fff")
        chip.ensurePolished()
        qapp.processEvents()
        assert sys.getswitchinterval() == usual
    dialog = QDialog(window)
    QVBoxLayout(dialog).addWidget(QLabel("Settings"))
    theme.ui_burst()  # a pop-up opening (modal() starts one): a burst while its widgets are made
    dialog.show()
    qapp.processEvents()
    assert sys.getswitchinterval() <= theme.BURST_SWITCH_S
    clock = [theme._burst_began + theme.BURST_MAX_S + 1]
    monkeypatch.setattr(theme.time, "monotonic", lambda: clock[0])
    before = theme._burst_until
    theme.ui_burst(starts=False)  # still restyling after the cap: not stretched any further
    assert theme._burst_until == before
    theme._burst_over()
    assert sys.getswitchinterval() == usual
    dialog.close()
    window.close()


def test_the_style_has_no_python_in_it_and_menus_are_still_rounded(qapp):
    """PC 2026-11-18: opening any pop-up paused the canvases about a second (Settings → Stream 1.5 s). Qt called
    the Python style's polish() for each of ~3,600 widgets, each waiting for Python's lock. The style is plain
    Qt now; drop-downs, number boxes and menus get what they need as they're made or shown."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QMenu, QPushButton, QSpinBox

    from sprigcast.app import theme, wheel_guard

    style = theme.roomy_style()
    assert type(style).__module__.startswith("PySide6")  # no Python subclass: Qt never calls back per widget
    boxes = (QComboBox(), QSpinBox(), QDoubleSpinBox())
    assert all(box._guard_due for box in boxes)  # noted at once, with no call into Qt
    wheel_guard.settle(step=None)  # the rest just after
    for box in boxes:
        assert box.property(wheel_guard.GUARDED) and box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    spin = QSpinBox()
    assert spin.lineEdit().textMargins().left() == theme.NUMBER_PAD
    spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
    assert spin.lineEdit().textMargins().left() == theme.NUMBER_PAD // 2
    menu = QMenu()
    sub = menu.addMenu("More")
    assert sub.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    button_menu = QMenu()
    QPushButton().setMenu(button_menu)
    assert button_menu.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    other = QMenu()
    theme.rounded_menus(other)
    assert other.windowFlags() & Qt.WindowType.FramelessWindowHint


def test_sloth_pictures_are_read_once_small_and_shrunk_once_for_every_pop_up():
    """About read and shrank its 1024 px sloth each time it opened (64 ms on the PC while live)."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import empty

    empty.warm_art(("welcome",))
    assert empty._images["welcome"].width() <= empty.ART_MAX
    a, b = empty.ArtPicture("welcome", 120), empty.ArtPicture("welcome", 120)
    size = empty._image("welcome").size().scaled(a.size(), empty.Qt.AspectRatioMode.KeepAspectRatio)
    import time

    first = a._shrunk(None, size)  # None at first: shrunk on a worker, not the window's thread (report 2026-12-13)
    for _ in range(200):
        if first is not None:
            break
        time.sleep(0.01)
        first = a._shrunk(None, size)
    assert first is not None and first is b._shrunk(None, size)  # shrunk once, shared


def test_api_screenshots_are_taken_off_the_window_thread(tmp_path, monkeypatch):
    """A Control API screenshot (Streamer.bot, Stream Deck) waited for a frame and made the PNG on the window's
    thread (PC sweep 2026-11-18): it runs on a worker now, the window still drawing."""
    import threading
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import screenshot
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=64, height=36)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    w = MainWindow(col, Path(tmp_path) / "scenes.json")
    seen = []
    monkeypatch.setattr(screenshot, "take", lambda *a, **k: seen.append(threading.current_thread()) or [])
    monkeypatch.setattr(screenshot, "take_one", lambda *a, **k: seen.append(threading.current_thread()) or None)
    try:
        assert w._screenshot(None, None, False, True) == []
        assert w._source_screenshot("x", "X", None, False, True) is None
        assert len(seen) == 2 and all(t is not threading.main_thread() for t in seen)
    finally:
        w.close()


def test_pop_ups_dont_repaint_the_window_behind(qapp):
    """Qt repaints a whole window when it loses the focus to a pop-up unless its active and inactive colours match;
    Windows' own palette doesn't, so every pop-up repainted the main window (PC 2026-11-18)."""
    from PySide6.QtGui import QColor, QPalette

    from sprigcast.app.theme import same_when_inactive

    palette = QPalette()
    palette.setColor(QPalette.ColorGroup.Inactive, QPalette.ColorRole.Highlight, QColor("#123456"))
    palette.setColor(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight, QColor("#abcdef"))
    same_when_inactive(palette)
    assert palette.isEqual(QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive)
    assert palette.color(QPalette.ColorGroup.Inactive, QPalette.ColorRole.Highlight) == QColor("#abcdef")


def test_number_box_chevrons_are_drawn_once(qapp):
    from sprigcast.app.transitions_panel import ChevronSpin

    box = ChevronSpin()
    box.resize(120, 40)
    first = box.grab()
    pix = ChevronSpin._chevrons[box.devicePixelRatioF()]
    box.grab()
    assert ChevronSpin._chevrons[box.devicePixelRatioF()] is pix and not first.isNull()


def test_hotkeys_count_before_the_rows_are_made(qapp):
    from sprigcast.app.hotkeys_dialog import HotkeysPage
    from sprigcast.app.hotkeys import TOGGLE_STREAM
    from sprigcast.core.scene import Canvas, SceneCollection

    collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    collection.hotkeys = {TOGGLE_STREAM: "Ctrl+Alt+S", "nothing_like_this": "Ctrl+Alt+Q"}
    page = HotkeysPage(collection, cards_later=True)
    assert page.count.text() == "1 Key Set"  # said at once; only actions on the page count
    page.finish()
    assert page.count.text() == "1 Key Set"


def test_item_views_dont_repaint_when_a_pop_up_takes_the_focus(qapp):
    """Qt's item views repaint their whole viewport when the window loses or gets back the focus; the Library's
    and Inside list's rows paint in Python (101-156 ms per pop-up over Build mode, PC 2026-11-18)."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.build_stage import InsideList
    from sprigcast.app.library import LibraryTree

    class Spy(QObject):
        paints = 0

        def eventFilter(self, _obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Paint:
                Spy.paints += 1
            return False

    spy = Spy()
    for view in (LibraryTree(), InsideList()):
        view.resize(200, 200)
        view.show()
        qapp.processEvents()
        view.viewport().installEventFilter(spy)
        qapp.processEvents()  # anything still due from showing
        Spy.paints = 0
        for kind in (QEvent.Type.WindowDeactivate, QEvent.Type.WindowActivate):
            QApplication.sendEvent(view, QEvent(kind))
        qapp.processEvents()
        assert Spy.paints == 0, type(view).__name__
        view.viewport().update()
        qapp.processEvents()
        assert Spy.paints == 1  # still paints when something changes
        view.close()


def test_elided_measures_once_and_again_in_a_new_font(qapp):
    from sprigcast.app.live_stage import Elided

    from sprigcast.app import theme

    label = Elided("Twitch · 6000 kbps")
    label.ensurePolished()
    first = label.sizeHint()
    assert label.sizeHint() is first  # answered from memory: no call into Qt
    font = label.font()
    font.setPixelSize(font.pixelSize() * 2 if font.pixelSize() > 0 else 30)
    label.setFont(font)
    theme.looks_applied += 1  # a new theme: measured again
    assert label.sizeHint().width() > first.width()
    label.setText("Twitch · 6000 kbps and a good deal more")
    assert label.sizeHint().width() > first.width()


def test_start_with_windows_is_read_once(monkeypatch):
    from sprigcast.app import autostart

    monkeypatch.setattr(autostart, "supported", lambda: True)
    monkeypatch.setattr(autostart, "_known", True)
    assert autostart.enabled() is True  # remembered: the registry isn't read again for Settings


def test_bloom_tiles_draw_once_per_look(qapp):
    """A pop-up opening, or the screen waking, repaints every tile: copied, not drawn again."""
    from sprigcast.app.live_panel import BloomTile

    tile = BloomTile("Just chatting")
    tile.resize(180, BloomTile.HEIGHT)
    first = tile.grab()
    picture = tile._picture
    tile.grab()
    assert tile._picture is picture and not first.isNull()
    tile.setChecked(True) if tile.isCheckable() else tile.set_key("F1")
    tile.grab()
    assert tile._picture is not picture  # a new look: drawn again


def test_pop_up_being_made_holds_the_preview_and_meters(qapp, monkeypatch):
    from sprigcast.app import theme
    from sprigcast.app.preview import Preview

    view = Preview("horizontal", "Horizontal", (16, 9))
    calls = []
    monkeypatch.setattr(view, "update", lambda *a: calls.append(1))
    monkeypatch.setattr(theme, "bursting", lambda: True)
    view.set_frame(bytes(4 * 4 * 4), 4, 4)
    assert not calls and view._image is not None  # kept: the next frame paints it
    monkeypatch.setattr(theme, "bursting", lambda: False)
    view.set_frame(bytes(4 * 4 * 4), 4, 4)
    assert calls == [1]


def test_the_recording_clock_is_laid_out_once_a_second_not_on_every_poll(tmp_path, monkeypatch):
    """The recording's status asks 30 times a second; the header was restyled and laid out each time."""
    from test_build_easy import _window

    _col, w = _window(tmp_path, monkeypatch, "SprigCastRecClock")
    try:
        shows = []
        real = w._show_clock
        monkeypatch.setattr(w, "_show_clock", lambda: (shows.append(1), real()))
        for _ in range(30):
            w._side_status("rec", 5)
        assert len(shows) == 1 and "0:00:05" in w.mode_clock.text()
        w._side_status("rec", 6)
        assert len(shows) == 2 and "0:00:06" in w.mode_clock.text()
        w._side_status("rec", 6, "12 frames left out", True)  # a warning in the same second is said at once
        assert len(shows) == 3 and w._rec_warning == "12 frames left out"
        w._side_status("rec", None)
        assert "0:00:06" not in w.mode_clock.text()
        w._side_status("rec", 6, "12 frames left out", True)  # the same words after Offline: shown again
        assert "0:00:06" in w.mode_clock.text()
    finally:
        w._side_status("rec", None)
        w.close()


def test_the_meters_move_once_a_poll_to_the_loudest_reading(tmp_path, monkeypatch):
    """Polled less often with the previews off, a short loud moment between two polls still shows."""
    from test_build_easy import _window

    from sprigcast.render.engine import AudioLevels

    _col, w = _window(tmp_path, monkeypatch, "SprigCastMetersOnce")
    try:
        w._set_mode("live")
        moved = []
        monkeypatch.setattr(w.live_side, "set_levels", moved.append)
        monkeypatch.setattr(w, "isVisible", lambda: True)
        while not w.engine.events.empty():
            w.engine.events.get_nowait()
        for peak in (-50.0, -6.0, -40.0):
            w.engine.events.put(AudioLevels({"mic": (peak, peak - 5)}))
        w._poll_engine()
        assert [m["mic"] for m in moved] == [(-6.0, -11.0)]
    finally:
        w.close()


def test_a_plugin_that_follows_the_sound_keeps_the_full_pace_whenever_it_is_added(tmp_path, monkeypatch):
    """With the previews off a weak PC checks less often, but not while a plugin moves things on air to the sound."""
    from test_build_easy import _window

    from sprigcast import plugin_hooks
    from sprigcast.app import lowend

    monkeypatch.delenv("SPRIGCAST_FULL_POLL", raising=False)
    monkeypatch.setattr(lowend, "weak_now", lambda: True)
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [])
    _col, w = _window(tmp_path, monkeypatch, "SprigCastWeakPace")
    try:
        monkeypatch.setattr(w, "isVisible", lambda: True)
        monkeypatch.setattr(w, "_watched_previews", set)
        w._poll_engine()
        assert w.timer.interval() == w.POLL_WEAK_MS
        plugin_hooks._LEVEL_WATCHERS.append(lambda api, levels: None)
        w._poll_engine()
        assert w.timer.interval() == w.POLL_SHOWN_MS
        plugin_hooks._LEVEL_WATCHERS.clear()
        w._poll_engine()
        assert w.timer.interval() == w.POLL_WEAK_MS
        follows = []
        plugin_hooks.register_level_watcher(lambda api, levels: None, needed=lambda: bool(follows))
        w._poll_engine()
        assert w.timer.interval() == w.POLL_WEAK_MS  # there, but following nothing
        follows.append(1)
        w._poll_engine()
        assert w.timer.interval() == w.POLL_SHOWN_MS
    finally:
        w.close()


def test_a_weak_pcs_window_rests_when_nobody_is_at_it(tmp_path, monkeypatch):
    """(Mike's PC, build 11: the window's thread took 21% of a core live with nobody touching it.) A minute without the
    pointer moving over the window, previews off: news 4 times a second; the usual pace once it moves there again."""
    from PySide6.QtCore import QPoint, QRect
    from test_build_easy import _window

    from sprigcast import plugin_hooks
    from sprigcast.app import lowend, main_window

    monkeypatch.delenv("SPRIGCAST_FULL_POLL", raising=False)
    monkeypatch.setattr(lowend, "weak_now", lambda: True)
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [])
    pointer, now = [QPoint(50, 50)], [1000.0]
    monkeypatch.setattr(main_window.QCursor, "pos", staticmethod(lambda: pointer[0]))
    _col, w = _window(tmp_path, monkeypatch, "SprigCastWindowRests")
    try:
        monkeypatch.setattr(w, "isVisible", lambda: True)
        monkeypatch.setattr(w, "frameGeometry", lambda: QRect(0, 0, 1000, 700))
        monkeypatch.setattr(w, "_watched_previews", set)
        monkeypatch.setattr(main_window.time, "monotonic", lambda: now[0])
        w._poll_engine()
        now[0] += w.REST_AFTER_S - 1
        w._poll_engine()
        assert w.timer.interval() == w.POLL_WEAK_MS
        now[0] += 2
        w._poll_engine()
        assert w.timer.interval() == w.POLL_HIDDEN_MS
        pointer[0] = QPoint(1500, 50)  # over a game on the other screen: still nobody at SprigCast
        w._poll_engine()
        assert w.timer.interval() == w.POLL_HIDDEN_MS
        pointer[0] = QPoint(300, 60)
        w._poll_engine()
        assert w.timer.interval() == w.POLL_WEAK_MS
        now[0] += w.REST_AFTER_S + 1
        w._poll_engine()
        assert w.timer.interval() == w.POLL_HIDDEN_MS
        monkeypatch.setattr(w, "_watched_previews", lambda: {"horizontal"})  # a preview back on: the full pace
        w._poll_engine()
        assert w.timer.interval() == w.POLL_SHOWN_MS
    finally:
        monkeypatch.undo()
        w.close()
