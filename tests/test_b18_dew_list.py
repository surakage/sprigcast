"""(Dew, build 17 on the PC, 2027-01-01) build 18 list: Enter in Hotkeys' search, a plugin added from Tools > Plugins,
Undo packing during a switch, number boxes named for screen readers."""

from __future__ import annotations

import logging
import time

from tests.test_plugins_window import _app, _cards, _wait, _window


def test_enter_in_a_search_box_never_presses_save():
    _app()
    from PySide6.QtWidgets import QLineEdit

    from sprigcast.app.card import takes_enter

    search = QLineEdit()
    search.setClearButtonEnabled(True)  # every search box has one
    assert takes_enter(search)
    named = QLineEdit()
    named.setObjectName("settingsSearch")
    assert takes_enter(named)
    plain = QLineEdit()  # a plain box still lets Enter press the main button
    assert not takes_enter(plain)


def test_hotkeys_search_runs_at_once_on_enter():
    _app()
    from sprigcast.app import hotkeys_dialog
    from sprigcast.app.card import takes_enter

    page = next(c for c in vars(hotkeys_dialog).values() if isinstance(c, type) and hasattr(c, "_search_now"))
    ran = []

    class Stand:
        _typed = type("T", (), {"isActive": lambda self: True, "stop": lambda self: ran.append("stop")})()
        _filter = lambda self: ran.append("filter")  # noqa: E731

    page._search_now(Stand())
    assert ran == ["stop", "filter"]  # Enter: the waiting search at once
    assert takes_enter.__doc__ and "search box" in takes_enter.__doc__


def test_adding_a_plugin_makes_only_its_own_card_again(tmp_path, caplog):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    win = _window(tmp_path, ids=("fan_crown",))
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: _cards(w))
    others = [c for c in w._cards if not c.property("plugin")]
    plugin = w._plugin("fan_crown")
    old = _cards(w)[0]
    caplog.set_level(logging.INFO)
    w._refresh_card(plugin)
    assert _cards(w)[0] is not old and _cards(w)[0].property("plugin") == "fan_crown"
    assert [c for c in w._cards if not c.property("plugin")] == others  # the rest kept as they were
    assert "card made again after it was added" in caplog.text
    w.done(0)


def test_undo_steps_are_packed_on_a_worker_and_put_back_on_the_windows_thread():
    app = _app()
    from sprigcast.app.main_window import MainWindow

    class Fake:
        _packed = staticmethod(MainWindow._packed)
        _keep_step = MainWindow._keep_step

    steps: list = ["older"]
    text = '{"garden": "' + "x" * 50000 + '"}'
    window = Fake()  # (kept: the window keeps what brings the packed step back)
    window._keep_step(steps, text)
    del steps[:-1]  # a trim on the window's thread while it is packed (Dew's review) keeps the right step
    end = time.time() + 5
    while isinstance(steps[0], str) and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert steps == [steps[0]] and isinstance(steps[0], bytes) and MainWindow._unpacked(steps[0]) == text
    assert MainWindow._unpacked(text) == text  # a step not packed yet reads back the same


def test_plugin_number_boxes_have_names(tmp_path):
    _app()
    from PySide6.QtWidgets import QAbstractSpinBox

    from sprigcast.app.settings_dialog import SettingsDialog
    from tests.test_settings_breathe import _open

    from sprigcast.plugins import load_plugins

    win = _window(tmp_path, ids=["acorn_toss"])
    load_plugins(tmp_path)
    dialog, _defaults = _open(win, "acorn_toss")
    dialog.name_fields()
    boxes = [f for f in dialog.fields.values() if isinstance(f, QAbstractSpinBox)]
    assert boxes and all(b.accessibleName() for b in boxes)
    assert isinstance(dialog, SettingsDialog)
    dialog.deleteLater()
