"""(user 2026-12-24 "if a critter is not chosen then continue ... without them") a viewer's picture on the people
cards (Fan Crown, First Five, Roll Call, Text to Speech): their profile picture, else the partner critter they
picked, else no critter (the plain letter disc), never a random one."""

from sprigcast import partners
from sprigcast.core import avatars, people_card


def test_face_is_the_partner_or_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "critter-partners.json"))
    monkeypatch.setattr(avatars, "by_name", lambda name: None)
    assert people_card.face("Fern") is None
    assert people_card.face("") is None
    assert partners.PARTNERS.choose_starter("twitch:1", "Fern", 4)
    picture = people_card.face("Fern")
    assert picture and picture.endswith(f"{partners.critter_id('twitch:1')}.webp")
    assert people_card.face("Fern", "kick") is None  # another place's Fern is someone else
