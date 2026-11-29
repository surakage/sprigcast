"""Bloom Rotator: switches between blooms on a timer."""
import seed

seed.blooms("blooms", "Blooms")
seed.number("every", "Every", 30, low=2, high=3600, unit="seconds")
seed.toggle("only_live", "Only while live", True)

live = bool(seed.do("stream.status").get("on"))
at = 0
waiting = ""  # what the card last said it waits for


def wait_note() -> bool:
    """Say on the card what it's waiting for, once, so it doesn't look broken (Dew's row 110). True when waiting."""
    global waiting
    if len(seed.get("blooms")) < 2:
        why = "Pick two or more blooms to switch between"
    elif seed.get("only_live") and not live:
        why = "Waiting until you go live"
    else:
        why = ""
    if why and why != waiting:
        seed.note(why)
    waiting = why
    return bool(why)


wait_note()


@seed.on("stream.changed")
def stream_changed(data):
    global live
    live = bool(data.get("on"))
    wait_note()


@seed.every("every")
def turn():
    global at
    names = seed.get("blooms")
    if wait_note():
        return
    at = (at + 1) % len(names)
    seed.do("bloom.show", bloom=names[at])
    seed.note("Switched to", names[at])
