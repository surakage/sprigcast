import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sprigcast.app.hotkeys import Hotkeys, actions, to_pynput  # noqa: E402
from sprigcast.core.scene import Canvas, Scene, SceneCollection  # noqa: E402


@pytest.mark.parametrize(
    "qt, expected",
    [
        ("Ctrl+Alt+1", "<ctrl>+<alt>+1"),
        ("Ctrl+Shift+F5", "<ctrl>+<shift>+<f5>"),
        ("Alt+PgUp", "<alt>+<page_up>"),
        ("Ctrl+R", "<ctrl>+r"),
        ("F13", "<f13>"),
        ("Ctrl+Alt", None),  # modifiers alone
        ("", None),
        ("Ctrl+Volume Up", None),
    ],
)
def test_qt_combos_become_pynput_combos(qt, expected):
    assert to_pynput(qt) == expected


def test_actions_list_every_scene_and_the_toggles():
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=16, height=9), Canvas(id="vertical", width=9, height=16)],
        scenes=[Scene(id="a", name="Live", canvas="horizontal"), Scene(id="b", name="Live V", canvas="vertical")],
    )
    ids = [a for a, _ in actions(col)]
    assert ids == ["toggle_stream", "toggle_record", "pause_record", "chapter_mark", "save_replay", "toggle_clips",
                   "screenshot", "scene:a", "scene:b", "mute_all", "toggle_mode", "away_toggle"]


def test_a_vertical_twin_is_named_once():
    """Dew row 159: the list read "Be right back (vertical) (vertical)"."""
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=16, height=9), Canvas(id="vertical", width=9, height=16)],
        scenes=[Scene(id="a", name="Be right back", canvas="horizontal"),
                Scene(id="b", name="Be right back (vertical)", canvas="vertical")],
    )
    labels = dict(actions(col))
    assert labels["scene:a"] == "Be right back (horizontal)" and labels["scene:b"] == "Be right back (vertical)"


def test_falls_back_to_window_shortcuts_without_a_global_hook(monkeypatch):
    import sys

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setitem(sys.modules, "pynput", None)  # import fails, as on a machine without pynput
    window = QWidget()
    hk = Hotkeys(window)
    fired = []
    hk.triggered.connect(fired.append)
    hk.apply({"toggle_record": "Ctrl+Alt+R", "scene:a": ""})
    assert hk.mode == "window" and len(hk._shortcuts) == 1
    hk._shortcuts[0].activated.emit()
    assert fired == ["toggle_record"]
    hk.stop()
    assert hk.mode == "off" and not hk._shortcuts


def test_global_hook_gets_pynput_combos(monkeypatch):
    import sys
    import types

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(sys, "platform", "win32")  # pynput is Windows' (Mac and Linux: test_hotkeys_mac_linux)
    started = {}

    class FakeGlobalHotKeys:
        def __init__(self, mapping):
            started["mapping"] = mapping

        def start(self):
            started["running"] = True

        def stop(self):
            started["running"] = False

    keyboard = types.SimpleNamespace(GlobalHotKeys=FakeGlobalHotKeys)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))
    hk = Hotkeys(QWidget())
    fired = []
    hk.triggered.connect(fired.append)
    hk.apply({"toggle_stream": "Ctrl+Alt+L"})
    assert hk.mode == "global" and started["running"]
    started["mapping"]["<ctrl>+<alt>+l"]()
    assert fired == ["toggle_stream"]
    hk.stop()
    assert started["running"] is False


def test_new_hotkeys_mute_and_switch_mode(tmp_path, monkeypatch, caplog):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.hotkeys import MUTE_ALL, SOUND_PREFIX, TOGGLE_MODE
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SourceConfig

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("HotkeyActions")
    QSettings().clear()
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=16, height=9)],
        scenes=[Scene(id="a", name="Live", canvas="horizontal")],
        sources=[SourceConfig(id="m", kind="audio_input", name="Mic", settings={"device": "default"}),
                 SourceConfig(id="d", kind="audio_output", name="Desk", settings={"device": "default", "muted": True})],
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        muted = lambda: [bool(c.settings.get("muted")) for c in col.sources]  # noqa: E731
        w._on_hotkey(f"{SOUND_PREFIX}m:toggle")
        assert muted() == [True, True]
        w._on_hotkey(MUTE_ALL)  # everything muted: unmute all
        assert muted() == [False, False]
        w._on_hotkey(MUTE_ALL)
        assert muted() == [True, True]
        w._on_hotkey(f"{SOUND_PREFIX}d:unmute")
        assert muted() == [True, False]
        start = w.mode
        w._on_hotkey(TOGGLE_MODE)
        assert w.mode != start
        w._on_hotkey("toggle_studio")  # a key saved before Studio mode was removed does nothing
        w._on_hotkey("studio_go")
        # Row 199 (user 2026-12-02): each press is logged, where it came from, and when it did nothing
        import logging

        with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
            w._on_hotkey(f"{SOUND_PREFIX}m:toggle", "global")
            w._on_hotkey("scene:gone", "window")
            w._on_hotkey(TOGGLE_MODE, "an app")
        text = caplog.text
        assert f"hotkey: {SOUND_PREFIX}m:toggle pressed (global, SprigCast " in text
        assert "hotkey: scene:gone did nothing" in text
        assert f"hotkey: {TOGGLE_MODE} run by an app" in text
        assert w._via is None
    finally:
        w.close()
        QSettings().clear()


def test_browser_and_video_sounds_get_sound_keys():
    """Dew 2026-12-08: a Watch Party Browser's VOD-safe key wasn't listed, so Save in Hotkeys dropped it."""
    from sprigcast.core.scene import SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=16, height=9)], scenes=[],
                          sources=[SourceConfig(id="watch", name="Watch Party", kind="browser"),
                                   SourceConfig(id="quiet", name="Quiet Page", kind="browser", settings={"mute": True}),
                                   SourceConfig(id="clip", name="Intro", kind="media"),
                                   SourceConfig(id="cam", name="Camera", kind="camera")])
    ids = [a for a, _ in actions(col)]
    assert "sound:watch:vod" in ids and "sound:watch:toggle" in ids and "sound:clip:vod" in ids
    assert not any(a.startswith(("sound:quiet:", "sound:cam:")) for a in ids)


def test_global_hook_hears_pressed_for_you_keys():
    """pynput 1.8 skips injected presses: a Stream Deck Hotkey button never reached SprigCast (Dew 2026-12-08)."""
    import types

    from sprigcast.app.hotkeys import _AnyKeys

    class Combo:
        def __init__(self):
            self.seen = []

        def press(self, key):
            self.seen.append(("press", key))

        def release(self, key):
            self.seen.append(("release", key))

    class Base:
        def __init__(self, mapping):
            self._hotkeys = [Combo()]

        def canonical(self, key):
            return key

    any_keys = _AnyKeys(types.SimpleNamespace(GlobalHotKeys=Base))({})
    any_keys._on_press("a", True)
    any_keys._on_release("a", True)
    any_keys._on_press("b")  # pynput 1.7 sends no injected flag
    assert any_keys._hotkeys[0].seen == [("press", "a"), ("release", "a"), ("press", "b")]


def test_a_garden_switch_hands_new_keys_to_the_running_hook(monkeypatch):
    """A new pynput listener works out the keyboard layout on the window's thread: 725 ms of a garden switch (PC, 0.6
    build 5). The running one takes the new keys instead."""
    import sys
    import types

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(sys, "platform", "win32")
    made = []

    class FakeHotKey:
        def __init__(self, keys, call):
            self.keys, self.call = keys, call

        @staticmethod
        def parse(text):
            return text

    class FakeGlobalHotKeys:
        def __init__(self, mapping):
            made.append(self)
            self._hotkeys = [FakeHotKey(k, v) for k, v in mapping.items()]

        def start(self):
            pass

        def is_alive(self):
            return True

        def stop(self):
            pass

    keyboard = types.SimpleNamespace(GlobalHotKeys=FakeGlobalHotKeys, HotKey=FakeHotKey)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))
    hk = Hotkeys(QWidget())
    fired = []
    hk.triggered.connect(fired.append)
    hk.apply({"toggle_stream": "Ctrl+Alt+L"})
    hk.apply({"toggle_record": "Ctrl+Alt+R"})  # the next garden's keys
    assert len(made) == 1 and hk.mode == "global"
    assert [h.keys for h in made[0]._hotkeys] == ["<ctrl>+<alt>+r"]
    made[0]._hotkeys[0].call()
    assert fired == ["toggle_record"]
    hk.apply({})  # a garden with no keys: the hook stays, listening for nothing (Dew, build 13: a new one on the
    assert hk._listener is made[0] and made[0]._hotkeys == [] and hk.mode == "off"  # window's thread held 0.8 s)
    hk.apply({"toggle_stream": "Ctrl+Alt+L"})  # back to a garden with keys: the same hook takes them
    assert len(made) == 1 and hk.mode == "global" and [h.keys for h in made[0]._hotkeys] == ["<ctrl>+<alt>+l"]
    hk.stop()  # (closing SprigCast still stops it)
    assert hk._listener is None


def test_a_first_garden_with_no_keys_makes_the_listener_off_the_window_thread(monkeypatch):
    """Dew, build 14: restarted in Test Garden (no hotkeys), the first switch to Main held 822 ms making it."""
    import sys
    import threading
    import types

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(sys, "platform", "win32")
    made, gate = [], threading.Event()

    class FakeHotKey:
        def __init__(self, keys, call):
            self.keys, self.call = keys, call

        @staticmethod
        def parse(text):
            return text

    class FakeGlobalHotKeys:
        def __init__(self, mapping):
            gate.wait(5)
            made.append((self, threading.current_thread() is threading.main_thread()))
            self._hotkeys = [FakeHotKey(k, v) for k, v in mapping.items()]
            self.stopped = False

        def start(self):
            pass

        def is_alive(self):
            return not self.stopped

        def stop(self):
            self.stopped = True

    keyboard = types.SimpleNamespace(GlobalHotKeys=FakeGlobalHotKeys, HotKey=FakeHotKey)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))
    hk = Hotkeys(QWidget())
    hk.apply({})
    making = hk._making
    hk.apply({"toggle_stream": "Ctrl+Alt+L"})  # Main's keys come while it's still being made: they wait for it
    assert made == []
    gate.set()
    making.join(5)
    assert len(made) == 1 and made[0][1] is False  # made on its own thread
    assert hk._listener is made[0][0] and [h.keys for h in made[0][0]._hotkeys] == ["<ctrl>+<alt>+l"]
    assert hk.mode == "global"
    hk.apply({"toggle_record": "Ctrl+Alt+R"})
    assert len(made) == 1 and [h.keys for h in made[0][0]._hotkeys] == ["<ctrl>+<alt>+r"]
    hk.stop()
    assert made[0][0].stopped and hk._listener is None


def test_closing_while_the_listener_is_being_made_leaves_none_running(monkeypatch):
    import sys
    import threading
    import types

    app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(sys, "platform", "win32")
    gate, made = threading.Event(), []

    class FakeGlobalHotKeys:
        def __init__(self, mapping):
            gate.wait(5)
            self.stopped = False
            made.append(self)

        def start(self):
            pass

        def stop(self):
            self.stopped = True

    keyboard = types.SimpleNamespace(GlobalHotKeys=FakeGlobalHotKeys)
    monkeypatch.setitem(sys.modules, "pynput", types.SimpleNamespace(keyboard=keyboard))
    hk = Hotkeys(QWidget())
    hk.apply({})
    making = hk._making
    hk.stop()
    gate.set()
    making.join(5)
    assert made[0].stopped and hk._listener is None


def test_a_combo_set_for_two_keys_is_named_in_the_log_once(caplog):
    """(Dew, build 16) one combo on two keys: the listener fires only the last, and nothing said so."""
    import logging

    from sprigcast.app import hotkeys as hk

    assert hk.clashes({"a": "F7", "b": "F7", "c": "F8", "d": ""}) == {"F7": ["a", "b"]}
    caplog.set_level(logging.INFO)
    keys = hk.Hotkeys(QWidget())
    both = {"plugin:freeze:sprig:sv": "F7", "plugin:freeze:sprig:s1": "F7"}
    bindings = {combo: action for action, combo in both.items()}
    keys._log_clashes(both, bindings)
    keys._log_clashes(both, bindings)
    assert caplog.text.count("F7 is set for 2 keys; only plugin:freeze:sprig:s1 fires, not plugin:freeze:sprig:sv") == 1
