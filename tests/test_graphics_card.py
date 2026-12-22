"""Choosing the graphics card SprigCast draws on (user 2026-12-01: "choose the gpu over the integrated gpu if both
are available")."""

from __future__ import annotations

import sys

import pytest

from sprigcast import sprigcore
from sprigcast.core import graphics_card as gc

INTEL = {"name": "Intel(R) UHD Graphics 630", "vendor_id": 0x8086, "dedicated_mb": 128, "software": False,
         "screens": 1}
NVIDIA = {"name": "NVIDIA GeForce GTX 1070", "vendor_id": 0x10DE, "dedicated_mb": 8192, "software": False,
          "screens": 0}
WARP = {"name": "Microsoft Basic Render Driver", "vendor_id": 0x1414, "dedicated_mb": 0, "software": True}


class Settings(dict):
    def value(self, key, default=None, type=None):  # noqa: A002 - QSettings' own name
        return self.get(key, default)

    def setValue(self, key, value):  # noqa: N802
        self[key] = value

    def remove(self, key):
        self.pop(key, None)


def test_windows_lists_the_hardware_cards_by_their_engine_number():
    found = gc.windows_cards([NVIDIA, WARP, INTEL])
    assert [(c.name, c.index, c.built_in) for c in found] == [
        ("NVIDIA GeForce GTX 1070", 0, False), ("Intel(R) UHD Graphics 630", 2, True)]


def test_two_of_the_same_card_are_told_apart():
    found = gc.windows_cards([NVIDIA, NVIDIA, INTEL])
    assert [c.name for c in found][:2] == ["NVIDIA GeForce GTX 1070", "NVIDIA GeForce GTX 1070 (2)"]
    assert gc.engine_adapter(found, key="NVIDIA GeForce GTX 1070") == 0  # a choice made before still holds
    assert gc.engine_adapter(found, key="NVIDIA GeForce GTX 1070 (2)") == 1


def test_the_engine_draws_on_the_chosen_card_or_the_automatic_one():
    found = gc.windows_cards([INTEL, NVIDIA])
    assert gc.engine_adapter(found, key="") == -1  # Automatic: the engine's own high-performance pick
    assert gc.engine_adapter(found, key="Intel(R) UHD Graphics 630") == 0
    assert gc.engine_adapter(found, key="NVIDIA GeForce GTX 1070") == 1
    assert gc.engine_adapter(found, key="A card taken out") == -1


def test_a_hybrid_laptop_is_only_split_when_the_card_drawn_on_has_no_screen():
    assert sprigcore.hybrid_split([INTEL, NVIDIA]) == ("NVIDIA GeForce GTX 1070", "Intel(R) UHD Graphics 630")
    assert sprigcore.hybrid_split([INTEL, NVIDIA], "NVIDIA GeForce GTX 1070")[0] == "NVIDIA GeForce GTX 1070"
    assert sprigcore.hybrid_split([INTEL, NVIDIA], "Intel(R) UHD Graphics 630") is None  # drawn where the screen is


def _drm(tmp_path, cards):
    """A /sys/class/drm with these cards: (cardN, slot, vendor, driver, vram)."""
    drm = tmp_path / "drm"
    drm.mkdir()
    for name, slot, vendor, driver, vram in cards:
        dev = tmp_path / "devices" / slot
        dev.mkdir(parents=True)
        (dev / "vendor").write_text(f"0x{vendor:04x}\n")
        if vram:
            (dev / "mem_info_vram_total").write_text(str(vram))
        drv = tmp_path / "drivers" / driver
        drv.mkdir(parents=True, exist_ok=True)
        (dev / "driver").symlink_to(drv)
        (drm / name).mkdir()
        (drm / name / "device").symlink_to(dev)
        (drm / f"{name}-HDMI-A-1").mkdir()  # a connector: not a card
    return drm


def test_linux_lists_each_card_once_and_tells_built_in_chips_apart(tmp_path):
    drm = _drm(tmp_path, [("card0", "0000:00:02.0", 0x8086, "i915", 0),
                          ("card1", "0000:01:00.0", 0x10DE, "nvidia", 0),
                          ("card2", "0000:05:00.0", 0x1002, "amdgpu", 512 << 20)])  # an AMD chip in the processor
    found = gc.linux_cards(drm, namer=lambda slot: f"Card at {slot}")
    assert [(c.key, c.driver, c.built_in) for c in found] == [
        ("0000:00:02.0", "i915", True), ("0000:01:00.0", "nvidia", False), ("0000:05:00.0", "amdgpu", True)]


def test_offload_settings_for_nvidia_and_for_mesa_cards():
    nvidia = gc.Card("RTX", "0000:01:00.0", False, driver="nvidia")
    assert gc.offload_env(nvidia)["__NV_PRIME_RENDER_OFFLOAD"] == "1"
    assert gc.offload_env(nvidia)["__GLX_VENDOR_LIBRARY_NAME"] == "nvidia"
    amd = gc.Card("RX", "0000:03:00.0", False, driver="amdgpu")
    assert gc.offload_env(amd) == {"DRI_PRIME": "pci-0000_03_00_0"}


def test_linux_uses_a_card_only_once_it_passed_its_check_and_remembers_the_answer():
    card = gc.Card("RX", "0000:03:00.0", False, driver="amdgpu")
    settings = Settings({gc.SETTING: card.key})
    checks = []

    def check(c):
        checks.append(c.key)
        return True, "AMD Radeon RX 6600"

    env: dict = {}
    assert gc.apply_linux(env, settings, [card], check) == "RX"
    assert env == {"DRI_PRIME": "pci-0000_03_00_0"} and settings[gc.CHECKED] == "0000:03:00.0=ok"
    env = {}
    assert gc.apply_linux(env, settings, [card], check) == "RX" and checks == ["0000:03:00.0"]  # once


def test_a_card_that_fails_its_check_is_not_used_until_picked_again():
    card = gc.Card("RTX", "0000:01:00.0", False, driver="nvidia")
    settings = Settings({gc.SETTING: card.key})
    env: dict = {}
    assert gc.apply_linux(env, settings, [card], lambda c: (False, "exit 2")) is None
    assert env == {} and settings[gc.CHECKED] == "0000:01:00.0=failed"
    assert gc.apply_linux(env, settings, [card], lambda c: pytest.fail("checked again")) is None
    gc.choose(card.key, settings)  # picked again in Settings: checked again at the next start
    assert gc.CHECKED not in settings
    assert gc.apply_linux(env, settings, [card], lambda c: (True, "NVIDIA GeForce RTX 3050")) == "RTX"


def test_drawing_on_the_processor_is_not_a_pass():
    class Done:
        returncode, stdout = 0, "llvmpipe (LLVM 15.0.7, 256 bits)\n"

    ok, said = gc.check_offload(gc.Card("x", "0000:01:00.0", False), run=lambda *a, **k: Done())
    assert not ok and "llvmpipe" in said


def test_automatic_and_a_desktop_that_already_chose_are_left_alone():
    card = gc.Card("RX", "0000:03:00.0", False, driver="amdgpu")
    assert gc.apply_linux({}, Settings(), [card], lambda c: pytest.fail("no check")) is None
    env = {"DRI_PRIME": "1"}  # started with prime-run or the desktop's "Launch using Discrete Graphics"
    assert gc.apply_linux(env, Settings({gc.SETTING: card.key}), [card], lambda c: pytest.fail("no check")) is None
    assert env == {"DRI_PRIME": "1"}


def test_the_choice_is_offered_with_two_cards_and_never_on_a_mac(monkeypatch):
    two = [gc.Card("a", "a", True), gc.Card("b", "b", False)]
    monkeypatch.setattr(sys, "platform", "win32")
    assert gc.offered(two) and not gc.offered(two[:1])
    monkeypatch.setattr(sys, "platform", "darwin")
    assert not gc.offered(two)


def test_a_new_choice_waits_for_a_restart(monkeypatch):
    monkeypatch.setattr(gc, "STARTED_WITH", "")
    monkeypatch.setattr(gc, "chosen", lambda: "NVIDIA GeForce GTX 1070")
    assert gc.waiting()
    monkeypatch.setattr(gc, "STARTED_WITH", "NVIDIA GeForce GTX 1070")
    assert not gc.waiting()


def test_warm_looks_the_cards_up_off_the_window_thread(monkeypatch):
    """lspci took 402 ms on the window's thread when Settings warmed up (Ubuntu test PC, 0.6 test build 5)."""
    import threading

    seen = []
    monkeypatch.setattr(gc, "_found", None)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(gc, "linux_cards", lambda: seen.append(threading.current_thread().name) or [])
    gc.warm().join(5)
    assert gc.cards() == []  # waits for the warm-up instead of looking again
    assert seen == ["graphics-cards"]
