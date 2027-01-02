"""The Chat panel's Connect page, its logos and bar, its menu and Hide From Chat (user OK 2026-12-29)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from sprigcast.app import chat_connect, chat_panel  # noqa: E402
from sprigcast.chat import ChatMessage, hidden, kick, twitch, word_filter, youtube  # noqa: E402
from sprigcast.core.lang import tr  # noqa: E402
from sprigcast.output import service_signin, twitch_auth  # noqa: E402
from sprigcast.output import stream_details as sd  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(app, monkeypatch):
    QSettings().clear()
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "")
    for cls in (twitch.TwitchChat, youtube.YouTubeChat, kick.KickChat):
        monkeypatch.setattr(cls, "start", lambda self, ch: setattr(self, "channel", ch))
        monkeypatch.setattr(cls, "stop", lambda self: None)
    monkeypatch.setattr(chat_panel.ChatPanel, "_follow_sign_ins", lambda self: None)
    p = chat_panel.ChatPanel()
    p.resize(360, 600)
    p.show()
    p.activate()
    yield p
    p.sleep()
    p.close()
    QSettings().clear()


def _reads(panel, **names):
    chat_panel.save_names(names)
    QSettings().setValue(chat_panel.SOURCE, "chat")
    panel.refresh()


def test_nothing_set_up_is_a_card_per_platform_and_no_foot(panel):
    assert panel.pages.currentWidget() is panel.empty
    assert list(panel.empty.buttons)[:3] == ["twitch", "youtube", "kick"]
    assert panel.say_row.isHidden() and panel.source_strip.isHidden()


def test_a_card_signs_in_and_hands_the_key_on(panel, monkeypatch):
    fetched = service_signin.Fetched(account="moss", key="k-1")

    class Dialog:
        def __init__(self, platform, parent):
            assert platform == "kick"
            self.fetched = fetched

        def exec(self):
            chat_panel.save_names({"kick": "moss"})  # as the sign-in does
            return QDialog.DialogCode.Accepted

        def deleteLater(self):  # noqa: N802
            pass

    monkeypatch.setattr("sprigcast.app.signin_dialog.SignInDialog", Dialog)
    QSettings().setValue(service_signin.CHAT_OFF.format("kick"), True)  # its name was cleared once: wanted again now
    got = []
    panel.signed_in.connect(lambda *a: got.append(a))
    panel.empty.buttons["kick"].click()
    assert got == [("kick", fetched)] and list(panel.chips) == ["kick"]
    assert not QSettings().contains(service_signin.CHAT_OFF.format("kick"))


@pytest.mark.parametrize("width", [240, 262, 360])
def test_no_sign_in_button_is_cut_in_a_narrow_panel(panel, app, width):
    panel.setFixedWidth(width)
    for height in (240, 600):
        panel.setFixedHeight(height)
        app.processEvents()
        page = panel.empty
        for button in page.buttons.values():
            right = button.mapTo(page.viewport(), button.rect().topRight()).x()
            assert right <= page.viewport().width() and button.width() >= button.sizeHint().width()


def test_you_can_write_only_where_you_are_signed_in(panel):
    _reads(panel, twitch="xqc", kick="moss")  # both read by name
    assert panel._say_targets() == [] and panel.say_row.isHidden()  # no Sign In at the foot
    QSettings().setValue(sd.ACCOUNT_SETTING.format("kick"), "moss")
    panel._show_say()
    assert panel._say_targets() == [("kick", "moss")] and not panel.say_row.isHidden()


def test_a_signed_out_platform_gets_one_bar_until_it_reads_again(panel, monkeypatch):
    _reads(panel, twitch="moss", youtube="@moss")
    QSettings().setValue(service_signin.CHAT_NAMED.format("youtube"), True)
    panel.hub._state("twitch", "live")
    panel.hub._state("youtube", "offline: " + tr(youtube.SIGN_IN))
    assert not panel.fix_bar.isHidden() and panel.fix_bar.text.text() == "Signed Out of YouTube"
    assert panel.chips["youtube"].state == "needs" and panel.chips["twitch"].state == "live"
    asked = []
    monkeypatch.setattr(panel, "sign_in", asked.append)
    panel.chips["youtube"].click()  # an amber logo: what fixes it
    assert asked == ["youtube"]
    panel.hub._state("youtube", "live")
    assert panel.fix_bar.isHidden() and panel.chips["youtube"].state == "live"


def test_the_daily_limit_uses_the_same_bar_without_a_button(panel):
    _reads(panel, youtube="@moss")
    why = tr("YouTube's daily limit is used up. YouTube chat is paused until {time}.", time="2:00 AM")
    panel.hub._state("youtube", "offline: " + why)
    assert panel.fix_bar.text.text() == why and panel.fix_bar.press.isHidden()


def test_waiting_for_a_stream_asks_nothing_of_you(panel):
    _reads(panel, youtube="@moss")
    panel.hub._state("youtube", "waiting: not live yet")
    assert panel.chips["youtube"].state == "" and panel.fix_bar.isHidden()


def test_a_logo_puts_its_lines_away_and_back_in_order(panel):
    _reads(panel, twitch="moss", kick="moss")
    for i, (place, text) in enumerate([("twitch", "one"), ("kick", "two"), ("twitch", "three")]):
        panel.view.add(ChatMessage(place, "fern", text, user_id="1", id=str(i), at=i + 1))
    panel.chips["kick"].click()
    assert [m.text for m in panel.view.messages] == ["one", "three"] and not panel.chips["kick"].shown
    panel.view.add(ChatMessage("kick", "oak", "four", user_id="2", id="9", at=9))
    panel.view.remove(platform="kick", message_id="1")  # deleted while it was away
    panel.chips["kick"].click()
    assert [m.text for m in panel.view.messages] == ["one", "three", "four"]
    assert panel.view.document().blockCount() == 3


def test_the_menu_has_six_entries(panel):
    _reads(panel, twitch="moss")
    texts = [a.text() for a in panel.build_menu().actions() if a.text()]
    assert texts == ["Chat Settings", "Channels", "Look", "Add a Page Tab", "Hide From Chat…", "Clear Chat"]


def test_hide_from_chat_keeps_both_saved_lists(panel):
    panel.hub.set_hidden(["nightbot"])
    panel.hub.set_word_filter(["spoiler*"], False, save=True)
    dialog = chat_connect.HideFromChat(panel.hub)
    assert dialog.names.items == ["nightbot"] and dialog.words.items == ["spoiler*"]
    dialog.words.add.click()
    dialog.words.box.setText("Giveaway, free skins")
    dialog.words.box.returnPressed.emit()
    assert dialog.words.items == ["spoiler*", "giveaway", "free skins"] and dialog.words.box is not None
    dialog.links.setChecked(True)
    dialog.reject()
    assert word_filter.load() == (["spoiler*"], False)  # Cancel keeps what was there
    dialog.accept()
    assert hidden.load() == ["nightbot"] and word_filter.load() == (["spoiler*", "giveaway", "free skins"], True)
    dialog.deleteLater()


def test_signing_in_from_chat_fills_the_destination_and_never_adds_a_second_live_one(app, tmp_path, monkeypatch):
    from sprigcast.app import main_window as mw
    from sprigcast.core.scene import Canvas, Output, Scene, SceneCollection

    keys = {}
    monkeypatch.setattr(mw, "set_key", keys.__setitem__)
    monkeypatch.setattr(mw, "get_key", keys.get)
    QSettings().clear()
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="h1", name="Main", canvas="horizontal")])
    w = mw.MainWindow(col, tmp_path / "scenes.json")
    try:
        fetched = service_signin.Fetched(account="moss", key="k-1", server="rtmps://kick.example/app")
        w._signed_in_from_chat("kick", fetched)
        kick_place = next(o for o in w.collection.outputs if o.service == "kick")
        assert kick_place.enabled and keys[kick_place.key_ref] == "k-1" and kick_place.server == fetched.server
        w._signed_in_from_chat("youtube", service_signin.Fetched(account="Moss", key="y-1"))
        youtube_place = next(o for o in w.collection.outputs if o.service == "youtube")
        assert not youtube_place.enabled and keys[youtube_place.key_ref] == "y-1"  # you choose to go live there
        keys[kick_place.key_ref] = "mine"
        w._signed_in_from_chat("kick", fetched)  # again: no second place, and a key of yours stays
        assert sum(o.service == "kick" for o in w.collection.outputs) == 1 and keys[kick_place.key_ref] == "mine"
        assert isinstance(kick_place, Output)
    finally:
        w.close()
        QSettings().clear()


def test_a_clock_reads_as_the_language_writes_it():
    import datetime

    from sprigcast.core import lang

    at, before = datetime.datetime(2026, 12, 29, 14, 0), lang.chosen()
    try:
        said = []
        for code in ("en", "es", "fr"):
            lang.use(code)
            said.append((lang.clock(at), lang.clock(at.timestamp())))
    finally:
        lang.use(before)
    assert said == [("2:00 PM",) * 2, ("14:00",) * 2, ("14\u00a0h\u00a000",) * 2]
