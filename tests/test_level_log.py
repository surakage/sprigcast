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
    """A capture card while the console is off is silent after every bloom switch: one INFO line a run (Dew, build
    16: a WARNING 13 times in a day)."""
    log = LevelLog(now=0.0, inputs=lambda: {"sound-1": "Digital Audio Interface (fifine Audio Capture)", "mic": "Mic"})
    with caplog.at_level("INFO"):
        for minute in range(1, 7):
            log.feed({"sound-1": (-60.0, -60.0), "mic": (-20.0, -30.0)}, now=minute * 60.0 - 1)
            log.feed({"mic": (-70.0, -80.0)}, now=minute * 60.0 - 0.5)  # quiet between words
            log.feed({}, now=minute * 60.0 + 1)
        log.feed({"sound-1": (-20.0, -30.0)}, now=420.0)  # heard once (the console on), then silent again
        log.feed({}, now=421.0)
        for minute in range(8, 13):
            log.feed({"sound-1": (-60.0, -60.0)}, now=minute * 60.0 - 1)
            log.feed({}, now=minute * 60.0 + 1)
    said = [r for r in caplog.records if "only silence" in r.getMessage()]
    assert len(said) == 1 and said[0].getMessage().startswith(
        "sound sound-1: only silence from Digital Audio Interface (fifine Audio Capture) for 3 min")
    assert "console" in said[0].getMessage() and said[0].levelname == "INFO"


def test_nvidia_broadcast_silence_is_said_as_normal(caplog):
    log = LevelLog(now=0.0, inputs=lambda: {"mic-1": "Microphone (NVIDIA Broadcast)"})
    with caplog.at_level("INFO"):
        for minute in range(1, 5):
            log.feed({"mic-1": (-60.0, -60.0)}, now=minute * 60.0 - 1)
            log.feed({}, now=minute * 60.0 + 1)
    said = [r for r in caplog.records if "only silence" in r.getMessage()]
    assert len(said) == 1 and "hears no voice" in said[0].getMessage()
    assert said[0].levelname == "INFO"  # its usual silence is no warning (owner, build 19)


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


def test_a_microphone_peaking_just_under_0_db_minute_after_minute_is_said(caplog):
    """Zoosie (build 15): the mic peaked at -2 dB most of a stream, the master with it, and nothing said so."""
    from sprigcast.audio import notes

    notes.forget()
    log = LevelLog(now=0.0, inputs=lambda: {"sound-2": "Microphone (fifine Microphone)"})
    t = 0.0
    for peak in (-2.0, -2.5, -12.0):  # two hot minutes, then a quiet one: not yet
        log.feed({"sound-2": (peak, -20.0)}, now=t + 1)
        log.feed({"sound-2": (-70.0, -80.0)}, now=t + 2)
        t += 61
        log.feed({}, now=t)
    assert notes.take() == []
    for peak in (-2.0, -2.0, -2.0):
        log.feed({"sound-2": (peak, -20.0)}, now=t + 1)
        log.feed({"sound-2": (-70.0, -80.0)}, now=t + 2)
        t += 61
        log.feed({}, now=t)
    said = notes.take()
    assert len(said) == 1 and "very loud" in said[0][0] and "7 dB" in said[0][1] and said[0][2] == "sound-2"
    assert any("almost no room" in r.getMessage() for r in caplog.records)
    for _ in range(5):  # said again only after HOT_AGAIN_S
        log.feed({"sound-2": (-2.0, -20.0)}, now=t + 1)
        log.feed({"sound-2": (-70.0, -80.0)}, now=t + 2)
        t += 61
        log.feed({}, now=t)
    assert notes.take() == []
    notes.forget()


def test_a_microphone_that_lets_the_room_through_is_said_with_clean_up():
    """Zoosie (build 15): viewers heard the door and cars outside; the mic never got quiet between words."""
    from sprigcast.audio import notes

    notes.forget()
    log = LevelLog(now=0.0, inputs=lambda: {"mic": "Microphone (fifine Microphone)"})
    t = 0.0
    for _ in range(3):
        log.feed({"mic": (-20.0, -38.0)}, now=t + 1)
        log.feed({"mic": (-25.0, -41.0)}, now=t + 2)  # its quietest this minute: still loud
        t += 61
        log.feed({}, now=t)
    said = notes.take()
    assert len(said) == 1 and "picks up the room" in said[0][0] and said[0][2] == "mic"
    quiet = LevelLog(now=0.0, inputs=lambda: {"mic": "Mic"})
    for n in range(4):  # a gate closing between words: never said
        quiet.feed({"mic": (-20.0, -30.0)}, now=n * 61 + 1)
        quiet.feed({"mic": (-96.0, -96.0)}, now=n * 61 + 2)
        quiet.feed({}, now=(n + 1) * 61)
    assert notes.take() == []
    notes.forget()


def test_clean_up_adds_only_what_the_mic_lacks():
    from sprigcast.audio.mic_fix import clean_up_mic
    from sprigcast.core.scene import Canvas, Filter, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080)], sources=[
        SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"},
                     filters=[Filter(id="f1", kind="noise_suppression", name="Noise Suppression")])])
    assert clean_up_mic(col, "mic") == ["Noise Gate", "Limiter"]
    kinds = [f.kind for f in col.source("mic").filters]
    assert kinds == ["noise_gate", "noise_suppression", "limiter"]
    assert col.source("mic").filters[-1].settings["threshold_db"] == -3.0
    assert len({f.id for f in col.source("mic").filters}) == 3
    assert clean_up_mic(col, "mic") == []
