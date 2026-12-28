"""The moderation log (chat/mod_log.py): every action in one file, last month's lines cleared when a month starts,
Back Up and Clear, and the platform reporting our own action isn't written twice."""

import json
import time

from sprigcast.chat import mod_log


class Clock:
    def __init__(self, at):
        self.now = time.mktime(time.strptime(at, "%Y-%m-%d %H:%M"))

    def __call__(self):
        return self.now


def _log(tmp_path, at="2026-12-10 12:00", monthly=True):
    clock = Clock(at)
    book = mod_log.ModLog(path=tmp_path / "moderation-log.jsonl", clock=clock, monthly=lambda: monthly)
    book.run = lambda job, *args: job(*args)
    return book, clock


def test_every_action_is_kept_with_who_made_it_and_read_newest_first(tmp_path):
    book, clock = _log(tmp_path)
    assert book.note("ban", "twitch", by="sprigcast", user="Spammer", why="spam bot")
    clock.now += 60
    assert book.note("timeout", "kick", by="mod", mod="Fern", user="Loud", seconds=600)
    clock.now += 60
    assert book.note("unban", "twitch", by="you", user="Spammer")
    rows = book.rows()
    assert [(r["action"], r["by"], r["mod"], r["user"], r["seconds"]) for r in rows] == [
        ("unban", "you", "", "Spammer", 0), ("timeout", "mod", "Fern", "Loud", 600),
        ("ban", "sprigcast", "", "Spammer", 0)]
    assert [r["action"] for r in book.rows(place="twitch")] == ["unban", "ban"]
    assert [r["user"] for r in book.rows(action="timeout")] == ["Loud"] and len(book.rows(by="mod")) == 1
    again, _ = _log(tmp_path)  # read back from the file
    assert again.rows() == rows and again.count() == 3
    lines = (tmp_path / "moderation-log.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["why"] == "spam bot" and len(lines) == 3


def test_the_platform_reporting_our_own_action_is_written_once(tmp_path):
    book, clock = _log(tmp_path)
    assert book.note("ban", "twitch", by="sprigcast", user="Spammer", why="spam bot")
    clock.now += 2
    assert not book.note("ban", "twitch", by="mod", mod="You", user="spammer")  # Twitch telling us what we did
    assert book.note("ban", "kick", by="sprigcast", user="Spammer")  # another place is another action
    clock.now += 11
    assert book.note("ban", "twitch", by="mod", mod="Fern", user="Spammer")  # later on: a new one
    assert book.note("lock", "twitch", by="mod", mod="Fern") and book.note("lock", "twitch", by="mod", mod="Fern")
    assert book.count() == 5


def test_a_new_month_clears_the_last_one_unless_thats_turned_off(tmp_path):
    book, clock = _log(tmp_path, "2026-12-31 23:00")
    book.note("ban", "twitch", user="A")
    clock.now += 2 * 3600  # January
    book.note("ban", "twitch", user="B")
    assert [r["user"] for r in book.rows()] == ["B"]
    assert len((tmp_path / "moderation-log.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    kept, clock = _log(tmp_path / "kept", "2026-12-31 23:00", monthly=False)
    kept.note("ban", "twitch", user="A")
    clock.now += 2 * 3600
    kept.note("ban", "twitch", user="B")
    assert [r["user"] for r in kept.rows()] == ["B", "A"]


def test_back_up_and_clear(tmp_path):
    book, clock = _log(tmp_path)
    for n in range(3):
        clock.now += 20
        book.note("delete", "youtube", user=f"V{n}")
    copy = tmp_path / "copy.jsonl"
    assert book.backup(copy) == 3 and len(copy.read_text(encoding="utf-8").splitlines()) == 3
    assert book.clear() == 3 and book.rows() == [] and (tmp_path / "moderation-log.jsonl").read_text() == ""
    assert len(copy.read_text(encoding="utf-8").splitlines()) == 3  # the copy is its own file


def test_only_so_many_lines_are_kept_and_a_bad_line_in_the_file_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(mod_log, "MOST", 5)
    path = tmp_path / "moderation-log.jsonl"
    path.write_text('not json\n{"at": 1, "action": "ban", "place": "twitch"}\n', encoding="utf-8")
    book, clock = _log(tmp_path, monthly=False)
    assert [r["action"] for r in book.rows()] == ["ban"]
    for n in range(7):
        clock.now += 20
        book.note("timeout", "twitch", user=f"V{n}")
    assert [r["user"] for r in book.rows()] == ["V6", "V5", "V4", "V3", "V2"]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 5


def test_a_line_that_cant_be_kept_never_stops_the_action(tmp_path):
    book = mod_log.ModLog(path=None, clock=lambda: "not a time")
    assert book.note("ban", "twitch", user="A") is False
