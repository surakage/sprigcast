"""What SprigCast repeats all the time while live stays small (Mikedog151's E2-7110 at 90 to 100% CPU, report SC-TTFPXD:
about 100 short holds of the window in 82 minutes)."""

from sprigcast import sprigcore
from sprigcast.core import source as sources
from sprigcast.core.source import Source
from sprigcast.render.engine import Engine


def test_a_kind_without_a_picture_really_has_none():
    """The render thread never asks these: one that learns to draw has to drop no_picture."""
    import sprigcast.sources  # noqa: F401

    quiet = {kind: cls for kind in sources.known_kinds() if getattr(cls := sources.source_class(kind), "no_picture", False)}
    assert {"scene", "audio_input", "audio_output", "app_audio"} <= set(quiet)
    for kind, cls in quiet.items():
        assert cls.video_frame is Source.video_frame, kind
        assert not hasattr(cls, "engine_player") and not hasattr(cls, "engine_tick"), kind


def test_a_sound_is_left_out_of_the_frames_round():
    class Sound(Source):
        size, no_picture, asked = (0, 0), True, 0

        def video_frame(self):
            self.asked += 1

    class Card(Sound):
        no_picture = False

    from sprigcast.core.scene import Canvas, SceneCollection

    engine = Engine(SceneCollection(canvases=[Canvas(id="h", width=64, height=36)]))
    sound, card = Sound("a", {}), Card("b", {})
    engine._ask_sources({}, 1.0, {}, [("a", sound), ("b", card)])
    assert (sound.asked, card.asked) == (0, 1)
    assert sound.measured is False  # as a source that has no picture yet
    assert "a" not in engine._source_ms


def test_ids_are_the_same_every_time():
    assert sprigcore.key("cam") == sprigcore.key("cam") != sprigcore.key("cam2")
    assert sprigcore.key("cam") == int.from_bytes(__import__("hashlib").blake2b(b"cam", digest_size=8).digest(), "little")


def test_a_header_too_narrow_for_its_tightest_step_is_fitted_once():
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    takes = [1200]
    fitted = []
    window = SimpleNamespace(mode_bar=SimpleNamespace(sizeHint=lambda: SimpleNamespace(width=lambda: takes[0])),
                             _header_parts=[], _header_key=lambda: ("same",), _header_fitted=("same",),
                             _header_takes=1200, width=lambda: 900,
                             live_side=SimpleNamespace(set_header_bare=lambda on: fitted.append(on) or 1 / 0))
    MainWindow._fit_header(window)
    assert not fitted  # over its width, but nothing changed since the last fit
    takes[0] = 1230
    try:
        MainWindow._fit_header(window)
    except ZeroDivisionError:
        pass
    assert fitted  # wider words: fitted again
