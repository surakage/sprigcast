"""No window may keep memory each time it is opened. The user, 2027-01-02: "track anything new that is added and make
sure it is not causing the memory spike ... so that newer updates dont keep bringing it back".

Every window in tools/sizecheck.py's list, and every sprig's and plugin's settings, is opened and closed again and
again. A closed one may leave next to nothing: Ready-Made Commands, Replies and Add a Sap each kept 4 to 6 MB every time
(opened with .exec(), not app/modal.py's modal()), Rewards and Chat 0.3 to 0.5 MB (core/heard.py).

A new plugin is in it by itself; a new window once it is in tools/sizecheck.py, which it has to be anyway. One that
fails is still held by something: run without modal(), a widget made without a parent, a window's method in a plain list.

    pytest tests/test_memory_each_window.py -k rewards -s        MB held after each time one window was opened
"""

from __future__ import annotations

import ast
import ctypes
import gc
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

ROOT = Path(__file__).resolve().parent.parent
TIMES, AGAIN = 6, 16  # opened this often; one that seems to keep something, this often in a program of its own
WARM = 2              # the first ones load what stays (pictures, fonts, lists)
UP_S = 0.15           # a window is up this long
MORE_KB = 150         # one opening may leave this much (a few words in a cache)
GROUPS = 12           # programs that share the windows out
# Made by sizecheck.py's own helpers for a picture of the main window, or asking the web
LEFT_OUT = ("long_names", "ad_break_card", "word_bloom_card", "plugin_card", "live_sounds", "pick_leaf", "two_lights",
            "lights_page", "first_sound", "sound_file")


class _Mallinfo(ctypes.Structure):
    _fields_ = [(name, ctypes.c_size_t) for name in
                "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost".split()]


def _openers() -> dict[str, str]:
    sys.path.insert(0, str(ROOT / "tools"))
    import sizecheck

    return {name: code for name, code in sizecheck.WINDOWS.items() if not any(one in code for one in LEFT_OUT)}


@cache
def _names() -> list[str]:
    import sprigcast.sources  # noqa: F401 (the built-in sprigs)
    from sprigcast import plugin_store
    from sprigcast.core import source

    plugins = [f"settings of {plugin.id}" for plugin in plugin_store.catalog()]
    return [*_openers(), *(f"settings of {kind}" for kind in sorted(source._REGISTRY)
                           if source._REGISTRY[kind].__module__.startswith("sprigcast.sources.")), *plugins]


# The program that opens them --------------------------------------------------------------------------------------

def _inside(out: str, times: int, names: list[str]) -> None:
    import tempfile

    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings
    from PySide6.QtGui import QPixmapCache
    from PySide6.QtWidgets import QApplication, QDialog

    keyring.get_password = lambda *_a: None
    app = QApplication([])
    QCoreApplication.setOrganizationName("SprigCastWindowMemory")
    QSettings().setValue("tour/offered", True)
    from sprigcast import plugin_store, plugins
    from sprigcast.app import theme
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core import later_calls, source
    from sprigcast.core.scene import SourceConfig

    theme.apply_theme(app)
    folder = Path(tempfile.mkdtemp(prefix="window-memory-"))
    kinds: dict[str, list[str]] = {}
    for plugin in plugin_store.catalog():
        if f"settings of {plugin.id}" in names:
            plugin_store.install(folder / "plugins", plugin)
    built_in = set(source._REGISTRY)
    plugins.load_plugins(folder / "plugins")
    for kind, cls in source._REGISTRY.items():
        name = kind if kind in built_in else cls.__module__.removeprefix("sprigcast_plugin_")
        kinds.setdefault(name, []).append(kind)

    def settle(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)

    def shown(dialog) -> int:
        dialog.show()
        settle(UP_S)
        dialog.reject() if hasattr(dialog, "reject") else dialog.close()
        return 0

    QDialog.exec = QDialog.exec_ = shown
    col = load_collection(folder / "scenes.json")
    w = MainWindow(col, folder / "scenes.json")
    w.show()
    settle(0.5)
    libc = ctypes.CDLL(None)
    libc.mallinfo2.restype = _Mallinfo
    openers, found = _openers(), {}

    def open_it(name: str) -> None:
        if name in openers:
            exec(openers[name], {"w": w, "col": col})
            return
        for kind in kinds.get(name.removeprefix("settings of "), []):
            config = SourceConfig(id=f"memory-{kind}", kind=kind, name=kind, settings={})
            col.sources.append(config)
            try:
                w._edit_source_settings(config)
            finally:
                col.sources.remove(config)

    for name in names:
        held = found[name] = []
        for _ in range(times):
            open_it(name)
            settle(UP_S / 2)
            for window in app.topLevelWidgets():
                if window is not w and window.isVisible():
                    window.close()
            settle(0.05)
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QPixmapCache.clear()  # (Qt's own, 10 MB at most)
            later_calls.let_go()  # (the app's own beat does it)
            gc.collect()
            info = libc.mallinfo2()
            held.append(round((info.uordblks + info.hblkhd) / 2**20 + sys.getallocatedblocks() * 90 / 2**20, 2))
        Path(out).write_text(json.dumps(found))
    os._exit(0)  # (what it opened may still have threads at work)


def _opened(names: list[str], times: int, folder: Path) -> dict[str, list[float]]:
    out = folder / "held.json"
    home = folder / "home"
    home.mkdir()
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "SPRIGCAST_ENGINE": "python", "HOME": str(home),
           "XDG_CONFIG_HOME": str(home), "XDG_DATA_HOME": str(home), "XDG_CACHE_HOME": str(home),
           "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run([sys.executable, __file__, str(out), str(times), *names], env=env, capture_output=True, text=True,
                          timeout=60 + len(names) * times * 5, check=False)
    found = json.loads(out.read_text()) if out.exists() else {}
    left = [name for name in names if len(found.get(name, [])) < times]
    assert not left, f"{left[0]} couldn't be opened {times} times: {done.stderr[-2500:]}"
    return found


def _each_time_kb(held: list[float]) -> float:
    """What one more opening leaves: the usual step from one to the next (something loaded in the background is one
    step, or up and down)."""
    steps = sorted(b - a for a, b in zip(held[WARM:], held[WARM + 1:], strict=False))
    return min(steps[len(steps) // 2], (held[-1] - held[WARM]) / len(steps)) * 1024


@pytest.fixture(scope="module")
def opened(request, tmp_path_factory):
    asked = [item.callspec.params["name"] for item in request.session.items
             if item.module is request.module and hasattr(item, "callspec")]
    groups = [group for group in (asked[n::GROUPS] for n in range(GROUPS)) if group]
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 2))) as pool:
        runs = [(group, pool.submit(_opened, group, TIMES, tmp_path_factory.mktemp("windows"))) for group in groups]
        yield {name: run for group, run in runs for name in group}


@pytest.mark.skipif(not sys.platform.startswith("linux") or not hasattr(ctypes.CDLL(None), "mallinfo2"),
                    reason="counted by Linux's memory allocator")
@pytest.mark.parametrize("name", _names())
def test_a_closed_window_leaves_nothing_behind(name, opened, tmp_path):
    held = opened[name].result()[name]
    print(f"\n{name}: {held} MB")
    if _each_time_kb(held) > MORE_KB:
        held = _opened([name], AGAIN, tmp_path)[name]
        print(f"{name} again: {held} MB")
    assert _each_time_kb(held) <= MORE_KB, (f"{name} keeps about {_each_time_kb(held):,.0f} KB each time it is opened and "
                                            f"closed: {held} MB")


def test_every_pop_up_is_let_go_once_it_closes():
    """A pop-up run with its own .exec() stays with the window it was opened from: modal() deletes it, or a deleteLater
    beside it does."""
    found = []
    for path in sorted((ROOT / "src/sprigcast/app").glob("*.py")):
        if path.name in ("modal.py", "safe_mode.py", "main.py", "plugin_helper.py"):  # modal itself; the start's, a helper's own
            continue
        for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(fn, ast.FunctionDef) and "deleteLater" not in (names := {
                    n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}) and "exec" in names:
                found += [f"{path.name}:{n.lineno}" for n in ast.walk(fn) if isinstance(n, ast.Call) and not n.args
                          and isinstance(n.func, ast.Attribute) and n.func.attr == "exec"]
    assert not found, f"open these with app/modal.py's modal(): {found}"


def test_closed_pop_ups_still_held_are_said(monkeypatch, caplog):
    from PySide6.QtWidgets import QApplication, QDialog

    from sprigcast.app import modal

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(modal, "_told_held", {})

    class LeftBehind(QDialog):
        pass

    with caplog.at_level("INFO"):
        kept = [LeftBehind(), LeftBehind()]
        modal.count_closed()
        assert "LeftBehind" not in caplog.text
        kept += [LeftBehind()]
        modal.count_closed()
        modal.count_closed()
    assert caplog.text.count("pop-ups: 3 closed LeftBehind still held in memory") == 1


def test_a_window_that_listens_is_let_go():
    from sprigcast.core.heard import Heard

    class Window:
        def __init__(self, said):
            self.said = said

        def hear(self, words):
            self.said.append(words)

    said, heard = [], Heard()
    window, plain = Window(said), said.append
    heard.append(window.hear)
    heard.append(lambda words: plain(words.upper()))
    assert window.hear in heard
    for fn in heard:
        fn("on")
    assert said == ["on", "ON"]
    del window, fn
    gc.collect()
    assert len(list(heard)) == 1
    other = Window(said)
    heard.append(other.hear)
    heard.remove(other.hear)
    assert other.hear not in heard and len(list(heard)) == 1


if __name__ == "__main__":
    _inside(sys.argv[1], int(sys.argv[2]), sys.argv[3:])
