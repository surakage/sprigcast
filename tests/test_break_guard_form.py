"""(user 2026-12-05 "Break & End Guard needs a makeover its one long list") V1's pop-up: titled cards on Settings,
blooms picked from the garden, minutes outside their boxes, and the look on Style."""

import os
from types import SimpleNamespace as N

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_break_guard_opens_on_titled_cards(store_imports_undone):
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
    # (user 2026-12-10 "remove tiktok from the list") no TikTok tab, and its settings on no other card
    assert list(dialog.card_frames) == ["Breaks", "Stream Limit", "Twitch Ads", "Raid", "Chat Messages", "Card Words"]
    assert not [key for key in dialog.fields if "tiktok" in key or key == "start_bloom"]
    picker = dialog.fields["break_bloom"]
    assert isinstance(picker, QComboBox) and [picker.itemText(i) for i in range(picker.count())][1:] == [
        "Gameplay", "NC Be Right Back", "NC Ending"]
    values = dialog.values()
    assert values["break_bloom"] == "NC Be Right Back" and values["end_bloom"] == "Gone Bloom"  # a gone one is kept
    assert values["back_to"] == "" and values["every"] == 60
    assert dialog.rows["every"] is dialog.rows["warn"]  # minutes share a line
    assert not dialog.rows["raid_pick_cost"].isVisible()  # only with Viewer Raid Picks on
    dialog.fields["viewer_raid_picks"].setChecked(True)
    app.processEvents()
    assert not dialog.rows["raid_pick_cost"].isHidden()  # on the Raid tab, not the one showing
    assert dialog.tabs is not None  # the card's look stays on Style
    dialog.close()
