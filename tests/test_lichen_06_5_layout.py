"""Lichen's 0.6 test build 5 layout rows (Ubuntu, 1280x800 and 1920x1080)."""
import pytest

from sprigcast.core.scene import SceneItem, SourceConfig


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(qapp, tmp_path, monkeypatch, name):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app import new_sprig

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    monkeypatch.setattr(new_sprig, "ask", lambda *a, **k: new_sprig.SprigChoice("Critter Catch", ["horizontal"]))
    col = load_collection(tmp_path / "scenes.json")
    return col, MainWindow(col, tmp_path / "scenes.json")


def test_sound_names_the_bloom_on_screen_after_a_canvas_switch(qapp, tmp_path, monkeypatch):
    """The Sound card said "Plays in Be right back (vertical)" while the horizontal one was showing."""
    col, w = _window(qapp, tmp_path, monkeypatch, "Lichen065Sound")
    try:
        w.show()
        w._set_mode("build")
        ids = [c.id for c in col.canvases]
        vertical = col.scenes_for("vertical")[0]
        w._on_canvas_tab(ids.index("vertical"))
        w._pick_bloom(vertical.id)
        assert vertical.name in w.sound_strips.where.text()
        w._on_canvas_tab(ids.index("horizontal"))
        twin = next(s for s in col.linked_with(vertical.id) if s.canvas == "horizontal")
        assert w.sound_strips.where.text().endswith(twin.name)
    finally:
        w.close()


def test_opening_a_sprig_in_place_adds_no_note(qapp, tmp_path, monkeypatch):
    """The path bar says which sprig is open, so no note says it again (it once stayed over the next canvas)."""
    col, w = _window(qapp, tmp_path, monkeypatch, "Lichen065Note")
    try:
        w.show()
        w._set_mode("build")
        w._add_part()
        part = w._scene()
        col.sources.append(SourceConfig(id="leaf0", kind="color", name="Leaf 0", settings={"width": 64, "height": 36}))
        part.items.append(SceneItem(source="leaf0"))
        show = col.active_scene("horizontal")
        w.selected_scene_id = show.id
        w._refresh_sources()
        w._add_part_source(part.id)
        w._refresh_sources()
        next(r for r in range(w.source_list.count())
             if (w.source_list.setCurrentRow(r) or True) and w._item() is show.items[-1])
        w._open_part_item()
        assert w.in_place is not None and "in place" not in w.statusBar().currentMessage()
        w._exit_in_place()
        assert w.statusBar().currentMessage() == ""
    finally:
        w.close()


PLACE_CHECK = """
import sys, tempfile, pathlib
import keyring
keyring.get_password = lambda *a: None
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QApplication
app = QApplication([])
QCoreApplication.setOrganizationName("SprigCastTests")
QCoreApplication.setApplicationName("Lichen065Place")
QSettings().clear()
from sprigcast.app import theme
theme.apply_theme(app)  # the app's own font and boxes: the sizes depend on them
from sprigcast.app.main import load_collection
from sprigcast.app.main_window import MainWindow
from sprigcast.core.scene import SceneItem, SourceConfig
path = pathlib.Path(tempfile.mkdtemp()) / "scenes.json"
col = load_collection(path)
w = MainWindow(col, path)
w.resize(1150, 720)
w.show()
w._set_mode("build")
show = col.active_scene("horizontal")
col.sources.append(SourceConfig(id="leaf0", kind="color", name="Leaf 0", settings={"width": 64, "height": 36}))
show.items.append(SceneItem(source="leaf0"))
w.selected_scene_id = show.id
w._refresh_sources()
w.source_list.setCurrentRow(0)
app.processEvents()
assert w._item() is not None and w.build_stage.narrow
for _ in range(5):
    app.processEvents()
from sprigcast.app.inspector_fields import BAR_ROOM, CARD_PAD
# the inspector's scroll area; its thin bar lies over the rows' own right side, wider once it shows
room = w.prop_scroll.width() - (0 if w.prop_scroll.scrolls else BAR_ROOM - CARD_PAD)
# (measured: guessing the card's edges as 2 + 16 + 8 took 6 px more than it has, and only a status line's width hid it)
need = w.prop_scroll.widget().minimumSizeHint().width()
print(need, room)
sys.exit(0 if need <= room else 1)
"""


def test_place_rows_fit_beside_the_scroll_bar_at_1280():
    """At 1280x800 (Ubuntu, beside its dock) a picked sprig made the panel scroll, and its rows were wider than the
    room beside the scroll bar: Only Here, Open Sprig, the tabs and H were cut on the right. (Its own process: the
    app's theme, which the sizes depend on, would stay on for the tests after it.)"""
    import os
    import pathlib
    import subprocess
    import sys

    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen",
           "PYTHONPATH": os.pathsep.join(filter(None, [str(src), os.environ.get("PYTHONPATH", "")]))}
    done = subprocess.run([sys.executable, "-c", PLACE_CHECK], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, (done.stdout, done.stderr[-2000:])


def test_rewards_fit_a_short_screen(qapp, monkeypatch):
    """On Ubuntu at 1280x800 the three cards ran off the bottom: on a short screen the cards row gives up height,
    the editor scrolls inside its card, and Delete, Apply and Done stay on screen."""
    from PySide6.QtCore import QRect
    from sprigcast import rewards
    from sprigcast.app import card as card_mod, rewards_window

    R = rewards.Reward
    found = {"twitch": [R("twitch", str(i), f"Reward {i}", 100 + i, ours=True) for i in range(10)], "kick": []}
    monkeypatch.setattr(rewards, "list_rewards", lambda place: list(found[place]))
    monkeypatch.setattr(rewards_window, "fetch_icon", lambda *a: None)
    monkeypatch.setattr(card_mod, "screen_room", lambda widget: QRect(0, 0, 1280, 640))
    from sprigcast import community

    monkeypatch.setattr(community, "_account", lambda: "tester")  # signed in: its rewards listed (signed out: none)

    def run(job, back):
        back(job(), None)

    win = rewards_window.RewardsWindow(None, run=run)
    try:
        win.show()
        win._fit_screen()
        assert win.main.maximumHeight() < 16777215  # the row gave up height
        assert win._scroll._need() <= win._scroll._room()  # the window's own body needs no scroll bar
    finally:
        win.close()


def test_linked_twins_follow_a_new_bloom_order(tmp_path):
    """(Dew, 0.6 test build 5) a bloom moved on one list keeps its twin in the same place on the other list."""
    from sprigcast.app.main import load_collection

    col = load_collection(tmp_path / "scenes.json")
    horizontal = col.scenes_for("horizontal")
    assert len(horizontal) >= 2
    first, second = horizontal[0], horizontal[1]
    twin = {s.id: next(t for t in col.linked_with(s.id) if t.canvas == "vertical") for s in (first, second)}
    a, b = col.scenes.index(first), col.scenes.index(second)
    col.scenes[a], col.scenes[b] = second, first  # dragged second above first on Horizontal
    col.mirror_order("horizontal")
    vertical = col.scenes_for("vertical")
    assert vertical.index(twin[second.id]) < vertical.index(twin[first.id])
