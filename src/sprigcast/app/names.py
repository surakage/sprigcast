"""Short, readable names and status lines.

Device names and capture statuses are long ("Elgato Facecam MK.2", "capturing 1920x1080 @ 120, using 30,
shrunk to 1280x720"). The Inside list and inspector show a short version; the full text stays in tooltips.
"""

from __future__ import annotations
from sprigcast.app.modal import modal

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from sprigcast.app import theme
from sprigcast.app.card import BOX_HEIGHT, PRIMARY_PILL, CardDialog
from sprigcast.core.lang import tr, tt

# Brand words dropped from device names: the thing you plugged in matters, not who made it.
BRANDS = {"elgato", "logitech", "razer", "microsoft", "avermedia", "insta360", "obsbot", "anker", "creative",
          "corsair", "hyperx", "steelseries", "rode", "røde", "shure", "blue", "nvidia", "amd", "intel", "realtek",
          "usb", "hd", "fhd", "uhd", "4k", "1080p", "720p", "video", "device", "camera"}
MAX = 18


def _is_model(word: str) -> bool:
    """C920, MK.2, Wave:3, XLR, v2: short codes with a digit (or all-caps codes) that say nothing to a viewer."""
    bare = word.strip(".,:;-_")
    if not bare:
        return True
    if re.fullmatch(r"(mk|v|gen)\.?\d+", bare, re.IGNORECASE):
        return True
    return any(c.isdigit() for c in bare) and len(bare) <= 6


def short_name(original: str, fallback: str) -> str:
    """'Elgato Facecam MK.2' -> 'Facecam'; 'Logitech HD Pro Webcam C920' -> 'Pro Webcam'. Never empty."""
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", original or "")
    words = [w for w in re.split(r"\s+", text) if w]
    kept = [w for w in words if w.lower().strip(".,:") not in BRANDS and not _is_model(w)]
    name = " ".join(kept).strip(" -·:")
    if len(name) < 2:  # nothing left, or a stray letter of a model ("Elgato HD60 X" was named "X")
        name = fallback
    if len(name) > MAX:
        name = name[:MAX].rsplit(" ", 1)[0] if " " in name[:MAX] else name[: MAX - 1] + "…"
    return name


def sound_name(kind: str, device: str) -> str:
    """The name SprigCast gives a mic or desktop sound for a device ("Mic", "Mic (Wave)")."""
    base = "Desktop Sound" if kind == "audio_output" else "Mic"
    device = str(device or "default")
    return base if device == "default" else short_name(device, base)


def sound_name_is_ours(name: str, kind: str, device: str) -> bool:
    """True when a mic or desktop sound still has a name SprigCast made for its device, so a device change may
    rename it; a name the streamer chose ("[AIC] Microphone", which Streamer.bot steps use) never changes."""
    base = "Desktop Sound" if kind == "audio_output" else "Mic"
    device = str(device or "default")
    ours = {base, f"{base} ({device})", short_name(device, base)}
    if kind == "audio_output":  # (its name until 0.7 build 12)
        ours |= {"Desktop audio", f"Desktop audio ({device})"}
    return name in ours


def window_name(title: str, process: str = "") -> str:
    """A window is named after its app ('chrome.exe' -> 'Chrome'), else the last part of its title."""
    app = re.sub(r"\.exe$", "", (process or "").rsplit("\\", 1)[-1].rsplit("/", 1)[-1], flags=re.IGNORECASE)
    if re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+){2,}", app):  # a Mac's bundle id: com.apple.finder -> Finder
        app = app.rsplit(".", 1)[-1]  # (a leaf was named "Com.apple.finder", Mac build 32, row 197)
    if app:
        return app[:1].upper() + app[1:] if app.islower() else app
    part = (title or "").rsplit(" - ", 1)[-1].strip()
    return short_name(part, "Window") if part else "Window"


def window_app(title: str, process: str = "", app: str = "") -> str:
    """The app a window belongs to, for the window lists: its own name ("Google Chrome", "Calculator"), else the
    program's ('chrome.exe' -> 'Chrome')."""
    return (app or "").strip() or window_name(title, process)


_TAIL = re.compile(r"\s+[-\u2013\u2014|]\s+([^-\u2013\u2014|]+)$")


def window_detail(title: str, app: str, process: str = "") -> str:
    """Which window of that app: its title without the app's name on the end ("YouTube — Mozilla Firefox" ->
    "YouTube"), or "" when the title is only the app's name."""
    text = (title or "").strip()
    words = {w for w in re.findall(r"[a-z0-9]+", f"{app} {re.sub(r'(?i)[.]exe$', '', process or '')}".lower())
             if len(w) > 2}
    tail = _TAIL.search(text)
    if tail and words & set(re.findall(r"[a-z0-9]+", tail.group(1).lower())):
        text = text[:tail.start()].strip()
    return "" if text.lower() == (app or "").strip().lower() else text


_CAPTURE = re.compile(r"capturing (\d+)x(\d+)(?: @ (\d+))?(?:, using (\d+))?(?:, shrunk to (\d+)x(\d+))?")


def _res(w: int, h: int, fps: str | None) -> str:
    """1920x1080 @ 60 -> '1080p60'; odd sizes keep W×H, with the rate after a space: '1280×800 60 fps' (it read
    "1280×80060" on the Ubuntu PC, build 30, row 148)."""
    tall = min(w, h) if w * 9 == h * 16 or h * 9 == w * 16 or w * 3 == h * 4 else None
    if tall:
        return f"{tall}p" + (fps or "")
    return f"{w}×{h}" + (f" {fps} fps" if fps else "")


# A plugin's status is mostly news ("nothing owed", "3 walking", "off air: walkers come while live"): only words like
# these mean something is wrong (Dew, build 48: Go Live refused by "nothing owed"; V1 build 9: Chat Walkers off air
# showed a warning and "Something's wrong with this source").
PLUGIN_TROUBLE = ("can't", "couldn't", "isn't", "aren't", "already has", "connect ", "add a", "problem", "error",
                  "failed", "no model", "is off")


def from_a_plugin(kind: str) -> bool:
    """A leaf a plugin made (the store's or your own): anything that isn't one of SprigCast's own kinds. (User's PC,
    0.6 test build 1: Streamer Punishments' "nothing owed" showed as "Something's wrong with this source", so the
    check that its class came from the plugins folder by module name didn't hold there; a kind not built in is
    a plugin's either way, also while its plugin is still loading or was taken out.)"""
    from sprigcast.core.source import source_class

    if not kind:
        return False
    module = str(getattr(source_class(kind), "__module__", "") or "")
    return not module.startswith("sprigcast.") and kind not in _OWN_KINDS


# SprigCast's own kinds that have no source class (a sprig is drawn by the engine itself)
_OWN_KINDS = {"scene", "part", "show", "group", "folder"}


def plugin_trouble(status: str) -> bool:
    s = (status or "").lower()
    return any(word in s for word in PLUGIN_TROUBLE)


def short_status(status: str, kind: str = "") -> str:
    """The quiet tag for a row: '' when it's working, else one or two words. A plugin's (kind) news is no tag."""
    s = (status or "").lower()
    if not s or s in ("ok", "idle") or s.startswith(("capturing", "monitoring", "listening", "sound plays on desktop")):
        return ""
    if kind and from_a_plugin(kind):
        return "problem" if plugin_trouble(s) else ""
    if s.startswith("video can't play"):  # the page works; one video on it doesn't (sources/browser.py)
        return "no video"
    if s.startswith(("loading", "getting")):  # getting ready (a plugin fetching what it needs)
        return "starting"
    for words, tag in (("paused", "asleep"), ("not found", "not found"), ("disconnected", "unplugged"),
                       ("lost", "lost"), ("closed", "closed"), ("busy", "busy"), ("waiting", "waiting"),
                       ("starting", "starting")):
        if words in s:
            return tag
    return "problem"


# What plain_problem() calls each kind of leaf, for its two ways of saying it
THINGS = {"camera": ("this camera", "the camera"), "window_capture": ("this window", "the window"),
          "game_capture": ("this game", "the game"), "display_capture": ("this screen", "the screen"),
          "browser": ("this page", "the page"), "audio_input": ("this mic", "the mic"),
          "audio_output": ("this sound device", "the sound device"), "app_audio": ("this app sound", "the app sound"),
          "image": ("this picture", "the picture"), "": ("this source", "the source")}

# Statuses with a number or a name in them, as tr() templates: "5 walking" is looked up as "{n} walking"
STATUS_LINES = ("{n} walking", "{n} owed", "{n} waiting", "{n} on screen", "{n} checked in this month",
                "{n} of {of} place taken", "{n} of {of} places taken", "Getting the speech model ({n}%)",
                "speaking with the backup voice ({name})", "showing {name}", "{name} is here", "{name} holds it",
                "{name}: looking for your face", "{name} needs a newer SprigCast engine", "Can't read {name}",
                "can't read {name}", "couldn't speak: {name}",
                "Connect Twitch again once so {name} show (Settings › Going Live › Destinations)")
_STATUS_LINES = tuple((line, re.compile(re.sub(r"\\{(\w+)\\}", lambda m: f"(?P<{m[1]}>" + (
    ".+" if m[1] == "name" else r"\d+") + ")", re.escape(line)))) for line in STATUS_LINES)


def status_words(status: str) -> str:
    """A leaf's status in the chosen language, whether it's a fixed line or one of STATUS_LINES."""
    text = (status or "").strip()
    said = tr(text)
    if said != text:
        return said
    for line, shape in _STATUS_LINES:
        found = shape.fullmatch(text)
        if found:
            return tr(line, **{k: tr(v) if k == "name" else v for k, v in found.groupdict().items()})
    return said


def plugin_note(status: str, kind: str) -> str:
    """(V1) A plugin's own news as a sentence for the inspector's calm info note ("Waiting: walkers come when you go
    live."), or '' (it's working, it isn't a plugin, or that's real trouble: then it's a problem)."""
    text = (status or "").strip()
    if not text or text.lower() in ("ok", "idle") or not kind or not from_a_plugin(kind) or plugin_trouble(text):
        return ""
    text = status_words(text)  # before the capital and the full stop: the catalogs hold the status as it's written
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?", ")")) else text + "."


def plain_problem(status: str, kind: str) -> tuple[str, str] | None:
    """What's wrong with a source, in plain words, and the fix to offer: "pick" (choose it again),
    "retry" (start it again) or "" (nothing to press: it sorts itself out). None when it's fine."""
    tag = short_status(status, kind)
    if not tag or tag in ("asleep", "starting"):
        return None
    # each sentence is one template; the thing goes in with its article, so it fits the chosen language
    this, the = THINGS.get(kind, THINGS[""])
    this, the = tr(this), tr(the)
    if tag == "busy":
        return tr("Another app is using {this}. Close it there (Camera app, Teams, Discord, OBS…), "
                  "then try again.", this=this), "retry"
    if tag == "unplugged":
        return tr("{The} was unplugged. Plug it back in and it comes back by itself.",
                  The=the[:1].upper() + the[1:]), "pick"
    if tag == "closed" or (tag == "not found" and kind in ("window_capture", "game_capture")):
        return tr("That window isn't open. Open the app, or pick another window."), "pick"
    if tag == "not found":
        if kind == "image":
            return tr("The picture file was moved or deleted. Pick it again."), "pick"
        return tr("SprigCast can't find {this}. Is it plugged in and switched on?", this=this), "pick"
    if tag == "lost":
        return tr("Lost {the} for a moment. SprigCast keeps trying; you can also try now.", the=the), "retry"
    if tag == "waiting":
        if "chat" in kind:  # a chat box or ticker drawn already, with no messages yet (Dew's app sweep, 12-08)
            return tr("Waiting for chat."), ""
        return tr("Waiting for {the} to start.", the=the), ""
    if tag == "no video":
        if "h.264" in (status or "").lower():
            return tr("A video on this page can't play: it's H.264 (MP4), which SprigCast's page engine can't play "
                      "yet. The rest of the page still shows."), ""
        return tr("A video on this page can't play: its format isn't supported. The rest of the page still shows."), ""
    detail = status_words((status or "").strip().rstrip("."))
    return tr("Something's wrong with {this}: {detail}.", this=this, detail=detail), "retry"


def status_summary(status: str, size: tuple[int, int] | None = None, kind: str = "") -> str:
    """One short line for the inspector: '1080p120 → 720p30', 'Working · 1280×720', 'Not found'."""
    m = _CAPTURE.search(status or "")
    if m:
        w, h, fps, using, sw, sh = m.groups()
        got = _res(int(w), int(h), fps)
        out_w, out_h = (int(sw), int(sh)) if sw else (int(w), int(h))
        if size and size[0] and size[1] and (int(size[0]), int(size[1])) != (out_w, out_h):
            # (Dew, 0.7 build 5 PC: "1080p" for a 1280x720 leaf) the picture the leaf really gets is said too
            return f"{got} → {_res(int(size[0]), int(size[1]), using or fps)}"
        if using or sw:
            return f"{got} → {_res(out_w, out_h, using or fps)}"
        return got
    tag = short_status(status, kind)
    if tag:
        return tag[:1].upper() + tag[1:]
    if size and size[0]:
        return f"{size[0]}×{size[1]}"
    return ""


class NameDialog(CardDialog):
    """After adding: use the short name (editable) or keep the device's original name."""

    def __init__(self, short: str, original: str, parent: QWidget | None = None):
        super().__init__("Name it", parent, width=460)
        self.original = original
        root = self.body
        hint = QLabel(original)
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        root.addWidget(hint)
        self.edit = self.line_edit()
        self.edit.setMinimumHeight(BOX_HEIGHT)
        self.edit.setText(short)
        self.edit.selectAll()
        root.addWidget(self.edit)
        row = QHBoxLayout()
        row.setSpacing(8)
        keep = QPushButton(tt("Keep full name"))
        keep.setStyleSheet(theme.button_style(17, "9px 18px"))
        keep.setAutoDefault(False)
        keep.clicked.connect(self._keep)
        use = QPushButton(tt("Use this name"))
        use.setStyleSheet(PRIMARY_PILL)
        use.setDefault(True)
        use.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        use.clicked.connect(self.accept)
        for button in (keep, use):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addStretch(1)
        row.addWidget(keep)
        row.addWidget(use)
        root.addSpacing(4)
        root.addLayout(row)
        self.choice = short
        self.edit.setFocus()

    def _keep(self) -> None:
        self.edit.setText(self.original)
        self.accept()

    def name(self) -> str:
        return self.edit.text().strip() or self.original


def ask_name(parent: QWidget | None, short: str, original: str) -> str:
    """Offer the short name; returns what to call it. Skipped when the short name is the original."""
    if not original or short == original:
        return short or original
    dialog = NameDialog(short, original, parent)
    return dialog.name() if modal(dialog) else short


def sort_key(name: str) -> tuple:
    """A name's place in A–Z order as people read it: a leading emoji or symbol is skipped ("🟣 Elgato" under E),
    case doesn't count, and numbers count as numbers ("Chat 2" before "Chat 10"). The whole name breaks ties."""
    import re

    text = name.casefold()
    start = next((i for i, ch in enumerate(text) if ch.isalnum()), len(text))
    words = [(0, int(part), "") if part.isdigit() else (1, 0, part)
             for part in re.split(r"(\d+)", text[start:].strip()) if part]
    return (words, text)
