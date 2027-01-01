"""(New Year live, user's PC, build 17) A plugin's reward look read the Twitch login from the settings on the window's
thread every half second, and once it held the window 460 ms. It is kept for 30 s, and a new sign-in replaces it."""

import logging

from sprigcast.output import twitch_auth


def test_the_login_is_read_once_in_a_while_and_follows_a_new_sign_in(monkeypatch, caplog):
    monkeypatch.setattr(twitch_auth, "LOGIN_KEPT_S", 30.0)
    reads = []
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: reads.append(1) or "sloth")
    assert twitch_auth.kept_login() == "sloth" and twitch_auth.kept_login() == "sloth"
    assert reads == [1]  # read once, then kept
    monkeypatch.setattr(twitch_auth, "_events", None)
    monkeypatch.setattr("PySide6.QtCore.QSettings.setValue", lambda self, key, value: None)
    twitch_auth._announce("bunny")  # signed in as another account: at once, no wait
    assert twitch_auth.kept_login() == "bunny" and reads == [1]


def test_a_slow_read_is_said(monkeypatch, caplog):
    ticks = iter([0.0, 0.46])
    monkeypatch.setattr("time.perf_counter", lambda: next(ticks))
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "sloth")
    with caplog.at_level(logging.INFO, logger="sprigcast.output.twitch_auth"):
        twitch_auth.kept_login()
    assert "twitch: reading the signed-in login took 460 ms" in caplog.text
    assert "sloth" not in caplog.text
