"""(Maple, Mac build 21) Keyboard Shortcuts on a Mac shows ⌘ and ⌥, not Ctrl and Alt."""


def test_mac_keys_use_mac_marks(monkeypatch):
    from PySide6.QtWidgets import QApplication, QLabel

    QApplication.instance() or QApplication([])
    from sprigcast.app import shortcuts_window as sw

    assert sw.mac_bits(["Ctrl", "Alt", "C"]) == ["⌘", "⌥", "C"]
    assert sw.mac_bits(["⇧⌘V"]) == ["⇧", "⌘", "V"]  # a menu's native text, one cap per key
    assert sw.mac_bits(["Ctrl", "wheel"]) == ["⌘", "scroll"]
    monkeypatch.setattr(sw, "on_mac", lambda: True)
    held = sw._keys("Ctrl+Alt+V")
    caps = [label.text() for label in held.findChildren(QLabel)]
    assert "Ctrl" not in caps and "Alt" not in caps and "⌘" in caps and "⌥" in caps
    monkeypatch.setattr(sw, "on_mac", lambda: False)
    held = sw._keys("Ctrl+Alt+V")
    caps = [label.text() for label in held.findChildren(QLabel)]
    assert "Ctrl" in caps and "Alt" in caps  # Windows and Linux keep their names
