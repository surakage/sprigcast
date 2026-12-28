"""Builds Word Bloom's Spanish and French word lists (store/assets/word_bloom/words-es.txt.gz, words-fr.txt.gz).

    pip install spylls wordfreq
    python tools/word_bloom_words/build.py <folder with es.dic es.aff fr.dic fr.aff>

The .dic/.aff files are the hunspell dictionaries from github.com/wooorm/dictionaries (dictionaries/es, /fr).
A word is kept when it is in BOTH the dictionary and wordfreq's frequency list (that drops names, slang and
typos), is 3 to 8 letters after folding, and isn't one chat should never be asked to type (never.py, reviewed
by the localization office). The file has the everyday words first, then "#", then the rarer ones. A line is the
word as chat types it without accents (ñ stays its own letter); when the real spelling has accents, a tab and that
spelling follow, for showing the word.
"""

from __future__ import annotations

import gzip
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "src" / "sprigcast" / "store" / "assets" / "word_bloom"
EVERYDAY_RANK = 15000  # words wordfreq ranks above this are the everyday ones (the bloom words come from these)
RANKS = 80000
LETTERS = {"es": "abcdefghijklmnopqrstuvwxyzñ", "fr": "abcdefghijklmnopqrstuvwxyz"}


def fold(word: str) -> str:
    word = word.replace("œ", "oe").replace("æ", "ae")
    return "".join(c if c == "ñ" else "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x))
                   for c in word)


def build(lang: str, folder: Path) -> tuple[int, int]:
    from spylls.hunspell import Dictionary
    from wordfreq import top_n_list

    sys.path.insert(0, str(HERE))
    import never

    book = Dictionary.from_files(str(folder / lang))
    banned = {fold(w) for w in never.NEVER[lang] | never.ENGLISH}
    banned |= {w + "s" for w in banned} | {w + "es" for w in banned}
    best: dict[str, tuple[int, str]] = {}
    for rank, word in enumerate(top_n_list(lang, RANKS)):
        plain = fold(word)
        if not 3 <= len(plain) <= 8 or word != word.lower() or any(c not in LETTERS[lang] for c in plain):
            continue
        if plain in banned or plain in best or not book.lookup(word):
            continue
        best[plain] = (rank, word)
    easy = sorted(w for w, (rank, _shown) in best.items() if rank < EVERYDAY_RANK)
    rest = sorted(w for w, (rank, _shown) in best.items() if rank >= EVERYDAY_RANK)

    def line(plain: str) -> str:
        shown = best[plain][1]
        return plain if shown == plain or len(shown) != len(plain) else f"{plain}\t{shown}"

    text = "\n".join([*(line(w) for w in easy), "#", *(line(w) for w in rest)]) + "\n"
    (OUT / f"words-{lang}.txt.gz").write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    return len(easy), len(rest)


if __name__ == "__main__":
    for code in ("es", "fr"):
        print(code, *build(code, Path(sys.argv[1])))
