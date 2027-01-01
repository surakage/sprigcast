"""SprigCast in other languages (user 2026-11-28: Spanish and French first).

Every piece of text the window shows goes through tr("English text"), which gives it back in the language picked
in Settings → Look → Language, or as written when that language has no translation for it yet. Text with
something filled in names it: tr("Freeze for {seconds} s", seconds="5"). A person's own names (blooms, leaves,
places) never go through tr(), so a bloom called "Main" stays "Main".

The translations are data/lang/<code>.json, {"English": "translated"}. The language is read once, as SprigCast
starts: every window is built in it, so a change shows after a restart (Settings says so), the way the text size
does. tools/lang.py lists the text that has no translation yet.
"""

from __future__ import annotations

import json
import logging
import re
from functools import cache
from importlib import resources

log = logging.getLogger(__name__)

KEY = "appearance/language"
ENGLISH = "en"
# The languages SprigCast speaks, by their own names (someone who can't read the current one still finds theirs).
LANGUAGES = {"en": "English", "es": "Español", "fr": "Français"}
# Each language's locale for Qt's own words (the file picker's buttons) and for numbers and dates.
LOCALES = {"en": "en_US", "es": "es_ES", "fr": "fr_FR"}

_chosen: str | None = None


def chosen() -> str:
    """The language picked in Settings (English until one is), fixed for this run."""
    global _chosen
    if _chosen is None:
        import os

        code = os.environ.get("SPRIGCAST_LANGUAGE", "") or ENGLISH  # tests (always English), or to try one out
        try:
            from PySide6.QtCore import QCoreApplication, QSettings

            settings = QSettings() if QCoreApplication.organizationName() else QSettings("Slothbloom", "SprigCast")
            if not os.environ.get("SPRIGCAST_LANGUAGE"):
                code = str(settings.value(KEY, ENGLISH) or ENGLISH)
        except Exception:  # noqa: BLE001 - no Qt (a tool, a test): English
            pass
        _chosen = code if code in LANGUAGES else ENGLISH
    return _chosen


def use(code: str) -> None:
    """Speak this language from now on (tests, and the tool that checks each language's layouts)."""
    global _chosen
    _chosen = code if code in LANGUAGES else ENGLISH


@cache
def catalog(code: str) -> dict[str, str]:
    if code == ENGLISH:
        return {}
    try:
        text = resources.files("sprigcast.data").joinpath("lang", f"{code}.json").read_text(encoding="utf-8")
        return {k: v for k, v in json.loads(text).items() if isinstance(v, str) and v}
    except (OSError, ValueError) as exc:
        log.warning("language %s: its translations couldn't be read (%s): English instead", code, exc)
        return {}


def _plain(text: str, code: str) -> str:
    found = catalog(code).get(text)  # (no cache of its own: tr() also sees names and numbers, one-offs)
    if found is None:
        base = _bare(text)
        found = catalog(code).get(base, base) if base is not text else text
    return found


_NOTE = re.compile(r"^(.+?)\|\|[a-z][a-z ]*$")


def _bare(text: str) -> str:
    """"Light||theme": one English word with two meanings gets its own line in each language; English shows "Light".
    Without its own line, a language falls back to the plain word's."""
    if "||" not in text:
        return text
    match = _NOTE.match(text)
    return match.group(1) if match else text


# (user 2026-12-18 "make sure they all use their correct wording") the app's words say "this PC" on Windows;
# a Mac says "this Mac" and Linux "this computer", in English (the other languages keep their own word).
_PC_WORDS = (("this PC", "this {}"), ("This PC", "This {}"), ("your PC", "your {}"), ("Your PC", "Your {}"),
             ("the PC", "the {}"), ("The PC", "The {}"), ("PC's", "{}'s"))


@cache
def _machine() -> str:
    import sys

    return "" if sys.platform == "win32" else "Mac" if sys.platform == "darwin" else "computer"


def machine_words(text: str, title: bool = False, keys: bool = True) -> str:
    """`text` with "this PC" and the like in this system's own word (Mac, computer; Computer in a title), and on a
    Mac Ctrl+ shortcuts as ⌘; as it is on Windows."""
    if not _machine():
        return text
    # The other languages keep their own word (see _PC_WORDS): swapped first, "Checking Your Computer" would miss its
    # translation of "Checking Your PC" and show in English (Poppy, es/fr check on Linux 2026-12-24).
    english = _chosen == ENGLISH or chosen() == ENGLISH
    if english and "PC" in text:
        word = _machine().capitalize() if title else _machine()
        for old, new in _PC_WORDS:
            if old in text:
                text = text.replace(old, new.format(word))
        if "PC" in text:  # (Maple, Mac build 21) "a slower PC", "PC name", "YOUR PC CAN GROW TO", "PC room used"
            text = _ANY_PC.sub(lambda m: _pc_word(text, m, title), text)
    if english and "raphics" in text:  # (Lichen, Ubuntu build 22) Macs and most Linux computers have no graphics CARD: the GPU
        text = _GRAPHICS_CARD.sub(lambda m: _GPU_WORDS[m.group(0)], text)
    if keys and _machine() == "Mac":  # Qt's Ctrl shortcuts are Command on a Mac: say so the Mac way
        if "Ctrl+" in text:
            text = text.replace("Ctrl+Shift+", "⇧⌘").replace("Ctrl+Alt+", "⌥⌘").replace("Ctrl+", "⌘")
        if "Ctrl" in text:  # "Hold Ctrl to snap freely"
            text = _CTRL.sub("⌘", text)
    return text


_GPU_WORDS = {"graphics card's": "GPU's", "graphics cards": "GPUs", "graphics card": "GPU", "graphics-card": "GPU",
              "Graphics card's": "GPU's", "Graphics cards": "GPUs", "Graphics card": "GPU", "Graphics Card's": "GPU's",
              "Graphics Cards": "GPUs", "Graphics Card": "GPU"}
_GRAPHICS_CARD = re.compile("|".join(re.escape(k) for k in sorted(_GPU_WORDS, key=len, reverse=True)))
_ANY_PC = re.compile(r"(?<![\w-])PC(s?)(?![\w-])")
_CTRL = re.compile(r"(?<![\w-])Ctrl(?![\w-])")
_WINDOWS_PC = re.compile(r"Windows\s+$")


def _pc_word(text: str, m: re.Match, title: bool) -> str:
    """One "PC" left after the set phrases, as this system says it: plural kept, capitals as around it ("YOUR PC"
    in a heading), capital at the start of a sentence or in a title. "a Windows PC" stays: it's about Windows."""
    if _WINDOWS_PC.search(text[:m.start()]):
        return m.group(0)
    word = _machine() + m.group(1)
    before = text[:m.start()].rstrip()
    # (Lichen, Ubuntu build 21: Stream Doctor's "PC" chip read "COMPUTER") "PC" alone is no heading in capitals
    others = [w for w in re.findall(r"[A-Za-z]{2,}", text) if w not in ("PC", "PCs")]
    shouting = bool(others) and all(w.isupper() for w in others)
    if shouting:
        return word.upper()
    if title or not before or before[-1] in ".!?:" or before.endswith("\n"):
        return word[0].upper() + word[1:]
    return word


_ONE_OCLOCK = re.compile(r"\b(a |hasta |desde |hacia )las (0?1:\d\d)(?![:\d])")


def tr(text: str, /, **values) -> str:
    """text in the chosen language, with {names} filled in from values."""
    if not isinstance(text, str):  # a None or a number shown as it is
        return text
    out = _plain(text, chosen()) if _chosen != ENGLISH else machine_words(_bare(text))
    if values:
        try:
            out = out.format(**values)
            # Spanish one o'clock is singular: "a las 2:00" but "a la 1:00" (the line can't know the time it gets)
            return _ONE_OCLOCK.sub(r"\1la \2", out) if "las " in out and chosen() == "es" else out
        except (KeyError, IndexError, ValueError):  # a translation that names something else: the English
            return text.format(**values)
    return out




# Title Case (user rule 2026-12-02, Version 1 look): titles, card titles, tabs, segments, field labels, buttons and
# menu items capitalize every word ("Chat Box", "Go Live"); the small joining words stay lower case unless they come
# first or last ("Text and Shape"); units stay as written ("300 ms", "60 fps", "kbps", "dB"); a word with a capital
# or a digit already in it (SprigCast, PNGtuber, MKV, 1080p) is kept. English only: other languages keep their own.
SMALL_WORDS = frozenset({"a", "an", "and", "or", "of", "in", "to", "the", "on", "at", "for", "per", "by", "as", "vs", "with", "from",
                         "into", "via", "but", "nor"})
UNITS = frozenset({"ms", "s", "fps", "kbps", "mbps", "hz", "khz", "db", "px", "gb", "mb", "kb", "x", "min", "h", "e.g.",
                   "i.e."})


def clock(at) -> str:
    """A time of day on this computer's clock, the way the chosen language writes it: "2:00 PM", es "14:00",
    fr "14 h 00". at: seconds since 1970, or a datetime."""
    import datetime

    when = at if isinstance(at, datetime.datetime) else datetime.datetime.fromtimestamp(at)
    code = chosen()
    if code == "es":
        return f"{when.hour}:{when.minute:02d}"
    if code == "fr":
        return f"{when.hour}\u00a0h\u00a0{when.minute:02d}"
    return when.strftime("%I:%M %p").lstrip("0")


def day_words(at, year: bool = False) -> str:
    """A day the way the chosen language writes it: "Dec 12", es "12 dic", fr "12 déc."; with the year, "Dec 12, 2026",
    es "12 dic 2026". at: seconds since 1970, a date or a datetime. (Never strftime("%-d"): Windows has no such code.)"""
    import datetime

    day = at if isinstance(at, datetime.date) else datetime.datetime.fromtimestamp(at)
    month = tt(day.strftime("%b"))
    if year:
        return tt("{month} {day}, {year}||date", month=month, day=day.day, year=day.year)
    return tt("{month} {day}||date", month=month, day=day.day)


def title_case(text: str) -> str:
    """'Text and shape' -> 'Text and Shape'; 'Fade · 300 ms' keeps its unit. Words already capitalized are kept."""
    words = text.split(" ")
    real = [i for i, w in enumerate(words) if any(ch.isalpha() for ch in w)]
    if not real:
        return text
    first, last = real[0], real[-1]
    if words[0][:1].isdigit():  # "10 of One": a small word after a leading number stays small
        first = 0
    out = []
    for i, word in enumerate(words):
        lead = len(word) - len(word.lstrip("(\"'“‘[<"))
        core = word[lead:]
        bare = core.rstrip(".,:;!?…)\"'”’]>").lower()
        if (not core or not core[0].isalpha() or not core[0].islower() or any(ch.isdigit() for ch in core)
                or bare in UNITS or (bare in SMALL_WORDS and i not in (first, last) and "/" not in words[i - 1:i + 2])):
            out.append(word)
            continue
        out.append(word[:lead] + core[0].upper() + core[1:])
    return " ".join(out).replace("Auto-pilot", "Auto-Pilot")


def label_case(text: str) -> str:
    """A short status line made at run time ("Last seen 3 h ago") in Title Case like the labels around it, in
    English only. A last word after a time ("Code works for 2:00") keeps its small word small."""
    if not isinstance(text, str) or not (_chosen == ENGLISH or chosen() == ENGLISH):
        return text
    head, _, tail = text.rpartition(" ")
    if head and tail and not any(ch.isalpha() for ch in tail):
        words = title_case(head + " x").rsplit(" ", 1)[0]  # (as if a word came after it)
        return f"{words} {tail}"
    return title_case(text)


def tt(text: str, /, **values) -> str:
    """tr() for a title, tab, label, button or menu item: Title Case in English (title_case). {values} are filled in
    after, so a name inside keeps its own case."""
    if not isinstance(text, str):
        return text
    if _chosen == ENGLISH or chosen() == ENGLISH:
        text = _english_title(_bare(text), _machine())
        # Our own words ({SHOW} = "bloom") are capitalized like the rest; a user's name keeps its own case.
        values = {k: (title_case(v) if k.isupper() and isinstance(v, str) else v) for k, v in values.items()}
        return tr(text, **values) if values else text
    return tr(text, **values)


@cache
def _english_title(text: str, machine: str) -> str:  # machine: in the key, so a test's other system is its own
    """Title Case and this system's words, worked out once per string (Mike's E2, build 21: tt was in the holds
    opening Settings and the sound file pop-up; the same few hundred strings come back on every open)."""
    return machine_words(title_case(text), title=True)


_qt_translator = None  # kept, or Qt drops it


def use_for_qt(app) -> None:
    """Qt's own words (the file picker, a text box's right-click menu) and numbers in the chosen language."""
    global _qt_translator
    code = chosen()
    if code == ENGLISH:
        return
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    here = QLocale(LOCALES[code])
    QLocale.setDefault(here)
    log.info("language %s: a number box shows %s and %s", code, here.toString(12000), here.toString(2.5))
    translator = QTranslator(app)
    if translator.load(f"qtbase_{code}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
        _qt_translator = translator
    else:
        log.info("language %s: Qt's own words stay English (no qtbase_%s.qm)", code, code)
