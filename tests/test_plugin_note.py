"""A plugin's ordinary status ("off air: walkers come while live") is a calm note, not a problem (Dew, V1 build 9)."""

import sprigcast.store.chat_walkers  # noqa: F401 (registers its kind, as adding it does)
from sprigcast.app.names import plain_problem, plugin_note, short_status, status_summary


def test_a_plugin_status_is_a_note_not_a_problem():
    status = "off air: walkers come while live"
    assert plugin_note(status, "chat_walkers") == "Off air: walkers come while live."
    assert short_status(status, "chat_walkers") == ""
    assert plain_problem(status, "chat_walkers") is None
    assert status_summary(status, None, "chat_walkers") == ""


def test_a_real_plugin_problem_stays_a_problem():
    status = "couldn't reach Twitch"
    assert plugin_note(status, "chat_walkers") == ""
    assert short_status(status, "chat_walkers") == "problem"
    assert plain_problem(status, "chat_walkers") is not None


def test_sprigcast_own_sources_keep_their_problems():
    assert plugin_note("off air", "camera") == ""
    assert short_status("off air", "camera") == "problem"
    assert short_status("off air") == "problem"
