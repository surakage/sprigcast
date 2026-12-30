"""Sap (sprigcast/chat_sap.py): live data from web links in Chat Bot replies, and {random:a-b:keep}."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from sprigcast import chat_bot, chat_sap, plugin_hooks
from sprigcast.chat import ChatMessage


class _Reply(io.BytesIO):
    def __init__(self, body: bytes, kind: str):
        super().__init__(body)
        self.headers = {"Content-Type": kind}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def web(monkeypatch):
    """answers[url] = dict/list (JSON), str (text) or an int (an HTTP error). asked: what was fetched, with headers."""
    answers, asked = {}, []

    def opener(request, timeout):
        url = request.full_url
        asked.append((url, dict(request.header_items()), timeout))
        body = answers.get(url.split("&auth=")[0].split("?auth=")[0], answers.get(url))
        if body is None:
            raise urllib.error.URLError("no such host")
        if isinstance(body, int):
            raise urllib.error.HTTPError(url, body, "no", {}, None)
        if isinstance(body, str):
            return _Reply(body.encode(), "text/plain")
        return _Reply(json.dumps(body).encode(), "application/json")

    chat_sap.reset()
    monkeypatch.setattr(chat_sap, "_OPEN", [opener])
    monkeypatch.setattr(chat_sap, "_key", lambda name: "")
    yield answers, asked
    chat_sap.reset()


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": lines.append(text))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))  # helper threads run at once here
    return lines


def msg(text, user="Fern", user_id="u1", platform="twitch"):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id)


def setup(commands=(), saps=(), timed=()):
    data = chat_bot.defaults()
    data["commands"] = [{"cooldown_s": 0, "viewer_cooldown_s": 0, **c} for c in commands]
    data["saps"] = list(saps)
    data["timed"]["items"] = list(timed)
    return chat_bot.save(data, taken={})


APEX = "https://api.example.com/apex"


def test_a_named_sap_field_is_picked_and_styled(web, sent):
    answers, asked = web
    answers[APEX] = {"global": {"rank": {"rankScore": 12394, "rankName": "Gold II"}}}
    setup([{"name": "rp", "reply": "RP: {sap:apex.global.rank.rankScore} ({sap:apex.global.rank.rankName})"}],
          [{"name": "apex", "url": APEX, "style": "commas"}])
    chat_bot.heard(msg("!rp"), now=1.0, taken={})
    assert sent == ["RP: 12,394 (Gold II)"]
    assert len(asked) == 1 and asked[0][2] == chat_sap.TIMEOUT_S  # one fetch for both fields, 3 s at most


def test_the_answer_is_kept_for_its_cache_time(web, sent):
    answers, asked = web
    answers[APEX] = {"rp": 5}
    setup([{"name": "rp", "reply": "{sap:apex.rp}"}], [{"name": "apex", "url": APEX, "cache_s": 30}])
    for _ in range(5):
        chat_bot.heard(msg("!rp"), taken={})
    assert sent == ["5"] * 5 and len(asked) == 1  # spam can't hammer the site


def test_quick_link_works_like_urlfetch_with_fill_ins_made_link_safe(web, sent):
    answers, asked = web
    answers["https://x.example/rp?u=Zoo%20sie"] = "Zoo sie has 99 RP\nsecond line"
    setup([{"name": "rp", "reply": "{sap:https://x.example/rp?u={target}}"}])
    chat_bot.heard(msg("!rp Zoo sie"), taken={})  # {target} is the first word; check the link-safe join below
    assert asked[-1][0] == "https://x.example/rp?u=Zoo"
    chat_bot.RUN.reset()
    setup([{"name": "rp", "reply": "{sap:https://x.example/rp?u={args}}"}])
    chat_bot.heard(msg("!rp Zoo sie"), taken={})
    assert sent[-1] == "Zoo sie has 99 RP"  # the first line only


def test_fallback_text_when_the_site_is_down_and_never_an_error(web, sent):
    web[0][APEX] = 503
    setup([{"name": "rp", "reply": "RP: {sap:apex.rp|unknown}"},
           {"name": "q", "reply": "Q: {sap:https://down.example/q|not now}"}], [{"name": "apex", "url": APEX}])
    chat_bot.heard(msg("!rp"), taken={})
    chat_bot.heard(msg("!q"), taken={})
    assert sent == ["RP: unknown", "Q: not now"]


def test_pasted_streamelements_and_nightbot_commands_are_converted():
    data = setup([{"name": "a", "reply": "Rank: ${customapi.https://x.example/r?u=${user}}"},
                  {"name": "b", "reply": "Song: $(urlfetch https://x.example/s?q=$(query)) ok"},
                  {"name": "c", "reply": "$(customapi https://x.example/c/$(touser))"},
                  {"name": "d", "reply": "That costs $5 (user)"}])
    replies = {c["name"]: c["reply"] for c in data["commands"]}
    assert replies["a"] == "Rank: {sap:https://x.example/r?u={user}}"
    assert replies["b"] == "Song: {sap:https://x.example/s?q={args}} ok"
    assert replies["c"] == "{sap:https://x.example/c/{target}}"
    assert replies["d"] == "That costs $5 (user)"  # no link: left alone


def test_gained_start_high_low_and_age_follow_the_stream(web, sent, monkeypatch):
    answers, _ = web
    live = {"since": None}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: live["since"] if what == "stream" else None)
    answers[APEX] = {"rp": 1000}
    setup([{"name": "rp", "reply": "{sap:apex.rp} {sap:apex.rp.gained} {sap:apex.rp.start} "
                                   "{sap:apex.rp.high} {sap:apex.rp.low} [{sap:apex.age}]"}],
          [{"name": "apex", "url": APEX, "style": "commas", "cache_s": 10}])
    live["since"] = 50.0
    chat_bot.tick(now=60.0)  # Go Live: one read for the start values
    answers[APEX] = {"rp": 1527}
    with chat_sap._LOCK:
        chat_sap._CACHE.clear()
    chat_bot.heard(msg("!rp"), taken={})
    assert sent[-1].startswith("1,527 +527 1,000 1,527 1,000 [")
    assert sent[-1].endswith("s ago]")


def test_a_new_stream_starts_over(web, sent, monkeypatch):
    answers, _ = web
    live = {"since": 1.0}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: live["since"] if what == "stream" else None)
    answers[APEX] = {"rp": 10}
    setup([{"name": "rp", "reply": "{sap:apex.rp.gained|none yet}"}], [{"name": "apex", "url": APEX}])
    chat_bot.tick(now=2.0)
    chat_bot.heard(msg("!rp"), taken={})
    assert sent[-1] == "+0"
    live["since"] = 500.0  # streamed again later, without a reading yet
    assert chat_sap.fill("{sap:apex.rp.gained|none yet}", str, fetch=False) == "none yet"


def test_the_ui_thread_never_fetches(web):
    answers, asked = web
    answers[APEX] = {"rp": 5}
    setup(saps=[{"name": "apex", "url": APEX}])
    assert chat_sap.fill("{sap:apex.rp|later}", str, fetch=False) == "later"
    assert asked == []


def test_timed_messages_with_a_sap_are_sent_from_a_helper(web, sent, monkeypatch):
    web[0][APEX] = {"rp": 7}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: 0.0 if what == "stream" else None)
    data = setup(saps=[{"name": "apex", "url": APEX}], timed=[{"text": "RP now {sap:apex.rp}"}])
    data["timed"]["min_lines"] = 0
    chat_bot.save(data, taken={})
    chat_bot.timed(now=0.0)
    chat_bot.timed(now=10_000.0)
    assert sent == ["RP now 7"]


def test_fields_for_the_picker_and_errors_in_plain_words(web):
    answers, _ = web
    answers[APEX] = {"global": {"level": 312}, "legends": [{"name": "Wraith"}], "ok": True}
    got = chat_sap.fields(APEX)
    assert got == {"fields": {"global.level": "312", "legends.0.name": "Wraith", "ok": "yes"}, "error": ""}
    answers[APEX] = 401
    assert chat_sap.fields(APEX)["error"] == "The site said 401 (check the key)"
    assert chat_sap.fields("http://plain.example")["error"] == "Only https:// links can be used."


def test_the_key_goes_where_the_sap_says_and_never_in_the_file(web, monkeypatch):
    answers, asked = web
    monkeypatch.setattr(chat_sap, "_key", lambda name: "SECRET")
    answers["https://h.example/a"] = {"v": 1}
    answers[APEX + "?x=1"] = {"v": 2}
    data = setup(saps=[{"name": "h", "url": "https://h.example/a", "key_in": "header:Authorization", "has_key": True},
                       {"name": "apex", "url": APEX + "?x=1", "key_in": "query:auth", "has_key": True}])
    assert "SECRET" not in json.dumps(data)
    chat_sap.fields("h")
    chat_sap.fields("apex")
    assert asked[0][1].get("Authorization") == "SECRET"
    assert asked[1][0] == APEX + "?x=1&auth=SECRET"


def test_presets_fill_in_what_they_ask():
    sap = chat_sap.from_preset("apex", "apex", {"player": "Sura Ruisuh", "platform": "PC"})
    assert sap["url"] == "https://api.apexlegendsstatus.com/bridge?player=Sura%20Ruisuh&platform=PC"
    assert sap["key_in"] == "query:auth"
    assert {p["preset"] for p in chat_sap.PRESETS} >= {"apex", "valorant", "fortnite", "followers", "song", "weather"}


def test_bad_saps_are_refused_in_plain_words():
    with pytest.raises(ValueError, match="https://"):
        setup(saps=[{"name": "a", "url": "ftp://x"}])
    with pytest.raises(ValueError, match="two Saps"):
        setup(saps=[{"name": "a", "url": "https://x"}, {"name": "a", "url": "https://y"}])


def test_number_styles():
    assert chat_sap.styled("12394", "commas") == "12,394"
    assert chat_sap.styled("12394", "short") == "12.4k"
    assert chat_sap.styled("1500000", "short") == "1.5M"
    assert chat_sap.styled("Gold", "short") == "Gold"
    assert chat_sap.styled("2.50", "commas") == "2.5"


def test_random_keep_gives_the_same_viewer_the_same_number_all_stream(sent, monkeypatch):
    live = {"since": 1.0}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: live["since"] if what == "stream" else None)
    setup([{"name": "pp", "reply": "{target} pp size is {random:1-1000000:keep} inches"}])
    chat_bot.heard(msg("!pp"), taken={})
    chat_bot.heard(msg("!pp"), taken={})
    chat_bot.heard(msg("!pp", user="Ivy", user_id="u2"), taken={})
    assert sent[0] == sent[1] and sent[0].startswith("Fern pp size is ")
    assert sent[2] != sent[0]
    live["since"] = 99.0  # the next stream rolls again
    chat_bot.heard(msg("!pp"), taken={})
    assert sent[3] != sent[0]


def test_plain_random_still_rolls(sent):
    setup([{"name": "roll", "reply": "{random:5-5} {random:1-1000000}"}])
    chat_bot.heard(msg("!roll"), taken={})
    chat_bot.heard(msg("!roll"), taken={})
    assert sent[0].startswith("5 ") and sent[0] != sent[1]


def test_an_unsaved_sap_is_looked_at_with_the_key_typed_for_it(web):
    answers, asked = web
    answers[APEX] = {"rp": 1234}
    got = chat_sap.fields({"url": APEX, "key_in": "query:auth", "style": "commas"}, key="TYPED")
    assert got == {"fields": {"rp": "1,234"}, "error": ""}
    assert asked[-1][0] == APEX + "?auth=TYPED"
    assert chat_bot.load()["saps"] == []  # nothing saved


def test_a_ready_made_saps_short_names_work_with_their_endings(web, sent, monkeypatch):
    answers, _ = web
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: 5.0 if what == "stream" else None)
    url = "https://api.mozambiquehe.re/bridge?player=P&platform=PC"
    answers[url] = {"global": {"rank": {"rankScore": 900, "rankName": "Gold"}}}
    setup([{"name": "rp", "reply": "{sap:apex.rp} {sap:apex.rank} {sap:apex.rp.gained} {sap:apex.nope|?}"}],
          [{"name": "apex", "url": url, "preset": "apex", "style": "commas"}])
    chat_bot.tick(now=6.0)
    chat_bot.heard(msg("!rp"), taken={})
    assert sent[-1] == "900 Gold +0 ?"


def test_a_quick_link_can_name_one_field_and_tags_never_reach_chat(web, sent):
    answers, asked = web
    answers["https://dict.example/sloth"] = {"en": [{"definitions": [
        {"definition": 'A <a href="/wiki/x">slow</a> mammal &amp; a\ngreat <b>friend</b>.'}]}]}
    setup([{"name": "define", "reply": "📖 {1}: {sap:https://dict.example/{1}#en.0.definitions.0.definition|No idea.}"}])
    chat_bot.heard(msg("!define sloth"), taken={})
    assert sent[-1] == "📖 sloth: A slow mammal & a great friend." and asked[-1][0] == "https://dict.example/sloth"
    answers["https://dict.example/nothing"] = {"en": []}
    chat_bot.RUN.reset()
    chat_bot.heard(msg("!define nothing"), taken={})
    assert sent[-1] == "📖 nothing: No idea."


def test_what_a_site_sends_is_never_said_when_it_holds_a_blocked_word(web, sent, monkeypatch):
    from sprigcast.chat import automod

    mod = automod.AutoMod(path=None)
    mod.apply({"words": ["badword"]}, save=False)  # Auto Mod is off: the list still counts
    monkeypatch.setattr(automod, "one", lambda: mod)
    answers, _ = web
    answers["https://jokes.example/one"] = {"joke": "A joke with a BadWord in it."}
    setup([{"name": "joke", "reply": "{sap:https://jokes.example/one#joke|No joke right now.}"}])
    chat_bot.heard(msg("!joke"), taken={})
    assert sent[-1] == "No joke right now."
    answers["https://jokes.example/one"] = {"joke": "Why did the sloth cross the road?\nIt didn't."}
    chat_sap.reset()
    chat_bot.RUN.reset()
    chat_bot.heard(msg("!joke"), taken={})
    assert sent[-1] == "Why did the sloth cross the road? It didn't."


def test_the_ready_made_joke_and_define_ask_free_services_for_one_field():
    rows = {row[0]: row[1] for row in chat_bot.PRESETS}
    assert "v2.jokeapi.dev" in rows["joke"] and "safe-mode" in rows["joke"] and "#joke|" in rows["joke"]
    assert "en.wiktionary.org" in rows["define"] and rows["define"].count("{1}") == 2
    assert all(len(rows[name]) <= chat_bot.REPLY_MAX for name in ("joke", "define"))


# Sap for any web service (user 2026-12-28 "upgrade sap to be the best version so it works with anything") ------

def test_a_saps_own_link_takes_fill_ins_and_a_field_name_can_too(web, sent):
    answers, asked = web
    answers["https://rates.example/latest?amount=5&from=usd%20x"] = {"rates": {"EUR": 4.5, "GBP": 3.9}}
    setup([{"name": "convert", "reply": "{1} {2} is {sap:money.rates.{3}|unknown} {3}"}],
          [{"name": "money", "url": "https://rates.example/latest?amount={1}&from={2}"}])
    chat_bot.heard(msg("!convert 5 usd%20x EUR"), taken={})
    assert asked[-1][0] == "https://rates.example/latest?amount=5&from=usd%2520x"  # made link-safe
    answers["https://rates.example/latest?amount=5&from=usd"] = {"rates": {"EUR": 4.5, "GBP": 3.9}}
    chat_bot.RUN.reset()
    chat_bot.heard(msg("!convert 5 usd GBP"), taken={})
    assert sent[-1] == "5 usd is 3.9 GBP"
    assert chat_sap.fill("{sap:money.rates.EUR.gained|none}", str, fetch=False) == "none"  # no stream numbers for it


def test_a_sap_sends_its_own_headers_and_says_who_is_asking(web, sent):
    answers, asked = web
    answers["https://jokes.example/"] = {"joke": "A dad joke."}
    sap = chat_sap.clean_one({"name": "dad", "url": "https://jokes.example/", "headers": {
        "Accept": "text/plain", "Client-ID": " abc ", "Host": "evil.example", "User-Agent": "x", "bad name": "y",
        "Empty": ""}})
    assert sap["headers"] == {"Accept": "text/plain", "Client-ID": "abc"}
    setup([{"name": "dad", "reply": "{sap:dad.joke}"}], [sap])
    chat_bot.heard(msg("!dad"), taken={})
    headers = {k.lower(): v for k, v in asked[-1][1].items()}
    assert sent[-1] == "A dad joke." and headers["accept"] == "text/plain" and headers["client-id"] == "abc"
    assert headers["user-agent"].startswith("SprigCast/") and "https://sprigcast.slothbloom.com" in headers["user-agent"]
    made = chat_sap.from_preset("dadjoke")
    assert made["headers"] == {"Accept": "application/json"} and made["method"] == "GET"


def test_a_sap_can_post_a_body_with_fill_ins_made_safe_for_it(monkeypatch, sent):
    posted = []

    def opener(request, timeout):
        posted.append((request.get_method(), request.data.decode(), dict(request.header_items())))
        return _Reply(json.dumps({"translatedText": "hello \"friend\""}).encode(), "application/json")

    chat_sap.reset()
    monkeypatch.setattr(chat_sap, "_OPEN", [opener])
    monkeypatch.setattr(chat_sap, "_key", lambda name: "")
    sap = chat_sap.clean_one({"name": "tr", "url": "https://tr.example/translate", "method": "post",
                              "body": '{"q": "{args}", "target": "en"}'})
    setup([{"name": "tr", "reply": "{sap:tr.translatedText|no}"}], [sap])
    chat_bot.heard(msg('!tr hola "amigo"\\'), taken={})
    method, body, headers = posted[-1]
    assert method == "POST" and json.loads(body) == {"q": 'hola "amigo"\\', "target": "en"}
    assert {k.lower(): v for k, v in headers.items()}["content-type"] == "application/json"
    assert sent[-1] == 'hello "friend"'
    chat_bot.RUN.reset()
    chat_bot.heard(msg("!tr adios"), taken={})  # other words: asked again, not the kept answer
    assert len(posted) == 2
    chat_sap.reset()


def test_lists_count_pick_and_join_and_seconds_show_as_a_time(web, sent, monkeypatch):
    answers, _ = web
    answers["https://words.example/rhymes"] = [{"word": "moth"}, {"word": "cloth"}, {"word": "broth"}]
    answers["https://run.example/record"] = {"runs": [{"time": 12394.2}], "tags": ["any%", "glitchless"]}
    monkeypatch.setattr(chat_sap.random, "choice", lambda items: items[1])
    setup([{"name": "rhyme", "reply": "{sap:rhyme.join.word} ({sap:rhyme.count}) one: {sap:rhyme.random.word} "
                                      "last: {sap:rhyme.last.word}"},
           {"name": "wr", "reply": "{sap:run.runs.0.time} {sap:run.tags.join} {sap:run.nothing.join|none}"}],
          [{"name": "rhyme", "url": "https://words.example/rhymes"},
           {"name": "run", "url": "https://run.example/record", "style": "time"}])
    chat_bot.heard(msg("!rhyme"), taken={})
    assert sent[-1] == "moth, cloth, broth (3) one: cloth last: broth"
    chat_bot.heard(msg("!wr"), taken={})
    assert sent[-1] == "3:26:34 any%, glitchless none"
    assert chat_sap.styled(75, "time") == "1:15"


def test_web_pages_and_feeds_are_read_too():
    page = b"""<!DOCTYPE html><html><head><title>T</title><style>p{}</style></head><body><script>var a="<p>no</p>";
    </script><h1>Price &amp; stock</h1><p>Now: <b>42</b> left</p><p>Updated today</p></body></html>"""
    text = chat_sap._parse(page, "text/html; charset=utf-8")
    assert text == "Price & stock\nNow: 42 left\nUpdated today"
    assert chat_sap._between(text, {"after": "Now:", "before": "left"}) == "42"
    assert chat_sap._between(text, {"after": "nowhere"}) == "" and chat_sap._between({"a": 1}, {"after": "x"}) == {"a": 1}
    assert chat_sap._field(text, "line.2") == "Now: 42 left" and chat_sap._field(text, "all").endswith("Updated today")
    feed = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Show</title>
    <item><title>Episode 2</title><link>https://show.example/2</link><enclosure url="https://a.example/2.mp3"/></item>
    <item><title>Episode 1</title><link>https://show.example/1</link></item></channel></rss>"""
    fields = chat_sap._parse(feed, "application/rss+xml")
    assert chat_sap._field(fields, "channel.item.0.title") == "Episode 2"
    assert chat_sap._field(fields, "channel.item.count") == "2" and chat_sap._field(fields, "@version") == "2.0"
    assert chat_sap._field(fields, "channel.item.0.enclosure.@url") == "https://a.example/2.mp3"
    bomb = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel>&lol;</channel></rss>'
    assert isinstance(chat_sap._parse(bomb, "text/xml"), str)  # its own entities: never expanded, kept as text


def test_a_saved_sap_from_before_the_upgrade_still_loads():
    sap = chat_sap.clean_one({"name": "old", "url": "https://x.example/a", "key_in": "query:auth"})
    assert (sap["method"], sap["body"], sap["headers"], sap["after"], sap["before"]) == ("GET", "", {}, "", "")
    assert chat_sap.clean_one({**sap, "method": "DELETE", "headers": "x"})["method"] == "GET"
