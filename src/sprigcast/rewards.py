"""Rewards: your channel point rewards on Twitch and Kick, in one list (Tools → Rewards; user 2026-12-06).

Every reward on the channel is listed. The ones SprigCast made ("ours") can be added, changed and deleted here,
and plugins pick from them. The ones another app made (Streamer.bot, StreamBridge...) are read only: Twitch and
Kick only let the app that made a reward change it or handle its redemptions.

What each platform allows (checked 2026-12-06):
- Twitch (Helix custom rewards): name (45), description (200), cost, background colour, enabled, paused, viewer
  types text, skip the request queue, max per stream, max per viewer per stream, global cooldown. No app can
  upload a reward's icon; the icon Twitch shows (yours or its default) is read so the list can show it.
- Kick (public API v1 channels/rewards, scopes channel:rewards:read/write, asked for only once Kick rewards are
  turned on): name (50), description (200), cost, background colour, enabled, paused, viewer types text, skip the
  request queue. No limits, cooldowns or icons. 50 rewards a channel.
A picture of your own (thumbnail) is kept by SprigCast for its own list, overlays and alerts.

Nothing here runs on a timer: the list is read when asked (the window opening, Refresh), on a worker thread. The one
exception is Kick redemptions of a plugin's own reward (community.KickReward): Kick lists the waiting ones, and the
Kick chat reader asks every few seconds while such a reward exists (kick_pending, kick_settle).
"""

from __future__ import annotations

import logging
import urllib.parse
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

PLATFORMS = ("twitch", "kick")
TITLE_MAX = {"twitch": 45, "kick": 50}
PROMPT_MAX = 200
KICK_MOST = 50  # rewards a Kick channel may have, on and off together
KICK_REWARDS_SCOPES = "channel:rewards:read channel:rewards:write"
KICK_REWARDS = "kick/rewards"  # QSettings: Kick rewards turned on (the next Kick sign-in asks for them)
THUMB = 112  # the thumbnail kept, in pixels (Twitch's biggest icon size)


LAST: dict[str, list] = {}  # platform -> the list last read (list_rewards keeps it)
LAST_FOR: dict[str, str] = {}  # platform -> the signed-in account that list belongs to (Twitch: its login)


def _signed_in(platform: str) -> str:
    if platform != "twitch":
        return platform
    try:
        from sprigcast.output import twitch_auth

        return str(twitch_auth.remembered_login() or "")
    except Exception:  # noqa: BLE001
        return ""


class RewardError(Exception):
    """Said in plain words, for the window."""


@dataclass
class Reward:
    platform: str  # "twitch" | "kick"
    id: str = ""
    title: str = ""
    cost: int = 100
    prompt: str = ""  # the description viewers read
    color: str = ""  # "#RRGGBB"
    enabled: bool = True
    paused: bool = False
    ask_text: bool = False  # the viewer must type something
    skip_queue: bool = False
    max_per_stream: int = 0  # 0: no limit (Twitch only)
    max_per_viewer: int = 0  # per stream; 0: no limit (Twitch only)
    cooldown_s: int = 0  # 0: none (Twitch only)
    ours: bool = False  # SprigCast made it: it may change it
    image: str = ""  # the icon the platform shows (a web address), read only
    thumbnail: str = ""  # your own picture, kept by SprigCast (a file path), "" for none
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# Twitch ------------------------------------------------------------------------------------------------------

def _twitch_reward(row: dict, ours: bool) -> Reward:
    image = row.get("image") or row.get("default_image") or {}
    mps = row.get("max_per_stream_setting") or {}
    mpu = row.get("max_per_user_per_stream_setting") or {}
    cool = row.get("global_cooldown_setting") or {}
    return Reward(
        platform="twitch", id=str(row.get("id") or ""), title=str(row.get("title") or ""),
        cost=int(row.get("cost") or 0), prompt=str(row.get("prompt") or ""),
        color=str(row.get("background_color") or ""), enabled=bool(row.get("is_enabled", True)),
        paused=bool(row.get("is_paused", False)), ask_text=bool(row.get("is_user_input_required", False)),
        skip_queue=bool(row.get("should_redemptions_skip_request_queue", False)),
        max_per_stream=int(mps.get("max_per_stream") or 0) if mps.get("is_enabled") else 0,
        max_per_viewer=int(mpu.get("max_per_user_per_stream") or 0) if mpu.get("is_enabled") else 0,
        cooldown_s=int(cool.get("global_cooldown_seconds") or 0) if cool.get("is_enabled") else 0,
        ours=ours, image=str(image.get("url_4x") or image.get("url_2x") or image.get("url_1x") or ""))


def _twitch_body(r: Reward) -> dict:
    body: dict = {"title": r.title.strip()[:TITLE_MAX["twitch"]], "cost": max(1, int(r.cost)),
                  "prompt": r.prompt[:PROMPT_MAX], "is_enabled": bool(r.enabled),
                  "is_user_input_required": bool(r.ask_text),
                  "should_redemptions_skip_request_queue": bool(r.skip_queue),
                  "is_max_per_stream_enabled": r.max_per_stream > 0,
                  "is_max_per_user_per_stream_enabled": r.max_per_viewer > 0,
                  "is_global_cooldown_enabled": r.cooldown_s > 0}
    if r.color:
        body["background_color"] = r.color
    if r.max_per_stream > 0:
        body["max_per_stream"] = int(r.max_per_stream)
    if r.max_per_viewer > 0:
        body["max_per_user_per_stream"] = int(r.max_per_viewer)
    if r.cooldown_s > 0:
        body["global_cooldown_seconds"] = int(r.cooldown_s)
    return body


def _twitch_list() -> list[Reward]:
    from sprigcast.output import twitch_auth

    def path(uid: str) -> str:
        return f"/channel_points/custom_rewards?broadcaster_id={uid}"

    scope = twitch_auth.REWARDS_SCOPE
    mine = {str(r.get("id")) for r in twitch_auth.helix_get(lambda uid: path(uid) + "&only_manageable_rewards=true",
                                                             scope=scope).get("data") or []}
    rows = twitch_auth.helix_get(path, scope=scope).get("data") or []
    return [_twitch_reward(row, str(row.get("id")) in mine) for row in rows]


def _twitch_save(r: Reward) -> Reward:
    from sprigcast.output import twitch_auth

    scope = twitch_auth.REWARDS_SCOPE
    if r.id:
        reply = twitch_auth.helix_send("PATCH", lambda uid: f"/channel_points/custom_rewards?broadcaster_id={uid}"
                                       f"&id={urllib.parse.quote(r.id)}", {**_twitch_body(r), "is_paused": r.paused},
                                       scope=scope)
    else:
        try:
            reply = twitch_auth.helix_send("POST", lambda uid: f"/channel_points/custom_rewards?broadcaster_id={uid}",
                                           _twitch_body(r), scope=scope)
        except twitch_auth.TwitchAuthError as exc:
            if "duplicate" in str(exc).lower():
                raise RewardError(f'Twitch already has a reward named "{r.title}". Pick another name.') from exc
            raise
    row = (reply.get("data") or [{}])[0]
    return _twitch_reward(row, True) if row else r


def _twitch_delete(reward_id: str) -> None:
    from sprigcast.output import twitch_auth

    twitch_auth.helix_send("DELETE", lambda uid: f"/channel_points/custom_rewards?broadcaster_id={uid}"
                           f"&id={urllib.parse.quote(reward_id)}", None, scope=twitch_auth.REWARDS_SCOPE)


# Kick --------------------------------------------------------------------------------------------------------

def _kick_reward(row: dict) -> Reward:
    return Reward(
        platform="kick", id=str(row.get("id") or ""), title=str(row.get("title") or ""),
        cost=int(row.get("cost") or 0), prompt=str(row.get("description") or ""),
        color=str(row.get("background_color") or ""), enabled=bool(row.get("is_enabled", True)),
        paused=bool(row.get("is_paused", False)), ask_text=bool(row.get("is_user_input_required", False)),
        skip_queue=bool(row.get("should_redemptions_skip_request_queue", False)),
        ours=bool(row.get("can_manage", False)))


def _kick_body(r: Reward) -> dict:
    body = {"title": r.title.strip()[:TITLE_MAX["kick"]], "cost": max(1, int(r.cost)),
            "description": r.prompt[:PROMPT_MAX], "is_enabled": bool(r.enabled), "is_paused": bool(r.paused),
            "is_user_input_required": bool(r.ask_text),
            "should_redemptions_skip_request_queue": bool(r.skip_queue)}
    if r.color:
        body["background_color"] = r.color
    return body


def _kick(call):
    from sprigcast.output import stream_details as sd

    try:
        if not sd.allowed("kick", "channel:rewards:write"):
            raise RewardError("Turn on Kick rewards, then sign in to Kick again once (Settings › Going Live › Destinations).")
        return sd._with_token("kick", call)
    except sd.NeedsSignIn as exc:
        raise RewardError(str(exc)) from exc
    except sd.DetailsError as exc:
        raise RewardError(str(exc)) from exc


def _kick_list() -> list[Reward]:
    from sprigcast.output import stream_details as sd

    return _kick(lambda token: [_kick_reward(row) for row in
                                sd._call("GET", f"{sd.KICK_API}/channels/rewards", token, who="Kick").get("data")
                                or []])


def _kick_save(r: Reward) -> Reward:
    from sprigcast.output import stream_details as sd

    def call(token: str) -> Reward:
        if r.id:
            url, method = f"{sd.KICK_API}/channels/rewards/{urllib.parse.quote(r.id)}", "PATCH"
        else:
            url, method = f"{sd.KICK_API}/channels/rewards", "POST"
        row = sd._call(method, url, token, _kick_body(r), who="Kick").get("data") or {}
        return _kick_reward({**row, "can_manage": True}) if row else r

    return _kick(call)


def _kick_delete(reward_id: str) -> None:
    from sprigcast.output import stream_details as sd

    _kick(lambda token: sd._call("DELETE", f"{sd.KICK_API}/channels/rewards/{urllib.parse.quote(reward_id)}",
                                 token, who="Kick"))


def kick_pending() -> list[dict]:
    """Kick redemptions still waiting (pending), oldest first: Kick's own rows (id, user_input, reward{id, title,
    cost}, redeemer{user_id, username}). Kick lists them to the app that made the reward. Worker thread."""
    from sprigcast.output import stream_details as sd

    rows = _kick(lambda token: sd._call("GET", f"{sd.KICK_API}/channels/rewards/redemptions?status=pending", token,
                                        who="Kick").get("data") or [])
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get("redemptions"), list):  # grouped by reward: give each its reward
            reward = row.get("reward") if isinstance(row.get("reward"), dict) else {}
            out += [{"reward": reward, **one} for one in row["redemptions"] if isinstance(one, dict)]
        else:
            out.append(row)
    return out


def kick_settle(redemption_ids: list[str], keep: bool) -> None:
    """Accept (keep) or reject (refund) Kick redemptions, up to 25 at once. Worker thread."""
    from sprigcast.output import stream_details as sd

    ids = [str(i) for i in redemption_ids if i][:25]
    if ids:
        _kick(lambda token: sd._call("POST", f"{sd.KICK_API}/channels/rewards/redemptions/"
                                             f"{'accept' if keep else 'reject'}", token, {"ids": ids}, who="Kick"))


# The list -----------------------------------------------------------------------------------------------------

def check(r: Reward, others: list[Reward]) -> str:
    """What's wrong with a reward before it's sent ("" when nothing): said in plain words for the window."""
    title = r.title.strip()
    if r.platform not in PLATFORMS:
        return "Pick Twitch or Kick."
    if not title:
        return "Give it a name."
    if len(title) > TITLE_MAX[r.platform]:
        return f"Names can be {TITLE_MAX[r.platform]} letters at most on {r.platform.title()}."
    if len(r.prompt) > PROMPT_MAX:
        return f"Descriptions can be {PROMPT_MAX} letters at most."
    if int(r.cost) < 1:
        return "It has to cost at least 1 point."
    same = [o for o in others if o.platform == r.platform and o.id != r.id and o.title.strip().lower() == title.lower()]
    if same:
        who = "another app" if not same[0].ours else "SprigCast"
        return f'{r.platform.title()} already has a reward named "{title}" (made by {who}). Pick another name.'
    if r.platform == "kick" and not r.id and sum(o.platform == "kick" for o in others) >= KICK_MOST:
        return f"Kick allows {KICK_MOST} rewards a channel. Delete one first."
    return ""


def list_rewards(platform: str) -> list[Reward]:
    """Every reward on that channel, ours marked, with the thumbnails kept here. Worker thread."""
    account = _signed_in(platform)
    found = _twitch_list() if platform == "twitch" else _kick_list() if platform == "kick" else []
    for r in found:
        r.thumbnail = str(thumbnail_path(r.platform, r.id) or "")
    found = sorted(found, key=lambda r: (not r.ours, r.cost, r.title.lower()))
    LAST[platform] = found
    LAST_FOR[platform] = account
    return found


def save(r: Reward, others: list[Reward] | None = None) -> Reward:
    """Make (no id) or change one of ours. Raises RewardError in plain words. Worker thread."""
    if r.id and not r.ours:
        raise RewardError("Another app made this reward, so only that app can change it.")
    problem = check(r, others or [])
    if problem and others and " already has a reward named " in problem:
        # The window's list may be old: a reward deleted or renamed on Twitch or Kick since (user 2026-12-06: deleted
        # "Barrel roll" on Twitch, renaming ours to it still said taken). Ask again before saying no.
        problem = check(r, list_rewards(r.platform))
    if problem:
        raise RewardError(problem)
    saved = _twitch_save(r) if r.platform == "twitch" else _kick_save(r)
    saved.thumbnail = str(thumbnail_path(saved.platform, saved.id) or "")
    if saved.id and LAST_FOR.get(saved.platform) == _signed_in(saved.platform):  # the list knows it at once
        LAST[saved.platform] = [*(x for x in LAST.get(saved.platform, []) if x.id != saved.id), saved]
    log.info("rewards: %s %s reward saved", "changed" if r.id else "made", r.platform)
    return saved


def delete(r: Reward) -> None:
    """Delete one of ours (and its thumbnail). Worker thread."""
    if not r.ours:
        raise RewardError("Another app made this reward, so only that app can delete it.")
    (_twitch_delete if r.platform == "twitch" else _kick_delete)(r.id)
    path = thumbnail_path(r.platform, r.id)
    if path is not None:
        path.unlink(missing_ok=True)
    log.info("rewards: deleted a %s reward", r.platform)


# Thumbnails (kept by SprigCast) ------------------------------------------------------------------------------

def _art_folder() -> Path | None:
    from sprigcast.community import data_file

    found = data_file("reward-art")
    return Path(found) if found else None


def thumbnail_path(platform: str, reward_id: str) -> Path | None:
    folder = _art_folder()
    if folder is None or not reward_id:
        return None
    path = folder / f"{platform}-{reward_id}.png"
    return path if path.is_file() else None


def set_thumbnail(platform: str, reward_id: str, picture: str) -> str:
    """Keep a picture as this reward's thumbnail (scaled to fit 112 x 112, PNG). "" picture removes it. Returns
    the kept file ("" when removed)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    folder = _art_folder()
    if folder is None or not reward_id:
        raise RewardError("Save the reward first.")
    target = folder / f"{platform}-{reward_id}.png"
    if not picture:
        target.unlink(missing_ok=True)
        return ""
    image = QImage(picture)
    if image.isNull():
        raise RewardError("That picture couldn't be read. Try a PNG or JPG.")
    folder.mkdir(parents=True, exist_ok=True)
    image.scaled(THUMB, THUMB, Qt.AspectRatioMode.KeepAspectRatio,
                 Qt.TransformationMode.SmoothTransformation).save(str(target), "PNG")
    return str(target)


def titles(platform: str = "twitch") -> list[str]:
    """Our rewards' names (for a plugin's reward picker), from the last list read: no web call."""
    return sorted({r.title for r in LAST.get(platform, []) if r.ours}, key=str.lower)

