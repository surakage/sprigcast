"""Builds Lucky Leaf Wheel's pack of real sayings: src/sprigcast/store/assets/wheel_puzzle/sayings.txt.

Source: the page titles of Wiktionary's "English proverbs" category (en.wiktionary.org, text under CC BY-SA 4.0),
read through its public API. Nothing is written by us: a title is kept or left out, never changed (only upper-cased).
Left out: titles that don't fit the board, dictionary forms ("one's", "someone"), near-copies of a saying already kept,
other languages, and everything in LEFT_OUT below, which is every saying a person reading the whole list judged
unfit for a family stream (crude, about sex or drugs, political, or about a faith or a people). Read the new list
through again after every run, and add to LEFT_OUT, before the file is committed.

Run from the repo root:  python tools/wheel_puzzle/sayings.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from sprigcast import wheel_puzzle as wp  # noqa: E402

API = "https://en.wiktionary.org/w/api.php"
OUT = ROOT / "src/sprigcast/store/assets/wheel_puzzle/sayings.txt"
PLACEHOLDERS = {"ONE", "ONES", "ONESELF", "SOMEONE", "SOMEONES", "SOMEBODY", "SOMETHING"}
# Whole words that leave a saying out
WORDS = frozenset("""ARSE ASS ASSES ASSHOLES BALLS BASTARD BITCH BLOODY BOLLOCKS BULLSHIT BUGGER BUTT COCK CRAP DAMN
DAMNED DEAD DEATH DEVIL DICK DICKS DIE DIES DRUNK DRUNKEN DYING FART GOD GODS HELL HOES HOS JESUS KILL KILLS LORD
MURDER NAKED PISS SATAN SEX SHIT WHORE""".split())
# Sayings a reader left out (matched on their first words)
LEFT_OUT = tuple(line.strip() for line in """
ABSENCE MAKES THE HEART GO YONDER
A CLOSED MOUTH GATHERS NO FEET
A DUMB PRIEST
A FAIR BOOTY
ALL POLITICS
ALL ROADS LEAD TO MECCA
ALL ROADS LEAD TO SYDNEY
AN ENGLISHMAN'S HOME
ANY HOLE
A PROPHET HAS NO HONOR
A REVOLUTION IS NOT
A HIT DOG
BAD NEWS BEARS
BEAUTY FADES
BEHIND EVERY GREAT MAN
BEING POOR
BEWARE OF GREEKS
BI NOW
BIS DAT
BROS BEFORE
CAESAR'S WIFE
CAVEAT LECTOR
CHICKS BEFORE
CLARET WOULD
CLAW ME
DO NOT SIT IN ROME
DON'T DIP YOUR PEN
DON'T DROP THE SOAP
DON'T FISH OFF
DON'T GET YOUR HONEY
DON'T GET YOUR MEAT
DROP ACID
E PLURIBUS
EST MODUS
EVERY ACCUSATION
FACTS DON'T CARE
FAS EST
FEBRUARY FILL DYKE
GAME IS GAME
GET WOKE
GO WOKE
GIVE A DOG A BAD NAME
GO FASH
GOOD GOOD STUDY
HE WHO DENIED IT
HE WHO SAID THE RHYME
HE WHO SMELT IT
HIC RHODUS
HIT DOGS
HOW YOU GET THEM
HYDRATE OR
IF THERE IS A HOLE
IF THERE'S GRASS
IF THE MOUNTAIN
IF YOU CAN'T BEAT THEM, EAT THEM
IF YOU GO FAR ENOUGH LEFT
IN VINO
IN WINE
IT IS A WISE CHILD
IT'S NOT THE MEAT
IT'S THE HIT DOG
IT TOOK NIXON
IURA NOVIT
JOAN'S AS GOOD
KISSING GOES
LAUGH AND GROW FAT
LEX DUBIA
LOVE THE SINNER
MISTERS BEFORE
NEARLY NEVER BULLED
NEVER FIGHT A LAND WAR
NINE YOU'RE FINE
NO BUCKS
NO FACE
NO HYMEN
ONCE YOU GO BLACK
ONTOGENY
OPINIONS ARE LIKE
PIGS GET FAT
PLUS CA
POOR IS A STATE
QUIDQUID
REAL MEN
RENDER UNTO
SCIENTIA
SCRATCH A LIBERAL
SEMPER UBI
SHIP AND LET SHIP
SHY BAIRNS
SILENCE IS CONSENT
SILENCE IS OPPRESSION
SISTERS BEFORE
SNITCHES
SPARE THE ROD
SPITTERS
SUFFICIENT UNTO
THE FAMILY THAT PRAYS
THE FREAKS
THE ODDS ARE GOOD
THE POOR WE WILL
THERE ARE NO ATHEISTS
THERE'S NOWT
THE REVOLUTION WILL
THE TRUTH IS IN THE WINE
THEY HATE US
TOKENS GET SPENT
TREAT 'EM MEAN
TREAT THEM MEAN
WANTON KITTENS
WHEN AMERICA SNEEZES
WHEN THE LOOTING
WHY BUY THE COW
WRAP IT
Y'ALL MEANS
YOU CAN'T BE HALF
YOU DON'T DIP
YOU SMELT IT
IF THERE'S A HOLE
ONCE YOU GO
ONLY NIXON
POOR IS A MINDSET
POORNESS
SORE BOOB
THE FIRST TURN OF THE SCREW
THE HIT DOG
WHOEVER SMELT
YOU DON'T FISH
ONCE A WOMAN
""".splitlines() if line.strip())


def titles(category: str) -> list[str]:
    """Every page title in a category, a page of 500 at a time, waiting as long as the site asks when it is busy."""
    out: list[str] = []
    more = ""
    while True:
        query = {"action": "query", "list": "categorymembers", "cmtitle": f"Category:{category}", "cmtype": "page",
                 "cmnamespace": "0", "cmlimit": "500", "format": "json"}
        if more:
            query["cmcontinue"] = more
        request = urllib.request.Request(f"{API}?{urllib.parse.urlencode(query)}",
                                         headers={"user-agent": "SprigCast puzzle pack builder"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                answer = json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code != 429:
                raise
            time.sleep(int(error.headers.get("retry-after") or 20) + 3)
            continue
        out += [str(member["title"]) for member in answer["query"]["categorymembers"]]
        more = str((answer.get("continue") or {}).get("cmcontinue") or "")
        if not more:
            return out
        time.sleep(6)


def suits(title: str) -> str | None:
    """The title as a board answer, or None when it is left out."""
    if any(mark in title for mark in ":(/") or any(ch.isdigit() for ch in title) or not title.isascii():
        return None
    answer = wp.clean_answer(title)
    words = wp.plain(answer).split()
    if len(words) < 3 or not 10 <= len(wp.letters_of(answer)) <= 40 or wp.lay_out(answer) is None:
        return None
    if (PLACEHOLDERS | WORDS) & set(wp.plain(answer.replace("'", "")).split()) or WORDS & set(words):
        return None
    if answer.startswith(LEFT_OUT):
        return None
    return answer


def pick(all_titles: list[str]) -> list[str]:
    kept: list[str] = []
    shapes: set[str] = set()
    for title in sorted(all_titles):
        answer = suits(title)
        if answer is None:
            continue
        words = wp.plain(answer).split()
        first, last = " ".join(words[:3]), " ".join(words[-3:])
        if first in shapes or last in shapes:  # a near-copy ("fortune favours the bold / the brave")
            continue
        shapes |= {first, last}
        kept.append(answer)
    return kept


def main() -> None:
    cached = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    found = json.loads(cached.read_text()) if cached else titles("English proverbs")
    kept = pick(found)
    head = ("# Lucky Leaf Wheel: real, published sayings.\n"
            "# Source: the page titles of Wiktionary's \"English proverbs\" category (https://en.wiktionary.org),\n"
            "# used under the Creative Commons Attribution-ShareAlike 4.0 licence (CC BY-SA 4.0). The card credits\n"
            "# Wiktionary while one of these is up. Titles are unchanged apart from upper case; the list was read\n"
            "# through by a person and anything unfit for a family stream was left out.\n"
            "# Made by tools/wheel_puzzle/sayings.py: change that, not this file.\n")
    OUT.write_text(head + "".join(f"Proverb | {answer}\n" for answer in kept), encoding="utf-8")
    print(f"{len(found)} titles, {len(kept)} kept -> {OUT}")


if __name__ == "__main__":
    main()
