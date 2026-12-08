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
    assert not community.stage_busy("text_to_speech", on, now=108.5)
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
    monkeypatch.setattr(p, "_run_effect", lambda api, effect: ran.append(effect.name) or "")
    monkeypatch.setattr(p, "_say", lambda *a: None)
    monkeypatch.setattr(p, "read_chat", lambda *a: None)
    monkeypatch.setattr(p, "output_since", lambda kind: None)
    effect = p.parse_effects(p.SAMPLE_EFFECTS)[0]
    p.TRACK.effects.clear()
    p.TRACK.effect_until = 0.0
    p.TRACK.effects.append((effect, "Viewer", "ref-1"))
    settings = {**p.PunishmentsSource.defaults}
    community.stage_hold("text_to_speech", 5.0, now=1000.0)
    p.tick(object(), settings, 1002.0)
    assert ran == []  # Text to Speech is still talking
    p.tick(object(), settings, 1006.0)
    assert ran == [effect.name]
    assert community.stage_busy("text_to_speech", {"wait_for_redeems": True, "other_redeem_wait": 0}, now=1007.0)
    p.TRACK.effects.clear()
