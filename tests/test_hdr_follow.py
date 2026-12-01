"""The HDR game to SDR look follows a capture card's picture by itself (user 2026-12-01)."""

from __future__ import annotations

import pytest

from sprigcast.core import hdr_follow
from sprigcast.core.scene import Filter, SourceConfig


@pytest.fixture(autouse=True)
def _fresh():
    hdr_follow._added.clear()
    yield
    hdr_follow._added.clear()


def _card(**kw):
    return SourceConfig(id="camera-3", kind="camera", name="HD60 X", **kw)


def _looks(source):
    return [f for f in source.filters if f.kind == "lut"]


def test_an_hdr_picture_gets_the_look_and_an_sdr_one_loses_it():
    card = _card()
    assert hdr_follow.follow(card, hdr_follow.PQ)
    (look,) = _looks(card)
    assert look.settings["look"] == "hdr_sdr" and look.settings["amount"] == 100 and look.settings[hdr_follow.AUTO]
    assert look.name == "HDR game to SDR" and look.enabled
    assert not hdr_follow.follow(card, hdr_follow.PQ)  # already on
    assert hdr_follow.follow(card, 0)
    assert _looks(card) == []
    assert not hdr_follow.follow(card, 0)


def test_the_streamers_own_hdr_look_is_left_alone():
    own = Filter(id="filter-1", kind="lut", name="Mood", settings={"look": "hdr_sdr", "amount": 80})
    card = _card(filters=[own])
    assert not hdr_follow.follow(card, hdr_follow.HLG)
    assert not hdr_follow.follow(card, 0)
    assert card.filters == [own]


def test_removing_sprigcasts_look_stops_the_following():
    card = _card()
    hdr_follow.follow(card, hdr_follow.PQ)
    card.filters.clear()  # the streamer took it off in Filters
    assert hdr_follow.follow(card, hdr_follow.PQ)
    assert card.settings[hdr_follow.FOLLOW] is False and _looks(card) == []
    assert not hdr_follow.follow(card, hdr_follow.PQ)


def test_switched_off_it_stays_off():
    card = _card()
    hdr_follow.follow(card, hdr_follow.PQ)
    _looks(card)[0].enabled = False
    assert not hdr_follow.follow(card, hdr_follow.PQ)
    assert _looks(card)[0].enabled is False


def test_each_canvas_list_gets_it_too():
    card = _card(canvas_filters={"vertical": []})
    hdr_follow.follow(card, hdr_follow.PQ)
    assert len(_looks(card)) == 1 and len(card.canvas_filters["vertical"]) == 1
    hdr_follow.follow(card, 0)
    assert card.canvas_filters["vertical"] == [] and _looks(card) == []


def test_only_cameras_and_capture_cards_follow():
    image = SourceConfig(id="image-1", kind="image", name="Logo")
    assert not hdr_follow.follow(image, hdr_follow.PQ) and image.filters == []


@pytest.mark.parametrize("trc, hdr", [(16, hdr_follow.PQ), (18, hdr_follow.HLG), (1, 0), (2, 0), (None, 0)])
def test_ffmpegs_transfer_numbers(trc, hdr):
    assert hdr_follow.hdr_of_trc(trc) == hdr
