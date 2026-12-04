"""A leaf's pop-up shows its picture live, from the pop-up's unsaved choices (user 2026-11-28)."""

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig


def _app():
    return QApplication.instance() or QApplication([])


class FakeEngine:
    def __init__(self, native=False):
        self._native = object() if native else None
        self.views, self.taps, self.grabs = {}, {}, []

    def grab_source(self, sid, back, raw, limit, filters=None, room=1.0):
        self.grabs.append((sid, raw, filters))
        back(None)

    def set_view(self, name, canvas_id=None, kind="bloom", ref=None):
        if canvas_id is None:
            self.views.pop(name, None)
        else:
            self.views[name] = (canvas_id, kind, ref)

    def set_view_effects(self, effects):
        pass

    def add_frame_tap(self, key, cb, nv12_size=None):
        self.taps[key] = cb

    def remove_frame_tap(self, key, cb):
        self.taps.pop(key, None)


class FakeWindow:
    """What DraftGrab uses of the main window."""

    def __init__(self, sources=(), native=False):
        self.collection = SceneCollection(canvases=[Canvas(id="horizontal", name="Horizontal", width=1920,
                                                           height=1080)], sources=list(sources))
        self.engine = FakeEngine(native)
        self.streaming = self.recording = None
        self._draft_leaf = None
        self.sent = []  # the gardens the engine was handed

    def _send_whole(self):
        from sprigcast.app.source_preview import with_draft

        self.sent.append(with_draft(self.collection.snapshot(), self._draft_leaf))


def _settings_sent(window, source_id):
    return next((s.settings for s in window.sent[-1].sources if s.id == source_id), None)


def test_a_new_leafs_choices_reach_the_engine_as_a_draft_and_never_the_garden():
    from sprigcast.app.source_preview import DRAFT_ID, WAKE_VIEW, DraftGrab

    window = FakeWindow()
    grab = DraftGrab(window, "window_capture")
    grab.show({"title": "Notes", "process": "notes.exe"})
    assert _settings_sent(window, DRAFT_ID) == {"title": "Notes", "process": "notes.exe"}
    assert window.collection.sources == []  # the garden itself, and what is saved, never has it
    assert window.engine.views[WAKE_VIEW] == ("horizontal", "source", DRAFT_ID)  # awake though in no bloom
    grab.show({"title": "Notes", "process": "notes.exe"})
    assert len(window.sent) == 1  # the same choices: nothing sent again
    grab.show({"title": "Game", "process": "game.exe"})
    assert _settings_sent(window, DRAFT_ID)["title"] == "Game"
    got = []
    grab("anything", got.append, False, 480)
    assert window.engine.grabs == [(DRAFT_ID, False, [])] and got == [None]
    grab.stop()
    assert _settings_sent(window, DRAFT_ID) is None and window.engine.views == {} and window._draft_leaf is None


def test_the_native_engines_small_views_show_the_draft():
    from sprigcast.app.source_preview import DRAFT_ID, DraftGrab

    window = FakeWindow(native=True)
    grab = DraftGrab(window, "display_capture")
    grab.show({"monitor": 2})
    grab("anything", lambda picture: None, False, 480)
    assert window.engine.views["filters-after"] == ("horizontal", "draft", (DRAFT_ID, 480, 1.0))
    assert window.engine.grabs == []
    grab.stop()
    assert window.engine.views == {} and window.engine.taps == {}


def test_a_camera_being_edited_takes_the_choices_itself_unless_on_air():
    from sprigcast.app.source_preview import DRAFT_ID, DraftGrab

    cam = SourceConfig(id="cam", kind="camera", name="Cam", settings={"name": "Facecam", "path": "p1", "width": 1280})
    window = FakeWindow([cam])
    grab = DraftGrab(window, "camera", "cam")
    grab.show({"name": "Facecam", "path": "p1", "width": 1920})
    assert _settings_sent(window, "cam")["width"] == 1920 and _settings_sent(window, DRAFT_ID) is None
    assert window.collection.source("cam").settings["width"] == 1280  # saved only by Save
    assert grab.target == "cam"
    grab.stop()
    assert _settings_sent(window, "cam")["width"] == 1280  # Cancel: the saved ones again

    window = FakeWindow([cam])
    window.streaming = object()  # live: the picture on air is left alone
    grab = DraftGrab(window, "camera", "cam")
    grab.show({"name": "Facecam", "path": "p1", "width": 1920})
    assert _settings_sent(window, "cam")["width"] == 1280 and grab.target == "cam"


def test_a_camera_another_leaf_has_open_shows_that_leafs_picture():
    from sprigcast.app.source_preview import DRAFT_ID, DraftGrab

    cam = SourceConfig(id="cam", kind="camera", name="Cam", settings={"name": "Facecam", "path": "p1"})
    window = FakeWindow([cam])
    grab = DraftGrab(window, "camera")  # adding a camera
    grab.show({"name": "Facecam", "path": "p1"})
    assert grab.target == "cam" and _settings_sent(window, DRAFT_ID) is None  # never opened twice
    grab.show({"name": "Other", "path": "p2"})
    assert grab.target == DRAFT_ID and _settings_sent(window, DRAFT_ID)["path"] == "p2"


def test_the_pop_ups_get_a_preview_card_that_follows_their_choices():
    app = _app()
    from sprigcast.app.camera_dialog import CameraDialog
    from sprigcast.app.capture_dialog import DisplayCaptureDialog, WindowCaptureDialog
    from sprigcast.app.game_dialog import GameCaptureDialog
    from sprigcast.sources.camera import CameraDevice

    class Grab:
        every_ms = 100

        def __init__(self):
            self.shown = []

        def show(self, settings):
            self.shown.append(dict(settings))

        def __call__(self, source_id, back, raw, limit, **more):
            back(None)

        def stop(self):
            pass

    windows = [SimpleNamespace(title="Notes", process="notes.exe", path="", app="Notes", pid=1),
               SimpleNamespace(title="Zed", process="zed.exe", path="", app="Zed", pid=2)]
    monitors = [SimpleNamespace(index=1, label="Monitor 1", width=1920, height=1080),
                SimpleNamespace(index=2, label="Monitor 2", width=1280, height=720)]
    made = [
        (lambda g: WindowCaptureDialog({"title": "Notes", "process": "notes.exe"}, windows, False, grab=g), "title"),
        (lambda g: DisplayCaptureDialog({"monitor": 1}, monitors, grab=g), "monitor"),
        (lambda g: GameCaptureDialog({"mode": "any"}, windows, False, grab=g), "mode"),
        (lambda g: CameraDialog([CameraDevice(index=0, name="Facecam", path="p1")], {}, grab=g), "path"),
    ]
    for make, key in made:
        grab = Grab()
        dialog = make(grab)
        dialog.show()
        for _ in range(5):
            app.processEvents()
        assert dialog.preview.accessibleName() == "Preview"
        assert dialog.body.itemAt(1).widget() is not None or dialog.body.itemAt(1).layout() is not None
        assert grab.shown and key in grab.shown[-1], type(dialog).__name__
        dialog.close()
    plain = WindowCaptureDialog({"title": "Notes", "process": "notes.exe"}, windows, False)
    assert not hasattr(plain, "preview")  # no engine: no empty card

    grab = Grab()
    dialog = WindowCaptureDialog({"title": "Notes", "process": "notes.exe"}, windows, False, grab=grab)
    dialog.show()
    app.processEvents()
    dialog.window.setCurrentIndex(1)
    dialog.preview_timer.timeout.emit()
    assert grab.shown[-1]["title"] == "Zed"  # picked another window: the preview follows before Save
    dialog.close()


def test_the_camera_pop_up_stands_in_two_columns_when_the_screen_has_room(monkeypatch):
    """(mockup 47) Picture and Device Mode left, Preview and Options right; one column on a narrow screen."""
    app = _app()
    from sprigcast.app import camera_dialog
    from sprigcast.app.camera_dialog import CameraDialog
    from sprigcast.sources.camera import CameraDevice

    class Grab:
        every_ms = 100

        def show(self, settings):
            pass

        def __call__(self, *args, **more):
            args[1](None)

        def stop(self):
            pass

    def height(roomy):
        monkeypatch.setattr(camera_dialog, "_roomy", lambda parent: roomy)
        dialog = CameraDialog([CameraDevice(index=0, name="Facecam", path="p1")], {}, grab=Grab())
        dialog.show()
        for _ in range(5):
            app.processEvents()
        size = dialog._card.width(), dialog._card.sizeHint().height()
        dialog.close()
        return size

    stacked, beside = height(False), height(True)
    assert beside[0] > stacked[0] and beside[1] < stacked[1] - 150


def test_the_pop_up_never_previews_a_camera_another_app_makes_a_virtual_camera_from():
    """Row 213 (build 35): previewing the Facecam itself took it from Camera Hub, which came back without its blur."""
    from sprigcast.app.source_preview import behind_a_virtual_camera
    from sprigcast.core.scene import SceneCollection, SourceConfig

    c = SceneCollection(canvases=[], sources=[SourceConfig(id="camera-2", kind="camera", name="Cam",
                                              settings={"name": "EƖgato Virtual Camera"})])
    assert behind_a_virtual_camera(c, {"name": "Elgato Facecam MK.2"}) == "EƖgato Virtual Camera"
    assert behind_a_virtual_camera(c, {"name": "EƖgato Virtual Camera"}) is None
    assert behind_a_virtual_camera(c, {"name": "Logitech C920"}) is None
    assert behind_a_virtual_camera(SceneCollection(canvases=[]), {"name": "Elgato Facecam MK.2"}) is None


def test_a_screen_a_leaf_already_captures_is_shown_from_that_leaf():
    """No second capture of the same screen or window: on the Mac each pop-up started a screen helper (10 in one
    run, build 36) and on Wayland a second capture asks the share question again (Dew row 185)."""
    from sprigcast.app.source_preview import DRAFT_ID, DraftGrab

    screen = SourceConfig(id="screen", kind="display_capture", name="Screen", settings={"monitor": 1, "cursor": True})
    window = FakeWindow([screen])
    grab = DraftGrab(window, "display_capture", "screen")  # editing it
    grab.show({"monitor": 1, "cursor": True})
    assert grab.target == "screen" and _settings_sent(window, DRAFT_ID) is None
    grab.show({"monitor": 2, "cursor": True})  # another screen picked: that one is previewed on its own
    assert grab.target == DRAFT_ID and _settings_sent(window, DRAFT_ID)["monitor"] == 2
    grab.stop()

    grab = DraftGrab(window, "display_capture")  # adding one more of the screen already captured
    grab.show({"monitor": 1, "cursor": True})
    assert grab.target == "screen" and _settings_sent(window, DRAFT_ID) is None
