"""One click to clean up a microphone: a Noise Gate, Noise Suppression (RNNoise) and a Limiter, each added only if
the microphone has none of its kind. Offered when a mic peaks just under 0 dB minute after minute or lets the room
through (Zoosie, build 15: the mic peaked at -1 dB with no filter, and viewers heard the door and the cars outside).
"""

from __future__ import annotations

from sprigcast.core.scene import Filter, SceneCollection, new_filter_id

LIMIT_DB = -3.0  # the Limiter's ceiling: room left so a shout never distorts


def clean_up_mic(collection: SceneCollection, source_id: str) -> list[str]:
    """Adds what's missing to the sound's filters (gate first, suppression next, limiter last, around what's there)
    and returns the names added (none: it had all three)."""
    from sprigcast.core.filters import filter_kind

    source = collection.source(source_id)
    have = {f.kind for f in source.filters}
    taken = {f.id for s in collection.sources for f in s.filters}
    added: list[str] = []

    def make(kind: str, name: str, settings: dict) -> Filter:
        info = filter_kind(kind)
        flt = Filter(id=new_filter_id(taken), kind=kind, name=name,
                     settings={**(dict(info.defaults) if info else {}), **settings})
        taken.add(flt.id)
        added.append(name)
        return flt

    first = []
    if "noise_gate" not in have:
        first.append(make("noise_gate", "Noise Gate", {}))
    if "noise_suppression" not in have:
        first.append(make("noise_suppression", "Noise Suppression", {"method": "rnnoise"}))
    last = [] if "limiter" in have else [make("limiter", "Limiter", {"threshold_db": LIMIT_DB})]
    if added:
        source.filters = [*first, *source.filters, *last]
    return added
