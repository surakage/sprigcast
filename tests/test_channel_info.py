"""sprigcast/channel_info.py: one category read a minute, shared by Cover Art, Playing Now and the chat bot."""
from __future__ import annotations

import pytest

from sprigcast import channel_info


@pytest.fixture
def twitch(monkeypatch):
    from sprigcast.output import twitch_auth

    asked = []
    game = {"id": "509658", "name": "Just Chatting"}

    def helix(path_for, scope=None):
        path = path_for("42")
        asked.append(path)
        if path.startswith("/channels?"):
            return {"data": [{"game_id": game["id"], "game_name": game["name"]}]}
        return {"data": [{"box_art_url": f"https://static-cdn.jtvnw.net/ttv-boxart/{game['id']}-{{width}}x{{height}}.jpg"}]}

    monkeypatch.setattr(twitch_auth, "helix_get", helix)
    return asked, game


def test_everyone_asking_within_a_minute_shares_one_read(twitch):
    asked, _ = twitch
    first = channel_info.category("twitch")
    assert first == channel_info.category("twitch") == channel_info.category("twitch")
    assert first.key == "twitch-509658" and first.name == "Just Chatting" and "{width}" in first.art_url
    assert asked == ["/channels?broadcaster_id=42", "/games?id=509658"]


def test_the_art_is_read_again_only_when_the_category_changes(twitch):
    asked, game = twitch
    channel_info.category("twitch")
    channel_info.category("twitch", max_age=0)  # a minute later, same game
    assert asked.count("/games?id=509658") == 1 and asked.count("/channels?broadcaster_id=42") == 2
    game.update(id="27471", name="Minecraft")
    assert channel_info.category("twitch", max_age=0).name == "Minecraft" and asked[-1] == "/games?id=27471"


def test_a_failure_is_kept_for_the_minute_too(monkeypatch):
    from sprigcast.output import twitch_auth

    calls = []

    def signed_out(path_for, scope=None):
        calls.append(1)
        raise twitch_auth.TwitchAuthError("Connect Twitch first")

    monkeypatch.setattr(twitch_auth, "helix_get", signed_out)
    for _ in range(3):
        with pytest.raises(twitch_auth.TwitchAuthError):
            channel_info.category("twitch")
    assert len(calls) == 1
