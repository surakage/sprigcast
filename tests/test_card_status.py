"""A plugin card's link buttons: Connect green, Disconnect red, and a status line saying when it's connected
(user 2026-12-06). The plugin gives card_status = {card title: fn() -> (linked, words)}."""

from sprigcast.app.settings_dialog import SettingsDialog
from sprigcast.core.source import Source


class _Linked(Source):
    kind = "linked_test"
    defaults = {"code": ""}
    cards = (("Link", ("code",)),)
    state = {"linked": False}
    card_buttons = {"Link": (("Connect", lambda *_: _Linked.state.update(linked=True)),
                             ("Disconnect", lambda *_: _Linked.state.update(linked=False)))}
    card_status = {"Link": lambda: (_Linked.state["linked"], "" if _Linked.state["linked"] else "not connected")}


def test_link_buttons_follow_the_status(qtbot=None):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    dialog = SettingsDialog("Linked", _Linked.defaults, {}, None, cls=_Linked)
    connect, disconnect = dialog.card_button_rows["Link"]
    assert not connect.isHidden() and disconnect.isHidden()
    assert dialog.status_lines["Link"][1].text() == "Not connected"
    connect.click()
    assert connect.isHidden() and not disconnect.isHidden()
    assert dialog.status_lines["Link"][1].text() == "Connected"
