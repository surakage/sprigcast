"""Add the SlothBloom 24/7 commands, points, points games and timed messages to SprigCast's Chat Bot.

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
    ("sprigcast", ["app", "software"], "This whole garden runs on SprigCast: a free, open-source streaming app for "
     f"Windows, Mac and Linux. No accounts, ads or tracking. Get it at {SITE} 🌱", "SlothBloom 24/7"),
    ("download", ["get"], f"Download SprigCast free: {SITE} 💚", "SlothBloom 24/7"),
    ("music", ["song", "lofi"], "All the lofi here was made for the SlothBloom Lofi Garden, playing on shuffle 24/7 "
     "🎶", "SlothBloom 24/7"),
    ("garden", ["about"], "Welcome to the SlothBloom Lofi Garden 🦥 Chill beats, a sleepy sloth and chat games all "
     "day. Type !walk to see what you can do!", "SlothBloom 24/7"),
    ("walk", ["walkers", "critter"], "Chat and your Village Critter walks the garden! Then try !jump !wave !dance "
     "!sleep, or !walker to see which critter you are 🐾", "SlothBloom 24/7"),
    ("games", ["play"], "Earn {pointsname} just by hanging out, then play: !slots !roulette !coinflip !duel @name "
     "!pot. Check yours with !points and the leaders with !top 🍃", "SlothBloom 24/7"),
    ("website", ["site"], "SlothBloom: slothbloom.com 🌿", "SlothBloom 24/7"),
]
# Rewards bought with Leaves: each plays its see-through clip in the Lofi Garden (Also Does: Plays <leaf>)
REWARDS = [  # (name, aliases, cost, leaf, reply)
    ("rain", ["rainy"], 100, "Reward: Rain", "🌧️ {user} brought the rain to the garden. Cozy!"),
    ("fireflies", ["fireflie", "glow"], 75, "Reward: Fireflies", "✨ {user} called the fireflies!"),
    ("confetti", ["party"], 150, "Reward: Confetti", "🍃🎉 {user} threw leaf confetti everywhere!"),
    ("wakeup", ["wake", "poke"], 250, "Reward: Wake the sloth", "🦥 {user} woke the sloth! Good morning, garden!"),
]
PRESETS = ["lurk", "unlurk", "hug", "highfive", "bonk", "love", "8ball", "roll", "hydrate", "uptime", "commands",
           "so", "quote", "addquote", "raidwelcome"]  # not "coinflip": the points game owns !coinflip
TIMED = [
    "🦥 Welcome to the SlothBloom Lofi Garden! Chill beats 24/7. Say hi and your critter walks in 🐾",
    f"🌱 This stream runs on SprigCast, a free streaming app for Windows, Mac and Linux: {SITE}",
    "🍃 You earn {pointsname} just by hanging out. Try !slots, !roulette or !coinflip, or !duel @friend",
    "🐾 Walker tricks: !jump !wave !dance !sleep. Type !walker to see your critter",
    "💧 Little reminder: drink some water and stretch. The sloth approves",
    "🎶 Studying, working or relaxing? Type !lurk and stay as long as you like",
    "🏆 Who has the most {pointsname}? Type !top to see the leaderboard",
    "🌧️ Spend your {pointsname} on the garden: !fireflies (75), !rain (100), !confetti (150) or !wakeup the sloth (250)",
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
                                 "group": "SlothBloom 24/7 Rewards",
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
    timed["items"] += [{"id": f"sb247-{n}", "text": t, "places": ALL, "enabled": True, "group": "SlothBloom 24/7"}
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
