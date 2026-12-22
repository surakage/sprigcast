"""The Chat Bot's quote book (user 2026-12-21: "add a quote database to store quotes and read quotes").

A small SQLite file on this computer, plugins-data/chat-bot-quotes.db: every quote keeps its number for good
(deleting #3 never turns #4 into #3), with who added it, the game being played and the day. Chat:

    !quote            a random quote             !addquote words      (moderators) saves one
    !quote 12         quote #12                  !editquote 12 words  (moderators) changes its words
    !quote cake       a random quote with "cake" !subquote 12         (moderators) deletes it

The window's Quotes tab (and the phone, through chatbot.quotes) reads, adds, changes, deletes, searches and backs
up the same book. Quotes from the old Chat Bot extras file move in once, keeping their order. Nothing here writes a
quote's words or names to the log.
"""

from __future__ import annotations

import logging
import random
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

FILE = "chat-bot-quotes.db"
QUOTES_MAX = 50000  # a book this size is still well under 10 MB
QUOTE_MAX = 300  # letters in one quote
PAGE_MAX = 200

_LOCK = threading.RLock()
_DB: dict[str, Any] = {"conn": None, "path": None}


def _path() -> Path | None:
    from sprigcast import community

    return community.data_file(FILE)


def _conn(path: Path | None = None) -> sqlite3.Connection:
    """The open book (opened once; tests pass a path, or ":memory:" is used without Qt)."""
    with _LOCK:
        want = path if path is not None else (_DB["path"] or _path())
        if _DB["conn"] is not None and (path is None or str(want) == str(_DB["path"])):
            return _DB["conn"]
        close()
        if want is not None and str(want) != ":memory:":
            Path(want).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(want) if want is not None else ":memory:", check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, added_by TEXT NOT NULL DEFAULT '',
            platform TEXT NOT NULL DEFAULT '', game TEXT NOT NULL DEFAULT '', at TEXT NOT NULL DEFAULT '')""")
        conn.commit()
        _DB.update(conn=conn, path=want)
        _move_old_quotes(conn)
        return conn


def close() -> None:
    with _LOCK:
        if _DB["conn"] is not None:
            try:
                _DB["conn"].close()
            except sqlite3.Error:
                pass
        _DB.update(conn=None, path=None)


def use(path: Path | str | None) -> None:
    """Open the book at `path` (tests); None goes back to the usual file."""
    close()
    if path is not None:
        _conn(Path(path))


def _move_old_quotes(conn: sqlite3.Connection) -> None:
    """Quotes kept in chat-bot-extras.json before the book existed move in once, in their order (then leave it)."""
    try:
        from sprigcast import chat_extras

        with chat_extras._LOCK:
            old = list(chat_extras._load().get("quotes") or [])
            if not old:
                return
            if conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 0:
                conn.executemany("INSERT INTO quotes (text, added_by, at) VALUES (?, ?, ?)",
                                 [(_clean(q.get("text")), str(q.get("by") or "")[:40], str(q.get("at") or "")[:10])
                                  for q in old if _clean(q.get("text"))])
                conn.commit()
            chat_extras._DATA["quotes"] = []
            chat_extras._save()
            log.info("chat quotes: moved %d quotes into the quote book", len(old))
    except Exception:
        log.info("chat quotes: old quotes not moved", exc_info=True)


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())[:QUOTE_MAX]


def _row(r: sqlite3.Row) -> dict[str, Any]:
    return {"id": r["id"], "text": r["text"], "addedBy": r["added_by"], "platform": r["platform"],
            "game": r["game"], "at": r["at"]}


# The book ------------------------------------------------------------------------------------------------------

def count() -> int:
    with _LOCK:
        return _conn().execute("SELECT COUNT(*) FROM quotes").fetchone()[0]


def _number(word: Any) -> int | None:
    """The quote number in "12" or "#12", None when it isn't one. A number too long for the book is 0: no quote has it."""
    found = re.fullmatch(r"#?(\d+)", str(word or "").strip())
    return None if found is None else int(found[1]) if len(found[1]) <= 18 else 0


def get(number: int) -> dict[str, Any] | None:
    with _LOCK:
        r = _conn().execute("SELECT * FROM quotes WHERE id = ?", (int(number),)).fetchone()
        return _row(r) if r else None


def listing(search: str = "", offset: int = 0, limit: int = 50, newest_first: bool = True) -> dict[str, Any]:
    """{"quotes": [...], "total": n matching, "all": n in the book} for the Quotes tab (search: words or #n)."""
    limit = max(1, min(int(limit), PAGE_MAX))
    where, args = _search(search)
    order = "DESC" if newest_first else "ASC"
    with _LOCK:
        conn = _conn()
        rows = conn.execute(f"SELECT * FROM quotes {where} ORDER BY id {order} LIMIT ? OFFSET ?",
                            (*args, limit, max(0, int(offset)))).fetchall()
        total = conn.execute(f"SELECT COUNT(*) FROM quotes {where}", args).fetchone()[0]
        return {"quotes": [_row(r) for r in rows], "total": total,
                "all": conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]}


def _search(search: str) -> tuple[str, tuple]:
    words = str(search or "").strip()
    if not words:
        return "", ()
    if (number := _number(words)) is not None:
        return "WHERE id = ?", (number,)
    like = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    return ("WHERE text LIKE ? ESCAPE '\\' OR game LIKE ? ESCAPE '\\' OR added_by LIKE ? ESCAPE '\\'",
            (like, like, like))


def add(text: str, added_by: str = "", platform: str = "", game: str = "", at: str = "") -> dict[str, Any]:
    """Saves a quote; its number comes back in "id". Raises ValueError worded for the window or chat."""
    words = _clean(text)
    if not words:
        raise ValueError("Say the quote after the command.")
    with _LOCK:
        conn = _conn()
        if conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0] >= QUOTES_MAX:
            raise ValueError(f"The quote book is full ({QUOTES_MAX:,} quotes).")
        cur = conn.execute("INSERT INTO quotes (text, added_by, platform, game, at) VALUES (?, ?, ?, ?, ?)",
                           (words, str(added_by or "")[:40], str(platform or "")[:12], _clean(game)[:80],
                            str(at or time.strftime("%Y-%m-%d"))[:10]))
        conn.commit()
        return get(cur.lastrowid)


def edit(number: int, text: str | None = None, game: str | None = None, at: str | None = None) -> dict[str, Any]:
    """Changes a quote's words (and game or day, from the window). Raises ValueError worded for people."""
    found = get(number)
    if found is None:
        raise ValueError(f"There's no quote #{number}.")
    changes: dict[str, str] = {}
    if text is not None:
        changes["text"] = _clean(text)
        if not changes["text"]:
            raise ValueError("A quote needs some words.")
    if game is not None:
        changes["game"] = _clean(game)[:80]
    if at is not None:
        changes["at"] = str(at).strip()[:10]
    if changes:
        with _LOCK:
            conn = _conn()
            conn.execute(f"UPDATE quotes SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
                         (*changes.values(), int(number)))
            conn.commit()
    return get(number)


def delete(number: int) -> bool:
    with _LOCK:
        conn = _conn()
        gone = conn.execute("DELETE FROM quotes WHERE id = ?", (int(number),)).rowcount > 0
        conn.commit()
        return gone


def backup(to_path: str | Path) -> int:
    """Copies the whole book to `to_path` (a .db file); answers how many quotes it holds."""
    with _LOCK:
        conn = _conn()
        target = sqlite3.connect(str(to_path))
        try:
            conn.backup(target)
        finally:
            target.close()
        return conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]


# What chat sees -----------------------------------------------------------------------------------------------

def said(row: dict[str, Any]) -> str:
    """#12: "words" (Game, 2026-12-21)"""
    extra = ", ".join(x for x in (row.get("game"), row.get("at")) if x)
    return f"#{row['id']}: \"{row['text']}\"" + (f" ({extra})" if extra else "")


def pick(args: list[str]) -> str:
    """{quote}: random, #n, or a random one with these words."""
    wanted = " ".join(str(a) for a in args).strip()
    with _LOCK:
        if not count():
            return "No quotes yet. Mods can add one with !addquote."
        if (number := _number(wanted)) is not None:
            row = get(number)
            return said(row) if row else f"There's no quote #{wanted.lstrip('#')[:18]}."
        where, params = _search(wanted)
        conn = _conn()
        found = conn.execute(f"SELECT COUNT(*) FROM quotes {where}", params).fetchone()[0]
        if not found:
            return f"No quote has \"{wanted[:40]}\" in it."
        r = conn.execute(f"SELECT * FROM quotes {where} ORDER BY id LIMIT 1 OFFSET ?",
                         (*params, random.randrange(found))).fetchone()
        return said(_row(r))


def chat_add(args: list[str], by: str, platform: str = "", game: str = "") -> str:
    try:
        return f"Quote #{add(' '.join(str(a) for a in args), by, platform, game)['id']} added."
    except ValueError as exc:
        return str(exc)


def chat_edit(args: list[str]) -> str:
    number = _number(args[0]) if len(args) > 1 else None
    if number is None:
        return "Say the quote's number and its new words, like !editquote 12 new words."
    try:
        return f"Quote #{edit(number, ' '.join(str(a) for a in args[1:]))['id']} changed."
    except ValueError as exc:
        return str(exc)


def chat_delete(args: list[str]) -> str:
    number = _number(args[0]) if args else None
    if number is None:
        return "Say the quote's number, like !subquote 12."
    return f"Quote #{number} deleted." if delete(number) else f"There's no quote #{str(args[0]).lstrip('#')[:18]}."
