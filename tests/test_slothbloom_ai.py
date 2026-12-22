"""SlothBloom AI (user 2026-12-20): the member's Discord sign-in, the day's pass, and what the service says no with."""

import io
import json
import time
import urllib.error

import pytest

from sprigcast import chat_ai
from sprigcast import slothbloom_ai as sloth
from sprigcast.output import keys, oauth_loopback, service_signin

LEFT = {"replies": 4999, "summaries": 200, "notes": 400}


class Service:
    """Discord's helper and ai.slothbloom.com, in one place: nothing leaves the test."""

    def __init__(self):
        self.features, self.answers, self.asked, self.forms = ["ai"], [], [], []
        self.token_reply = {"access_token": "acc2", "refresh_token": "ref2", "expires_in": 604800}

    def form(self, url, fields, who, timeout=0, tries=1):
        self.forms.append((url.rsplit("/", 1)[-1], dict(fields)))
        if url.endswith("/token"):
            return self.token_reply
        out = {"member": True, "features": self.features}
        return {**out, "pass": f"pass{len(self.forms)}", "expires_in": 86400} if self.features else out

    def open(self, request, timeout=None):
        self.asked.append(request)
        status, body = self.answers.pop(0) if self.answers else (200, {"text": "Hi Fern!", "left": LEFT,
                                                                       "renews": 1798761600})
        data = io.BytesIO(json.dumps(body).encode())
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "no", {}, data)
        return data


@pytest.fixture
def service(monkeypatch):
    store = {sloth.ENTRY: json.dumps({"refresh": "ref1", "access": "acc1", "access_until": time.time() + 9999})}
    monkeypatch.setattr(keys, "get_key", lambda ref: store.get(ref))
    monkeypatch.setattr(keys, "set_key", lambda ref, key: store.__setitem__(ref, key) if key else store.pop(ref, None))
    fake = Service()
    fake.store = store
    monkeypatch.setattr(oauth_loopback, "post_form", fake.form)
    monkeypatch.setattr(sloth, "_OUT", fake)
    return fake


def ask(kind="reply"):
    return sloth.ask(kind, "be nice", "Fern: hi", 30, 12)


def test_a_member_is_answered_and_the_pass_is_used_all_day(service):
    assert ask() == "Hi Fern!" and ask("summary") == "Hi Fern!"
    assert [name for name, _f in service.forms] == ["membership"]  # one pass for both
    sent = service.asked[0]
    assert sent.full_url == "https://ai.slothbloom.com/v1/ask" and sent.get_header("Authorization") == "Bearer pass1"
    assert json.loads(sent.data) == {"kind": "reply", "system": "be nice", "text": "Fern: hi", "max_words": 30}
    assert sloth.MONTH["left"] == LEFT


def test_a_restart_keeps_the_sign_in_and_the_pass(service):
    ask()
    sloth._KEPT.clear()
    sloth._READ[0] = False
    ask()
    assert len(service.forms) == 1


def test_an_old_discord_token_is_renewed_and_the_new_one_kept(service):
    service.store[sloth.ENTRY] = json.dumps({"refresh": "ref1", "access": "old", "access_until": 5})
    ask()
    assert service.forms[0] == ("token", {"service": "discord", "grant_type": "refresh_token", "refresh_token": "ref1"})
    assert json.loads(service.store[sloth.ENTRY])["refresh"] == "ref2"  # Discord's work once


def test_a_sign_in_discord_no_longer_takes_is_forgotten(service):
    service.store[sloth.ENTRY] = json.dumps({"refresh": "ref1"})
    service.token_reply = {"error": "invalid_grant", "status": 400}
    found = sloth.status()
    assert not found["signed_in"] and "Sign in again" in found["why"] and sloth.ENTRY not in service.store


def test_a_busy_helper_never_signs_you_out(service):
    service.store[sloth.ENTRY] = json.dumps({"refresh": "ref1"})
    service.token_reply = {"error": "slow_down", "status": 429}
    assert sloth.status()["signed_in"] and sloth.ENTRY in service.store


def test_no_membership_says_so_and_never_asks_the_ai(service):
    service.features = ["harvest"]
    for _ in range(3):
        with pytest.raises(chat_ai.AIError, match="isn't a SlothBloom AI member"):
            ask()
    assert not service.asked and len(service.forms) == 1  # not asked again for every chat line
    service.features = ["ai"]
    service.answers = [(200, {"left": LEFT, "limits": LEFT, "renews": 1, "paused": False})]
    assert sloth.status(fresh=True)["member"]  # Check Again
    assert ask() == "Hi Fern!"


def test_a_turned_down_pass_is_renewed_once(service):
    service.answers = [(401, {"error": "no_pass"})]
    assert ask() == "Hi Fern!"
    assert [r.get_header("Authorization") for r in service.asked] == ["Bearer pass1", "Bearer pass2"]


def test_used_up_stops_asking_until_the_month_starts_over(service):
    renews = time.time() + 86400
    service.answers = [(429, {"error": "used_up", "kind": "reply", "renews": renews})]
    for _ in range(2):
        with pytest.raises(chat_ai.AIError, match=f"replies are used up. They start over on {sloth.day(renews)}"):
            ask()
    assert len(service.asked) == 1
    assert ask("summary") == "Hi Fern!"  # summaries are counted apart


def test_paused_and_busy_are_worded(service):
    service.answers = [(503, {"error": "paused"})]
    with pytest.raises(chat_ai.AIError, match="paused for everyone"):
        ask()
    sloth._REST.clear()
    service.answers = [(502, {"error": "busy"})]
    with pytest.raises(chat_ai.AIError, match="busy"):
        ask()
    assert ask() == "Hi Fern!"  # busy: the next one may work


def test_the_sign_in_page_and_what_is_kept(service, monkeypatch):
    service.store.clear()
    monkeypatch.setattr(oauth_loopback.Waiter, "start", lambda self: None)
    monkeypatch.setattr(oauth_loopback.Waiter, "wait", lambda self, *a: "the-code")
    seen = []
    monkeypatch.setattr(service_signin, "_swap", lambda *a, **k: seen.append((a, k)) or {
        "access_token": "acc", "refresh_token": "ref", "expires_in": 604800})
    flow = sloth.begin()
    assert "redirect_uri=http%3A%2F%2F127.0.0.1%3A51588%2Fcallback" in flow.url
    assert "scope=identify+guilds.members.read" in flow.url and "code_challenge_method=S256" in flow.url
    flow.finish()
    assert seen[0][0][:2] == ("discord", "the-code") and seen[0][1] == {"keep": True}
    assert json.loads(service.store[sloth.ENTRY])["refresh"] == "ref"
    sloth.sign_out()
    assert not service.store and not sloth.signed_in()


def test_sign_in_words_without_a_stream_key():
    assert "stream key" in oauth_loopback.result_page(False) and "stream key" not in oauth_loopback.result_page(
        False, "Discord", key=False)


def test_the_ai_goes_through_it_on_any_computer(service, monkeypatch):
    setting = chat_ai.clean({"enabled": True, "provider": "slothbloom"}, chat_ai.PLACES, chat_ai.WHO)
    monkeypatch.setitem(chat_ai.SPEC, "ok", False)
    assert chat_ai.allowed(setting) and not chat_ai.hosted(setting)
    assert chat_ai.test(setting)["reply"] == "Hi Fern!"
    for i in range(25):
        chat_ai.RECENT.append((time.time(), "twitch", f"v{i}", "soup is great"))
    chat_ai._DATA.update(setting)
    chat_ai.summarize(30)
    chat_ai.recap_line(200)
    chat_ai.learn()
    assert [json.loads(r.data)["kind"] for r in service.asked] == ["reply", "summary", "reply", "notes"]


def test_joining_in_leaves_the_last_fifth_for_viewers():
    sloth.MONTH.update(limits={"replies": 5000}, left={"replies": 1001})
    assert sloth.room_to_join()
    sloth.MONTH["left"] = {"replies": 1000}
    assert not sloth.room_to_join()
