"""User 2026-12-08: "redemptions should wait on each other ... the punishment overlaps with other channel redemptions,
add the option to wait until another redeem is done"."""

from types import SimpleNamespace

from sprigcast import community


def _redeem(reward_id: str):
    return SimpleNamespace(kind="redeem", platform="twitch", reward_id=reward_id)


def test_one_plugin_waits_while_another_holds_the_stage():
    on = {"wait_for_redeems": True, "other_redeem_wait": 10}
    community.stage_hold("punishments", 8.0, now=100.0)
    assert community.stage_busy("text_to_speech", on, now=104.0)
    assert not community.stage_busy("punishments", on, now=104.0)  # its own hold never stops it
    assert community.stage_busy("text_to_speech", on, now=109.0)  # a short gap after it (TURN_GAP_S)
    assert not community.stage_busy("text_to_speech", on, now=110.5)
    assert not community.stage_busy("text_to_speech", {**on, "wait_for_redeems": False}, now=104.0)
    community.stage_hold("punishments", 8.0, now=110.0)
    community.stage_free("punishments")
    assert not community.stage_busy("text_to_speech", on, now=111.0)


def test_a_reward_sprigcast_did_not_make_holds_the_stage_for_its_wait(monkeypatch):
    ours = community.OwnReward("Read My Message", 300)
    ours.id = "ours-1"
    clock = [500.0]
    monkeypatch.setattr(community.time, "monotonic", lambda: clock[0])
    on = {"wait_for_redeems": True, "other_redeem_wait": 10}
    community._heard_redeem(_redeem("ours-1"))
    assert not community.stage_busy("punishments", on)  # our own rewards hold it by themselves
    community._heard_redeem(_redeem("streambridge-reward"))
    clock[0] += 9
    assert community.stage_busy("punishments", on)
    assert not community.stage_busy("punishments", {**on, "other_redeem_wait": 5})
    clock[0] += 2
    assert not community.stage_busy("punishments", on)
    community._REWARDS.remove(ours)


def test_punishments_effects_wait_for_the_stage(monkeypatch):


    from sprigcast.store import punishments as p

    ran = []
    monkeypatch.setattr(p, "_run_effect", lambda api, effect, _now=0.0: ran.append(effect.name) or "")
    monkeypatch.setattr(p, "_say", lambda *a: None)
    monkeypatch.setattr(p, "read_chat", lambda *a: None)
    monkeypatch.setattr(p, "live_for_viewers", lambda: None)
    effect = p.parse_effects(p.SAMPLE_EFFECTS)[0]
    p.TRACK.effects.clear()
    p.TRACK.effect_until = 0.0
    p.TRACK.effects.append((effect, "Viewer", "ref-1"))
    settings = {**p.PunishmentsSource.defaults}
    community.stage_hold("text_to_speech", 5.0, now=1000.0)
    p.tick(object(), settings, 1002.0)
    assert ran == []  # Text to Speech is still talking
    p.tick(object(), settings, 1004.0 + community.TURN_GAP_S + 2.5)  # after it and the short gap
    assert ran == [effect.name]
    assert community.stage_busy("text_to_speech", {"wait_for_redeems": True, "other_redeem_wait": 0}, now=1007.0)
    p.TRACK.effects.clear()


def test_queues_like_streamer_bots_blocking_paused_or_none():
    """User 2026-12-08: Streamer.bot's queues, in SprigCast: redemptions wait their turn in a Blocking queue, a
    queue that isn't Blocking lets them overlap, None never waits, and a Paused queue holds everything in it."""
    assert [q["name"] for q in community.queues()] == ["Redemptions"]
    assert community.queue_choices() == [("Redemptions", "Redemptions"), ("", "None")]
    community.add_queue("Sounds", blocking=False)
    sounds = {"queue": "Sounds", "other_redeem_wait": 0}
    main = {"queue": "Redemptions", "other_redeem_wait": 0}
    community.stage_hold("alerts", 6.0, now=10.0, settings=sounds)
    assert not community.stage_busy("text_to_speech", sounds, now=11.0)  # not Blocking: they overlap
    community.stage_hold("punishments", 6.0, now=10.0, settings=main)
    assert community.stage_busy("alerts", main, now=11.0)
    assert not community.stage_busy("critter_catch", {"queue": ""}, now=11.0)  # None never waits
    row = next(q for q in community.queues() if q["name"] == "Redemptions")
    assert row["waiting"] == 1 and row["done"] == 1 and row["blocking"]
    community.set_queue("Sounds", paused=True)
    assert community.stage_busy("text_to_speech", sounds, now=99.0)  # Paused: everything in it waits
    community.pause_all(False)
    assert not community.stage_busy("text_to_speech", sounds, now=99.0)
    community.remove_queue("Sounds")
    assert community.queue_of(sounds) == "Redemptions"  # its plugins go back to Redemptions
    for bad in ("", "redemptions", "None"):
        try:
            community.add_queue(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_queues_are_kept_in_their_own_file(tmp_path, monkeypatch):
    path = tmp_path / "queues.json"
    monkeypatch.setattr(community, "_queues_file", lambda: path)
    community.add_queue("Big Moments", blocking=True)
    community.set_queue("Big Moments", paused=True)
    community.stage_clear()
    assert [(q["name"], q["paused"]) for q in community.queues()] == [("Redemptions", False), ("Big Moments", True)]


def test_the_queue_actions_for_streamer_bot():
    from sprigcast.control.native import ApiError, _PLUGIN_ACTIONS

    got = _PLUGIN_ACTIONS["queue.pause"].run(None, {"queue": "Redemptions"})
    assert got["queues"][0]["paused"]
    assert not _PLUGIN_ACTIONS["queue.resume"].run(None, {})["queues"][0]["paused"]
    try:
        _PLUGIN_ACTIONS["queue.pause"].run(None, {"queue": "Nope"})
    except ApiError:
        return
    raise AssertionError("no such queue")


def test_a_redemption_alert_waits_its_turn(monkeypatch):
    from sprigcast.events import sample
    from sprigcast.store import alerts

    wall = alerts.AlertsSource("a1", {})
    wall._waiting.append(alerts.Showing(sample("redeem")))
    community.stage_hold("punishments", 5.0, now=100.0)
    assert wall._next(101.0) is None  # Punishments' effect is on screen
    assert wall._next(106.0) is None  # the short gap after it (TURN_GAP_S)
    turn = 105.0 + community.TURN_GAP_S + 0.5
    assert wall._next(turn) is None  # its box is said first, so its place has moved before it shows
    shown = wall._next(turn + alerts.PLACE_S + 0.01)
    assert shown is not None and shown.event.kind == "redeem"
    assert community.stage_busy("text_to_speech", {"queue": "Redemptions", "other_redeem_wait": 0}, now=107.0)


def test_redemption_cards_take_turns_with_a_gap():
    """(user 2026-12-08) "implement the rewards queue so that they do not overlap or trigger the same time": Roll
    Call, Fan Crown and First Five cards wait their turn in the queue, one at a time, a short gap between."""
    community.stage_clear()
    on = {"other_redeem_wait": 10}
    gap = community.TURN_GAP_S
    roll = community.take_turn("roll_call", 20, on, now=1000.0)
    crown = community.take_turn("fan_crown", 20, on, now=1001.0)
    five = community.take_turn("first_five", 15, on, now=1002.0)
    assert roll == (1000.0, 1020.0)
    assert crown == (1020.0 + gap, 1040.0 + gap)
    assert five == (crown[1] + gap, crown[1] + gap + 15)
    assert community.stage_busy("punishments", on, now=five[1] - 1)  # the effects wait for the cards too
    assert not community.stage_busy("punishments", on, now=five[1] + gap + 0.1)
    assert community.take_turn("roll_call", 20, {**on, community.QUEUE_KEY: ""}, now=1003.0) == (1003.0, 1023.0)
    turns = community.Turns()
    turns.add(crown)
    assert not turns.on(1010.0) and turns.on(1030.0) and not turns.on(crown[1])
    community.stage_clear()


def test_a_chat_only_plugin_takes_no_turn_on_screen():
    """User's live 2026-12-31: a Roll Call in Hide, Chat Only held the line 20 s for a card nobody saw."""
    community.stage_clear()
    unseen = {"on_screen": "chat"}
    assert community.take_turn("roll_call", 20, unseen, now=1000.0) == (1000.0, 1000.0)
    assert not community.stage_busy("punishments", {}, now=1001.0)
    assert community.take_turn("fan_crown", 20, {}, now=1001.0) == (1001.0, 1021.0)  # at once
    assert community.take_turn("roll_call", 20, unseen, now=1002.0) == (1002.0, 1002.0)
    assert community.stage_busy("punishments", {}, now=1010.0)  # the card that does show still holds it
    community.stage_clear()


def test_simulate_waits_its_turn_in_the_queue(monkeypatch):
    """Dew (0.6 build 3): Simulate on Roll Call and Fan Crown together showed both cards at once; only real
    redemptions queued. A Simulate press now books its turn like a real one, but isn't counted as shown."""
    community.stage_clear()
    clock = [500.0]
    monkeypatch.setattr(community.time, "monotonic", lambda: clock[0])
    on = {"other_redeem_wait": 10}
    first, second = community.Trial(), community.Trial()
    first.show("roll", 20, "roll_call", on)
    second.show("crown", 20, "fan_crown", on)
    assert first.now() == "roll" and second.now() is None
    clock[0] = 520.0 + community.TURN_GAP_S
    assert first.now() is None and second.now() == "crown"
    assert all(q["done"] == 0 for q in community.queues())
    plain = community.Trial()
    plain.show("goal", 6)  # no queue named: at once
    assert plain.now() == "goal"
    community.stage_clear()


def test_the_queue_list_says_who_is_on_screen_now(monkeypatch):
    """Dew (0.6 build 4): queue.list said Fan Crown was on the whole time it waited behind Roll Call."""
    community.stage_clear()
    clock = [1000.0]
    monkeypatch.setattr(community.time, "monotonic", lambda: clock[0])
    on = {"other_redeem_wait": 10}
    roll = community.take_turn("roll_call", 20, on)
    community.take_turn("fan_crown", 20, on)

    def showing():
        return next(q["on"] for q in community.queues() if q["built_in"])

    assert showing() == "roll_call"
    clock[0] = roll[1] + community.TURN_GAP_S / 2
    assert showing() == ""  # the gap between them
    clock[0] = roll[1] + community.TURN_GAP_S + 1
    assert showing() == "fan_crown"
    community.stage_free("fan_crown")
    assert showing() == ""
    community.stage_clear()
