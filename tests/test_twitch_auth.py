import json
import time

import pytest

from sprigcast.output import twitch_auth as t


@pytest.fixture
def store(monkeypatch):
    import keyring

    data = {}
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: data.get((svc, ref)))
    monkeypatch.setattr(keyring, "set_password", lambda svc, ref, v: data.__setitem__((svc, ref), v))
    monkeypatch.setattr(keyring, "delete_password", lambda svc, ref: data.pop((svc, ref), None))
    # the login is remembered in QSettings, which outlives the test: a later Settings → Stream test saw "surakage"
    monkeypatch.setattr(t, "_announce", lambda login: None)
    return data


class FakeTwitch:
    """Answers the few Twitch endpoints SprigCast uses."""

    def __init__(self):
        self.approved = False
        self.issued = 0
        self.valid = set()
        self.calls = []

    def post(self, url, fields):
        self.calls.append((url, dict(fields)))
        if url == t.DEVICE_URL:
            assert fields["scopes"] == t.SCOPES
            return {"device_code": "dev", "user_code": "ABCDEFGH", "verification_uri": "https://www.twitch.tv/activate?device-code=ABCDEFGH", "interval": 5, "expires_in": 1800}
        if fields.get("grant_type", "").endswith("device_code"):
            if not self.approved:
                return {"error": {"status": 400, "message": "authorization_pending"}}
            return self._tokens()
        if fields.get("grant_type") == "refresh_token":
            assert "client_secret" not in fields  # public client
            return self._tokens()
        raise AssertionError(url)

    def _tokens(self):
        self.issued += 1
        token = f"tok{self.issued}"
        self.valid = {token}
        return {"access_token": token, "refresh_token": f"ref{self.issued}", "expires_in": 14000}

    def get(self, path, token, cid):
        if token not in self.valid:
            raise PermissionError("token rejected")
        if path == "/users":
            return {"data": [{"id": "1234", "login": "surakage"}]}
        assert path == "/streams/key?broadcaster_id=1234"
        return {"data": [{"stream_key": "live_1234_secret"}]}


@pytest.fixture
def twitch(monkeypatch, store):
    fake = FakeTwitch()
    monkeypatch.setattr(t, "_post", fake.post)
    monkeypatch.setattr(t, "_get", fake.get)
    return fake


def test_device_sign_in_then_fetch_key(twitch, store):
    code = t.start_device_flow("cid")
    assert code.user_code == "ABCDEFGH" and code.interval == 5
    with pytest.raises(t.Pending):
        t.poll_device_flow(code, "cid")
    twitch.approved = True
    account = t.poll_device_flow(code, "cid")
    assert account["login"] == "surakage" and t.connected_account() == "surakage"
    saved = json.loads(store[("SprigCast", t.TOKEN_REF)])
    assert saved["user_id"] == "1234" and "live_1234_secret" not in json.dumps(saved)
    assert t.fetch_stream_key("cid") == "live_1234_secret"


def test_expired_or_revoked_token_is_refreshed(twitch, store):
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    tokens["expires_at"] = time.time() - 1  # expired
    store[("SprigCast", t.TOKEN_REF)] = json.dumps(tokens)
    assert t.fetch_stream_key("cid") == "live_1234_secret"
    assert json.loads(store[("SprigCast", t.TOKEN_REF)])["refresh_token"] == "ref2"
    twitch.valid = set()  # revoked server-side before its expiry
    assert t.fetch_stream_key("cid") == "live_1234_secret"
    assert twitch.issued == 3


def test_disconnect_and_errors(twitch, store):
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    t.disconnect()
    assert t.connected_account() is None
    with pytest.raises(t.TwitchAuthError, match="No Twitch account"):
        t.fetch_stream_key("cid")
    code = t.start_device_flow("cid")
    code.expires_at = time.time() - 1
    with pytest.raises(t.TwitchAuthError, match="expired"):
        t.poll_device_flow(code, "cid")


def test_shipped_client_id():
    assert len(t.DEFAULT_CLIENT_ID) == 30


def test_refresh_token_is_spent_once_when_two_refreshes_meet(twitch, store):
    """Twitch's refresh tokens for public apps work once: a second refresh with the old one must not
    sign the streamer out (going live while a chat message goes out)."""
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    stale = json.loads(store[("SprigCast", t.TOKEN_REF)])  # both callers read these tokens
    first = t._refresh(stale, "cid")
    second = t._refresh(stale, "cid")  # waited behind the first: takes its fresh tokens instead
    assert second["access_token"] == first["access_token"] == "tok2" and twitch.issued == 2
    spent = [f for _, f in twitch.calls if f.get("grant_type") == "refresh_token"]
    assert [f["refresh_token"] for f in spent] == ["ref1"]


def test_refresh_keeps_the_old_refresh_token_when_the_answer_leaves_it_out(twitch, store, monkeypatch):
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    monkeypatch.setattr(t, "_post", lambda url, fields: {"access_token": "new", "expires_in": 100})
    assert t._refresh(tokens, "cid")["refresh_token"] == "ref1"


def test_a_turned_down_refresh_says_why_once_and_twitch_isnt_asked_again(twitch, store, monkeypatch, caplog):
    """Build 18 said "sign-in expired" on every call and the log never said why (2026-12-17)."""
    monkeypatch.setattr(t, "_turned_down", "")
    monkeypatch.setattr(t, "_refused_said", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    asked = []

    def refuse(url, fields):
        asked.append(fields)
        return {"status": 400, "error": {"status": 400, "message": "Invalid refresh token"}}

    monkeypatch.setattr(t, "_post", refuse)
    with caplog.at_level("WARNING", logger=t.log.name):
        for _ in range(3):
            with pytest.raises(t.TwitchAuthError, match="expired"):
                t._refresh(tokens, "cid")
    said = [r.getMessage() for r in caplog.records if "couldn't be renewed" in r.getMessage()]
    assert len(said) == 1 and said[0].startswith(
        f"twitch: the sign-in couldn't be renewed (Twitch answered 400: Invalid refresh token; token {t._mark('ref1')}, "
        "saved ") and " by a sign-in in this run)" in said[0]
    assert "never saved its answer" not in said[0]
    assert "ref1" not in caplog.text and "tok1" not in caplog.text
    assert len(asked) == 1  # the refused token isn't sent to Twitch again


def test_twitch_busy_while_renewing_isnt_taken_as_an_expired_sign_in(twitch, store, monkeypatch):
    """A 503 (or 429) from Twitch, or a Wi-Fi sign-in page in the way, marked the sign-in expired: events, rewards and
    chat sending stopped until Twitch was connected again by hand. Now only a 400/401 refusal does that."""
    monkeypatch.setattr(t, "_turned_down", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    answers = [{"error": {"status": 503, "message": "Service Unavailable"}}, {"error": {"status": 429}},
               {"access_token": "fresh", "refresh_token": "ref2", "expires_in": 100}]
    monkeypatch.setattr(t, "_post", lambda url, fields: answers.pop(0))
    for _ in range(2):
        with pytest.raises(t.TwitchAuthError, match="right now"):
            t._refresh(tokens, "cid")
        assert not t.renew_refused()
    assert t._refresh(tokens, "cid")["access_token"] == "fresh"


def test_a_web_page_instead_of_twitchs_answer_is_a_reach_error(monkeypatch):
    class Page:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"<html>Sign in to the hotel Wi-Fi</html>"

    monkeypatch.setattr(t.urllib.request, "urlopen", lambda request, timeout=0: Page())
    with pytest.raises(t.TwitchAuthError, match="Couldn't reach Twitch"):
        t._post(t.TOKEN_URL, {"a": "b"})


def test_a_renewal_note_never_writes_over_a_newer_sign_in(twitch, store, monkeypatch):
    """(Dew, 2026-12-23) The renewal notes wrote the sign-in they started from back: one saved meanwhile (another
    SprigCast's renewal, a fresh connect) was put back to the older one."""
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    older = json.loads(store[("SprigCast", t.TOKEN_REF)])
    newer = dict(older, access_token="theirs", refresh_token="theirs-ref")
    store[("SprigCast", t.TOKEN_REF)] = json.dumps(newer)
    t._note_renewal(older, {"since": 1})
    t._clear_renewal(older)
    assert json.loads(store[("SprigCast", t.TOKEN_REF)])["refresh_token"] == "theirs-ref"


def test_a_renewed_sign_in_that_reads_back_wrong_is_saved_again(twitch, store, monkeypatch, caplog):
    monkeypatch.setattr(t, "_turned_down", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    real_set = t.set_key
    lost = [True]

    def set_key(ref, value):  # the first save after the renewal is lost (another save put the old one back)
        real_set(ref, value)
        if lost[0] and '"fresh-ref"' in value:
            lost[0] = False
            real_set(ref, json.dumps(tokens))

    monkeypatch.setattr(t, "set_key", set_key)
    monkeypatch.setattr(t, "_post", lambda url, fields: {"access_token": "fresh", "refresh_token": "fresh-ref",
                                                          "expires_in": 100})
    with caplog.at_level("WARNING", logger=t.log.name):
        t._refresh(tokens, "cid")
    assert json.loads(store[("SprigCast", t.TOKEN_REF)])["refresh_token"] == "fresh-ref"
    assert "didn't read back as saved" in caplog.text and "fresh-ref" not in caplog.text


def test_a_refresh_another_sprigcast_finished_first_is_used(twitch, store, monkeypatch):
    """An update starting while the old SprigCast closes: one of them spends the token first."""
    monkeypatch.setattr(t, "_turned_down", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])

    def other_won(url, fields):
        fresh = dict(tokens, access_token="theirs", refresh_token="theirs-ref")
        store[("SprigCast", t.TOKEN_REF)] = json.dumps(fresh)
        return {"status": 400, "error": {"status": 400, "message": "Invalid refresh token"}}

    monkeypatch.setattr(t, "_post", other_won)
    assert t._refresh(tokens, "cid")["access_token"] == "theirs"


def _raid_twitch(monkeypatch, pages, scopes=(t.FOLLOWS_SCOPE, t.RAIDS_SCOPE)):
    """find_raid against a fake Helix: pages maps a path's start to its rows (or a list of pages)."""
    tokens = {"access_token": "tok", "user_id": "1", "expires_at": time.time() + 3600, "scope": list(scopes)}
    monkeypatch.setattr(t, "_load", lambda: tokens)
    asked = []

    def get(path, token, cid):
        asked.append(path)
        for start, rows in pages.items():
            if path.startswith(start):
                if rows and isinstance(rows[0], list):
                    n = int(path.rsplit("after=", 1)[1]) if "after=" in path else 0
                    more = {"cursor": str(n + 1)} if n + 1 < len(rows) else {}
                    return {"data": rows[n], "pagination": more}
                return {"data": rows}
        return {"data": []}

    monkeypatch.setattr(t, "_get", get)
    return asked


def _row(uid, viewers, login=None, game="Slime Rancher"):
    login = login or f"chan{uid}"
    return {"user_id": uid, "user_login": login, "user_name": login.title(), "viewer_count": viewers,
            "game_name": game, "game_id": "77"}


def test_raid_box_first_and_the_fewest_viewers_there(monkeypatch):
    asked = _raid_twitch(monkeypatch, {"/streams?first=100&user_login=": [_row("5", 40, "pal"), _row("6", 9, "bud")],
                                       "/streams/followed": [_row("7", 2)]})
    found = t.find_raid(["Pal", "@bud"])
    assert found["login"] == "bud" and found["list"] == "raid box" and found["viewers"] == 9
    assert not any(p.startswith("/streams/followed") for p in asked)  # stops at the first list with anyone


def test_empty_raid_box_falls_to_follows_then_category(monkeypatch):
    _raid_twitch(monkeypatch, {"/streams/followed": [_row("7", 0), _row("8", 12), _row("1", 1)]})
    found = t.find_raid([])
    assert found["id"] == "8" and found["list"] == "followed"  # 0 viewers and your own channel are skipped

    asked = _raid_twitch(monkeypatch, {"/streams/followed": [],
                                       "/streams?user_id=1": [_row("1", 30)],
                                       "/streams?first=100&game_id=77": [[_row("20", 500), _row("21", 80)],
                                                                         [_row("22", 4), _row("23", 3)]]})
    found = t.find_raid(["offlinefriend"])
    assert found["id"] == "23" and found["list"] == "category" and found["game"] == "Slime Rancher"
    assert sum(p.startswith("/streams?first=100&game_id=77") for p in asked) == 2  # looked past the busiest page


def test_follows_need_their_permission_and_lists_can_be_turned_off(monkeypatch):
    _raid_twitch(monkeypatch, {"/streams/followed": [_row("7", 3)], "/streams?user_id=1": [_row("1", 30)],
                               "/streams?first=100&game_id=77": [_row("30", 6)]}, scopes=(t.RAIDS_SCOPE,))
    missing = []
    found = t.find_raid([], missing=missing)
    assert found["id"] == "30" and missing == [t.FOLLOWS_SCOPE]
    assert t.find_raid([], followed=False, category=False) is None


def test_the_raid_suggestion_reward_is_made_once_and_redemptions_settle(monkeypatch):
    tokens = {"access_token": "tok", "user_id": "1", "expires_at": time.time() + 3600, "scope": [t.REWARDS_SCOPE]}
    monkeypatch.setattr(t, "_load", lambda: tokens)
    rewards, sent = [], []

    def get(path, token, cid):
        if path.startswith("/channel_points/custom_rewards?"):
            return {"data": rewards}
        assert path.startswith("/channel_points/custom_rewards/redemptions?broadcaster_id=1&reward_id=rw")
        return {"data": [{"id": "r1", "user_id": "10"}, {"id": "r2", "user_id": "11"}]}

    def send(method, path, body, token, cid):
        sent.append((method, path, body))
        return {"data": [{"id": "rw"}]}

    monkeypatch.setattr(t, "_get", get)
    monkeypatch.setattr(t, "_send", send)
    assert t.own_reward("Suggest a raid", 500, "Type a channel") == "rw"
    method, path, body = sent[0]
    assert method == "POST" and path == "/channel_points/custom_rewards?broadcaster_id=1"
    assert body["is_user_input_required"] and body["max_per_user_per_stream"] == 1 and body["cost"] == 500
    rewards.append({"id": "rw", "title": "Suggest a Raid"})
    assert t.own_reward("Suggest a raid", 500, "x") == "rw" and len(sent) == 1  # found, not made twice
    assert t.settle_redemption("rw", "11", keep=False)
    assert sent[-1] == ("PATCH", "/channel_points/custom_rewards/redemptions?broadcaster_id=1&reward_id=rw&id=r2",
                        {"status": "CANCELED"})
    assert not t.settle_redemption("rw", "99", keep=True)


def test_a_reward_redemption_line_carries_its_reward_id():
    from sprigcast.chat.twitch import message_from_line

    line = "@custom-reward-id=abc-123;display-name=Viewer;user-id=10 :viewer!viewer@viewer PRIVMSG #me :somefriend"
    message = message_from_line(line)
    assert message.reward == "abc-123" and message.text == "somefriend"


def test_the_raid_clip_is_one_of_the_most_watched_short_ones(monkeypatch):
    _raid_twitch(monkeypatch, {"/clips?broadcaster_id=5": [
        {"id": "long", "duration": 90, "view_count": 999}, {"id": "top", "duration": 30, "view_count": 500},
        {"id": "low", "duration": 20, "view_count": 1}] + [
        {"id": f"m{i}", "duration": 25, "view_count": 100 + i} for i in range(4)]})
    picks = {t.raid_clip("5")["id"] for _ in range(40)}
    assert picks <= {"top", "m0", "m1", "m2", "m3"} and "long" not in picks and "low" not in picks


def test_the_clip_page_serves_only_twitchs_player_for_one_clip():
    import urllib.error
    import urllib.request

    from sprigcast.output import clip_page

    try:
        page = clip_page.url("Funny-Clip_1")
        assert page.startswith("http://localhost:")
        port = page.split(":")[2].split("/")[0]
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/clip?id=Funny-Clip_1", timeout=5).read().decode()
        assert "clips.twitch.tv/embed?clip=Funny-Clip_1&amp;parent=localhost" in body
        for bad in ("/clip?id=%3Cscript%3E", "/other"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(f"http://127.0.0.1:{port}{bad}", timeout=5)
    finally:
        clip_page.stop()


def test_the_activate_page_opens_with_the_code_filled_in():
    """User 2026-12-05: "more seamless instead of code each time": Twitch's page takes the code, nothing to type."""
    from sprigcast.output.twitch_auth import _with_code

    full = "https://www.twitch.tv/activate?public=true&device-code=ABCDEFGH"
    assert _with_code(full, "ABCDEFGH") == full
    assert _with_code("https://www.twitch.tv/activate", "ABCDEFGH") == "https://www.twitch.tv/activate?device-code=ABCDEFGH"
    assert _with_code("https://www.twitch.tv/activate?public=true", "AB") == \
        "https://www.twitch.tv/activate?public=true&device-code=AB"


def test_a_redemption_already_settled_is_no_failure(monkeypatch, caplog):
    """Dew, the user's stream 2026-12-13: "settle didn't go through (... not marked as UNFULFILLED)"."""
    import pytest

    from sprigcast.output import twitch_auth

    def already(*_a, **_k):
        raise twitch_auth.TwitchAuthError("The redemptions specified by the id parameter were not found or their "
                                          "statuses weren't marked as UNFULFILLED.")

    monkeypatch.setattr(twitch_auth, "helix_send", already)
    caplog.set_level("INFO", "sprigcast.output.twitch_auth")
    twitch_auth.settle("rw", "rd", True)  # no error
    assert "already settled on Twitch" in caplog.text

    def offline(*_a, **_k):
        raise twitch_auth.TwitchAuthError("Couldn't reach Twitch.")

    monkeypatch.setattr(twitch_auth, "helix_send", offline)
    with pytest.raises(twitch_auth.TwitchAuthError):
        twitch_auth.settle("rw", "rd", True)


def test_a_renewal_whose_answer_was_lost_is_named_when_its_token_is_refused(twitch, store, monkeypatch, caplog):
    """Owner's PC, build 19: Twitch "Invalid refresh token" at start-up twice in 2 days, and nothing said why. A
    renewal notes itself before asking, so one that never saved (closed, or the answer lost) is named next time."""
    monkeypatch.setattr(t, "_turned_down", "")
    monkeypatch.setattr(t, "_refused_said", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])

    def lost(url, fields):
        raise t.TwitchAuthError("Couldn't reach Twitch: timed out")

    monkeypatch.setattr(t, "_post", lost)
    with caplog.at_level("INFO", logger=t.log.name), pytest.raises(t.TwitchAuthError):
        t._refresh(tokens, "cid")
    assert "Twitch may have used token " + t._mark("ref1") in caplog.text
    left = json.loads(store[("SprigCast", t.TOKEN_REF)])
    assert left["refresh_token"] == "ref1" and left["renewing"]["mark"] == t._mark("ref1")

    monkeypatch.setattr(t, "_post", lambda url, fields: {"error": {"status": 400, "message": "Invalid refresh token"}})
    with caplog.at_level("WARNING", logger=t.log.name), pytest.raises(t.TwitchAuthError, match="expired"):
        t._refresh(left, "cid")
    assert "never saved its answer, so Twitch had already used it" in caplog.text
    assert "ref1" not in caplog.text and "tok1" not in caplog.text
    assert "renewing" not in json.loads(store[("SprigCast", t.TOKEN_REF)])  # answered: the note goes


def test_a_renewal_logs_old_and_new_marks(twitch, store, monkeypatch, caplog):
    monkeypatch.setattr(t, "_turned_down", "")
    twitch.approved = True
    t.poll_device_flow(t.start_device_flow("cid"), "cid")
    tokens = json.loads(store[("SprigCast", t.TOKEN_REF)])
    with caplog.at_level("INFO", logger=t.log.name):
        fresh = t._refresh(tokens, "cid")
    assert f"sign-in renewed and saved (token {t._mark('ref1')} -> {t._mark('ref2')})" in caplog.text
    assert fresh["saved_by"] == "a renewal" and "renewing" not in json.loads(store[("SprigCast", t.TOKEN_REF)])


def test_a_sign_in_with_every_scope_fits_windows_credential_manager(store):
    """User 2026-12-28, build 8 on Windows: Connect Twitch said "(1783, 'CredWrite', 'The stub received bad data.')".
    The scope list had grown past Credential Manager's 2560 bytes (1280 UTF-16 characters) an entry."""
    tokens = {"access_token": "a" * 30, "refresh_token": "r" * 50, "expires_at": time.time() + 3600,
              "scope": t.SCOPES.split(), "saved_at": time.time(), "saved_pid": 123456, "saved_by": "a renewal",
              "login": "a_long_twitch_login_25ch", "user_id": "1234567890",
              "renewing": {"at": time.time(), "pid": 123456, "token": "abcd1234"}}
    text = t._dump(tokens)
    assert len(text) <= t.WINDOWS_MAX_CHARS - 200  # room for a few more scopes
    t.set_key(t.TOKEN_REF, text)
    assert t._load() == tokens  # every scope comes back whole


def test_a_sign_in_saved_by_an_older_build_still_loads(store):
    old = {"access_token": "x", "refresh_token": "y", "scope": ["user:write:chat", "moderator:manage:warnings"]}
    t.set_key(t.TOKEN_REF, json.dumps(old))
    assert t._load() == old


def test_a_sign_in_that_cant_be_saved_says_so_in_the_log(store, monkeypatch, caplog):
    """Dew 12-29: CredWrite 1783 showed only in the pop-up; the log had no line, so no report could show it."""
    def refuse(ref, value):
        raise OSError(1783, "CredWrite", "The stub received bad data.")

    monkeypatch.setattr(t, "set_key", refuse)
    reply = {"access_token": "secret-access", "refresh_token": "secret-refresh", "expires_in": 3600, "scope": []}
    with caplog.at_level("WARNING"), pytest.raises(t.NotSaved) as info:
        t._save_tokens(reply, "cid", {"login": "someone", "user_id": "1"})
    assert "CredWrite" in info.value.detail and "CredWrite" not in str(info.value)
    line = next(r.getMessage() for r in caplog.records if r.levelname == "WARNING")
    assert "couldn't be saved" in line and "CredWrite" in line and "secret" not in line


def test_twitch_signs_in_in_the_browser_without_a_code(store, monkeypatch):
    """User 2026-12-29 13:30Z: "go straight to authorize, to save a step" (Twitch's PKCE flow for Public apps)."""
    import threading
    import urllib.parse
    import urllib.request

    from sprigcast.output import service_signin

    asked = []

    def post(url, fields):
        asked.append((url, fields))
        return {"access_token": "acc", "refresh_token": "ref", "expires_in": 3600, "scope": t.SCOPES.split()}

    monkeypatch.setattr(t, "_post", post)
    monkeypatch.setattr(t, "_get", lambda path, token, cid: {"data": [{"login": "sura", "id": "42"}]})
    monkeypatch.setattr(t, "fetch_stream_key", lambda cid=None: "live_key")
    import socket
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(t, "BROWSER_PORT", port)
    monkeypatch.setattr(t, "BROWSER_REDIRECT", f"http://localhost:{port}/callback")
    flow = service_signin.begin("twitch")
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(flow.url).query))
    assert flow.url.startswith(t.AUTH_URL) and query["response_type"] == "code"
    assert query["code_challenge_method"] == "S256" and query["redirect_uri"] == flow.waiter.url
    assert query["scope"] == t.SCOPES
    back = f"http://127.0.0.1:{port}/callback?code=abc&state={query['state']}"
    threading.Timer(0.2, lambda: urllib.request.urlopen(back, timeout=5).read()).start()
    fetched = flow.finish(threading.Event())
    assert (fetched.account, fetched.key) == ("sura", "live_key")
    url, fields = asked[-1]
    assert url == t.TOKEN_URL and fields["grant_type"] == "authorization_code" and fields["code"] == "abc"
    assert fields["code_verifier"] and "client_secret" not in fields
    assert t._load()["login"] == "sura"  # kept where a device sign-in is


def test_the_sign_in_is_read_from_the_password_store_once_a_minute_and_fresh_for_renewals(monkeypatch):
    """Maple, build 14: reading the Mac's keychain held the window 329 ms at go-live."""
    import json

    from sprigcast.output import twitch_auth

    reads = []
    saved = {"twitch/oauth": json.dumps({"access_token": "a", "login": "me", "user_id": "1", "expires_at": 9e9})}
    monkeypatch.setattr(twitch_auth, "get_key", lambda ref: reads.append(ref) or saved.get(ref))
    monkeypatch.setattr(twitch_auth, "KEPT_S", 60.0)
    monkeypatch.setattr(twitch_auth, "_kept", [None, -1e9])
    now = [100.0]
    monkeypatch.setattr(twitch_auth.time, "monotonic", lambda: now[0])
    assert twitch_auth.connected_account() == "me"
    assert twitch_auth.connected_account() == "me"
    assert len(reads) == 1
    twitch_auth._load(fresh=True)
    assert len(reads) == 2
    now[0] += 61
    twitch_auth.connected_account()
    assert len(reads) == 3
    monkeypatch.setattr(twitch_auth, "set_key", lambda ref, value: saved.__setitem__(ref, value))
    twitch_auth.disconnect()
    assert twitch_auth.connected_account() is None and len(reads) == 3
