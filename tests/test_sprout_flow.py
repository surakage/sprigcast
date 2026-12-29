"""Sprouts' effects and blocks: Move, Grow or Turn (glides.py), If / Else, Switch, Do While, values, All at Once, and
the steps made from the API's actions (sprout_actions.py)."""

import time

import pytest
from test_sprouts import (  # noqa: F401 (fixtures)
    _idle,
    _line,
    _muted,
    _sprout,
    _until,
    api,
    said,
)

from sprigcast import chat_extras, glides, sprout_actions, sprouts
from sprigcast.core.filters import video_effects

MUTE = {"kind": "mute", "sound": "Mic", "muted": True, "for_s": 0}


def _run(do, who=None, kind="follow", trying=False):
    run = sprouts.Run(_sprout(do, one_at_a_time=False), kind, who or sprouts.Who(), trying=trying)
    sprouts._go(run)
    _idle()
    return run


def _say(words):
    return {"kind": "say", "words": words, "places": ["twitch"]}


def _alert(api):  # noqa: F811
    return next(i for i in api.col.scene("chat-h").items if i.source == "alert")


@pytest.fixture
def sized(api, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.host, "source_sizes", lambda: {"alert": (16, 8)}, raising=False)
    monkeypatch.setattr(api.host, "commit_quiet", lambda: api.host.commits.append("quiet"), raising=False)
    from sprigcast import quick_looks

    monkeypatch.setattr(quick_looks, "_later", lambda _s, _run: None)
    return api


@pytest.fixture
def heard(said, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})
    return lambda: [words for words, _places in said]


GLIDE = {"kind": "glide", "on": "alert", "where": "center", "size": 200, "seconds": 0.1, "for_s": 0.2}


def test_a_glide_goes_there_smoothly_and_comes_back(sized):
    item = _alert(sized)
    home = glides.spot(item)
    run = sprouts.Run(_sprout([GLIDE]), "follow")
    sprouts._go(run)
    _until(lambda: glides.spot(item) != home)
    assert (item.x, item.y, item.scale) == (16, 10, 2.0), "the middle of a 64 x 36 canvas, twice as big"
    move = video_effects(item.effects).move
    assert move[0] == -24 and move[1] == -14 and move[2] == 0.5 and move[4] == pytest.approx(0.1)
    tall = next(i for i in sized.col.scene("chat-v").items if i.source == "alert")
    assert (tall.x, tall.y) == (2, 24), "its vertical one goes to its own middle"
    _idle()
    assert glides.spot(item) == home and not run.problem and not sprouts.HELD
    assert "items" not in sized.host.commits, "a viewer's effect is never saved or a step to undo"


def test_glides_in_a_row_go_back_to_where_the_first_began(sized):
    item = _alert(sized)
    home = glides.spot(item)
    seen = []
    run = sprouts.Run(_sprout([{**GLIDE, "where": "off_left", "size": 100}, {**GLIDE, "where": "bottom_right", "turn": 90},
                               {**GLIDE, "where": "home", "for_s": 0}, {"kind": "wait", "seconds": 0.1}]), "follow")
    sprouts._go(run)

    def look():
        if not seen or seen[-1] != glides.spot(item):
            seen.append(glides.spot(item))
        return not sprouts.RUNNING
    _until(look)
    assert [-16.0, 0.0, 1.0, None, 0.0] in seen and any(s[4] == 90 for s in seen)
    assert seen[-1] == home


def test_stop_brings_a_glide_back_and_one_that_stays_stays(sized):
    item = _alert(sized)
    home = glides.spot(item)
    sprouts._go(sprouts.Run(_sprout([{**GLIDE, "for_s": 60}, {"kind": "wait", "seconds": 60}]), "follow"))
    _until(lambda: glides.spot(item) != home)
    sprouts.stop()
    _idle()
    assert glides.spot(item) == home
    _run([{**GLIDE, "where": "by", "x": 5, "y": 6, "size": 100, "for_s": 0}])
    assert (item.x, item.y) == (5, 6) and "items" in sized.host.commits


def test_moved_by_hand_meanwhile_is_left_there(sized):
    item = _alert(sized)
    sprouts._go(sprouts.Run(_sprout([{**GLIDE, "for_s": 0.4}]), "follow"))
    _until(lambda: item.x == 16)
    item.x = 3.0
    _idle()
    assert item.x == 3.0


def test_the_streamers_own_glide_is_never_touched(sized):
    from sprigcast.core.scene import Filter

    item = _alert(sized)
    item.effects.append(Filter(id="mine", kind="move", name="Glide", settings={"x": 40, "seconds": 7}))
    _run([GLIDE])
    assert item.effects[0].settings == {"x": 40, "seconds": 7}


def test_all_at_once_waits_only_for_its_longest(sized):
    step = {**GLIDE, "seconds": 0.4, "for_s": 0}
    began = time.monotonic()
    _run([{"kind": "together", "do": [step, {**step, "on": "cam", "where": "by", "x": 5}]}, MUTE])
    assert 0.35 < time.monotonic() - began < 0.75
    assert _muted(sized)


def test_a_fade_is_only_for_this_once(sized):
    item = _alert(sized)
    _run([{"kind": "leaf", "item": "alert", "show": False, "how": "fade", "for_s": 0}])
    assert not item.visible and item.hide_transition.kind == "fade"  # (put back once it has played)


def test_if_else(heard):
    step = {"kind": "if", "test": "amount", "op": "more", "right": "1,000", "do": [_say("big")], "else": [_say("small")]}
    _run([step], sprouts.Who(amount=5000))
    _run([step], sprouts.Who(amount=10))
    sub = {"kind": "if", "test": "role", "op": "is", "right": "subscribers", "do": [_say("sub")]}
    _run([sub], sprouts.Who(roles=frozenset({"subscribers"})))
    assert not _run([sub], sprouts.Who()).problem, "nothing to do isn't a problem"
    _run([{"kind": "if", "test": "message", "op": "has", "right": "Hello", "do": [_say("hi")]}], sprouts.Who(text="oh hello!"))
    _run([{"kind": "if", "test": "bloom", "op": "not", "right": "brb-h", "do": [_say("here")]}])
    assert heard()[:4] == ["big", "small", "sub", "hi"]


def test_switch_picks_the_case(heard):
    step = {"kind": "switch", "left": "{message}", "cases": [
        {"is": "red, pink", "do": [_say("warm")]}, {"is": "7", "do": [_say("seven")]}], "else": [_say("other")]}
    for text in ("Pink", "7.0", "blue"):
        _run([step], sprouts.Who(text=text))
    assert heard() == ["warm", "seven", "other"]


def test_do_while_counts_with_a_value(heard):
    add = {"kind": "value", "name": "Hits", "how": "add", "to": "1"}
    run = _run([add, {"kind": "while", "test": "words", "left": "{value:hits}", "op": "less", "right": "4", "times": 50,
                      "do": [add, _say("{value:Hits}")]}])
    assert heard() == ["2", "3", "4"] and run.values == {"hits": "4"} and not sprouts.values()
    _run([{"kind": "while", "test": "words", "left": "1", "op": "is", "right": "1", "times": 3, "do": [_say("x")]}])
    assert heard()[3:] == ["x"] * 3, "never more than its most times"


def test_kept_values_and_math(heard, monkeypatch, tmp_path):
    monkeypatch.setattr(sprouts, "_path", lambda name="sprouts.json": tmp_path / name)
    keep = {"kind": "value", "name": "wins", "keep": True}
    _run([{**keep, "how": "add", "to": "3"}])
    _run([{**keep, "how": "times", "to": "2.5"}])
    assert sprouts.values() == {"wins": "7.5"}
    sprouts.reset()
    assert sprouts.values() == {"wins": "7.5"}, "still there after SprigCast opens again"
    assert "divide by 0" in _run([{**keep, "how": "divide", "to": "0"}], kind="you").problem
    assert "isn't a number" in _run([{**keep, "how": "add", "to": "{message}"}], sprouts.Who(text="lots")).problem
    _run([{**keep, "how": "set", "to": "9"}], trying=True)
    assert sprouts.values() == {"wins": "7.5"}, "Try It keeps nothing"
    _run([{"kind": "value", "name": "said", "to": "{message}"}, _say("{value:said}")], sprouts.Who(text="{user} {value:wins}"))
    assert heard()[-1] == "{user} {value:wins}", "a viewer's words are never read as fill-ins"


def test_more_values(heard):
    def value(how, to, name="n"):
        return _run([{"kind": "value", "name": name, "how": how, "to": to}]).values[name]
    assert {value("random", "2-4") for _ in range(60)} == {"2", "3", "4"} and value("random", "-3 to -3") == "-3"
    assert value("round", "2.5") == "3" and value("pick", "a, a") == "a"
    run = _run([{"kind": "value", "name": "n", "to": "ab"}, {"kind": "value", "name": "n", "how": "join", "to": "c"}])
    assert run.values["n"] == "abc"


def test_and_any_and_case_questions(heard):
    more = {"test": "amount", "op": "more", "right": "5"}
    step = {"kind": "if", **more, "also": [{"test": "viewer", "op": "is", "right": "@fern"}], "do": [_say("both")]}
    _run([step], sprouts.Who(user="Fern", amount=9))
    _run([step], sprouts.Who(user="Moss", amount=9))
    _run([{**step, "any": True}], sprouts.Who(user="Moss", amount=9))
    assert heard() == ["both", "both"]
    _run([{"kind": "switch", "left": "{amount}", "cases": [{"op": "more", "is": "500", "do": [_say("wow")]}]}],
         sprouts.Who(amount=1200))
    assert heard()[-1] == "wow"


def test_for_each_leave_and_try(heard):
    leave = {"kind": "if", "test": "words", "left": "{value:item}", "op": "is", "right": "b", "do": [{"kind": "leave"}]}
    _run([{"kind": "each", "list": "a, b, c", "do": [leave, _say("{value:item}")]}, _say("after")])
    assert heard() == ["a", "after"]
    for kind in ("follow", "live"):  # (a stream When carries on after a problem, but not inside a Try)
        run = _run([{"kind": "try", "do": [{"kind": "sound"}, _say("never")], "else": [_say("{value:problem}")]},
                    _say("next")], kind=kind)
        assert not run.problem and heard()[-2:] == ["it has no sound picked", "next"]


def test_wait_until(heard, monkeypatch):
    seen = []
    monkeypatch.setattr(sprouts, "_one_is", lambda _run, _q: seen.append(1) or len(seen) > 2)
    _run([{"kind": "until", "most_s": 5}, _say("now")])
    assert len(seen) == 3 and heard() == ["now"]


def test_get_reads_what_is_there_now(sized, monkeypatch):
    def got(what, of=""):
        return _run([{"kind": "get", "what": what, "of": of, "name": "x"}]).values["x"]
    assert got("volume", "Mic") == "-6" and got("muted", "mic") == "off" and got("bloom") == "Chatting"
    assert got("shown", "alert") == "on" and got("size", "alert") == "100"
    from sprigcast.output import viewer_counts

    assert got("viewers") == "0"
    monkeypatch.setattr(viewer_counts, "counts", lambda _on: {"platforms": {
        "twitch": {"live": True, "viewers": 7}, "youtube": {"live": True, "viewers": None}, "kick": {"live": False}}})
    assert got("viewers") == "7"


def test_send_to_a_link_goes_only_where_the_streamer_said(heard):
    import http.server
    import json
    import threading

    sent = []

    class Hook(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200 if self.path == "/ok" else 500)
            self.end_headers()
            self.wfile.write(b"thanks")

        def log_message(self, *_a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        run = _run([{"kind": "link", "url": f"{url}/ok", "words": "{user} did it"}], sprouts.Who(user="Fern"))
        assert sent[0]["content"] == "Fern did it" and run.values["answer"] == "thanks"
        assert sent[0]["allowed_mentions"] == {"parse": []}
        assert "said no (500)" in _run([{"kind": "link", "url": f"{url}/no", "words": "x"}], kind="you").problem
    finally:
        server.shutdown()
        server.server_close()
    assert "https://" in _run([{"kind": "link", "url": "{message}"}], sprouts.Who(text="https://bad.example")).problem
    assert _run([{"kind": "link", "url": "https://x.example"}], kind="you", trying=True).skipped == [0]


def test_a_spot_on_the_canvas(sized):
    _run([{**GLIDE, "where": "at", "x": 25, "y": 50, "size": 100, "for_s": 0}])
    assert (_alert(sized).x, _alert(sized).y) == (8, 14)


def test_random_repeat_and_stop_here(heard):
    _run([{"kind": "repeat", "times": 3, "do": [{"kind": "random", "do": [_say("a"), _say("a")]}]}, {"kind": "end"},
          _say("never")])
    assert heard() == ["a"] * 3


def test_a_problem_inside_a_block_ends_the_run_at_its_step(heard):
    run = _run([_say("one"), {"kind": "repeat", "times": 5, "do": [{"kind": "sound"}]}, _say("two")], kind="command")
    assert run.problem == "it has no sound picked" and run.failed == 1 and heard() == ["one"]


def test_another_sprout_runs_but_never_in_a_circle(heard):
    other = sprouts.save({"name": "Other", "when": [], "do": [_say("{user} other")]})
    _run([{"kind": "sprout", "sprout": other["id"]}], sprouts.Who(user="Fern"))
    _idle()
    assert heard() == ["Fern other"]
    sprouts.save({**other, "do": [{"kind": "sprout", "sprout": other["id"]}]})
    run = sprouts.Run(sprouts.get(other["id"]), "follow")
    sprouts._go(run)
    _idle()
    assert run.problem == "it would set itself off"
    _run([{"kind": "sprout_on", "sprout": other["id"], "turn": "flip"}])
    assert not sprouts.get(other["id"])["on"]


def test_blocks_are_cleaned_and_only_so_deep():
    deep = {"kind": "repeat", "do": [{"kind": "if", "do": [{"kind": "repeat", "do": []}, MUTE], "else": [5]}]}
    got = sprouts.clean_step(deep)
    assert [s["kind"] for s in got["do"][0]["do"]] == ["mute"] and got["do"][0]["else"] == []
    assert sprouts.clean_step(got) == got
    switch = sprouts.clean_step({"kind": "switch", "cases": [{"is": "a", "do": [MUTE]}, 3]})
    assert switch["cases"] == [{"op": "is", "is": "a", "do": [sprouts.clean_step(MUTE)]}]
    big = {"when": [{"kind": "command", "word": "x"}], "do": [{"kind": "repeat", "do": [{"kind": "bloom", "bloom": "B"}]}]}
    assert sprouts.clean(big)["when"][0]["who"] == "moderators", "a big step inside a block counts"


# What the API can do ---------------------------------------------------------------------------------------------

def _act(do, **fields):
    return {"kind": "api", "do": do, "fields": fields}


def test_every_ready_step_is_a_real_action_with_boxes():
    known = sprout_actions._own_fields()
    for step in sprout_actions.READY.values():
        assert step.action in known, step.key
        assert step.group in sprout_actions.GROUPS
        for name in (*step.boxes, *step.fixed):
            assert name in known[step.action] or (step.action, name) in sprout_actions._KNOWN, (step.key, name)
        needed = {n for n, words in known[step.action].items() if not words.startswith("?")} - {"settings"}
        optional = {"color", "places", "pointsPerVote", "outcome"}  # "optional:" or only for another way of it
        assert needed - optional <= {*step.boxes, *step.fixed}, step.key
        assert len(sprout_actions.boxes(step.key)) == len(step.boxes)
    labels = [s.label for s in sprout_actions.READY.values()]
    assert len(labels) == len(set(labels))


def test_an_action_step_runs_with_fill_ins_as_the_right_types(api):  # noqa: F811
    who = sprouts.Who("twitch", "Fern", "12", amount=5)
    assert not _run([_act("sound.volume:by", sound="Mic", change="-{amount}")], who).problem
    assert api._sound({"sound": "Mic"}).settings["volume_db"] == -11.0
    _run([_act("item.toggle", item="Alert", bloom="Chatting")])
    assert not _alert(api).visible
    assert "isn't a number" in _run([_act("sound.volume:by", sound="Mic", change="{user}")], who).problem
    assert "is empty" in _run([_act("sound.volume:by", sound="Mic")], who).problem


def test_a_viewer_cant_do_the_trusted_ones_or_pick_a_page(api, monkeypatch):  # noqa: F811
    ran = []
    monkeypatch.setattr(sprouts, "_do", lambda name, data: ran.append((name, data)))
    who = sprouts.Who("twitch", "Fern", "12", text="https://bad.example")
    _run([_act("place.stop", place="twitch")], who)
    _run([_act("hotkey.run", hotkey="toggle_stream")], who)
    assert not ran
    _run([_act("source.set:url", source="Cam", **{"settings.url": "{message}"}), _act("chat.timeout", seconds=5)], who)
    assert ran == [("source.set", {"source": "Cam", "settings": {"url": "{message}"}}),
                   ("chat.timeout", {"platform": "twitch", "userId": "12", "seconds": 5})]
    assert "no viewer" in _run([_act("chat.ban")]).problem
    ran.clear()
    run = _run([_act("chat.ban"), _act("sound.toggle", sound="Mic")], who, kind="you", trying=True)
    assert [name for name, _d in ran] == ["sound.toggle"] and run.skipped == [0], "Try It leaves out what viewers see"


def test_plugin_actions_join_by_themselves(api):  # noqa: F811
    from sprigcast.control import native

    got = []
    native.register_action("acme.goBig", "Go big.", {"seconds": "?how long", "text": "words"}, lambda _a, d: got.append(d))
    native.register_action("acme.get", "Read.", {}, lambda _a, _d: None)
    try:
        assert sprout_actions.find("acme.get") is None
        assert sprout_actions.find("acme.goBig").label == "Acme: Go Big"
        assert [b["kind"] for b in sprout_actions.boxes("acme.goBig")] == ["number", "words"]
        step = sprouts.clean_step(_act("acme.goBig", seconds="3", text="hi {user}", junk=1))
        assert step["fields"] == {"seconds": "3", "text": "hi {user}"}
        _run([step], sprouts.Who(user="Fern"))
        assert got == [{"seconds": 3, "text": "hi Fern"}]
    finally:
        del native._PLUGIN_ACTIONS["acme.goBig"], native._PLUGIN_ACTIONS["acme.get"]
    assert sprouts.clean_step(step) == step, "kept while its plugin isn't added"
    assert _run([step], kind="command").problem == "its steps can't run here yet"
