"""The Chat Bot's command actions (chat_actions.py): !so, !clip, !marker, and !timeout / !ban on every place at once."""

import logging

import pytest

from sprigcast import chat_actions
from sprigcast.chat import ChatMessage, to_apps


def _line(text="!x", platform="twitch", user="ModPerson", user_id="m1", badges=("moderator",)):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, id="1", badges=badges)


@pytest.fixture
def seen(monkeypatch):
    monkeypatch.setattr(to_apps, "SEEN", {})
    hub = type("Hub", (), {"names": lambda self: {"twitch": "mychan", "kick": "mychan"}, "readers": {
        "youtube": type("R", (), {"video": "vid1"})()}})()
    monkeypatch.setattr(to_apps, "HUB", hub)

    def chatted(platform, user, user_id, badges=()):
        to_apps.SEEN[(platform, user.lower())] = (user_id, tuple(badges))

    return chatted


def test_one_ban_hits_every_place_the_name_chatted(seen, monkeypatch, caplog):
    from sprigcast.chat import moderation

    seen("twitch", "Spammer", "t9")
    seen("kick", "spammer", "k9")
    seen("youtube", "Spammer", "UCyt")
    calls = []
    monkeypatch.setattr(moderation, "act", lambda p, c, a, **k: calls.append((p, c, a, k["user_id"], k["seconds"])))
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: pytest.fail("seen on Twitch already"))
    with caplog.at_level(logging.INFO):
        assert chat_actions.ban(_line(), ["@Spammer"]) is None
    assert sorted(calls) == [("kick", "mychan", "ban", "k9", 0), ("twitch", "mychan", "ban", "t9", 0),
                             ("youtube", "vid1", "ban", "UCyt", 0)]
    assert "Spammer" not in caplog.text and "chat bot: ban done on" in caplog.text


def test_timeout_seconds_default_to_600_and_twitch_is_found_by_name(seen, monkeypatch):
    from sprigcast.chat import moderation

    calls = []
    monkeypatch.setattr(moderation, "act", lambda p, c, a, **k: calls.append((p, a, k["seconds"])))
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: "t5")
    chat_actions.timeout(_line(), ["someone"])
    chat_actions.timeout(_line(), ["someone", "30"])
    chat_actions.timeout(_line(), ["someone", "soon"])
    assert calls == [("twitch", "timeout", 600), ("twitch", "timeout", 30), ("twitch", "timeout", 600)]


def test_never_the_owner_a_moderator_yourself_or_nobody(seen, monkeypatch):
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: "")
    seen("twitch", "OtherMod", "t2", ("moderator",))
    with pytest.raises(chat_actions.ActionError, match="owner or a moderator"):
        chat_actions.ban(_line(), ["OtherMod"])
    with pytest.raises(chat_actions.ActionError, match="That's you"):
        chat_actions.ban(_line(), ["modperson"])
    with pytest.raises(chat_actions.ActionError, match="Say who"):
        chat_actions.ban(_line(), [])
    with pytest.raises(chat_actions.ActionError, match="hasn't seen"):
        chat_actions.ban(_line(), ["ghost"])


def test_a_place_that_refuses_is_said_and_the_others_still_go(seen, monkeypatch):
    from sprigcast.chat import moderation

    seen("twitch", "x", "t1")
    seen("kick", "x", "k1")

    def act(platform, channel, action, **k):
        if platform == "kick":
            raise moderation.ModerationError("Sign in to Kick again.")

    monkeypatch.setattr(moderation, "act", act)
    assert chat_actions.ban(_line(), ["x"]) == "Done on Twitch; Kick: Sign in to Kick again."


def test_shoutout_on_twitch_only(monkeypatch):
    from sprigcast.output import twitch_auth

    sent = []
    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for, **k: {"data": [{"id": "77"}]})
    monkeypatch.setattr(twitch_auth, "helix_send", lambda m, path_for, body, scope=None: sent.append(
        (m, path_for("11"), scope)))
    assert chat_actions.shoutout(_line(), ["@Friend"]) is None
    assert sent == [("POST", "/chat/shoutouts?from_broadcaster_id=11&to_broadcaster_id=77&moderator_id=11",
                     "moderator:manage:shoutouts")]
    assert chat_actions.shoutout(_line(platform="kick"), ["Friend"]) is None and len(sent) == 1

    def old_sign_in(*a, **k):
        raise twitch_auth.MissingScope("x")

    monkeypatch.setattr(twitch_auth, "helix_send", old_sign_in)
    with pytest.raises(chat_actions.ActionError, match="connected again"):
        chat_actions.shoutout(_line(), ["Friend"])


def test_clip_and_marker_use_the_control_api(monkeypatch):
    asked = []

    def run(name, data):
        asked.append((name, data))
        return {"clip": True} if name == "clip.save" else {"ok": True}

    monkeypatch.setattr(chat_actions, "_api_run", run)
    assert chat_actions.clip(_line(), []) is None
    assert chat_actions.marker(_line(), ["big", "play"]) is None
    assert chat_actions.marker(_line(), []) is None
    assert asked == [("clip.save", {}), ("stream.marker", {"label": "big play"}),
                     ("stream.marker", {"label": "Marked by ModPerson"})]
    monkeypatch.setattr(chat_actions, "_api_run", lambda n, d: {"clip": False, "started": True})
    with pytest.raises(chat_actions.ActionError, match="starting now"):
        chat_actions.clip(_line(), [])


def test_chat_remembers_who_wrote_where():
    hub = type("Hub", (), {})()
    for name in ("message", "deleted", "cleared", "changed"):
        setattr(hub, name, type("Sig", (), {"connect": lambda self, f: None})())
    apps = to_apps.ChatToApps(hub, lambda *a: None)
    to_apps.SEEN.clear()
    apps._message(ChatMessage(platform="kick", user="@Viewer", text="hi", user_id="k3", id="9"))
    assert to_apps.seen("viewer") == {"kick": ("k3", ())}


def test_a_worker_runs_its_job_on_the_window_thread():
    import threading
    import time

    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    seen_thread = {}

    def worker():
        seen_thread["value"] = chat_actions._on_window(lambda: QThread.currentThread() is app.thread())

    t = threading.Thread(target=worker)
    t.start()
    end = time.monotonic() + 5
    while t.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    t.join(1)
    assert seen_thread == {"value": True}
