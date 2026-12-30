"""Rewards for Sprouts (user 2026-12-22 via Petal: Sprouts is the new name for Actions).

A Sprout's "When" can be a channel point reward on Twitch or Kick. This module is the reward half; Fir's Sprout
runner calls it:

- picker(platform): the rows of a Sprout's reward picker. Every reward on the channel is listed, but only the ones
  SprigCast made (in Tools > Rewards) can be picked: the others are greyed, with why. SprigCast never makes a reward
  for a Sprout by itself.
- RewardLink(sprout_id, platform): one Sprout's picked reward on one place. matches(event) says if a redemption is
  for it, admit(event) runs the spam gate and the Ignore List, done(event, ran) keeps the points when the Sprout ran
  or refunds them when it didn't, set_on(on) shows or hides the reward.

Rules (Petal's settings-07 notes, user OK 2026-12-22):
- A reward with "Skip the request queue" on is settled by Twitch or Kick at once, so it can't be refunded: the picker
  marks it "No Refunds" and done() never asks for a refund.
- A reward shows or hides only when its state changes, never again for the same state (each change is a call to
  Twitch or Kick, and the streamer may have changed it there by hand).
- Kick redemptions arrive by poll (chat/kick.py looks every few seconds while any Kick reward is linked), so they come
  a few seconds late.
"""

from __future__ import annotations

import logging

from sprigcast import community

log = logging.getLogger(__name__)

PLATFORMS = ("twitch", "kick")
NO_REFUNDS = "No Refunds"
NO_REFUNDS_WHY = "Skip the request queue is on for this reward, so its points can't be given back."
NOT_OURS_WHY = ("Made outside SprigCast, so SprigCast can't give its points back or show and hide it. "
                "Make one in Tools › Rewards.")


def _listed(platform: str) -> list:
    """The rewards last read for that place (community.reward_choices reads them again once a run)."""
    from sprigcast import rewards

    community.reward_choices(platform)  # (cheap) the first look this run also reads the list on a helper thread
    return list(rewards.LAST.get(platform, []))


def picker(platform: str) -> list[dict]:
    """A Sprout's reward picker for one place: SprigCast's own rewards first (by name), then the others, greyed.

    Each row: id, title, cost, usable (it can be picked), why (why not, "" when it can), no_refunds (Skip the request
    queue is on), tag ("No Refunds" or ""). An empty list: none read yet (not signed in, or the list is on its way)."""
    if platform not in PLATFORMS:
        return []
    rows = []
    for r in _listed(platform):
        if not r.id:
            continue
        ours = bool(r.ours)
        no_refunds = ours and bool(r.skip_queue)
        rows.append({"id": r.id, "title": r.title, "cost": int(r.cost), "usable": ours,
                     "why": "" if ours else NOT_OURS_WHY, "no_refunds": no_refunds,
                     "tag": NO_REFUNDS if no_refunds else ""})
    return sorted(rows, key=lambda row: (not row["usable"], row["title"].lower()))


def _reward(platform: str, reward_id: str):
    if not reward_id:
        return None
    from sprigcast import rewards

    return next((r for r in rewards.LAST.get(platform, []) if r.id == reward_id), None)


class RewardLink:
    """One Sprout's picked reward on one place (Twitch or Kick)."""

    def __init__(self, sprout_id: str, platform: str = "twitch"):
        if platform not in PLATFORMS:
            raise ValueError(f"Sprout rewards are on Twitch or Kick, not {platform}.")
        self.platform = platform
        key = f"sprout:{sprout_id}" + (":kick" if platform == "kick" else "")
        kind = community.KickReward if platform == "kick" else community.OwnReward
        self.reward = kind("Sprout", 1, key=key)
        self.reward.manages_on = True  # the Sprout shows and hides it (Tools > Rewards > Show In leaves it alone)
        self._on: bool | None = None  # the state last sent; None: nothing sent yet
        self.wanted = ""  # the reward the Sprout picked (self.id can be "" until Twitch's list is read)

    @property
    def id(self) -> str:
        return self.reward.id

    def pick(self, reward_id: str) -> str:
        """Use this reward ("" for none). Only SprigCast's own can be picked: anything else is refused ("" kept),
        and the reason comes back in plain words ("" when it was picked)."""
        reward_id = str(reward_id or "")
        listed = _reward(self.platform, reward_id)
        if reward_id and listed is not None and not listed.ours:
            return NOT_OURS_WHY
        self.wanted = reward_id
        if reward_id != self.id:
            self._on = None  # a new reward: its state isn't known yet
        title = str(getattr(listed, "title", "") or self.reward.title)
        cost = int(getattr(listed, "cost", 0) or self.reward.cost)
        self.reward.ensure(title, cost, picked=reward_id)
        return ""

    @property
    def no_refunds(self) -> bool:
        """Skip the request queue is on for the picked reward: its points can't be given back."""
        listed = _reward(self.platform, self.id)
        return bool(listed is not None and listed.skip_queue)

    def catch_up(self) -> bool:
        """Pick the wanted reward again when it wasn't taken: at opening SprigCast asks before Twitch's list of the
        account's rewards has been read, the pick gives way, and redeems went unmatched (24/7, build 8, 2026-12-28:
        four redeems played nothing). True when it is picked now."""
        if not self.wanted or self.id == self.wanted:
            return False
        self.pick(self.wanted)
        if self.id == self.wanted:
            log.info("sprouts: a reward picked once %s's list was read", self.platform)
            return True
        return False

    def matches(self, event) -> bool:
        """A redemption of this Sprout's reward."""
        if getattr(event, "kind", "") != "redeem" or getattr(event, "platform", "") != self.platform:
            return False
        reward_id = str(getattr(event, "reward_id", "") or "")
        if reward_id and reward_id == self.wanted and reward_id != self.id and not self.catch_up():
            # Twitch's list still unread: a redeem of it on this account says it is this account's reward
            self.reward.id = reward_id
            log.info("sprouts: a reward taken from its first redeem on %s", self.platform)
        return bool(self.id) and reward_id == self.id

    def admit(self, event, group: str) -> str:
        """The spam gate and Ignore List every SprigCast reward goes through: "" lets it through, else why not
        ("seen", "too fast", "ignored"). A too fast or ignored one is refunded, unless the reward has No Refunds."""
        if self.no_refunds:
            if not getattr(event, "test", False) and community.ignored_event(event):
                return "ignored"
            return community.gate(event, group)
        return community.gated(event, group, self.reward)

    def done(self, event, ran: bool) -> None:
        """The Sprout ran (keep the points) or couldn't (give them back). No Refunds: left as Twitch or Kick settled
        it."""
        ref = str(getattr(event, "ref", "") or "")
        if not ref or getattr(event, "test", False):
            return
        if self.no_refunds:
            if not ran:
                log.info("sprouts: a redemption couldn't run and its reward skips the queue, so no refund")
            return
        self.reward.settle(ref, ran)

    def set_on(self, on: bool) -> bool:
        """Show (on) or hide the reward, only when that's a change. True when it was sent."""
        on = bool(on)
        if not self.id or self._on == on:
            return False
        if self.platform == "twitch" and (community.is_gone(self.id) or not community.on_this_account(self.id)):
            return False  # another account's, or Twitch said it's gone: asked again next time
        self._on = on
        self.reward.change(enabled=on)
        log.info("sprouts: a reward %s on %s", "shown" if on else "hidden", self.platform)
        return True

    def forget(self) -> None:
        """The Sprout was deleted (or its When row removed): SprigCast stops looking for this reward. The reward
        itself stays on Twitch or Kick, as it was."""
        try:
            community._REWARDS.remove(self.reward)
        except ValueError:
            pass
