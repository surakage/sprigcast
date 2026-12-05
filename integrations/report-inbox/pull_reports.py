"""Pull SprigCast reports from the report inbox (reports.slothbloom.com) with the read token.

    python integrations/report-inbox/pull_reports.py --since 2026-11-27        list them, newest first
    python integrations/report-inbox/pull_reports.py SC-7F3K2M --out reports   download one zip (stamps it opened)
    python integrations/report-inbox/pull_reports.py --new                     list only reports nobody opened yet
    python integrations/report-inbox/pull_reports.py --delete SC-7F3K2M ...    delete reports
    python integrations/report-inbox/pull_reports.py --clean-up 3              delete solved feedback 3+ days after it was
                                                                               solved, and summaries 3+ days after opened

My Reports (the streamer sees these in the app's Send Feedback card):
    pull_reports.py --thread SC-7F3K2M                       the whole conversation
    pull_reports.py --waiting                                conversations the streamer wrote in last (to answer)
    pull_reports.py --reply SC-7F3K2M "Thanks, we're on it"  answer (they see it under My Reports)
    pull_reports.py --status SC-7F3K2M review                sent | review | answered | fixed
    pull_reports.py --fixed-in SC-7F3K2M "0.5 test build 43" "Fixed: ... Update to get it."

The token comes from SPRIGCAST_REPORTS_TOKEN (the Worker's READ_TOKEN secret). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = os.environ.get("SPRIGCAST_REPORTS_URL", "https://reports.slothbloom.com")


def _get(path: str, token: str, method: str = "GET", body: dict | None = None) -> bytes:
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "sprigcast-pull-reports"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{BASE}{path}", method=method, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


FEEDBACK = {"bug", "idea", "question", "crash", "problem"}  # reports that have a conversation and can be solved
STATUS_WORDS = {"sent": "sent", "review": "in_review", "in_review": "in_review", "in-review": "in_review",
                "answered": "answered", "fixed": "fixed"}


def _stamp(text: str) -> datetime | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def to_clean_up(rows: list[dict], threads: dict[str, dict], days: float, now: datetime | None = None) -> list[dict]:
    """What --clean-up deletes (user 2026-12-05): feedback and crash reports `days` after they were solved (answered
    or fixed; never while still open), summaries (stream, import) `days` after they were first opened."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    out = []
    for row in rows:
        thread = threads.get(row["id"])
        if row.get("kind") in FEEDBACK and thread is not None:
            solved = _stamp(thread.get("solved") or "")
            if solved is not None and solved <= cutoff:
                out.append({**row, "why": f"solved {thread['solved']}"})
        else:
            opened = _stamp(row.get("opened") or "")
            if opened is not None and opened <= cutoff:
                out.append({**row, "why": f"opened {row['opened']}"})
    return out


def _threads(token: str) -> dict[str, dict]:
    try:
        return {t["id"]: t for t in json.loads(_get("/v1/threads", token))}
    except Exception:  # noqa: BLE001 - an inbox from before My Reports: no conversations
        return {}


def print_thread(thread: dict) -> None:
    print(f"{thread['id']}  {thread.get('kind', '?')}  {thread.get('status', '?')}"
          f"{'  solved ' + thread['solved'] if thread.get('solved') else ''}  {thread.get('title', '')}")
    if thread.get("attachments"):
        print(f"  attached: {thread['attachments']}")
    for message in thread.get("messages", []):
        who = "STREAMER" if message.get("from") == "you" else "SlothBloom"
        print(f"  [{message.get('at', '')}] {who}: {message.get('text', '')}")


def opened_before(rows: list[dict], days: float, now: datetime | None = None) -> list[dict]:
    """The reports first opened at least `days` days ago (never-opened reports are left alone)."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    out = []
    for row in rows:
        stamp = row.get("opened") or ""
        if stamp and datetime.fromisoformat(stamp.replace("Z", "+00:00")) <= cutoff:
            out.append(row)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", nargs="?", help="a report number, SC-XXXXXX, to download")
    parser.add_argument("--since", help="list reports from this day (YYYY-MM-DD); default today")
    parser.add_argument("--kind", help="only this kind: crash, problem, stream or import")
    parser.add_argument("--out", default=".", help="folder for a downloaded zip")
    parser.add_argument("--new", action="store_true", help="list only reports nobody has opened yet")
    parser.add_argument("--delete", nargs="+", metavar="SC-XXXXXX", help="delete these reports from the inbox")
    parser.add_argument("--clean-up", type=float, metavar="DAYS",
                        help="delete feedback solved DAYS+ days ago and summaries opened DAYS+ days ago")
    parser.add_argument("--thread", metavar="SC-XXXXXX", help="print a report's whole conversation")
    parser.add_argument("--waiting", action="store_true", help="conversations the streamer wrote in last")
    parser.add_argument("--reply", nargs=2, metavar=("SC-XXXXXX", "TEXT"), help="answer in My Reports")
    parser.add_argument("--status", nargs=2, metavar=("SC-XXXXXX", "STATUS"), help="sent, review, answered or fixed")
    parser.add_argument("--fixed-in", nargs=3, metavar=("SC-XXXXXX", "BUILD", "TEXT"),
                        help="mark fixed in that build, with a message saying what was fixed and what to do")
    args = parser.parse_args(argv)
    token = os.environ.get("SPRIGCAST_REPORTS_TOKEN", "")
    if not token:
        print("Set SPRIGCAST_REPORTS_TOKEN first (the report inbox's READ_TOKEN).", file=sys.stderr)
        return 2
    if args.thread:
        print_thread(json.loads(_get(f"/v1/threads/{args.thread}", token)))
        return 0
    if args.waiting:
        rows = json.loads(_get("/v1/threads?waiting=1", token))
        for row in rows:
            print(f"{row['id']}  {row.get('date', '')}  {row.get('kind', '?'):<8} {row.get('status', '?'):<10} "
                  f"{row.get('title', '')}")
        print(f"{len(rows)} waiting for an answer")
        return 0
    if args.reply or args.status or args.fixed_in:
        if args.fixed_in:
            report, body = args.fixed_in[0], {"fixed_in": args.fixed_in[1], "text": args.fixed_in[2]}
        elif args.reply:
            report, body = args.reply[0], {"text": args.reply[1]}
        else:
            report, body = args.status[0], {}
        if args.status:
            word = STATUS_WORDS.get(args.status[1].lower())
            if word is None:
                print("status is one of: sent, review, answered, fixed", file=sys.stderr)
                return 2
            if args.status[0] != report:
                print("--status and --reply name different reports", file=sys.stderr)
                return 2
            body["status"] = word
        print_thread(json.loads(_get(f"/v1/threads/{report}", token, method="POST", body=body)))
        return 0
    if args.delete:
        for report in args.delete:
            _get(f"/v1/reports/{report}", token, method="DELETE")
            print(f"deleted {report}")
        return 0
    if args.clean_up is not None:
        since = (datetime.now(timezone.utc) - timedelta(days=31)).strftime("%Y-%m-%d")
        rows = json.loads(_get(f"/v1/reports?since={since}", token))
        old = to_clean_up(rows, _threads(token), args.clean_up)
        for row in old:
            _get(f"/v1/reports/{row['id']}", token, method="DELETE")
            print(f"deleted {row['id']}  ({row['why']})")
        print(f"{len(old)} deleted, {len(rows) - len(old)} kept")
        return 0
    if args.report:
        target = Path(args.out) / f"{args.report}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_get(f"/v1/reports/{args.report}", token))
        print(target)
        return 0
    rows = json.loads(_get(f"/v1/reports?since={args.since or ''}", token))
    threads = _threads(token)
    for row in rows:
        if args.kind and row["kind"] != args.kind:
            continue
        if args.new and row.get("opened"):
            continue
        state = f"opened {row['opened']}" if row.get("opened") else "NEW"
        thread = threads.get(row["id"])
        if thread is not None:
            state += f"  {thread.get('status', '')}" + (f" solved {thread['solved']}" if thread.get("solved") else "")
            if thread.get("waiting"):
                state += "  WAITING"
        print(f"{row['id']}  {row['date']}  {row['kind']:<8} {row['version']:<40} {row['size'] // 1024:>5} KB  "
              f"{state:<28} {row['cause']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
