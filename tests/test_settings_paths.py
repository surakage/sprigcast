"""(Dew's Settings 0.8 recheck, 12-23) renaming SprigCast's own Settings pages must never touch other apps' paths:
Twitch's and Kick's dashboards keep their "Settings → Stream", Apple's System Settings keeps "General"."""

import io
import re
import tokenize
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "sprigcast"
WRONG = re.compile(r"[Dd]ashboard → Settings ›|System Settings ›|System Settings > App\b|Windows Settings ›")
OLD = re.compile(r"\bin Settings (→|>) (Stream|Video|General)\b|\(Settings (→|>) (Stream|Video|General)")


def test_other_apps_settings_paths_keep_their_own_names():
    found = [f"{p.relative_to(SRC)}:{n}" for p in SRC.rglob("*.py")
             for n, line in enumerate(p.read_text("utf-8").splitlines(), 1) if WRONG.search(line)]
    assert not found, found


def _texts(path: Path):
    """The file's strings (what people can read: messages, tooltips, help), not its comments."""
    for token in tokenize.generate_tokens(io.StringIO(path.read_text("utf-8")).readline):
        if token.type == tokenize.STRING or token.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
            yield token.start[0], token.string


def test_no_message_sends_people_to_a_settings_page_0_8_removed():
    # (render/compositor.py's GLSL is copied word for word into the native engine's shader_gl.h: its comments stay)
    found = [f"{p.relative_to(SRC)}:{n}" for p in SRC.rglob("*.py") if p.name != "compositor.py"
             for n, text in _texts(p) if OLD.search(text)]
    assert not found, found
