import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app.palette import Command, CommandPalette, rank, score  # noqa: E402


@pytest.fixture
def app(tmp_path):
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTest")
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    QSettings().clear()
    return app


def _commands(log):
    return [Command(t, g, lambda t=t: log.append(t)) for t, g in [
        ("Go live", "Action"), ("Start recording", "Action"), ("Stream outputs", "Tools"),
        ("Just Chatting  (horizontal)", "Scene"), ("Game  (horizontal)", "Scene"), ("Scenes", "Dock"),
    ]]


def test_letters_in_order_and_word_starts_win():
    assert score("Go live", "gl") > score("Big pile", "gl")
    assert score("Go live", "lg") is None
    titles = [c.title for c in rank(_commands([]), "tool str")]
    assert titles[0] == "Stream outputs"  # matches "Tools Stream outputs"
    assert [c.title for c in rank(_commands([]), "gam")][0] == "Game  (horizontal)"


def test_empty_query_puts_recent_first():
    cmds = _commands([])
    assert [c.title for c in rank(cmds, "", recent=["Scene:Game  (horizontal)"])][:2] == [
        "Game  (horizontal)", "Go live"]


def test_typing_and_enter_runs_the_best_match_and_remembers_it(app):
    ran = []
    palette = CommandPalette(_commands(ran))
    palette.search.setText("just")
    assert palette.shown()[0].title.startswith("Just Chatting")
    palette._run(palette.list.currentItem())
    assert ran == ["Just Chatting  (horizontal)"]
    again = CommandPalette(_commands(ran))
    assert again.shown()[0].title.startswith("Just Chatting")  # recent first next time
    again.search.setText("zzzz")
    assert again.shown() == [None]  # just the "Nothing matches" row


def test_the_palette_opens_wholly_on_the_windows_screen(app):
    """PC 2026-11-25: centered on a window that ran off its screen's edge, it opened partly on the next monitor
    (x -1260) and Windows refused to draw it. It stays wholly on the window's screen."""
    from PySide6.QtWidgets import QWidget

    window = QWidget()
    window.resize(700, 400)
    window.move(-600, -200)  # mostly off the screen's left and top
    window.show()
    palette = CommandPalette([Command("Go live", "Action", lambda: None)], window)
    palette.show()
    room = palette.screen().availableGeometry()
    frame = palette.geometry()
    assert room.contains(frame.topLeft()) and frame.right() <= room.right() and frame.left() >= room.left()
    palette.close()
    window.move(room.left() + 20, room.top() + 20)  # a window well on screen: near its top, centered
    palette = CommandPalette([Command("Go live", "Action", lambda: None)], window)
    palette.show()
    top = window.mapToGlobal(window.rect().topLeft())
    assert palette.y() == top.y() + 70 or palette.geometry().bottom() <= room.bottom()
    palette.close()
    window.close()


def test_the_palette_opens_without_holding_the_window(app):
    """A window-modal pop-up made Windows spend the first click after it closed on the main window: the 🔍 button
    missed every other click (PC 2026-11-26)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget

    window = QWidget()
    window.show()
    palette = CommandPalette([Command("Go live", "Action", lambda: None)], window)
    palette.open()
    assert palette.isVisible() and palette.windowModality() == Qt.WindowModality.NonModal
    palette.close()
    window.close()


def _many(log):
    items = [(f"Record thing {i}", "Action") for i in range(10)]
    items += [("Recap  (horizontal)", "Scene"), ("Settings: Recording", "Settings")]
    return [Command(t, g, lambda t=t: log.append(t)) for t, g in items]


def test_results_come_in_groups_with_headings_that_are_skipped(app):
    palette = CommandPalette(_many([]))
    palette.search.setText("rec")
    from sprigcast.app.palette import HEADER_ROLE
    rows = [palette.list.item(i) for i in range(palette.list.count())]
    headings = [r.text() for r in rows if r.data(HEADER_ROLE)]
    assert len(headings) == 3  # Commands, Blooms and Sprigs, Settings
    assert not palette.list.currentItem().data(HEADER_ROLE)  # the pick starts on a real row
    assert None not in palette.shown()


def test_tab_jumps_to_the_next_group(app):
    palette = CommandPalette(_many([]))
    palette.search.setText("rec")
    first = palette.list.currentItem().text()
    palette.next_group()
    assert palette.list.currentItem().text() != first
    from sprigcast.app.palette import section_of
    sections = {section_of(c.group) for c in palette.shown()}
    assert len(sections) == 3


def test_small_screens_fold_long_groups_into_a_more_row(app):
    palette = CommandPalette(_many([]))
    palette.small = True
    palette._filter("rec")
    from sprigcast.app.palette import MORE_ROLE
    more = [palette.list.item(i) for i in range(palette.list.count()) if palette.list.item(i).data(MORE_ROLE)]
    assert more and "7" in more[0].text()  # 10 commands, 3 shown
    section = more[0].data(MORE_ROLE)
    palette._run(more[0])  # opens the whole group
    still = [palette.list.item(i).data(MORE_ROLE) for i in range(palette.list.count())]
    assert section not in still
    assert sum(1 for c in palette.shown() if c.title.startswith("Record thing")) == 10


def test_all_the_numbers_is_found_by_numbers_and_by_stats():
    """Dew 0.7-3: "numbers" said Nothing matches, though the card is called All the Numbers."""
    cmds = [Command("All the Numbers", "Panel", lambda: None, "Ctrl+Shift+S", also="stats"),
            Command("Stream details", "Action", lambda: None)]
    assert rank(cmds, "numbers")[0].title == "All the Numbers"
    assert rank(cmds, "stats")[0].title == "All the Numbers"
    assert [c.title for c in rank(cmds, "details")] == ["Stream details"]  # its hidden words don't pull it in
