"""The shared plugin settings pop-up (user 2026-12-27, "Preview on the Right"): steps always, Linked To, Shows In by
Pick Blooms, no channel point cost rows, the head's On and trash, Save and Cancel in the foot, and the data foot."""

from __future__ import annotations

from types import SimpleNamespace as N

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.source import Source  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _garden():
    scenes = [N(id=i, name=n, kind="show", linked_to=None) for i, n in (("b1", "Gameplay"), ("b2", "Just Chatting"))]
    scenes.append(N(id="v1", name="Gameplay (Vertical)", kind="show", linked_to="b1"))
    return N(scenes=scenes, sources=[], bloom_key=lambda i: next((s.linked_to or s.id for s in scenes if s.id == i), i))


def _plugin(**extra):
    attrs = {"__module__": "sprigcast.store.frame_test", "kind": "frame_test",
             "defaults": {"words": "Hi", "every_bloom": True, "reward_cost": 500, "size": 3}}
    attrs.update(extra)
    return type("FrameTest", (Source,), attrs)


def _dialog(cls, settings=None):
    from sprigcast.app.settings_dialog import SettingsDialog

    defaults = dict(cls.defaults)
    return SettingsDialog("Frame Test", defaults, {**defaults, **(settings or {})}, None, cls=cls,
                          collection=_garden())


def test_a_plugin_with_no_steps_gets_one_quick_start(app):
    d = _dialog(_plugin())
    assert d.stepped
    assert list(d.step_cards)[0] == "Quick Start"
    assert len(d.step_lines) >= 1  # the Steps list is there even for one page
    # (user 12-27) Save + Cancel in the foot; the head's × left, the On switch sits at the far right
    assert d.ok.text() == "Save"
    assert getattr(d, "has_cancel", False)
    assert getattr(d, "frame_close", None) is None


def test_no_channel_point_cost_row(app):
    d = _dialog(_plugin())
    assert "reward_cost" not in d.fields
    assert "reward_cost" not in d.values()


def test_shows_in_keeps_main_blooms_and_every_bloom(app):
    from sprigcast.app.shows_in import ShowsIn, main_blooms

    cls = _plugin(bloom_keys={"only_blooms"})
    d = _dialog(cls, {"every_bloom": False, "only_blooms": ["b2", "gone"]})
    box = d.fields["only_blooms"]
    assert isinstance(box, ShowsIn)
    assert main_blooms(d.collection) == [("b1", "Gameplay"), ("b2", "Just Chatting")]
    assert d.values()["only_blooms"] == ["b2"]  # a bloom that's gone is dropped
    assert d.values()["every_bloom"] is False
    assert "Just Chatting" in box.name.text()
    # (user 12-27 "Sprig only") the blooms it shows in are never Linked To; with no reward or camera, no such panel
    assert "only_blooms" not in getattr(d, "linked_keys", [])
    assert getattr(d, "linked_panel", None) is None
    d.fields["every_bloom"].setChecked(True)
    assert "Every Bloom" in box.name.text()


def test_the_heads_switch_and_trash_come_from_the_card(app):
    from sprigcast.app import plugin_steps

    seen = []
    plugin_steps.FRAME_HOOKS.update(on=True, switch=seen.append, remove=lambda: seen.append("removed"))
    try:
        d = _dialog(_plugin())
    finally:
        plugin_steps.FRAME_HOOKS.clear()
    assert d.frame_switch.isChecked()
    d.frame_switch.setChecked(False)
    assert seen == [False]
    assert getattr(d, "frame_trash", None) is not None
    plain = _dialog(_plugin())
    assert getattr(plain, "frame_switch", None) is None


def test_data_foot_only_for_a_plugin_that_keeps_data(app, monkeypatch):
    from sprigcast import community
    from sprigcast.app import plugin_data

    for name in ("back_up", "backups", "restore", "clear_data"):
        if not hasattr(community, name):
            monkeypatch.setattr(community, name, lambda *a, **k: None, raising=False)
    calls = []
    monkeypatch.setattr(community, "back_up", lambda name: calls.append(("back_up", name)) or None, raising=False)
    monkeypatch.setattr(community, "clear_data", lambda board: calls.append(("clear", board)) or True, raising=False)
    board = N(files=("frame_test.json",), step="Quick Start")
    d = _dialog(_plugin(leaderboard=board))
    assert d.clear_button.text() == "Clear Data"
    plugin_data.back_up_now(d, board, quiet=True)
    assert plugin_data.clear_now(d, board, ask=False)
    assert calls == [("back_up", "frame_test.json"), ("clear", board)]
    assert getattr(_dialog(_plugin()), "clear_button", None) is None


def test_step_bars_make_a_long_step_into_panels(app):
    cls = _plugin(defaults={"a": True, "b": True, "c": True, "d": True},
                  steps=(("The Game", ("a", "b", "c", "d")),), step_bars={"a": "Levels", "c": "Extras"})
    d = _dialog(cls)
    frame = d.step_cards["The Game"]
    assert frame.title_words.text() == "Levels"  # the step's own panel takes the first bar's name
    panels = d.step_panels[frame]
    assert len(panels) == 1 and panels[0].panel.title_words.text() == "Extras"
    assert panels[0].isAncestorOf(d.rows["c"]) and not frame.isAncestorOf(d.rows["c"])


def test_the_cleared_look_petal_spec(app):
    """(user 12-27 "check petal for the design I cleared") no Steps bar or count, no ticks, every step numbered,
    each panel a rounded card, rows with no lines; a colour group a pick hides takes its heading with it; a
    step_bars panel named in step_folds starts shut; more than two links stay in their own step."""
    from PySide6.QtWidgets import QFrame, QLabel

    cls = _plugin(defaults={"look": "frame", "words": "Hi", "text_color": "#ffffff", "card_color": "#000000",
                            "sound_start": 50, "sound_end": 50},
                  steps=(("Quick Start", ("words", "look")), ("Sounds", ("sound_start", "sound_end")),
                         ("Pick a Look", ("text_color", "card_color"))),
                  choices={"look": (("plain", "Plain"), ("frame", "Frame"))},
                  shows_when={"text_color": ("look", ("plain",)), "card_color": ("look", ("plain",))},
                  step_bars={"sound_end": "Each Sound"}, step_folds={"Each Sound"})
    d = _dialog(cls)
    d.show()
    app.processEvents()
    assert not d.steps_count.isVisible()
    assert all(not tick.isVisible() for _l, tick, _f in d.step_lines)
    numbers = [w.text() for line, _t, _f in d.step_lines for w in line.findChildren(QLabel) if w.text().isdigit()]
    assert numbers == [str(i + 1) for i in range(len(d.step_lines))]
    assert all(card.property("panelCard") for card in d.step_cards.values())
    from sprigcast.app.plugin_steps import PANEL_ROWS

    assert PANEL_ROWS in d.step_page.styleSheet() and "border: none" in PANEL_ROWS  # said once, for every row on it
    for row in d.step_page.findChildren(QFrame, "setRow"):
        assert not row.styleSheet() or "border: none" in row.styleSheet()
    looks = [r for r in d.step_page.findChildren(QFrame, "setRow") if hasattr(r, "colour_cells")]
    assert looks and looks[0].isHidden()  # "Frame" hides both colours: the "Colors" heading goes too
    shut = [h.panel for h in d.step_panels[d.step_cards["Sounds"]]]
    assert shut and getattr(shut[0], "shut_fold", None) is not None and not shut[0].shut_fold.isChecked()
    d.close()


def test_the_sample_is_painted_once_for_an_opening(app, monkeypatch):
    """(user 12-30 "speed them up") the pop-up sizes its Preview by the very picture it then shows."""
    from sprigcast.app import source_preview

    painted = []
    monkeypatch.setattr(source_preview, "_as_rgba", lambda *a, **k: painted.append(a) or None)
    grab = source_preview.SampleGrab(_plugin(defaults={"words": "Hi"}))
    for _ in range(3):
        source_preview.shown(grab, grab.cls, {"words": "Hi"})
    assert len(painted) == 1
    source_preview.shown(grab, grab.cls, {"words": "Bye"})
    assert len(painted) == 2


def test_a_long_pick_stands_beside_its_name_whenever_it_is_measured(app):
    """A 26-letter pick went beside or under its name by whether its bold ink had been set when it was measured."""
    from PySide6.QtWidgets import QHBoxLayout, QWidget

    from sprigcast.app import settings_parts, theme
    from sprigcast.app.card import combo
    from sprigcast.app.settings_dialog import BOLD_COMBO

    was = app.font(), app.styleSheet()
    theme.apply_theme(app, "slothbloom")  # the app's own font: the limit is in its letters
    try:
        home = QWidget()
        for more in ("", BOLD_COMBO):
            box = combo(26, more=more)
            assert isinstance(settings_parts.SetRow("Voice Service", box, parent=home).layout(), QHBoxLayout)
    finally:
        app.setFont(was[0])
        app.setStyleSheet(was[1])
