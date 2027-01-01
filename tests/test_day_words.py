"""Days as the chosen language writes them, on every system (Poppy, 2027-01-01: "Last seen Dec 12, 2026" in English in a
French window, and Chat Levels' First Seen used %-d, a code Windows doesn't have)."""

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

import sprigcast
from sprigcast.core import lang

DAY = datetime(2026, 12, 2, 14, 21)


@pytest.fixture(autouse=True)
def _language():
    before = lang.chosen()
    yield
    lang.use(before)


@pytest.mark.parametrize("code,short,long", [("en", "Dec 2", "Dec 2, 2026"), ("es", "2 dic", "2 dic 2026"),
                                             ("fr", "2 déc.", "2 déc. 2026")])
def test_a_day_in_each_language(code, short, long):
    lang.use(code)
    for at in (DAY, DAY.date(), DAY.timestamp()):
        assert lang.day_words(at) == short and lang.day_words(at, year=True) == long


def test_every_place_that_names_a_day_says_it_in_the_language():
    from sprigcast.app import account_phone, mod_people, plugin_data, record_menu, view_levels
    from sprigcast.app.connections_page import last_seen, paired_on

    lang.use("es")
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    assert last_seen("2026-12-20T11:58:00Z", now) == "Última conexión: hace 2 min"
    assert last_seen("2026-12-02T12:00:00Z", now) == "Última conexión: 2 dic"
    assert paired_on("2026-12-02") == "Vinculado: 2 dic"
    assert view_levels.day(DAY.timestamp()) == "2 dic" and view_levels.day(0) == "—"
    assert mod_people.when_words(DAY.timestamp()) == "2 dic"
    assert record_menu.when_text(DAY.timestamp(), now.timestamp()) == "2 dic 14:21"
    assert plugin_data._when("2026-12-02 08-14-03 (2)") == "2 dic 2026, 08:14 (2)"
    assert account_phone.month_day(DAY.date()) == "2 dic"


def test_spanish_one_oclock_is_singular():
    lang.use("es")
    line = "The next backup can be made at {time}."
    line = "Already backed up {n} min ago. " + line
    assert lang.tr(line, n=5, time=lang.clock(datetime(2026, 12, 2, 1, 5))).endswith("a la 1:05.")
    assert lang.tr(line, n=5, time=lang.clock(datetime(2026, 12, 2, 11, 5))).endswith("a las 11:05.")
    assert lang.tr(line, n=5, time="1:05:10").endswith("a las 1:05:10.")


def test_no_date_code_that_windows_lacks():
    bad = [p.name for p in Path(sprigcast.__file__).parent.rglob("*.py")
           if re.search(r"strftime\([^)]*%-", p.read_text(encoding="utf-8"))
           and "Never strftime" not in p.read_text(encoding="utf-8")]
    assert not bad
