"""What viewers did in the SprigCast Twitch extension, played in SprigCast (on the UI thread).

extension_link collects the acts (with each viewer's Twitch id and name, looked up by SprigCast, so no viewer can
pass as another) and hands them here every few seconds. Each act goes to the plugin it's for, which checks it the way
its chat command would (cooldowns, points, what's on screen) and says what to tell the viewer. The answers go back
to each viewer alone.

    catch    the Catch button: a Basket bought with Bits at the critter out now (Critter Catch)
    request  Viewer Requests: an item off the streamer's list, for the streamer's OK (points taken now, given back
             if they say no)
    throw    Acorn Toss: something thrown at a spot on the video, for points or Bits
    meme     Critter Memes: a picture with a caption (for the streamer's OK unless that's off)
    guess    Word Bloom: a word, played as if typed in Twitch chat
    bingo    Critter Bingo: the viewer pressed Bingo (their card is checked)
    punish   Streamer Punishments: a line off the Punish page, for the Chat Bot's points
    drawing  Doodle Patch: a viewer's drawing (its picture fetched from the helper by extension_link), for the
             streamer's yes: Small Corner for points, Big Card or Spotlight for Bits (a no keeps a turn)
    wheel    Lucky Leaf Wheel: a letter, an answer or a contestant's move, played as if typed in Twitch chat (free)
    answer   Canopy Quiz: a Final Bloom wager or answer, played as if typed in Twitch chat (nobody else sees it)
    face     a free face filter on the streamer's webcam (Critter Faces); one for Bits is a boost
    boost    a game's named boost, for Bits (extension_perks): a hint, a cast. Never lost: one that can't be
             played now waits in the viewer's Pouch

A subscriber gets part of the points an act took back (extension_perks, the tier Twitch told SprigCast).
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sprigcast import phone_viewers

log = logging.getLogger(__name__)

PART_OF = {"punish": "punishments", "catch": "critter_catch", "throw": "acorn_toss", "meme": "critter_memes", "guess": "word_bloom",
           "bingo": "critter_bingo", "stamp": "acorn_toss", "drawing": "doodle_patch", "wheel": "wheel_puzzle",
           "answer": "canopy_quiz", "bait": "pond_cast"}
NOT_ON = {"punishments": "Streamer Punishments isn't on right now.", "critter_catch": "Critter Catch isn't on right now.", "acorn_toss": "Acorn Toss isn't on right now.",
          "critter_memes": "Critter Memes isn't on right now.", "word_bloom": "Word Bloom isn't on right now.",
          "critter_bingo": "Critter Bingo isn't on right now.", "doodle_patch": "Doodle Patch isn't on right now.",
          "wheel_puzzle": "Lucky Leaf Wheel isn't on right now.",
          "canopy_quiz": "Canopy Quiz isn't on right now.", "pond_cast": "Pond Cast isn't on right now."}


def faces():
    """Critter Faces as SprigCast loaded it: a tool on the webcam with no leaf, so it's never in `found`."""
    import sys

    return sys.modules.get("sprigcast_plugin_critter_faces")


def voices():
    """Viewer Voices (Tools → Voices): part of SprigCast, not a plugin."""
    from sprigcast import voice_viewers

    return voice_viewers


def _loaded(kind: str):
    from sprigcast.extension_link import _loaded as loaded

    return loaded(kind)


def one(act: dict[str, Any], found: dict[str, dict]) -> str:
    """One act: what to tell the viewer ("" for nothing). A subscriber gets part of the points it took back."""
    from sprigcast import extension_perks

    back = extension_perks.back_of(int(act.get("tier") or 0))
    if not back:
        return _one(act, found)
    import time

    from sprigcast import chat_bot, viewer_requests

    key, name = phone_viewers.key_of(act.get("user")), str(act.get("name") or "")[:40]
    had, since = chat_bot.points_of(key), time.time()
    text = _one(act, found)
    part = (had - chat_bot.points_of(key)) * back // 100
    if part <= 0:
        return text
    chat_bot.refund(key, part, name)
    chat_bot.save_points()
    viewer_requests.lowered(key, part, since)
    return f"{text[:150]} Subscriber perk: {part:,} {viewer_requests._points("twitch")[1]} back."


def boost(act: dict[str, Any], found: dict[str, dict], key: str, name: str) -> str:
    """A game's boost for Bits: played now, or kept in the viewer's Pouch when it can't be (never lost)."""
    from sprigcast import acorn_extras, extension_perks

    part, item, bits = str(act.get("part", "")), str(act.get("id", ""))[:20], int(act.get("bits") or 0)
    if part not in extension_perks.BOOST_PARTS or not item.replace("_", "").isalnum():
        return ""
    if bits <= 0 and act.get("points") is True:
        # (user 2026-12-26: "cast uses points and cast on the extension uses points") one the game sells for the
        # streamer's points: the game checks and charges as its chat command does, and nothing is kept in a Pouch
        if part not in found:
            return "That game isn't on right now."
        play = getattr(_loaded(part), "extension_points", None)
        return str(play(key, name, item))[:160] if callable(play) else "That one is for Bits."
    saved = extension_perks.boost_item(part, item)
    if bits <= 0 and not (act.get("saved") is True and acorn_extras.pouch_take(key, saved)):
        return "That one is for Bits."
    module = faces() if part == "critter_faces" else voices() if part == "voices" else _loaded(part) if part in found else None
    play = getattr(module, "extension_boost", None)
    played, text = False, {"critter_faces": "Face filters aren't on right now.",
                           "voices": "Voices aren't on right now."}.get(part, "That game isn't on right now.")
    if play is not None:
        try:
            played, text = play(key, name, item)
        except Exception:  # noqa: BLE001 (the Bits are kept below)
            log.info("twitch extension: a boost couldn't be played", exc_info=True)
            played, text = False, "Something went wrong."
    if played:
        return str(text)
    acorn_extras.pouch_add(key, saved, 1, name)
    return f"{str(text)[:110]} It's saved for you: use it any time, no more Bits needed."


def _one(act: dict[str, Any], found: dict[str, dict]) -> str:
    key, name, kind = phone_viewers.key_of(act.get("user")), str(act.get("name") or "A viewer")[:40], str(act.get("kind", ""))
    if act.get("from") == "phone" and kind not in phone_viewers.KINDS:
        return phone_viewers.NOT_YET
    if kind == "request":
        from sprigcast import viewer_requests

        return viewer_requests.request(key, name, str(act.get("id", "")), str(act.get("note", "")))
    if kind == "boost":
        return boost(act, found, key, name)
    if kind == "face":  # a free face filter (Critter Faces checks it's free, one at a time and the wait)
        module = faces()
        if module is None:
            return "Face filters aren't on right now."
        return str(module.extension_pick(key, name, str(act.get("id", ""))[:20])[1])[:160]
    if kind == "voice":  # a free voice (Viewer Voices checks it's free; voices wait their turn)
        return str(voices().extension_pick(key, name, str(act.get("id", ""))[:20])[1])[:160]
    if kind == "move":  # a move button in a critter fight: free, the same as typing the move's number in chat
        if "chat_walkers" not in found:
            return "Chat Walkers isn't on right now."
        from sprigcast import walker_arena

        return str(walker_arena.extension_move(walker_arena.ARENA, key, str(act.get("round", "")),
                                               str(act.get("move", "")), time.monotonic()))[:60]
    if kind == "swap":  # a partner's move swapped for one it has unlocked: free, kept with the viewer's partner
        if "chat_walkers" not in found:
            return "Chat Walkers isn't on right now."
        from sprigcast import extension_link, partners

        text = str(partners.swap(key, str(act.get("out", "")), str(act.get("in", ""))))[:60]
        extension_link.LINK.partners_soon()  # their card shows the new four on the next round
        return text
    if kind == "team":  # their team of up to three for team battles, the lead first: free (partners checks it)
        if "chat_walkers" not in found:
            return "Chat Walkers isn't on right now."
        from sprigcast import extension_link, partners

        team = act.get("team")
        if not (isinstance(team, list) and 1 <= len(team) <= 3 and all(
                isinstance(t, list) and len(t) == 2 and isinstance(t[0], int) and not isinstance(t[0], bool)
                and isinstance(t[1], bool) for t in team)):
            return "Pick one to three of your critters."
        text = str(partners.set_team(key, [(int(num), glimmer is True) for num, glimmer in team]))[:60]
        extension_link.LINK.partners_soon()  # their card shows the new team (and lead) on the next round
        return text
    part = PART_OF.get(kind)
    if part is None:
        return ""
    module = _loaded(part) if part in found else None
    bits = int(act.get("bits") or 0)  # only when the helper checked Twitch's receipt
    if module is None:
        item = str(act.get("style", "")) if kind == "drawing" else str(act.get("id", ""))
        return _kept(key, name, kind, item, bits, buy=bool(act.get("buy"))) if bits > 0 else NOT_ON[part]
    if kind == "punish":
        return module.extension_buy(key, name, int(act.get("id") or 0), int(act.get("cost") or 0))
    if kind == "bait":  # Pond Cast's bait shop: points only (Pond Cast checks the bait, the count and the Leaves)
        buy = getattr(module, "extension_buy", None)
        if not callable(buy):
            return "Bait can't be bought from here yet."
        return str(buy({**module.PondCastSource.defaults, **found[part]}, key, name, str(act.get("id", "")),
                       _count(act.get("n"))))[:160]
    if kind == "catch":
        settings = {**module.CritterCatchSource.defaults, **found[part]}
        if act.get("partner") is True:  # Send Partner: free, the viewer's partner uses one move on the wild critter
            return module.extension_help(settings, key, name)
        if act.get("use"):  # an item from their bag, used on their partner (Critter Catch's own rules)
            use = getattr(module, "extension_use", None)
            return use(settings, key, name, str(act["use"])) if callable(use) else "Items can't be used from here yet."
        if act.get("buy"):  # the Basket shop: points for some of a kind, or a Bits pack (always lands in their bag)
            if bits > 0:
                return _pack(module, key, name, bits) or module.extension_throw(settings, key, name, bits=bits)
            return module.extension_buy(settings, key, name, str(act["buy"]), _count(act.get("n")))
        if act.get("jar"):  # one from their bag, by kind
            return module.extension_throw(settings, key, name, jar=str(act["jar"]))
        if act.get("from") == "phone" and settings.get("extension_button", True):
            from sprigcast import acorn_extras

            if not acorn_extras.pouch(key).get(module.SAVED_ITEM):  # (a Basket saved from Bits is thrown as ever)
                return phone_viewers.PICK_A_BASKET
        return module.extension_throw(settings, key, name, bits=bits)
    if kind == "throw":
        return module.from_viewer(key, name, str(act.get("id", "")), float(act.get("x") or 0), float(act.get("y") or 0),
                                  bits=bits, n=int(act.get("n") or 1), pouch=act.get("pouch") is True,
                                  note=str(act.get("note", "")))
    if kind == "stamp":
        return module.from_stamp(key, name, bits=bits)
    if kind == "meme":
        return module.from_viewer(key, name, str(act.get("id", "")), str(act.get("top", "")), str(act.get("bottom", "")),
                                  mood=str(act.get("mood") or "random"), credit=act.get("credit") is not False,
                                  bits=bits, saved=act.get("saved") is True)
    if kind == "drawing":
        return module.from_viewer(key, name, str(act.get("style", "")), str(act.get("picture", "")), bits=bits,
                                  saved=act.get("saved") is True)
    if kind == "guess":
        return module.extension_guess(key, name, str(act.get("word", "")))
    if kind == "wheel":
        return module.from_viewer(key, name, str(act.get("do", "")), str(act.get("value", "")), str(act.get("round", "")))
    if kind == "answer":
        wager = act.get("wager")
        return module.extension_answer(key, name, str(act.get("round", "")), str(act.get("text", "")),
                                       wager if isinstance(wager, int) and not isinstance(wager, bool) else None,
                                       act.get("all") is True)
    return module.from_viewer(key, name, str(act.get("round", "")))


def _count(n: Any) -> int:
    return n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 25 else 1


def _pack(module: Any, key: str, name: str, bits: int) -> str:
    """A Basket shop Bits pack into the viewer's bag. What the Bits buy comes from Critter Catch's own list by the
    amount Twitch's receipt names, never from what the page asked for; "" when no pack costs that."""
    pack = next((p for p in getattr(module, "SHOP_PACKS", ()) if p[0] == bits), None)
    if pack is None:
        return ""
    have = module.bag_add(key, pack[1], pack[2], name)
    return f"Thanks for the {bits} Bits! {pack[2]} {module.JARS[pack[1]][0]} added. You have {have}."


def _kept(key: str, name: str, kind: str, item: str, bits: int, part: str = "", buy: bool = False) -> str:
    """A Bits purchase for a plugin that isn't on: never lost, it waits in the viewer's Pouch (acorn_extras)."""
    from sprigcast import acorn_extras

    if kind == "boost":
        from sprigcast import extension_perks

        if part not in extension_perks.BOOST_PARTS or not item.replace("_", "").isalnum():
            part, item = "word_bloom", "hint"  # (the helper only passes known parts: Bits are still never lost)
        acorn_extras.pouch_add(key, extension_perks.boost_item(part, item[:20]), 1, name)
        return f"Thanks for the {bits} Bits! It's saved for you: use it when the game is on."
    if kind == "catch":
        if buy and (module := _loaded("critter_catch")) is not None and (told := _pack(module, key, name, bits)):
            return told  # a shop pack bought while the game is off: in their bag all the same
        acorn_extras.pouch_add(key, "basket", 1, name)
        return f"Thanks for the {bits} Bits! Your Basket is saved: it's thrown the next time you press Catch."
    if kind == "drawing":  # a Big Card or Spotlight: a turn for their next drawing
        style = item if item in ("card", "spotlight") else "card"
        acorn_extras.pouch_add(key, f"draw:{style}", 1, name)
        return f"Thanks for the {bits} Bits! Your turn is saved: use it when Doodle Patch is on."
    if kind == "meme":  # Snap the Streamer
        acorn_extras.pouch_add(key, "snap", 1, name)
        return f"Thanks for the {bits} Bits! Your snap is saved: use it when Critter Memes is on."
    known = item if item and (item.startswith(("sp:", "my:")) or item.isalpha()) else "acorn"
    acorn_extras.pouch_add(key, known[:40] if kind == "throw" else "acorn", 1, name)
    return f"Thanks for the {bits} Bits! It's in your Pouch: throw it when Acorn Toss is on."


def forget(act: dict) -> None:
    """Delete My Data, asked in the phone app (the helper checked who they are): this SprigCast's copy goes too."""
    from sprigcast import forget_viewer

    if act.get("from") == "phone" and (key := phone_viewers.key_of(act.get("user"))):
        forget_viewer.forget(key)


def kept_all(acts: list[dict]) -> dict[str, str]:
    """Paid acts that came while SprigCast isn't live for viewers: each waits in its viewer's Pouch."""
    told = {}
    for act in acts:
        uid = str(act.get("user", ""))
        if (key := phone_viewers.key_of(uid)) and int(act.get("bits") or 0) > 0:
            told[uid] = _kept(key, str(act.get("name") or "A viewer")[:40], str(act.get("kind", "")),
                              str(act.get("style") if act.get("kind") == "drawing" else act.get("id", "")),
                              int(act.get("bits") or 0), str(act.get("part", "")), buy=bool(act.get("buy")))
    return told


def handle(acts: list[dict], found: dict[str, dict]) -> dict[str, str]:
    """Every act waiting, oldest first: {the viewer as the helper named them: what to tell that viewer} (their last answer)."""
    told: dict[str, str] = {}
    for act in acts:
        uid = str(act.get("user", ""))
        if not phone_viewers.key_of(uid):
            continue
        if act.get("kind") == "forget":
            told.pop(uid, None)
            forget(act)
            continue
        try:
            text = one(phone_viewers.cleaned(act), found)
        except Exception:  # noqa: BLE001 (one bad act never stops the rest)
            log.info("twitch extension: a viewer's %s couldn't be played", act.get("kind"), exc_info=True)
            text = "Something went wrong. Try again."
        if text:
            told[uid] = text[:200]
        # One line an act (Maple 2026-12-26: a viewer's throws left no trace, so nobody could say what happened to
        # them): what kind, with Bits or not, and the answer without the viewer's name.
        name = str(act.get("name") or "")
        said = text.replace(name, "(viewer)") if len(name) >= 3 else text
        log.info("twitch extension: a viewer's %s%s: %s", str(act.get("kind", ""))[:12],
                 " (Bits)" if int(act.get("bits") or 0) > 0 else "", said[:90] or "(no answer)")
    return told
