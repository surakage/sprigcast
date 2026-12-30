"""The sound mix written out in numpy, to check the engine's against (test_native_mixer_parity.py): the same sums as
native/core/src/mixer.cpp, block by block. It was SprigCast's own mixer until the engine's took over."""

from __future__ import annotations

import math

import numpy as np

from sprigcast.audio import listen
from sprigcast.audio.mixer import (
    BLOCK,
    BLOOM_FADE_S,
    FLOOR_DB,
    Ducking,
    is_duck_kept,
    is_mono,
    is_monitored,
    is_voice,
    levels,
    monitor_gain,
    source_gain,
    source_tracks,
)
from sprigcast.core.filters import SOUND_LEVELS
from sprigcast.sources.audio import SAMPLE_RATE

MAX_DELAY_MS = 2000


def mix(blocks: list[tuple[np.ndarray, float]]) -> np.ndarray:
    """Sum (block, gain) pairs and clip to [-1, 1]."""
    out = np.zeros((BLOCK, 2), dtype=np.float32)
    for block, gain in blocks:
        if gain:
            out += block * gain
    np.clip(out, -1.0, 1.0, out=out)
    return out


def shape(block: np.ndarray, settings: dict, pending: dict, key: str) -> np.ndarray:
    """Per-source mono, left/right balance and delay (sync offset), after the filters.

    settings: "mono" (bool), "balance" (-1 left .. 0 centre .. 1 right), "delay_ms" (0..2000).
    pending[key] holds the delayed samples between blocks."""
    if is_mono(settings):
        both = block.mean(axis=1, keepdims=True)
        block = np.repeat(both, 2, axis=1)
    balance = max(-1.0, min(1.0, float(settings.get("balance", 0.0) or 0.0)))
    if balance:
        block = block * np.array([min(1.0, 1.0 - balance), min(1.0, 1.0 + balance)], dtype=np.float32)
    delay = int(max(0, min(MAX_DELAY_MS, int(settings.get("delay_ms", 0) or 0))) * SAMPLE_RATE / 1000)
    if delay:
        held = pending.get(key)
        if held is None or len(held) != delay:
            held = np.zeros((delay, 2), dtype=np.float32)  # a new delay starts with silence
        joined = np.concatenate([held, block.astype(np.float32, copy=False)])
        block, pending[key] = joined[: len(block)], joined[len(block):]
    else:
        pending.pop(key, None)
    return block


class PlainMixer:
    def __init__(self):
        self.ducking = Ducking()
        self.duck_gain = 1.0  # current gain on non-voice sources, 1.0 = not ducked
        self._hold_left = 0.0
        self._monitor_taps, self._taps, self._sources = [], [], []
        self._delays: dict[str, np.ndarray] = {}
        self.clean_out: frozenset[str] = frozenset()
        self.bloom_out: frozenset[str] = frozenset()
        self.followed: frozenset[str] = frozenset()  # sounds some Ducking filter follows
        self._bloom_gates: dict[str, float] = {}  # source id -> gain now, while fading or quiet

    def set_sources(self, sources) -> None:
        self._sources = list(sources)

    def add_tap(self, callback, tracks=("stream",)) -> None:
        self._taps.append((callback, tuple(tracks)))

    def add_monitor_tap(self, callback) -> None:
        self._monitor_taps.append(callback)

    def set_ducking(self, ducking: Ducking) -> None:
        self.ducking = ducking

    def _bloom_gate(self, source_id: str) -> np.ndarray | float:
        """This block's gain for a sound per bloom: 1.0 normally, 0.0 while quiet, a ramp while fading."""
        target = 0.0 if source_id in self.bloom_out else 1.0
        start = self._bloom_gates.get(source_id, 1.0)
        if start == target:
            if target == 1.0:
                self._bloom_gates.pop(source_id, None)
            return target
        step = BLOCK / SAMPLE_RATE / BLOOM_FADE_S
        end = min(target, start + step) if target > start else max(target, start - step)
        self._bloom_gates[source_id] = end
        return np.linspace(start, end, BLOCK, dtype=np.float32)[:, None]

    def _duck_ramp(self, voice_db: float) -> np.ndarray | float:
        """Per-sample gain for non-voice sources this block: a glide from the last gain toward the target."""
        d = self.ducking
        block_s = BLOCK / SAMPLE_RATE
        if d.enabled and voice_db > d.threshold_db:
            self._hold_left = d.hold_ms / 1000
        else:
            self._hold_left = max(0.0, self._hold_left - block_s)
        talking = d.enabled and self._hold_left > 0
        target = 10 ** (d.amount_db / 20) if talking else 1.0
        start = self.duck_gain
        if abs(target - start) < 1e-4:
            self.duck_gain = target
            return target
        tau = (d.attack_ms if target < start else d.release_ms) / 1000
        end = start + (target - start) * (1 - math.exp(-block_s / max(tau, 1e-3)))
        self.duck_gain = end
        return np.linspace(start, end, BLOCK, dtype=np.float32)[:, None]

    def tick(self) -> np.ndarray:
        """Mix one block and hand it out."""
        sources, taps, monitor_taps = self._sources, self._taps, self._monitor_taps
        processed = []
        heard = listen.LISTENERS  # plugins hearing a sound (the audio visualizer); usually empty
        voice_db = FLOOR_DB
        for source in sources:
            block = source.read_block(BLOCK)
            chain = getattr(source, "audio_chain", None)
            if chain is not None:
                block = chain.process(block)
            settings = getattr(source, "settings", {}) or {}
            if is_mono(settings) or settings.get("balance") or settings.get("delay_ms") \
                    or source.id in self._delays:
                block = shape(block, settings, self._delays, source.id)
            gate = self._bloom_gate(source.id) if (self.bloom_out or self._bloom_gates) else 1.0
            if isinstance(gate, np.ndarray) or gate != 1.0:
                block = block * gate
            gain = source_gain(source)
            if source.id in self.followed:
                SOUND_LEVELS[source.id] = float(np.max(np.abs(block))) * gain if gain and len(block) else 0.0
            if heard and source.id in heard:
                listen.hand(heard[source.id], block * np.float32(gain) if gain != 1.0 else block)
            voice = is_voice(source)
            if voice and gain:
                voice_db = max(voice_db, levels(block, gain)[1])
            processed.append((source, block, gain, voice or is_duck_kept(source)))
        duck = self._duck_ramp(voice_db)
        wanted = {"stream"}.union(*(tracks for _, tracks in taps))
        blocks: dict[str, list] = {track: [] for track in wanted}
        monitored = []
        for source, block, gain, unducked in processed:  # a voice, or a sound Ducking leaves alone
            if not unducked and not (isinstance(duck, float) and duck == 1.0):
                block = block * duck
            tracks = source_tracks(source)
            for track in tracks:
                if track in blocks:
                    blocks[track].append((block, gain))
            if "clean" in blocks and "recording" in tracks and source.id not in self.clean_out:
                blocks["clean"].append((block, gain))
            if monitor_taps and gain and is_monitored(source):
                in_ears = gain * monitor_gain(source)  # App Split: its own headphone volume
                if in_ears:
                    monitored.append((block, in_ears))
        mixes, done = {}, {}
        for track, parts in blocks.items():  # tracks with the same sources share one mix
            key = tuple(id(b) for b, _ in parts)
            if key not in done:
                done[key] = mix(parts)
            mixes[track] = done[key]
        mixed = mixes["stream"]
        if heard and listen.MIX in heard:
            listen.hand(heard[listen.MIX], mixed)
        for tap, tracks in taps:
            tap(mixes[tracks[0]] if len(tracks) == 1 else tuple(mixes[t] for t in tracks))
        if monitor_taps:
            monitor_mix = mix(monitored)
            for tap in monitor_taps:
                tap(monitor_mix)
        return mixed
