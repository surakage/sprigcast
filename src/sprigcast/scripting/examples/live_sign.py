"""Live Sign: changes a text when you go live and when you stop."""
import seed

seed.leaf("leaf", "Text Sprig", kind="text")
seed.text("live", "While live", "Live now")
seed.text("off", "While off air", "Back soon")


def show(on):
    if seed.get("leaf"):
        seed.do("source.set", source=seed.get("leaf"), settings={"text": seed.get("live" if on else "off")})
        seed.note("Live" if on else "Off air")


@seed.on("stream.changed")
def stream_changed(data):
    show(bool(data.get("on")))


show(bool(seed.do("stream.status").get("on")))
