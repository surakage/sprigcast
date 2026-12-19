"""Going back to the previous version in one click (S3, user 2026-12-09), Windows.

Since Pollen's installer change (PR 1515), an update moves the installed program folder ({app}\\python) whole to
{app}\\previous\\python before copying the new one in, so one earlier version is always kept, with
{app}\\previous\\kept.txt saying when. Going back swaps the two folders once SprigCast has closed: a hidden
PowerShell waits for it, renames python -> previous\\python and previous\\python -> python (instant, same drive),
then starts SprigCast again. Going back twice is going forward again. Each step is written to go-back.log in
{app}\\previous, read and logged at the next start, so a quiet failure is seen.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from sprigcast import short_version, update

log = logging.getLogger(__name__)

KEPT = "previous"
LOG_NAME = "go-back.log"
_VERSION_LINE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']', re.M)


@dataclass(frozen=True)
class Kept:
    label: str  # "Beta 0.6 test build 4" or "Beta 0.5": what the button says
    kept_on: str  # "2026-12-09 21:40:12" from kept.txt, or "" when it isn't there


def _package(python_dir: Path) -> Path:
    return python_dir / "Lib" / "site-packages" / "sprigcast"


_KNOWN: dict[Path, Kept | None] = {}


def kept(app: Path | None = None, fresh: bool = False) -> Kept | None:
    """The version kept by the last update, or None when there is none to go back to (no folder, or no program in
    it): the button stays hidden then. Read once a run (Mikedog151, build 20: the three small reads held Settings
    983 ms on a slow disk); an update that changes it restarts SprigCast. fresh: read it again."""
    app = update.installed_dir() if app is None else app
    if app is None:
        return None
    if not fresh and app in _KNOWN:
        return _KNOWN[app]
    _KNOWN[app] = found = _read_kept(app)
    return found


def _read_kept(app: Path) -> Kept | None:
    python = app / KEPT / "python"
    if not (python / "SprigCast.exe").is_file():
        return None
    package = _package(python)
    try:
        found = _VERSION_LINE.search((package / "__init__.py").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        found = None
    version = found[1] if found else ""
    test = 0
    try:
        stamp = json.loads((package / "build.json").read_text(encoding="utf-8-sig"))
        if isinstance(stamp, dict) and stamp.get("kind") == "test":
            test = int(stamp.get("test") or 0)
    except (OSError, ValueError, TypeError):
        pass
    try:
        kept_on = (app / KEPT / "kept.txt").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        kept_on = ""
    label = short_version(version, test) if version else "the previous version"
    return Kept(label, kept_on)


def _q(text: str) -> str:
    return text.replace("'", "''")


def swap_command(app: Path, pid: int, restart: bool = True) -> list[str]:
    """A hidden PowerShell that waits for SprigCast (`pid`) and anything else running from {app}\\python (capture,
    page and plugin helpers) to close, then swaps python and previous\\python. A step that fails puts back what it
    moved, so SprigCast is never left without a program."""
    now, old, stage = str(app / "python"), str(app / KEPT / "python"), str(app / "python-older")
    note = str(app / KEPT / LOG_NAME)
    script = (
        f"$log = '{_q(note)}'; "
        "function Say($t) { try { Add-Content -LiteralPath $log -Value ((Get-Date -Format o) + ' ' + $t) } catch {} }; "
        f"$now = '{_q(now)}'; $old = '{_q(old)}'; $stage = '{_q(stage)}'; "
        f"Say 'going back: waiting for SprigCast ({int(pid)}) to close'; "
        f"$p = Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
        "if ($p) { [void]$p.WaitForExit(180000) }; "
        "for ($i = 0; $i -lt 30; $i++) { "
        "$left = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($now + '\\') }); "
        "if ($left.Count -eq 0) { break }; Start-Sleep -Seconds 1 }; "
        "$done = $false; "
        "for ($i = 0; $i -lt 10 -and -not $done; $i++) { "
        "try { "
        "Move-Item -LiteralPath $old -Destination $stage -ErrorAction Stop; "
        "try { Move-Item -LiteralPath $now -Destination $old -ErrorAction Stop } "
        "catch { Move-Item -LiteralPath $stage -Destination $old; throw }; "
        "try { Move-Item -LiteralPath $stage -Destination $now -ErrorAction Stop } "
        "catch { Move-Item -LiteralPath $old -Destination $now; Move-Item -LiteralPath $stage -Destination $old; throw }; "
        "$done = $true } "
        "catch { Say ('going back: not yet (' + $_.Exception.Message + ')'); Start-Sleep -Seconds 2 } }; "
        "if ($done) { Set-Content -LiteralPath (Join-Path (Split-Path $old) 'kept.txt') "
        "-Value (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); Say 'going back: swapped (the newer version is kept now)' } "
        "else { Say 'going back: gave up; nothing changed' }"
    )
    if restart:
        script += f"; Start-Process -FilePath (Join-Path $now 'SprigCast.exe') -WorkingDirectory '{_q(str(app))}'"
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-Command", script]


def start(pid: int, restart: bool = True, app: Path | None = None) -> bool:
    """Start the swap helper so it outlives SprigCast; the caller then closes SprigCast. False when there's nothing
    to go back to. The caller refuses while live or recording."""
    app = update.installed_dir() if app is None else app
    if app is None or kept(app) is None:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
    command = swap_command(app, pid, restart)
    for extra in ((breakaway, 0) if breakaway else (0,)):
        try:
            subprocess.Popen(command, creationflags=flags | extra, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break
        except OSError:
            if not extra:
                raise
    log.info("going back to %s once SprigCast closes (restart=%s)", kept(app).label, restart)
    return True


def report(app: Path | None = None) -> str | None:
    """What the last go-back helper wrote (then forgotten), or None."""
    app = update.installed_dir() if app is None else app
    if app is None:
        return None
    path = app / KEPT / LOG_NAME
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        path.unlink()
    except OSError:
        return None
    return text or None
