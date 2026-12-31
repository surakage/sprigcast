"""A made-up stream event (events.test) never says anything in the real chat (Dew, build 14, after Doodle Patch's
Preview spoke in the user's channel): every kind on every place is sent to every listener, live and signed in, with
every Stream Helper on, and nothing may go out, then or later."""

import importlib
import pkgutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from sprigcast import chat_aids, chat_bot, community, events, plugin_hooks, store
from sprigcast.core import workers
from sprigcast.output import twitch_auth

PLACES = ("twitch", "youtube", "kick", "tiktok")


@pytest.fixture
def heard(monkeypatch):
    """What would have gone out (chat lines, Twitch calls), with Twitch signed in, live, every helper on."""
    out = []
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(twitch_auth, "connected_account", lambda *a, **k: "moss")
    monkeypatch.setattr(chat_bot, "bot_account", lambda *a, **k: "")
    monkeypatch.setattr(community, "twitch_call", lambda job, *args, **k: out.append(args))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, *a, **k: out.append(text))
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: True)
    began = time.monotonic()
    modules = [importlib.import_module(f"{store.__name__}.{info.name}") for info in pkgutil.iter_modules(store.__path__)
               if "EVENTS.listen" in (Path(store.__path__[0]) / f"{info.name}.py").read_text(encoding="utf-8")]
    # (only the plugins that hear stream events: importing the rest adds their menus etc. twice in later tests)
    for module in (plugin_hooks, chat_bot, community, *modules):
        if hasattr(module, "live_for_viewers"):
            monkeypatch.setattr(module, "live_for_viewers", lambda: began)
    helpers = chat_aids.Helpers(path=None)
    helpers.settings = {k: True if isinstance(v, bool) else v for k, v in helpers.settings.items()}
    helpers.live = lambda: True
    helpers.say = lambda text, place: out.append(text)
    helpers.run = lambda fn, *a: fn(*a)
    helpers.sprout_shouts = lambda *a: False
    acts = {name: (lambda *a, _n=name, **k: out.append((_n, a))) for name in ("snooze", "shoutout", "set_modes")}
    helpers.twitch = SimpleNamespace(ads=lambda *a, **k: None, modes=lambda *a, **k: None,
                                     signed_in=lambda *a, **k: True, **acts)  # reads: they send nothing
    before = list(events.EVENTS._listeners)
    events.EVENTS.listen(chat_bot._thanked)
    events.EVENTS.listen(helpers.event)
    monkeypatch.setattr(events.EVENTS, "gate", None)
    yield SimpleNamespace(out=out, app=app, helpers=helpers)
    events.EVENTS._listeners = before


def _settled(app) -> None:
    for lane in (workers.run, workers.picture):
        for _ in range(2):
            lane(lambda: None).result(timeout=20)
    app.processEvents()


@pytest.mark.parametrize("place", PLACES)
def test_no_made_up_event_reaches_chat(place, heard):
    for kind in events.KINDS:
        events.test_action(None, {"kind": kind, "platform": place})
        _settled(heard.app)
        assert not heard.out, f"events.test {place} {kind} said {heard.out}"
    heard.helpers.tick(time.monotonic() + 600)  # the raid shoutout's turn, the ad's end
    _settled(heard.app)
    assert not heard.helpers.thank_raiders() and not heard.out


def test_a_real_raid_still_gets_its_shoutout(heard):
    """The same helpers, the same raid, not made up: it's shouted out and thanked, so the test above means something."""
    raid = events.StreamEvent(kind="raid", platform="twitch", user="Fern", user_id="7", amount=30)
    events.EVENTS.push(raid)
    heard.helpers.tick(time.monotonic() + 600)
    assert heard.helpers.thank_raiders() and heard.out
