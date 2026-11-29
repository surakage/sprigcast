"""SprigCast in other languages (user 2026-11-28: Spanish and French first).

Every piece of text the window shows goes through tr("English text"), which gives it back in the language picked
in Settings → Appearance → Language, or as written when that language has no translation for it yet. Text with
something filled in names it: tr("Freeze for {seconds} s", seconds="5"). A person's own names (blooms, leaves,
places) never go through tr(), so a bloom called "Main" stays "Main".

The translations are data/lang/<code>.json, {"English": "translated"}. The language is read once, as SprigCast
starts: every window is built in it, so a change shows after a restart (Settings says so), the way the text size
does. tools/lang.py lists the text that has no translation yet.
"""

from __future__ import annotations

import json
import logging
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
    return catalog(code).get(text, text)  # (no cache of its own: tr() also sees names and numbers, one-offs)


def tr(text: str, /, **values) -> str:
    """text in the chosen language, with {names} filled in from values."""
    if not isinstance(text, str):  # a None or a number shown as it is
        return text
    out = _plain(text, chosen()) if _chosen != ENGLISH else text
    if values:
        try:
            return out.format(**values)
        except (KeyError, IndexError, ValueError):  # a translation that names something else: the English
            return text.format(**values)
    return out




_qt_translator = None  # kept, or Qt drops it


def use_for_qt(app) -> None:
    """Qt's own words (the file picker, a text box's right-click menu) and numbers in the chosen language."""
    global _qt_translator
    code = chosen()
    if code == ENGLISH:
        return
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    QLocale.setDefault(QLocale(LOCALES[code]))
    translator = QTranslator(app)
    if translator.load(f"qtbase_{code}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
        _qt_translator = translator
    else:
        log.info("language %s: Qt's own words stay English (no qtbase_%s.qm)", code, code)
