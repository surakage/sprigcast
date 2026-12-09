"""Logs sent by the companion app (Control API phone.log): kept beside SprigCast's own, one rolling file per paired
device ("phone-<device>.log", about 1 MB with one older copy), and taken into reports and opt-in log sharing the
way the PC's day logs are.

The phone cleans its lines before sending (no chat, keys, codes or names; addresses cut to x.x.x.N). They are
cleaned again here with the PC's own rules (core/privacy.scrub) before they touch the disk.
"""

from __future__ import annotations

import re
from pathlib import Path

MAX_LINES = 500  # per message
MAX_CHARS = 2000  # per line
MAX_BYTES = 1024 * 1024  # a file rolls over to .1 past this
PREFIX = "phone-"
GLOB = f"{PREFIX}*.log"


def file_name(device: str) -> str:
    """The device's file: "phone-companion.log". Only plain letters and digits from its name; a name that the
    privacy rules would hide (a person's name, this PC's user) becomes "app"."""
    from sprigcast.core.privacy import scrub

    plain = re.sub(r"[^a-z0-9]+", "-", (device or "").lower()).strip("-")[:40]
    if not plain or scrub(plain) != plain:
        plain = "app"
    return f"{PREFIX}{plain}.log"


def clean(line: str) -> str:
    from sprigcast.core.privacy import scrub

    text = " ".join(str(line).splitlines())[:MAX_CHARS]
    return scrub(text)


def save(device: str, lines: list[str], folder: Path | None = None) -> int:
    """Append `lines` to the device's file (rolling it over first when it's full). Returns how many were saved."""
    if folder is None:
        from sprigcast.app.logbook import log_dir

        folder = log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file_name(device)
    try:
        if path.stat().st_size > MAX_BYTES:
            path.replace(path.with_name(path.name + ".1"))  # the one older copy
    except FileNotFoundError:
        pass
    text = "".join(clean(line) + "\n" for line in lines[:MAX_LINES])
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return min(len(lines), MAX_LINES)
