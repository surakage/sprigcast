"""A bloom's little picture is only ever its own: after quick switches a tile showed another bloom's (Lichen,
0.6 test build 2: "Simple" showed "Starting Soon")."""

from PySide6.QtGui import QColor, QImage

from tests.test_live_layout import _window, app  # noqa: F401


def test_a_switch_away_and_back_between_looks_keeps_the_old_frame_out(app, tmp_path, monkeypatch):  # noqa: F811
    from sprigcast.app import main_window

    clock = [1000.0]
    monkeypatch.setattr(main_window.time, "monotonic", lambda: clock[0])  # the one time module: preview's too
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("live")
        canvas = "horizontal"
        preview = w.previews[canvas]
        first, second = [s for s in w.collection.scenes if s.canvas == canvas][:2]
        w.collection.active_scenes[canvas] = first.id
        w._refresh_previews()
        red = QImage(64, 36, QImage.Format.Format_RGBA8888)
        red.fill(QColor("#ff0000"))
        preview._image = red  # the first bloom's frame
        clock[0] += 5
        w._grab_thumbs()
        assert w.live_panel.thumbs[first.id].pixelColor(1, 1).name() == "#ff0000"
        blue = QImage(64, 36, QImage.Format.Format_RGBA8888)
        blue.fill(QColor("#0000ff"))

        def show(scene, frame):
            w.collection.active_scenes[canvas] = scene.id
            w._refresh_previews()
            preview._image = frame  # (the engine's next frames, in the test at once)

        # to the second bloom, kept; back to the first; then the second again just before the next look, while the
        # first's frame is still up: that frame isn't kept for the second
        show(second, blue)
        clock[0] += 3.1
        w._grab_thumbs()
        assert w.live_panel.thumbs[second.id].pixelColor(1, 1).name() == "#0000ff"
        show(first, red)
        clock[0] += 2.5
        w.collection.active_scenes[canvas] = second.id
        w._refresh_previews()
        clock[0] += 0.6
        w._grab_thumbs()
        assert w.live_panel.thumbs[second.id].pixelColor(1, 1).name() == "#0000ff"
        preview._image = blue
        clock[0] += 3.1
        w._grab_thumbs()
        assert w.live_panel.thumbs[second.id].pixelColor(1, 1).name() == "#0000ff"
    finally:
        w.close()
