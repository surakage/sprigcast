"""Plugins say which platforms they need; one with no signed-in platform shows grayed out (user 2026-12-06)."""

from sprigcast import plugin_store


def test_store_plugins_name_their_platforms():
    plugins = {p.id: p for p in plugin_store.catalog()}
    assert plugins["fan_crown"].platforms == ("twitch", "kick")  # (user 2026-12-30) a Kick reward too
    assert plugins["critter_catch"].platforms == ("twitch", "youtube", "kick")  # (user 2026-12-08) jars on all three
    assert plugins["alerts"].platforms == ("twitch", "youtube", "kick", "tiktok")  # TikTok through TikFinity
    assert plugins["cover_art"].platforms == ("twitch", "kick")
    assert plugins["countdown"].platforms == ()


def test_needs_sign_in_words(monkeypatch):
    from sprigcast.app import accounts_page

    signed = {"twitch": "", "youtube": "", "kick": ""}
    monkeypatch.setattr(accounts_page, "signed_in_as", lambda p: signed.get(p, ""))
    assert plugin_store.needs_sign_in(()) == ""
    assert plugin_store.needs_sign_in(("twitch",)) == "Sign in to Twitch"
    assert plugin_store.needs_sign_in(("twitch", "kick")) == "Sign in to Twitch or Kick"
    assert plugin_store.needs_sign_in(("twitch", "youtube", "kick")) == "Sign in to Twitch, YouTube or Kick"
    signed["kick"] = "pal"
    assert plugin_store.needs_sign_in(("twitch", "youtube", "kick")) == ""  # one of them is enough
    assert plugin_store.needs_sign_in(("twitch",)) == "Sign in to Twitch"
