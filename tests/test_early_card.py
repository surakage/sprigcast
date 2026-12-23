"""macOS: the graphics card is opened at the start, off the window's thread (render/early_card.py)."""

from __future__ import annotations

import ctypes
import sys
import threading

import pytest

from sprigcast.render import early_card


class Call:
    """A stand-in for one CGL function: takes argtypes like the real one."""

    def __init__(self, does):
        self.does = does

    def __call__(self, *args):
        return self.does(*args)


class Cgl:
    """CGL as far as early_card uses it. `profiles`: the OpenGL versions this "Mac" has."""

    def __init__(self, profiles=(0x4100, 0x3200), made=0):
        self.calls, self.threads = [], set()
        self.CGLChoosePixelFormat = Call(self._choose)
        self.CGLCreateContext = Call(self._create)
        for name in ("CGLDestroyPixelFormat", "CGLSetCurrentContext", "CGLDestroyContext"):
            setattr(self, name, Call(lambda *a, name=name: self.calls.append(name) or 0))
        self.profiles, self.made = profiles, made

    def _choose(self, attributes, picture, count):
        self.threads.add(threading.current_thread().name)
        self.calls.append(("choose", list(attributes)))
        if attributes[1] in self.profiles:
            picture._obj.value = 11
        return 0

    def _create(self, picture, share, context):
        self.calls.append("create")
        if self.made == 0:
            context._obj.value = 22
        return self.made


def opened(gl) -> early_card.EarlyCard:
    card = early_card.EarlyCard(load=lambda path: gl)
    card.start()
    card.wait()
    return card


def test_the_card_is_held_until_the_compositor_has_its_own():
    gl = Cgl()
    card = opened(gl)
    assert gl.threads == {"sprigcast-early-card"}
    assert gl.calls[0] == ("choose", [99, 0x4100, 0])  # glcontext's own ask: no automatic switching (101)
    assert "CGLDestroyContext" not in gl.calls
    card.close()
    card.close()
    assert gl.calls.count("CGLDestroyContext") == 1


def test_an_older_mac_is_asked_for_opengl_3_2():
    gl = Cgl(profiles=(0x3200,))
    opened(gl).close()
    assert [c[1][1] for c in gl.calls if c[0] == "choose"] == [0x4100, 0x3200]
    assert "CGLDestroyContext" in gl.calls


@pytest.mark.parametrize("gl", [Cgl(profiles=()), Cgl(made=10004)])
def test_a_card_that_does_not_open_early_changes_nothing(gl):
    opened(gl).close()
    assert "CGLDestroyContext" not in gl.calls


def test_a_missing_framework_changes_nothing():
    def load(path):
        raise OSError("no such library")

    card = early_card.EarlyCard(load=load)
    card.start()
    card.wait()
    card.close()


def test_only_on_a_mac_and_not_with_the_off_switch(monkeypatch):
    monkeypatch.setattr(early_card, "_early", None)
    monkeypatch.setattr(sys, "platform", "linux")
    early_card.start()
    assert early_card._early is None
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("SPRIGCAST_NO_EARLY_CARD", "1")
    early_card.start()
    assert early_card._early is None


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_a_real_mac_opens_it():
    card = opened(ctypes.CDLL(early_card.FRAMEWORK))
    assert card._context.value
    card.close()
