"""The status word's why (health_word) in the person's language.

health_word makes each cause as one English line, which the log keeps as it is. On screen (the status drop-down, the
status tooltip, Garden Check) said() finds which of CAUSES made it and says that one in the chosen language, numbers
and place names kept. A cause it doesn't know shows as it came. tests/test_health_cause.py feeds it every cause."""

from __future__ import annotations

import re
from functools import cache

from sprigcast.core.lang import ENGLISH, chosen, tr

# {where}: place names, {why}: another of these lines; the rest are numbers.
CAUSES = (
    "the stream to {where} is reconnecting",
    "the stream is reconnecting",
    "{where} isn't showing this stream",
    "the stream to {where} dropped {n} frames in the last {s} s ({why})",
    "the stream dropped {n} frames in the last {s} s ({why})",
    "the connection: {s} s of picture waiting to be sent",
    "the connection: it fell behind and skips frames to catch up",
    "the encoder or this PC couldn't keep up",
    "the recording missed 1 frame as it started",
    "the recording missed 1 frame in the last {s} s",
    "the recording missed {n} frames as it started",
    "the recording missed {n} frames in the last {s} s",
    "the recording is missing nearly all of its frames as it started",
    "the recording is missing nearly all of its frames in the last {s} s",
    "the recording is missing {n}% of its frames as it started",
    "the recording is missing {n}% of its frames in the last {s} s",
    "drawing {fps} of {target} frames a second",
    "{n} frames drawn late in the last {s} s, while the screens were turning on or off (Windows)",
    "{n} frames drawn late in the last {s} s, while the screens were turning on or off",
    "{n} frames drawn late in the last {s} s, with the CPU {cpu}% busy",
    "{n} frames drawn late in the last {s} s (the graphics card only {gpu}% used, the CPU {cpu}% busy)",
    "{n} frames drawn late in the last {s} s (the graphics card only {gpu}% used)",
    "{n} frames drawn late in the last {s} s",
    "each frame takes {ms} ms of its {budget}",
)


@cache
def _patterns() -> tuple[tuple[re.Pattern, str], ...]:
    def part(m: re.Match) -> str:
        name = m.group(1)
        return f"(?P<{name}>{'.+?' if name in ('where', 'why') else r'[0-9.]+'})"

    return tuple((re.compile(re.sub(r"\\\{(\w+)\\\}", part, re.escape(line))), line) for line in CAUSES)


def _one(line: str) -> str:
    # a Mac's and Linux's own word: the other languages say "this computer" for all three
    plain = re.sub(r"\bthis (?:Mac|computer)\b", "this PC", line)
    for pattern, key in _patterns():
        found = pattern.fullmatch(plain)
        if found is None:
            continue
        parts = found.groupdict()
        if "where" in parts:
            parts["where"] = parts["where"].replace(" and ", f" {tr('and')} ")
        if "why" in parts:
            parts["why"] = _one(parts["why"])
        return tr(key, **parts)
    return line


def said(cause: str) -> str:
    """health_word's cause, one or several joined by "; ", in the chosen language."""
    if not cause or chosen() == ENGLISH:
        return cause
    return "; ".join(_one(line) for line in cause.split("; "))
