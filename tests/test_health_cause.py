"""The status word's why shows in the person's language, every cause health_word can make (Root, 2027-01-01: PR 3194's
new cause showed in English inside a Spanish or French status)."""

import json
from pathlib import Path

import pytest

from sprigcast.app import health_cause
from sprigcast.app.health_word import Second, _level
from sprigcast.core import lang

DATA = Path(lang.__file__).parent.parent / "data" / "lang"


@pytest.fixture(autouse=True)
def _language():
    before = lang.chosen()
    yield
    lang.use(before)


def _made() -> list[str]:
    fine = {"fps": 60, "target": 60, "render_ms": 4}
    live = {**fine, "live": True, "stream_frames": 55}
    rec = {**fine, "recording": True, "record_due": 60}
    late = {**fine, "late": 20}
    seconds = [
        {**live, "reconnecting": True},
        {**live, "reconnecting": True, "reconnecting_places": ("Twitch", "Kick")},
        {**live, "unseen_places": ("YouTube",)},
        {**live, "stream_dropped": 5},
        {**live, "stream_dropped": 5, "stream_places": ("TikTok",)},
        {**live, "stream_dropped": 5, "stream_places": ("TikTok", "Kick"), "stream_backlog": 3.9},
        {**rec, "record_lost": 1},
        {**rec, "record_lost": 6},
        {**rec, "record_lost": 60},
        {**rec, "record_lost": 6, "record_start": True},
        {**rec, "record_lost": 60, "record_start": True},
        {**fine, "fps": 21},
        late,
        {**late, "screens": True},
        {**late, "cpu": 97.0},
        {**late, "gpu": 7.0, "cpu": 30.0},
        {**late, "gpu": 7.0},
        {**fine, "render_ms": 40},
    ]
    causes = [_level([Second(**s)] * n)[1] for s in seconds for n in (1, 3)]
    for start in (True, False):  # one frame missed in the window
        causes.append(_level([Second(**rec, record_start=start)] * 2
                             + [Second(**rec, record_lost=1, record_start=start)])[1])
    return [c for c in causes if c]


@pytest.mark.parametrize("code", ["es", "fr"])
def test_every_cause_is_said_in_the_language(code):
    words = json.loads((DATA / f"{code}.json").read_text(encoding="utf-8"))
    assert not [line for line in health_cause.CAUSES if line not in words]
    lang.use(code)
    made = _made()
    assert len(set(made)) >= 20
    for cause in made:
        for line in cause.split("; "):
            said = health_cause.said(line)
            assert said != line and "{" not in said, line
            for english in ("frames", "the ", " and ", "last"):
                assert english not in said, said


def test_numbers_places_and_several_causes_are_kept():
    lang.use("es")
    cause = ("the stream to TikTok and Kick dropped 42 frames in the last 10 s (the connection: 3.9 s of picture waiting "
             "to be sent); drawing 21 of 30 frames a second")
    assert health_cause.said(cause) == (
        "el directo a TikTok y Kick perdió 42 fotogramas en 10 s (la conexión: 3.9 s de imagen esperando a "
        "enviarse); se dibujan 21 de 30 fotogramas por segundo")
    lang.use("fr")
    for machine in ("PC", "Mac", "computer"):
        assert health_cause.said(f"the encoder or this {machine} couldn't keep up") == \
            "l'encodeur ou cet ordinateur n'a pas suivi"


def test_english_and_an_unknown_cause_stay_as_they_came():
    lang.use("en")
    assert health_cause.said("drawing 21 of 30 frames a second") == "drawing 21 of 30 frames a second"
    lang.use("es")
    assert health_cause.said("something new") == "something new" and health_cause.said("") == ""
