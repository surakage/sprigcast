"""What macOS's own crash report says, in plain text that can go in a report (app/tester_report.py).

A crash in native code (Qt, a graphics driver, Core Audio) leaves faulthandler only the Python line each thread was
on: the user's Mac (SC-VKDEJ3, 2026-12-03) crashed in the window's thread "at main.py, line 699 in run", which is Qt's
event loop, and nothing said where inside Qt. macOS writes its own report for every crash
(~/Library/Logs/DiagnosticReports/*.ips) with the crashing thread's native stack. This reads the newest one for
SprigCast and keeps only what says where it crashed: the exception, and the crashing thread's frames as library and
function. Nothing else from it is copied (no IDs, paths or the rest of the PC's details); the report's scrubber
checks the lines too.

The .ips format (macOS 12 and newer): one line of JSON (the header), then the body as JSON.
"""

from __future__ import annotations

import json
from pathlib import Path

FRAMES = 24  # frames kept from the crashing thread
MOST_BYTES = 8 * 2**20
# Whose crash: SprigCast's launcher execs the bundled Python, so the crash can carry either name.
NAMES = ("SprigCast", "python3")


def folder() -> Path:
    return Path.home() / "Library" / "Logs" / "DiagnosticReports"


def _read(path: Path) -> tuple[dict, dict] | None:
    try:
        if path.stat().st_size > MOST_BYTES:
            return None
        text = path.read_text("utf-8", errors="replace")
    except OSError:
        return None
    head_line, _, rest = text.partition("\n")
    try:
        head = json.loads(head_line)
        body = json.loads(rest) if rest.strip() else {}
    except ValueError:
        return None
    return head, body


def _ours(head: dict, body: dict) -> bool:
    name = str(body.get("procName") or head.get("app_name") or head.get("name") or "")
    where = str(body.get("procPath") or "")
    return name.startswith(NAMES) and ("SprigCast" in where or name.startswith("SprigCast"))


def newest(since: float, where: Path | None = None) -> Path | None:
    """The newest SprigCast crash report written after `since` (a timestamp), or None."""
    base = where or folder()
    try:
        found = sorted((p for p in base.glob("*.ips") if p.is_file() and p.stat().st_mtime >= since),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None
    for path in found:
        if path.name.startswith(NAMES):
            read = _read(path)
            if read and _ours(*read):
                return path
    return None


def summary(path: Path) -> list[str]:
    """A few lines: when, the exception, and the crashing thread's native stack (library + function)."""
    read = _read(path)
    if read is None:
        return []
    head, body = read
    images = [str(i.get("name") or "?") for i in body.get("usedImages") or [] if isinstance(i, dict)]
    exc = body.get("exception") or {}
    lines = [f"macOS crash report, {body.get('captureTime') or head.get('timestamp') or '?'}"]
    what = " ".join(str(exc.get(k)) for k in ("type", "signal") if exc.get(k))
    if exc.get("subtype"):
        what += f" ({exc['subtype']})"
    lines.append(f"Exception: {what or '?'}")
    term = (body.get("termination") or {}).get("indicator")
    if term:
        lines.append(f"Ended by: {term}")
    threads = body.get("threads") or []
    index = body.get("faultingThread")
    if not isinstance(index, int) or not 0 <= index < len(threads):
        index = next((i for i, t in enumerate(threads) if isinstance(t, dict) and t.get("triggered")), None)
    if index is None:
        return lines
    thread = threads[index] if isinstance(threads[index], dict) else {}
    label = thread.get("name") or thread.get("queue") or ""
    lines.append(f"Crashed thread {index}{f' ({label})' if label else ''}:")
    for n, frame in enumerate((thread.get("frames") or [])[:FRAMES]):
        if not isinstance(frame, dict):
            continue
        image = frame.get("imageIndex")
        lib = images[image] if isinstance(image, int) and 0 <= image < len(images) else "?"
        symbol = frame.get("symbol")
        at = f"{symbol} + {frame.get('symbolLocation', 0)}" if symbol else f"+ 0x{int(frame.get('imageOffset') or 0):x}"
        lines.append(f"  {n:2d} {lib}  {at}")
    return lines
