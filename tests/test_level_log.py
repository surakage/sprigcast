from sprigcast.audio.native_mixer import LevelLog


def test_level_log_once_a_minute():
    log = LevelLog(now=0.0)
    assert log.feed({"mic-1": (-30.0, -40.0), "duck": (0.0, 0.0)}, now=10.0) is None
    log.feed({"mic-1": (-12.4, -30.0), "browser-2": (-60.0, -60.0)}, now=20.0)
    line = log.feed({"mic-1": (-50.0, -55.0)}, now=61.0)
    assert line == "sound levels, loudest in the last minute: mic-1 -12 dB, 1 silent"
    assert log.feed({"mic-1": (-50.0, -55.0)}, now=70.0) is None  # a new minute started


def test_level_log_names_a_stinger_by_its_file_only():
    log = LevelLog(now=0.0)
    log.feed({"stinger:C:\\Users\\someone\\Videos\\swoosh.webm": (-6.0, -9.0), "stinger:/home/a/b.webm": (-3.0, -5.0)},
             now=1.0)
    line = log.feed({}, now=61.0)
    assert line == "sound levels, loudest in the last minute: stinger:b.webm -3 dB, stinger:swoosh.webm -6 dB"
    assert "someone" not in line


def test_level_log_all_silent_says_nothing_and_silent_ones_are_one_count():
    log = LevelLog(now=0.0)
    log.feed({f"browser-{n}": (-60.0, -60.0) for n in range(70)}, now=1.0)
    assert log.feed({}, now=61.0) is None  # all silent: no line ("10 silent" 2,408 times; Dew 2026-12-12)
    log.feed({**{f"browser-{n}": (-60.0, -60.0) for n in range(70)}, "mic": (-12.0, -12.0)}, now=62.0)
    line = log.feed({}, now=122.0)
    assert line.endswith("70 silent") and "-12 dB" in line


def test_a_sound_over_0_db_is_said_and_not_every_minute(caplog):
    log = LevelLog(now=0.0)
    with caplog.at_level("WARNING"):
        for minute in range(1, 4):
            log.feed({"sound-1": (11.0, 0.0), "mic": (-12.0, -20.0)}, now=minute * 60.0 - 1)
            log.feed({}, now=minute * 60.0 + 1)
    said = [r.getMessage() for r in caplog.records]
    assert said == ["sound sound-1 peaked at +11 dB. Above 0 dB it distorts: lower it by about 14 dB"]


def test_an_open_input_that_gives_only_silence_is_said_once(caplog):
    log = LevelLog(now=0.0, inputs=lambda: {"sound-1": "Digital Audio Interface (fifine Audio Capture)", "mic": "Mic"})
    with caplog.at_level("WARNING"):
        for minute in range(1, 7):
            log.feed({"sound-1": (-60.0, -60.0), "mic": (-20.0, -30.0)}, now=minute * 60.0 - 1)
            log.feed({}, now=minute * 60.0 + 1)
    said = [r.getMessage() for r in caplog.records]
    assert len(said) == 1 and said[0].startswith(
        "sound sound-1: only silence from Digital Audio Interface (fifine Audio Capture) for 3 min")
    assert "console" in said[0]


def test_nvidia_broadcast_silence_is_said_as_normal(caplog):
    log = LevelLog(now=0.0, inputs=lambda: {"mic-1": "Microphone (NVIDIA Broadcast)"})
    with caplog.at_level("WARNING"):
        for minute in range(1, 5):
            log.feed({"mic-1": (-60.0, -60.0)}, now=minute * 60.0 - 1)
            log.feed({}, now=minute * 60.0 + 1)
    said = [r.getMessage() for r in caplog.records]
    assert len(said) == 1 and "hears no voice" in said[0]


def test_a_muted_input_is_not_an_open_input_giving_silence():
    """PC, 0.6 build 5: a muted mic's meter reads silence, and the log said "only silence ... though the device is
    open" twice. Muted sounds aren't checked."""
    import types

    from sprigcast.audio.native_mixer import NativeMixer

    def sound(key):
        return types.SimpleNamespace(capture=object(), capture_key=(key, False))

    muted = types.SimpleNamespace(id="mic-1", gain=0.0, settings={"muted": True})
    open_mic = types.SimpleNamespace(id="mic-2", gain=1.0, settings={})
    fake = types.SimpleNamespace(_sounds=[(muted, sound("Mic A")), (open_mic, sound("Mic B"))])
    assert NativeMixer._open_inputs(fake) == {"mic-2": "Mic B"}
