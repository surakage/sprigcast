"""Add the SprigCast 24/7 commands, points, points games and timed messages to SprigCast's Chat Bot.

Run with SprigCast closed, using SprigCast's own Python:
    <SprigCast> --python -I chat_bot_247.py            (prints what it would change)
    <SprigCast> --python -I chat_bot_247.py --apply    (backs up chat-bot.json, then writes it)

Only adds: a command, alias or timed message you already have by that name or words is kept as yours.
"""
import json
import shutil
import sys
import time

from PySide6.QtCore import QCoreApplication

QCoreApplication.setOrganizationName("Slothbloom")
QCoreApplication.setApplicationName("SprigCast")
from sprigcast import chat_bot  # noqa: E402

ALL = ["twitch", "youtube", "kick"]
SITE = "sprigcast.slothbloom.com"
CUSTOM = [  # (name, aliases, reply, group)
    ("sprigcast", ["app", "software"], "Everything on this stream is SprigCast: a free, open-source streaming app for "
     f"Windows, Mac and Linux. Multistream, horizontal + vertical at once, plugins and a chat bot. No accounts, ads or "
     f"tracking. Get it at {SITE} 🌱", "SprigCast 24/7"),
    ("download", ["get"], f"Download SprigCast free: {SITE} 💚", "SprigCast 24/7"),
    ("music", ["song"], "The music was made for this stream. It plays from a SprigCast sound file playlist on shuffle, "
     "with Music Mode on 🎶", "SprigCast 24/7"),
    ("garden", ["about"], "Welcome to SprigCast 24/7 🦥 a live demo of SprigCast, the free streaming app. Chat to "
     "walk, play for Leaves, and trigger effects with !rain !fireflies !confetti !wakeup", "SprigCast 24/7"),
    ("walk", ["walkers", "critter"], "Chat and your Village Critter walks the garden! Then try !jump !wave !dance "
     "!sleep, or !walker to see which critter you are 🐾", "SprigCast 24/7"),
    ("games", ["play"], "Earn {pointsname} just by hanging out, then play: !slots !roulette !coinflip !duel @name "
     "!pot. Check yours with !points and the leaders with !top 🍃", "SprigCast 24/7"),
    ("website", ["site"], "SlothBloom: slothbloom.com 🌿", "SprigCast 24/7"),
]
# Rewards bought with Leaves: each plays its see-through clip in the SprigCast Showcase bloom (Also Does: Plays <leaf>)
REWARDS = [  # (name, aliases, cost, leaf, reply)
    ("rain", ["rainy"], 100, "Reward: Rain", "🌧️ {user} brought the rain to the garden. Cozy!"),
    ("fireflies", ["fireflie", "glow"], 75, "Reward: Fireflies", "✨ {user} called the fireflies!"),
    ("confetti", ["party"], 150, "Reward: Confetti", "🍃🎉 {user} threw leaf confetti everywhere!"),
    ("wakeup", ["wake", "poke"], 250, "Reward: Wake the sloth", "🦥 {user} woke the sloth! Good morning, garden!"),
]
PRESETS = ["lurk", "unlurk", "hug", "highfive", "bonk", "love", "8ball", "roll", "hydrate", "uptime", "commands",
           "so", "quote", "addquote", "raidwelcome"]  # not "coinflip": the points game owns !coinflip
TIMED = [
    f"🌱 You're watching SprigCast 24/7: a free, open-source streaming app for Windows, Mac and Linux. Get it at {SITE}",
    "🐾 Everything on screen is SprigCast. Say hi and watch your Village Critter walk in (Chat Walkers plugin)",
    "📺 SprigCast streams to Twitch, YouTube, Kick, TikTok and X at once, horizontal and vertical together. Type !sprigcast",
    "🍃 Chatting earns {pointsname} from SprigCast's chat bot. Try !slots, !roulette, !coinflip or !duel @friend",
    "🌧️ Spend {pointsname} to trigger SprigCast effects: !fireflies (75), !rain (100), !confetti (150), !wakeup (250)",
    "🔌 Bringing scenes from OBS, Streamlabs or Meld? SprigCast imports them. Free at " + SITE,
    "🏆 Who has the most {pointsname}? Type !top to see the leaderboard",
]


def main() -> int:
    apply = "--apply" in sys.argv
    path = chat_bot._path()
    data = chat_bot.load()
    have = {chat_bot._word(w) for c in data["commands"] for w in (c.get("name", ""), *(c.get("aliases") or ()))}
    added = []
    for name, aliases, reply, group in CUSTOM:
        if name in have:
            continue
        free = [a for a in aliases if a not in have]
        data["commands"].append({"name": name, "aliases": free, "reply": reply, "places": ALL, "who": "everyone",
                                 "cooldown_s": 30, "viewer_cooldown_s": 10, "enabled": True, "group": group})
        have.update([name, *free])
        added.append("!" + name)
    for name, aliases, cost, leaf, reply in REWARDS:
        if name in have:
            continue
        free = [a for a in aliases if a not in have]
        data["commands"].append({"name": name, "aliases": free, "reply": reply, "places": ALL, "who": "everyone",
                                 "cooldown_s": 45, "viewer_cooldown_s": 120, "enabled": True, "cost": cost,
                                 "group": "SprigCast 24/7 Rewards",
                                 "also": [{"kind": "sound", "target": leaf, "cooldown_s": 0, "who": "everyone"}]})
        have.update([name, *free])
        added.append(f"!{name} ({cost} Leaves)")
    data, presets = chat_bot.add_presets(data, [p for p in PRESETS if p not in have])
    added += ["!" + p for p in presets]
    data["points"] = {**data["points"], "enabled": True}
    games = dict(data.get("games") or {})
    games["enabled"] = True
    data["games"] = games
    timed = data["timed"]
    texts = {t.get("text") for t in timed["items"]}
    new_timed = [t for t in TIMED if t not in texts]
    timed["items"] += [{"id": f"sb247-{n}", "text": t, "places": ALL, "enabled": True, "group": "SprigCast 24/7"}
                       for n, t in enumerate(new_timed, 1)]
    timed.update(enabled=True, every_min=20, min_lines=2, shuffle=True)
    cleaned = chat_bot.clean(data)  # raises on a clash, before anything is written
    print("chat bot file:", path)
    print("commands added:", ", ".join(added) or "none")
    print("timed messages added:", len(new_timed), "(every 20 min, after 2 chat lines)")
    print("points on as", cleaned["points"]["name"], "| games on:",
          ", ".join(sorted(chat_games_words(cleaned))))
    if not apply:
        print("dry run: nothing written (add --apply)")
        return 0
    if path.exists():
        backup = path.with_name(f"chat-bot.before-247-{time.strftime('%Y%m%d-%H%M%S')}.json")
        shutil.copy2(path, backup)
        print("backup:", backup)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False), encoding="utf-8")
    print("written")
    return 0


def chat_games_words(cleaned):
    from sprigcast import chat_games

    return chat_games.words(cleaned["games"]).keys()


if __name__ == "__main__":
    sys.exit(main())
