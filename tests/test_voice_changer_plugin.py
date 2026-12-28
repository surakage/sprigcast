"""The Voice Changer store plugin (user 2026-12-27: "allow voice changer to be setup from tools plugin voice changer,
allow it to link the mic and a toggle"): a Tool plugin, its Settings on its Tools > Plugins page."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox  # noqa: E402

from sprigcast.core import voices  # noqa: E402
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402


@pytest.fixture
def garden():
    QApplication.instance() or QApplication([])
    QSettings().remove("voices")
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic"),
                    SourceConfig(id="guest", kind="audio_input", name="Guest Mic")]
    yield col
    QSettings().remove("voices")


def test_it_is_a_tool_plugin_in_the_store():
    from sprigcast import plugin_store

    plugin = next(p for p in plugin_store.catalog() if p.id == "voice_changer")
    assert plugin.name == "Voice Changer" and plugin.adds == "Tool"


def test_the_switch_and_the_mic(garden):
    from sprigcast.app import voices_window
    from sprigcast.store import voice_changer as vc

    assert vc.state(garden) == {"on": False, "voice": "", "mic": ""}
    assert not vc.set_state(garden, on=True)  # no voice picked yet: nothing to switch
    voices_window.turn_on(garden, voices.BY_ID["robot"])
    assert vc.state(garden) == {"on": True, "voice": "robot", "mic": ""}
    assert vc.set_state(garden, on=False) and vc.state(garden) == {"on": False, "voice": "robot", "mic": ""}
    assert vc.set_state(garden, on=True, mic="guest")
    assert vc.state(garden) == {"on": True, "voice": "robot", "mic": "guest"}
    assert not garden.source("mic").filters and garden.source("guest").filters[0].enabled
    assert not vc.set_state(garden, on=True, mic="guest")  # as it is: nothing to save


def test_its_settings_page_lists_the_gardens_mics(garden):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import voice_changer as vc

    tool = vc.TOOL
    dialog = SettingsDialog("Voice Changer", tool.defaults, {**tool.defaults, "mic": "guest"}, None, cls=tool,
                            collection=garden)
    box = dialog.fields["mic"]
    assert isinstance(box, QComboBox)
    assert [box.itemText(i) for i in range(box.count())] == ["Every Voice Mic", "Mic", "Guest Mic"]
    assert dialog.values()["mic"] == "guest" and dialog.values()["on"] is False
    dialog.close()


def test_the_action_flips_the_switch(garden):
    from sprigcast.app import voices_window
    from sprigcast.control.native import ApiError
    from sprigcast.store import voice_changer as vc

    saved = []
    api = SimpleNamespace(col=garden, host=SimpleNamespace(commit=lambda what: saved.append(what)))
    with pytest.raises(ApiError):
        vc._switch(api, {})
    voices_window.turn_on(garden, voices.BY_ID["cave"])
    assert vc._switch(api, {}) == {"on": False, "voice": "cave", "mic": ""} and saved == ["filters"]
    assert vc._switch(api, {"on": True})["on"] is True
    assert vc._get(api, {}) == {"on": True, "voice": "cave", "mic": ""}
