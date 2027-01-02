"""Countdown: counts down into a Text sprig."""
import time

import seed

seed.leaf("leaf", "Text Sprig", kind="text")
seed.number("minutes", "Minutes", 5, low=1, high=600, unit="minutes")
seed.text("done", "When done", "Starting now")

ends = time.time() + 60 * seed.get("minutes")
shown = None


@seed.changed
def again():
    global ends
    ends = time.time() + 60 * seed.get("minutes")


@seed.every(0.5)
def tick():
    global shown
    if not seed.get("leaf"):
        return
    left = int(ends - time.time() + 0.99)
    words = f"{left // 60}:{left % 60:02d}" if left > 0 else seed.get("done")
    if words != shown:
        seed.do("source.set", source=seed.get("leaf"), settings={"text": words})
        if left <= 0:
            seed.note("Done")
        shown = words
