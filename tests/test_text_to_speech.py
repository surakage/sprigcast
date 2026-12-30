"""Text to Speech: what gets read, one line at a time, a backup voice when a service fails, and the grouped form."""

import numpy as np
import pytest

from sprigcast.events import StreamEvent
from sprigcast.store import text_to_speech as tts

DEFAULTS = tts.TextToSpeechSource.defaults


def test_lines_are_cleaned_before_they_are_said():
    s = dict(DEFAULTS)
    assert tts.clean("noooooooo look https://spam.example/x now", s) == "nooo look now"
    assert tts.clean("buy followers at cheap.com", s) == "buy followers at"
    assert tts.clean("!!!! ????", s) == ""
    assert tts.clean("you are a meanie", {**s, "blocked_words": "meanie, other"}) == ""
    assert tts.clean("x " * 300, {**s, "max_letters": 20}) == "x x x x x x x x x x"


def test_chat_command_mode_and_who_may_be_read():
    s = dict(DEFAULTS)
    assert tts.from_chat("!tts hello there", s) == "hello there"
    assert tts.from_chat("hello there", s) is None and tts.from_chat("!tts", s) is None
    every = {**s, "chat_mode": "all"}
    assert tts.from_chat("hello", every) == "hello" and tts.from_chat("!lurk", every) is None
    assert tts.allowed((), "everyone") and not tts.allowed((), "subs")
    assert tts.allowed(("subscriber",), "subs") and not tts.allowed(("subscriber",), "vips")
    assert tts.allowed(("broadcaster",), "mods") and tts.allowed(("moderator",), "vips")


def test_rewards_and_cheers_are_read():
    s = {**DEFAULTS, "reward": "Say It"}
    said = StreamEvent("redeem", "twitch", user="Fern", reward="say it", text="hi all")
    assert tts.from_event(said, s) == "hi all"
    assert tts.from_event(StreamEvent("redeem", "twitch", reward="Hydrate", text="x"), s) is None
    assert tts.from_event(StreamEvent("cheer", "twitch", amount=50, text="small"), s) is None
    assert tts.from_event(StreamEvent("cheer", "twitch", amount=500, text="big one"), s) == "big one"
    assert tts.from_event(StreamEvent("follow", "twitch", text="x"), s) is None


def test_each_viewer_waits_and_their_name_is_said(monkeypatch):
    monkeypatch.setattr(tts, "_LAST", {})
    s = dict(DEFAULTS)
    assert tts.take("hello", "Fern", "twitch:1", s, 0.0) == "Fern says: hello"
    assert tts.take("again", "Fern", "twitch:1", s, 10.0) == ""
    assert tts.take("again", "Fern", "twitch:1", s, 31.0) == "Fern says: again"
    assert tts.take("hi", "Pal", "twitch:2", {**s, "say_name": False}, 31.0) == "hi"


def test_a_service_that_fails_falls_back_to_a_free_voice(monkeypatch):
    calls = []
    monkeypatch.setattr(tts, "speak_system", lambda text, voice, speed: calls.append(voice) or np.zeros((10, 2)))
    samples, by = tts.speak("hello", {**DEFAULTS, "engine": "elevenlabs", "backup_voice": "v1"}, {})
    assert by.startswith("backup (add your key") and calls == ["v1"] and len(samples) == 10
    with pytest.raises(tts.NeedsKey):
        tts.speak("hello", {**DEFAULTS, "engine": "elevenlabs", "backup_on": False}, {})


def test_one_line_at_a_time_through_the_mixer(monkeypatch):
    made = []

    def fake(text, settings, secrets=None):
        made.append(text)
        return np.full((1000, 2), 0.5, dtype=np.float32), "system"

    monkeypatch.setattr(tts, "speak", fake)
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda job, *args, name="": job(*args))
    source = tts.TextToSpeechSource("t-1", dict(DEFAULTS))
    try:
        source.offer("one")
        source.offer("two")
        assert made == ["one"]  # the second waits for the first to be said
        assert source.read_block(600)[0, 0] == pytest.approx(0.5)
        source._next()
        assert made == ["one"]
        source.read_block(600)  # the rest of "one"
        source._next()
        assert made == ["one", "two"]
        source.skip()
        assert not source.read_block(600).any()
    finally:
        source.stop()


def test_amazon_signature_is_the_known_shape():
    import datetime

    when = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    headers = tts._aws_headers("https://polly.us-east-1.amazonaws.com/v1/speech", b"{}", "us-east-1", "AKID",
                               "SECRET", when)
    assert headers["X-Amz-Date"] == "20260101T000000Z"
    assert headers["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=AKID/20260101/us-east-1/polly/aws4_request, "
        "SignedHeaders=content-type;host;x-amz-date, Signature=")


def test_the_form_shows_only_the_picked_services_key():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = tts.TextToSpeechSource
    dialog = SettingsDialog("Text to Speech", dict(DEFAULTS), dict(DEFAULTS), None, cls=cls)
    dialog.show()
    app.processEvents()
    shown = {k for k, row in dialog.rows.items() if not row.isHidden()}  # V1: each row is its own widget
    assert "voice" in shown and not {"elevenlabs_key", "polly_secret", "backup_voice"} & shown
    assert "Your Key" not in dialog.card_frames  # (step page) the key boxes sit in Pick a Voice, shown for paid voices only
    engine = dialog.fields["engine"]
    engine.setCurrentIndex(engine.findData("polly"))
    app.processEvents()
    shown = {k for k, row in dialog.rows.items() if not row.isHidden()}  # V1: each row is its own widget
    assert {"polly_key_id", "polly_secret", "polly_region", "backup_on"} <= shown
    assert "azure_key" not in shown and dialog.values()["voice"] == "Joanna"
    dialog.close()


def test_it_uses_the_picked_reward(monkeypatch):
    """User 2026-12-08: the reward is picked from the ones made in Tools > Rewards, never made by the plugin."""
    from sprigcast import community
    from sprigcast.output import twitch_auth

    asked = []
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    monkeypatch.setattr(twitch_auth, "make_reward", lambda title, cost, prompt="", **kw: asked.append(
        (title, cost, kw.get("ask_text"))) or "tts-1")
    monkeypatch.setattr(community, "twitch_call", lambda job, *a: job(*a))
    monkeypatch.setattr(community, "_remember", lambda *a: None)
    monkeypatch.setattr(community, "_remembered", lambda key, account=None: {})
    reward = community.OwnReward(tts.REWARD_TITLE, 300, key="text_to_speech", ask_text=True)
    monkeypatch.setattr(tts, "REWARD", reward)

    class Fake:
        settings = {**DEFAULTS, "reward_cost": 450, "reward_id": "tts-1"}

    monkeypatch.setattr(tts, "_SOURCES", {Fake()})
    tts._REWARD_LOOK[0] = -1e9
    tts._keep_reward(now=0.0)
    assert asked == [] and reward.id == "tts-1"
    # redeemed under any name it has on Twitch now: read, since it's ours by id
    said = StreamEvent("redeem", "twitch", user="Fern", reward="Renamed", reward_id="tts-1", text="hi all")
    assert tts.from_event(said, DEFAULTS) == "hi all"
    assert tts.from_event(said, {**DEFAULTS, "reward_on": False}) is None
    # Make My Reward off: only a reward of the typed name is read
    assert tts.from_event(said, {**DEFAULTS, "make_reward": False, "reward": "Say It"}) is None
