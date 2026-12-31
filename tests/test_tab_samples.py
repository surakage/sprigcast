"""(Dew, V1 build 10) The Preview follows the open tab: a plugin's tab_samples name the sample for each tab, and a
sample gets clear room round it so it never touches the Preview box's edges."""

import numpy as np
import pytest


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class Grab:
    focus = None
    cls = None

    def show(self, _settings):
        """The Preview asks for a picture now and then."""


def test_tab_samples_follow_the_open_tab(app, monkeypatch):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import punishments

    cls = punishments.StreamerPunishmentsSource if hasattr(punishments, "StreamerPunishmentsSource") else next(
        v for v in vars(punishments).values() if isinstance(v, type) and getattr(v, "kind", "") and hasattr(v, "cards"))
    monkeypatch.setattr(cls, "step_tabs", {"Quick Start": "Start", "On Screen": "Screen", "This Month": "Month",
                                          "Pick a Look": "Look"}, raising=False)  # its steps as a pill of tabs
    monkeypatch.setattr(cls, "tab_samples", {"Quick Start": "tab:effects", "On Screen": "tab:exercises"},
                        raising=False)
    defaults = dict(cls.defaults)
    dialog = SettingsDialog("Punishments", defaults, dict(defaults), cls=cls, grab=Grab())
    dialog.show()
    app.processEvents()
    seen = {}
    for index, chip in enumerate(dialog.step_pill.group.buttons()[:len(dialog.step_tab_titles)]):  # (More: its own page)
        chip.click()
        app.processEvents()
        seen[dialog.step_tab_titles[index]] = dialog._grab.focus
    assert seen.get("Quick Start") == "tab:effects" and seen.get("On Screen") == "tab:exercises"


def test_sample_has_air_round_it():
    from sprigcast.app.source_preview import AIR, _with_air

    card = np.full((100, 400, 4), 255, np.uint8)
    padded = _with_air(card)
    pad = int(min(400 * AIR, 100 * 0.15))  # a wide card: room by its height (0.6 build 1), not its width
    assert padded.shape == (100 + 2 * pad, 400 + 2 * pad, 4)
    assert not padded[:pad].any() and not padded[:, :pad].any() and padded[pad, pad, 3] == 255
    assert _with_air(None) is None


def test_a_click_in_the_steps_list_picks_that_steps_sample(app):
    """(Aster 2026-12-31) Only the pill's own click asked for a step's sample: a plugin whose steps are the Steps list
    (Tier Vote) kept the whole card in its Preview on every step. The first step has its sample from the start."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.tier_vote import TierVoteSource as cls

    defaults = dict(cls.defaults)
    dialog = SettingsDialog("Tier Vote", defaults, dict(defaults), cls=cls, grab=Grab())
    dialog.show()
    app.processEvents()
    assert dialog._grab.focus == cls.tab_samples["Quick Start"]
    seen = {}
    for line, _tick, _step in dialog.step_lines:
        line.click()
        app.processEvents()
        seen[dialog._tab_path()[-1]] = dialog._grab.focus
    assert seen == {title: cls.tab_samples.get(title) for title, _keys in cls.steps}
    dialog.close()
    dialog.deleteLater()
