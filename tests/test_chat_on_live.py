"""Chat on the Live screen (user 2026-12-04): held off while nothing has chat (the canvas takes its column), back
once a place with chat is added, a Show Chat button under the canvas while it's away, and Reset panels puts it
back where it starts."""

import pytest


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ChatOnLiveTest")
    QSettings().clear()
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    w.show()
    w._set_mode("live")
    yield w
    w.close()
    QSettings().clear()


def _place(w, service):
    from sprigcast.core.scene import Output

    w.collection.outputs.append(Output(id=f"out-{service}", type="stream", service=service, canvas="horizontal",
                                       key_ref=f"sprigcast/out-{service}"))
    w._refresh_stream_boxes()


def _chat_on_live(w):
    return not w.live_side.isHidden() and "chat" in w.panels.cards["live"].buttons


def test_no_place_with_chat_gives_chats_column_to_the_canvas(window):
    w = window
    w.collection.outputs = [o for o in w.collection.outputs if o.type != "stream"]
    w._refresh_stream_boxes()
    assert w.live_side.isHidden() and not w.live_side.chat_group.isHidden()  # Show Chat waits under the canvas
    _place(w, "tiktok")  # no chat in SprigCast for TikTok
    assert w.live_side.isHidden()
    _place(w, "twitch")
    assert _chat_on_live(w) and w.live_side.chat_group.isHidden()  # back to normal
    w.collection.outputs = [o for o in w.collection.outputs if o.service != "twitch"]
    w._refresh_stream_boxes()
    assert w.live_side.isHidden()


def test_show_chat_brings_it_back_and_it_stays(window):
    from PySide6.QtCore import QSettings

    w = window
    w.collection.outputs = [o for o in w.collection.outputs if o.type != "stream"]
    w._refresh_stream_boxes()
    w.live_side.show_chat.click()
    assert _chat_on_live(w) and QSettings().value(w.CHAT_BY_HAND, False, type=bool)
    w._refresh_stream_boxes()
    assert _chat_on_live(w)  # asked for by hand: not taken away again
    w.panels.cards["live"].close_button.click()  # closed with ×: the column goes, Show Chat is offered
    assert w.live_side.isHidden() or "chat" not in w.panels.cards["live"].buttons
    assert not w.live_side.chat_group.isHidden()


def test_reset_panels_puts_chat_back(window):
    w = window
    _place(w, "youtube")
    w.panels.set_shown("chat", False, "live")
    assert not w.panels.is_shown("chat", "live") and not w.live_side.chat_group.isHidden()
    w.reset_layout_action.trigger()
    assert _chat_on_live(w) and w.live_side.chat_group.isHidden()
