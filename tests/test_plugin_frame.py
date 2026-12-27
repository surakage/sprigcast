"""The shared plugin settings pop-up (user 2026-12-27, "Preview on the Right"): steps always, Linked To, Shows In by
Pick Blooms, no channel point cost rows, the head's On and trash, Done in the foot, and the data foot."""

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
    assert d.ok.text() == "Done"
    assert getattr(d, "frame_close", None) is not None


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


def test_a_step_panel_can_start_folded_shut():
    """(Petal 12-27) step_folds: a panel from step_bars starts folded, its bar's chevron opens and folds it."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import canopy_quiz as plugin

    app = QApplication.instance() or QApplication([])
    cls = plugin.CanopyQuizSource
    d = SettingsDialog("Canopy Quiz", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    d.show()
    held = [h for panels in d.step_panels.values() for h in panels if hasattr(h, "fold")]
    assert len(held) == 1 and held[0].panel.title_words.text() == "Each Sound"
    rows = held[0].panel.layout().itemAt(held[0].panel.layout().count() - 1).widget()
    assert rows.isHidden()
    held[0].fold.click()
    app.processEvents()
    assert not rows.isHidden()
    d.close()
