"""Garden check and Stream doctor give one answer about the mic (Dew's app sweep 2026-12-08, #25)."""

import time
from types import SimpleNamespace

from sprigcast.app import doctor, ready


def _mic(muted=False, card=False):
    settings = {"muted": muted}
    if card:
        settings["capture_of"] = "hd60"
    return SimpleNamespace(id="hd60-sound" if card else "mic", name="HD60" if card else "Mic", kind="audio_input",
                           settings=settings)


def test_a_mic_heard_a_minute_ago_isnt_called_silent_by_the_doctor():
    """Garden check said "Mic heard"; the doctor, listening while the streamer was quiet, said "heard nothing"."""
    now = time.monotonic()
    mic = _mic()
    assert ready.mic_state(mic, {"mic": now - 60}, now, {"mic": -90.0}) == ready.HEARD
    c = doctor.Checkup(collection=SimpleNamespace(sources=[mic]), has_key=lambda _k: True,
                       loudest={"mic": -90.0}, heard_at={"mic": now - 60}, now=now)
    assert not [f for f in doctor._audio(c) if "hasn't heard anything" in f.text]
    c.heard_at = {"mic": now - 600}
    assert [f for f in doctor._audio(c) if "hasn't heard anything" in f.text]


def test_quiet_muted_and_a_capture_cards_sound():
    now = time.monotonic()
    assert ready.mic_state(_mic(muted=True), {}, now) == ready.MUTED
    assert ready.mic_state(_mic(), {}, now, {"mic": -30.0}) == ready.HEARD  # heard while the doctor listened
    assert ready.mic_state(_mic(), {}, now) == ready.QUIET
    assert [s.id for s, _ in ready.mic_states([_mic(), _mic(card=True)], {}, now)] == ["mic"]
    heard = {}
    ready.note_levels(heard, {"mic": (-20.0, -40.0), "hiss": (-55.0, -70.0)}, now)
    assert heard == {"mic": now}
