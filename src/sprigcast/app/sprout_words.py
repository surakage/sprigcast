"""Sprouts in words: what each trigger and step is called here, its line icon, where + Add lists it, and the one line
that says what it's set to. No widgets (app/sprout_boxes.py, sprout_rows.py and sprouts_window.py show these)."""

from __future__ import annotations

import re
import string
from pathlib import PurePath
from typing import Any

from sprigcast import sprout_values, sprouts
from sprigcast.core.lang import tr, tt

WHEN_ICONS = {"reward": "cup", "command": "chat", "money": "gem", "gift": "gift", "live": "live", "offline": "power",
              "bloom": "bloom", "record": "record", "ad": "clock", "every": "clock", "follow": "heart", "sub": "star",
              "raid": "people", "first": "chat", "hype": "target", "clip": "clip", "word": "type", "hotkey": "hotkey",
              "clock": "clock", "value": "equal", "signal": "signal", "sap": "drops", "share": "link", "likes": "heart",
              "opens": "leaf", "program": "open", "you": "leaf"}
STEP_ICONS = {"glide": "move", "brightness": "bulb", "blur": "drops", "pixelate": "grid", "freeze": "pause",
              "spin": "redo", "flip": "mirror", "shake": "shot", "tint": "palette", "picture": "picture", "video": "film",
              "text": "type", "leaf": "eye", "sound": "sound", "mute": "mute", "read": "ear", "volume": "mixer",
              "bloom": "bloom", "clip": "clip", "say": "chat", "chat_mode": "lock", "live": "live", "record": "record",
              "shoutout": "star", "wait": "clock", "lights": "bulb", "punishment": "skull", "alert": "bell", "api": "wrench",
              "if": "split", "switch": "list", "while": "loop", "value": "equal", "get": "search", "until": "hourglass",
              "each": "people", "try": "shield", "leave": "out", "next": "skip", "signal": "signal",
              "wait_signal": "ear", "line": "file", "add_line": "filep", "notify": "bell", "key": "hotkey",
              "program": "open", "link": "link", "random": "random", "together": "layers", "repeat": "redo",
              "sprout": "leaf", "sprout_on": "eye", "end": "stop"}
GROUP_ICONS = {"Most Used": "star", "Chat": "chat", "Supporters": "heart", "Stream": "live", "Screen": "film",
               "Plugins": "plug", "This PC": "monitor", "Flow": "split", "Values": "equal", "Sound": "sound",
               "Viewers": "people", "Advanced": "wrench"}
API_ICONS = {"item.toggle": "eye", "item.place": "move", "item.place:by": "move", "item.order": "layers", "item.swap": "loop",
             "source.rotate": "redo", "source.set:text": "type", "source.set:url": "globe", "source.set:path": "picture",
             "source.refresh": "refresh", "source.standBy": "hourglass", "sprig.state": "sprig", "filter.set": "filters",
             "filter.set:value": "mixer", "bloom.quickLayout": "thirds", "transition.set": "fade", "screenshot.take": "shot",
             "sound.volume:by": "mixer", "sound.toggle": "mute", "sound.balance": "balance", "sound.monitor": "ear",
             "sound.vodSafe": "film", "sound.micFirst": "mic", "media.play": "play", "media.pause": "pause",
             "media.toggle": "clipplay", "media.stop": "stop", "media.restart": "undo", "media.next": "next",
             "media.previous": "previous", "media.seek": "stopwatch", "media.seek:by": "skip", "media.loop": "loop",
             "media.shuffle": "random", "audioSplit.set": "split", "audioSplit.setChannel": "appsound",
             "details.set:title": "pencil", "details.set:tags": "nametag", "stream.marker": "flag",
             "record.toggle_pause": "pause", "record.chapter": "ribbon", "clips.set": "clip", "camera.set": "vcam",
             "place.start": "dest", "place.stop": "power", "path.switch": "share", "garden.switch": "garden",
             "hotkey.run": "hotkey", "chat.announce": "bell", "chat.clear": "trash", "chat.unpin": "pinmsg",
             "poll.start": "checklist", "poll.end": "check", "prediction.start": "target", "prediction.settle:lock": "lock",
             "prediction.settle:cancel": "undo", "prediction.settle": "trophy", "chatbot.run": "chat", "chatbot.timers": "clock",
             "points.give": "gem", "chat.timeout": "hourglass", "chat.ban": "ban", "moderation.warn": "info",
             "reward.pause": "pause", "reward.resume": "play", "points.games": "gamepad", "giveaway.open": "gift",
             "giveaway.close": "lock", "giveaway.draw": "crown", "giveaway.end": "stop", "bet.open": "dice", "bet.lock": "lock",
             "bet.settle": "trophy", "bet.cancel": "undo"}
SPROUT_ICONS = ("leaf", "star", "bulb", "sound", "chat", "live", "bloom", "palette", "people", "clock", "target",
                "film", "picture", "mute", "skull", "gamepad", "gift", "heart", "smile", "shield")

# + Add beside When: (kind, the groups it's in)
WHEN_GROUPS: dict[str, tuple[str, ...]] = {
    "Most Used": ("reward", "command", "word", "follow", "sub", "money", "gift", "raid", "live", "every", "hotkey", "sap"),
    "Chat": ("command", "word", "first"),
    "Supporters": ("follow", "sub", "money", "gift", "raid", "share", "likes"),
    "Twitch": ("reward", "sub", "money", "raid", "hype", "ad", "clip"),
    "TikTok": ("gift", "share", "likes", "follow"),
    "Stream": ("live", "offline", "record", "ad", "every", "clip"),
    "Screen": ("bloom",),
    "This PC": ("hotkey", "clock", "value", "signal", "sap", "opens", "program"),
}
WHEN_ONLY = {"gift": "tiktok", "share": "tiktok", "likes": "tiktok", "hype": "twitch", "ad": "twitch"}  # one platform's own
# + Add Step: a kind, or (its name here, icon, kind, what's already picked)
_VALUE_TILES = (("Random Number", "random", "value", {"how": "random", "to": "1-100"}), ("Round||number", "target", "value", {"how": "round", "to": ""}),
                ("Join Words", "link", "value", {"how": "join", "to": ""}), ("Pick From List", "list", "value", {"how": "pick", "to": ""}))
STEP_GROUPS: dict[str, tuple] = {
    "Flow": ("if", "switch", "while", "repeat", "each", "random", "together", "wait", "until", "try", "next", "leave",
             "signal", "wait_signal", "end", "sprout", "sprout_on"),
    "Values": ("value", "get", *_VALUE_TILES),
    "Screen": ("glide", "shake", "spin", "flip", "tint", "brightness", "blur", "pixelate", "freeze", "picture", "video",
               "text", "leaf", "api:filter.set", "bloom"),
    "Sound": ("sound", "mute", "volume", "read"),
    "Stream": ("live", "record", "clip", "link"),
    "Chat": ("say", "chat_mode"),
    "Viewers": ("shoutout",),
    "Plugins": ("alert", "punishment"),
    "This PC": ("line", "add_line", "notify", "key", "program", "lights"),
    "Advanced": ("api",),
}
LOOPS = ("while", "repeat", "each")

FIELD_WORDS = {"platform": "Platform", "reward": "Reward", "word": "Command", "more": "Other Words", "places": "Platforms",
               "who": "Who", "cost": "Points", "least": "At Least", "most": "At Most", "gift": "Gift", "bloom": "Bloom",
               "state": "When It", "minutes": "Every", "what": "Which", "on": "Sprig", "in": "Bloom", "for_s": "For",
               "soft": "Softer", "size": "Size", "speed": "Speed", "how": "How", "strength": "Strength", "color": "Color",
               "item": "Sprig", "words": "Words", "show": "Show", "where": "Goes To", "x": "Right By", "y": "Down By",
               "turn": "Turn", "easing": "Easing", "wait": "Next Step Waits", "side": "From", "sound": "Sound",
               "muted": "Muted", "db": "Volume", "mode": "Mode", "turn_on": "Turn It On", "amount": "Amount", "go": "Do",
               "name": "Name", "seconds": "Wait", "file": "File", "place": "Place", "volume": "Volume", "time": "At",
               "days": "Days", "live_only": "Only While Live", "to": "Value", "sap": "Sap", "program": "Program",
               "times": "Times", "most_s": "At Most", "url": "Link", "key": "Key", "which": "Which Line",
               "number": "Line", "sprout": "Sprout", "list": "In", "of": "Of", "left": "Look At"}
CHOICE_WORDS = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok", "everyone": "Everyone",
                "subscribers": "Subscribers", "vips": "VIPs", "moderators": "Mods", "starts": "Starts", "stops": "Stops",
                "ends": "Ends", "any": "Any", "sub": "Sub", "resub": "Resub", "gift": "Gift Sub", "sideways": "Sideways",
                "upside_down": "Upside Down", "both": "Both", "light": "Light", "medium": "Medium", "strong": "Strong",
                "shield": "Shield Mode", "slow": "Slow Mode", "followers": "Followers Only", "emote": "Emote Only",
                "subs": "Subscribers Only", "live": "Go Live", "end": "End the Stream", "start": "Start", "stop": "Stop",
                "stay": "Where It Is", "by": "By Some Pixels", "center": "Center", "left": "Left", "right": "Right",
                "top": "Top", "bottom": "Bottom", "top_left": "Top Left", "top_right": "Top Right", "full": "Whole Screen",
                "bottom_left": "Bottom Left", "bottom_right": "Bottom Right", "off_left": "Off the Left",
                "off_right": "Off the Right", "off_top": "Off the Top", "off_bottom": "Off the Bottom",
                "at": "A Spot (%)", "home": "Back Where It Was", "smooth": "Smooth", "ease_out": "Ease Out",
                "ease_in": "Ease In", "linear": "Linear", "back": "Back", "bounce": "Bounce", "elastic": "Elastic",
                "own": "Its Own Way", "fade": "Fade", "slide": "Slide", "swipe": "Swipe", "up": "Top", "down": "Bottom",
                "anywhere": "Anywhere", "exact": "The Whole Message", "changes": "Changes", "reaches": "Reaches",
                "drops": "Drops To", "is": "Becomes", "opens": "Opens", "closes": "Closes", "on": "On", "off": "Off",
                "flip": "The Other Way", "random": "Random", "first": "First", "last": "Last", "number": "By Number",
                "mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}
MATH_WORDS = {"set": "Set", "add": "Add", "take": "Take Away", "times": "Times", "divide": "Divide", "round": "Round||number",
              "random": "Random", "join": "Join", "pick": "Pick One", "flip": "Flip", "clear": "Clear"}
MATH_FOR = {"whole": ("set", "add", "take", "times", "divide", "round", "random"),
            "yesno": ("set", "flip"), "list": ("add", "take", "clear"), "text": ("set", "join", "pick", "clear")}
MATH_FOR["decimal"] = MATH_FOR["whole"]
READ_WORDS = {"viewers": "Viewers", "points": "Their Points", "volume": "Volume", "muted": "Muted", "shown": "On Screen",
              "across": "Left Edge", "down": "Top Edge", "size": "Size", "turned": "Turned", "bloom": "Bloom",
              "title": "Title", "category": "Category", "time": "Time", "day": "Day"}
KIND_WORDS = {"text": "Text", "whole": "Whole Number", "decimal": "Decimal", "yesno": "Yes / No", "list": "List"}
KIND_ICONS = {"text": "type", "whole": "hash", "decimal": "deci", "yesno": "yes", "list": "list"}
LASTS_WORDS = {"always": "Always", "stream": "Each Stream", "run": "This Run"}
UNITS = {"for_s": "s", "seconds": "s", "minutes": "min", "db": "dB", "most_s": "s", "x": "px", "y": "px", "turn": "°"}
OP_WORDS = {"is": "Is", "not": "Is Not", "more": "More Than", "less": "Less Than", "has": "Has"}
ROLE_WORDS = {"everyone": "Anyone", "subscribers": "a Subscriber", "vips": "a VIP", "moderators": "a Mod"}
TEST_WORDS = {"role": "Viewer", "viewer": "Viewer's Name", "platform": "Platform", "message": "Their Message",
              "amount": "Amount", "chance": "Chance", "live": "Stream", "recording": "Recording", "bloom": "Bloom",
              "shown": "On Screen"}
# {fill-in}: its name in a chip
CHIPS = {"user": "Viewer", "message": "Their Message", "amount": "Amount", "what": "What They Sent", "platform": "Platform",
         "value:item": "This One", "value:problem": "What Went Wrong", "value:signal": "Signal's Words", "value:answer": "Link's Answer"}
FOLDER_MARK = "/"

# (Petal's mock: Ready-Made) a start for the usual ones; each is made as a new Sprout of your own, to finish there
READY = (
    ("Flash Bang", "bulb", [], [{"kind": "together", "do": [{"kind": "brightness", "for_s": 3, "soft": True},
                                                            {"kind": "shake", "strength": "strong", "for_s": 2}]}]),
    ("Upside Down", "mirror", [], [{"kind": "flip", "how": "upside_down", "for_s": 10}]),
    ("Mute Mic", "mute", [], [{"kind": "mute", "muted": True, "for_s": 10}]),
    ("Hydrate!", "clock", [{"kind": "every", "minutes": 30}],
     [{"kind": "say", "words": "Water break! Time for a sip 🌿"}]),
    ("Webcam Takeover", "move", [], [{"kind": "glide", "where": "center", "size": 180, "easing": "bounce", "for_s": 5},
                                     {"kind": "shake", "strength": "light", "for_s": 1}]),
    ("Raid Welcome", "people", [{"kind": "raid"}],
     [{"kind": "say", "words": "Welcome {user} and all {amount} of you!"}, {"kind": "shoutout", "who": ""}]),
    ("Dice Roll", "random", [{"kind": "command", "word": "dice"}],
     [{"kind": "value", "name": "dice", "how": "random", "to": "1-6"},
      {"kind": "if", "test": "words", "left": "{value:dice}", "op": "is", "right": "6",
       "do": [{"kind": "say", "words": "{user} rolled a 6!"}, {"kind": "shake", "strength": "strong", "for_s": 2}],
       "else": [{"kind": "say", "words": "{user} rolled a {value:dice}"}]}]),
    ("Hug Counter", "heart", [{"kind": "command", "word": "hug"}],
     [{"kind": "value", "name": "hugs", "how": "add", "to": "1", "keep": True},
      {"kind": "say", "words": "{user} hugs the sloth! That's {value:hugs} hugs."}]),
)


def number(value: float) -> str:
    return str(int(value)) if float(value) == int(value) else f"{value:g}"


def count(value: float) -> str:
    """On a label: 2,500."""
    return f"{int(value):,}" if float(value) == int(value) else f"{value:,g}"


def seconds_words(seconds: float) -> str:
    """3 s, 5 min, 1 min 30 s, 2 h."""
    if seconds < 60 or seconds != int(seconds):
        return f"{number(seconds)} {tr('s')}"
    whole = int(seconds)
    if whole % 3600 == 0:
        return f"{whole // 3600} {tr('h')}"
    minutes, rest = divmod(whole, 60)
    return f"{minutes} {tr('min')}" + (f" {rest} {tr('s')}" if rest else "")


def choice(value: Any) -> str:
    return tt(CHOICE_WORDS.get(str(value), str(value)))


def value_label(name: str) -> str:
    """A value's name as shown: names are kept small ("fortnite wins")."""
    return string.capwords(name)


def when_label(kind: str) -> str:
    return tt(sprouts.WHENS[kind][0]) if kind in sprouts.WHENS else tt("You")


def step_label(step: dict[str, Any]) -> str:
    if step["kind"] == "api" and step.get("do"):
        from sprigcast import sprout_actions

        found = sprout_actions.find(step["do"])
        return tt(found.label) if found else tt("SprigCast Action")
    if step["kind"] == "value" and step.get("how") in ("random", "round", "join", "pick"):
        return tt(next(t[0] for t in _VALUE_TILES if t[3]["how"] == step["how"]))
    return tt(sprouts.STEPS[step["kind"]][0])


def step_icon(step: dict[str, Any]) -> str:
    if step["kind"] == "api" and step.get("do"):
        from sprigcast import sprout_actions

        found = sprout_actions.find(step["do"])
        return API_ICONS.get(step["do"]) or GROUP_ICONS.get(found.group, "wrench") if found else "wrench"
    return STEP_ICONS.get(step["kind"], "leaf")


def sprout_icon(sprout: dict[str, Any]) -> str:
    name = "leaf" if sprout.get("icon") == "sprig" else sprout.get("icon") or ""
    if name in SPROUT_ICONS or name in STEP_ICONS.values():
        return name
    return step_icon(sprout["do"][0]) if sprout["do"] else "leaf"


def when_logo(when: dict[str, Any]) -> str:
    """The platform whose logo a trigger wears ("" for its line icon)."""
    if when["kind"] in ("gift", "share", "likes"):
        return "tiktok"
    if when["kind"] in ("hype", "ad", "clip"):
        return "twitch"
    places = when.get("places") or []
    return when.get("platform") or (places[0] if len(places) == 1 else "")


# Fill-ins ------------------------------------------------------------------------------------------------------

_FILL = re.compile(r"\{([a-z]+(?::[^{}|]+)?)(?:\|[^{}]*)?\}")


def chip_label(inside: str) -> str:
    """What a fill-in is called: "user" is Viewer, "value:hits" is Hits ("" when it isn't one)."""
    if inside in CHIPS:
        return tt(CHIPS[inside])
    head, _, name = inside.partition(":")
    if head == "value" and name:
        return value_label(sprout_values.plain(name))
    if head == "sap" and name:
        return value_label(name.replace(".", " ").replace("_", " ").replace("-", " "))
    return ""


def shown(words: str) -> str:
    """Words with each fill-in as its name."""
    return _FILL.sub(lambda m: chip_label(m[1]) or m[0], str(words))


# The garden's names, for the boxes that hold an id --------------------------------------------------------------

class Garden:
    """What a Sprout's steps can pick from: the open garden's leaves, sprigs, blooms and sounds."""

    def __init__(self, collection=None):
        from sprigcast.core import alert_versions
        from sprigcast.core.scene import SOUND_KINDS

        sources = list(getattr(collection, "sources", None) or [])
        scenes = list(getattr(collection, "scenes", None) or [])
        self.alerts = [str(a.get("name") or "") for s in sources if s.kind == "alerts" for a in alert_versions.mine(s.settings or {})
                       if a.get("name")]
        self.leaves = [(s.id, s.name) for s in sources if s.kind not in SOUND_KINDS and s.kind != "scene"]
        self.sounds = [(s.id, s.name) for s in sources if s.kind in SOUND_KINDS or s.kind == "media"]
        self.media = [(s.id, s.name) for s in sources if s.kind == "media"]
        self.pictures = [(s.id, s.name) for s in sources if s.kind in ("image", "slideshow", "gif")]
        self.texts = [(s.id, s.name) for s in sources if s.kind.startswith("text")]
        self.sprigs = [(s.id, s.name) for s in scenes if s.kind == "part" and not s.shape_of]
        self.blooms = [(s.id, s.name) for s in scenes if s.kind == "show"]
        self.screens = [s.id for k in ("game_capture", "display_capture", "window_capture", "camera")
                        for s in sources if s.kind == k]  # what a look is usually for, best first
        self.cameras = [s.id for s in sources if s.kind == "camera"]
        self.mics = [s.id for s in sources if s.kind == "audio_input"]
        self._names = {i: n for group in (self.leaves, self.sounds, self.sprigs, self.blooms) for i, n in group}

    def name(self, item_id: str) -> str:
        return self._names.get(item_id, "")

    def items_for(self, kind: str, field: str) -> list[tuple[str, str]]:
        if field == "bloom":
            return self.blooms
        if field == "sound":
            return self.media if kind == "sound" else self.sounds
        if field == "in":
            return self.blooms + self.sprigs
        if field == "item":
            return {"picture": self.pictures, "video": self.media, "text": self.texts}.get(kind, self.leaves)
        return []


# What a trigger or a step says in one line ----------------------------------------------------------------------

def reward_words(platform: str, reward_id: str) -> str:
    """The picked reward's name, as Tools › Rewards read them last (nothing is asked of Twitch here)."""
    from sprigcast import sprout_rewards

    rows = sprout_rewards.picker(platform)
    found = next((r for r in rows if r["id"] == reward_id), None)
    return found["title"] if found else "" if rows else tt("A Reward")  # (no list yet: it can't be told)


def file_name(path: str) -> str:
    """A file by its name; a folder with a slash."""
    if not path:
        return ""
    name = PurePath(path.replace("\\", "/").rstrip("/")).name
    return name + FOLDER_MARK if path.endswith(("/", "\\")) or not PurePath(name).suffix else name


class Need(Exception):
    """Something still has to be picked: what to say in its place."""


def _pick(what: str) -> str:
    raise Need(tt("Pick a {what}", what=tt(what)))


def _named(garden: Garden, item_id: str, what: str) -> str:
    return garden.name(item_id) or _pick(what)


def _stays(row: dict[str, Any]) -> str:
    return seconds_words(row["for_s"]) if row.get("for_s") else ""


def _amounts(row: dict[str, Any]) -> list[str]:
    return [tt("{n} or More", n=count(row["least"])) if row.get("least") else "",
            tt("Up to {n}", n=count(row["most"])) if row.get("most") else ""]


def _went_words(row: dict[str, Any]) -> list[str]:
    return [choice(row["how"]) + (f" {row['to']}" if row["how"] != "changes" and row["to"] else "")]


def _when_parts(row: dict[str, Any], garden: Garden) -> list[str]:
    kind = row["kind"]
    if kind == "reward":
        return [row["reward"] and reward_words(row["platform"], row["reward"]) or _pick("Reward")]
    if kind == "command":
        words = sprouts.words_of(row)
        return [", ".join("!" + w for w in words) if words else _pick("Command"), choice(row["who"]),
                tt("{n} Points", n=count(row["cost"])) if row["cost"] else ""]
    if kind == "word":
        said = ", ".join(w.strip() for w in row["words"].split(",") if w.strip())
        return [said or _pick("Word"), choice(row["who"]) if row["who"] != "everyone" else ""]
    if kind in ("money", "raid", "likes"):
        return _amounts(row)
    if kind == "gift":
        return [row["gift"] or tt("Any Gift"), *_amounts(row)]
    if kind == "sub":
        return [choice(row["what"]) if row["what"] != "any" else "", *_amounts(row)]
    if kind == "bloom":
        return [garden.name(row["bloom"]) or tt("Any Bloom")]
    if kind in ("record", "ad"):
        return [choice(row["state"])]
    if kind == "every":
        return [f"{number(row['minutes'])} {tr('min')}"]
    if kind == "clock":
        days = row["days"]
        return [row["time"], tt("Every Day") if len(days) == 7 else ", ".join(choice(d) for d in days),
                tt("Only While Live") if row["live_only"] else ""]
    if kind == "value":
        return [value_label(row["name"]) if row["name"] else _pick("Value"), *_went_words(row)]
    if kind == "sap":
        return [chip_label("sap:" + row["sap"]) if row["sap"] else _pick("Sap"), *_went_words(row)]
    if kind == "signal":
        return [value_label(row["name"]) if row["name"] else _pick("Name")]
    if kind == "program":
        return [file_name(row["program"]).removesuffix(FOLDER_MARK) if row["program"] else _pick("Program"), choice(row["state"])]
    places = row.get("places")
    every = sprouts.WHENS[kind][2].get("places")
    if places is not None and every and len(places) < len(every[2]):
        return [", ".join(choice(p) for p in places) or _pick("Platform")]
    return []


def question(row: dict[str, Any], garden: Garden) -> str:
    """One question as words: Viewer Is a Subscriber, Bloom Is Gameplay, Hits Less Than 10."""
    test, op = row["test"], tt(OP_WORDS[row["op"]])
    right = shown(row["right"])
    if test == "chance":
        return tt("{n}% Chance", n=right or "50")
    if test in ("live", "recording"):
        return {("live", False): tt("Live"), ("live", True): tt("Not Live"), ("recording", False): tt("Recording"),
                ("recording", True): tt("Not Recording")}[test, row["op"] == "not"]
    if test == "role":
        right = tr(ROLE_WORDS.get(row["right"], "Anyone"))
    elif test == "platform":
        right = choice(row["right"] or "twitch")
    elif test in ("bloom", "shown"):
        right = garden.name(row["right"]) or tt("Pick a {what}", what=tt("Bloom" if test == "bloom" else "Sprig"))
    elif not right:
        right = "?"
    left = shown(row["left"]) or tt("Pick a {what}", what=tt("Value")) if test == "words" else tt(TEST_WORDS[test])
    return f"{left} {op} {right}"


def not_so(row: dict[str, Any], garden: Garden) -> str:
    """Why a question left a run out: Not on Gameplay, Not Live."""
    if row["test"] in ("live", "recording"):
        return question({**row, "op": "is" if row["op"] == "not" else "not"}, garden)
    name = garden.name(row["right"]) if row["test"] == "bloom" else ""
    if name:
        return tt("On {bloom}", bloom=name) if row["op"] == "not" else tt("Not on {bloom}", bloom=name)
    return f"{tt('Only If')} {question(row, garden)}"


def questions(rows: list[dict[str, Any]], any_of: bool, garden: Garden) -> str:
    return (f" {tr('or')} " if any_of else " · ").join(question(q, garden) for q in rows)


def asked(step: dict[str, Any]) -> list[dict[str, Any]]:
    """A block's question and its + And rows."""
    return [step, *(step.get("also") or [])]


def _api_parts(row: dict[str, Any], garden: Garden) -> list[str]:
    from sprigcast import sprout_actions

    if not row.get("do"):
        return [_pick("Action")]
    out = []
    for box in sprout_actions.boxes(row["do"]):
        value = row["fields"].get(box["name"])
        if value in (None, "", []):
            if box["required"]:
                _pick(box["label"])
            continue
        if isinstance(value, bool):
            out.append(tt("On") if value else tt("Off"))
        elif isinstance(value, list):
            out.append(", ".join(shown(v) for v in value))
        elif box["kind"] == "pick":
            out.append(tt(str(value)))
        elif box["kind"] == "file":
            out.append(file_name(str(value)))
        else:
            out.append(garden.name(str(value)) or f"{shown(str(value))} {tr(box.get('unit') or '')}".strip())
    return out[:3]


def _step_parts(row: dict[str, Any], garden: Garden) -> list[str]:
    kind = row["kind"]
    if kind == "lights":
        return _lights_parts(row)
    if kind == "api":
        return _api_parts(row, garden)
    if "on" in row and "on_kind" in row:
        said = [_named(garden, row["on"], "Sprig")]
        if kind == "glide":
            return [*said, choice(row["where"]), f"{number(row['size'])}%" if row["size"] != 100 else "",
                    f"{number(row['turn'])}°" if row["turn"] else ""]
        if kind in ("shake", "flip"):
            said.append(choice(row["strength" if kind == "shake" else "how"]))
        return [*said, _stays(row)]
    if kind in ("picture", "video"):
        return [file_name(row["file"]) or garden.name(row["item"]) or _pick("File"), _stays(row)]
    if kind == "sound":
        return [file_name(row["file"]) or garden.name(row["sound"]) or _pick("File")]
    if kind == "text":
        return [_named(garden, row["item"], "Text"), shown(row["words"]), _stays(row)]
    if kind == "leaf":
        return [_named(garden, row["item"], "Sprig"), tt("The Other Way") if row["flip"] else tt("Show") if row["show"] else tt("Hide"), _stays(row)]
    if kind == "mute":
        return [_named(garden, row["sound"], "Sound"), tt("The Other Way") if row["flip"] else "" if row["muted"] else tt("Unmute"), _stays(row)]
    if kind == "volume":
        return [_named(garden, row["sound"], "Sound"), f"{number(row['db'])} dB", _stays(row)]
    if kind == "bloom":
        return [_named(garden, row["bloom"], "Bloom"), _stays(row)]
    if kind in ("say", "read", "notify"):
        return [shown(row["words"]) or tt("Add the Words")] if row["words"] else [_pick_words()]
    if kind == "chat_mode":
        return [choice(row["mode"]), "" if row["turn_on"] else tt("Off")]
    if kind in ("live", "record"):
        return [choice(row["go"])]
    if kind == "shoutout":
        return [shown(row["who"]) or tt("Viewer")]
    if kind == "wait":
        return [seconds_words(row["seconds"]) + (f" {tr('to')} {seconds_words(row['most'])}" if row["most"] > row["seconds"] else "")]
    if kind == "punishment":
        return [row["name"] or _pick("Punishment")]
    if kind == "alert":
        if not row["alert"]:
            raise Need(tt("Pick an Alert"))
        return [row["alert"]]
    if kind in ("if", "while"):
        return [questions(asked(row), row["any"], garden)]
    if kind == "until":
        return [questions(asked(row), row["any"], garden), seconds_words(row["most_s"])]
    if kind == "switch":
        return [shown(row["left"]), tt("{n} Cases", n=len(row["cases"])) if len(row["cases"]) != 1 else tt("1 Case")]
    if kind == "value":
        return _value_parts(row)
    if kind == "get":
        of = garden.name(row["of"]) or (choice(row["of"]) if row["of"] else "")
        return [of, tt(READ_WORDS[row["what"]]), value_label(row["name"]) if row["name"] else ""]
    if kind == "each":
        return [shown(row["list"]) or _pick("List")]
    if kind == "repeat":
        return [tt("{n} Times", n=number(row["times"]))]
    if kind == "signal":
        return [value_label(row["name"]) if row["name"] else _pick("Name"), shown(row["words"])]
    if kind == "wait_signal":
        return [value_label(row["name"]) if row["name"] else _pick("Name"), seconds_words(row["most_s"])]
    if kind == "line":
        return [file_name(row["file"]) or _pick("File"), choice(row["which"]) if row["which"] != "number" else
                tt("Line {n}", n=number(row["number"]))]
    if kind == "add_line":
        return [file_name(row["file"]) or _pick("File"), shown(row["words"])]
    if kind == "key":
        return [row["key"] or _pick("Key")]
    if kind == "program":
        return [file_name(row["program"]).removesuffix(FOLDER_MARK) or _pick("Program")]
    if kind == "link":
        return [re.sub(r"^https?://([^/]+).*$", r"\1", row["url"]) or _pick("Link"), shown(row["words"])]
    if kind in ("sprout", "sprout_on"):
        found = sprouts.get(row["sprout"])
        return [found["name"] if found else _pick("Sprout"), choice(row["turn"]) if kind == "sprout_on" else ""]
    if kind in ("random", "together", "try"):
        n = len(row["do"])
        return [tt("{n} Steps", n=n) if n != 1 else tt("1 Step")]
    return []


def _pick_words() -> str:
    raise Need(tt("Add the Words"))


def _value_parts(row: dict[str, Any]) -> list[str]:
    if not row["name"]:
        return [_pick("Value")]
    how = row["how"]
    to = shown(row["to"])
    if how in ("flip", "clear"):
        return [value_label(row["name"]), tt(MATH_WORDS[how])]
    if how in ("random", "round", "join", "pick"):
        return [value_label(row["name"]), to.replace("-", f" {tr('to')} ") if how == "random" else to]
    return [value_label(row["name"]), f"{tt(MATH_WORDS[how])} {to}"]


def _lights_parts(row: dict[str, Any]) -> list[str]:
    from sprigcast import key_lights

    picked = row.get("lights") or []
    names = [x.name for x in key_lights.lights() if x.id in picked] if picked else []
    parts = [", ".join(names) or tt("All Lights"), "" if row.get("on", True) else tt("Off")]
    if row.get("on", True):
        parts += [str(row["color"]).upper() if row.get("color") else f"{int(row['kelvin'])} K" if row.get("kelvin") else "",
                  f"{int(row['brightness'])}%" if row.get("brightness") else ""]
    return [*parts, _stays(row)]


def summary(row: dict[str, Any], garden: Garden, step: bool = True) -> tuple[str, bool]:
    """What it's set to in one line, and whether something still has to be picked."""
    clean = (sprouts.clean_step if step else sprouts.clean_when)(row) or row
    try:
        parts = _step_parts(clean, garden) if step else _when_parts(clean, garden)
    except Need as need:
        return str(need), True
    return " · ".join(p for p in parts if p), False


def reason(why: str) -> str:
    """Why a step didn't work, as its red words."""
    why = why.strip().rstrip(".")
    return tr(why[:1].upper() + why[1:]) if why else tt("Didn't Work")


def result_words(result: dict[str, Any]) -> str:
    """What came of a test, when no row says it itself."""
    return reason(result["problem"]) if result.get("problem") and not result.get("stopped") and result.get("step", -1) < 0 else ""
