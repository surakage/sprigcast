"""A page's sound is owned by its page (Dew builds 12/13: the page helper crashed in Qt6WebChannel.dll while idle,
just after a garbage-heavy memory map walk on another thread)."""
import gc
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6  # noqa: E402
from PySide6.QtCore import QObject  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app.browser_audio import PageSound  # noqa: E402


def test_the_page_owns_its_sound_not_pythons_garbage_collector():
    app = QApplication.instance() or QApplication([])
    page = QObject()
    sound = PageSound(parent=page)
    alive = shiboken6.getCppPointer(sound)[0]
    del sound
    gc.collect()  # Python letting go (on any thread) doesn't delete it: the page does, on its own thread
    kept = page.findChildren(PageSound)
    assert len(kept) == 1 and shiboken6.getCppPointer(kept[0])[0] == alive
    shiboken6.delete(page)
    assert not shiboken6.isValid(kept[0])
    app.processEvents()
