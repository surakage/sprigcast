"""Pull SprigCast reports from the report inbox (reports.slothbloom.com) with the read token.

    python integrations/report-inbox/pull_reports.py --since 2026-11-27        list them, newest first
    python integrations/report-inbox/pull_reports.py SC-7F3K2M --out reports   download one zip (stamps it opened)
    python integrations/report-inbox/pull_reports.py --new                     list only reports nobody opened yet
    python integrations/report-inbox/pull_reports.py --delete SC-7F3K2M ...    delete reports
    python integrations/report-inbox/pull_reports.py --clean-up 3              delete reports opened 3+ days ago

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


def _get(path: str, token: str, method: str = "GET") -> bytes:
    request = urllib.request.Request(f"{BASE}{path}", method=method,
                                     headers={"Authorization": f"Bearer {token}",
                                              "User-Agent": "sprigcast-pull-reports"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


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
                        help="delete every report first opened at least DAYS days ago")
    args = parser.parse_args(argv)
    token = os.environ.get("SPRIGCAST_REPORTS_TOKEN", "")
    if not token:
        print("Set SPRIGCAST_REPORTS_TOKEN first (the report inbox's READ_TOKEN).", file=sys.stderr)
        return 2
    if args.delete:
        for report in args.delete:
            _get(f"/v1/reports/{report}", token, method="DELETE")
            print(f"deleted {report}")
        return 0
    if args.clean_up is not None:
        since = (datetime.now(timezone.utc) - timedelta(days=31)).strftime("%Y-%m-%d")
        rows = json.loads(_get(f"/v1/reports?since={since}", token))
        old = opened_before(rows, args.clean_up)
        for row in old:
            _get(f"/v1/reports/{row['id']}", token, method="DELETE")
            print(f"deleted {row['id']}  (opened {row['opened']})")
        print(f"{len(old)} deleted, {len(rows) - len(old)} kept")
        return 0
    if args.report:
        target = Path(args.out) / f"{args.report}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_get(f"/v1/reports/{args.report}", token))
        print(target)
        return 0
    rows = json.loads(_get(f"/v1/reports?since={args.since or ''}", token))
    for row in rows:
        if args.kind and row["kind"] != args.kind:
            continue
        if args.new and row.get("opened"):
            continue
        state = f"opened {row['opened']}" if row.get("opened") else "NEW"
        print(f"{row['id']}  {row['date']}  {row['kind']:<8} {row['version']:<40} {row['size'] // 1024:>5} KB  "
              f"{state:<28} {row['cause']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
