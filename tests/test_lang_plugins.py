"""Plugin pop-ups in other languages (Poppy, 2026-12-09): their words are found for the catalogs, and translated
card titles never change which tab a card sits on, or what the Preview shows for a tab."""

import pytest

from sprigcast.core import lang


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def spanish():
    lang.use("es")
    yield
    lang.use(lang.ENGLISH)


class Grab:
    focus = None
    cls = None


def _tabs(dialog) -> list:
    """The pop-up's tabs as they're laid out: each tab's name and its sub-tabs' names, and how many cards each holds."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTabWidget

    def walk(pages):
        out = []
        for i in range(pages.count()):
            pages.setCurrentIndex(i)
            dialog._fill_page(pages.widget(i))
            inner = pages.widget(i).findChild(QTabWidget, "formTabs", Qt.FindChildOption.FindDirectChildrenOnly)
            out.append((pages.tabText(i), walk(inner) if inner is not None else None))
        return out

    return walk(dialog.tabs)


@pytest.fixture(autouse=True)
def _plugins_as_they_were():
    """Opening a plugin's pop-up here loads its module: take back the kinds it added, for the tests after."""
    from sprigcast.core import source

    before = set(source._REGISTRY)
    yield
    for kind in set(source._REGISTRY) - before:
        source._REGISTRY.pop(kind, None)


def _dialog(module, name):
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = next(v for v in vars(module).values() if isinstance(v, type) and getattr(v, "kind", None)
               and getattr(v, "cards", None))
    defaults = dict(cls.defaults)
    return SettingsDialog(name, defaults, dict(defaults), cls=cls, grab=Grab())


def test_plugin_words_are_found_for_the_catalogs():
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    from sprigcast.tools import lang as tool

    # in its own process: listing the words loads every plugin, which other tests expect not to be added
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=src + os.pathsep + os.environ.get("PYTHONPATH", ""))
    run = subprocess.run([sys.executable, "-c", "import json; from sprigcast.tools import lang; "
                          "print(json.dumps(lang.plugin_strings()))"], env=env, capture_output=True, text=True,
                         timeout=300)
    assert run.returncode == 0, run.stderr[-2000:]
    words = set(json.loads(run.stdout.strip().splitlines()[-1]))
    # card titles, tab names, field names made from keys, labels, choices and a store card's about line
    assert {"All Alerts", "Twitch Follow Media", "Screen Effects", "Words At", "GIF, Picture or Video"} <= words
    assert any(w.startswith("A card and a sound on stream") for w in words)
    found = set(tool.strings())
    assert "Send Feedback" in found  # written in tt("...")
    assert "App Split" in found  # handed to a pop-up that translates its title


@pytest.mark.parametrize("plugin", ["alerts"])  # Punishments has step tabs now (its own test below)
def test_tabs_stay_the_same_in_spanish(app, plugin):
    import importlib

    module = importlib.import_module(f"sprigcast.store.{plugin}")
    english = _tabs(_dialog(module, plugin))
    lang.use("es")
    try:
        dialog = _dialog(module, plugin)
        spanish = _tabs(dialog)
        shown = [b.text() for b in dialog.tab_buttons]
    finally:
        lang.use(lang.ENGLISH)
    assert len(spanish) == len(english)
    # a plugin's own tabs keep their English names inside (tab_samples and Simulate go by them); SprigCast's own
    # Style cards go by the words they show
    lang.use("es")
    own = {lang.tt(w): w for w in ("Style", "Looks", "Before and After", "Colors", "Text and Shape", "Style Rules")}
    lang.use(lang.ENGLISH)
    plain = lambda tabs: [(own.get(n, n), plain(k) if k else None) for n, k in tabs]  # noqa: E731
    assert plain(spanish) == english
    # ...and Alerts' All Alerts tab still holds SprigCast's own Looks/Colors cards once they're translated
    if plugin == "alerts":
        everything = dict(spanish)["All Alerts"]
        assert everything and len(everything) == len(dict(english)["All Alerts"])
        assert "Todas las alertas" in shown


def test_tab_samples_follow_the_open_tab_in_spanish(app, spanish):
    from sprigcast.store import punishments

    dialog = _dialog(punishments, "Punishments")
    seen = {}
    for index, chip in enumerate(dialog.step_pill.group.buttons()):  # its step tabs keep their English names inside
        chip.click()
        app.processEvents()
        seen[dialog.step_tab_titles[index]] = dialog._grab.focus
    assert seen.get("Screen Effects") == "tab:effects" and seen.get("Exercises") == "tab:exercises"
