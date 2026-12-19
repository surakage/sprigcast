import sys

from sprigcast.app import gpu_usage


def test_task_manager_style_gpu_percent():
    samples = [
        ("pid_10_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 30.0),
        ("pid_20_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 25.0),  # same engine, another app: adds up
        ("pid_10_luid_0x0_0x1_phys_0_eng_5_engtype_VideoEncode", 40.0),
        ("pid_30_luid_0x0_0x2_phys_0_eng_0_engtype_3D", 5.0),  # another card
    ]
    assert gpu_usage.busiest_engine(samples) == 55.0
    assert gpu_usage.busiest_engine([]) == 0.0
    assert gpu_usage.busiest_engine([("pid_1_luid_a_eng_0", 80.0), ("pid_2_luid_a_eng_0", 70.0)]) == 100.0


def test_without_windows_counters_the_old_readers_are_used(monkeypatch):
    from sprigcast.app import doctor

    if sys.platform != "win32":
        monkeypatch.setattr(gpu_usage, "_counter", None)
        assert gpu_usage.windows_gpu_load() is None and gpu_usage._counter is False
    monkeypatch.setattr(gpu_usage, "windows_gpu_load", lambda: None)
    monkeypatch.setattr(doctor, "_nvml_load", lambda: 42.0)
    assert doctor.gpu_load() == 42.0
    monkeypatch.setattr(gpu_usage, "windows_gpu_load", lambda: 7.0)
    assert doctor.gpu_load() == 7.0


def test_the_video_encoder_load_counts_only_encode_engines():
    from sprigcast.app.gpu_usage import busiest_engine

    samples = [("pid_1_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 60.0),
               ("pid_1_luid_0x0_0x1_phys_0_eng_5_engtype_VideoEncode", 12.0),
               ("pid_2_luid_0x0_0x1_phys_0_eng_5_engtype_VideoEncode", 18.0)]
    assert busiest_engine(samples) == 60.0
    assert busiest_engine(samples, "VideoEncode") == 30.0
    assert busiest_engine(samples[:1], "VideoEncode") == 0.0


def test_load_by_card_tells_the_engines_card_from_the_screens_chip():
    """CRGPlays, 2026-11-27: "graphics card 100%" on a hybrid laptop, and nothing said which chip."""
    from sprigcast.app import gpu_usage

    nvidia, intel = gpu_usage.card_key((0xD1A2, 0)), gpu_usage.card_key((0x5E0F, 0))
    samples = [
        (f"pid_10_luid_{nvidia}_phys_0_eng_0_engtype_3D", 30.0),
        (f"pid_10_luid_{nvidia}_phys_0_eng_2_engtype_Copy", 12.0),
        (f"pid_20_luid_{intel}_phys_0_eng_0_engtype_3D", 64.0),
        (f"pid_10_luid_{intel}_phys_0_eng_0_engtype_3D", 40.0),
    ]
    cards = gpu_usage.by_card(samples)
    assert cards[nvidia][:2] == (30.0, "3D") and cards[intel][:2] == (100.0, "3D")
    assert cards[intel][2] == [(20, 64.0), (10, 40.0)]
    names = {10: "SprigCast.exe", 20: "dwm.exe"}
    line = gpu_usage.describe_cards(cards, nvidia, names.get)
    assert line == "SprigCast's card 3D 30% (SprigCast.exe 30%); another card 3D 100% (dwm.exe 64%, SprigCast.exe 40%)"


def test_a_macs_gpu_reading_is_its_busiest_graphics_chip():
    """Garden Check showed "GPU, all apps –" on the Mac (build 41): the number comes from ioreg there."""
    from sprigcast.app.doctor import mac_gpu_load

    text = ('+-o IntelAccelerator  <class IntelAccelerator>\n'
            '    "PerformanceStatistics" = {"GPU Activity(%)"=7,"Device Utilization %"=12,"In use system memory"=1}\n'
            '+-o AMDRadeonX4000_AMDAccelDevice  <class AMDRadeonX4000>\n'
            '    "PerformanceStatistics" = {"Device Utilization %"=31,"Renderer Utilization %"=29}\n')
    assert mac_gpu_load(text) == 31.0
    from sprigcast.app import doctor

    # Maple's 2018 MacBook Pro (0.6 build 3): "graphics card at 100% ... by card: unknown". Each chip is named now.
    assert doctor.mac_cards == [("Intel", 12), ("AMD Radeon", 31)]
    assert mac_gpu_load("+-o nothing here") is None


def test_a_macs_flickering_gpu_activity_isnt_read_when_device_utilization_is_there():
    """Maple's 2018 MacBook Pro (0.6 build 5): the AMD 555X's "GPU Activity(%)" jumps 0-100 within seconds while
    "Device Utilization %" sits near 17. The app said 98% and cut the previews; it reads Device Utilization now."""
    from sprigcast.app.doctor import mac_gpu_load

    text = ('+-o AMDRadeonX4000_AMDAccelDevice  <class AMDRadeonX4000>\n'
            '    "PerformanceStatistics" = {"GPU Activity(%)"=100,"Device Utilization %"=17}\n'
            '+-o IntelAccelerator  <class IntelAccelerator>\n'
            '    "PerformanceStatistics" = {"GPU Activity(%)"=4}\n')
    assert mac_gpu_load(text) == 17.0
    from sprigcast.app import doctor

    assert doctor.mac_cards == [("AMD Radeon", 17), ("Intel", 4)]


def test_a_mac_chip_with_two_accelerators_is_named_once():
    """Maple, build 9: "by card: AMDRadeonX4000_AMDBaffinGraphics 81%, AMDRadeonX4000_AMDBaffinGraphics 100%,
    Intel 0%"."""
    from sprigcast.app import doctor

    text = ('+-o AMDRadeonX4000_AMDBaffinGraphicsAccelerator  <class AMDRadeonX4000>\n'
            '    "PerformanceStatistics" = {"Device Utilization %"=81}\n'
            '+-o AMDRadeonX4000_AMDBaffinGraphicsAccelerator  <class AMDRadeonX4000>\n'
            '    "PerformanceStatistics" = {"Device Utilization %"=100}\n'
            '+-o IntelAccelerator  <class IntelAccelerator>\n'
            '    "PerformanceStatistics" = {"Device Utilization %"=0}\n')
    doctor.mac_gpu_load(text)
    assert doctor.mac_cards == [("AMD Radeon", 100), ("Intel", 0)]


def test_linux_amd_graphics_say_how_busy_they_are(tmp_path):
    from sprigcast.app.doctor import linux_gpu_load

    assert linux_gpu_load(tmp_path) is None
    f = tmp_path / "card1" / "device" / "gpu_busy_percent"
    f.parent.mkdir(parents=True)
    f.write_text("42\n")
    assert linux_gpu_load(tmp_path) == 42.0


def test_a_macs_graphics_load_is_read_by_the_engine_without_starting_ioreg(monkeypatch):
    """Maple, build 18: every late frame came right after doctor.py forked ioreg. The engine library reads the same
    IOKit figures in the process (sc_mac_gpu_cards, in ioreg's shape); ioreg only without it or when switched back."""
    import ctypes
    import subprocess
    import sys
    from types import SimpleNamespace

    from sprigcast import sprigcore
    from sprigcast.app import doctor

    text = (b'+-o AMDRadeonX4000_AMDBaffinGraphicsAccelerator\n  "Device Utilization %" = 17\n'
            b'  "GPU Activity(%)" = 100\n+-o IntelAccelerator\n  "Device Utilization %" = 3\n')

    def cards(buf, size):
        ctypes.memmove(buf, text, len(text) + 1)
        return 2

    started = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sprigcore, "_media_lib", lambda: SimpleNamespace(sc_mac_gpu_cards=cards))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: started.append(a) or SimpleNamespace(stdout=""))
    assert doctor.mac_gpu_load() == 17.0 and not started
    assert dict(doctor.mac_cards) == {"AMD Radeon": 17, "Intel": 3}
    monkeypatch.setenv("SPRIGCAST_GPU_LOAD_BY_IOREG", "1")
    assert doctor.mac_gpu_load() is None and len(started) == 1  # ioreg as before
    monkeypatch.delenv("SPRIGCAST_GPU_LOAD_BY_IOREG")
    monkeypatch.setattr(sprigcore, "_media_lib", lambda: SimpleNamespace())  # an older library: ioreg
    doctor.mac_gpu_load()
    assert len(started) == 2
