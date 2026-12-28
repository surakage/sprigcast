"""Auto Mod's Blocked Words and Twitch's own blocked terms, kept as one list.

Twitch's list stops a line before anyone sees it (even when SprigCast is shut); Auto Mod's works on YouTube, Kick
and TikTok too. sync() makes both hold every word: Auto Mod's words go up to Twitch, and Twitch's terms come into
Auto Mod (a "*" in a Twitch term is its wildcard and comes in as written). Nothing is removed from either side:
taking a word off is done on the side you want it gone from (remove() for Twitch's).

Web calls: run on a worker. Nothing here writes the words to the log (they're the streamer's own).
"""

from __future__ import annotations

import logging
import urllib.parse

log = logging.getLogger(__name__)

SCOPE = "moderator:manage:blocked_terms"
TERM_LEAST, TERM_MOST = 2, 500  # Twitch's limits
PUSH_MOST = 300  # words sent to Twitch in one sync (each is its own call)


class TermsError(Exception):
    """Worded for the person."""


def _moderate(scope: str, call):
    from sprigcast.output import twitch_auth

    own = str((twitch_auth._load() or {}).get("login") or "")
    try:
        return twitch_auth._as_moderator(own, scope, call)
    except twitch_auth.NeedsReconnect as exc:
        raise TermsError("Connect Twitch again once to allow this (Settings › Going Live › Destinations).") from exc
    except twitch_auth.TwitchAuthError as exc:
        raise TermsError(str(exc)) from exc


def twitch_terms() -> list[dict]:
    """Twitch's blocked terms in your channel: [{"id", "text"}]."""
    from sprigcast.output import twitch_auth

    rows: list[dict] = []

    def call(token, where, cid):
        cursor = ""
        for _ in range(50):  # 100 a page
            page = f"/moderation/blocked_terms?{where}&first=100" + (
                f"&after={urllib.parse.quote(cursor)}" if cursor else "")
            reply = twitch_auth._send("GET", page, None, token, cid)
            rows.extend(reply.get("data") or [])
            cursor = str((reply.get("pagination") or {}).get("cursor") or "")
            if not cursor:
                break

    _moderate(SCOPE, call)
    return [{"id": str(r.get("id") or ""), "text": str(r.get("text") or "")} for r in rows if r.get("text")]


def add(text: str) -> None:
    from sprigcast.output import twitch_auth

    text = " ".join(str(text or "").split())
    if not TERM_LEAST <= len(text) <= TERM_MOST:
        raise TermsError(f"A Twitch blocked term is {TERM_LEAST} to {TERM_MOST} characters.")
    _moderate(SCOPE, lambda token, where, cid: twitch_auth._send(
        "POST", f"/moderation/blocked_terms?{where}", {"text": text}, token, cid))


def remove(term_id: str) -> None:
    from sprigcast.output import twitch_auth

    _moderate(SCOPE, lambda token, where, cid: twitch_auth._send(
        "DELETE", f"/moderation/blocked_terms?{where}&id={urllib.parse.quote(str(term_id))}", None, token, cid))


def plan(ours: list[str], theirs: list[str]) -> tuple[list[str], list[str]]:
    """(our words Twitch lacks, Twitch's terms we lack), compared without case or extra spaces."""
    def key(word: str) -> str:
        return " ".join(str(word).lower().split())

    have_ours = {key(w) for w in ours}
    have_theirs = {key(w) for w in theirs}
    up = [w for w in dict.fromkeys(" ".join(str(w).split()) for w in ours)
          if key(w) not in have_theirs and TERM_LEAST <= len(w) <= TERM_MOST]
    down = [w for w in dict.fromkeys(" ".join(str(w).split()) for w in theirs) if key(w) not in have_ours]
    return up, down


def sync() -> dict:
    """Make Auto Mod's Blocked Words and Twitch's blocked terms hold the same words. Returns {"toTwitch",
    "fromTwitch", "failed"} (counts)."""
    from sprigcast.chat import automod

    mod = automod.one()
    ours = list(mod.get().get("words") or [])
    theirs = [t["text"] for t in twitch_terms()]
    up, down = plan(ours, theirs)
    failed = 0
    for word in up[:PUSH_MOST]:
        try:
            add(word)
        except TermsError:
            failed += 1
    if down:
        mod.apply({"words": ours + down})
    sent = min(len(up), PUSH_MOST) - failed
    log.info("blocked words synced with Twitch: %d up, %d down, %d failed", sent, len(down), failed)
    return {"toTwitch": sent, "fromTwitch": len(down), "failed": failed + max(0, len(up) - PUSH_MOST)}
