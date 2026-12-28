"""One poll everywhere you're live, and Twitch predictions.

A poll goes to each place in the way that place allows, and the votes add up into one result:

* Twitch: its own poll (Helix /polls), votes from the poll's live events. Channel points voting (extra votes for
  points) is Twitch's own choice.
* YouTube: its own poll in the live chat (liveChatMessages pollEvent, 2 to 4 choices), closed and counted at the end.
* Kick and TikTok, whose APIs have no polls: chatters type the choice's number (or !vote 2). One vote each.
  Accounts on the Ignore List (and bots, your own accounts) don't count, as everywhere else in the Chat Bot.

Predictions are Twitch's own (channel points): start, lock, pay out or cancel. Twitch keeps the points.

POLL and PREDICTION keep the open one; listeners hear "poll" or "prediction" on whatever thread changed it (a
window hands it to its own thread). Calls to the platforms make web requests: run start/end on a worker. Nothing
here writes names to the log.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict, dataclass, field

log = logging.getLogger(__name__)

POLLS_SCOPE = "channel:manage:polls"
PREDICTIONS_SCOPE = "channel:manage:predictions"
SCOPES = (POLLS_SCOPE, PREDICTIONS_SCOPE)
NATIVE = ("twitch", "youtube")  # places with a poll of their own
CHAT_VOTES = ("kick", "tiktok")  # places that vote by typing a number
TITLE_MOST = 60  # Twitch's longest poll title (YouTube takes 100: the shorter one fits both)
CHOICE_MOST = 25  # Twitch's longest choice (YouTube 35)
CHOICES_MOST = 5  # Twitch takes 2 to 5; YouTube 2 to 4 (a fifth choice leaves YouTube out)
YOUTUBE_CHOICES_MOST = 4
SECONDS_LEAST, SECONDS_MOST = 15, 1800  # Twitch's limits for a poll
PREDICTION_TITLE_MOST = 45
OUTCOME_MOST = 25
OUTCOMES_MOST = 10
WINDOW_LEAST, WINDOW_MOST = 30, 1800  # how long a prediction takes guesses
_VOTE = re.compile(r"^\s*(?:!vote\s+)?#?([1-9])\s*$", re.IGNORECASE)


class PollError(Exception):
    """Worded for the person."""


@dataclass
class Poll:
    title: str
    choices: list[str]
    seconds: int
    places: list[str]
    started: float = field(default_factory=time.time)
    votes: dict[str, list[int]] = field(default_factory=dict)  # place -> votes per choice
    ids: dict[str, str] = field(default_factory=dict)  # twitch: poll id, youtube: "video|message id"
    failed: dict[str, str] = field(default_factory=dict)  # place -> why it couldn't run there
    open: bool = True
    voters: set[str] = field(default_factory=set)  # "platform:user" of chat voters (one vote each)

    def totals(self) -> list[int]:
        out = [0] * len(self.choices)
        for counts in self.votes.values():
            for n, count in enumerate(counts[: len(out)]):
                out[n] += int(count)
        return out

    def ends(self) -> float:
        return self.started + self.seconds

    def data(self) -> dict:
        totals = self.totals()
        best = max(totals) if any(totals) else 0
        return {"title": self.title, "choices": list(self.choices), "seconds": self.seconds, "places": list(self.places),
                "started": self.started, "ends": self.ends(), "open": self.open, "totals": totals,
                "byPlace": {k: list(v) for k, v in self.votes.items()}, "failed": dict(self.failed),
                "winners": [n for n, t in enumerate(totals) if best and t == best]}


@dataclass
class Prediction:
    id: str
    title: str
    outcomes: list[dict]  # {"id", "title", "users", "points"}
    window: int
    started: float = field(default_factory=time.time)
    state: str = "open"  # open, locked, resolved, canceled
    winner: str = ""  # the winning outcome's id

    def data(self) -> dict:
        return asdict(self)


class Polls:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.poll: Poll | None = None
        self.prediction: Prediction | None = None
        self._listeners: list = []

    def listen(self, fn) -> None:
        self._listeners.append(fn)

    def unlisten(self, fn) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _changed(self, kind: str) -> None:
        for fn in list(self._listeners):
            try:
                fn(kind)
            except Exception:
                log.debug("polls listener failed", exc_info=True)

    def status(self) -> dict:
        with self._lock:
            return {"poll": self.poll.data() if self.poll else None,
                    "prediction": self.prediction.data() if self.prediction else None}

    # Chat votes (the hub, each line) ----------------------------------------------------------------------

    def chat_line(self, message) -> bool:
        """A Kick or TikTok line: a vote when it's a choice's number. True when it counted."""
        poll = self.poll
        platform = str(getattr(message, "platform", ""))
        if poll is None or not poll.open or platform not in poll.votes or platform in poll.ids:
            return False
        if getattr(message, "notice", False) or getattr(message, "kind", ""):
            return False
        found = _VOTE.match(str(getattr(message, "text", "") or ""))
        if not found:
            return False
        choice = int(found.group(1)) - 1
        if choice >= len(poll.choices) or time.time() > poll.ends():
            return False
        from sprigcast import ignored

        if ignored.skip(message):
            return False
        who = f"{platform}:{getattr(message, 'user_id', '') or str(getattr(message, 'user', '')).lower()}"
        with self._lock:
            if who in poll.voters or self.poll is not poll:
                return False
            poll.voters.add(who)
            poll.votes[platform][choice] += 1
        self._changed("poll")
        return True

    # Twitch's live events --------------------------------------------------------------------------------

    def handle(self, kind: str, event: dict) -> bool:
        """channel.poll.* and channel.prediction.* -> the open poll or prediction. True when handled."""
        if kind.startswith("channel.poll."):
            with self._lock:
                poll = self.poll
                if poll is None or poll.ids.get("twitch") != str(event.get("id") or ""):
                    return True
                order = {c.get("id"): n for n, c in enumerate(event.get("choices") or [])}
                counts = [0] * len(poll.choices)
                for choice in event.get("choices") or []:
                    n = order.get(choice.get("id"), -1)
                    if 0 <= n < len(counts):
                        counts[n] = int(choice.get("votes") or 0)
                poll.votes["twitch"] = counts
                if kind == "channel.poll.end":
                    poll.ids.pop("twitch", None)
                    poll.ids["twitch-done"] = str(event.get("id") or "")
            self._changed("poll")
            return True
        if kind.startswith("channel.prediction."):
            with self._lock:
                found = self.prediction
                pid = str(event.get("id") or "")
                if found is None or found.id != pid:
                    found = self.prediction = Prediction(pid, str(event.get("title") or ""), [], 0)
                found.outcomes = [{"id": str(o.get("id") or ""), "title": str(o.get("title") or ""),
                                   "users": int(o.get("users") or 0), "points": int(o.get("channel_points") or 0)}
                                  for o in event.get("outcomes") or []]
                if kind == "channel.prediction.lock":
                    found.state = "locked"
                elif kind == "channel.prediction.end":
                    found.state = "resolved" if event.get("status") == "resolved" else "canceled"
                    found.winner = str(event.get("winning_outcome_id") or "")
            self._changed("prediction")
            return True
        return False

    # Starting and ending (worker) --------------------------------------------------------------------------

    def start(self, title: str, choices: list[str], seconds: int = 120, places: list[str] | None = None,
              points_per_vote: int = 0, youtube_videos: list[str] | None = None) -> dict:
        """Start one poll in `places` (default: where chat is read). Raises PollError when it can start nowhere.
        points_per_vote: Twitch's channel points voting (0: off). youtube_videos: the live streams' video ids."""
        title = " ".join(str(title or "").split())[:TITLE_MOST]
        choices = [" ".join(str(c).split())[:CHOICE_MOST] for c in choices or [] if str(c).strip()]
        if not title:
            raise PollError("Give the poll a question.")
        if not 2 <= len(choices) <= CHOICES_MOST:
            raise PollError(f"A poll needs 2 to {CHOICES_MOST} choices.")
        seconds = max(SECONDS_LEAST, min(SECONDS_MOST, int(seconds)))
        with self._lock:
            if self.poll is not None and self.poll.open:
                raise PollError("A poll is already running. End it first.")
            poll = self.poll = Poll(title, choices, seconds, list(places or ("twitch", "youtube", "kick", "tiktok")))
        for place in poll.places:
            poll.votes[place] = [0] * len(choices)
        if "twitch" in poll.places:
            try:
                poll.ids["twitch"] = _twitch_poll(title, choices, seconds, points_per_vote)
            except PollError as exc:
                poll.failed["twitch"] = str(exc)
        if "youtube" in poll.places:
            if len(choices) > YOUTUBE_CHOICES_MOST:
                poll.failed["youtube"] = "YouTube polls take 4 choices at most."
            elif not youtube_videos:
                poll.failed["youtube"] = "SprigCast hasn't found the YouTube stream's chat yet."
            else:
                made = []
                for video in youtube_videos:
                    try:
                        made.append(f"{video}|{_youtube_poll(video, title, choices)}")
                    except PollError as exc:
                        poll.failed["youtube"] = str(exc)
                if made:
                    poll.ids["youtube"] = " ".join(made)
                    poll.failed.pop("youtube", None)
        for place in list(poll.failed):
            poll.votes.pop(place, None)
        if not poll.votes:
            with self._lock:
                self.poll = None
            raise PollError(next(iter(poll.failed.values()), "The poll couldn't start anywhere."))
        log.info("poll started in %d places (%d choices, %d s)", len(poll.votes), len(choices), seconds)
        self._changed("poll")
        return poll.data()

    def end(self) -> dict:
        """End the open poll everywhere and count it. Returns the result."""
        with self._lock:
            poll = self.poll
            if poll is None:
                raise PollError("No poll is running.")
            if not poll.open:
                return poll.data()
            poll.open = False
        if poll.ids.get("twitch"):
            try:
                _twitch_end_poll(poll.ids["twitch"])
            except PollError as exc:
                log.info("poll: Twitch's didn't end (%s)", exc)
        youtube, closed = [0] * len(poll.choices), False
        for made in (poll.ids.get("youtube") or "").split():  # one per live stream with its own chat
            video, _, message_id = made.partition("|")
            try:
                counts = _youtube_close(video, message_id)
            except PollError as exc:
                log.info("poll: YouTube's didn't close (%s)", exc)
                continue
            closed = True
            youtube = [a + b for a, b in zip(youtube, counts + [0] * len(youtube), strict=False)]
        if closed:
            poll.votes["youtube"] = youtube
        log.info("poll ended")
        self._changed("poll")
        return poll.data()

    def ends_now(self) -> bool:
        """Its time ran out (Kick and TikTok votes stop counting; the platforms end their own)."""
        poll = self.poll
        return bool(poll and poll.open and time.time() >= poll.ends())

    def predict(self, title: str, outcomes: list[str], window: int = 120) -> dict:
        title = " ".join(str(title or "").split())[:PREDICTION_TITLE_MOST]
        outcomes = [" ".join(str(o).split())[:OUTCOME_MOST] for o in outcomes or [] if str(o).strip()]
        if not title:
            raise PollError("Give the prediction a question.")
        if not 2 <= len(outcomes) <= OUTCOMES_MOST:
            raise PollError(f"A prediction needs 2 to {OUTCOMES_MOST} outcomes.")
        window = max(WINDOW_LEAST, min(WINDOW_MOST, int(window)))
        reply = _twitch("POST", "/predictions", {"broadcaster_id": "", "title": title, "prediction_window": window,
                                                 "outcomes": [{"title": o} for o in outcomes]}, PREDICTIONS_SCOPE)
        row = (reply.get("data") or [{}])[0]
        with self._lock:
            self.prediction = Prediction(str(row.get("id") or ""), title,
                                         [{"id": str(o.get("id") or ""), "title": str(o.get("title") or ""),
                                           "users": 0, "points": 0} for o in row.get("outcomes") or []], window)
        log.info("prediction started (%d outcomes)", len(outcomes))
        self._changed("prediction")
        return self.prediction.data()

    def settle(self, how: str, winner: str = "") -> dict:
        """how: "lock" (no more guesses), "resolve" (winner: the outcome's id or title) or "cancel" (points back)."""
        found = self.prediction
        if found is None or found.state in ("resolved", "canceled"):
            raise PollError("No prediction is running.")
        status = {"lock": "LOCKED", "resolve": "RESOLVED", "cancel": "CANCELED"}.get(how)
        if status is None:
            raise ValueError("how is lock, resolve or cancel")
        body = {"broadcaster_id": "", "id": found.id, "status": status}
        if how == "resolve":
            pick = next((o["id"] for o in found.outcomes if winner in (o["id"], o["title"])), "")
            if not pick:
                raise PollError("Pick the outcome that won.")
            body["winning_outcome_id"] = pick
            found.winner = pick
        _twitch("PATCH", "/predictions", body, PREDICTIONS_SCOPE)
        found.state = {"lock": "locked", "resolve": "resolved", "cancel": "canceled"}[how]
        log.info("prediction %s", found.state)
        self._changed("prediction")
        return found.data()


POLLS = Polls()


# The platforms ---------------------------------------------------------------------------------------------


def _twitch(method: str, path: str, body: dict, scope: str) -> dict:
    from sprigcast.output import twitch_auth

    try:
        return twitch_auth.helix_send(method, lambda uid: path, body, scope=scope, fill_id="broadcaster_id")
    except twitch_auth.TwitchAuthError as exc:
        raise PollError(str(exc)) from exc


def _twitch_poll(title: str, choices: list[str], seconds: int, points_per_vote: int) -> str:
    body: dict = {"broadcaster_id": "", "title": title, "choices": [{"title": c} for c in choices], "duration": seconds}
    if points_per_vote > 0:
        body.update(channel_points_voting_enabled=True, channel_points_per_vote=min(1_000_000, int(points_per_vote)))
    reply = _twitch("POST", "/polls", body, POLLS_SCOPE)
    return str(((reply.get("data") or [{}])[0]).get("id") or "")


def _twitch_end_poll(poll_id: str) -> None:
    _twitch("PATCH", "/polls", {"broadcaster_id": "", "id": poll_id, "status": "TERMINATED"}, POLLS_SCOPE)


def _youtube_poll(video: str, title: str, choices: list[str]) -> str:
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    def call(token: str) -> str:
        snippet = {"liveChatId": moderation._youtube_chat_id(token, video), "type": "pollEvent",
                   "pollDetails": {"metadata": {"questionText": title[:100],
                                                "options": [{"optionText": c[:35]} for c in choices]}}}
        made = sd._yt(token, "POST", "liveChat/messages?part=snippet", {"snippet": snippet})
        return str((made or {}).get("id") or "")

    try:
        return str(moderation._youtube(call, "youtube", video) or "")
    except moderation.ModerationError as exc:
        raise PollError(str(exc)) from exc


def _youtube_close(video: str, message_id: str) -> list[int]:
    """Close a YouTube poll; its final votes per choice."""
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    def call(token: str) -> list[int]:
        done = sd._yt(token, "POST", f"liveChat/messages/transition?id={message_id}&status=closed&part=snippet")
        options = (((done or {}).get("snippet") or {}).get("pollDetails") or {}).get("metadata", {}).get("options") or []
        return [int(o.get("tally") or 0) for o in options]

    try:
        return list(moderation._youtube(call, "youtube", video) or [])
    except moderation.ModerationError as exc:
        raise PollError(str(exc)) from exc
