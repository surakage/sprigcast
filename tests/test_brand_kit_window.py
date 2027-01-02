"""Tools › Brand Kit (0.7, Petal's bk-* mockups): My Brand, Seeds and Lights in one rail window."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def app(monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.core import style

    application = QApplication.instance() or QApplication([])
    QSettings().remove(style.BRAND_KEY)
    monkeypatch.setattr(style, "_brand", None)
    from sprigcast import key_lights

    monkeypatch.setattr(key_lights, "lights", lambda: [])
    monkeypatch.setattr(key_lights, "has_lights", lambda: False)
    yield application
    QSettings().remove(style.BRAND_KEY)


def _pump(app, seconds=0.5):
    import time

    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def _window(cards=0):
    from PySide6.QtWidgets import QWidget

    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    win = QWidget()
    win.collection = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id=f"s{i}", kind="text", name=f"Card {i}", settings={"card_color": "brand-1"})
                 for i in range(cards)])
    win.seeds = None  # safe mode
    win.refreshed = 0
    win._refresh_all = lambda: setattr(win, "refreshed", win.refreshed + 1)
    return win


def test_one_window_opens_on_the_asked_page_and_done_saves_the_kit(app):
    from sprigcast.app import brand_kit_window
    from sprigcast.core import style

    win = _window()
    w = brand_kit_window.open_brand_kit(win, "lights")
    assert w.current_page() == "lights"
    assert brand_kit_window.open_brand_kit(win, "brand") is w and w.current_page() == "brand"
    w._kit_card.name.setText("Sloth Village")
    w.done(0)
    app.processEvents()
    assert style.brand().get("name") == "Sloth Village" and win.refreshed == 1


def test_share_shows_on_my_brand_only(app):
    from sprigcast.app.brand_kit_window import BrandKitWindow

    w = BrandKitWindow(_window(), "brand")
    w.show()
    _pump(app)
    assert w.share_button.isVisible()
    w.open_page("seeds")
    _pump(app, 0.2)
    assert not w.share_button.isVisible()
    w.close()


def test_safe_mode_seeds_page_says_so_and_no_lights_shows_only_add_lights(app):
    from PySide6.QtWidgets import QLabel

    from sprigcast.app.brand_kit_window import BrandKitWindow

    w = BrandKitWindow(_window(), "seeds")
    w.show()
    _pump(app)
    assert any("safe mode" in label.text() for label in w.findChildren(QLabel) if label.isVisible())
    w.open_page("lights")
    _pump(app, 0.3)
    lights = w._lights
    assert lights.add_frame.isVisible()
    assert not any(f.isVisible() for f in (lights.lights_frame, lights.rules_frame, lights.viewers_frame))
    w.close()


def test_used_by_counts_the_cards_whose_style_uses_the_kit():
    from sprigcast.app.brand_kit_window import brand_users

    win = _window(cards=3)
    assert brand_users(win.collection, {"colors": {"moss": "#2f6b4f"}}) == 3
    assert brand_users(_window().collection, {"colors": {"moss": "#2f6b4f"}}) == 0


def test_colours_from_logo_is_off_until_there_is_a_logo(app, tmp_path):
    """(Dew, build 18, F8; Petal) the button stood bright with no logo."""
    from sprigcast.app.brand_kit_window import BrandKitWindow

    w = BrandKitWindow(_window(), "brand")
    w.show()
    _pump(app, 0.2)
    kit = w._kit_card
    assert not kit.from_logo.isEnabled()
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"")
    kit.pictures["logo"].set_path(str(logo))
    assert kit.from_logo.isEnabled()
    kit.pictures["logo"].set_path("")
    assert not kit.from_logo.isEnabled()
    w.close()
