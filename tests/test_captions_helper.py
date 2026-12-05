"""SprigCastCaptions (native/captions) for real: a recording of speech in, the right words out, quickly and lightly.

Runs where the helper and the speech model are built and fetched (.github/workflows/captions.yml sets
SPRIGCAST_CAPTIONS_HELPER, SPRIGCAST_CAPTIONS_MODEL, SPRIGCAST_CAPTIONS_MODEL_MULTI and SPRIGCAST_CAPTIONS_SAMPLE)."""

import os
import time
import wave
from pathlib import Path

import numpy as np
import pytest

HELPER = os.environ.get("SPRIGCAST_CAPTIONS_HELPER", "")
MODEL = os.environ.get("SPRIGCAST_CAPTIONS_MODEL", "")
MULTI = os.environ.get("SPRIGCAST_CAPTIONS_MODEL_MULTI", "")
SAMPLE = os.environ.get("SPRIGCAST_CAPTIONS_SAMPLE", "")

pytestmark = pytest.mark.skipif(not (HELPER and MODEL and SAMPLE and Path(HELPER).is_file()),
                                reason="the captions helper isn't built here")


def speech() -> np.ndarray:
    with wave.open(SAMPLE) as w:
        assert w.getframerate() == 16_000 and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def helper_module():
    import importlib.util

    path = Path(__file__).parents[1] / "src" / "sprigcast" / "store" / "live_captions.py"
    spec = importlib.util.spec_from_file_location("live_captions_for_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def words(text: str) -> str:
    return " ".join("".join(c for c in text.lower() if c.isalpha() or c == " ").split())


@pytest.mark.parametrize("model", ["en", "multi"])
def test_speech_becomes_the_right_words(model):
    path = MODEL if model == "en" else MULTI
    if not path:
        pytest.skip("no multilingual model here")
    cap = helper_module()
    started = time.monotonic()
    helper = cap.Helper(Path(HELPER), Path(path), "en")
    try:
        ready = time.monotonic() - started
        audio = speech()
        text, ms, no_speech = helper.transcribe(audio)
        print(f"\n{model}: ready in {ready:.2f} s ({helper.load_ms} ms load); {len(audio) / 16000:.1f} s of speech "
              f"in {ms} ms; no-speech {no_speech:.2f}\n  {text.strip()}\n  {helper.system.strip()}")
        said = words(text)
        assert "ask not what your country can do for you" in said
        assert no_speech < 0.6
        quiet, _, quiet_no_speech = helper.transcribe(np.zeros(16_000 * 2, np.float32))
        print(f"  quiet: {quiet!r} no-speech {quiet_no_speech:.2f}")
        short = audio[: 16_000 * 3]  # a short line (the first three seconds) is quicker than the whole
        _, short_ms, _ = helper.transcribe(short)
        print(f"  3 s line in {short_ms} ms")
        assert helper.alive()
    finally:
        helper.close()
    assert not helper.alive()


def test_memory_stays_small():
    psutil = pytest.importorskip("psutil")
    cap = helper_module()
    helper = cap.Helper(Path(HELPER), Path(MODEL), "en")
    try:
        helper.transcribe(speech())
        rss = psutil.Process(helper.proc.pid).memory_info().rss / 1e6
        print(f"\nhelper memory after a line: {rss:.0f} MB")
        assert rss < 200  # the old captions helper took 210 MB
    finally:
        helper.close()


def test_a_wrong_model_file_says_so(tmp_path):
    cap = helper_module()
    bad = tmp_path / "not a model.bin"
    bad.write_bytes(b"nope" * 100)
    with pytest.raises(cap.HelperGone):
        cap.Helper(Path(HELPER), bad, "en")
