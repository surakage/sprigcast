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


def _listed(dialog) -> list:
    """The pop-up's list as it's laid out: each entry's bars, and how many cards stand under each."""
    from sprigcast.app import alert_list

    out = []
    for key in dialog._list_rows:
        alert_list.pick(dialog, key)
        out.append((key, [len(frames) for _bar, _inner, frames, _fold in dialog._list_pages[key].sections]))
    return out


def test_the_alert_list_stays_the_same_in_spanish(app):
    """(0.8 flat) Alerts is one list now, not tabs: every alert holds the same cards in another language, and All
    Alerts still finds SprigCast's own Looks and Colors cards once their titles are translated."""
    from sprigcast.store import alerts

    english = _listed(_dialog(alerts, "alerts"))
    lang.use("es")
    try:
        dialog = _dialog(alerts, "alerts")
        spanish = _listed(dialog)
        shown = [row.words.text() for row in dialog._list_rows.values()]
    finally:
        lang.use(lang.ENGLISH)
    assert spanish == english
    everything = dict(english)["All Alerts"]
    assert len(everything) >= 6 and all(everything)  # Volume and Queue, Looks, Before and After, Colors, ...
    assert "Todas las alertas" in shown


def test_tab_samples_follow_the_open_tab_in_spanish(app, spanish):
    from sprigcast.store import punishments

    dialog = _dialog(punishments, "Punishments")
    seen = {}
    for index, chip in enumerate(dialog.step_pill.group.buttons()[:len(dialog.step_tab_titles)]):  # (More: its own page)  # its step tabs keep their English names inside
        chip.click()
        app.processEvents()
        seen[dialog.step_tab_titles[index]] = dialog._grab.focus
    assert seen.get("Screen Effects") == "tab:effects" and seen.get("Exercises") == "tab:exercises"
