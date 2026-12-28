import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from sprigcast.chat import ChatMessage  # noqa: E402
from sprigcast.chat import twitch  # noqa: E402

PRIVMSG = (
    "@badge-info=;badges=broadcaster/1,premium/1;color=#0000FF;display-name=Surakage;emotes=25:0-4,12-16/1902:6-10;"
    "id=b34ccfc7-4977-403a-8a94-33c6bac34fb8;mod=0;room-id=1337;subscriber=0;tmi-sent-ts=1507246572675;turbo=1;"
    "user-id=1337;user-type= :surakage!surakage@surakage.tmi.twitch.tv PRIVMSG #surakage :Kappa Keepo Kappa"
)


@pytest.fixture(autouse=True)
def no_plugin_chat_entries(monkeypatch):
    """A store plugin imported by an earlier test in the same run (Pin on stream, store/pinned.py) adds its own
    line to the chat menu; these checks are about the panel's own lines."""
    from sprigcast import plugin_hooks

    monkeypatch.setattr(plugin_hooks, "_CHAT_MENUS", [])


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ChatTest")
    QSettings().clear()
    yield app
    from sprigcast.app import chat_panel

    for widget in app.allWidgets():  # a panel left reading would answer later tests' sign-ins
        if isinstance(widget, chat_panel.ChatPanel):
            widget.sleep()
    QSettings().clear()


def test_parse_a_twitch_chat_line():
    message = twitch.message_from_line(PRIVMSG)
    assert message.user == "Surakage" and message.text == "Kappa Keepo Kappa"
    assert message.color == "#0000FF" and message.badges == ("broadcaster", "premium")
    assert message.emotes == [(0, 4, "25"), (6, 10, "1902"), (12, 16, "25")]
    assert message.id.startswith("b34ccfc7") and message.user_id == "1337"


def test_me_actions_escaped_tags_and_sub_notices():
    action = twitch.message_from_line(
        "@display-name=fern;color=;emotes= :fern!fern@fern.tmi.twitch.tv PRIVMSG #x :\x01ACTION waves\x01")
    assert action.action and action.text == "waves" and action.user == "fern"
    sub = twitch.message_from_line(
        r"@display-name=moss;msg-id=sub;system-msg=moss\ssubscribed\sat\sTier\s1. :tmi.twitch.tv USERNOTICE #x")
    assert sub.notice and sub.text == "moss subscribed at Tier 1."
    assert twitch.message_from_line(":tmi.twitch.tv 001 justinfan1 :Welcome, GLHF!") is None
    assert twitch.message_from_line("PING :tmi.twitch.tv") is None


def test_channel_from_links_and_names():
    assert twitch.channel_from_text("https://www.twitch.tv/popout/Surakage/chat?popout=") == "surakage"
    assert twitch.channel_from_text("twitch.tv/surakage") == "surakage"
    assert twitch.channel_from_text("#Surakage") == "surakage"
    assert twitch.channel_from_text("http://127.0.0.1:8787/overlay/chat/dock") is None
    assert twitch.channel_from_text("https://dashboard.twitch.tv/popout/u/x/stream-manager/activity-feed") is None


class FakeSocket:
    def __init__(self):
        self.sent = []

    def sendTextMessage(self, line):  # noqa: N802
        self.sent.append(line)


def test_reader_answers_pings_and_reports_deletes(app):
    reader = twitch.TwitchChat()
    reader.socket = FakeSocket()
    got, deleted, cleared = [], [], []
    reader.message.connect(got.append)
    reader.deleted.connect(deleted.append)
    reader.cleared.connect(cleared.append)
    reader._on_text("PING :tmi.twitch.tv\r\n" + PRIVMSG + "\r\n")
    assert reader.socket.sent == ["PONG :tmi.twitch.tv"]
    assert got[0].text == "Kappa Keepo Kappa"
    reader.handle_line("@login=x;target-msg-id=abc :tmi.twitch.tv CLEARMSG #x :bad words")
    reader.handle_line("@target-user-id=42 :tmi.twitch.tv CLEARCHAT #x :someone")
    assert deleted == ["abc"] and cleared == ["42"]
    reader.socket = None


def test_message_html_escapes_and_lifts_dark_names():
    from sprigcast.app import chat_panel

    html = chat_panel.message_html(ChatMessage("twitch", "<b>x</b>", "hi <script> https://sprig.cast/a"))
    assert "<script>" not in html and "&lt;b&gt;" in html and "href='https://sprig.cast/a'" in html
    assert chat_panel.readable_colour("#0000FF", "x") != "#0000ff"  # too dark on the panel: lifted
    assert chat_panel.readable_colour("", "fern") == chat_panel.readable_colour("", "FERN")
    emote_html = chat_panel.message_html(twitch.message_from_line(PRIVMSG))
    assert emote_html.count("<img src='emote:25'") == 2 and "Keepo" not in emote_html.split("title='Keepo'")[0][-5:]


def test_panel_switches_between_link_twitch_and_account(app, monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.chat.youtube import YouTubeChat
    from sprigcast.output import twitch_auth

    started = []
    for cls in (twitch.TwitchChat, YouTubeChat):
        monkeypatch.setattr(cls, "start", lambda self, ch: (started.append((self.platform, ch)),
                                                            setattr(self, "channel", ch)))
    monkeypatch.setattr(chat_panel.ChatPanel, "_show_link",
                        lambda self, url: self.pages.setCurrentWidget(self.web_holder))
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "")
    panel = chat_panel.ChatPanel()
    panel.activate()
    assert panel.pages.currentWidget() is panel.empty

    panel.ask_link()  # a custom link fills this same panel
    panel.link_field.setText("http://127.0.0.1:8787/overlay/chat/dock")
    panel._use_link()
    assert panel.source() == ("link", "http://127.0.0.1:8787/overlay/chat/dock")
    assert panel.pages.currentWidget() is panel.web_holder

    twitch_auth._announce("Surakage")  # connecting Twitch switches chat to your channel
    assert panel.source() == ("chat", {"twitch": "surakage"}) and started[-1] == ("twitch", "surakage")
    assert panel.pages.currentWidget() is panel.view and not panel.view.mixed

    panel.use_link()  # the saved link is one click away
    assert panel.source()[0] == "link"

    panel.ask_names()  # just names: YouTube joins the same chat
    assert panel.name_fields["twitch"].placeholderText() == "surakage (connected)"
    panel.name_fields["youtube"].setText("youtube.com/@SlothBloom")
    panel._use_names()
    assert panel.source() == ("chat", {"twitch": "surakage", "youtube": "@SlothBloom"})
    assert set(panel.readers) == {"twitch", "youtube"} and panel.view.mixed
    # Version 1: logos only (one each, named for screen readers), the channels in the tooltip
    logos = [panel.logos.itemAt(i).widget().accessibleName() for i in range(panel.logos.count())]
    assert logos == ["Twitch", "YouTube"] and "Twitch" in panel.where.toolTip() and "YouTube" in panel.where.toolTip()

    panel.ask_link()  # a pasted YouTube video link reads that stream's chat
    panel.link_field.setText("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    panel._use_link()
    assert panel.source()[1]["youtube"] == "v:dQw4w9WgXcQ"

    panel.ask_names()
    panel.name_fields["youtube"].setText("")
    panel._use_names()
    assert set(panel.readers) == {"twitch"} and not panel.view.mixed  # the others stop

    twitch_auth._announce("")  # disconnecting with no names left falls back to the link
    assert panel.source()[0] == "link"
    texts = [a.text() for a in panel.build_menu().actions() if a.text()]
    assert "Sign In…" in texts and "Channels…" in texts


def test_mixed_lines_carry_a_platform_mark_and_mods_clear_per_platform(app):
    from sprigcast.app import chat_panel

    view = chat_panel.ChatView()
    view.mixed = True
    view.add(ChatMessage("twitch", "a", "hi", user_id="1", id="t1"))
    view.add(ChatMessage("youtube", "b", "yo", user_id="1", id="y1"))
    assert "src='platform:twitch'" in chat_panel.message_html(view.messages[0], True)
    assert "platform:" not in chat_panel.message_html(view.messages[0], False)
    view.remove(user_id="1", platform="youtube")
    assert [m.platform for m in view.messages] == ["twitch"]


def test_old_twitch_channel_setting_carries_over(app):
    from sprigcast.app import chat_panel

    QSettings().setValue(chat_panel.OLD_CHANNEL, "mossfriend")
    assert chat_panel.saved_names() == {"twitch": "mossfriend"}


def test_mentions_stand_out_and_scrolling_up_shows_a_jump_pill(app):
    from sprigcast.app import chat_panel

    assert chat_panel.mentions("hey @Surakage, nice!", frozenset({"surakage"}))
    assert chat_panel.mentions("surakage.", frozenset({"surakage"}))
    assert not chat_panel.mentions("surakage2 hi", frozenset({"surakage"}))
    html = chat_panel.message_html(ChatMessage("twitch", "a", "hi surakage"), names=frozenset({"surakage"}))
    assert chat_panel.theme.SELECT_TEXT in html

    view = chat_panel.ChatView()
    view.resize(300, 200)
    view.show()
    for i in range(60):
        view.add(ChatMessage("twitch", "a", f"line {i}"))
    assert view.document().isEmpty()  # drawn together, a moment later
    view.flush()
    app.processEvents()
    assert not view.jump.isVisible()  # following along: always at the newest line
    view.verticalScrollBar().setValue(0)  # scrolled up to read
    view.add(ChatMessage("twitch", "a", "new one"))
    view.flush()
    assert view.jump.isVisible() and view.verticalScrollBar().value() == 0
    view.jump.click()
    assert not view.jump.isVisible() and view.at_bottom()

    view.names = frozenset({"surakage"})  # a line that mentions you is washed gray (user 2026-12-03), the next one isn't
    view.add(ChatMessage("twitch", "a", "@surakage hi"))
    view.add(ChatMessage("twitch", "a", "plain"))
    view.flush()
    last = view.document().lastBlock()
    # (the line is washed in SELECT_SOFT; a theme where it matched SELECT_BG now keeps each its own value)
    assert last.previous().blockFormat().background().color().name() == chat_panel.theme.SELECT_SOFT
    assert not last.blockFormat().hasProperty(last.blockFormat().Property.BackgroundBrush)


def test_emote_cache_starts_over_instead_of_growing(app, monkeypatch):
    """The page starts over once it has been handed EMOTE_CACHE pictures, and takes the ones still on
    screen from memory, so a start-over downloads nothing (it used to re-request every emote: a 2 s freeze)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImage

    from sprigcast.app import chat_panel

    monkeypatch.setattr(chat_panel, "EMOTE_CACHE", 3)
    fetched = []
    monkeypatch.setattr(chat_panel.ChatView, "_next_fetch", lambda self: fetched.extend(self._queue) or self._queue.clear())
    view = chat_panel.ChatView()
    view.resize(300, 300)
    view.show()
    picture = QImage(22, 22, QImage.Format.Format_ARGB32)
    picture.fill(0xFF00FF00)
    view._pictures["yt-1"] = picture
    view._given = 4  # already past the limit
    view.add(ChatMessage("youtube", "a", "hi ▢", emotes=[(3, 3, "yt-1")], images={"yt-1": "https://yt3.ggpht.com/emoji-1"}))
    view.flush()
    app.processEvents()
    assert view._given <= 1 and view._urls == {"yt-1": "https://yt3.ggpht.com/emoji-1"}
    assert fetched == [] and [m.text for m in view.messages] == ["hi ▢"]
    for i in range(10):  # new pictures wait their turn instead of all being requested at once
        view._fetch(QUrl(f"emote:e{i}"))
    assert len(fetched) == 10 and view._asked >= {f"e{i}" for i in range(10)}


def test_a_long_chat_with_emotes_stays_flat(app, monkeypatch):
    """Qt keeps a little for every emote ever drawn, even once its line has gone, until the page starts over."""
    from PySide6.QtGui import QImage

    from sprigcast.app import chat_panel

    monkeypatch.setattr(chat_panel, "DRAWN_MOST", 40)
    view = chat_panel.ChatView()
    view.document().setMaximumBlockCount(10)
    view.messages = type(view.messages)(maxlen=10)
    view.resize(300, 300)
    view.show()
    view._pictures["25"] = QImage(22, 22, QImage.Format.Format_ARGB32)

    def say(count: int) -> None:
        for n in range(count):
            view.add(ChatMessage("twitch", "a", f"Kappa {n}", emotes=[(0, 4, "25")]))
            view.flush()
            app.processEvents()

    say(200)
    assert len(view.document().allFormats()) < 80  # 200 and more without the start-over
    assert view.messages[-1].text == "Kappa 199" and view.document().blockCount() == 10
    monkeypatch.setattr(chat_panel.ChatView, "at_bottom", lambda self: False)
    begun = view._drawn
    say(60)
    assert view._drawn == begun + 60  # reading further up: the page isn't pulled back to the newest line


def test_emote_downloads_are_queued_a_few_at_a_time(app, monkeypatch):
    from PySide6.QtCore import QUrl

    from sprigcast.app import chat_panel

    view = chat_panel.ChatView()
    asked = []

    class Net:
        def get(self, request):
            asked.append(request.url().toString())

            class Reply:
                class finished:  # noqa: N801
                    @staticmethod
                    def connect(fn):
                        pass
            return Reply()

    view._net = Net()
    for i in range(20):
        view._fetch(QUrl(f"emote:e{i}"))
    assert len(asked) == chat_panel.EMOTE_FETCHES and len(view._queue) == 20 - chat_panel.EMOTE_FETCHES


def test_panel_sleeps_when_taken_off_every_screen(app, monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.output import twitch_auth

    stopped = []
    monkeypatch.setattr(twitch.TwitchChat, "start", lambda self, ch: setattr(self, "channel", ch))
    monkeypatch.setattr(twitch.TwitchChat, "stop", lambda self: stopped.append(self.channel))
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "surakage")
    panel = chat_panel.ChatPanel()
    panel.activate()
    panel.view.add(ChatMessage("twitch", "a", "kept"))
    assert set(panel.readers) == {"twitch"} and panel.view.names == frozenset({"surakage"})
    panel.sleep()
    assert stopped == ["surakage"] and not panel.readers and not panel.active
    panel.activate()  # shown again: reads again, earlier lines still there
    assert set(panel.readers) == {"twitch"} and [m.text for m in panel.view.messages] == ["kept"]


def test_chat_back_on_twitch(app, monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch.TwitchChat, "start", lambda self, ch: setattr(self, "channel", ch))
    sent = []
    monkeypatch.setattr(twitch_auth, "can_send_chat", lambda: True)
    monkeypatch.setattr(twitch_auth, "send_chat", lambda channel, text: sent.append((channel, text)))
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "")
    connects = []
    panel = chat_panel.ChatPanel(lambda: connects.append(1))
    panel.activate()
    assert panel.say_row.isHidden()  # no chat yet: nothing to answer
    twitch_auth._announce("surakage")
    assert not panel.say_row.isHidden() and "surakage" in panel.say.toolTip()
    panel.say.setText("hi chat")
    panel.send()
    for _ in range(50):
        app.processEvents()
        if sent and panel.say.isEnabled():
            break
        import time
        time.sleep(0.01)
    app.processEvents()
    assert sent == [("surakage", "hi chat")] and panel.say.text() == ""

    monkeypatch.setattr(twitch_auth, "can_send_chat", lambda: False)  # connected before sending was asked for
    panel.say.setText("again")
    panel.send()
    assert connects == [1] and len(sent) == 1

    # (user 2026-12-19) a slash command runs through Twitch's own API and never goes into chat as words
    import time

    cleared = []
    monkeypatch.setattr(twitch_auth, "clear_chat", lambda channel: cleared.append(channel))
    panel.say.setText("/clear")
    panel.send()
    for _ in range(50):
        app.processEvents()
        if cleared and panel.say.isEnabled():
            break
        time.sleep(0.01)
    app.processEvents()
    assert cleared == ["surakage"] and len(sent) == 1 and panel.say.text() == ""


def test_send_chat_needs_the_scope_and_finds_the_channel(monkeypatch):
    from sprigcast.output import twitch_auth

    tokens = {"access_token": "t", "refresh_token": "r", "expires_at": 9e12, "login": "surakage",
              "user_id": "42", "scope": ["channel:read:stream_key"]}
    monkeypatch.setattr(twitch_auth, "_load", lambda: tokens)
    with pytest.raises(twitch_auth.TwitchAuthError, match="Reconnect"):
        twitch_auth.send_chat("surakage", "hi")
    tokens["scope"].append(twitch_auth.CHAT_SCOPE)
    posted = []
    monkeypatch.setattr(twitch_auth, "_get", lambda path, token, cid: {"data": [{"id": "99"}]})
    monkeypatch.setattr(twitch_auth, "_post_json",
                        lambda path, body, token, cid: (posted.append(body), {"data": [{"is_sent": True}]})[1])
    twitch_auth.send_chat("surakage", "hi")
    twitch_auth.send_chat("#MossFriend", "yo")
    assert [p["broadcaster_id"] for p in posted] == ["42", "99"] and posted[0]["sender_id"] == "42"
    monkeypatch.setattr(twitch_auth, "_post_json", lambda *a: {"data": [{"is_sent": False,
                                                                         "drop_reason": {"message": "Slow mode"}}]})
    with pytest.raises(twitch_auth.TwitchAuthError, match="Slow mode"):
        twitch_auth.send_chat("surakage", "hi")


def test_a_dropped_chat_says_it_is_reconnecting(app, monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch.TwitchChat, "start", lambda self, ch: setattr(self, "channel", ch))
    monkeypatch.setattr(twitch.TwitchChat, "stop", lambda self: None)
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "surakage")
    panel = chat_panel.ChatPanel()
    panel.activate()
    panel.view.resize(300, 400)
    panel.hub._state("twitch", "connecting")
    assert panel.view.notice.isHidden()  # first connect: nothing has dropped
    panel.hub._state("twitch", "live")
    panel.hub._state("twitch", "offline: network blip")
    assert not panel.view.notice.isHidden() and "Twitch chat reconnecting" in panel.view.notice.text()
    assert "reconnecting" in panel.where.toolTip()
    panel.hub._state("twitch", "connecting")
    assert not panel.view.notice.isHidden()
    panel.hub._state("twitch", "live")
    assert panel.view.notice.isHidden()
    panel.hub._state("twitch", "waiting: stream ended")  # ended, not dropped
    assert panel.view.notice.isHidden()


def test_a_busy_chat_is_drawn_in_batches_and_clears_only_remove_their_lines(app):
    from sprigcast.app import chat_panel

    view = chat_panel.ChatView()
    view.resize(300, 400)
    for i in range(500):  # more than KEEP arrive between two draws
        view.add(ChatMessage("twitch", "a", f"line {i}", id=f"t{i}", user_id=str(i % 7)))
    assert view._flush.isActive() and len(view._pending) == chat_panel.KEEP
    view.flush()
    assert view.document().blockCount() == len(view.messages) == chat_panel.KEEP
    assert view.document().lastBlock().text().endswith("line 499")
    view.remove(platform="twitch", user_id="3")  # a timeout: that user's lines go, the rest stay put
    texts = [view.document().findBlockByNumber(i).text() for i in range(view.document().blockCount())]
    assert len(texts) == len(view.messages) and all(t.endswith(m.text) for t, m in zip(texts, view.messages))
    assert all(m.user_id != "3" for m in view.messages)
    last = view.messages[-1].id
    view.remove(platform="twitch", message_id=last)  # the newest line deleted
    assert view.document().blockCount() == len(view.messages)
    assert view.document().lastBlock().text().endswith(view.messages[-1].text)
    view.add(ChatMessage("twitch", "a", "after"))
    view.remove(platform="twitch", message_id="nope")  # a delete waits for nothing: the batch is drawn first
    assert view.document().lastBlock().text().endswith("after")


def test_signing_in_to_youtube_or_kick_starts_its_chat(app, monkeypatch):
    """A sign-in names the chat (service_signin._name_chat) and the open panel starts reading it at once."""
    from sprigcast.app import chat_panel
    from sprigcast.chat import kick
    from sprigcast.output import service_signin, stream_details

    started = []
    monkeypatch.setattr(kick.KickChat, "start", lambda self, name: (started.append(name), setattr(self, "channel", name)))
    monkeypatch.setattr(kick.KickChat, "stop", lambda self: None)
    QSettings().setValue(chat_panel.SOURCE, "link")
    QSettings().setValue(chat_panel.LINK, "http://127.0.0.1:8787/chat")
    panel = chat_panel.ChatPanel()
    monkeypatch.setattr(panel, "_show_link", lambda url: None)
    panel.activate()
    assert not panel.readers
    QSettings().setValue(stream_details.ACCOUNT_SETTING.format("kick"), "slothbloom")  # what a Kick sign-in does:
    service_signin._name_chat("kick", "slothbloom")  # it remembers the account, then names the chat
    assert set(started) == {"slothbloom"} and set(panel.readers) == {"kick"} and panel.source()[0] == "chat"


def test_an_older_sign_in_names_its_chat_once(app, monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.output import service_signin, stream_details

    QSettings().setValue(stream_details.ACCOUNT_SETTING.format("kick"), "slothbloom")
    QSettings().setValue(stream_details.ACCOUNT_SETTING.format("youtube"), "Sloth Bloom")
    monkeypatch.setattr(stream_details, "access_token", lambda service: "tok")
    monkeypatch.setattr(service_signin, "_youtube_channel", lambda token: {"title": "Sloth Bloom", "customUrl": "@slothbloom"})
    assert service_signin.name_chat_from_sign_in("kick") and service_signin.name_chat_from_sign_in("youtube")
    assert chat_panel.saved_names() == {"kick": "slothbloom", "youtube": "@slothbloom"}
    chat_panel.save_names({})  # you cleared them: they aren't put back
    assert not service_signin.name_chat_from_sign_in("kick") and not service_signin.name_chat_from_sign_in("youtube")
    assert chat_panel.saved_names() == {}


def test_a_cleared_youtube_name_stays_off_after_signing_in_again(app, monkeypatch):
    """(Maple, the Mac 2026-12-22) Clearing the YouTube name in Chat From didn't turn YouTube chat off: the next
    start looked the signed-in channel up again, and so did signing in again. Now it stays off until you type one."""
    from sprigcast.app import chat_panel
    from sprigcast.output import service_signin, stream_details

    QSettings().setValue(stream_details.ACCOUNT_SETTING.format("youtube"), "Sloth Bloom")
    monkeypatch.setattr(stream_details, "access_token", lambda service: "tok")
    monkeypatch.setattr(service_signin, "_youtube_channel", lambda token: {"title": "Sloth Bloom", "customUrl": "@slothbloom"})
    service_signin._name_chat("youtube", "@slothbloom")  # a sign-in names it
    assert chat_panel.saved_names() == {"youtube": "@slothbloom"}
    chat_panel.save_names({})  # cleared in Chat From
    assert not service_signin.name_chat_from_sign_in("youtube")  # the start-up look-up
    service_signin._name_chat("youtube", "@slothbloom")  # signing in again
    assert chat_panel.saved_names() == {}
    chat_panel.save_names({"youtube": "@slothbloom"})  # typed again: on, and sign-ins name it as before
    assert not QSettings().value(service_signin.CHAT_OFF.format("youtube"), False, type=bool)


def test_hidden_accounts_never_show_and_a_line_can_hide_its_sender(app, monkeypatch):
    from PySide6.QtCore import QPoint

    from sprigcast.app import chat_panel
    from sprigcast.chat import hidden
    from sprigcast.chat.feed import FEED
    from sprigcast.output import twitch_auth

    assert hidden.parse("Nightbot, @StreamElements\nnightbot  a b!") == ["nightbot", "streamelements", "a"]
    monkeypatch.setattr(twitch.TwitchChat, "start", lambda self, ch: setattr(self, "channel", ch))
    monkeypatch.setattr(twitch.TwitchChat, "stop", lambda self: None)
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "surakage")
    FEED.clear()
    panel = chat_panel.ChatPanel()
    panel.resize(320, 500)
    panel.show()
    panel.activate()
    for user, text in (("Nightbot", "!commands"), ("fern", "hello"), ("oak", "hi fern")):
        panel.hub._message(ChatMessage("twitch", user, text))
    panel.view.flush()
    app.processEvents()
    assert [m.user for m in panel.view.messages] == ["Nightbot", "fern", "oak"]

    # Right-click the first line: Reply (Twitch, signed in), Hide, Copy
    first = panel.view.document().firstBlock()
    rect = panel.view.document().documentLayout().blockBoundingRect(first)
    message = panel.view.message_at(QPoint(20, int(rect.center().y())))
    assert message is not None and message.user == "Nightbot"
    menu = panel.view.line_menu(message)
    labels = [a.text() for a in menu.actions() if not a.isSeparator() and a.text()]
    assert labels == ["Reply", "Hide", "Copy Message"]
    head = menu.actions()[0].defaultWidget()  # who it is, on top: the logo and the name
    assert "Nightbot" in [label.text() for label in head.findChildren(QLabel)]
    next(a for a in menu.actions() if a.text() == "Reply").trigger()
    assert panel.say.text() == "@Nightbot "
    next(a for a in menu.actions() if a.text() == "Hide").trigger()
    assert [m.user for m in panel.view.messages] == ["fern", "oak"]  # gone from the panel...
    assert [line.message.user for line in FEED.snapshot()[1]] == ["fern", "oak"]  # ...and from chat on your stream
    assert hidden.load() == ["nightbot"]
    panel.hub._message(ChatMessage("kick", "NIGHTBOT", "again"))  # any platform, any capitals
    panel.hub._message(ChatMessage("twitch", "", "Nightbot subscribed", notice=True))  # events still show
    panel.view.flush()
    assert [m.text for m in panel.view.messages] == ["hello", "hi fern", "Nightbot subscribed"]

    # The list in the ⋯ menu: edit it, add the usual bots, take one back out
    assert "Hidden Accounts (1)…" in [a.text() for a in panel.build_menu().actions()]
    panel.ask_hidden()
    assert panel.hidden_field.toPlainText() == "nightbot"
    panel._add_common_bots()
    assert "streamelements" in panel.hidden_field.toPlainText().split("\n")
    panel.hidden_field.setPlainText("oak")
    panel._use_hidden()
    assert hidden.load() == ["oak"] and [m.user for m in panel.view.messages] == ["fern", ""]
    panel.hub._message(ChatMessage("twitch", "Nightbot", "back"))
    panel.view.flush()
    assert panel.view.messages[-1].user == "Nightbot"
    panel.sleep()


# Moderating: timeout, ban, delete, block -------------------------------------------------------------------


def test_twitch_moderation_calls_helix_as_you_and_needs_the_newer_sign_in(monkeypatch):
    from sprigcast.output import twitch_auth

    tokens = {"access_token": "t", "refresh_token": "r", "expires_at": 9e12, "login": "surakage",
              "user_id": "42", "scope": [twitch_auth.CHAT_SCOPE]}
    monkeypatch.setattr(twitch_auth, "_load", lambda: tokens)
    with pytest.raises(twitch_auth.NeedsReconnect):
        twitch_auth.moderate("surakage", "timeout", user_id="7", seconds=600)
    assert all(scope in twitch_auth.SCOPES.split() for scope in twitch_auth.MOD_SCOPES)
    tokens["scope"] += list(twitch_auth.MOD_SCOPES)
    calls = []
    monkeypatch.setattr(twitch_auth, "_get", lambda path, token, cid: {"data": [{"id": "99"}]})
    monkeypatch.setattr(twitch_auth, "_send", lambda method, path, body, token, cid: calls.append((method, path, body)))
    twitch_auth.moderate("surakage", "timeout", user_id="7", seconds=600)
    twitch_auth.moderate("#MossFriend", "ban", user_id="7")
    twitch_auth.moderate("surakage", "delete", message_id="m-1")
    twitch_auth.moderate("surakage", "block", user_id="7")
    assert calls == [
        ("POST", "/moderation/bans?broadcaster_id=42&moderator_id=42", {"data": {"user_id": "7", "duration": 600}}),
        ("POST", "/moderation/bans?broadcaster_id=99&moderator_id=42", {"data": {"user_id": "7"}}),
        ("DELETE", "/moderation/chat?broadcaster_id=42&moderator_id=42&message_id=m-1", None),
        ("PUT", "/users/blocks?target_user_id=7", None),
    ]

    def refused(*a):
        raise PermissionError("token rejected")

    monkeypatch.setattr(twitch_auth, "_send", refused)
    monkeypatch.setattr(twitch_auth, "_refresh", lambda tok, cid: tok)
    with pytest.raises(twitch_auth.NeedsReconnect):  # turned away even after a fresh token: sign in again
        twitch_auth.moderate("surakage", "ban", user_id="7")


def test_youtube_chat_back_posts_in_the_live_videos_chat(monkeypatch):
    """The chat button's YouTube choice (user 2026-12-04: "youtube is connected but that choice isnt there"):
    liveChatMessages.insert with the YouTube sign-in's `youtube` permission, so no new sign-in is needed."""
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    assert "youtube" in moderation.CAN_SAY
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("tok"))
    calls = []

    def yt(token, method, path, body=None):
        calls.append((method, path, body))
        return {"items": [{"liveStreamingDetails": {"activeLiveChatId": "chat-9"}}]} if method == "GET" else {}

    monkeypatch.setattr(sd, "_yt", yt)
    moderation._yt_chats.clear()
    with pytest.raises(moderation.ModerationError):
        moderation.say("youtube", "", "hi")  # the stream's chat isn't found yet
    moderation.say("youtube", "vid1", "hi")
    moderation.say("youtube", "vid1", "x" * 300)
    assert calls[0] == ("GET", "videos?part=liveStreamingDetails&id=vid1", None)  # asked once, then remembered
    assert calls[1] == ("POST", "liveChat/messages?part=snippet", {"snippet": {
        "liveChatId": "chat-9", "type": "textMessageEvent", "textMessageDetails": {"messageText": "hi"}}})
    assert len(calls) == 3 and len(calls[2][2]["snippet"]["textMessageDetails"]["messageText"]) == 200


def test_kick_chat_back_and_bans_use_the_kept_sign_in_once_it_allows_them(monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    allowed = set()
    monkeypatch.setattr(sd, "allowed", lambda service, scope: scope in allowed)
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("tok"))
    calls = []

    def call(method, url, token, body=None, **kw):
        calls.append((method, url.removeprefix(sd.KICK_API), body))
        return {"data": [{"broadcaster_user_id": 77}]} if method == "GET" else {"data": {"is_sent": True}}

    monkeypatch.setattr(sd, "_call", call)
    moderation._kick_ids.clear()
    with pytest.raises(moderation.NeedsAllow) as caught:
        moderation.say("kick", "Moss", "hi")
    assert caught.value.platform == "kick" and not calls
    allowed.update({moderation.KICK_SAY_SCOPE, moderation.KICK_BAN_SCOPE})
    moderation.say("kick", "Moss", "hi")
    moderation.act("kick", "moss", "timeout", user_id="5", seconds=600)
    moderation.act("kick", "moss", "ban", user_id="5")
    assert calls == [
        ("GET", "/channels?slug=moss", None),  # asked once, then remembered
        ("POST", "/chat", {"broadcaster_user_id": 77, "content": "hi", "type": "user"}),
        ("POST", "/moderation/bans", {"broadcaster_user_id": 77, "user_id": 5, "duration": 10}),
        ("POST", "/moderation/bans", {"broadcaster_user_id": 77, "user_id": 5}),
    ]
    with pytest.raises(moderation.ModerationError):
        moderation.act("kick", "moss", "block", user_id="5")  # Kick's API has no block

    def said_no(*a, **kw):
        raise sd._worded("Kick", 403, "")

    monkeypatch.setattr(sd, "_call", said_no)
    with pytest.raises(moderation.ModerationError, match="moderator") as caught:
        moderation.act("kick", "moss", "ban", user_id="5")
    assert not isinstance(caught.value, moderation.NeedsAllow)  # allowed already: it's the channel that said no


def test_kick_sign_in_asks_for_chat_and_moderation_only_once_chosen(app, monkeypatch):
    from sprigcast.output import service_signin, stream_details as sd

    QSettings().setValue(service_signin.KICK_POWERS, False)
    assert service_signin.kick_scopes() == service_signin.KICK_SCOPES
    QSettings().setValue(service_signin.KICK_POWERS, True)
    assert service_signin.kick_scopes().split()[-3:] == [
        "chat:write", "moderation:ban", "moderation:chat_message:manage"]
    service_signin._powers_refused("kick")  # that sign-in didn't finish: the next asks for the usual only
    assert service_signin.kick_scopes() == service_signin.KICK_SCOPES

    kept = {}
    monkeypatch.setattr(sd, "set_key", lambda ref, value: kept.__setitem__(ref, value))
    monkeypatch.setattr(sd, "get_key", lambda ref: kept.get(ref, ""))
    sd.save_tokens("kick", {"access_token": "a", "refresh_token": "r", "scope": "user:read chat:write"}, "moss")
    assert sd.allowed("kick", "chat:write") and not sd.allowed("kick", "moderation:ban")
    QSettings().setValue(sd.ACCOUNT_SETTING.format("kick"), "")


def test_right_click_moderates_where_you_are_signed_in(app, monkeypatch):
    import time

    from sprigcast.app import chat_panel
    from sprigcast.chat import kick, moderation
    from sprigcast.chat.feed import FEED
    from sprigcast.output import stream_details as sd, twitch_auth

    for reader in (twitch.TwitchChat, kick.KickChat):
        monkeypatch.setattr(reader, "start", lambda self, ch: setattr(self, "channel", ch))
        monkeypatch.setattr(reader, "stop", lambda self: None)
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "surakage")
    QSettings().setValue(sd.ACCOUNT_SETTING.format("kick"), "")
    chat_panel.save_names({"kick": "moss"})
    offered = []
    monkeypatch.setattr(chat_panel.ChatPanel, "_offer_allow", lambda self, platform, text: offered.append(platform))
    done = []

    def act(platform, channel, action, **kw):
        if platform == "kick" and action == "ban":
            raise moderation.NeedsAllow("kick", "Sign in to Kick again once to allow this.")
        done.append((platform, channel, action, kw["user_id"], kw["message_id"], kw["seconds"]))

    monkeypatch.setattr(moderation, "act", act)
    FEED.clear()
    panel = chat_panel.ChatPanel()
    panel.resize(320, 500)
    panel.show()
    panel.activate()
    fern = ChatMessage("twitch", "Fern", "spam", id="m1", user_id="7")
    me = ChatMessage("twitch", "Surakage", "hi", id="m2", user_id="42")
    oak = ChatMessage("kick", "Oak", "spam", id="k1", user_id="5")
    for message in (fern, me, oak):
        panel.hub._message(message)
    panel.view.flush()

    def labels(message):
        menu = panel.view.line_menu(message)
        return menu, [a.text() for a in menu.actions() if not a.isSeparator() and a.text()]

    def settle(until):
        for _ in range(200):
            app.processEvents()
            if until():
                break
            time.sleep(0.01)
        app.processEvents()

    menu, names = labels(fern)
    assert names == ["Reply", "Hide", "Copy Message", "Delete Message", "Timeout", "Ban", "Block"]
    assert labels(me)[1] == ["Reply", "Hide", "Copy Message"]  # never yourself
    assert labels(oak)[1] == ["Hide", "Copy Message"]  # not signed in to Kick: nothing to offer there
    timeout = next(a for a in menu.actions() if a.text() == "Timeout").menu()
    assert [a.text() for a in timeout.actions()] == ["1 minute", "10 minutes", "1 hour", "1 day"]
    timeout.actions()[1].trigger()
    settle(lambda: done and fern not in panel.view.messages)
    assert done == [("twitch", "surakage", "timeout", "7", "m1", 600)]
    assert fern not in panel.view.messages and "timed out for 10 minutes" in panel.where.text()
    assert [line.message.user for line in FEED.snapshot()[1]] == ["Surakage", "Oak"]  # off your stream too

    QSettings().setValue(sd.ACCOUNT_SETTING.format("kick"), "moss")
    menu, names = labels(oak)
    assert names == ["Reply", "Hide", "Copy Message", "Timeout", "Ban"]
    ban = next(a for a in menu.actions() if a.text() == "Ban").menu()
    assert [a.text() for a in ban.actions()] == ["Ban for Good"]  # the second step is the "are you sure?"
    ban.actions()[0].trigger()
    settle(lambda: offered)
    assert offered == ["kick"] and oak in panel.view.messages  # an older sign-in: the sign-in is offered instead

    # Writing back: Twitch by default, Kick too once signed in; replying to a line picks that line's chat
    panel._show_say()
    assert panel._say_targets() == [("twitch", "surakage"), ("kick", "moss")] and not panel.say_where.isHidden()
    assert panel._say_target() == ("twitch", "surakage") and panel.say_where.text() == "Twitch"
    panel.reply_to(oak)
    assert panel._say_target() == ("kick", "moss") and panel.say.text() == "@Oak "
    said = []
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text: said.append((platform, channel, text)))
    panel.send()
    settle(lambda: said and panel.say.isEnabled())
    assert said == [("kick", "moss", "@Oak")] and panel.say.text() == ""
    panel._pick_say("twitch")  # (the chat button's menu: All, Twitch, YouTube, Kick)
    assert panel._say_target() == ("twitch", "surakage") and panel.say.placeholderText() == "Message"
    panel._pick_say("all")  # All: one message to each chat you can write in
    assert panel.say_where.text() == "All"
    said.clear()
    monkeypatch.setattr(twitch_auth_mod(), "can_send_chat", lambda: True)
    panel.say.setText("hi all")
    panel.send()
    settle(lambda: len(said) == 2 and panel.say.isEnabled())
    assert said == [("twitch", "surakage", "hi all"), ("kick", "moss", "hi all")]
    panel._pick_say("twitch")
    QSettings().setValue(sd.ACCOUNT_SETTING.format("kick"), "")
    chat_panel.save_names({})
    panel.sleep()


def test_a_saved_chat_link_has_its_browser_made_before_the_window(app, monkeypatch):
    """Made when the link was picked mid-stream, the first web view rebuilt the whole window (it vanished and came
    back) and stopped it 1.3 s (PC, live, 2026-11-21)."""
    from sprigcast.app import chat_panel, custom_docks

    made = []
    monkeypatch.setattr(custom_docks, "web_engine_available", lambda: True)
    monkeypatch.setattr(custom_docks.WebDockBody, "ensure_loaded", lambda self: made.append(self.url))
    assert chat_panel.ChatPanel().web is None and not made  # no link saved: no browser, nothing loaded
    QSettings().setValue(chat_panel.LINK, "https://example.com/chat")
    panel = chat_panel.ChatPanel()
    assert panel.web is not None and made == ["about:blank"]  # the browser, and no page yet
    assert panel.web.parent() is panel.web_holder
    monkeypatch.setenv("SPRIGCAST_CHAT_LINK_LATE", "1")
    assert chat_panel.ChatPanel().web is None


def twitch_auth_mod():
    from sprigcast.output import twitch_auth

    return twitch_auth


def test_a_short_chat_card_lets_the_sloth_step_aside(qapp_or_none=None):
    """Dew, V1 build 5: at 1024 wide and 125% "Chat shows up here" sat on the sloth and Paste a Link was cut."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app import chat_panel

    panel = chat_panel.ChatPanel()
    panel.resize(300, 600)
    panel.show()
    panel.pages.setCurrentWidget(panel.empty)
    page = panel.empty
    page.setFixedSize(300, 420)
    QApplication.processEvents()
    assert not page.sloth.isHidden()  # room for it all
    page.setFixedSize(220, 200)
    QApplication.processEvents()
    assert page.sloth.isHidden()
    for button in page.row._shown():  # both buttons whole and inside the page
        bottom = button.mapTo(page, button.rect().bottomLeft()).y()
        assert bottom <= page.height() and button.width() >= button.sizeHint().width()
    page.setFixedSize(300, 420)
    QApplication.processEvents()
    assert not page.sloth.isHidden()  # and back
