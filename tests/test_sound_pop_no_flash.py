"""(Dew, 0.6 test build 4) opening a sound's pop-up flashed an untitled window for a moment: the Source card's
Change button was shown before it had a parent. Only the pop-up itself may come up as a window."""
import pytest


@pytest.fixture
def qt():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_only_the_pop_up_is_a_window(qt):
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_pop import SoundPop

    shown: list[str] = []

    class Spy(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
                shown.append(type(obj).__name__)
            return False

    main = QWidget()
    spy = Spy()
    qt.installEventFilter(spy)
    try:
        sound = Sound(id="tts", name="Text to Speech", apps="Text to Speech")
        pop = SoundPop(sound, lambda *a: None, lambda *a: None, lambda *a: None, main, lambda *a: None,
                       on_blooms=lambda *a: None, plays_in=lambda: "Every Bloom")
        pop.close()
    finally:
        qt.removeEventFilter(spy)
    assert shown == []
