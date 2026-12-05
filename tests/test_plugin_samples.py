"""(user 2026-12-05) "a preview feature to see the plugin while editing and also be able to see it in the canvas so
you can move it around": a plugin's form shows its picture, and in Build a plugin with nothing to show right now
shows its sample where it sits, never on the stream."""

import os

import pytest

pytestmark = pytest.mark.usefixtures("store_imports_undone")  # imports store plugins straight

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_an_empty_picture_says_idle():
    from sprigcast.core import painted

    frame = painted.clear_frame(8, 4)
    assert type(frame) is painted.Clear and frame.shape == (4, 8, 4) and not frame.any()


def test_card_plugins_have_samples(app):
    import sprigcast.store.ad_break  # noqa: F401
    import sprigcast.store.break_guard  # noqa: F401
    import sprigcast.store.hydration  # noqa: F401
    import sprigcast.store.live_count  # noqa: F401
    import sprigcast.store.pinned  # noqa: F401
    import sprigcast.store.playing_now  # noqa: F401
    import sprigcast.store.clip_player  # noqa: F401
    from sprigcast.app.main_window import sample_image
    from sprigcast.app.source_preview import has_sample, wants_preview
    from sprigcast.core.source import source_class

    for kind in ("break_guard", "ad_break", "hydration", "live_count", "pinned", "playing_now", "clip_title"):
        cls = source_class(kind)
        assert has_sample(cls) and wants_preview(cls), kind
        image = sample_image(kind, dict(cls.defaults))
        assert image is not None and image.width() > 100 and image.height() > 100, kind
    assert not has_sample(source_class("text"))


def test_the_form_shows_the_sample_with_no_engine(app):
    import sprigcast.store.break_guard  # noqa: F401
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import source_class

    cls = source_class("break_guard")
    grab = SampleGrab(cls)
    dialog = SettingsDialog("New Break & End Guard", cls.defaults, dict(cls.defaults), cls=cls, grab=grab)
    assert dialog.preview is not None
    grab.show({**cls.defaults, "text": "Back soon"})
    got = []
    grab("x", got.append, False, 480)
    assert got and got[0] is not None and got[0].shape[2] == 4 and got[0][..., 3].max() == 255
    first = got[0]
    grab("x", got.append, False, 480)  # same choices: not painted again
    assert got[1] is first
    grab.stop()


def test_build_draws_the_sample_where_an_idle_plugin_sits(app):
    from PySide6.QtGui import QColor, QImage

    from sprigcast.app.preview import Preview
    from sprigcast.core.scene import Scene, SceneItem

    view = Preview("horizontal", "Bloom", (1920, 1080))
    view.editable = True
    view.resize(640, 400)
    canvas = QImage(1920, 1080, QImage.Format.Format_RGBA8888_Premultiplied)
    canvas.fill(QColor(0, 0, 0, 0))
    view._image = canvas
    view.scene = Scene(id="s", name="Bloom", canvas="horizontal", items=[SceneItem(source="guard-1", x=100, y=100)])
    view.sizes = {"guard-1": (600, 220)}
    sample = QImage(600, 220, QImage.Format.Format_RGBA8888_Premultiplied)
    sample.fill(QColor(255, 0, 0, 255))
    view.statuses = {"guard-1": "idle"}
    view.samples = {"guard-1": (sample, "Break & End Guard")}
    shot = view.grab().toImage()
    reds = sum(1 for x in range(0, shot.width(), 4) for y in range(0, shot.height(), 4)
               if QColor(shot.pixel(x, y)).red() > 150 and QColor(shot.pixel(x, y)).green() < 90)
    assert reds > 20
    view.statuses = {"guard-1": "ok"}  # it shows something now: no sample over it
    shot = view.grab().toImage()
    assert not any(QColor(shot.pixel(x, y)).red() > 150 and QColor(shot.pixel(x, y)).green() < 90
                   for x in range(0, shot.width(), 4) for y in range(0, shot.height(), 4))
