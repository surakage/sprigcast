"""SprigCastCaptions (native/captions) for real: a recording of speech in, the right words out, quickly and lightly.

Runs where the helper and the speech model are built and fetched (.github/workflows/captions.yml sets
SPRIGCAST_CAPTIONS_HELPER, SPRIGCAST_CAPTIONS_MODEL, SPRIGCAST_CAPTIONS_MODEL_MULTI and SPRIGCAST_CAPTIONS_SAMPLE)."""

import os
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest

HELPER = os.environ.get("SPRIGCAST_CAPTIONS_HELPER", "")
MODEL = os.environ.get("SPRIGCAST_CAPTIONS_MODEL", "")
MULTI = os.environ.get("SPRIGCAST_CAPTIONS_MODEL_MULTI", "")
BASE = os.environ.get("SPRIGCAST_CAPTIONS_MODEL_BASE", "")  # Sharper (base.en): the choice for stronger PCs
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


@pytest.mark.parametrize("model", ["en", "multi", "base-en"])
def test_speech_becomes_the_right_words(model):
    path = {"en": MODEL, "multi": MULTI, "base-en": BASE}[model]
    if not path:
        pytest.skip(f"no {model} model here")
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
        assert "not what your country can do for you" in said  # (base hears "asked not")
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
    """Used memory (RSS) and, on Windows, memory set aside (private bytes: build 47 showed 647 MB with ~100 MB
    used), with flash attention (the default) and without, for the same line."""
    psutil = pytest.importorskip("psutil")
    cap = helper_module()
    seen = {}
    for flash in (True, False):
        helper = cap.Helper(Path(HELPER), Path(MODEL), "en", flash=flash)
        try:
            text, ms, _ = helper.transcribe(speech())
            info = psutil.Process(helper.proc.pid).memory_info()
            private = getattr(info, "private", 0) or getattr(info, "vms", 0)
            seen[flash] = (info.rss / 1e6, private / 1e6, ms, words(text))
        finally:
            helper.close()
    for flash, (rss, private, ms, said) in seen.items():
        print(f"\nflash {flash}: used {rss:.0f} MB, set aside {private:.0f} MB, line in {ms} ms")
    rss, private, ms, said = seen[True]
    assert "ask not what your country can do for you" in said  # flash attention hears the same words
    assert rss < 200  # the old captions helper took 210 MB
    if sys.platform == "win32":
        assert private <= seen[False][1]


def test_a_wrong_model_file_says_so(tmp_path):
    cap = helper_module()
    bad = tmp_path / "not a model.bin"
    bad.write_bytes(b"nope" * 100)
    with pytest.raises(cap.HelperGone):
        cap.Helper(Path(HELPER), bad, "en")


def test_words_to_know_dont_change_what_was_said():
    """Words To Know go to the model as a prompt (--prompt): the speech still comes out right, and quiet stays quiet
    or is only the names said back (which live captions drops)."""
    cap = helper_module()
    helper = cap.Helper(Path(HELPER), Path(MODEL), "en", words=["SprigCast", "SlothBloom"])
    try:
        text, _, _ = helper.transcribe(speech())
        assert "ask not what your country can do for you" in words(text)
        quiet, _, no_speech = helper.transcribe(np.zeros(16_000 * 2, np.float32))
        print(f"\n  with words: {text.strip()!r}; quiet {quiet!r} no-speech {no_speech:.2f}")
        # What live captions would show for it: nothing (a known filler like "you", or only the names said back).
        shown = cap.clean(quiet)
        assert not words(shown) or no_speech > cap.NO_SPEECH or cap.only_the_prompt(shown, ["SprigCast", "SlothBloom"])
    finally:
        helper.close()
