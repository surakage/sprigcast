"""Bloom Rotator: switches between blooms on a timer."""
import seed

seed.blooms("blooms", "Blooms")
seed.number("every", "Every", 30, low=2, high=3600, unit="seconds")
seed.toggle("only_live", "Only while live", True)

live = bool(seed.do("stream.status").get("on"))
at = 0


@seed.on("stream.changed")
def stream_changed(data):
    global live
    live = bool(data.get("on"))


@seed.every("every")
def turn():
    global at
    names = seed.get("blooms")
    if len(names) < 2 or (seed.get("only_live") and not live):
        return
    at = (at + 1) % len(names)
    seed.do("bloom.show", bloom=names[at])
    seed.note("Switched to", names[at])
