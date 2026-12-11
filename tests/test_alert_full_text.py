"""(user 2026-12-10 "no point for alerts to be cut") an alert's line under the name wraps, smaller, never cut."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtGui import QFont, QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_long_line_wraps_whole(app):
    from sprigcast.core.people_card import fit_lines

    font = QFont()
    font.setPixelSize(26)
    text = "Subscribed again · 6 Months · “" + "a cozy stream every night " * 4 + "”"
    lines, small, m = fit_lines(text, font, 420, 80, 3)
    assert 1 < len(lines) <= 3
    assert " ".join(lines) == " ".join(text.split())  # every word, nothing cut
    assert all(m.horizontalAdvance(one) <= 420 for one in lines)
    assert small.pixelSize() <= 26


def test_short_line_stays_one_line_full_size(app):
    from sprigcast.core.people_card import fit_lines

    font = QFont()
    font.setPixelSize(26)
    lines, small, _m = fit_lines("Just followed", font, 420, 80, 3)
    assert lines == ["Just followed"] and small.pixelSize() == 26


def test_far_too_long_cuts_only_the_last_line(app):
    from sprigcast.core.people_card import LEAST_PX, fit_lines

    font = QFont()
    font.setPixelSize(26)
    lines, small, m = fit_lines("word " * 300, font, 300, 60, 3)
    assert small.pixelSize() == LEAST_PX and lines[-1].endswith("…")
    assert all(m.horizontalAdvance(one) <= 300 for one in lines)


def test_resub_alert_paints(app):
    from sprigcast.events import StreamEvent
    from sprigcast.store import alerts

    event = StreamEvent(kind="resub", platform="twitch", user="SprigTester", amount=6, tier="1", test=True,
                        text="Six months already! Thank you for the cozy streams and the critters, see you tonight")
    assert not alerts.paint_alert(event, {}).isNull()
