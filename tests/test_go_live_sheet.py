"""The Go Live sheet (Petal Batch 3, flat set 14): one title for every place, the Ready Check, where, and what starts."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QSettings, QStandardPaths
from PySide6.QtWidgets import QApplication, QMainWindow

from sprigcast.app import go_live_sheet as gl
from sprigcast.core.scene import Canvas, Output, Scene, SceneCollection
from sprigcast.output import stream_details as sd


@pytest.fixture
def sheet_world(monkeypatch):
    QStandardPaths.setTestModeEnabled(True)
    QCoreApplication.setOrganizationName("SprigCastGoLiveTest")
    QCoreApplication.setApplicationName("t")
    app = QApplication.instance() or QApplication([])
    QSettings().clear()
    monkeypatch.setattr(sd, "account", lambda s: {"twitch": "Fern", "youtube": "Fern", "kick": ""}.get(s, ""))
    collection = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)], sources=[],
        scenes=[Scene(id="soon", name="Starting Soon", canvas="horizontal")],
        outputs=[Output(id=s[:2], type="stream", service=s, canvas="horizontal", key_ref=f"k/{s}", enabled=s != "tiktok")
                 for s in ("twitch", "youtube", "kick", "tiktok")])

    class Window(QMainWindow):
        opened = []

        def _on_stream_toggled(self, output_id, on):
            for output in collection.outputs:
                if output.id == output_id:
                    output.enabled = on

        def _open_settings(self, tab):
            self.opened.append(tab)

    window = Window()
    window.collection = collection
    yield app, window, collection
    QSettings().clear()


def _snap(**values):
    from sprigcast.app.garden_check import GardenSnapshot

    return GardenSnapshot(**values)


def test_the_shared_title_only_goes_where_its_wanted(sheet_world):
    _app, _window, collection = sheet_world
    assert gl.shared_places(collection.outputs) == ["twitch", "youtube"]  # Kick isn't signed in, TikTok takes none
    QSettings().setValue(gl.OWN_TITLE.format("youtube"), True)
    assert gl.shared_places(collection.outputs) == ["twitch"]  # YouTube keeps its own
    collection.outputs[0].enabled = False
    assert gl.shared_places(collection.outputs) == []


def test_a_category_is_only_changed_to_one_the_platform_finds_by_name():
    had = sd.Details(title="Old", category="Just Chatting", category_id="1", tags=["Cozy"])
    find = lambda service, text: [("7", "Minecraft"), ("8", "Minecraft Dungeons")]  # noqa: E731
    new = gl.with_shared("twitch", had, "New Title", "minecraft", "Cozy, English", find)
    assert (new.title, new.category, new.category_id, new.tags) == ("New Title", "Minecraft", "7", ["Cozy", "English"])
    kept = gl.with_shared("twitch", had, "New Title", "Mine", "", find)
    assert (kept.category, kept.category_id, kept.tags) == ("Just Chatting", "1", ["Cozy"])  # no exact name: left alone
    assert gl.with_shared("twitch", had, "Old", "Just Chatting", "Cozy", find) is None  # nothing differs: nothing sent
    assert gl.with_shared("youtube", had, "x" * 300, "", "", find).title == "x" * 100  # YouTube's longest title


def test_the_sheet_shows_what_is_true_and_keeps_its_switches(sheet_world):
    from sprigcast.app.settings_window import REPLAY_ON_LIVE

    app, window, collection = sheet_world
    had = sd.Details(title="Cozy Night", category="Just Chatting", category_id="1", tags=["Cozy"])
    sheet = gl.GoLiveSheet(window, _snap(disk_gb=4.0, disk_hours=0.4, checks=[("Mic heard", True, "")]),
                           load=lambda *a: had)
    sheet.show()
    for _ in range(40):
        app.processEvents()
        if sheet.title.text():
            break
        import time

        time.sleep(0.02)
    assert sheet.title.text() == "Cozy Night" and sheet.category.text() == "Just Chatting"
    assert sheet.go.text() == "Go Live on 3" and sheet.go.isEnabled()
    words = {oid: label.text() for oid, label in sheet.place_words.items()}
    assert words == {"tw": "Same Title", "yo": "Same Title", "ki": "Not Signed In for Titles", "ti": "Off"}
    assert [(label, ok, fix is not None) for label, ok, _tip, fix in sheet.ready_rows] == \
        [("Mic Heard", True, False), ("4 GB Left for Recordings", False, True)]  # low disk gets its Fix
    sheet.place_switches["ki"].setChecked(False)
    assert sheet.go.text() == "Go Live on 2" and collection.outputs[2].enabled is False
    sheet.title.setText("Tonight")
    assert sheet.shared() == [("twitch", "Tonight", "Just Chatting", "Cozy", None),
                              ("youtube", "Tonight", "Just Chatting", "Cozy", "k/youtube")]  # the stream on its key
    sheet.record.setChecked(True)
    sheet.start_in.setCurrentIndex(sheet.start_in.findData("soon"))
    if sheet.clips is not None:
        sheet.clips.setChecked(True)
    sheet.accept()
    assert collection.recording.record_when_live is True and QSettings().value(gl.START_IN) == "soon"
    if sheet.clips is not None:
        assert QSettings().value(REPLAY_ON_LIVE, False, type=bool) is True
    for switch in (sheet.place_switches["tw"], sheet.place_switches["yo"]):
        switch.setChecked(False)
    assert not sheet.go.isEnabled() and sheet.go.text() == "Go Live"  # nowhere to go: the button says so


def test_one_place_says_go_live_and_a_key_row_has_fix(sheet_world):
    """(Petal, build 18 B4) "Go Live on 1" for one place; "Twitch: Needs a Stream Key" had no way to fix it; with no
    place taking the title, a Sign In button, not words naming where to go."""
    from PySide6.QtWidgets import QPushButton

    _app, window, collection = sheet_world
    for output in collection.outputs:
        output.enabled = output.service == "twitch"
    opened = []
    window._open_place = lambda oid, key_open=False: opened.append(oid)
    sheet = gl.GoLiveSheet(window, _snap(rows=[("Twitch", "Horizontal", "warning", "Needs a Stream Key")]),
                           load=lambda *a: None)
    assert sheet.go.text() == "Go Live"
    fix = [b for b in sheet.findChildren(QPushButton) if b.text() == "Fix"]
    fix[0].click()
    assert opened == ["tw"]
    collection.outputs[0].enabled = False
    sheet = gl.GoLiveSheet(window, _snap(), load=lambda *a: None)
    assert not sheet.sign_in.isHidden()
    sheet.sign_in.click()
    assert window.opened[-1] == "Going Live/Destinations"
