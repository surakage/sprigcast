"""A Preview never says anything in a real chat (Dew 2026-12-31: Doodle Patch's sample drawing was announced in the
user's own channel, six times). Every simulation of every plugin is played to its end, live and with all its chat
lines on, and any line that would go out fails."""

import importlib
import pkgutil
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import chat_bot, community, partners, plugin_hooks, store  # noqa: E402
from sprigcast.core import previews, workers  # noqa: E402
from sprigcast.core.source import Source  # noqa: E402
from sprigcast.output import twitch_auth  # noqa: E402

SECONDS, STEP = 90.0, 0.5  # a Preview has long ended by then


def _shows() -> list[tuple[str, type]]:
    """(plugin, class) of everything in the store with something to Preview."""
    found = []
    # The hooks these imports register (right-click entries, hotkeys...) are taken back afterwards: a store copy's
    # would sit beside the installed plugin's in later tests (PNGtuber's outfits listed twice in its menu test)
    hooks = {name: list(value) for name, value in vars(plugin_hooks).items()
             if name.startswith("_") and name.isupper() and isinstance(value, list)}
    for info in pkgutil.iter_modules(store.__path__):
        # only those with a Preview are imported: a plugin loaded from its file too (as other tests do) would have its
        # menus and hotkeys twice (test_pngtuber_upgrade, run after this one)
        code = (Path(store.__path__[0]) / f"{info.name}.py").read_text("utf-8")
        if "def simulate(" not in code and "moments.add(" not in code:
            continue
        module = importlib.import_module(f"{store.__name__}.{info.name}")
        for cls in list(vars(module).values()):
            if isinstance(cls, type) and cls.__module__ == module.__name__ and (info.name, cls) not in found \
                    and callable(getattr(cls, "simulate", None)) and cls.simulations(dict(getattr(cls, "defaults", {}))):
                found.append((info.name, cls))
    for name, value in hooks.items():
        getattr(plugin_hooks, name)[:] = value
    return found


SHOWS = _shows()


@pytest.fixture
def lines(monkeypatch):
    """What would have gone out, with Twitch signed in and the stream live."""
    out = []
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(twitch_auth, "connected_account", lambda *a, **k: "moss")
    monkeypatch.setattr(chat_bot, "bot_account", lambda *a, **k: "")
    monkeypatch.setattr(community, "twitch_call", lambda job, *args, **k: out.append(args))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, *a, **k: out.append(text))
    monkeypatch.setattr(partners, "_TAKING", {})  # leaves say when they last heard !starter, by the clock moved below
    began = time.monotonic()
    for module in [plugin_hooks, *(importlib.import_module(cls.__module__) for _name, cls in SHOWS)]:
        if hasattr(module, "live_for_viewers"):
            monkeypatch.setattr(module, "live_for_viewers", lambda: began)
    return out


def _settled() -> None:
    """The workers have done what was asked of them: all of them meet, so none still holds a job."""
    workers.picture(lambda: None).result(timeout=20)
    meet = threading.Barrier(workers.MAX_WORKERS)
    for job in [workers.run(meet.wait, 20) for _ in range(workers.MAX_WORKERS)]:
        job.result(timeout=30)


def test_the_store_has_previews_to_check():
    assert {"doodle_patch", "critter_memes", "critter_bingo", "roll_call"} <= {name for name, _cls in SHOWS}


@pytest.mark.parametrize("name, cls", SHOWS, ids=[f"{name}-{cls.__name__}" for name, cls in SHOWS])
def test_no_preview_of_any_plugin_reaches_chat(name, cls, lines, monkeypatch):
    chatty = {key: True for key, value in cls.defaults.items() if isinstance(value, bool)
              and any(word in key for word in ("say", "chat", "replies"))}
    settings = {**cls.defaults, **chatty}
    ahead, clock = [0.0], time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: clock() + ahead[0])
    for sid, _label, _place in cls.simulations(settings):
        source = cls(f"{name}-quiet", dict(settings)) if issubclass(cls, Source) else cls
        try:
            previews.play(source, sid)
            _settled()
            for _ in range(int(SECONDS / STEP)):
                if hasattr(source, "video_frame"):
                    source.video_frame()
                ahead[0] += STEP
            _settled()
        finally:
            if source is not cls:
                source.stop()
        assert not lines, f"{name}'s Preview {sid} said something in chat"


def test_chat_is_open_again_after_a_preview_and_closed_on_its_workers(lines):
    with previews.quiet():
        community.say("made up")
        chat_bot.say("made up", ("kick",))
        workers.run(lambda: community.say("made up")).result(timeout=20)
        workers.picture(lambda: chat_bot.say("made up")).result(timeout=20)
    _settled()
    assert not lines and not previews.on()
    community.say("real")
    chat_bot.say("real", ("kick",))
    end = time.monotonic() + 20
    while len(lines) < 2 and time.monotonic() < end:
        time.sleep(0.01)
    assert len(lines) == 2


def test_a_bingo_preview_leaves_the_game_that_is_on_alone(lines):
    from sprigcast.store import critter_bingo as cb

    source = cb.CritterBingoSource("bingo-quiet", dict(cb.CritterBingoSource.defaults))
    before = dict(cb.GAME)
    try:
        assert previews.play(source, "twitch:bingo") and cb.GAME == before
        assert source._trial.now()["winners"] == ["Fern"]
    finally:
        source.stop()
