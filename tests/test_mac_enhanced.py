"""Twitch Enhanced Broadcasting on a Mac (Maple, Mac build 21, 2026-12-19): offered on Macs with an Apple chip,
which Twitch takes; an Intel Mac is told why not (SPRIGCAST_TRY_ENHANCED=1 asks Twitch anyway, for a hidden test)."""

import platform

from sprigcast.core import systems
from sprigcast.output import enhanced

REAL_HAS = systems.has  # taken when the file loads: conftest offers everything during each test


def test_an_apple_chip_is_offered_and_an_intel_mac_is_told_why():
    assert enhanced.mac_offer("arm64", {}) == ""
    assert enhanced.mac_offer("x86_64", {}) == enhanced.INTEL_MAC
    assert "Apple chip" in enhanced.INTEL_MAC and "Intel" in enhanced.INTEL_MAC
    assert enhanced.mac_offer("x86_64", {"SPRIGCAST_TRY_ENHANCED": "1"}) == ""


def test_the_mac_switch_follows_the_chip(monkeypatch):
    monkeypatch.setattr(systems, "has", REAL_HAS)
    monkeypatch.setattr(systems.sys, "platform", "darwin")
    monkeypatch.delenv("SPRIGCAST_TRY_ENHANCED", raising=False)
    monkeypatch.setattr(enhanced, "_CHIP", [True])
    assert systems.has("enhanced_broadcasting")
    monkeypatch.setattr(enhanced, "_CHIP", [False])
    assert not systems.has("enhanced_broadcasting")


def test_twitch_is_told_about_the_apple_chip(monkeypatch):
    from sprigcast.app import lowend

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "mac_ver", lambda: ("15.4.1", ("", "", ""), "arm64"))
    monkeypatch.setattr(enhanced, "_CHIP", [True])
    monkeypatch.setattr(lowend, "cpu_name", lambda: "Apple M2 Pro")
    caps = enhanced.capabilities()
    assert caps["system"]["name"] == "macOS" and caps["system"]["release"] == "Sequoia" and caps["system"]["arm"]
    assert caps["gpu"] == [{"model": "Apple M2 Pro", "vendor_id": 0x106B, "device_id": 0}]
    assert caps["cpu"]["name"] == "Apple M2 Pro" and "speed" not in caps["cpu"]


def test_an_intel_mac_tried_by_hand_names_its_graphics(monkeypatch):
    from sprigcast.app import lowend

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(enhanced, "_CHIP", [False])
    monkeypatch.setattr(lowend, "cpu_name", lambda: "Intel(R) Core(TM) i7-8850H CPU @ 2.60GHz")
    monkeypatch.setattr(lowend, "gpu_names_shown", lambda: ["Intel UHD Graphics 630", "AMD Radeon Pro 555X"])
    caps = enhanced.capabilities()
    assert [g["vendor_id"] for g in caps["gpu"]] == [0x8086, 0x1002] and not caps["system"]["arm"]


def test_apples_encoder_ids_use_videotoolbox(monkeypatch):
    monkeypatch.setattr(enhanced, "engine_sends", lambda: False)
    assert enhanced._encoder("com.apple.videotoolbox.videoencoder.ave.avc", "h264_videotoolbox") == "h264_videotoolbox"
    assert enhanced._encoder("com.apple.videotoolbox.videoencoder.ave.hevc", "libx264") == "h264_videotoolbox"
    options = enhanced.encoder_options("h264_videotoolbox", {"profile": "high"}, 6000)
    assert options  # SprigCast's own VideoToolbox CBR options
