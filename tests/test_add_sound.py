"""Add a Sound's sheet and a sound's right-click menu (0.7)."""

import threading
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")

from sprigcast.app import add_sound as A  # noqa: E402
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402

MIC, CARD = "Microphone (Shure MV7)", "Digital Audio Interface (Elgato HD60 X)"


class Quiet(A.Listener):
    """Remembers what it was asked to hear."""

    def __init__(self):
        super().__init__()
        self.asked = []

    def listen(self, kind, devices):
        self.asked.append((kind, list(devices)))

    def levels(self):
        return {CARD: -20.0}


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("AddSoundTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"},
                          sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": MIC})])
    w = MainWindow(col, tmp_path / "s.json", tmp_path / "plugins")
    yield w
    w.close()


def _look(kind, fresh=False):
    return A.rows_for(kind, [MIC, CARD] if kind == A.MIC else ["Speakers (Realtek(R) Audio)"], MIC if kind == A.MIC else "")


def _sheet(window):
    from PySide6.QtWidgets import QApplication

    sheet = A.AddSoundSheet(window, look=_look, listener=Quiet())
    sheet.show()
    end = time.monotonic() + 5
    while not (sheet._found and sheet._timer.isActive()) and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    return sheet


def test_rows_read_by_the_devices_own_name():
    rows = A.rows_for(A.MIC, [MIC, CARD, "Line In (Realtek(R) Audio)", "Microphone (Realtek(R) Audio)"], MIC)
    assert rows[0].device == "default" and "Shure MV7" in rows[0].small
    assert [r.name for r in rows[1:]] == ["Shure MV7", "Elgato HD60 X", "Line In", "Microphone"]  # two of one card: the socket
    assert rows[2].small == "Capture Card Sound" and rows[3].small == "Realtek(R) Audio"
    assert A.split_name("Built-in Audio Analog Stereo") == ("Built-in Audio Analog Stereo", "")


def test_a_look_never_opens_what_it_shouldnt(monkeypatch):
    from sprigcast.audio import asio
    from sprigcast.core import systems

    monkeypatch.setattr(systems, "is_mac", lambda: False)
    monkeypatch.setattr(asio, "is_label", lambda name: name == "ASIO")
    assert A.can_listen(A.MIC, MIC) and A.can_listen(A.DESKTOP, "Headset (WH-1000XM4)")
    for name in ("ASIO", "Headset (WH-1000XM4 Hands-Free AG Audio)", "Headset (Galaxy Buds2)", "AirPods Pro"):
        assert not A.can_listen(A.MIC, name)
    monkeypatch.setattr(systems, "is_mac", lambda: True)
    assert A.can_listen(A.MIC, "MacBook Pro Microphone") and not A.can_listen(A.MIC, "MacBook Pro Microphone", mic_allowed=False)
    assert not A.can_listen(A.DESKTOP, "default")


def test_listener_opens_a_few_and_closes_them_all():
    opened, closed, off = [], [], threading.Event()

    class Fake:
        def __init__(self, device):
            self.device = device

        def start(self):
            opened.append(self.device)

        def stop(self):
            closed.append(self.device)
            if len(closed) == A.LISTEN_MOST:
                off.set()

        def read_block(self, n):
            return np.full((n, 2), 0.1, dtype=np.float32)

    ears = A.Listener(lambda _kind, device: Fake(device))
    ears.listen(A.MIC, [str(i) for i in range(9)])
    end = time.monotonic() + 5
    while len(ears.levels()) < A.LISTEN_MOST and time.monotonic() < end:
        time.sleep(0.005)
    assert opened == [str(i) for i in range(A.LISTEN_MOST)]
    assert ears.levels()["0"] == pytest.approx(-20, abs=0.1)
    ears.stop()
    assert off.wait(5) and sorted(closed) == opened and ears.levels() == {}


def test_adding_keeps_the_sheet_open_and_says_in_use(window):
    sheet = _sheet(window)
    try:
        assert sheet.count.text() == "2 Found" and sheet.done_button.text() == "Cancel"
        assert sheet.rows[MIC].chip.isVisible() and not sheet.rows[CARD].chip.isVisible()
        assert sheet.listener.asked[-1] == (A.MIC, ["default", CARD])  # the garden hears its own mic already
        window._last_levels = (time.monotonic(), {"mic": (-6.0, -12.0)})
        sheet._tick()
        assert sheet.rows[MIC].meter.level == pytest.approx(0.8) and sheet.rows[CARD].meter.level > 0.6
        sheet.rows[CARD].add.click()
        assert [c.settings["device"] for c in window.collection.sources] == [MIC, CARD]
        assert sheet.isVisible() and sheet.rows[CARD].chip.isVisible() and sheet.done_button.text() == "Done"
        sheet.show_page(A.FILE)
        assert sheet.listener.asked[-1] == (A.MIC, [])  # nothing is listened to off its page
        asked = []
        window._add_media = lambda **k: asked.append(k)
        sheet.choose.click()
        assert not sheet.isVisible()
        sheet.then()
        assert asked == [{"sound": True}]
    finally:
        sheet.done(0)


def test_app_sounds_wait_for_app_split(window, monkeypatch):
    from sprigcast.audio import split

    sheet = _sheet(window)
    try:
        sheet.show_page(A.APPS)
        assert not sheet.rows and sheet.split.isVisible()
        monkeypatch.setattr(split, "type_offered", lambda _c, key: key == "music")
        sheet.show_page(A.FILE)
        sheet.show_page(A.APPS)
        assert list(sheet.rows) == ["music"] and sheet.rows["music"].meter is None
    finally:
        sheet.done(0)


def test_the_right_click_menu_mutes_monitors_and_pins_without_closing(window):
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", window)
    window._fill_sound_menu(menu, "mic")
    top = menu.actions()[0].defaultWidget()
    top.mute.click()
    top.monitor.buttons["only"].click()
    settings = window.collection.source("mic").settings
    assert settings["muted"] is True and settings["monitor"] == "only"
    card = window.live_side.sound
    keep = next(a for a in menu.actions() if a.text() == "Keep Voice On Live")
    assert keep.defaultWidget().switch.isChecked()
    keep.trigger()
    assert "Voice" not in card.main_types() and not keep.defaultWidget().switch.isChecked()


def test_desktop_sound_cant_be_monitored(window):
    from sprigcast.app.menu_look import V1Menu

    window._add_audio("audio_output", "default")
    desk = window.collection.sources[-1]
    menu = V1Menu("", window)
    window._fill_sound_menu(menu, desk.id)
    pick = menu.actions()[0].defaultWidget().monitor
    assert not any(b.isEnabled() for b in pick.buttons.values()) and "speakers" in pick.buttons[True].toolTip()


def test_live_rows_open_the_same_menu(window):
    from PySide6.QtCore import QPoint

    asked = []
    card = window.live_side.sound
    card.on_menu = lambda sid, at: asked.append(sid)
    row = card._sound_row()
    row.sid = "mic"
    row.customContextMenuRequested.emit(QPoint(1, 1))
    assert asked == ["mic"]


def test_live_offers_only_what_you_touch_mid_show(window):
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", window)
    window._fill_sound_menu(menu, "mic", live=True)
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == ["", "Keep Voice On Live"]


def test_a_song_dropped_on_the_sheet_is_added(window):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    sheet = _sheet(window)
    try:
        sheet.show_page(A.FILE)
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile("/music/notes.txt"), QUrl.fromLocalFile("/music/Song.mp3")])
        event = QDropEvent(QPoint(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        asked = []
        window._add_media = lambda **k: asked.append(k)
        sheet.scroll.widget().dropEvent(event)
        assert not sheet.isVisible()
        sheet.then()
        assert asked == [{"sound": True, "path": "/music/Song.mp3"}]
    finally:
        sheet.done(0)


def test_kinds_sit_in_a_row_and_only_here_plays_in_the_open_bloom(window):
    from sprigcast.core.scene import Scene

    window.collection.scenes.append(Scene(id="g", name="Gaming", canvas="horizontal"))
    window.selected_scene_id = "g"
    sheet = _sheet(window)
    try:
        tops = {t.geometry().top() for t in sheet.tiles.values()}
        assert len(tops) == 1  # one row across the top, the list under it
        assert sheet.scroll.mapTo(sheet, sheet.scroll.rect().topLeft()).y() > sheet.tiles[A.MIC].mapTo(sheet, sheet.tiles[A.MIC].rect().bottomLeft()).y()
        assert sheet.plays.isVisible() and sheet.where.buttons[A.ONLY].text() == "Only Gaming"
        sheet.where.buttons[A.ONLY].click()
        sheet.rows[CARD].add.click()
        added = window.collection.sources[-1]
        assert added.settings["device"] == CARD and window.collection.sound_blooms(added) == ["g"]
        sheet.show_page(A.FILE)
        assert not sheet.plays.isVisible()  # a file's own settings pick its blooms
    finally:
        sheet.done(0)


def test_every_bloom_stays_the_base(window):
    sheet = _sheet(window)
    try:
        assert not sheet.plays.isVisible()  # one bloom: nothing to pick
        sheet.rows[CARD].add.click()
        assert "blooms" not in window.collection.sources[-1].settings
    finally:
        sheet.done(0)


def test_plays_in_starts_where_the_sound_strip_looks(window):
    """(Dew, build 18, D7; Petal) the Sound strip on This Bloom: a sound added from a bloom starts on Only that bloom;
    on All it starts on Every Bloom. The mic's note about meters is gone."""
    from sprigcast.core.scene import Scene

    window.collection.scenes.append(Scene(id="g", name="Gaming", canvas="horizontal"))
    window.selected_scene_id = "g"
    for showing, start in (("here", A.ONLY), ("all", A.EVERY)):
        window.sound_strips.showing = showing
        sheet = _sheet(window)
        try:
            assert sheet.where.value() == start and not sheet.note.isVisible()
        finally:
            sheet.done(0)
