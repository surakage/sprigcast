"""Settings → Updates → What's New: a few words on each big thing in this version. Written with each beta; a version
with nothing written here shows no card (never the last one's list under a new number)."""

from __future__ import annotations

WHATS_NEW: dict[str, tuple[str, ...]] = {
    "0.7": ("Free AI replies in chat", "Levels, titles and walk-ons", "Quote book", "Wi-Fi lights",
            "Camera From Anywhere", "Follow flood protection", "Playlist crossfade", "Simpler Settings"),
}


def whats_new(version: str | None = None) -> tuple[str, ...]:
    from sprigcast import __version__

    return WHATS_NEW.get(".".join((version or __version__).split(".")[:2]), ())
