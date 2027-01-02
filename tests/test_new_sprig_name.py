"""(Dew G26, build 18 on the user's PC) a name typed in a new Picture sprig's pop-up wasn't kept: "Background" and
"Sloth" stayed "Image" and "Image 2" in the list. The pop-up named the picture inside; the list shows its sprig."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_add_menu import _window  # noqa: E402


@pytest.mark.parametrize("kind,label,fill", [
    ("image", "Picture", lambda d: _line(d, "Pick an image").setText("/tmp/sloth.png")),
    ("text", "Text", None),
    ("browser", "Web Page", None),
])
@pytest.mark.parametrize("how", ["save", "enter"])
def test_a_name_typed_in_a_new_sprigs_pop_up_is_kept(tmp_path, monkeypatch, kind, label, fill, how):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    import sprigcast.app.main_window as mw

    col, w = _window(tmp_path, monkeypatch)
    try:
        seen = []

        def answer(dialog, *a, **k):
            shell = getattr(dialog, "leaf_shell", None)
            seen.append(shell is not None and shell.name_box is not None)
            if fill is not None:
                fill(dialog)
            shell.name_box.setText("Background")
            if how == "enter":
                dialog.show()
                QApplication.processEvents()
                shell.name_box.setFocus()
                QTest.keyClick(shell.name_box, Qt.Key.Key_Return)
                QApplication.processEvents()
                done = dialog.result() == 1
                dialog.hide()
                return done
            dialog.accept()
            return True

        monkeypatch.setattr(mw, "modal", answer)
        w.selected_scene_id = "a"
        w._refresh_all()
        w._add_new(kind, label)
        for _ in range(4):
            QApplication.processEvents()
        assert seen == [True]
        names = [s.name for s in col.scenes if s.kind == "part"]
        assert "Background" in names, names
        row = [w.source_list.item(r).text() for r in range(w.source_list.count())]
        assert any("Background" in t for t in row), row
    finally:
        w.close()


def _line(dialog, hint):
    from PySide6.QtWidgets import QLineEdit

    return next(e for e in dialog.findChildren(QLineEdit) if e.placeholderText() == hint)
