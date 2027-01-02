"""details.get / details.set / details.categories: the companion app edits the stream's title, category and tags
(user 2026-12-10, "i cant update title category or tags for twitch youtube the same and kick"), through the
Stream Details card's own code and Settings → Accounts' sign-ins."""

from concurrent.futures import Future

import pytest
from test_control_api import FakeHost, _collection

from sprigcast.control.native import FEATURES, ApiError, Later, NativeApi
from sprigcast.core.scene import Output
from sprigcast.output import stream_details as sd


@pytest.fixture
def api(monkeypatch):
    stored = {"twitch": sd.Details(title="Chill", category="Minecraft", category_id="27471", tags=["English"]),
              "kick": sd.Details(title="Kick it", category="Just Chatting", category_id="15"),
              "youtube": sd.Details(title="YT", description="d", privacy="unlisted", tags=["a b"],
                                    broadcast_id="b1")}
    calls = []
    monkeypatch.setattr(sd, "account", lambda service: "me" if service != "kick" else "")
    monkeypatch.setattr(sd, "load", lambda service, *keys: (calls.append(("load", service, keys)),
                                                             sd.Details(**stored[service].__dict__))[1])

    def save(service, details, thumb="", key=None):
        calls.append(("save", service, key))
        if details.category_id == "509658":
            details.category = ""
        stored[service] = sd.Details(**{**details.__dict__, "category": details.category or "Just Chatting"})
        return details

    monkeypatch.setattr(sd, "save", save)
    monkeypatch.setattr(sd, "search_categories", lambda service, text: [("509658", "Just Chatting")])
    col = _collection()
    col.outputs = [Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="yt-key"),
                   Output(id="ytv", type="stream", service="youtube", canvas="vertical", key_ref="ytv-key")]
    api = NativeApi(FakeHost(col))
    api.later_ok = True
    api.calls = calls
    return api


def _answer(later):
    assert isinstance(later, Later)
    future = Future()
    try:
        future.set_result(later.job())
    except Exception as exc:  # noqa: BLE001  as the worker hands it over
        future.set_exception(exc)
    return later.then(future)


def test_get_answers_what_the_card_shows(api):
    out = _answer(api.run("details.get", {"platform": "twitch"}))
    assert out["title"] == "Chill" and out["category"] == {"id": "27471", "name": "Minecraft"}
    assert out["tags"] == ["English"] and out["canTags"] and out["canCategory"]
    assert out["limits"] == {"title": 140, "tags": 10, "tagLength": 25, "tagLetters": None}
    yt = _answer(api.run("details.get", {"platform": "youtube"}))
    assert yt["privacy"] == "unlisted" and yt["waiting"] and not yt["canCategory"] and yt["limits"]["tagLetters"] == 500
    assert {"id": "20", "name": "Gaming"} in yt["videoCategories"]
    assert yt["youtubePrivacy"] == "unlisted"  # the waiting stream has your choice
    assert "youtubePrivacy" not in out and "details.youtubePrivacy" in FEATURES
    assert api.calls[-1] == ("load", "youtube", ("yt-key", "ytv-key"))  # the stream the horizontal key goes to


def test_get_says_the_privacy_youtube_really_has(api, monkeypatch):
    """Dew, build 6: a script must confirm Private before going live, and privacy is only the choice."""
    there = sd.Details(title="YT", privacy="private", youtube_privacy="public", broadcast_id="b1")
    monkeypatch.setattr(sd, "load", lambda service, *keys: there)
    yt = _answer(api.run("details.get", {"platform": "youtube"}))
    assert (yt["privacy"], yt["youtubePrivacy"]) == ("private", "public")
    there.broadcast_id, there.youtube_privacy = "", ""
    assert _answer(api.run("details.get", {"platform": "youtube"}))["youtubePrivacy"] is None  # nothing waiting


def test_set_changes_only_what_was_sent(api):
    out = _answer(api.run("details.set", {"platform": "twitch", "tags": ["#Cozy", "cozy", "Speedrun"]}))
    assert out["title"] == "Chill" and out["tags"] == ["Cozy", "Speedrun"]
    out = _answer(api.run("details.set", {"platform": "twitch", "title": " New ", "categoryId": "509658"}))
    assert out["title"] == "New" and out["category"] == {"id": "509658", "name": "Just Chatting"}  # read back
    out = _answer(api.run("details.set", {"platform": "youtube", "privacy": "public", "videoCategoryId": "20"}))
    assert out["privacy"] == "public" and out["videoCategoryId"] == "20" and out["description"] == "d"
    assert ("save", "youtube", "yt-key") in api.calls


def test_set_says_what_is_wrong_before_asking_the_platform(api):
    def code(data):
        with pytest.raises(ApiError) as caught:
            api.run("details.set", data)
        return caught.value.code, caught.value.extra.get("reason") or caught.value.extra.get("field")

    assert code({"platform": "kick", "title": "x"}) == ("not_allowed", "not_signed_in")
    assert code({"platform": "twitch", "title": "  "})[1] == "title"
    assert code({"platform": "twitch", "title": "x" * 141})[1] == "out_of_range"
    assert code({"platform": "twitch", "tags": [f"t{n}" for n in range(11)]})[1] == "out_of_range"
    assert code({"platform": "twitch", "tags": ["a" * 26]})[1] == "out_of_range"
    assert code({"platform": "youtube", "categoryId": "1"})[1] == "categoryId"
    assert code({"platform": "twitch", "privacy": "public"})[0] == "bad_request"
    assert code({"platform": "youtube", "privacy": "secret"})[1] == "privacy"
    assert code({"platform": "tiktok"})[0] == "bad_request"
    assert len([c for c in api.calls if c[0] == "save"]) == 0


def test_kick_takes_tags_keeps_them_when_not_sent_and_needs_number_ids(api, monkeypatch):
    """(Maple 01-01: the 24/7 wanted Kick tags) Kick's tags through the API, at most 10; a title-only change
    leaves the channel's tags alone (Alder: an unread answer sent [] at every go-live)."""
    monkeypatch.setattr(sd, "account", lambda service: "me")
    with pytest.raises(ApiError) as caught:
        api.run("details.set", {"platform": "kick", "tags": [f"t{i}" for i in range(11)]})
    assert caught.value.extra["field"] == "tags"
    with pytest.raises(ApiError):
        api.run("details.set", {"platform": "kick", "categoryId": "abc"})
    out = _answer(api.run("details.get", {"platform": "kick"}))
    assert out["canTags"] and out["limits"]["tags"] == 10
    out = _answer(api.run("details.set", {"platform": "kick", "tags": ["SprigCast", "Chat Games", "#Trivia"]}))
    assert out["tags"] == ["SprigCast", "Chat Games", "Trivia"]  # read back after the save
    seen = {}
    real_save = sd.save
    monkeypatch.setattr(sd, "save", lambda service, details, *a: (seen.update(keep=details.keep_tags),
                                                                  real_save(service, details, *a))[1])
    _answer(api.run("details.set", {"platform": "kick", "title": "Cozy games"}))
    assert seen == {"keep": True}


def test_kick_save_sends_tags_only_when_asked(monkeypatch):
    sent = []
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("tok"))
    monkeypatch.setattr(sd, "_call", lambda method, url, token, body, who="": sent.append(body))
    monkeypatch.setattr(sd, "_kick_keep", lambda details: None)
    sd._kick_save(sd.Details(title="Live", unread=True, keep_tags=True))
    sd._kick_save(sd.Details(title="Live", unread=True))
    assert "custom_tags" not in sent[0] and sent[1]["custom_tags"] == []


def test_categories_and_platform_errors(api, monkeypatch):
    assert _answer(api.run("details.categories", {"platform": "twitch", "query": "just"})) == {
        "categories": [{"id": "509658", "name": "Just Chatting"}]}
    with pytest.raises(ApiError):
        api.run("details.categories", {"platform": "youtube", "query": "ga"})

    def fails(*a, **k):
        raise sd.NeedsSignIn("Sign in to Twitch again.")

    monkeypatch.setattr(sd, "load", fails)
    with pytest.raises(ApiError) as caught:
        _answer(api.run("details.get", {"platform": "twitch"}))
    assert caught.value.extra["reason"] == "not_signed_in"


def test_needs_a_connected_app(api):
    api.later_ok = False  # a web link or a step: nothing to wait on the platform with
    with pytest.raises(ApiError) as caught:
        api.run("details.get", {"platform": "twitch"})
    assert caught.value.code == "not_allowed"
    assert "details.edit" in FEATURES


def test_kick_save_reads_tags_back_and_says_which_it_didnt_keep(monkeypatch):
    """(Petal) Kick quietly keeping fewer tags left the pop-up saying "Saved to Kick."."""
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("tok"))
    monkeypatch.setattr(sd, "_call", lambda *a, **k: {})
    monkeypatch.setattr(sd, "_kick_keep", lambda details: None)
    monkeypatch.setattr(sd, "_kick_channel", lambda token: {"stream": {"custom_tags": ["SprigCast", "Trivia"]}})
    details = sd.Details(title="Live", tags=["SprigCast", "Chat Games", "Trivia"])
    sd._kick_save(details)
    assert details.note == "Saved, but Kick didn't keep 'Chat Games'." and details.tags == ["SprigCast", "Trivia"]
    monkeypatch.setattr(sd, "_kick_channel", lambda token: {})  # offline: Kick says nothing back
    details = sd.Details(title="Live", tags=["SprigCast"])
    sd._kick_save(details)
    assert details.note == "" and details.tags == ["SprigCast"]


def test_get_says_live_apart_from_waiting(api, monkeypatch):
    """Dew 01-01: details.get said waiting: true 45 s in, while Studio showed Live."""
    there = sd.Details(title="YT", broadcast_id="b1", waiting_setup={"status": {"lifeCycleStatus": "live"}})
    monkeypatch.setattr(sd, "load", lambda service, *keys: there)
    yt = _answer(api.run("details.get", {"platform": "youtube"}))
    assert (yt["waiting"], yt["youtubeLive"]) == (False, True) and "details.youtubeLive" in FEATURES
    there.waiting_setup = {"status": {"lifeCycleStatus": "ready"}}
    yt = _answer(api.run("details.get", {"platform": "youtube"}))
    assert (yt["waiting"], yt["youtubeLive"]) == (True, False)
    there.broadcast_id = ""
    yt = _answer(api.run("details.get", {"platform": "youtube"}))
    assert (yt["waiting"], yt["youtubeLive"]) == (False, False)
