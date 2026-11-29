"""The helper process scripts run in (scripting/runner.py), driven through pipes as SprigCast drives it."""

import json
import os
import threading
import time

from sprigcast.scripting import runner


class Helper:
    def __init__(self, hang_s=runner.HANG_S, **more):
        to_r, self._to_w = os.pipe()
        self._from_r, from_w = os.pipe()
        self.left = []
        self.stdin = os.fdopen(self._to_w, "wb", buffering=0)
        self.out = os.fdopen(self._from_r, "rb")
        self.seen = []
        args = (os.fdopen(to_r, "rb"), os.fdopen(from_w, "wb"), hang_s, self.left.append)
        more.setdefault("memory_mb", lambda: 0.0)  # here the helper is a thread of the test run: not its size to cap
        self.thread = threading.Thread(target=runner.serve, args=args, kwargs=more, daemon=True)
        self.thread.start()

    def send(self, **message):
        self.stdin.write((json.dumps(message) + "\n").encode())

    def until(self, want, timeout=5.0):
        """Read messages until one matches want(message); answers nothing by itself."""
        box = []

        def read():
            while True:
                line = self.out.readline()
                if not line:
                    return
                message = json.loads(line)
                self.seen.append(message)
                if want(message):
                    box.append(message)
                    return

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(timeout)
        assert box, f"not seen in {timeout} s; got {self.seen}"
        return box[0]

    def quit(self):
        self.send(op="quit")
        self.thread.join(3)


def _seed(tmp_path, text, name="s.py"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_a_script_tells_its_name_and_settings_then_runs_actions_from_a_timer(tmp_path):
    file = _seed(tmp_path, '''"""Bloom Rotator: switches between blooms on a timer."""
import seed

seed.number("every", "Every", 30, low=1, high=3600, unit="seconds")
seed.blooms("blooms")

@seed.every("every")
def turn():
    got = seed.do("bloom.show", bloom="Gameplay")
    print("Switched to", got["name"])
''')
    h = Helper()
    h.send(op="load", id="a", file=file, settings={"every": 0.1})
    about = h.until(lambda m: m["op"] == "about")
    assert (about["title"], about["about"]) == ("Bloom Rotator", "switches between blooms on a timer")
    assert about["settings"][0] == {"key": "every", "label": "Every", "kind": "number", "default": 30, "low": 1,
                                    "high": 3600, "unit": "seconds"}
    assert about["settings"][1]["kind"] == "blooms"
    do = h.until(lambda m: m["op"] == "do")
    assert (do["name"], do["data"], do["seed"]) == ("bloom.show", {"bloom": "Gameplay"}, "a")
    h.send(op="reply", id="a", n=do["n"], ok=True, result={"name": "Gameplay"})
    note = h.until(lambda m: m["op"] == "note")
    assert note["text"] == "Switched to Gameplay"  # print() is a note
    h.quit()


def test_events_reach_the_functions_hooked_to_them_by_name_or_by_group(tmp_path):
    file = _seed(tmp_path, '''import seed

@seed.on("stream.changed")
def a(data):
    seed.note("one", data["live"])

@seed.on("bloom")
def b(data):
    seed.note("two", data["name"])
''')
    h = Helper()
    h.send(op="load", id="a", file=file)
    h.until(lambda m: m.get("state") == "growing")
    h.send(op="event", name="stream.changed", data={"live": True})
    h.send(op="event", name="bloom.shown", data={"name": "Main"})
    h.send(op="event", name="item.changed", data={})
    assert h.until(lambda m: m["op"] == "note")["text"] == "one True"
    assert h.until(lambda m: m["op"] == "note")["text"] == "two Main"
    h.quit()


def test_a_script_that_raises_wilts_alone_with_its_line_and_the_others_keep_going(tmp_path):
    bad = _seed(tmp_path, "import seed\n\n@seed.on('go')\ndef f(data):\n    blom\n", "bad.py")
    good = _seed(tmp_path, "import seed\n\n@seed.on('go')\ndef f(data):\n    seed.note('fine')\n", "good.py")
    h = Helper()
    h.send(op="load", id="bad", file=bad)
    h.send(op="load", id="good", file=good)
    h.until(lambda m: m.get("state") == "growing" and m["seed"] == "good")
    h.send(op="event", name="go", data={})
    wilted = h.until(lambda m: m.get("state") == "wilted")
    assert wilted["seed"] == "bad" and wilted["error"] == "Stopped at line 5: name 'blom' is not defined"
    h.send(op="event", name="go", data={})
    seen = [m for m in h.seen if m["op"] == "note"]
    if len(seen) < 2:
        h.until(lambda m: m["op"] == "note" and len([x for x in h.seen if x["op"] == "note"]) >= 2)
    assert all(m["seed"] == "good" and m["text"] == "fine" for m in h.seen if m["op"] == "note")
    assert not h.left
    h.quit()


def test_a_script_with_a_mistake_in_its_text_wilts_with_the_line(tmp_path):
    h = Helper()
    h.send(op="load", id="a", file=_seed(tmp_path, "import seed\nif True\n    pass\n"))
    wilted = h.until(lambda m: m.get("state") == "wilted")
    assert wilted["error"].startswith("Stopped at line 2: ")
    h.quit()


def test_a_script_that_never_comes_back_stops_the_helper_and_says_which(tmp_path):
    file = _seed(tmp_path, "import seed, time\n\n@seed.on('go')\ndef f(data):\n    time.sleep(30)\n")
    h = Helper(hang_s=0.3)
    h.send(op="load", id="a", file=file)
    h.until(lambda m: m.get("state") == "growing")
    h.send(op="event", name="go", data={})
    hung = h.until(lambda m: m.get("hung"))
    assert hung["seed"] == "a" and hung["state"] == "wilted" and "0.3 seconds" in hung["error"]
    deadline = time.monotonic() + 2
    while not h.left and time.monotonic() < deadline:
        time.sleep(0.02)
    assert h.left == [3]  # the helper leaves: SprigCast starts it again without this script


def test_an_action_sprigcast_refuses_raises_in_the_script_with_its_reason(tmp_path):
    file = _seed(tmp_path, '''import seed

@seed.on("go")
def f(data):
    try:
        seed.do("bloom.show", bloom="Nope")
    except seed.Error as why:
        seed.note("refused:", why)
''')
    h = Helper()
    h.send(op="load", id="a", file=file)
    h.until(lambda m: m.get("state") == "growing")
    h.send(op="event", name="go", data={})
    do = h.until(lambda m: m["op"] == "do")
    h.send(op="reply", id="a", n=do["n"], ok=False, result="No bloom called 'Nope'.")
    assert h.until(lambda m: m["op"] == "note")["text"] == "refused: No bloom called 'Nope'."
    h.quit()


def test_new_settings_are_followed_and_unload_calls_the_stop_function(tmp_path):
    file = _seed(tmp_path, '''import seed

seed.text("words", "Words", "hi")

@seed.changed
def c():
    seed.note("now", seed.get("words"))

@seed.stop
def s():
    seed.note("bye")
''')
    h = Helper()
    h.send(op="load", id="a", file=file)
    h.until(lambda m: m.get("state") == "growing")
    h.send(op="settings", id="a", settings={"words": "yo"})
    assert h.until(lambda m: m["op"] == "note")["text"] == "now yo"
    h.send(op="unload", id="a")
    assert h.until(lambda m: m["op"] == "note")["text"] == "bye"
    h.quit()


def test_the_seed_that_keeps_the_memory_is_the_one_stopped_not_one_that_was_only_running(tmp_path):
    """Tester rows 79 and 84: a Seed that kept 20 MB twice a second took the helper to 5 GB with nothing said;
    then the first guard blamed whoever was running when the size was read, two innocent Seeds first."""
    size = [60.0]  # over half the cap from the start: the counting begins at the first look
    (tmp_path / "hog").mkdir()
    flood = _seed(tmp_path, "import seed\n\n@seed.on('go')\ndef f(data):\n    sum(range(2000))\n")
    hog = _seed(tmp_path / "hog", "import seed\nkept = []\n\n@seed.on('go')\ndef f(data):\n"
                                  "    kept.append(bytearray(3_000_000))\n")
    h = Helper(memory_mb=lambda: size[0], memory_cap=100.0)
    h.send(op="load", id="flood", file=flood)  # first in line: the old guess stopped this one
    h.send(op="load", id="hog", file=hog)
    h.until(lambda m: m.get("seed") == "hog" and m.get("state") == "growing")
    time.sleep(0.8)
    for _ in range(5):
        h.send(op="event", name="go", data={})
    time.sleep(0.3)
    size[0] = 500.0
    big = h.until(lambda m: m.get("big"))
    assert big["seed"] == "hog" and big["state"] == "wilted" and "100 MB" in big["error"]
    deadline = time.monotonic() + 2
    while not h.left and time.monotonic() < deadline:
        time.sleep(0.02)
    assert h.left == [4]  # the helper leaves, as that memory can't be handed back; the others start again
