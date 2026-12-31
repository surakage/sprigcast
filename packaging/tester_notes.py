"""Write a test build's release text: what changed since the last test build, then the tester guide.

    python packaging/tester_notes.py test-0.7-10 notes.md

The in-app update pop-up shows the first part as what's new and leaves the guide out (update.changes_only). Until
0.7 test build 9 the text was the guide alone, so the pop-up never said what a test build changed. Needs the git
history (checkout with fetch-depth 0), as the Discord post does.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discord_post import changes_since_last_test  # noqa: E402

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "tester-guide.md"
# A hand-written list for one build, in plain words (Lichen 2026-12-31: pull request titles read like code notes).
# docs/whats-new/test-0.7-15.md wins over the titles when it's there; Pollen writes it before the build.
WRITTEN = Path(__file__).resolve().parent.parent / "docs" / "whats-new"
NOTHING = "Fixes and small changes since the last test build."
# Titles that mean nothing to a tester: translations, the changelog itself, tests by their file name
_INSIDE = re.compile(r"(es/fr|changelog|test_\w+|guard|tests?|ci|account worker|phone voices check)\b", re.I)


def whats_new(tag: str) -> str:
    """The changes as a Markdown list, without pull request numbers."""
    written = WRITTEN / f"{tag}.md"
    if written.is_file():
        text = written.read_text(encoding="utf-8").strip()
        if text:
            return text
    titles = [title for title, _pr in changes_since_last_test(tag)[1] if not _INSIDE.match(title)]
    return "\n".join(f"- {title}" for title in titles) or NOTHING


def notes(tag: str, guide: str) -> str:
    return f"## What's new\n\n{whats_new(tag)}\n\n{guide.strip()}\n"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    Path(argv[2]).write_text(notes(argv[1], GUIDE.read_text(encoding="utf-8")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
