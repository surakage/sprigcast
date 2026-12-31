"""(user 2026-12-05 "Break & End Guard needs a makeover its one long list") V1's pop-up: titled cards on Settings,
blooms picked from the garden, minutes outside their boxes, and the look on Style."""

import os
from types import SimpleNamespace as N

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_break_guard_opens_on_numbered_steps(store_imports_undone):
    from PySide6.QtWidgets import QApplication, QComboBox

    app = QApplication.instance() or QApplication([])
    import sprigcast.store.break_guard as guard
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = guard.BreakGuardSource if hasattr(guard, "BreakGuardSource") else __import__(
        "sprigcast.core.source", fromlist=["source_class"]).source_class(guard.KIND)
    garden = N(scenes=[N(name=n, kind="show") for n in ("NC Ending", "Gameplay", "NC Be Right Back")])
    settings = {**cls.defaults, "break_bloom": "NC Be Right Back", "end_bloom": "Gone Bloom"}
    dialog = SettingsDialog("Break & End Guard", dict(cls.defaults), settings, None, cls=cls, collection=garden)
    dialog.show()
    app.processEvents()
    # (user 2026-12-22, Petal's step pages) numbered steps; (user 2026-12-10 "remove tiktok from the list") its
    # settings on no row, kept as saved
    # (Petal rule B) a small screen may split a tall step: "Ending", "Ending, Part 2"
    assert [t for t in dialog.step_cards if ", Part " not in t] == ["Quick Start", "Breaks", "Ending", "Ads", "Raid",
                                                                    "The Card", "Pick a Look"]
    assert not [key for key in dialog.rows if "tiktok" in key or key == "start_bloom"]
    assert dialog.values()["tiktok_off_at_ending"] is True
    picker = dialog.fields["break_bloom"]
    assert isinstance(picker, QComboBox) and [picker.itemText(i) for i in range(picker.count())][1:] == [
        "Gameplay", "NC Be Right Back", "NC Ending"]
    values = dialog.values()
    assert values["break_bloom"] == "NC Be Right Back" and values["end_bloom"] == "Gone Bloom"  # a gone one is kept
    assert values["back_to"] == "" and values["every"] == 60
    row = dialog.rows["raid_pick_cost"]
    card = next(f for f in dialog.step_cards.values() if "raid_pick_cost" in f.step_keys)  # (its own tab)
    assert not row.isVisibleTo(card)  # only with Viewer Raid Picks on
    dialog.fields["viewer_raid_picks"].setChecked(True)
    app.processEvents()
    assert row.isVisibleTo(card)
    dialog.close()
