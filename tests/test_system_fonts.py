"""Each system uses fonts of its own that look alike (user 2026-12-02), and only ones a stock install has."""

from sprigcast.core import system_fonts


def test_each_system_gets_its_own_fonts():
    assert system_fonts.sans("win32")[-1] == "Segoe UI"
    assert system_fonts.sans("darwin") == ["Helvetica Neue"]
    assert system_fonts.sans("linux")[0] == "Noto Sans"
    assert [system_fonts.mono(p) for p in ("win32", "darwin", "linux")] == ["Consolas", "Menlo", "DejaVu Sans Mono"]
    assert "Segoe UI Emoji" in system_fonts.symbols("win32") and "Apple Color Emoji" in system_fonts.symbols("darwin")
    windows_only = {"Segoe UI", "Segoe Print", "Bahnschrift", "Calibri", "Consolas", "Cascadia Code"}
    for platform in ("darwin", "linux"):
        named = {*system_fonts.sans(platform), system_fonts.mono(platform), *system_fonts.symbols(platform),
                 *system_fonts.choices(platform)}
        assert not named & windows_only, platform  # a Mac asked for Consolas searched every font it has


def test_usable_threads_follow_the_cpus_the_app_is_pinned_to(monkeypatch):
    """Row 182: Optimize counted all 4 threads of a PC SprigCast was pinned to 2 of."""
    import os

    from sprigcast.core import systems

    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {0, 1}, raising=False)
    assert systems.usable_threads() == 2


def test_no_drawing_names_a_font_most_computers_lack():
    """Maple, 24/7 Mac build 17: Critter Catch asked for "Inter", so Qt searched every font there (137 ms, three times).
    What comes after Nunito is system_fonts' own list for each system."""
    import re
    from pathlib import Path

    import sprigcast

    root = Path(sprigcast.__file__).parent
    bad = [f"{path.name}: {found}" for folder in ("core", "store", "sources") for path in (root / folder).rglob("*.py")
           for found in re.findall(r"setFamilies\((.*)\)", path.read_text("utf-8"))
           if re.search(r'"(Inter|Segoe UI|sans-serif|Arial|Helvetica)"', found)]
    assert not bad, bad
