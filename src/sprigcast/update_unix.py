"""Updates for the Mac app and the Linux download, as Setup does them on Windows.

Each release carries one download per system and chip (packaging/build_unix.sh):
SprigCast-<version>-macos-arm64.zip, -macos-x86_64.zip and -linux-x86_64.tar.gz (or .AppImage, for a copy run as
one), each with its fingerprint in
SHA256-<system>-<chip>.txt. A Mac gets the download for its own chip: an Intel copy running on Apple Silicon
(Rosetta) moves to the Apple-chip one.

The download is checked against its fingerprint, unpacked next to it and, on a Mac, Apple's signature on the new
app is checked. Once SprigCast closes, a small shell script puts the new app where the old one was (the old one
is kept until the new one is in place) and starts it again when asked. What it did goes into the helper's log,
which the next start reads, as on Windows.
"""

from __future__ import annotations

import functools
import logging
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

STAGED = "staged"  # where a checked download is unpacked, in the downloads folder
WAIT_S = 120  # how long the script waits for SprigCast to close


def system_and_chip(machine: str | None = None, arm64: bool | None = None) -> tuple[str, str] | None:
    """("macos", "arm64"), ("macos", "x86_64"), ("linux", "x86_64") ... for this computer; None on Windows."""
    if sys.platform == "darwin":
        if arm64 is None:
            arm64 = _apple_chip()
        return "macos", "arm64" if arm64 else "x86_64"
    if sys.platform.startswith("linux"):
        chip = (machine or platform.machine()).lower()
        return "linux", "arm64" if chip in ("aarch64", "arm64") else chip
    return None


@functools.lru_cache(maxsize=1)
def _apple_chip() -> bool:
    """An Apple chip, even when this copy is the Intel one running through Rosetta. Asked once a run: the update check
    asked twice for each of up to 50 releases, and a hundred programs started one after another held the window for
    0.4 s at a time over 4 s, about 20 s after opening (24/7 Mac's logs, 0.7 builds 5 to 8)."""
    from sprigcast.core.processes import run_light

    try:
        out = run_light(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return platform.machine() == "arm64"


def appimage(environ=None) -> Path | None:
    """The AppImage file this copy runs from (its runtime names it in APPIMAGE), or None."""
    env = os.environ if environ is None else environ
    found = (env.get("APPIMAGE") or "").strip()
    return Path(found) if found and os.path.isfile(found) else None


def archive_name(version: str, where: tuple[str, str] | None = None, environ=None) -> str | None:
    where = where or system_and_chip()
    if where is None:
        return None
    system, chip = where
    if system == "linux" and appimage(environ) is not None:  # an AppImage updates to the AppImage
        return f"SprigCast-{version}-{system}-{chip}.AppImage"
    return f"SprigCast-{version}-{system}-{chip}." + ("zip" if system == "macos" else "tar.gz")


def hashes_name(where: tuple[str, str] | None = None) -> str | None:
    where = where or system_and_chip()
    return f"SHA256-{where[0]}-{where[1]}.txt" if where else None


def app_dir(executable: str | None = None) -> Path | None:
    """The app this copy runs from: SprigCast.app on a Mac, the SprigCast folder on Linux (or the AppImage file).
    None when run from source (the layout packaging/build_unix.sh makes is checked, as update.unix_download does)."""
    if executable is None and sys.platform.startswith("linux") and appimage() is not None:
        return appimage()  # its folder is mounted read-only for the run: the file is what gets replaced
    parents = Path(executable or sys.executable).resolve().parents
    try:
        if (parents[2] / "SprigCast").is_file() and (parents[2] / "python").is_dir():
            return parents[2]  # Linux: SprigCast/python/bin/python3.12
        if (parents[3] / "MacOS" / "SprigCast").is_file() and parents[4].suffix == ".app":
            return parents[4]  # Mac: SprigCast.app/Contents/Resources/python/bin/python3.12
    except IndexError:
        pass
    return None


def can_replace(app: Path | None) -> bool:
    """Whether SprigCast may put a new app where this one is (its folder can be written, as /Applications can by
    the Mac's administrators)."""
    return app is not None and os.access(app.parent, os.W_OK) and os.access(app, os.W_OK)


MOVE_TO_APPLICATIONS = "Move SprigCast to Applications and open it from there to update in place."


def why_not(executable: str | None = None) -> str:
    """Why this copy can't update itself ("" when it can), for the log and the update pop-up. Paths are only named
    by kind, never in full (no personal data in logs). Mac build 29 (2026-11-30): Check for updates sent the
    user to the download page with nothing in the log saying why."""
    raw = Path(executable or sys.executable)
    if "/AppTranslocation/" in str(raw):  # macOS runs a downloaded app from a read-only copy until it's moved
        return "macOS runs it from a read-only copy (App Translocation). " + MOVE_TO_APPLICATIONS
    app = app_dir(executable)
    if app is None:
        return "run from source, not from the SprigCast app"
    if can_replace(app):
        return ""
    if "/Volumes/" in str(app):
        return "it runs from the disk image. " + MOVE_TO_APPLICATIONS
    kind = place_kind(app.parent)
    if kind in ("Applications", "your Applications"):  # already there (Maple, build 49: a direct start asked to move)
        return f"its folder ({kind}) can't be written by this account. Ask the Mac's administrator to update it."
    return f"its folder ({kind}) can't be written by this account. " + (
        MOVE_TO_APPLICATIONS if sys.platform == "darwin" else "Move the SprigCast folder somewhere you can write.")


def place_kind(folder: Path) -> str:
    """A folder by kind for the log: Applications, Downloads, Desktop, the home folder or elsewhere."""
    home = Path.home()
    for kind, where in (("Applications", Path("/Applications")), ("your Applications", home / "Applications"),
                        ("Downloads", home / "Downloads"), ("Desktop", home / "Desktop"), ("home", home)):
        try:
            if folder == where or folder.is_relative_to(where):
                return kind
        except (OSError, ValueError):
            continue
    return "elsewhere"


def unpack(archive: Path, folder: Path) -> Path:
    """Unpack the checked download into folder/staged and return the new app inside it."""
    staged = folder / STAGED
    shutil.rmtree(staged, ignore_errors=True)
    staged.mkdir(parents=True)
    if archive.suffix == ".AppImage":  # nothing to unpack: the checked file is the new app
        found = staged / archive.name
        shutil.copy2(archive, found)
        found.chmod(0o755)
        return found
    if archive.suffix == ".zip":  # ditto keeps the links and the signature a Mac app needs
        subprocess.run(["ditto", "-x", "-k", str(archive), str(staged)], check=True, capture_output=True,
                       timeout=600)
        found = next(staged.rglob("SprigCast.app"), None)
    else:
        subprocess.run(["tar", "-xzf", str(archive), "-C", str(staged)], check=True, capture_output=True,
                       timeout=600)
        found = staged / "SprigCast" if (staged / "SprigCast" / "SprigCast").is_file() else None
    if found is None:
        raise OSError("the download doesn't hold SprigCast")
    return found


def signature_problem(app: Path) -> str | None:
    """A Mac: None when Apple's check of the new app's signature passes, else a short reason. Linux: None."""
    if sys.platform != "darwin":
        return None
    try:
        result = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True,
                                text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"The new app's signature couldn't be checked ({exc})."
    if result.returncode != 0:
        log.warning("update: codesign: %s", (result.stderr or "").strip()[-300:])
        return "macOS doesn't trust the new app's signature."
    return None


SCRIPT = r"""
pid="$1"; new="$2"; app="$3"; restart="$4"; log="$5"; mac="$6"
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$log"; }
waited=0
while kill -0 "$pid" 2>/dev/null; do
  sleep 1; waited=$((waited + 1))
  if [ "$waited" -ge "$WAIT" ]; then say "SprigCast didn't close in $WAIT s: the update waits for the next time"; exit 1; fi
done
old="$app.old"
rm -rf "$old"
if mv "$app" "$old" && mv "$new" "$app"; then
  rm -rf "$old"
  say "updated in place after ${waited} s"
else
  [ -e "$app" ] || mv "$old" "$app"
  say "couldn't put the new app in place; the one you had stays"
fi
if [ "$restart" = 1 ]; then
  say "starting the new app (updater pid $$)"
  if [ "$mac" = 1 ]; then open "$app"
  elif [ -f "$app" ]; then nohup "$app" >/dev/null 2>&1 &  # the AppImage
  else nohup "$app/SprigCast" >/dev/null 2>&1 & fi
fi
"""


def launch(new_app: Path, pid: int, restart: bool, log_file: Path, app: Path | None = None) -> None:
    """Start the script that swaps the apps once SprigCast (pid) has closed. It outlives SprigCast."""
    app = app or app_dir()
    if app is None:
        raise OSError("SprigCast isn't running from its app here")
    script = SCRIPT.replace("$WAIT", str(WAIT_S))
    proc = subprocess.Popen(["/bin/sh", "-c", script, "sprigcast-update", str(pid), str(new_app), str(app),
                             "1" if restart else "0", str(log_file), "1" if sys.platform == "darwin" else "0"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, close_fds=True)
    log.info("update: the new app goes in once SprigCast (pid %s) closes (restart=%s, updater pid %s)", pid,
             restart, proc.pid)
