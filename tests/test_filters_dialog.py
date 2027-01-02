import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from sprigcast.core.scene import SourceConfig


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_add_edit_toggle_reorder_remove(app):
    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="cam", kind="camera", name="Cam")
    calls = []
    d = FiltersDialog(source, lambda save=True: calls.append(save))
    d._fill_add_menu()
    labels = list(d.picker.tiles)
    assert "Greenscreen" in labels and "Noise Gate" not in labels  # video source: video filters only

    d.add("chroma_key")
    d.add("color_correction")
    assert [f.kind for f in source.filters] == ["chroma_key", "color_correction"]
    d._fill_add_menu()
    assert not d.picker.tiles["Greenscreen"].isEnabled()  # one of each effect

    d.form.set_values({"opacity": 40})
    assert source.filters[1].settings["opacity"] == 40

    d.list.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not source.filters[1].enabled

    d._move(-1)
    assert [f.kind for f in source.filters] == ["color_correction", "chroma_key"]
    d._reset()
    assert source.filters[0].settings["opacity"] == 100
    d._remove()
    assert [f.kind for f in source.filters] == ["chroma_key"]
    assert calls and not any(calls)  # live updates don't save
    d.reject()
    assert calls[-1] is True  # closing saves


def test_audio_sources_get_audio_filters(app):
    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="mic", kind="audio_input", name="Mic")
    d = FiltersDialog(source, lambda save=True: None)
    d._fill_add_menu()
    labels = list(d.picker.tiles)
    assert {"Noise Gate", "Compressor", "Gain", "Limiter"} <= set(labels) and "Greenscreen" not in labels
    d.add("noise_gate")
    d.form.set_values({"close_db": -40.0})
    assert d.source.filters[0].settings["close_db"] == -40.0 and source.filters == []  # until Apply
    d.apply()
    assert source.filters[0].settings["close_db"] == -40.0
    d.add("limiter")
    d.add("eq3")  # a new filter goes before the Limiter, which stays last (PC 2026-11-26)
    assert [f.kind for f in d.source.filters] == ["noise_gate", "eq3", "limiter"]
    d.add("limiter")
    assert [f.kind for f in d.source.filters][-1] == "limiter"


def test_look_and_shape_filters(app, tmp_path):
    from sprigcast.app.filters_dialog import FiltersDialog
    from sprigcast.core import looks

    source = SourceConfig(id="cam", kind="camera", name="Cam")
    d = FiltersDialog(source, lambda save=True: None)
    d._fill_add_menu()
    labels = list(d.picker.tiles)
    assert "Mood" in labels and "Frame" in labels

    d.add("lut")
    form = d.form
    assert not form.form.isRowVisible(form.rows["file"])  # a built-in look needs no file
    form.set_values({"look": "file"})
    assert form.form.isRowVisible(form.rows["file"])
    bad = tmp_path / "bad.cube"
    bad.write_text("LUT_1D_SIZE 4\n")
    form.set_values({"file": str(bad)})
    assert "1D" in form.rows["file"].findChildren(type(d.title))[-1].text()

    d.add("shape")
    assert not d.form.form.isRowVisible(d.form.rows["mask_file"])
    assert d.form.form.isRowVisible(d.form.rows["roundness"])
    d.form.set_values({"shape": "circle"})
    assert d.form.form.isRowVisible(d.form.rows["stretch"]) and not d.form.form.isRowVisible(d.form.rows["roundness"])

    d.add("color_correction")
    assert d.save_look_button.isVisibleTo(d)
    d.form.set_values({"saturation": -1.0})
    saved = d._save_look(str(tmp_path / "grey"))
    table = looks.read_cube(saved)
    r, g, b = looks.apply(table, __import__("numpy").array([0.8, 0.3, 0.1], "f4"))
    assert abs(r - g) < 0.01 and abs(g - b) < 0.01
    d.list.setCurrentRow(0)
    assert not d.save_look_button.isVisibleTo(d)


def test_sound_filters_stay_apart_from_effects_and_are_a_to_z(app):
    from sprigcast.app.filters_dialog import FiltersDialog
    from sprigcast.core.scene import Filter

    page = SourceConfig(id="web", kind="browser", name="Alerts", filters=[
        Filter(id="a", kind="chroma_key", name="Chroma Key"),
        Filter(id="b", kind="gain", name="Gain"),
        Filter(id="c", kind="color_correction", name="Color Correction"),
        Filter(id="d", kind="compressor", name="Compressor")])
    sound = FiltersDialog(page, lambda save=True: None, media="audio",
                          sounds=[("web", "Alerts"), ("mic", "Mic"), ("music", "Music")])
    assert [sound.list.item(i).text() for i in range(sound.list.count())] == ["Gain", "Compressor"]
    sound._fill_add_menu()
    labels = list(sound.picker.tiles)
    assert labels == sorted(labels, key=str.lower) and "Greenscreen" not in labels
    assert {"Lower This Sound", "De-esser", "Equalizer", "Low Cut"} <= set(labels)
    sound.list.setCurrentRow(1)
    sound._move(-1)  # swaps with the sound filter above, the effects keep their places
    assert [f.id for f in sound.source.filters] == ["a", "d", "c", "b"]
    sound._remove()
    assert [f.id for f in sound.source.filters] == ["a", "c", "b"]
    assert [f.id for f in page.filters] == ["a", "b", "c", "d"]  # previewed: the page keeps its own until Apply
    effects = FiltersDialog(page, lambda save=True: None)
    # filters added before the one-word names keep their saved names, shown by today's
    assert [effects.list.item(i).text() for i in range(effects.list.count())] == ["Greenscreen", "Tone"]
    assert [f.name for f in page.filters if f.kind in ("chroma_key", "color_correction")] == ["Chroma Key", "Color Correction"]
    ducking = sound.add("ducking")
    from PySide6.QtWidgets import QComboBox

    combo = sound.form.rows["sound_id"]
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == ["Pick a sound", "Mic", "Music"]  # never itself
    combo.setCurrentIndex(1)
    assert ducking.settings["sound_id"] == "mic"


def test_old_vst_filters_are_dropped_and_new_ones_pass_sound_until_a_plugin_is_picked(app):
    """VST3 plugins ran inside SprigCast until 2026-11-17 (saved as "plugin_file"): those leave gardens as they
    load. Today's run in a helper (core/vst.py, user 2026-11-28); with no plugin picked the sound passes as is."""
    import numpy as np

    from sprigcast.core.filters import AudioChain, filter_kind
    from sprigcast.core.scene import Filter

    old = SourceConfig(id="mic", kind="audio_input", name="Mic",
                       filters=[{"id": "f1", "kind": "vst", "name": "VST", "settings": {"plugin_file": "Old.vst3"}}])
    assert old.filters == []
    assert filter_kind("vst") is not None
    block = np.full((1024, 2), 0.25, dtype=np.float32)
    chain = AudioChain([Filter(id="f2", kind="vst", name="VST", settings={})])
    assert chain.processors and np.array_equal(chain.process(block), block)


def test_sound_filters_drag_to_reorder(app):
    """User 2026-11-21: "allow drag and drop for the filters"."""
    from PySide6.QtCore import QModelIndex

    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="mic", kind="audio_input", name="Mic")
    calls = []
    d = FiltersDialog(source, lambda save=True: calls.append(save))
    for kind in ("compressor", "limiter", "noise_suppression"):
        d.add(kind)
    assert [f.kind for f in d.source.filters] == ["compressor", "noise_suppression", "limiter"]  # Limiter last
    assert d.list.dragDropMode() == d.list.DragDropMode.InternalMove
    d.apply_button.setEnabled(False)
    d.list.model().moveRow(QModelIndex(), 1, QModelIndex(), 0)  # what a drop does: Noise Suppression to the top
    assert [f.kind for f in d.source.filters] == ["noise_suppression", "compressor", "limiter"]
    assert d.apply_button.isEnabled() and calls == []  # previewed until Apply
    assert d.title.text() == "Noise Suppression"  # the picked filter's name over its settings


def test_noise_suppression_methods(monkeypatch):
    import numpy as np

    from sprigcast.core import filters
    from sprigcast.core.filters import NoiseSuppression, filter_kind, settings_for

    fields = {f.key: f for f in filter_kind("noise_suppression").fields}
    assert [v for v, _ in fields["method"].choices] == ["standard", "rnnoise"]
    assert fields["amount_db"].show_when == ("method", ("standard",))
    assert settings_for("noise_suppression", {"amount_db": 20})["method"] == "standard"  # older filters: as before
    rnn = NoiseSuppression(settings_for("noise_suppression", {"method": "rnnoise", "mix": 50}))
    if filters.rnnoise_model():
        noise = (0.05 * np.random.default_rng(1).standard_normal((48000, 2))).astype(np.float32)
        out = np.concatenate([rnn.process(noise[i:i + 960]) for i in range(0, len(noise), 960)])
        assert rnn._built_for[0][0] == "arnndn" and len(out) == len(noise)
    monkeypatch.setattr(filters, "rnnoise_model", lambda: "")  # an FFmpeg without RNNoise: Standard runs instead
    assert rnn.graph_spec()[0][0] == "afftdn"


@pytest.mark.parametrize("bigger", [0, 2])
def test_every_add_filter_name_shows_whole_inside_its_tile(app, bigger):
    """No Add filter tile cuts its name short (Noise S...ression): a long name goes onto two lines, each with
    room to spare on both sides, at the app's font and at a wider one (Windows draws names wider)."""
    from PySide6.QtGui import QFontMetrics

    from sprigcast.app.filters_dialog import AddPicker, filter_kinds

    picker = AddPicker()
    if bigger:
        font = picker.font()
        font.setPointSizeF(font.pointSizeF() + bigger)
        picker.setFont(font)
    metrics = QFontMetrics(picker.name_font())
    room = picker.TILE.width() - 2 * picker.INSET
    for media in ("video", "audio"):
        picker.fill(filter_kinds(media), set(), media)
        assert picker.tiles
        for label, tile in picker.tiles.items():
            lines = tile.text().split("\n")
            assert " ".join(lines) == label and "…" not in tile.text() and len(lines) <= 2
            assert all(metrics.horizontalAdvance(line) <= room for line in lines), (label, lines)
            height = 8 + 22 + 4 + len(lines) * metrics.lineSpacing() + 8
            assert height <= picker.TILE.height(), (label, height)
    picker.fill(filter_kinds("audio"), set(), "audio")
    assert "\n" in picker.tiles["Noise Suppression"].text()


def test_quick_looks_set_tone_and_crisp_only_until_apply():
    """(Petal's Build pop-ups, user OK) a Quick Look sets Tone (made when there's none) and, for Crisp, Crisp's
    sharpness; nothing reaches the source until Apply."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.filter_looks import LOOKS, look_of, tone_for
    from sprigcast.app.filters_dialog import FiltersDialog
    from sprigcast.core.scene import Filter, SourceConfig

    cam = SourceConfig(id="cam", kind="camera", name="Camera", settings={},
                       filters=[Filter(id="g", kind="chroma_key", name="Greenscreen", settings={})])
    import numpy as np

    pic = np.zeros((36, 64, 4), np.uint8)
    window = FiltersDialog(cam, lambda save=True: None, grab=lambda sid, back, raw, limit, filters=None: back(pic))
    try:
        assert window.looks is not None and window.on_this.text() == "On This Camera" and window.count.text() == "1"
        crisp = next(lk for lk in LOOKS if lk.key == "crisp")
        window.use_look(crisp)
        kinds = [f.kind for f in window.source.filters]
        assert kinds.count("color_correction") == 1 and kinds.count("sharpen") == 1 and "chroma_key" in kinds
        tone = next(f for f in window.source.filters if f.kind == "color_correction")
        assert all(tone.settings[k] == v for k, v in tone_for(crisp).items())
        assert look_of(window.source.filters) == "crisp" and window.looks.tiles["crisp"].isChecked()
        assert [f.kind for f in cam.filters] == ["chroma_key"]  # not on the source (or stream) yet
        window.use_look(LOOKS[0])  # None: Tone back to its defaults, nothing removed
        assert look_of(window.source.filters) in ("none", None) and len(window.source.filters) == 3
        window.apply()
        assert len(cam.filters) == 3
    finally:
        window.deleteLater()


def test_an_add_filter_search_that_finds_nothing_says_so(app):
    """(Dew, 0.7 test build 4) a search with no match left a blank list."""
    from sprigcast.app.filters_dialog import AddPicker, filter_kinds

    picker = AddPicker()
    picker.fill(filter_kinds("video"), set(), "video")
    assert picker.none.isHidden()
    picker.search.setText("zzqx")
    assert not picker.none.isHidden()
    picker.search.setText("blur")
    assert picker.none.isHidden()


def test_no_filters_yet_has_a_green_add(app, monkeypatch):
    """(Petal, build 18 B4) an empty list had only the small + in its head."""
    from sprigcast.app.filters_dialog import FiltersDialog

    source = SourceConfig(id="cam", kind="camera", name="Cam")
    d = FiltersDialog(source, lambda save=True: None)
    opened = []
    monkeypatch.setattr(d, "_open_picker", lambda: opened.append(1))
    assert not d.empty_box.isHidden() and d.empty_add.text() == "+ Add"
    d.empty_add.clicked.disconnect()
    d.empty_add.clicked.connect(lambda: d._open_picker())
    d.empty_add.click()
    assert opened == [1]
    d.add("chroma_key")
    assert d.empty_box.isHidden()
