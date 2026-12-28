"""A "Tool" store plugin (no leaf, user 12-27 Critter Faces): its settings on its Tools > Plugins page, and the
camera_keys row that lists the garden's camera leaves by name and keeps their ids."""
import sys
import types

from PySide6.QtWidgets import QComboBox

from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig


class _Tool:
    kind = "faces_tool"
    defaults = {"camera": "", "strength": 50}
    camera_keys = {"camera"}
    camera_blank = "Any Camera"
    page_buttons = (("Filter Gallery", "open_gallery"),)
    saved: dict = {}
    opened = []

    @classmethod
    def load_settings(cls):
        return dict(cls.saved)

    @classmethod
    def save_settings(cls, values):
        cls.saved = dict(values)

    @classmethod
    def open_gallery(cls, window):
        cls.opened.append(window)


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _garden():
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                           sources=[SourceConfig(id="cam1", kind="camera", name="Facecam"),
                                    SourceConfig(id="txt", kind="text", name="Title"),
                                    SourceConfig(id="cam2", kind="camera", name="Elgato HD60 X")])


def test_camera_row_lists_camera_leaves_and_keeps_a_missing_id():
    _app()
    from sprigcast.app.settings_dialog import SettingsDialog

    dialog = SettingsDialog("Faces", _Tool.defaults, {**_Tool.defaults, "camera": "cam2"}, None, cls=_Tool,
                            collection=_garden())
    box = dialog.fields["camera"]
    assert isinstance(box, QComboBox)
    assert [box.itemText(i) for i in range(box.count())] == ["Any Camera", "Facecam", "Elgato HD60 X"]
    assert dialog.values()["camera"] == "cam2"
    gone = SettingsDialog("Faces", _Tool.defaults, {**_Tool.defaults, "camera": "old"}, None, cls=_Tool,
                          collection=_garden())
    assert gone.values()["camera"] == "old"


def test_tool_plugin_page_has_settings_and_its_buttons(monkeypatch):
    _app()
    from sprigcast.app import plugins_window

    module = types.ModuleType("sprigcast_plugin_faces_tool")
    module.TOOL = _Tool
    monkeypatch.setitem(sys.modules, "sprigcast_plugin_faces_tool", module)
    assert plugins_window.tool_class("faces_tool") is _Tool
    assert plugins_window.tool_class("nothing_here") is None
    window = types.SimpleNamespace(collection=_garden())
    closed = []
    host = types.SimpleNamespace(window_=window, changed_any=False, _after=[], accept=lambda: closed.append(True))
    host._run_after = lambda fn: plugins_window.PluginsWindow._run_after(host, fn)
    host._run_page_button = lambda tool, method: plugins_window.PluginsWindow._run_page_button(host, tool, method)
    card = plugins_window.PluginsWindow._tool_card(host, types.SimpleNamespace(name="Faces"), _Tool)
    from PySide6.QtWidgets import QPushButton

    words = [b.text() for b in card.findChildren(QPushButton)]
    assert words == ["Settings", "Filter Gallery"]
    card.findChildren(QPushButton)[1].click()
    assert closed and not _Tool.opened  # Plugins closes first...
    host._after[0]()
    assert _Tool.opened == [window]  # ...then the tool's own window opens
