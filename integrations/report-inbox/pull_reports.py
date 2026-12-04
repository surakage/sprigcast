"""Pull SprigCast reports from the report inbox (reports.slothbloom.com) with the read token.

    python integrations/report-inbox/pull_reports.py --since 2026-11-27        list them, newest first
    python integrations/report-inbox/pull_reports.py --since 2026-11-27 --new  only the ones nobody pulled yet
    python integrations/report-inbox/pull_reports.py SC-7F3K2M --out reports   download one zip (marks it pulled)
    python integrations/report-inbox/pull_reports.py --delete SC-7F3K2M SC-…   delete these from the inbox
    python integrations/report-inbox/pull_reports.py --delete-pulled          delete every pulled report

Each listed report shows when it was uploaded and either "pulled <time>" (someone downloaded it then) or NEW.
Deleting is permanent; reports also go on their own after 30 days.

The token comes from SPRIGCAST_REPORTS_TOKEN (the Worker's READ_TOKEN secret). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = os.environ.get("SPRIGCAST_REPORTS_URL", "https://reports.slothbloom.com")
KEPT_DAYS = 31  # the Worker lists at most this many days back


def _call(path: str, token: str, method: str = "GET") -> bytes:
    request = urllib.request.Request(f"{BASE}{path}", method=method,
                                     headers={"Authorization": f"Bearer {token}",
                                              "User-Agent": "sprigcast-pull-reports"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def _list(token: str, since: str | None) -> list[dict]:
    return json.loads(_call(f"/v1/reports?since={since or ''}", token))


def _delete(token: str, ids: list[str]) -> int:
    failed = 0
    for report in ids:
        try:
            _call(f"/v1/reports/{report}", token, method="DELETE")
            print(f"deleted {report}")
        except urllib.error.HTTPError as error:
            failed += 1
            print(f"{report}: not deleted ({'not found' if error.code == 404 else error.code})", file=sys.stderr)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", nargs="?", help="a report number, SC-XXXXXX, to download")
    parser.add_argument("--since", help="list reports from this day (YYYY-MM-DD); default today")
    parser.add_argument("--kind", help="only this kind: crash, problem, stream or import")
    parser.add_argument("--new", action="store_true", help="only reports nobody has pulled yet")
    parser.add_argument("--json", action="store_true", help="print the list as JSON")
    parser.add_argument("--out", default=".", help="folder for a downloaded zip")
    parser.add_argument("--delete", nargs="+", metavar="SC-XXXXXX", help="delete these reports from the inbox")
    parser.add_argument("--delete-pulled", action="store_true",
                        help="delete every report that has been pulled (all kept days)")
    args = parser.parse_args(argv)
    token = os.environ.get("SPRIGCAST_REPORTS_TOKEN", "")
    if not token:
        print("Set SPRIGCAST_REPORTS_TOKEN first (the report inbox's READ_TOKEN).", file=sys.stderr)
        return 2
    if args.delete:
        return _delete(token, args.delete)
    if args.delete_pulled:
        since = (datetime.now(timezone.utc) - timedelta(days=KEPT_DAYS)).strftime("%Y-%m-%d")
        pulled = [row["id"] for row in _list(token, since) if row.get("pulled")]
        if not pulled:
            print("no pulled reports to delete")
            return 0
        return _delete(token, pulled)
    if args.report:
        target = Path(args.out) / f"{args.report}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_call(f"/v1/reports/{args.report}", token))
        print(target)
        return 0
    rows = [row for row in _list(token, args.since)
            if (not args.kind or row["kind"] == args.kind) and (not args.new or not row.get("pulled"))]
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    for row in rows:
        uploaded = (row.get("uploaded") or row["date"])[:16].replace("T", " ")
        state = f"pulled {row['pulled'][:16].replace('T', ' ')}" if row.get("pulled") else "NEW"
        print(f"{row['id']}  {uploaded:<16}  {state:<23} {row['kind']:<8} {row['version']:<40} "
              f"{row['size'] // 1024:>5} KB  {row['cause']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
