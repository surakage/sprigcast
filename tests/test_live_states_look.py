"""(Petal, build 16 review row 11) Live States redrawn: rename and remove only on the picked state, a switch per
item, and one centred Add State when there are none."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _dialog(states):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.states_dialog import StatesDialog
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig, SprigState

    QApplication.instance() or QApplication([])
    srcs = [SourceConfig(id="a", kind="image", name="Alerts", settings={}),
            SourceConfig(id="b", kind="image", name="Camera Frame", settings={})]
    part = Scene(id="p", name="Alert Corner", canvas="h", kind="part", items=[SceneItem(source="a"), SceneItem(source="b")],
                 states=[SprigState(name=n, hide=["a"]) for n in states])
    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080)], sources=srcs, scenes=[part])
    return StatesDialog(col, part)


def test_no_state_yet_shows_one_add_state_and_no_rename_or_remove():
    d = _dialog([])
    d.show()
    assert not d.none.isHidden() and d.cards.isHidden()
    assert d.state_list.count() == 0
    d.close()


def test_only_the_picked_state_has_rename_and_remove_and_items_have_switches():
    d = _dialog(["Quiet", "Alert Showing"])
    d.show()
    d.state_list.setCurrentRow(1)
    rows = [d.state_list.itemWidget(d.state_list.item(i)) for i in range(2)]
    assert all(b.isHidden() for b in rows[0].buttons) and not any(b.isHidden() for b in rows[1].buttons)
    assert [b.accessibleName() for b in rows[1].buttons] == ["Rename State", "Remove State"]
    assert all(b.width() >= 32 and b.height() >= 32 for b in rows[1].buttons)
    assert d.shows_card.say.text() == "Alert Showing"
    switch = d.item_list.itemWidget(d.item_list.item(1)).switch  # Alerts (top-most first): hidden in this state
    assert not switch.isChecked()
    switch.setChecked(True)
    assert d.states[1].hide == []
    d.close()
