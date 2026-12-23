"""(Petal's Build pop-ups s16, user OK 2026-12-22) Right-click Record: record now or the screen, the last recording."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_newest_video_skips_screenshots_and_clips(tmp_path):
    from sprigcast.app.record_menu import newest_video

    assert newest_video(tmp_path) is None
    (tmp_path / "old.mkv").write_bytes(b"x")
    day = tmp_path / "2026-12-22"
    day.mkdir()
    (day / "new.mp4").write_bytes(b"x")
    os.utime(tmp_path / "old.mkv", (time.time() - 100, time.time() - 100))
    (tmp_path / "Clips").mkdir()
    (tmp_path / "Clips" / "newest.mp4").write_bytes(b"x")
    assert newest_video(tmp_path) == day / "new.mp4"


def test_when_text_says_today_and_yesterday():
    from sprigcast.app.record_menu import when_text

    now = time.time()
    assert when_text(now, now).startswith("Today ")
    assert when_text(now - 86400, now).startswith("Yesterday ")


def test_the_menu_shows_the_last_recording(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import record_menu
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    w = MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")
    try:
        rec = tmp_path / "rec"
        rec.mkdir()
        (rec / "a.mkv").write_bytes(b"not really a video")
        monkeypatch.setattr(w, "_recordings_folder", lambda: rec)
        menu = V1Menu("", w)
        parts = record_menu.fill(w, menu)
        assert parts["now"].text() == "Record Now" and "replay" not in parts  # clips aren't ready
        assert not parts["play"].isEnabled()
        for _ in range(100):
            app.processEvents()
            if "path" in parts:
                break
            time.sleep(0.02)
        assert parts["path"] == rec / "a.mkv"
        assert parts["play"].isEnabled() and parts["repot"].isEnabled()
        assert parts["card"].detail.text().endswith("MKV")
        # (Settings 0.8) another, older file: Trim and Export… or Repot as MP4…; the ⌄ beside Record opens it all
        assert [a.text() for a in parts["other"].actions()] == ["Trim and Export…", "Repot as MP4…"]
        assert parts["other_repot"].isEnabled()  # (greyed only while recording)
        assert w.live_side.record_more.toolTip()  # the ⌄ beside Record, its name said on hover
    finally:
        w.close()


def test_the_last_recording_words_are_never_cut(tmp_path, monkeypatch):
    """Dew 0.7-3 at 132% scaling: the menu took its width from "Looking…", so "Press Record and it shows here"
    came later and was cut to "Press Record and it sh"."""
    import keyring
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import record_menu
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    w = MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")
    try:
        empty = tmp_path / "rec"
        empty.mkdir()
        monkeypatch.setattr(w, "_recordings_folder", lambda: empty)
        menu = V1Menu("", w)
        parts = record_menu.fill(w, menu)
        menu.popup(w.mapToGlobal(w.rect().topRight()))
        for _ in range(100):
            app.processEvents()
            if "path" in parts:
                break
            time.sleep(0.02)
        app.processEvents()
        card = parts["card"]
        assert card.detail.text() == "Press Record and it shows here"
        for label in (card.when, card.detail):
            assert label.width() >= label.fontMetrics().horizontalAdvance(label.text()), label.text()
        menu.close()
    finally:
        w.close()
        w.deleteLater()
