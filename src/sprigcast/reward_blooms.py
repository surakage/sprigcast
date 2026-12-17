"""Rewards that show only in the blooms you pick (user 2026-12-12: "turns off rewards in certain scenes and show them
in the ones you want in the rewards area"). Tools → Rewards → Show In: a reward with blooms picked is on while one
of them is on air (any canvas) and off, hidden from viewers, in every other bloom. No blooms picked: the reward is
left alone, as before.

Kept in plugins-data/reward-blooms.json as {"twitch": {reward id: [bloom name, ...]}, "kick": {...}}. Bloom names,
not ids: the same names in another garden pick the same blooms, and a bloom renamed is simply no longer picked.

Light: once a second on the UI thread it reads the names of the blooms on air (a dict lookup per canvas), and only
when they change does it tell Twitch or Kick, and only about rewards whose answer changed.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

_PICKS: dict[str, dict[str, list[str]]] | None = None  # read once, then kept
_TOLD: dict[tuple[str, str], bool] = {}  # (platform, reward id) -> on, as last told to the platform
_SEEN: list = [None]  # the on-air names last looked at, so a quiet second costs nothing
_AGAIN_AT: list = [0.0]  # a reward that couldn't be judged yet is looked at again from then (monotonic)
AGAIN_S = 10.0  # (Dew, build 18) every second with a Twitch sign-in expired, and caught in every garden switch
_TIMER = None


def _file():
    return community.data_file("reward-blooms.json")  # asked each time: the app names itself before it's used


def _picks() -> dict[str, dict[str, list[str]]]:
    global _PICKS
    if _PICKS is None:
        data = community.load_json(_file())
        _PICKS = {p: {str(k): [str(n) for n in v if str(n)] for k, v in (data.get(p) or {}).items() if v}
                  for p in ("twitch", "kick")}
    return _PICKS


def blooms_of(platform: str, reward_id: str) -> list[str]:
    """The blooms this reward shows in; [] for every bloom (left alone)."""
    return list(_picks().get(platform, {}).get(str(reward_id), []))


def picked(platform: str, reward_id: str) -> bool:
    """True when the reward follows its own blooms (plugins then leave its on/off alone)."""
    return bool(reward_id) and bool(_picks().get(platform, {}).get(str(reward_id)))


def set_blooms(platform: str, reward_id: str, names: list[str]) -> None:
    """Pick the blooms a reward shows in ([] for every bloom). The next look tells the platform."""
    if not reward_id:
        return
    picks = _picks().setdefault(platform, {})
    names = sorted({str(n) for n in names if str(n)}, key=str.lower)
    if names:
        picks[str(reward_id)] = names
    else:
        picks.pop(str(reward_id), None)
    _TOLD.pop((platform, str(reward_id)), None)  # its answer is worked out again
    _SEEN[0] = None
    community.save_json(_file(), _picks())
    log.info("rewards: a reward shows in %s", (f"{len(names)} bloom" + ("s" if len(names) != 1 else "")) if names else "every bloom")


def forget(platform: str, reward_id: str) -> None:
    """A deleted reward's picks go too."""
    if str(reward_id) in _picks().get(platform, {}):
        set_blooms(platform, reward_id, [])


def on_air_names(col) -> set[str]:
    """The names of the blooms on air now, on every canvas that's on."""
    names = set()
    for canvas in getattr(col, "canvases", ()):
        if getattr(canvas, "enabled", True):
            bloom = col.active_scene(canvas.id)
            if bloom is not None:
                names.add(bloom.name)
    return names


def wants_on(platform: str, reward_id: str, on_air: set[str]) -> bool | None:
    """On (True) or off (False) for the blooms on air; None when the reward has no blooms picked."""
    names = _picks().get(platform, {}).get(str(reward_id))
    return None if not names else bool(on_air & set(names))


def follow(api: Any) -> None:
    """Once a second: rewards with blooms picked turned on or off for the blooms on air, when that changed."""
    col = getattr(api, "col", None)
    if col is None or not any(_picks().values()):
        return
    from sprigcast.core import pacing

    now = time.monotonic()
    if now < getattr(pacing, "_quiet_until", 0.0):
        return  # a bloom or garden switch is settling: a second or two later is soon enough (Dew, build 18: held it)
    on_air = on_air_names(col)
    key = frozenset(on_air)
    if key == _SEEN[0] and now < _AGAIN_AT[0]:
        return
    _SEEN[0], _AGAIN_AT[0] = key, float("inf")
    managed = {(getattr(r, "platform", "twitch"), r.id) for r in list(community._REWARDS) if r.manages_on and r.id}
    for platform, picks in _picks().items():
        for reward_id in list(picks):
            if (platform, reward_id) in managed or community.is_gone(reward_id):
                continue  # First Five, Critter Catch's jars: their plugin turns them on and off
            if platform == "twitch" and not community.on_this_account(reward_id):
                _AGAIN_AT[0] = now + AGAIN_S  # another Twitch account's (or its list not read yet): looked at again
                continue
            want = wants_on(platform, reward_id, on_air)
            if want is None or _TOLD.get((platform, reward_id)) == want:
                continue
            _TOLD[(platform, reward_id)] = want
            _tell(platform, reward_id, want)


def _tell(platform: str, reward_id: str, on: bool) -> None:
    """Turn the reward on or off on its platform (on a helper thread)."""
    from sprigcast import rewards

    def job() -> None:
        if platform == "twitch":
            from sprigcast.output import twitch_auth

            try:
                twitch_auth.change_reward(reward_id, None, None, None, on)
            except twitch_auth.NotFound:  # deleted on Twitch: said once by name, not asked about again
                community.gone_reward(reward_id)
            return
        now = next((r for r in rewards._kick_list() if r.id == reward_id), None)
        if now is not None and now.enabled != on:
            now.enabled = on
            rewards._kick_save(now)

    community.twitch_call(job)


def _look() -> None:
    community.follow_accounts()  # plugin boards load the signed-in Twitch account's files
    if any(_picks().values()):  # nothing picked (most people): not even the window is looked for
        follow(community.window_api())


def start() -> None:
    """The once-a-second look on the UI thread (the main window calls this once, as it's made)."""
    global _TIMER
    if _TIMER is not None:
        return
    try:
        from PySide6.QtCore import QTimer

        _TIMER = QTimer()
        _TIMER.setInterval(1000)
        _TIMER.timeout.connect(_look)
        _TIMER.start()
    except Exception:  # noqa: BLE001
        log.debug("rewards: no bloom timer", exc_info=True)
