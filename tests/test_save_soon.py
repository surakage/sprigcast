"""community.save_soon: a file that changes with the chat is written by a helper thread, so a slow disk never holds
the window (Maple, the 24/7 Mac on 0.7 test build 8: 805 and 930 ms), and nothing is lost."""

import ast
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from sprigcast import acorn_extras, community


@pytest.fixture
def slow_disk(monkeypatch):
    """The first write waits until the test lets it go. Which files were written, and what each held."""
    go, began, written, real = threading.Event(), threading.Event(), [], community._write

    def write(path, text):
        began.set()
        assert go.wait(10)
        written.append((path.name, json.loads(text)))
        real(path, text)

    community.finish_saves()
    monkeypatch.setattr(community, "_write", write)
    yield go, began, written
    go.set()
    community.finish_saves()


def test_a_slow_disk_never_holds_the_caller_and_the_newest_is_read(slow_disk, tmp_path):
    go, began, written = slow_disk
    file, held = tmp_path / "in" / "a.json", {"n": 0}
    started = time.perf_counter()
    community.save_soon(file, held)
    assert began.wait(5)
    for n in range(1, 50):
        held["n"] = n
        community.save_soon(file, held)
    held["n"] = "changed after"  # what's written is what was saved, not what it became
    assert time.perf_counter() - started < 2 and not file.exists()
    assert community.load_json(file) == {"n": 49}
    go.set()
    community.finish_saves()
    assert json.loads(file.read_text("utf-8")) == {"n": 49} and community._UNSAVED == {}
    assert len(written) <= 3  # the ones in between are never written


def test_an_older_version_never_lands_over_a_newer_one(slow_disk, tmp_path):
    go, began, _written = slow_disk
    file = tmp_path / "a.json"
    community.save_soon(file, {"n": 1})
    assert began.wait(5)
    direct = threading.Thread(target=community.save_json, args=(file, {"n": 2}))
    direct.start()
    go.set()
    direct.join(10)
    community.finish_saves()
    assert json.loads(file.read_text("utf-8")) == {"n": 2}


def test_what_waits_is_written_before_python_closes(tmp_path):
    file = tmp_path / "a.json"
    code = ("import sys, time, pathlib; sys.path.insert(0, sys.argv[2]); from sprigcast import community as c; real = c._write\n"
            "c._write = lambda path, text: (time.sleep(0.5), real(path, text))\n"
            "c.save_soon(pathlib.Path(sys.argv[1]), {'n': 7}); sys.exit(0)")
    subprocess.run([sys.executable, "-c", code, str(file), str(Path(community.__file__).parents[1])],
                   check=True, timeout=60)
    assert json.loads(file.read_text("utf-8")) == {"n": 7}


def test_the_day_s_number_is_set_in_one_save(monkeypatch, tmp_path):
    """The old day's number went one by one, a whole file written for each: up to 365 for one chat line."""
    monkeypatch.setattr(acorn_extras, "_file", lambda: tmp_path / "pouch.json")
    acorn_extras.forget()
    saves, real = [], acorn_extras.save
    monkeypatch.setattr(acorn_extras, "save", lambda: (saves.append(1), real()))
    acorn_extras.pouch_set("twitch:1", "bag-day", 361, "Ann")
    acorn_extras.pouch_set("twitch:1", "bag-day", 362, "Ann")
    assert len(saves) == 2 and acorn_extras.pouch("twitch:1") == {"bag-day": 362}
    acorn_extras.forget_viewer("twitch:1")
    community.finish_saves()
    assert "Ann" not in (tmp_path / "pouch.json").read_text("utf-8")
    acorn_extras.forget()


def test_a_redemption_queue_never_stops_the_saves(tmp_path):
    """0.7 build 12: the queues kept their counts under the same name as the waiting files, so one redemption stopped
    every save after it and nothing caught was kept. As SprigCast runs it: a queue is used, then saves, then the close."""
    community.stage_clear()
    community.queues()  # (read from the file)
    try:
        community.take_turn("Curtain", 5)
        assert community.stage_busy("Snap", {"queue": community.MAIN_QUEUE}) is True
        for n in range(3):
            community.save_soon(tmp_path / f"{n}.json", {"n": n})
            community.take_turn("Curtain", 5)
        assert community.queues()[0]["waiting"] == 1  # saving leaves the counts alone
        community.finish_saves()
        assert [json.loads((tmp_path / f"{n}.json").read_text("utf-8"))["n"] for n in range(3)] == [0, 1, 2]
    finally:
        community.stage_clear()


def test_one_file_that_fails_never_stops_the_others(monkeypatch, tmp_path):
    real = community._write

    def write(path, text):
        if path.name == "bad.json":
            raise AttributeError("not a file at all")
        real(path, text)

    def rest():
        for thread in [t for t in threading.enumerate() if t.name == "community-save"]:
            thread.join(10)

    community.finish_saves()
    rest()
    monkeypatch.setattr(community, "_write", write)
    for name in ("bad", "a", "b"):
        community.save_soon(tmp_path / f"{name}.json", {"in": name})
    rest()  # by the helper alone, no finish_saves
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json", "b.json"]
    assert community._UNSAVED == {} and community._SAVER == [False]
    community.save_soon(tmp_path / "c.json", {"in": "c"})  # and the next save has a helper again
    rest()
    assert (tmp_path / "c.json").exists()
    with community._SOON:  # as it closes: the bad one first in line
        community._UNSAVED.update({tmp_path / "bad.json": "{}", tmp_path / "d.json": "{}"})
    community.finish_saves()
    assert (tmp_path / "d.json").exists() and community._UNSAVED == {}


def test_no_name_in_community_is_used_for_two_things():
    seen, twice = set(), []
    for node in ast.parse(Path(community.__file__).read_text("utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
        else:
            continue
        twice += [n for n in names if n in seen]
        seen.update(names)
    assert not twice, f"defined twice in community.py (the second replaces the first): {twice}"
