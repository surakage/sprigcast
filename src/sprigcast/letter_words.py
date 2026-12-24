"""Letter Race's right answers: what counts for each built-in category, and which letters a category can be asked with.

The lists are one small packed file beside the plugin (store/assets/letter_race/answers.txt.gz, read once, the first
time a round needs it): twenty-one categories from WordNet 3.0, nine written by hand (tools/letter_race). A category
the streamer wrote themselves has no list unless they give one, and then every answer with the right letter counts,
as before.
"""

from __future__ import annotations

import gzip
import logging
from pathlib import Path

from sprigcast import stream_games as sg

log = logging.getLogger(__name__)

FILE = Path(__file__).resolve().parent / "store" / "assets" / "letter_race" / "answers.txt.gz"
ENOUGH = 5  # a letter is only asked when a category has at least this many right answers starting with it
_LISTS: dict[str, frozenset[str]] | None = None


def key(text: str) -> str:
    """A category or an answer as compared: lower case, letters, digits and single spaces ("An animal" = "animal")."""
    return sg.plain(text)


def _lists() -> dict[str, frozenset[str]]:
    global _LISTS
    if _LISTS is None:
        lists: dict[str, frozenset[str]] = {}
        try:
            with gzip.open(FILE, "rt", encoding="utf-8") as f:
                for line in f:
                    name, _tab, words = line.rstrip("\n").partition("\t")
                    lists[key(name)] = frozenset(key(w) for w in words.split("|") if w)
        except OSError:
            log.warning("letter race: the answer lists could not be read, so every answer with the right letter counts")
        _LISTS = lists
    return _LISTS


def answers(category: str, own: str = "") -> frozenset[str] | None:
    """The right answers for a category: the streamer's own (apart by commas), else the built-in list, else None
    (nothing to check against)."""
    mine = frozenset(k for k in (key(w) for w in str(own or "").split(",")) if k)
    return mine or _lists().get(key(category))


def same(answer: str) -> tuple[str, ...]:
    """The answer and what it would be as one of them ("bees" = "bee", "berries" = "berry", "foxes" = "fox")."""
    out = [answer]
    if answer.endswith("ies") and len(answer) > 4:
        out.append(answer[:-3] + "y")
    if answer.endswith("es") and len(answer) > 3:
        out.append(answer[:-2])
    if answer.endswith("s") and len(answer) > 2:
        out.append(answer[:-1])
    return tuple(out)


def right(answer: str, allowed: frozenset[str] | None, more: frozenset[str] | set[str] = frozenset()) -> str:
    """The answer as it counts ("" when it isn't a right one): the listed form it matches, so "Bees" and "bee" are the
    same answer. With nothing to check against, its singular (when it only adds an s)."""
    answer = key(answer)
    if not answer:
        return ""
    forms = same(answer)
    if allowed is None:
        return forms[-1] if answer.endswith("s") and not answer.endswith("ss") and len(answer) > 3 else answer
    for form in forms:
        if form in allowed or form in more:
            return form
    return ""


def letters(allowed: frozenset[str] | None, among: str, enough: int = ENOUGH) -> str:
    """The letters of `among` a category can be asked with: all of them with nothing to check against."""
    if allowed is None:
        return among
    counts: dict[str, int] = {}
    for word in allowed:
        counts[word[0]] = counts.get(word[0], 0) + 1
    return "".join(c for c in among if counts.get(c.lower(), 0) >= enough)
