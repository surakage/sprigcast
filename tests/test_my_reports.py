"""My Reports (V1): this PC's key, the conversation calls, and the inbox tools' clean-up and reply rules."""

import base64
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast.app import problem_report  # noqa: E402

KEY = "ab" * 32


class Store(dict):
    def value(self, key, default=None):
        return self.get(key, default)

    def setValue(self, key, value):
        self[key] = value


class Answer:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_key_is_made_once_and_kept():
    store = Store()
    first = problem_report.my_key(store)
    assert len(first) == 64 and int(first, 16) >= 0
    assert problem_report.my_key(store) == first


def test_feedback_sends_the_key_note_and_title_but_a_summary_does_not(tmp_path):
    zipped = tmp_path / "r.zip"
    zipped.write_bytes(b"PK\x03\x04")
    seen = []

    def opener(request, timeout):
        seen.append({k.lower(): v for k, v in request.header_items()})
        return Answer({"id": "SC-ABCDEF"})

    assert problem_report.send(zipped, "bug", "Mic cuts out", opener=opener, note="It cuts out — every time",
                               title="Mic cuts out", attached="2 pictures, clip", key=KEY) == "SC-ABCDEF"
    sent = seen[0]
    assert sent["x-sprigcast-key"] == KEY
    assert base64.b64decode(sent["x-sprigcast-note"]).decode() == "It cuts out — every time"
    assert base64.b64decode(sent["x-sprigcast-title"]).decode() == "Mic cuts out"
    assert sent["x-sprigcast-attached"] == "2 pictures, clip"
    problem_report.send(zipped, "stream", "stream of 40 min", opener=opener, note="x", key=KEY)
    assert "x-sprigcast-key" not in seen[1] and "x-sprigcast-note" not in seen[1]


def test_the_conversation_calls(tmp_path):
    asked = []

    def opener(request, timeout):
        asked.append((request.get_method(), request.full_url, request.get_header("X-sprigcast-key"),
                      request.data and json.loads(request.data)))
        if request.full_url.endswith("/v1/mine"):
            return Answer([{"id": "SC-ABCDEF", "title": "Mic", "kind": "bug", "status": "in_review",
                            "date": "2026-12-05", "unread": True}])
        return Answer({"id": "SC-ABCDEF", "status": "answered",
                       "messages": [{"from": "you", "text": "hi", "at": "2026-12-05T10:00:00Z"}]})

    rows = problem_report.my_reports(opener=opener, key=KEY)
    assert rows[0]["unread"] is True
    assert problem_report.report_thread("sc-abcdef", opener=opener, key=KEY)["status"] == "answered"
    problem_report.reply("SC-ABCDEF", "  still there  ", opener=opener, key=KEY)
    assert [a[0] for a in asked] == ["GET", "GET", "POST"]
    assert asked[0][1].endswith("/v1/mine") and asked[1][1].endswith("/v1/mine/SC-ABCDEF")
    assert all(a[2] == KEY for a in asked)
    assert asked[2][3] == {"text": "still there"}
    with pytest.raises(OSError):
        problem_report.report_thread("../x", opener=opener, key=KEY)
    with pytest.raises(OSError):
        problem_report.reply("SC-ABCDEF", "   ", opener=opener, key=KEY)


def _pull():
    path = Path(__file__).parents[1] / "integrations" / "report-inbox" / "pull_reports.py"
    spec = importlib.util.spec_from_file_location("pull_reports_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_clean_up_waits_for_solved_feedback_and_opened_summaries():
    pull = _pull()
    now = datetime(2026, 12, 10, tzinfo=timezone.utc)
    rows = [
        {"id": "SC-AAAAAA", "kind": "bug", "opened": "2026-12-01T00:00:00Z"},     # solved 5 days ago: goes
        {"id": "SC-BBBBBB", "kind": "idea", "opened": "2026-12-01T00:00:00Z"},    # opened long ago, still open: kept
        {"id": "SC-CCCCCC", "kind": "question", "opened": "2026-12-01T00:00:00Z"},  # solved yesterday: kept
        {"id": "SC-DDDDDD", "kind": "stream", "opened": "2026-12-02T00:00:00Z"},  # a summary opened 8 days ago: goes
        {"id": "SC-EEEEEE", "kind": "stream", "opened": ""},                       # never opened: kept
        {"id": "SC-FFFFFF", "kind": "crash", "opened": "2026-12-01T00:00:00Z"},   # sent before My Reports: opened rule
    ]
    threads = {"SC-AAAAAA": {"solved": "2026-12-05T00:00:00Z"}, "SC-BBBBBB": {"solved": ""},
               "SC-CCCCCC": {"solved": "2026-12-09T00:00:00Z"}}
    gone = pull.to_clean_up(rows, threads, 3, now)
    assert [r["id"] for r in gone] == ["SC-AAAAAA", "SC-DDDDDD", "SC-FFFFFF"]
    assert gone[0]["why"].startswith("solved")


def test_reply_status_and_fixed_in_reach_the_inbox(monkeypatch, capsys):
    pull = _pull()
    calls = []

    def fake(path, token, method="GET", body=None):
        calls.append((path, method, body))
        return json.dumps({"id": "SC-AAAAAA", "status": (body or {}).get("status", "fixed"), "messages": []}).encode()

    monkeypatch.setattr(pull, "_get", fake)
    monkeypatch.setenv("SPRIGCAST_REPORTS_TOKEN", "t" * 20)
    assert pull.main(["--reply", "SC-AAAAAA", "Thanks!", "--status", "SC-AAAAAA", "review"]) == 0
    assert pull.main(["--fixed-in", "SC-AAAAAA", "0.5 test build 43", "Fixed: update to get it."]) == 0
    assert pull.main(["--status", "SC-AAAAAA", "done"]) == 2
    assert calls[0] == ("/v1/threads/SC-AAAAAA", "POST", {"text": "Thanks!", "status": "in_review"})
    assert calls[1] == ("/v1/threads/SC-AAAAAA", "POST", {"fixed_in": "0.5 test build 43",
                                                          "text": "Fixed: update to get it."})
