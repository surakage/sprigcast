"""(user 2026-12-18) "make sure they all use there correct wording": what SprigCast says names the computer it runs on,
Mac on a Mac, not "PC" (Maple, build 19 Mac)."""

import importlib


def test_messages_name_a_mac_on_a_mac(monkeypatch):
    from sprigcast.core import systems
    from sprigcast.output import stream

    monkeypatch.setattr(systems.sys, "platform", "darwin")
    try:
        assert importlib.reload(systems).MACHINE == "Mac"
    finally:
        monkeypatch.undo()
        importlib.reload(systems)
    monkeypatch.setattr(stream, "MACHINE", "Mac")
    assert stream.retry_plan("Failed to resolve hostname live.twitch.tv", 0, 2.0)[0] == \
        " (this Mac can't reach the internet right now)"


def test_each_system_has_its_own_word(monkeypatch):
    from sprigcast.core import systems

    try:
        for platform, word in (("win32", "PC"), ("darwin", "Mac"), ("linux", "computer")):
            monkeypatch.setattr(systems.sys, "platform", platform)
            assert importlib.reload(systems).MACHINE == word
    finally:
        monkeypatch.undo()
        importlib.reload(systems)


def test_core_and_output_messages_use_the_machine_word():
    from pathlib import Path

    import sprigcast

    root = Path(sprigcast.__file__).parent
    said = {"output/stream.py": ["this {MACHINE} can't reach", "Your {MACHINE} can't prepare"],
            "output/preflight.py": ["This {MACHINE} can't reach"],
            "output/live_clock.py": ["because this {MACHINE} was too busy"],
            "core/helper_health.py": ["of the {MACHINE} this run"],
            "core/pacing.py": ["whole {MACHINE}'s CPU", "{MACHINE} memory free"],
            "app/main_window.py": ["this {systems.MACHINE} drew slower", "this {systems.MACHINE} is behind",
                                   "(your {systems.MACHINE} is behind)", '"%s caught up: previews back to 15'],
            "core/awake.py": ["the monitors and the computer awake while live"]}
    for name, words in said.items():
        text = (root / name).read_text(encoding="utf-8")
        for w in words:
            assert w in text, (name, w)


def test_nothing_says_graphics_card_when_the_cpu_draws():
    from pathlib import Path

    import sprigcast

    text = (Path(sprigcast.__file__).parent / "app/main_window.py").read_text(encoding="utf-8")
    assert 'log.info("graphics card caught up' not in text
    assert 'log.info("graphics card calm again' not in text
