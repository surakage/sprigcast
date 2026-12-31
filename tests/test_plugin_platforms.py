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


def test_a_plugin_whose_platforms_are_only_extras_needs_no_sign_in(monkeypatch):
    """(Petal 12-31) Critter Faces works with only a webcam, but the store asked for a sign-in first."""
    from sprigcast import plugin_store
    from sprigcast.app import accounts_page, plugin_store_page

    monkeypatch.setattr(accounts_page, "signed_in_as", lambda _p: "")
    found = {p.id: p for p in plugin_store.catalog()}
    faces = found["critter_faces"]
    assert "tiktok" in faces.platforms and plugin_store_page.sign_in_needed(faces) == ""
    assert "Sign-In" not in dict(faces.requirements)
    assert plugin_store_page.sign_in_needed(found["roll_call"]).startswith("Sign in")
