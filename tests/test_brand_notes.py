"""One look for every note and pop-up (user 2026-12-09), and a saved file's note shows it in its folder."""

import pytest


@pytest.fixture
def app():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_a_saved_file_note_shows_it_in_its_folder(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import notice
    from sprigcast.app.empty import SavedNote

    shown, opened = [], []
    monkeypatch.setattr(notice, "reveal", shown.append)
    monkeypatch.setattr(notice, "open_file", opened.append)
    file = tmp_path / "Live 2026-12-09 16-40-12.png"
    file.write_bytes(b"x")
    host = QWidget()
    host.resize(800, 400)
    note = SavedNote(host)
    note.say("Screenshot saved", file=file)
    assert note.title.text() == "Screenshot Saved" and note.detail.text() == file.name
    assert note.show_file.isVisibleTo(note) and note.open.text() == "Open"
    assert note.show_file.text() == notice.reveal_label()
    note.show_file.click()
    note.say("Recording saved", file=file)
    note.open.click()
    assert shown == [file] and opened == [file]
    note.say("Settings exported", tmp_path)
    assert not note.show_file.isVisibleTo(note) and note.open.text() == "Open Folder"
    assert note.x() >= 0 and note.x() + note.width() <= host.width()


def test_every_kind_has_its_disc(app):
    from sprigcast.app import notice
    from sprigcast.app.message import MessageCard

    for kind in ("info", "ask", "warn", "bad"):
        card = MessageCard("Couldn't go live", "Twitch refused the key.", kind=kind)
        assert not card.mark.isHidden() and (card.mark.text() == notice.GLYPHS[kind] or not card.mark.pixmap().isNull())
    plain = MessageCard("SprigCast", "Select a scene first.")
    assert plain.mark.isHidden()
