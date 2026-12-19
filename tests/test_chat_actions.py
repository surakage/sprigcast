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
    monkeypatch.setattr(chat_actions, "_twitch_mod", lambda user_id, name: False)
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


def test_a_name_seen_elsewhere_is_never_looked_up_on_twitch(seen, monkeypatch):
    """"!ban sam" for a Sam seen only on YouTube left a different Twitch account called sam alone."""
    from sprigcast.chat import moderation

    seen("youtube", "Sam", "UCsam")
    calls = []
    monkeypatch.setattr(moderation, "act", lambda p, c, a, **k: calls.append((p, k["user_id"])))
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: pytest.fail("Sam chatted on YouTube only"))
    assert chat_actions.ban(_line(), ["sam"]) is None
    assert calls == [("youtube", "UCsam")]


def test_twitch_is_looked_up_only_for_a_command_asked_on_twitch(seen, monkeypatch):
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: pytest.fail("asked on YouTube"))
    with pytest.raises(chat_actions.ActionError, match="hasn't seen"):
        chat_actions.ban(_line(platform="youtube", user_id="UCmod"), ["ghost"])


def test_a_twitch_account_found_by_name_is_checked_for_moderator_first(seen, monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(moderation, "act", lambda *a, **k: pytest.fail("a moderator, or unchecked"))
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: "t7")
    monkeypatch.setattr(twitch_auth, "_load", lambda: {"user_id": "me1"})
    monkeypatch.setattr(twitch_auth, "moderator_ids", lambda: {"t7"})
    with pytest.raises(chat_actions.ActionError, match="owner or a moderator"):
        chat_actions.ban(_line(), ["quietmod"])

    def missing():
        raise twitch_auth.MissingScope("again")

    monkeypatch.setattr(twitch_auth, "moderator_ids", missing)
    with pytest.raises(chat_actions.ActionError, match="Connect Twitch again"):
        chat_actions.timeout(_line(), ["quietmod"])
    monkeypatch.setattr(chat_actions, "_twitch_id", lambda name: "me1")
    with pytest.raises(chat_actions.ActionError, match="owner or a moderator"):
        chat_actions.ban(_line(), ["mychannel"])


def test_go_back_after_returns_the_bloom_and_hides_the_card(monkeypatch):
    """(Maple 2026-12-19, 24/7 stream) !tour can't leave an unattended stream stuck: the bloom on air before comes
    back after back_s, only in a shape still showing this one, and a card hides again."""
    on_air = {"main": {"id": "home"}, "vertical": {"id": "home-v"}}
    calls = []

    def api(name, data):
        calls.append((name, dict(data)))
        if name == "bloom.current":
            return {"onAir": {k: dict(v) for k, v in on_air.items()}}
        if name == "bloom.show" and data["bloom"] == "Tour":
            on_air.update(main={"id": "tour"}, vertical={"id": "tour-v"})
            return {"shapes": {"main": "tour", "vertical": "tour-v"}}
        return {}

    later = []
    monkeypatch.setattr(chat_actions, "_api_run", api)
    monkeypatch.setattr(chat_actions, "_later", lambda s, job, what: later.append((s, job)))
    chat_actions.bloom(_line(), [], target="Tour", back_s=30)
    assert [s for s, _ in later] == [30]
    on_air["vertical"] = {"id": "other"}  # someone switched Vertical since: left alone
    later[0][1]()
    assert calls[-1] == ("bloom.show", {"bloom": "home", "shape": "main"})
    assert not any(c == ("bloom.show", {"bloom": "home-v", "shape": "vertical"}) for c in calls)
    chat_actions.card(_line(), [], target="Spin", back_s=10)
    later[1][1]()
    assert calls[-2:] == [("item.show", {"item": "Spin"}), ("item.hide", {"item": "Spin"})]
    chat_actions.bloom(_line(), [], target="Tour")  # no back_s: no timer, no extra look
    assert len(later) == 2 and calls[-1] == ("bloom.show", {"bloom": "Tour"})


def test_a_filter_look_turns_on_and_off_again(monkeypatch):
    """(Maple 2026-12-19) !look: a Prism look is a filter on a leaf. On now, off again after back_s; one that
    was already on stays on."""
    calls, later = [], []
    state = {"on": False}

    def api(name, data):
        calls.append((name, dict(data)))
        if name == "filters.list":
            return {"filters": [{"id": "f1", "name": "Old Tube", "kind": "crt", "on": state["on"]}]}
        return {}

    monkeypatch.setattr(chat_actions, "_api_run", api)
    monkeypatch.setattr(chat_actions, "_later", lambda s, job, what: later.append((s, job)))
    chat_actions.filter_on(_line(), [], target="Camera / Old Tube", back_s=20)
    assert ("filter.set", {"source": "Camera", "filter": "Old Tube", "on": True}) in calls and len(later) == 1
    later[0][1]()
    assert calls[-1] == ("filter.set", {"source": "Camera", "filter": "Old Tube", "on": False})
    state["on"] = True
    chat_actions.filter_on(_line(), [], target="Camera / old tube", back_s=20)
    assert len(later) == 1  # it was on already: nothing to undo
    with pytest.raises(chat_actions.ActionError, match="<source> / <filter>"):
        chat_actions.filter_on(_line(), [], target="Old Tube")
