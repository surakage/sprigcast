"""Bits pictures in chat (user 2026-12-11): Twitch's cheer words drawn as its pictures, the amount kept as words."""

from sprigcast.chat import to_apps
from sprigcast.chat.twitch import CHEER_URL, cheer_emotes, message_from_line


def test_cheer_words_become_their_tier_picture():
    emotes, images = cheer_emotes("Cheer100 hype Kappa5000 cheer1 notacheer50 Cheer0")
    assert [(s, e) for s, e, _ in emotes] == [(0, 4), (14, 18), (24, 28)]
    assert [k for _s, _e, k in emotes] == ["cheer-cheer-100", "cheer-kappa-5000", "cheer-cheer-1"]
    assert images["cheer-kappa-5000"] == CHEER_URL.format(prefix="kappa", tier=5000)
    assert cheer_emotes("Cheer250")[0][0][2] == "cheer-cheer-100"  # the tier at or under the amount


def test_a_cheer_line_carries_the_pictures_to_the_panel_overlays_and_phone():
    line = ("@bits=100;display-name=Leaf;emotes=;id=m1;user-id=7 :leaf!leaf@leaf.tmi.twitch.tv PRIVMSG #chan "
            ":Cheer100 great stream")
    message = message_from_line(line)
    assert message.kind == "Cheer" and message.emotes == [(0, 4, "cheer-cheer-100")]
    assert to_apps.parts(message)[:2] == [
        {"emote": "Cheer", "url": CHEER_URL.format(prefix="cheer", tier=100), "w": to_apps.EMOTE_H,
         "h": to_apps.EMOTE_H},
        {"text": "100 great stream"}]
    plain = message_from_line(line.replace("@bits=100;", "@"))
    assert plain.emotes == []  # only a real cheer: "Cheer100" typed without bits stays words


def test_plugins_share_one_chat_link_per_channel(monkeypatch):
    """Maple, Mac build 9: each Twitch chat drop was logged twice: plugins (raid clips, raid picks) each had their
    own link to the same chat. listen() shares one per channel; the last unlisten closes it."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.chat import twitch

    QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(twitch.TwitchChat, "start", lambda self, channel: opened.append(channel))
    monkeypatch.setattr(twitch.TwitchChat, "stop", lambda self: opened.append("stop"))
    heard_a, heard_b = [], []
    a = twitch.listen("#Streamer", heard_a.append)
    b = twitch.listen("streamer", heard_b.append)
    assert opened == ["streamer"]
    twitch._listening["streamer"][0].message.emit("hi")
    assert heard_a == heard_b == ["hi"]
    twitch.unlisten(a)
    assert opened == ["streamer"]
    twitch.unlisten(b)
    assert opened == ["streamer", "stop"] and "streamer" not in twitch._listening
