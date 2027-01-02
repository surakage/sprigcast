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
    assert {"A Critter Battle", "Heist Crew"} <= words  # the right-click Preview menu
    assert {"How It Plays", "Right Answers", "A Viewer Picks Apple"} <= words  # Alerts' tabs, a table's head, Critter Faces
    assert {"Every Follow", "Every Super Chat", "Every Time", "Exactly", "Tier 3", "Own||small message"} <= words  # Alerts' versions
    found = set(tool.strings())
    assert "Send Feedback" in found  # written in tt("...")
    assert "App Split" in found  # handed to a pop-up that translates its title
    assert {"Delete Alert", "Delete Version"} <= found  # tt("..." if mine else "...")
    assert {"Picture At", "Flip Vertical"} <= found  # a loop over a written-out table
    assert "Your Upload Can Carry" in found  # put in a name first


def _listed(dialog) -> list:
    """Each step's alerts, and how many rows stand on each one's tabs."""
    out = []
    for title, step in dialog.alerts_page.steps.items():
        for which in list(step.cards):
            step.open(which)
            for button in step.pill.group.buttons():
                button.click()
            out.append((title, which, len(step.rows)))
    return out


def test_the_alert_cards_stay_the_same_in_spanish(app, monkeypatch):
    """Every place's alerts hold the same rows in another language, under translated names."""
    from sprigcast.chat import tikfinity
    from sprigcast.store import alerts

    monkeypatch.setattr(tikfinity, "SUPPORTED", True)  # (TikTok's step is Windows only)

    english = _listed(_dialog(alerts, "alerts"))
    lang.use("es")
    try:
        dialog = _dialog(alerts, "alerts")
        spanish = _listed(dialog)
        shown = [card.words for step in dialog.alerts_page.steps.values() for card in step.cards.values()]
    finally:
        lang.use(lang.ENGLISH)
    assert spanish == english and len(english) == sum(len(k) for k in alerts.PLACE_KINDS.values())
    assert all(rows > 20 for _title, _on, rows in english)
    assert "Regalo" in shown  # Gift Sub's short name


def test_tab_samples_follow_the_open_tab_in_spanish(app, spanish, monkeypatch):
    from sprigcast.store import punishments

    monkeypatch.setattr(punishments.PunishmentsSource, "step_tabs", {"Quick Start": "Start", "On Screen": "Screen", "This Month": "Month",
                                          "Pick a Look": "Look"}, raising=False)  # its steps as a pill of tabs
    monkeypatch.setattr(punishments.PunishmentsSource, "tab_samples",
                        {"Quick Start": "tab:effects", "On Screen": "tab:exercises"}, raising=False)

    dialog = _dialog(punishments, "Punishments")
    seen = {}
    for index, chip in enumerate(dialog.step_pill.group.buttons()[:len(dialog.step_tab_titles)]):  # (More: its own page)
        chip.click()
        app.processEvents()
        seen[dialog.step_tab_titles[index]] = dialog._grab.focus
    assert seen.get("Quick Start") == "tab:effects" and seen.get("On Screen") == "tab:exercises"


@pytest.mark.parametrize("code, before", [("es", "Antes: "), ("fr", "Avant : ")])
def test_whats_new_is_translated_one_change_at_a_time(code, before):
    """A new change put in front of a plugin's "new" line turned the whole note back to English (Poppy, 2026-12-30)."""
    from sprigcast import plugin_store

    lang.use(code)
    try:
        said = lang.catalog(code)
        for plugin in plugin_store.catalog():
            changes = plugin.new.split(plugin_store.BEFORE) if plugin.new else []
            assert [c for c in changes if c not in said] == [], plugin.id
            note = plugin_store.whats_new(plugin.new)
            assert "Before: " not in note and note.count(before) >= len(changes) - 1, plugin.id
        assert plugin_store.whats_new("Not translated yet. Before: Not this one") == f"Not translated yet. {before}Not this one"
    finally:
        lang.use(lang.ENGLISH)
    for plugin in plugin_store.catalog():
        assert plugin_store.whats_new(plugin.new) == lang.tr(plugin.new)  # English reads as written


def test_every_settings_card_has_its_words():
    """(Poppy, 2026-12-30) Step names, cards and their second lines weren't looked for, so a few stayed English."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    # in its own process, as test_plugin_words_are_found_for_the_catalogs
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=src + os.pathsep + os.environ.get("PYTHONPATH", ""))
    run = subprocess.run([sys.executable, "-c", "import json; from sprigcast.tools import lang; lang.plugin_strings(); "
                          "from sprigcast.core import source; print(json.dumps(sorted("
                          "{w for cls in source._REGISTRY.values() for w in lang._step_words(cls)})))"],
                         env=env, capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stderr[-2000:]
    words = set(json.loads(run.stdout.strip().splitlines()[-1]))
    assert {"Long Words Win", "Rising Price", "This Wedge"} <= words  # a card's second line, a step, a tile's row
    for code in ("es", "fr"):
        known = set(lang.catalog(code)) | {key.split("||")[0] for key in lang.catalog(code)}
        assert not sorted(w for w in words - known if any(ch.isalpha() for ch in w)), code


def test_a_notes_second_line_and_button_are_found():
    """(Poppy, 2026-12-30) a note over the window: _saved_note(title, detail=..., link=...) translates all three."""
    from sprigcast.tools import lang as finder

    assert {"Its window may be behind SprigCast", "Frames are going missing. A faster preset fixes it"} <= \
        set(finder.strings())


def test_the_apps_own_popups_have_every_word():
    """(Petal, build 18: "Who It Skips" in English in French) words a window hands on in a table, not in tr("...")."""
    import json

    from sprigcast.tools import lang as tool

    words = tool.window_words()
    assert {"Who It Skips", "Chat Word", "Start Poll", "Wait Between Buys", "My Brand"} <= words
    for code in ("es", "fr"):
        have = json.loads((tool.LANG_DIR / f"{code}.json").read_text(encoding="utf-8"))
        assert not sorted(w for w in words if not have.get(w)), code
