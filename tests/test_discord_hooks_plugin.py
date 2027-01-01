"""The Discord store plugin (user 2027-01-01: "a simple plugin that allows you to set web hooks for chat to show up in
discord or clips to show up along with screenshots", "when you are going live ... sends a message with your channel
links for twitch, youtube, kick and tiktok", "only work if they have them linked otherwise those options are hidden")."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication

from sprigcast import plugin_hooks
from sprigcast.chat import ChatMessage
from sprigcast.store import discord_hooks as dh

HOOK = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(dh, "_file", lambda: tmp_path / "discord.json")
    dh._SAVED.clear()
    dh.SECRET_CACHE.clear()
    dh.SECRET_CACHE.update({k: HOOK for k in dh.HOOKS})
    sent = []
    monkeypatch.setattr(dh.SENDER, "send", lambda post: sent.append(post) or True)
    dh.LIVE.__init__()
    dh.CHAT.__init__()
    live = {"since": None}
    monkeypatch.setattr(dh, "live_for_viewers", lambda: live["since"])
    monkeypatch.setattr(dh, "channel_links", lambda: {"twitch": "https://twitch.tv/suraruisuh",
                                                      "kick": "https://kick.com/suraruisuh"})
    about = {"name": "Suraruisuh", "title": "Cozy garden day", "game": "Stardew Valley"}
    monkeypatch.setattr(dh, "stream_about", lambda links=None: dict(about))
    yield SimpleNamespace(sent=sent, live=live, path=tmp_path / "discord.json", about=about)
    dh.SECRET_CACHE.clear()


def test_it_is_a_tool_plugin_in_the_store():
    from sprigcast import plugin_store

    plugin = next(p for p in plugin_store.catalog() if p.id == "discord_hooks")
    assert plugin.name == "Discord" and plugin.adds == "Tool"
    assert plugin_store.needs_sign_in(plugin.platforms) == "" or not plugin.sign_in  # never greyed for a sign-in


def test_only_a_discord_webhook_address_is_used():
    assert dh.WEBHOOK.match(HOOK)
    assert dh.WEBHOOK.match("https://discordapp.com/api/webhooks/123456789012345678/" + "b" * 68)
    for bad in ("https://evil.example/api/webhooks/1234567/" + "a" * 68, "http://discord.com/api/webhooks/123456/x",
                "https://discord.com/api/webhooks/123456789/short", ""):
        assert not dh.WEBHOOK.match(bad)


def test_going_live_posts_once_with_the_linked_channels_and_says_when_it_ends(plugin):
    dh.save({"live_words": "{name} is live: {title} ({game})", "live_ping": "role", "live_role": "987654321"})
    plugin.live["since"] = 100.0
    dh.LIVE.look(dh.settings(), now=105.0)
    dh.LIVE.look(dh.settings(), now=106.0)  # still the same stream: no second post
    assert len(plugin.sent) == 1
    post = plugin.sent[0]
    assert post.make() == ("<@&987654321> Suraruisuh is live: Cozy garden day (Stardew Valley)\n"
                           "Twitch: https://twitch.tv/suraruisuh\nKick: https://kick.com/suraruisuh")
    assert post.mentions == {"parse": [], "roles": ["987654321"]}
    post.done({"id": "55"})
    plugin.live["since"] = None
    dh.LIVE.look(dh.settings(), now=100.0 + 2 * 3600 + 14 * 60)
    end = plugin.sent[1]
    assert end.edit == "55" and end.text.endswith("Stream ended · 2h 14m") and end.mentions == {"parse": []}


def test_a_link_switched_off_is_left_out_and_no_ping_pings_no_one(plugin):
    text, mentions = dh.live_text({**dh.DiscordHooks.defaults, "kick_link": False})
    assert "kick.com" not in text and "twitch.tv" in text and mentions == {"parse": []}


def test_no_post_for_a_stream_already_running_when_it_started(plugin):
    plugin.live["since"] = 100.0
    dh.LIVE.look(dh.settings(), now=100.0 + dh.LATE_S + 1)
    assert plugin.sent == []


def test_link_rows_show_only_for_linked_platforms_even_with_none_signed_in(monkeypatch):
    from sprigcast.app import shown_places

    keys = list(dh.DiscordHooks.defaults)
    monkeypatch.setattr(dh, "channel_links", dict)
    assert shown_places.away(dh.DiscordHooks, keys) == {"twitch_link", "youtube_link", "kick_link", "tiktok_link",
                                                         "twitch_clips", "twitch_picture"}  # (Twitch only)
    monkeypatch.setattr(dh, "channel_links", lambda: {"twitch": "https://twitch.tv/x"})
    assert shown_places.away(dh.DiscordHooks, keys) == {"youtube_link", "kick_link", "tiktok_link"}
    assert shown_places.sign_in_for(dh.DiscordHooks) == ()


def _feed_line(feed, text, user="sloth", **more):
    feed.push(ChatMessage(platform="twitch", user=user, text=text, **more))


def test_chat_goes_a_few_lines_at_a_time_with_no_pings_and_no_old_lines(plugin, monkeypatch):
    from sprigcast.chat import feed as feed_module

    feed = feed_module.Feed()
    monkeypatch.setattr(feed_module, "FEED", feed)
    dh.save({"chat_on": True})
    plugin.live["since"] = 1.0
    _feed_line(feed, "said before SprigCast looked")
    dh.CHAT.look(dh.settings(), now=10.0)
    assert plugin.sent == []
    _feed_line(feed, "hi @everyone **bold**", user="a_b")
    _feed_line(feed, "!lurk")
    _feed_line(feed, "raid!", notice=True, kind="Raid")
    dh.CHAT.look(dh.settings(), now=20.0)
    assert [p.text for p in plugin.sent] == [r"Twitch · **a\_b**: hi @everyone \*\*bold\*\*"]
    assert plugin.sent[0].mentions == {"parse": []}
    _feed_line(feed, "too soon")
    dh.CHAT.look(dh.settings(), now=21.0)
    assert len(plugin.sent) == 1
    dh.CHAT.look(dh.settings(), now=22.5)
    assert plugin.sent[-1].text.endswith("too soon")


def test_chat_waits_for_live_unless_told(plugin, monkeypatch):
    from sprigcast.chat import feed as feed_module

    feed = feed_module.Feed()
    monkeypatch.setattr(feed_module, "FEED", feed)
    dh.save({"chat_on": True})
    dh.CHAT.look(dh.settings(), now=1.0)
    _feed_line(feed, "off air")
    dh.CHAT.look(dh.settings(), now=5.0)
    assert plugin.sent == []
    dh.save({"chat_live_only": False})
    _feed_line(feed, "now it goes")
    dh.CHAT.look(dh.settings(), now=9.0)
    assert [p.text for p in plugin.sent] == ["Twitch · **sloth**: now it goes"]


def test_a_long_chat_is_split_at_discords_longest_message():
    lines = ["x" * 900] * 5
    first, rest = dh.Chat.take(lines)
    assert len(first) <= dh.TEXT_MAX and len(rest) == 3


def test_clips_and_screenshots_go_as_files_and_a_big_clip_as_its_name(plugin, tmp_path, monkeypatch):
    small, big, shot = tmp_path / "clip.mp4", tmp_path / "huge.mp4", tmp_path / "shot.png"
    small.write_bytes(b"1" * 10)
    big.write_bytes(b"1" * 20)
    shot.write_bytes(b"png")
    monkeypatch.setattr(dh, "FILE_MAX", 15)
    plugin_hooks.clip_saved(None, [small, tmp_path / "vertical.mp4"])
    plugin_hooks.clip_saved(None, [big])
    plugin_hooks.screenshot_taken(None, [{"shape": "horizontal", "path": str(shot), "image": None}])
    clip, huge, screenshot = plugin.sent
    assert clip.files == [small]
    assert huge.files == [] and "huge.mp4" in huge.text
    assert screenshot.files == [shot]


def test_nothing_goes_while_switched_off_or_with_no_channel(plugin, tmp_path):
    shot = tmp_path / "shot.png"
    shot.write_bytes(b"png")
    dh.save({"on": False})
    plugin_hooks.screenshot_taken(None, [{"shape": "horizontal", "path": str(shot), "image": None}])
    dh.save({"on": True})
    dh.SECRET_CACHE["media_hook"] = ""
    plugin_hooks.screenshot_taken(None, [{"shape": "horizontal", "path": str(shot), "image": None}])
    assert plugin.sent == []


def test_the_webhook_never_lands_in_its_settings_file_or_the_log(plugin, caplog):
    caplog.set_level("INFO")
    dh.save({"chat_on": True, "chat_hook": HOOK})
    assert HOOK not in plugin.path.read_text("utf-8")
    assert "chat_hook" not in json.loads(plugin.path.read_text("utf-8"))
    assert HOOK not in caplog.text and "a" * 68 not in caplog.text


def test_discord_limits_are_waited_out_and_a_too_big_file_becomes_words(monkeypatch, tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"1")
    answers = [(429, {"retry_after": 0.01}, 0.01), (413, {}, 0.0), (200, {"id": "9"}, 0.0)]
    seen = []
    monkeypatch.setattr(dh, "_request", lambda post: seen.append(post) or answers.pop(0))
    monkeypatch.setattr(dh.time, "sleep", lambda s: None)
    found = dh.Sender().deliver(dh.Post("a clip", HOOK, "🎬 New clip", files=[clip]))
    assert found == {"id": "9"}
    assert seen[-1].files == [] and "clip.mp4" in seen[-1].text


def test_the_settings_page_opens_with_its_three_steps(plugin):
    from sprigcast.app.settings_dialog import SettingsDialog

    tool = dh.DiscordHooks
    dialog = SettingsDialog("Discord", tool.defaults, {**tool.defaults, **tool.load_settings()}, None, cls=tool)
    assert set(dialog.secret_fields) == set(dh.HOOKS)
    assert all(box.echoMode() == box.EchoMode.Password for box in dialog.secret_fields.values())
    dialog.deleteLater()


def test_the_channel_links_come_from_the_sign_ins(monkeypatch):
    from sprigcast.app import chat_panel
    from sprigcast.output import stream_details

    accounts = {"twitch": "suraruisuh", "youtube": "SlothBloom", "kick": "suraruisuh", "tiktok": "Sura (@suraruisuh)"}
    monkeypatch.setattr(stream_details, "account", lambda p: accounts.get(p, ""))
    monkeypatch.setattr(chat_panel, "saved_names", lambda: {"youtube": "@slothbloom"})
    links = dh.channel_links()
    assert links == {"twitch": "https://twitch.tv/suraruisuh", "youtube": "https://youtube.com/@slothbloom/live",
                     "kick": "https://kick.com/suraruisuh", "tiktok": "https://www.tiktok.com/@suraruisuh/live"}
    accounts.clear()
    assert dh.channel_links() == {}



def test_fill_ins_fill_and_an_unknown_one_goes_quietly():
    assert dh.fill("{name} is live! {title}", {"name": "Sura"}) == "Sura is live!"
    assert dh.fill("Live: {title}", {}) == "Live"
    assert dh.fill("{nope} stays", {}) == "{nope} stays"
    assert dh.fill("🎬 {clipper} clipped {title}", {"clipper": "Bob", "title": "GG"}) == "🎬 Bob clipped GG"


def test_a_new_title_or_game_updates_the_post_and_nothing_new_sends_nothing(plugin):
    dh.save({"live_words": "{title}", "twitch_picture": False})
    plugin.live["since"] = 100.0
    dh.LIVE.look(dh.settings(), now=100.0)
    plugin.sent[0].make()
    plugin.sent[0].done({"id": "77"})
    dh.LIVE.look(dh.settings(), now=100.0 + dh.UPDATE_EVERY_S + 1)
    same = plugin.sent[1]
    assert same.edit == "77" and same.make() is None
    same.done(None)
    plugin.about["title"] = "Boss fight!"
    dh.LIVE.look(dh.settings(), now=100.0 + 2 * dh.UPDATE_EVERY_S + 2)
    assert plugin.sent[2].make().startswith("Boss fight!")
    dh.save({"live_update": False})
    plugin.sent[2].done(None)
    dh.LIVE.look(dh.settings(), now=100.0 + 4 * dh.UPDATE_EVERY_S)
    assert len(plugin.sent) == 3


def test_bots_are_left_out_of_chat(plugin, monkeypatch):
    from sprigcast import ignored

    monkeypatch.setattr(ignored, "bot_names", lambda now=None: {"twitch": "sprigbot"})
    values = {**dh.DiscordHooks.defaults}
    line = lambda user, **more: ChatMessage(platform="twitch", user=user, text="hello", **more)  # noqa: E731
    assert not dh.Chat.wanted(line("Nightbot"), values)
    assert not dh.Chat.wanted(line("SprigBot"), values)
    assert not dh.Chat.wanted(line("someone", ignored="listed"), values)
    assert dh.Chat.wanted(line("me", ignored="own"), values)
    assert dh.Chat.wanted(line("Nightbot"), {**values, "chat_skip_bots": False})


def test_viewers_twitch_clips_made_while_live_post_once_with_who_made_them(plugin, monkeypatch):
    from sprigcast.output import twitch_auth

    rows = [{"id": "a", "url": "https://clips.twitch.tv/a", "creator_name": "LeafFan", "title": "What a catch",
             "created_at": "2027-01-01T02:00:00Z"},
            {"id": "b", "url": "https://clips.twitch.tv/b", "creator_name": "Nightbot", "title": "auto",
             "created_at": "2027-01-01T02:01:00Z"}]
    asked = []
    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for, **k: asked.append(path_for("42")) or {"data": rows})
    clips = dh.TwitchClips()
    clips._ask(dh.settings(), HOOK, 1_798_768_800.0)
    clips._ask(dh.settings(), HOOK, 1_798_768_800.0)  # asked again: nothing twice
    assert [p.text for p in plugin.sent] == ["🎬 LeafFan clipped What a catch\nhttps://clips.twitch.tv/a"]
    assert asked[0].startswith("/clips?broadcaster_id=42&started_at=2027-01-01T")


def test_twitch_clips_are_only_looked_for_while_live_and_with_twitch_linked(plugin, monkeypatch):
    started = []
    monkeypatch.setattr(dh.threading, "Thread", lambda **k: SimpleNamespace(start=lambda: started.append(k)))
    clips = dh.TwitchClips()
    clips.look(dh.settings(), now=50.0)
    assert started == []
    plugin.live["since"] = 40.0
    clips.look(dh.settings(), now=50.0)
    clips.look(dh.settings(), now=60.0)  # once a minute
    assert len(started) == 1
    monkeypatch.setattr(dh, "channel_links", lambda: {"kick": "https://kick.com/x"})
    clips.asking = False
    clips.look(dh.settings(), now=200.0)
    assert len(started) == 1


def _event(kind, user="LeafFan", **more):
    return ChatMessage(platform="twitch", user=user, text="", notice=True, kind=kind, **more)


def test_alerts_go_a_few_at_a_time_and_five_gift_subs_are_one_line(plugin):
    dh.ALERTS.__init__()
    dh.RECAP.__init__()
    dh.save({"alerts_on": True})
    plugin.live["since"] = 1.0
    for _ in range(5):
        dh.on_event(None, _event("Gift Subs", count=1))
    dh.on_event(None, _event("Raid", user="OtterPal"))
    dh.on_event(None, _event("Follow"))  # Follows are off at first
    dh.ALERTS.flush(HOOK, "alerts", now=10.0)
    assert [p.text for p in plugin.sent] == ["⭐ Twitch · **LeafFan** · Gift Subs · 5\n🚀 Twitch · **OtterPal** · Raid"]
    assert plugin.sent[0].mentions == {"parse": []}
    assert dh.RECAP.counts == {"subs": 5, "raids": 1, "follows": 1}


def test_no_alerts_off_air_or_switched_off(plugin):
    dh.ALERTS.__init__()
    dh.on_event(None, _event("Raid"))
    plugin.live["since"] = 1.0
    dh.on_event(None, _event("Raid"))  # Alerts off at first
    dh.ALERTS.flush(HOOK, "alerts", now=10.0)
    assert plugin.sent == []


def test_the_recap_is_posted_once_when_the_stream_ends(plugin):
    dh.RECAP.__init__()
    dh.save({"recap_on": True, "live_on": False})
    plugin.live["since"] = 100.0
    dh.LIVE.look(dh.settings(), now=100.0)
    dh.RECAP.add("chat", 532)
    dh.RECAP.add("follows", 14)
    dh.RECAP.add("clips")
    plugin.live["since"] = None
    dh.LIVE.look(dh.settings(), now=100.0 + 2 * 3600 + 14 * 60)
    dh.LIVE.look(dh.settings(), now=100.0 + 3 * 3600)
    assert [p.what for p in plugin.sent] == ["the stream recap"]
    assert plugin.sent[0].text == "📋 **Stream recap** · 2h 14m\n532 chat messages · 14 new followers · 1 clip"


def test_mod_actions_reach_the_mod_log_channel(plugin):
    from sprigcast.chat import mod_log

    dh.MODS.__init__()
    dh.save({"mod_on": True})
    monkey_log = mod_log.ModLog(path=None)
    mod_log._ONE["it"] = monkey_log
    try:
        mod_log.note("timeout", "twitch", user="spam_bot", why="Scam Links", seconds=600)
    finally:
        mod_log._ONE.pop("it", None)
    dh.MODS.flush(HOOK, "mod actions", now=10.0)
    assert [p.text for p in plugin.sent] == [r"🛡️ Twitch · **spam\_bot** · timeout 600s · Scam Links · by Auto Mod"]


def test_each_step_opens_on_one_switch_and_the_rest_waits_until_it_is_on():
    rules = dh.DiscordHooks.shows_when
    for title, keys in dh.DiscordHooks.steps:
        hidden = [k for k in keys if k in rules]
        assert hidden, title
        assert all(k in rules or k.endswith("_on") or k in ("twitch_clips", "shots_on") for k in keys), title
    assert {k for k in dh.HOOKS} <= set(rules)


def test_the_stream_preview_is_added_once_five_minutes_in(plugin):
    plugin.live["since"] = 100.0
    dh.LIVE.look(dh.settings(), now=100.0)
    plugin.sent[0].make()
    plugin.sent[0].done({"id": "55"})
    dh.LIVE.look(dh.settings(), now=100.0 + 60)
    assert len(plugin.sent) == 1  # grey on Twitch for the first minutes
    dh.LIVE.look(dh.settings(), now=100.0 + dh.PICTURE_AFTER_S)
    dh.LIVE.look(dh.settings(), now=100.0 + dh.PICTURE_AFTER_S + 1)
    assert [p.what for p in plugin.sent][:2] == ["the going-live post", "the going-live post's picture"]
    picture = plugin.sent[1]
    assert picture.edit == "55" and picture.text == dh.LIVE.text
    assert picture.embeds[0]["image"]["url"].startswith(
        "https://static-cdn.jtvnw.net/previews-ttv/live_user_suraruisuh-1280x720.jpg?t=")
    assert dh.stream_picture({"kick": "https://kick.com/x"}) == ""


def test_the_recap_links_the_twitch_vod(plugin, monkeypatch):
    from sprigcast.output import twitch_auth

    began = 1_800_000_000
    made = dh.time.strftime("%Y-%m-%dT%H:%M:%SZ", dh.time.gmtime(began + 5))
    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for: {"data": [
        {"url": "https://www.twitch.tv/videos/123", "created_at": made}]})
    assert dh.last_vod(began) == "▶️ https://www.twitch.tv/videos/123"
    assert dh.last_vod(began + 3600) == ""  # an older stream's
    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for: (_ for _ in ()).throw(OSError()))
    assert dh.last_vod(began) == ""
    dh.RECAP.__init__()
    dh.save({"recap_on": True})
    dh.RECAP.finish(dh.settings(), 60)
    assert plugin.sent[0].make is not None


def test_each_channel_row_has_test_and_connect(plugin, qapp, monkeypatch):
    from sprigcast.app.settings_dialog import SettingsDialog

    tool = dh.DiscordHooks
    dialog = SettingsDialog("Discord", tool.defaults, dict(tool.defaults), None, cls=tool)
    told = []
    monkeypatch.setattr(dh, "_tell", lambda _d, words: told.append(words))
    try:
        dh.send_test("live_hook", dialog)
        assert told == ["Connect a channel first."] and plugin.sent == []
        dialog.secret_fields["live_hook"].setText(HOOK)
        dh.send_test("live_hook", dialog)
        assert plugin.sent[0].hook == HOOK and "Going Live" in plugin.sent[0].text
    finally:
        dialog.deleteLater()
    assert all(words == ("Test", "Connect") for _n, words, _f in tool.row_buttons.values())
