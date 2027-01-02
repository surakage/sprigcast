"""Tools → Seeds (app/seeds_window.py) on the real host and helper."""

import time

import pytest

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QLabel  # noqa: E402

from sprigcast.scripting.host import ScriptHost  # noqa: E402
from test_scripting_host import FakeControl  # noqa: E402


class _Named:
    def __init__(self, name, kind):
        self.name, self.kind = name, kind


class _Garden:
    scenes = [_Named(n, "show") for n in ("Gameplay", "Be Right Back", "Gameplay")] + [_Named("Cam Sprig", "part")]
    sources = [_Named("Timer Text", "text"), _Named("Camera", "camera")]


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SeedsWindowTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _until(app, done, timeout=10.0):
    end = time.monotonic() + timeout
    while not done() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert done()


def test_planting_an_example_lists_it_off_with_its_name_and_switching_it_on_shows_its_settings(app, tmp_path):
    from sprigcast.app.seeds_window import EXAMPLES, STATES, SeedsWindow

    control = FakeControl()
    host = ScriptHost(tmp_path / "seeds", control)
    w = SeedsWindow(host, _Garden())
    try:
        assert not w.none.isHidden() and not w.rows
        assert sorted(p.stem for p in EXAMPLES.glob("*.py")) == ["bloom_rotator", "countdown", "live_sign"]
        assert w.plant_file(EXAMPLES / "bloom_rotator.py") == tmp_path / "seeds" / "bloom_rotator.py"
        assert w.plant_file(EXAMPLES / "bloom_rotator.py") == tmp_path / "seeds" / "bloom_rotator_2.py"  # never over one
        entry = host.entries["bloom_rotator"]
        assert (entry.title, entry.about, entry.on) == ("Bloom Rotator", "switches between blooms on a timer", False)
        assert host.proc is None and w.none.isHidden() and w.fields_card.isHidden()  # planted off: nothing runs
        w._pick("bloom_rotator")
        w.rows["bloom_rotator"].switch.click()
        _until(app, lambda: entry.fields and not w.fields_card.isHidden())
        assert entry.state == "growing" and STATES[entry.state] == "Growing"
        spin = w.fields_card.findChild(QDoubleSpinBox)
        assert spin.suffix() == "" and spin.value() == 30 and spin.decimals() == 0  # (Petal B5 21) unit beside it
        assert any(label.text() == "seconds" for label in w.fields_card.findChildren(QLabel, "unitAfter"))
        spin.setValue(45)
        assert entry.values["every"] == 45 and isinstance(entry.values["every"], int)
        assert w._bloom_names() == ["Be Right Back", "Gameplay"] and w._leaf_names("text") == ["Timer Text"]
        w.rows["bloom_rotator"].switch.click()
        assert entry.state == "resting" and host.proc is None
        again = ScriptHost(tmp_path / "seeds", control)  # its settings and their fields are there while it rests
        assert again.entries["bloom_rotator"].values["every"] == 45 and again.entries["bloom_rotator"].fields
        again.shutdown()
    finally:
        w.close()
        host.shutdown()


def test_a_wilted_seed_shows_its_reason_and_its_switch_off(app, tmp_path):
    from sprigcast.app.seeds_window import SeedsWindow

    (tmp_path / "oops.py").write_text('"""Oops: breaks."""\nimport seed\nblom\n', encoding="utf-8")
    host = ScriptHost(tmp_path, FakeControl())
    w = SeedsWindow(host, _Garden())
    try:
        host.set_on("oops", True)
        _until(app, lambda: host.entries["oops"].state == "wilted")
        row = w.rows["oops"]
        assert not row.switch.isChecked()
        assert any(label.text() == "Stopped at line 3: name 'blom' is not defined" for label in row.findChildren(type(w.none)))
        _until(app, lambda: not w.notes_card.isHidden())
        assert "Oops  Stopped at line 3" in w.notes.text()
    finally:
        w.close()
        host.shutdown()


def test_the_examples_run_against_the_actions_they_use(app, tmp_path):
    """Each shipped example loads and does its job with the real action names (answers faked)."""
    from sprigcast.app.seeds_window import EXAMPLES

    for path in EXAMPLES.glob("*.py"):
        (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    control = FakeControl()
    host = ScriptHost(tmp_path, control)
    try:
        host.set_values("bloom_rotator", {"blooms": ["A", "B"], "every": 2, "only_live": False})
        host.set_values("countdown", {"leaf": "Timer Text", "minutes": 1})
        host.set_values("live_sign", {"leaf": "Title"})
        for sid in ("bloom_rotator", "countdown", "live_sign"):
            host.set_on(sid, True)
        ran = control.native.ran
        _until(app, lambda: any(n == "bloom.show" for n, _ in ran), timeout=15)
        assert all(e.state == "growing" for e in host.listed()), [(e.id, e.error) for e in host.listed()]
        assert ("source.set", {"source": "Timer Text", "settings": {"text": "1:00"}}) in ran
        assert ("source.set", {"source": "Title", "settings": {"text": "Back soon"}}) in ran
        assert ("bloom.show", {"bloom": "B"}) in ran
        control.listeners[0]("stream.changed", {"on": True})
        _until(app, lambda: ("source.set", {"source": "Title", "settings": {"text": "Live now"}}) in ran)
    finally:
        host.shutdown()
