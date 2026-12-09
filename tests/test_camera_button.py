"""Live's Virtual camera button and its gear pop-up (the same Shows setting as Settings → Output)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CameraButtonTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="cam", kind="color", name="Facecam"),
                 SourceConfig(id="mic", kind="audio_input", name="Mic")],
        scenes=[Scene(id="talk", name="Talking", canvas="horizontal"),
                Scene(id="tall", name="Tall", canvas="vertical")],
        active_scenes={"horizontal": "talk", "vertical": "tall"},
    )


def test_shows_picks_a_canvas_bloom_or_source_and_saves_the_shared_setting(app):
    from sprigcast.app.camera_popup import CameraPicker
    from sprigcast.app.output_page import camera_choice

    picker = CameraPicker(_collection())
    picker.show()
    labels = [picker.shows.itemText(i) for i in range(picker.shows.count())]
    assert labels == ["Live Output", "Horizontal", "Vertical", "A bloom", "A source"]
    assert picker.choice() == "auto" and not picker.which.isVisible()  # no second drop-down yet

    picker.shows.setCurrentIndex(picker.shows.findData("bloom"))
    assert picker.which.isVisible() and picker.which.count() == 2
    picker.which.setCurrentIndex(1)
    assert camera_choice() == "bloom:tall"

    picker.shows.setCurrentIndex(picker.shows.findData("source"))
    assert [picker.which.itemText(i) for i in range(picker.which.count())] == ["Facecam"]  # no sound sources
    assert camera_choice() == "source:cam"

    picker.shows.setCurrentIndex(picker.shows.findData("canvas:vertical"))
    assert camera_choice() == "canvas:vertical" and not picker.which.isVisible()


def test_picker_opens_on_the_choice_made_in_settings(app):
    from sprigcast.app.camera_popup import camera_popup
    from sprigcast.app.output_page import CAMERA_SHOWS, CameraTab

    QSettings().setValue(CAMERA_SHOWS, "bloom:tall")
    pop = camera_popup(_collection())
    assert pop.picker.shows.currentData() == "bloom" and pop.picker.which.currentData() == "tall"
    pop.picker.shows.setCurrentIndex(pop.picker.shows.findData("source"))
    tab = CameraTab(_collection())  # Settings → Output → Virtual camera agrees
    assert tab.shows.currentData() == "source:cam"


def test_button_shows_on_and_a_short_reason_when_it_cant_start(app):
    from sprigcast.app.live_stage import LiveSide

    clicks = []
    side = LiveSide(lambda: None, lambda: None, lambda: None, lambda _id: None,
                    on_camera=lambda: clicks.append("cam"), on_camera_settings=lambda: clicks.append("gear"))
    side.show()
    side.stage_bar.show()  # Clip and Virtual Cam sit under the canvases; Record in the header
    side.header_box.show()
    for button in (side.record, side.clip, side.camera, side.camera_settings):  # round, never squared off
        radius = int(button.styleSheet().split("border-radius: ")[1].split("px")[0])
        assert button.height() >= 2 * radius, (button.text(), button.height())
    side.camera.click()
    side.camera_settings.click()
    assert clicks == ["cam", "gear"]
    side.set_camera(True)
    assert side.camera.accessibleName() == "Virtual Cam" and side.camera.isChecked()
    assert not side.camera_note.isVisible()
    side.set_camera(False, "Windows refused the camera (0x80070005).")
    assert side.camera.accessibleName() == "Virtual Cam" and not side.camera.isChecked()
    assert side.camera_note.isVisible() and "refused" in side.camera_note.text()


def test_main_window_button_turns_the_camera_off_again_when_start_fails(app, tmp_path, monkeypatch):
    import keyring

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.output_page import camera_wanted
    from sprigcast.output import virtualcam

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    monkeypatch.setattr(virtualcam, "supported", lambda: (True, ""))
    monkeypatch.setattr(virtualcam, "installed", lambda: True)

    class Refused:
        error = "Windows refused the camera (0x80070005)."

        def __init__(self, *a, **k):
            pass

        def start(self):
            return False

    monkeypatch.setattr(virtualcam, "VirtualCamera", Refused)
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w._toggle_camera()
        assert w.camera is None and not camera_wanted()
        assert w.live_side.camera_note.text() == Refused.error
        from PySide6.QtWidgets import QMessageBox

        from sprigcast.app import message as msgbox

        monkeypatch.setattr(msgbox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
        monkeypatch.setattr(virtualcam, "installed", lambda: False)
        w._toggle_camera()
        assert "isn't set up" in w.live_side.camera_note.text()
    finally:
        w.close()


def test_turning_the_camera_on_sets_it_up_once_and_checks_windows_privacy(app, tmp_path, monkeypatch):
    """Guided setup: one Windows prompt the first time, then a plain answer when privacy blocks it."""
    import keyring
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.output import virtualcam

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    monkeypatch.setattr(virtualcam, "supported", lambda: (True, ""))
    done = {"set_up": 0}
    monkeypatch.setattr(virtualcam, "installed", lambda: done["set_up"] > 0)
    monkeypatch.setattr(virtualcam, "needs_update", lambda: False)
    monkeypatch.setattr(virtualcam, "set_up", lambda: done.__setitem__("set_up", done["set_up"] + 1) or True)
    asked = []
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(virtualcam, "privacy_block", lambda: "Desktop apps may not use the camera.")
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    offered = []
    w._offer_camera_privacy = offered.append
    try:
        error = w._guide_camera()
        assert done["set_up"] == 1 and "once" in asked[0]  # set up with one prompt
        assert offered == ["Desktop apps may not use the camera."] and "Turn on camera access" in error
        monkeypatch.setattr(virtualcam, "privacy_block", lambda: "")
        assert w._guide_camera() == "" and done["set_up"] == 1 and len(asked) == 1  # not asked again
    finally:
        w.close()


def test_an_older_camera_is_offered_its_update_once(app, monkeypatch, tmp_path):
    """Updates skip Setup's camera prompt (#987), and the camera turns itself on at start, so an older
    SprigCast Camera is offered its update from the app, with context. "Not now" is remembered for it."""
    import types

    from sprigcast.app import main_window as mw
    from sprigcast.output import virtualcam

    dll = tmp_path / "sprigcast_camera.dll"
    dll.write_bytes(b"new camera")
    monkeypatch.setattr(virtualcam, "bundled_dll", lambda *a: dll)
    old = {"v": True}
    monkeypatch.setattr(virtualcam, "needs_update", lambda: old["v"])
    ran, said, answer = [], [], {"pick": "Update"}
    monkeypatch.setattr(virtualcam, "set_up", lambda: ran.append(1) or True)

    class Card:
        def __init__(self, title, text, parent=None):
            self.text, self.buttons, self.clicked = text, {}, None

        def add_button(self, label, primary=False):
            self.buttons[label] = object()
            return self.buttons[label]

    shown = []
    monkeypatch.setattr(mw.msgbox, "MessageCard", Card)
    monkeypatch.setattr(mw, "modal", lambda box: shown.append(box) or setattr(box, "clicked",
                                                                              box.buttons[answer["pick"]]))
    me = types.SimpleNamespace(camera=object(), CAMERA_UPDATE_SKIPPED=mw.MainWindow.CAMERA_UPDATE_SKIPPED,
                               _say=said.append)
    offer = lambda: mw.MainWindow._offer_camera_update(me)  # noqa: E731

    offer()
    assert ran == [1] and "has an update" in shown[0].text and "permission" in shown[0].text
    answer["pick"] = "Not now"
    offer()
    assert ran == [1] and len(shown) == 2
    offer()
    assert len(shown) == 2  # "Not now" is remembered for this camera
    dll.write_bytes(b"a newer camera again")
    offer()
    assert len(shown) == 3  # a different camera is offered again
    old["v"] = False
    offer()
    assert len(shown) == 3  # current: nothing to offer
    me.camera = None
    old["v"] = True
    offer()
    assert len(shown) == 3  # camera off: no offer
