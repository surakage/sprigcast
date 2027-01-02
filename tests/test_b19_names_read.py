"""(Dew, build 18 PC) a screen reader found no name on a number box of the TikTok place and on controls of the Web Page
card: each box and button a person can reach says what it is."""

from __future__ import annotations

from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QWidget


def _nameless(root: QWidget) -> list[str]:
    found = []
    for w in root.findChildren(QWidget):
        if not isinstance(w, (QAbstractSpinBox, QLineEdit, QComboBox, QAbstractButton)) or not w.isVisible():
            continue
        if w.objectName() == "qt_spinbox_lineedit":  # a spin box's own inner box: the spin box is read
            continue
        face = QAccessible.queryAccessibleInterface(w)
        if face is not None and not face.text(QAccessible.Text.Name).strip():
            found.append(f"{type(w).__name__} in {type(w.parent()).__name__}")
    return found


def test_the_tiktok_place_and_the_web_page_card_name_everything(monkeypatch):
    import keyring

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app.place_dialog import PlaceDialog
    from sprigcast.app.web_page_dialog import WebPageDialog
    from sprigcast.core.scene import Canvas, Output, SceneCollection
    from sprigcast.core.source import source_class

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          outputs=[Output(id="o", type="stream", service="tiktok", canvas="vertical", key_ref="k")])
    place = PlaceDialog(col, "o")
    place.show()
    page = WebPageDialog("Web Page", dict(getattr(source_class("browser"), "defaults", None) or {}), None,
                         primary="Add", canvas=(1920, 1080))
    page.show()
    QApplication.processEvents()
    assert page.width_box.accessibleName() and page.height_box.accessibleName() and page.fps_box.accessibleName()
    try:
        assert _nameless(place) == [] and _nameless(page) == []
    finally:
        place.close()
        page.close()


def test_the_webcam_card_names_its_switches():
    """(Dew, build 18 PC) CameraDialog: "1 control has no name: Switch" (Mirror, in a plain row)."""
    QApplication.instance() or QApplication([])
    from sprigcast.app.camera_dialog import CameraDialog
    from sprigcast.sources.camera import CameraDevice

    devices = [CameraDevice(0, "Facecam MK.2", "cam"), CameraDevice(1, "Elgato HD60 X", "card")]
    for only in ("camera", "card", ""):
        card = CameraDialog(devices, {"name": "Facecam MK.2", "path": "cam"}, only=only)
        card.show()
        QApplication.processEvents()
        try:
            assert _nameless(card) == [], only
            assert card.mirror.accessibleName() == "Mirror"
        finally:
            card.close()
