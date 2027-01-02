import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox  # noqa: E402

from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig  # noqa: E402
from sprigcast.app.settings_window import TABS, SettingsWindow  # noqa: E402


@pytest.fixture
def app(monkeypatch):
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SettingsWindowTest")
    QSettings().clear()
    before = set(QApplication.topLevelWidgets())
    yield app
    QSettings().clear()
    # The windows a test made go with it: left open, every theme Apply later in the file restyled them all
    # (the light/dark test took 71 s after the others, 0.9 s alone; Linux CI was near its time limit, 2026-12-19).
    for widget in set(QApplication.topLevelWidgets()) - before:
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="mic-1", kind="audio_input", name="Mic", settings={"device": "default"})],
    )


def _window(col, **kw):
    from sprigcast.app.settings_window import SettingsWindow

    args = dict(default_recordings_folder="C:/Videos/SprigCast", encoder="NVENC")
    args.update(kw)
    return SettingsWindow(col, **args)


def test_tabs_and_apply_writes_everything(app):
    from sprigcast.app.settings_window import CONFIRM_STREAM, TABS, apply_pending_video, confirm_enabled

    col = _collection()
    w = _window(col, tab="Video")
    assert [w.tabs.item(i).text() for i in range(w.tabs.count())] == TABS
    assert w.current_tab() == "Canvas"
    fired = []
    w.applied.connect(lambda: fired.append(True))

    w.recording_page.canvas_boxes["vertical"].setChecked(False)
    w.recording_page.container.setCurrentIndex(w.recording_page.container.findData("mp4"))
    w.confirm_stream.setChecked(False)
    w.theme.setCurrentIndex(w.theme.findData("system"))
    enabled, width, height, fps = w.video_fields["horizontal"]
    width.setValue(1280)
    height.setValue(720)
    fps.buttons[30].click()
    assert w.apply() and fired

    assert col.recording.canvases == ["horizontal"] and col.recording.container == "mp4"
    assert not confirm_enabled(CONFIRM_STREAM)
    assert QSettings().value("general/theme") == "system"
    assert (col.canvases[0].width, col.canvases[0].fps) == (1920, 60)  # canvas waits for a restart
    assert apply_pending_video(col)
    assert (col.canvases[0].width, col.canvases[0].height, col.canvases[0].fps) == (1280, 720, 30)
    assert not apply_pending_video(col)  # applied once


def test_bad_hotkey_blocks_save_and_shows_the_hotkeys_page(app, monkeypatch):
    from PySide6.QtGui import QKeySequence
    from sprigcast.app import message as msgbox

    col = _collection()
    w = _window(col, tab="Hotkeys")
    w.hotkeys_page.finish()
    edits = list(w.hotkeys_page.edits.values())
    edits[0].setKeySequence(QKeySequence("Ctrl+Alt+1"))
    edits[1].setKeySequence(QKeySequence("Ctrl+Alt+1"))
    shown = []
    monkeypatch.setattr(msgbox, "warning", staticmethod(lambda *a, **k: shown.append(a[2])))
    w.save_button.click()
    assert "used twice" in shown[0] and col.hotkeys == {} and not w.result()
    assert w.current_tab() == "Hotkeys"
    edits[1].setKeySequence(QKeySequence("Ctrl+C"))  # every app copies with it
    w.save_button.click()
    assert "copy" in shown[1] and col.hotkeys == {}
    from sprigcast.app import hotkeys

    monkeypatch.setattr(hotkeys.sys, "platform", "win32")  # Windows keeps every Windows-key combo
    edits[1].setKeySequence(QKeySequence("Meta+D"))
    w.save_button.click()
    assert "Windows" in shown[2]
    edits[1].clear()
    w.save_button.click()
    assert len(shown) == 3 and col.hotkeys == {edits_action(w, edits[0]): "Ctrl+Alt+1"}


def edits_action(w, edit):
    return next(a for a, e in w.hotkeys_page.edits.items() if e is edit)


def test_live_locks_the_places_sending_and_video(app):
    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs.append(Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw"))
    sending = "tw"
    w = _window(col, streaming=True, live_places={sending})
    # Only a place that is sending is locked; one that was ended can be fixed and started again.
    assert w.stream_page.isEnabled() and w.stream_page.live_ids == {sending}
    w.stream_page.select_output(sending)
    w.stream_page.finish()  # (the form is made a part a tick; all of it now)
    assert not w.stream_page.remove_button.isEnabled() and not w.stream_page.live_note.isHidden()
    assert not w.video_fields["horizontal"][1].isEnabled()
    assert w.recording_page.isEnabled()


def test_the_plugin_store_has_its_own_window(app):
    from sprigcast.app.plugin_store_page import PluginStoreWindow
    from sprigcast.plugins import PluginReport

    report = PluginReport(loaded=["countdown_example.py"], failed={"broken.py": "SyntaxError: oops"})
    w = PluginStoreWindow(None, report, lambda: None, _collection())
    mine = w.store.mine.text()  # your own plugins, with the ones that failed to load
    assert "countdown_example.py" in mine and "broken.py" in mine and "SyntaxError" in mine
    assert "slide_show" in w.store.rows  # and the store
    s = _window(_collection(), tab="Plugins")  # an old link lands on General, not on a missing page
    assert s.current_tab() == "App" and "Plugins" not in [s.tabs.item(i).text() for i in range(s.tabs.count())]


def test_stream_quality_and_recording_encoders(app):
    from sprigcast.core.scene import Output

    col = _collection()
    w = _window(col, tab="Output")  # the old name opens Going Live
    assert w.current_tab() == "Going Live"
    w.expert.setChecked(True)
    f = w.stream_quality.stream_form
    f.rate_control.setCurrentIndex(f.rate_control.findData("cqp"))
    assert not f.level_row.isHidden()
    f.preset.setCurrentIndex(f.preset.findData("p7"))
    f.multipass.setCurrentIndex(f.multipass.findData("qres"))
    f.b_frames.setValue(0)
    f.lookahead.setChecked(True)
    f.x264_preset.setCurrentIndex(f.x264_preset.findData("slow"))  # whichever encoder this PC has
    assert f.quality.currentData() == "custom"
    w.recording_cards.record_form.keyint.setValue(4)
    w.recording_cards.record_form.audio.setCurrentIndex(w.recording_cards.record_form.audio.findData(320))
    w.open_tab("Going Live/Start and Stop")  # (0.8) the delay lives here now
    w.delay_on.setChecked(True)
    w.stream_delay.setValue(10)
    assert w.apply()
    enc = col.stream_encoder
    assert (enc.rate_control, enc.preset, enc.multipass, enc.b_frames, enc.lookahead) == ("cqp", "p7", "qres", 0, True)
    assert col.recording.encoder.keyint_sec == 4 and col.recording.encoder.rate_control == "vbr"
    assert col.recording.encoder.audio_kbps == 320
    from sprigcast.app.output_page import stream_delay

    assert stream_delay() == 10

    from sprigcast.app.going_live_cards import gets

    twitch = Output(id="t", type="stream", service="twitch", canvas="horizontal", enabled=True, enhanced=True)
    assert gets(twitch, col.canvases) == "Enhanced (Twitch picks)"  # its line says who picks the picture


def test_one_quality_choice_hides_the_expert_rows(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app.settings_window import EXPERT

    col = _collection()
    w = _window(col, tab="Stream/Quality")
    w.show()
    app.processEvents()
    f = w.stream_quality.stream_form
    assert not w.expert.isChecked() and f.quick.isVisible() and not f.quality.isVisible()
    assert not f.rate_control.isVisible()
    assert not f.preset.isVisible() and not f.audio.isVisible() and f.quality.currentData() == "balanced"
    assert f.quick.value() == "balanced"
    f.quality.setCurrentIndex(f.quality.findData("lighter"))
    f.quality.activated.emit(f.quality.currentIndex())
    assert f.values().preset == "p3" and f.values().x264_preset == "superfast"
    w.expert.setChecked(True)
    app.processEvents()
    assert QSettings().value(EXPERT, type=bool) and f.rate_control.isVisible() and f.reset.isVisible()
    assert not w.recording_cards.name_rows[0].isHidden()  # pages made later follow the tick too
    f.reset.click()
    assert f.values() == type(f.values())() and f.quality.currentData() == "balanced"
    w.close()


def test_quality_steps_match_make_it_lighter():
    from sprigcast.app.output_page import quality_changes, quality_of
    from sprigcast.core.scene import EncoderSettings
    from sprigcast.output.encoder_load import lighter

    enc = EncoderSettings()
    assert quality_of(enc, "h264_nvenc") == "balanced" and quality_of(enc, "libx264") == "balanced"
    for key, value in lighter(enc, "h264_nvenc").items():
        setattr(enc, key, value)
    assert quality_of(enc, "h264_nvenc") == "lighter"
    best = EncoderSettings(**quality_changes("best"))
    assert quality_of(best, "h264_nvenc") == "best" and quality_of(best, "libx264") == "best"
    assert quality_of(EncoderSettings(preset="p2"), "h264_nvenc") == "custom"


def test_my_setup_is_green_only_for_what_is_really_ready(app, tmp_path):
    """(0.7) A part is read from what's set up now; one that isn't says Set Up and opens the page that does it."""
    import time

    from sprigcast.core.scene import Output

    col = _collection()
    w = _window(col, tab="My Setup", default_recordings_folder=str(tmp_path / "Rec"))
    w.show()
    end = time.monotonic() + 3
    while time.monotonic() < end and not any(p.key == "recording" and p.ready for p in w.setup_page.parts):
        app.processEvents()
        time.sleep(0.01)
    ready = {p.key: p.ready for p in w.setup_page.parts}
    assert ready["recording"] and ready["sound"] and ready["picture"] and ready["look"]
    assert not ready["stream"]
    assert ready["connections"]  # (12-29) no app or device is needed to stream: that card never asks for Set Up
    col.outputs.append(Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw", enabled=True))
    w.setup_page.refresh()
    assert not next(p.ready for p in w.setup_page.parts if p.key == "stream")  # on, but no key yet
    w.setup_page.opened.emit("Stream/Destinations")
    assert w.current_tab() == "Going Live"
    w.close()


def test_every_page_fits_its_rail_on_a_short_window(app):
    """(user) small screens shrink parts, never hide them: all ten pages show in the rail at 1000 x 560."""
    w = _window(_collection(), tab="My Setup")
    w.resize(1000, 560)
    w.show()
    app.processEvents()
    app.processEvents()
    view = w.tabs.viewport().rect()
    for row in range(w.tabs.count()):
        if w.tabs.item(row).isHidden():
            continue  # (account) the Account row shows only in a build with accounts
        assert view.contains(w.tabs.visualItemRect(w.tabs.item(row))), TABS[row]
    w.close()


def test_stream_quality_tiles_set_every_place_the_same(app):
    """(0.7) Light, Balanced and Sharp set the picture of the places that share it; one of its own stays."""
    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs = [Output(id="y", type="stream", service="youtube", canvas="horizontal", enabled=True, bitrate_kbps=6000),
                   Output(id="k", type="stream", service="kick", canvas="horizontal", enabled=True, bitrate_kbps=6000)]
    w = _window(col, tab="Stream/Quality")
    w.show()
    app.processEvents()
    w.stream_quality.looks["light"].click()
    assert w.apply()
    for out in col.outputs:
        assert tuple(out.size) == (1280, 720) and out.fps == 30 and out.bitrate_kbps == 3000
    w.close()


def _place_pops(monkeypatch, answer):
    """Every place pop-up Settings opens, answered by `answer(dialog)` (True: saved)."""
    from sprigcast.app import modal

    seen = []

    def run(dialog):
        seen.append(dialog)
        return answer(dialog)

    monkeypatch.setattr(modal, "modal", run)
    return seen


def test_add_place_asks_which_one_then_opens_it_filled_in(app, monkeypatch):
    """(0.7) Never a blank "New place": the pick makes the place, a menu closed without one adds nothing. The place
    opens in the same pop-up as Live's (Dew, build 12); Cancel there adds nothing."""
    from sprigcast.app import settings_window as sw

    col = _collection()
    w = _window(col, tab="Stream/Destinations")
    w.show()
    app.processEvents()
    picks, save = [], []

    def answer(dialog) -> bool:
        assert dialog.page.hero.text() == "Kick" and dialog.cancel_button.isVisibleTo(dialog)
        if save:
            dialog._save()
        return bool(save)

    seen = _place_pops(monkeypatch, answer)

    def pick(menu, _at):
        if picks:
            next(a for a in menu.actions() if a.text() == picks[0]).trigger()

    monkeypatch.setattr(sw.V1Menu, "popup", pick)
    w.place_grid.add_wanted.emit()
    assert not w.stream_page.outputs and not seen
    picks.append("Kick")
    w.place_grid.add_wanted.emit()
    assert len(seen) == 1 and not w.stream_page.outputs and not col.outputs
    save.append(True)
    w.place_grid.add_wanted.emit()
    assert [o.service for o in w.stream_page.outputs] == ["kick"] == [o.service for o in col.outputs]
    w.close()


def test_a_destination_opens_lives_own_pop_up_and_keeps_your_unsaved_switches(app, monkeypatch):
    """(Dew, build 12) Twitch's settings stood twice, laid out two ways: Settings opens the pop-up Live opens."""
    from sprigcast.app.place_dialog import PlaceDialog
    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs = [Output(id=n, type="stream", service=n, canvas="horizontal", key_ref=f"k/{n}", enabled=False)
                   for n in ("twitch", "kick")]
    w = _window(col, tab="Stream/Destinations")
    w.show()
    seen = _place_pops(monkeypatch, lambda dialog: False)
    w.stream_page.outputs[1].enabled = True  # switched here, Settings not saved yet
    w.place_grid.place_opened.emit("twitch")
    assert isinstance(seen[0], PlaceDialog) and [o.enabled for o in seen[0].page.outputs] == [False, True]
    assert w.stream_page.outputs[1].enabled and not col.outputs[1].enabled  # Cancel: nothing kept, nothing lost
    w.close()


def test_stream_setup_opens_once_settings_has_saved_and_closed(app):
    w = _window(_collection(), tab="Stream/Destinations")
    w.show()
    app.processEvents()
    told = []
    w.applied.connect(lambda: told.append("saved"))
    w.stream_setup_requested.connect(lambda: told.append("setup"))
    w.place_grid.setup_button.click()
    assert told == ["saved", "setup"] and not w.isVisible()


def test_startup_options_are_saved(app):
    from sprigcast.app import autostart

    w = _window(_collection())
    assert not w.start_minimized.isChecked()
    assert w.start_with_windows.isEnabled() == autostart.supported()
    w.start_minimized.setChecked(True)
    assert w.apply()
    assert autostart.start_minimized(["sprigcast"])


def test_clip_length_shapes_and_ready_on_open(app):
    col = _collection()
    col.recording.replay_seconds = 40  # a length of your own shows as Custom, with its seconds
    w = _window(col, tab="Clips")
    page = w.recording_cards
    assert w.current_tab() == "Recording" and page.clip_seconds.value() == 40
    assert col.recording.clip_shapes == "both"
    page.clip_seconds.setValue(15)
    assert page.clips.say.text() == "Saves the last 15 seconds"
    page.clip_shapes.buttons["vertical"].click()
    page.clips_on_start.setChecked(True)
    assert w.apply()
    rec = col.recording
    assert (rec.replay_seconds, rec.clip_shapes, rec.clips_on_start) == (15, "vertical", True)


def test_settings_look_titles_pills_and_pages(app):
    from sprigcast.app.settings_window import ABOUT, TABS

    assert TABS == ["My Setup", "Going Live", "Recording", "Canvas", "Sound", "Look", "Building", "Performance",
                    "Hotkeys", "Connections", "App", "Account"]
    w = _window(_collection(), tab="Stream/Quality")
    assert set(ABOUT) == set(TABS) and w.objectName() == "settingsWindow"
    assert [b.text() for b in (w.cancel_button, w.apply_button, w.save_button)] == ["Close", "Apply", "Save"]
    w.expert.setChecked(True)
    form = w.stream_quality.stream_form
    w.show()
    app.processEvents()
    assert form.rate_control.isVisible()
    x264 = form.encoder.findData("libx264")
    assert x264 >= 0 and form.encoder.findData("hevc_nvenc") < 0  # streams: H.264 encoders only
    form.encoder.setCurrentIndex(x264)
    app.processEvents()
    assert form.x264_preset.isVisible() and not form.multipass.isVisible()
    form.x264_preset.setCurrentIndex(form.x264_preset.findData("faster"))
    assert form.values().encoder == "libx264" and form.values().x264_preset == "faster"
    assert form.quality.currentData() == "better"
    from PySide6.QtWidgets import QTabWidget

    from sprigcast.app.settings_cards import SetCard

    w.ensure_all()
    assert not w.findChildren(QTabWidget)  # every page is one page of cards (12-29)
    for page, card in (("Going Live", "Destinations"), ("Recording", "Files"), ("Canvas", "SprigCast Camera"),
                       ("Sound", "Ducking"), ("Performance", "This Computer"), ("App", "Updates")):
        w.ensure(page)
        assert card in [c.title() for c in w.stack.widget(TABS.index(page)).findChildren(SetCard)], (page, card)
    assert not w.findChildren(type(w.tabs), "settingsColour")
    w.close()


def test_search_jumps_to_the_page_and_turns_expert_on(app):
    w = _window(_collection())
    w.find("virtual cam")
    assert w.current_tab() == "Canvas" and not w.expert.isChecked()
    w.find("stream delay")
    assert not w.expert.isChecked()  # everyone's row, as it always was
    assert w.current_tab() == "Going Live"
    w.find("Downscale filter")  # an expert row: the tick goes on so it's there to find
    assert w.current_tab() == "Canvas" and w.expert.isChecked()
    w.find("zzqx")  # nothing: stays put
    assert w.current_tab() == "Canvas"
    from sprigcast.app.settings_window import SEARCH, TABS

    assert all(where.partition("/")[0] in [*TABS, "Sound"] for _l, where, _x in SEARCH)


def test_search_shows_every_setting_it_lists(app):
    """(12-29) The pages became cards: what search finds is still brought into view, by its line or its card."""
    from sprigcast.app.settings_window import FOUND_AS, searchable

    w = _window(_collection())
    w.expert.setChecked(True)
    windows = []
    w.on_sound = lambda _settings, page: windows.append(page)
    lost = []
    for label, where, _expert in searchable():
        windows.clear()
        w.open_tab(where)
        if windows or w.current_tab() == "My Setup":  # the Sound window's own pages; My Setup is all one page
            continue
        if w._reveal(FOUND_AS.get(label, label)) is None:
            lost.append((label, where))
    assert lost == []
    w.close()


def test_this_pc_card_priority_sleep_and_preview(app):
    from sprigcast.app import lowend
    from sprigcast.app.settings_window import preview_choice, sleep_policy

    assert preview_choice() == "smooth"  # never chosen, on a PC not found light
    lowend.store_tier("light")
    assert preview_choice() == "light"  # never chosen, on a light PC: 15 fps next to the stream
    w = _window(_collection())
    assert w.tier.text() == "Light" and w.optimize_button.isEnabled() and w.priority.count() > 0
    asked = []
    assert w.preview_live_on.isChecked() and w.preview_live.currentData() == "light"
    w.preview_live_on.setChecked(False)
    w.sleep_sources.setCurrentIndex(w.sleep_sources.findData("all"))
    assert w.apply() and preview_choice() == "off" and sleep_policy() == "all"
    w = _window(_collection())
    assert not w.preview_live_on.isChecked()
    w.preview_live_on.setChecked(True)
    w.preview_live.setCurrentIndex(w.preview_live.findData("smooth"))
    assert w.apply() and preview_choice() == "smooth"
    w.optimize_requested.connect(lambda: asked.append(1))
    w.optimize_button.click()
    assert asked == [1]
    assert not _window(_collection(), streaming=True).optimize_button.isEnabled()


def test_tier_from_the_pc():
    from sprigcast.app.lowend import PcFacts, tier

    assert tier(PcFacts(4, 8, "libx264")) == "light"
    assert tier(PcFacts(8, 16, "h264_nvenc", cpu_name="Intel(R) Core(TM) i5-4570S CPU")) == "light"  # older CPU
    assert tier(PcFacts(8, 16, "h264_nvenc")) == "balanced"
    assert tier(PcFacts(16, 32, "h264_nvenc")) == "best"


def test_tier_on_an_intel_mac(monkeypatch):
    import sprigcast.output.recorder as recorder
    from sprigcast.app.lowend import PcFacts, tier

    monkeypatch.setattr(recorder, "apple_silicon", lambda: False)
    big = PcFacts(12, 16, "h264_videotoolbox", cpu_name="Intel(R) Core(TM) i7-8850H CPU @ 2.60GHz")
    assert tier(big) == "balanced"  # a hot laptop with a small graphics chip: never the heaviest settings
    monkeypatch.setattr(recorder, "apple_silicon", lambda: True)
    assert tier(PcFacts(12, 16, "h264_videotoolbox", cpu_name="Apple M2 Pro")) == "best"


def test_mac_cpu_name(monkeypatch):
    import subprocess
    import sys

    from sprigcast.app import lowend

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "Apple M1\n", ""))
    assert lowend.cpu_name() == "Apple M1"


def test_video_page_base_and_output_size(app):
    col = _collection()
    w = _window(col, tab="Video")
    out, downscale = w.video_output["horizontal"]
    w.show()
    app.processEvents()
    assert not out.isVisible()  # an expert row while it's the canvas size
    w.expert.setChecked(True)
    app.processEvents()
    assert out.isVisible() and out.itemText(0).startswith("Same as the Canvas (1920×1080)")
    out.setCurrentIndex(out.findData(720))
    assert out.currentText() == "1280×720" and downscale.isEnabled()
    downscale.setCurrentIndex(downscale.findData("lanczos"))
    assert w.apply()
    assert col.canvases[0].output_short_side == 720 and col.canvases[0].downscale == "lanczos"
    assert col.canvases[0].output_size() == (1280, 720)
    w.close()
    w = _window(col, tab="Video")
    w.show()
    app.processEvents()
    assert w.video_output["horizontal"][0].isVisible()  # set to something: shown without expert
    w.close()


def test_file_names_live_with_recording(app):
    from datetime import datetime

    from PySide6.QtCore import QSettings

    from sprigcast.output import naming

    w = _window(_collection(), tab="Advanced")
    assert w.current_tab() == "App"
    names = w.recording_cards
    assert names.name_rows[0].isHidden()  # expert
    names.filename.setText("{date} live")
    assert names.filename.toolTip().startswith("2026-11-14 live horizontal 19-30-05.mkv")
    names.replay_prefix.setText("Clip")
    try:
        assert w.apply()
        assert naming.recording_name("vertical", datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02 live vertical 03-04-05"
        assert naming.replay_name("vertical", datetime(2026, 1, 2, 3, 4, 5)).startswith("Clip 2026-01-02")
    finally:
        naming.set_patterns()
        for key in ("advanced/filename", "advanced/replay_prefix"):
            QSettings().remove(key)


def test_restart_bar_shows_while_canvas_changes_wait(app):
    w = _window(_collection(), tab="Video")
    w.show()
    app.processEvents()
    assert not w.restart_button.isVisible()
    w.video_fields["horizontal"][1].setValue(1280)
    restarts = []
    w.restart_requested.connect(lambda: restarts.append(1))
    assert w.apply()
    app.processEvents()
    assert w.restart_button.isVisible() and "restart" in w.restart_note.text()
    w.restart_button.click()
    assert restarts == [1]


def test_restart_command_keeps_arguments_but_not_safe_mode():
    import sys

    from sprigcast.app.main import restart_command

    assert restart_command(["SprigCast.exe", "--minimized", "--safe-mode"], frozen=True) == [
        sys.executable, "--minimized"]
    assert restart_command(["run.py", "--safe-mode"], frozen=False, launcher="", mac_app="") == [
        sys.executable, "run.py"]


def test_a_restart_goes_through_the_download_s_own_launcher(tmp_path):
    """Ubuntu test PC, build 25, row 120: Restart now closed SprigCast and nothing came back. The Linux download
    starts through its SprigCast script and a Mac's through SprigCast.app, so a restart does too."""
    from sprigcast.app.main import restart_command

    script = tmp_path / "SprigCast"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    main_py = "/x/SprigCast/python/lib/python3.12/site-packages/sprigcast/app/main.py"
    assert restart_command([main_py, "--minimized", "--safe-mode"], frozen=False, launcher=str(script)) == [
        str(script), "--minimized"]
    assert restart_command([main_py], frozen=False, launcher="", mac_app="/Applications/SprigCast.app") == [
        "/usr/bin/open", "-n", "/Applications/SprigCast.app"]
    assert restart_command([main_py, "--minimized"], frozen=False, launcher="", mac_app="/A/SprigCast.app") == [
        "/usr/bin/open", "-n", "/A/SprigCast.app", "--args", "--minimized"]
    script.chmod(0o644)  # not a program (moved or broken): the Python that runs now, as before
    assert restart_command([main_py], frozen=False, launcher=str(script), mac_app="")[1:] == [main_py]


def test_repot_lives_with_the_recording_file_type(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app.recording_dialog import REPOT, REPOT_DELETE, repot_choice

    w = _window(_collection(), tab="Recording")
    page = w.recording_page
    page.container.setCurrentIndex(page.container.findData("mkv"))
    assert page.repot_row.isEnabled() and page.repot_delete_row.isHidden()
    page.repot.setChecked(True)
    assert not page.repot_delete_row.isHidden()
    page.repot_delete.setChecked(True)
    page.container.setCurrentIndex(page.container.findData("mp4"))
    assert not page.repot_row.isEnabled()  # an MP4 recording needs no repotting
    page.container.setCurrentIndex(page.container.findData("mkv"))
    try:
        assert w.apply()
        assert repot_choice() == (True, True)
    finally:
        for key in (REPOT, REPOT_DELETE):
            QSettings().remove(key)


def test_hotkeys_page_cards_search_and_sound_keys(app):
    from PySide6.QtGui import QKeySequence

    from sprigcast.app.hotkeys import MUTE_ALL, SOUND_PREFIX, TOGGLE_CLIPS, TOGGLE_MODE, sections

    col = _collection()
    titles = [t for t, _ in sections(col)]
    assert titles[:2] == ["Going live", "Clips and screenshots"] and "Sound" in titles and "SprigCast" in titles
    w = _window(col, tab="Hotkeys")
    page = w.hotkeys_page
    page.finish()
    for action in (TOGGLE_CLIPS, TOGGLE_MODE, MUTE_ALL, f"{SOUND_PREFIX}mic-1:toggle"):
        assert action in page.edits
    page.search.setText("mic mute")
    shown = [action for r in page.rows if not r.isHidden() for action in r.edits]
    assert shown and all(a.startswith(SOUND_PREFIX + "mic-1") for a in shown)
    page.edits[f"{SOUND_PREFIX}mic-1:toggle"].setKeySequence(QKeySequence("Ctrl+M"))
    assert page.count.text() == "1 Key Set"
    w.save_button.click()
    assert w.result() and col.hotkeys == {f"{SOUND_PREFIX}mic-1:toggle": "Ctrl+M"}


def test_virtual_camera_tab(app, monkeypatch):
    from sprigcast.app.output_page import camera_wanted
    from sprigcast.output import virtualcam

    # Pretend this PC can't have the camera, whatever it really is (CI, Windows 10, a Windows 11 dev copy).
    monkeypatch.setattr(virtualcam, "supported", lambda: (False, "The SprigCast camera needs Windows 11."))
    w = _window(_collection(), tab="Camera")
    tab = w.camera_tab
    assert w.current_tab() == "Canvas" and tab.title() == "SprigCast Camera"
    assert not tab.needs_row.isHidden() and "Windows 11" in tab.needs_row.toolTip()
    assert not tab.setup.isVisible() and not tab.on.isEnabled()
    tab.on.setEnabled(True)
    tab.on.setChecked(True)
    assert w.apply() and camera_wanted()


def test_only_the_shown_page_is_made_before_the_window_opens(app, monkeypatch):
    """Making every page before showing anything held the window 2.4 s on the PC (2026-11-16)."""
    from sprigcast.app import settings_window
    from sprigcast.app.settings_window import TABS

    made = []
    real = settings_window.SettingsWindow.ensure
    monkeypatch.setattr(settings_window.SettingsWindow, "ensure",
                        lambda self, name: (name not in self._built and made.append((self, name)), real(self, name))[1])
    w = _window(_collection(), tab="Appearance")  # (the page's name before 0.7)
    made[:] = [name for who, name in made if who is w]
    assert made == ["Look"] and w.current_tab() == "Look"
    for _ in range(len(TABS) * 3):  # the others wait for their tab: making them all held SprigCast up while live
        app.processEvents()
    made[:] = [entry if isinstance(entry, str) else entry[1] for entry in made
               if isinstance(entry, str) or entry[0] is w]
    assert made == ["Look"] and w._built == {"Look"}
    w.tabs.setCurrentRow(TABS.index("Connections"))
    assert w.stack.currentIndex() == TABS.index("Connections")
    w.open_tab("Connections/Remote Control")
    from sprigcast.app.connections_page import ConnectionsPage

    assert w.stack.currentWidget().findChild(ConnectionsPage) is not None


def test_apply_and_attributes_make_pages_not_made_yet(app):

    w = _window(_collection())
    assert w._built == {"App"}
    assert w.stream_page is not None and w._built == {"App", "Going Live"}  # only the page asked for
    assert w.apply() and w._built == {"App", "Going Live"}  # Save writes the pages made, makes no others
    assert w.confirm_stream is not None and w._built == {"App", "Going Live"}  # Going Live's own: nothing more made


def test_sound_opens_its_own_window_from_settings(app):
    """0.7: Sound is Tools → Sound. (12-29) Settings has a Sound page too: its everyday cards, each head opening the
    window's own page over Settings. The window's page names still open the window."""
    w = _window(_collection())
    asked = []
    w.on_sound = lambda settings, page: asked.append((settings is w, page))
    before = w.current_tab()
    for where in ("Sound/Devices", "Audio/Sounds", "Sound/Ducking"):
        w.open_tab(where)
    assert asked == [(True, "devices"), (True, "sounds"), (True, "ducking")] and w.current_tab() == before
    for name in ("Audio", "Sound"):
        w.open_tab("App")
        w.open_tab(name)
        assert w.current_tab() == "Sound" and len(asked) == 3
    w.open_tab("App")
    w.find("App Split")
    assert w.current_tab() == "Sound" and len(asked) == 3


def test_general_ends_with_clear_all_my_data(app):
    w = _window(_collection())
    asked = []
    w.on_clear_data = asked.append
    w.clear_data_button.click()
    assert asked == [w] and w.clear_data_button.text() == "Clear"


def test_save_leaves_pages_never_opened_as_they_were(app):
    """Only General was opened: Save writes General and leaves the canvases, places and sound untouched."""
    from sprigcast.app.settings_window import CONFIRM_STREAM

    col = _collection()
    before = [(c.width, c.height, c.fps, c.enabled) for c in col.canvases]
    w = _window(col)
    w.confirm_stream.setChecked(not w.confirm_stream.isChecked())
    assert w.apply() and w._built == {"App", "Going Live"}  # (0.8) Ask Me First lives on Going Live
    assert QSettings().value(CONFIRM_STREAM, type=bool) == w.confirm_stream.isChecked()
    assert [(c.width, c.height, c.fps, c.enabled) for c in col.canvases] == before


def test_the_window_shows_first_and_its_page_fills_in_just_after(app):
    """PC 2026-11-18: clicking a destination took 352 ms to show anything (the Stream page made before the window).
    Opened from the app, the window is up at once and the page is made a moment later; asks for the page
    (pick this place) wait for it."""
    import time

    col = _collection()
    w = _window(col, tab="Stream", fill_after_show=True)
    picked = []
    w.soon(lambda: picked.append(w.current_tab()))
    assert "Going Live" not in w._built and w.current_tab() == "Going Live" and not picked
    w.show()
    deadline = time.monotonic() + 3
    while "Going Live" not in w._built and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert "Going Live" in w._built and picked == ["Going Live"]
    w.soon(lambda: picked.append("now"))  # made already: straight away
    assert picked[-1] == "now"
    w.close()


def test_a_window_closed_before_its_page_fills_makes_nothing(app):
    w = _window(_collection(), tab="Audio", fill_after_show=True)
    w.show()
    w.reject()
    w._fill()
    assert not w._built


def test_a_page_picked_before_the_window_fills_in_stays_picked(app):
    """PC 2026-11-18 (blooms switching every 15 s): the first Settings window wouldn't switch pages. A page picked
    before the window had filled in its first page was taken back to General when that fill came."""
    import time

    w = _window(_collection(), tab="General", fill_after_show=True)
    w.show()
    w.tabs.setCurrentRow(TABS.index("Connections"))  # before the fill's timer
    deadline = time.monotonic() + 3
    while (w._fill_tab is not None or w._slices) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert w.current_tab() == "Connections" and w.stack.currentIndex() == TABS.index("Connections")
    assert not w._stand_in(TABS.index("Connections"))
    w.close()


def test_a_picked_page_waiting_on_held_back_timers_is_put_in_anyway(app, caplog):
    """Its parts wait on timers a busy UI can hold back (or a part can fail): the picked page still shows."""
    w = _window(_collection(), tab="General")
    w.show()
    app.processEvents()
    w._slice(lambda: 1 / 0)  # a part that fails never stops the parts after it
    w._flush_slices()
    w.ensure("Connections")  # made, waiting to be put in
    w._slices.insert(0, w._slices.pop())  # (as a slice that never got its tick)
    w.tabs.setCurrentRow(TABS.index("Connections"))
    assert w._stand_in(TABS.index("Connections"))
    w._make_sure_shown(TABS.index("Connections"))
    assert not w._stand_in(TABS.index("Connections")) and w.stack.currentIndex() == TABS.index("Connections")
    w.close()


def test_going_live_is_made_in_parts_and_shows_whole(app):
    """Dew, build 12: made at once (and ahead of time, 18 s after each start) it held everything 0.4 s, the stream too."""
    w = _window(_collection(), tab="Stream", fill_after_show=True)
    w.show()
    w._fill()
    row = TABS.index("Going Live")
    assert "place_grid" not in w.__dict__ and len(w._slices) == 4 and w._stand_in(row)
    w._next_slice()
    w._next_slice()
    assert "stream_quality" in w.__dict__ and "live_cards" not in w.__dict__ and w._stand_in(row)  # nothing half made
    w.set_expert(True)  # asked for in between: all of it now
    assert w.live_cards.isVisible() and not w._stand_in(row) and not w._slices
    w.set_expert(False)
    w.close()

    w = _window(_collection(), tab="Stream", fill_after_show=True)
    w.show()
    w._fill()
    w.open_tab("Stream/Delay")  # its card, asked for while the page waits for its parts
    assert w._subs
    w._flush_slices()
    assert not w._subs and w.live_cards.card("Delay") is not None
    w.close()

    w = _window(_collection(), tab="Stream", fill_after_show=True)
    w.show()
    w._fill()
    w._to_places()
    assert w.live_cards.isVisible() and not w._slices
    w.close()


def test_a_box_of_going_live_asked_for_before_the_page_is_there(app):
    """My Setup's destination switch asks for the page's list: its parts are made then, not a tick later."""
    for name in ("stream_page", "place_grid", "stream_quality", "live_cards", "confirm_go_live", "delay_on"):
        w = _window(_collection(), tab="My Setup")
        w.show()
        assert getattr(w, name) is not None, name
        w.close()


def test_performances_question_about_this_pc_goes_with_its_page(app, monkeypatch):
    """Dew, build 12: closed before the answer came, its timer wrote on a label that was gone."""
    import shiboken6
    from PySide6.QtCore import QTimer

    from sprigcast.app import lowend
    from sprigcast.core import workers

    jobs = []
    monkeypatch.setattr(lowend, "stored_tier", lambda: "")
    monkeypatch.setattr(workers, "run", lambda job, **_k: jobs.append(job))
    w = _window(_collection(), tab="Performance")
    label = w.tier
    polls = label.findChildren(QTimer)
    assert len(polls) == 1 and polls[0].isActive() and jobs
    shiboken6.delete(label)
    assert not shiboken6.isValid(polls[0])
    w.close()


def test_settings_is_never_made_ahead_of_time():
    from pathlib import Path

    from sprigcast.app import main, main_window

    assert not hasattr(main_window.MainWindow, "warm_settings")
    assert "warm_settings" not in Path(main.__file__).read_text(encoding="utf-8")


def test_hotkey_cards_are_made_a_tick_apart_and_saving_early_keeps_them_all(app):
    """Made all at once (each row with a style sheet of its own) the list held the window 427 ms on the PC."""
    import time

    from PySide6.QtGui import QKeySequence

    from sprigcast.app.hotkeys import sections
    from sprigcast.app.hotkeys_dialog import HotkeysPage

    col = _collection()
    total = len(sections(col))
    assert total > 2
    page = HotkeysPage(col, cards_later=True)
    assert len(page.cards) == 1 and not next(iter(page.edits.values())).styleSheet()
    done = []
    page.on_done = lambda: done.append(len(page.cards))
    end = time.monotonic() + 5
    while not done and time.monotonic() < end:
        app.processEvents()
    assert done == [total]

    w = _window(col, tab="Hotkeys", fill_after_show=True)
    w.show()
    w._fill()
    page = w.hotkeys_page
    assert len(page.cards) < total
    first = next(iter(page.edits))
    page.edits[first].setKeySequence(QKeySequence("Ctrl+Alt+9"))
    w.save_button.click()  # before the other cards are made: they're made then, and nothing is lost
    assert len(page.cards) == total and w.result() and col.hotkeys == {first: "Ctrl+Alt+9"}


def test_plugin_store_window_shows_first_and_fills_after(app):
    """Made before it showed, the store held the window 94 ms on the PC while live."""
    from sprigcast.app.plugin_store_page import PluginStoreWindow
    from sprigcast.plugins import PluginReport

    w = PluginStoreWindow(None, PluginReport(), None, _collection(), fill_after_show=True)
    assert "store" not in w.__dict__
    seen = []
    w.changed.connect(lambda: seen.append(1))
    w._fill()
    w.store.changed.emit()
    assert seen == [1] and "slide_show" in w.store.rows


def test_plugin_store_reads_its_files_off_the_window_thread(app, monkeypatch):
    """A file read per plugin on the window's thread was 113-167 ms of the open on the PC while live."""
    import sys
    import threading
    import time

    from sprigcast import plugin_store
    from sprigcast.app.plugin_store_page import PluginStoreWindow
    from sprigcast.plugins import PluginReport

    threads = []
    real = plugin_store.installed_version

    def counted(d, pid):
        # Only the store window's own reads: a window left by an earlier test can check its garden's plugins
        # (plugin_store.needed) on the main thread while this one waits, which isn't this window's read.
        if sys._getframe(1).f_code.co_filename.endswith("plugin_store_page.py"):
            threads.append(threading.current_thread())
        return real(d, pid)

    monkeypatch.setattr(plugin_store, "installed_version", counted)
    w = PluginStoreWindow(None, PluginReport(), None, _collection(), fill_after_show=True)
    w.show()
    end = time.monotonic() + 5
    while "store" not in w.__dict__ and time.monotonic() < end:
        app.processEvents()
    w.store.finish()
    assert "slide_show" in w.store.rows and w.store.rows["slide_show"].button.text() == "Add"
    assert threads and threading.main_thread() not in threads
    w.close()


def test_the_recording_page_shows_its_boxes(app):
    """Its tabs were taken out and put back in scroll areas, and taking a tab out hides its page: the Recording
    page was blank (found going over Settings, 2026-11-19)."""
    w = _window(_collection(), tab="Recording")
    w.resize(1000, 760)
    w.show()
    w._flush_slices()
    app.processEvents()
    assert w.recording_page.container.isVisible() and w.recording_page.container.height() > 20
    w.open_tab("Recording/Quality")
    app.processEvents()
    assert w.recording_cards.same_as_stream.isVisible()
    w.close()


def test_sections_are_bold_titles_over_a_hairline_and_fields_with_an_edge(app):
    from sprigcast.app import theme
    from sprigcast.app.settings_window import SECTION_TITLE_PX, window_style

    style = window_style()  # (0.8 flat) no section cards: a bold title over one hairline, flat rows under it
    assert f"border-top: 1px solid {theme.PANE_LINE}" in style and theme.FIELD_EDGE in style
    assert theme.LABEL in style and f"font-size: {SECTION_TITLE_PX}px" in style
    assert theme.nature_pictures()["section_leaf"] not in style  # V1: bold titles, no leaf


def test_form_labels_sit_level_with_their_boxes(app):
    from sprigcast.app.settings_parts import CardRow

    w = _window(_collection(), tab="General")
    w.resize(1000, 760)
    w.show()
    w.ensure_all()
    app.processEvents()
    checked = 0
    for page in ("General/Startup", "General/Going Live", "Recording/Where", "Recording/Quality", "Video/This PC"):
        w.open_tab(page)
        app.processEvents()
        for row in w.stack.currentWidget().findChildren(CardRow):
            if not row.isVisible() or row.control is None or not row.label.isVisible() or row.control.height() > 48:
                continue
            if row.sub.isVisible() or row.control is row.layout().itemAt(0).widget():
                continue  # (words under the name, or a ring before it)
            middle = row.label.mapTo(row, row.label.rect().center()).y()
            assert abs(middle - row.control.mapTo(row, row.control.rect().center()).y()) <= 2, row.label.text()
            checked += 1
    assert checked >= 5
    w.close()


def test_a_card_s_controls_share_one_right_edge(app):
    w = _window(_collection(), tab="Recording")
    w.resize(1000, 760)
    w.show()
    w._flush_slices()
    app.processEvents()
    for card in (w.recording_page.files_card, w.recording_page.picture_card, w.recording_cards.clips):
        rights = {row.control.mapTo(card, row.control.rect().topRight()).x() for row in card.rows
                  if row.isVisible() and row.control is not None}
        assert max(rights) - min(rights) <= 2, card.title()
    w.close()


def test_accounts_is_gone_and_old_links_land_on_stream_places(app):
    w = _window(_collection(), tab="Accounts")
    w.show()
    w.ensure_all()
    app.processEvents()
    assert "Accounts" not in TABS and w.current_tab() == "Going Live"
    w.close()


def test_quality_tab_quick_picks_places_and_delay(app):
    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs = [Output(id="t", type="stream", service="twitch", canvas="horizontal", enabled=True,
                          bitrate_kbps=6000, auto_bitrate=True),
                   Output(id="y", type="stream", service="youtube", canvas="vertical", enabled=True, bitrate_kbps=4500,
                          auto_bitrate=False),
                   Output(id="k", type="stream", service="kick", canvas="horizontal", enabled=False)]
    w = _window(col, tab="Stream/Quality")
    w.show()
    app.processEvents()
    q = w.stream_quality
    f = q.stream_form
    f.quick.buttons["lighter"].click()  # Faster
    assert f.quality.currentData() == "lighter" and f.values().preset == "p3"
    from sprigcast.app.going_live_cards import upload_words

    assert "10.8" in upload_words(w.stream_page.outputs, q.audio_kbps())[0]  # 6000 + 4500 + 2 × 160 audio
    q.audio_quick.buttons[192].click()
    assert f.load_row.isHidden()  # no reading off air
    w.stream_page.outputs[1].enabled = False  # a change not saved yet counts too
    assert "10.8" not in upload_words(w.stream_page.outputs, q.audio_kbps())[0]
    w.delay_on.setChecked(True)
    w.stream_delay.setValue(30)
    assert w.apply()
    from sprigcast.app.output_page import stream_delay

    assert col.stream_encoder.audio_kbps == 192 and stream_delay() == 30
    f.set_room(40.0, True, "Encoder 40% busy · room for about 2 more")
    assert not f.load_row.isHidden() and f.load_bar.value() == 40
    w.close()


def test_the_encoder_s_own_settings_are_a_card_with_expert(app):
    w = _window(_collection(), tab="Stream/Quality")
    w.show()
    app.processEvents()
    f = w.stream_quality.stream_form
    assert f.fine.title() == "Expert Picture" and not f.fine.isVisible()
    w.expert.setChecked(True)
    app.processEvents()
    assert f.fine.isVisible() and f.rate_control.isVisible() and f.fine.isAncestorOf(f.rate_control)
    assert not f.audio.isVisible()  # the stream's sound bitrate is in Expert Sound
    assert w.stream_quality.sound.isVisible()
    assert w.recording_cards.record_form.fine.title() == "Expert Picture"
    w.close()


def test_general_going_live_snapping_popouts_and_privacy_are_saved(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app import privacy, projector
    from sprigcast.app.preview import snap_settings
    from sprigcast.app.settings_window import CONFIRM_GO_LIVE, KEEP_RECORDING, REPLAY_ON_LIVE

    w = _window(_collection(), tab="General")
    w.ensure_all()
    from sprigcast.app.settings_cards import SetCard

    titles = [b.title() for b in w.findChildren(SetCard)]
    for title in ("Ask Me First", "Also Start", "Snapping", "Projectors", "Screen Capture"):
        assert title in titles
    assert not w.confirm_go_live.isChecked() and w.snap_on.isChecked() and w.projector_hide_pointer.isChecked()
    w.confirm_go_live.setChecked(True)
    w.keep_recording.setChecked(True)
    w.replay_on_live.setChecked(True)
    w.snap_distance.setValue(20)
    w.snap_to["center"].setChecked(False)
    w.snap_on.setChecked(False)
    assert not w.snap_distance.isEnabled()
    assert not w.show_overflow.isChecked()  # off until asked for
    w.show_overflow.setChecked(True)
    w.projector_on_top.setChecked(True)
    w.projector_hide_pointer.setChecked(False)
    w.hide_from_capture.setChecked(True)
    assert w.apply()
    q = QSettings()
    from sprigcast.app.preview import show_overflow_setting

    assert show_overflow_setting()
    assert q.value(CONFIRM_GO_LIVE, type=bool) and q.value(KEEP_RECORDING, type=bool) and q.value(REPLAY_ON_LIVE, type=bool)
    snap = snap_settings()
    assert not snap["enabled"] and snap["distance"] == 20.0 and not snap["center"] and snap["edges"]
    assert projector.on_top() and not projector.hide_pointer() and privacy.hidden()
    w.close()


def test_privacy_does_nothing_off_windows(app, monkeypatch):
    import sys

    from sprigcast.app import privacy

    monkeypatch.setattr(sys, "platform", "linux")
    assert not privacy.supported() and not privacy.apply_to(object(), True)


def test_appearance_page_saves_text_size_and_colors_and_asks_for_a_restart(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app import theme
    from sprigcast.app.settings_window import appearance_waiting

    w = _window(_collection(), tab="Look")
    w.show()
    app.processEvents()
    assert w.current_tab() == "Look" and w.text_size.value() == "normal" and w.color_preset.value() == "default"
    assert not appearance_waiting() and not w.restart_note.isVisible()
    w.color_preset.buttons["colorblind"].click()
    assert w.color_preview.colors["ACCENT"] == theme.PRESET_COLORS["colorblind"]["ACCENT"]
    w.text_size.buttons["large"].click()
    assert w.apply()
    q = QSettings()
    assert q.value(theme.COLORS_KEY) == "colorblind" and q.value(theme.TEXT_SIZE_KEY) == "large"
    assert theme.chosen_colors() == "colorblind" and theme.colors_in_use == "default"  # drawn after a restart
    assert w.restart_note.isVisible() and "restart" in w.restart_note.text()
    w.close()


def test_color_presets_only_change_known_theme_names():
    from sprigcast.app import theme

    for name, changes in theme.PRESET_COLORS.items():
        assert name in theme.COLOR_PRESETS
        for key, value in changes.items():
            assert hasattr(theme, key) and value.startswith("#") and len(value) == 7
    assert set(theme.preset_colors("contrast")) == {"ACCENT", "WARN", "BAD"}


def test_quality_made_but_not_yet_in_its_tab_goes_with_the_window(app):
    """Full test runs, 2026-11-19: the warm-up Settings went between Quality being made and being put in its tab,
    and Quality stayed behind as a window of its own."""
    w = _window(_collection(), tab="Stream")
    w.show()
    app.processEvents()
    while w._slices and "stream_quality" not in w.__dict__:
        w._slices.pop(0)()  # the part that makes Quality; putting it in its tab still waits
    quality = w.stream_quality
    for card in (quality.card, quality.sound, quality.stream_form.fine):
        assert card.window() is w or not card.isVisible(), card.title()
    w.close()


def test_canvas_cards_pick_a_size_and_a_frame_rate(app):
    """Settings redesign (2026-11-19): a card per canvas with its shape, a size list and 30 / 60 quick picks."""
    col = _collection()
    w = _window(col, tab="Video")
    w.show()
    app.processEvents()
    enabled, width, height, fps = w.video_fields["horizontal"]
    size, tiles = w.video_sizes["horizontal"], w.video_tiles["horizontal"]
    assert size.currentText() == "1920×1080 (1080p)" and not width.isVisible()
    assert [t.isChecked() for t in tiles.values()] == [True, False]  # 1080p, 720p
    assert [f for f, b in fps.buttons.items() if not b.isHidden()] == sorted({30, 60, fps.value()})
    size.setCurrentIndex(size.findText("1280×720 (720p)"))
    assert (width.value(), height.value()) == (1280, 720) and [t.isChecked() for t in tiles.values()] == [False, True]
    assert [size.itemText(i) for i in range(size.count())] == [
        "1280×720 (720p)", "1366×768", "1600×900", "1920×1080 (1080p)", "2048×1152",
        "2560×1440 (1440p)"]  # 720p to 1440p, nothing of your own
    fps.buttons[30].click()
    assert fps.currentData() == 30
    tiles["1920x1080"].click()
    assert size.currentText() == "1920×1080 (1080p)" and width.value() == 1920
    other = w.video_other_fps["horizontal"]
    assert other.isVisible()  # the rarer frame rates
    other.setCurrentIndex(other.findData(50))
    assert fps.currentData() == 50 and not fps.buttons[50].isHidden() and other.currentIndex() == 0
    assert w.video_sizes["vertical"].currentText() == "1080×1920 (1080p)"
    w.close()


def test_a_canvas_size_outside_720p_to_1440p_comes_back_to_1080p(app):
    """Canvases are 720p, 1080p or 1440p, 1080p by default (user, 2026-11-20): 4K or a size of your own
    shows as 1080p and is saved so."""
    col = _collection()
    col.canvases[0].width, col.canvases[0].height = 3840, 2160
    col.canvases[1].width, col.canvases[1].height = 1000, 1700
    w = _window(col, tab="Video")
    w.show()
    app.processEvents()
    assert w.video_sizes["horizontal"].currentText() == "1920×1080 (1080p)"
    assert w.video_sizes["vertical"].currentText() == "1080×1920 (1080p)"
    assert not w.video_fields["horizontal"][1].isVisible()
    from sprigcast.app.settings_window import pending_video

    assert w.apply()
    assert pending_video()["horizontal"]["width"] == 1920 and pending_video()["vertical"]["height"] == 1920
    w.close()


def test_one_scaling_for_every_canvas_only_changes_them_when_it_is_changed(app):
    col = _collection()
    col.canvases[0].downscale, col.canvases[1].downscale = "bicubic", "lanczos"
    w = _window(col, tab="Video")
    w.show()
    app.processEvents()
    assert not w.scaling_card.isVisible()  # Sent out at is for experts while everything goes out at canvas size
    assert w.apply()
    assert [c.downscale for c in col.canvases[:2]] == ["bicubic", "lanczos"]  # untouched: each keeps its own
    w.expert.setChecked(True)
    app.processEvents()
    assert w.scaling_card.isVisible() and w.scaling_card.title() == "Expert Scaling"
    w.scaling.setCurrentIndex(w.scaling.findData("bilinear"))
    assert w.apply()
    assert [c.downscale for c in col.canvases[:2]] == ["bilinear", "bilinear"]
    w.close()


def test_themes_turn_the_hue_and_keep_everything_as_readable():
    from sprigcast.app import theme

    canopy = theme.palette("slothbloom")
    assert canopy["ACCENT"] == "#4fd88f" and canopy["BG"] == "#0a0e0c"  # Night Canopy is untouched
    pairs = [("TEXT", "BG"), ("ACCENT_TEXT", "ACCENT"), ("BUTTON_EDGE", "PANEL"), ("LABEL", "SECTION"),
             ("FIELD_EDGE", "SECTION"), ("SELECT_TEXT", "SELECT_BG"), ("MUTED", "PANEL")]
    for name in theme.THEME_LOOKS:
        assert name in theme.THEMES and name in theme.THEME_ABOUT
        colors = theme.palette(name)
        assert set(colors) == set(canopy)
        for kept in ("LIVE", "LIVE_HOVER", "LIVE_EDGE"):  # pink is for Live, in every theme and mode
            assert colors[kept] == canopy[kept], (name, kept)
        if theme.mode_of(name) == "light":
            continue  # their own floors: test_light_themes_are_their_own_list_and_read_well
        for kept in ("WARN", "BAD"):  # warnings never move
            assert colors[kept] == canopy[kept], (name, kept)
        for a, b in pairs:
            assert abs(theme.contrast(colors[a], colors[b]) - theme.contrast(canopy[a], canopy[b])) < 0.25, (name, a, b)
    assert theme.palette("moonlit")["ACCENT"] != canopy["ACCENT"] and theme.palette("stone")["ACCENT"] == canopy["ACCENT"]
    assert theme.palette("moonlit", "colorblind")["ACCENT"] == theme.PRESET_COLORS["colorblind"]["ACCENT"]


def test_light_themes_are_their_own_list_and_read_well():
    """User 2026-11-28: a Light / Dark switch, each with its own themes that never overlap; and "need better
    contrast to tell things apart so it does not just blend into one ... for both dark and light"."""
    from sprigcast.app import theme

    light = [name for name in theme.THEME_LOOKS if theme.mode_of(name) == "light"]
    dark = [name for name in theme.THEMES if theme.mode_of(name) == "dark"]
    assert len(light) == 5 and "slothbloom" in dark and not set(light) & set(dark)
    assert set(light) | set(dark) | {"system"} == set(theme.THEMES)
    assert theme.mode_of("system") == "light"  # Windows' own pale look is listed with the light ones
    text = [("TEXT", "BG"), ("TEXT", "PANEL"), ("TEXT", "RAISED"), ("MUTED", "PANEL"), ("MUTED", "RAISED"),
            ("MUTED", "BG"), ("LABEL", "SECTION"), ("ACCENT_TEXT", "ACCENT"), ("ACCENT_TEXT", "ACCENT_HOVER"),
            ("ACCENT", "PANEL"), ("WARN", "PANEL"), ("BAD", "PANEL"), ("INFO", "PANEL"), ("SELECT_TEXT", "SELECT_BG")]
    for name in light:
        colors = theme.palette(name)
        assert theme.luminance(colors["PANEL"]) > 0.6 > 0.2 > theme.luminance(colors["TEXT"]), name  # (a soft panel, not white: user 2026-12-02)
        for a, b in text:
            assert theme.contrast(colors[a], colors[b]) >= 4.5, (name, a, b, theme.contrast(colors[a], colors[b]))
        assert theme.contrast(colors["FIELD_EDGE"], colors["FIELD"]) >= 3.0, name
        # A card never blends into the window, nor a strip into its card: an edge both can be told from.
        assert theme.contrast(colors["CARD_EDGE"], colors["PANEL"]) >= 1.9, name
        assert theme.contrast(colors["CARD_EDGE"], colors["BG"]) >= 1.5, name
        assert theme.contrast(colors["ACCENT"], "#000000") > 2.5, name  # a color, never near black
    for name in dark:
        colors = theme.palette(name)
        assert theme.contrast(colors["CARD_EDGE"], colors["PANEL"]) >= 1.5, name
        assert theme.contrast(colors["CARD_EDGE"], colors["BG"]) >= 1.7, name


def test_appearance_picks_a_theme_from_its_tile_and_previews_it(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app import theme
    from sprigcast.app.settings_window import appearance_waiting

    w = _window(_collection(), tab="Look")
    w.show()
    app.processEvents()
    assert set(w.theme_tiles) == set(theme.THEMES) and w.theme_tiles["slothbloom"].isChecked()
    assert not w.theme.isVisibleTo(w)  # the tiles are how you pick
    w.theme_tiles["orchid"].click()
    assert w.theme.currentData() == "orchid" and w.color_preview.theme_name == "orchid"
    assert w.color_preview.colors["ACCENT"] == theme.palette("orchid")["ACCENT"]
    w.text_size.buttons["large"].click()
    assert w.color_preview.text_size == "large"
    w.color_preview.grab()  # paints
    w.theme_tiles["system"].grab()
    assert w.apply()
    assert QSettings().value(theme.THEME_KEY) == "orchid" and theme.theme_in_use == "slothbloom"
    assert appearance_waiting() and w.restart_note.isVisible() and "Theme" in w.restart_note.text()
    w.close()


def test_appearance_switches_between_the_light_and_the_dark_themes(app):
    """User 2026-11-28: "a light and dark mode switch in appearance that shows light mode themes when on and dark
    mode themes when switched so each have separate theme list and never overlaps"."""
    from PySide6.QtCore import QSettings

    from sprigcast.app import theme

    w = _window(_collection(), tab="Look")
    w.show()
    app.processEvents()

    def showing():
        return {key for key, tile in w.theme_tiles.items() if tile.isVisibleTo(w)}

    dark = {key for key in theme.THEMES if theme.mode_of(key) == "dark"}
    light = set(theme.THEMES) - dark
    assert w.theme_mode.value() == "dark" and showing() == dark
    w.theme_tiles["orchid"].click()
    w.theme_mode.buttons["light"].click()
    app.processEvents()
    assert showing() == light and theme.mode_of(w.theme.currentData()) == "light"  # a light theme is picked
    assert w.color_preview.theme_name == w.theme.currentData()
    w.theme_tiles["meadow"].click()
    w.theme_mode.buttons["dark"].click()
    app.processEvents()
    assert showing() == dark and w.theme.currentData() == "orchid"  # the one last picked in Dark
    w.theme_mode.buttons["light"].click()
    assert w.theme.currentData() == "meadow"
    assert w.apply() and QSettings().value(theme.THEME_KEY) == "meadow"
    w.close()
    again = _window(_collection(), tab="Look")  # opens on the list the saved theme is in
    again.show()
    app.processEvents()
    assert again.theme_mode.value() == "light" and again.theme_tiles["meadow"].isChecked()
    again.close()


def test_saving_settings_keeps_a_frame_rate_optimize_queued(app):
    """PC 2026-11-19: Optimize queued the horizontal canvas for 30 fps and it never arrived. Saving Settings,
    from any page, is not what drops it."""
    from PySide6.QtCore import QSettings

    from sprigcast.app import lowend
    from sprigcast.app.settings_window import PENDING_VIDEO, apply_pending_video, pending_video

    QSettings().remove(PENDING_VIDEO)
    try:
        lowend.store_fps({"horizontal": 30})
        col = _collection()
        for tab in ("Video", "Stream", "General", "Video"):
            w = _window(col, tab=tab)
            w.show()
            app.processEvents()
            assert w.apply()
            w.close()
            assert pending_video()["horizontal"]["fps"] == 30, tab
        assert apply_pending_video(col) and col.canvases[0].fps == 30
    finally:
        QSettings().remove(PENDING_VIDEO)


def test_looking_for_the_main_window_never_makes_settings_pages(app):
    """PC 2026-11-19 (build 44677899228): opening Settings held the scene 1.1 to 1.2 s. The pop-up helper asked
    every open window hasattr(window, "request_close"); Settings answers an unknown name by making its pages,
    so all of them were made at once."""
    from sprigcast.app import modal
    from sprigcast.app.settings_window import TABS

    w = _window(_collection(), tab="General", fill_after_show=True)
    w.show()
    try:
        before = set(w._built)
        assert len(before) < len(TABS)
        assert modal._main_window() is not w
        assert set(w._built) == before
    finally:
        w.close()


def test_theme_tiles_work_their_colors_out_once(app, monkeypatch):
    from sprigcast.app import look_preview, theme

    look_preview._palettes.clear()
    calls = []
    real = theme.palette
    monkeypatch.setattr(theme, "palette", lambda *a: calls.append(a) or real(*a))
    first = look_preview.colors_for("slothbloom")
    first["BG"] = "#000000"  # a copy: changing it never reaches the next asker
    assert look_preview.colors_for("slothbloom")["BG"] != "#000000" and len(calls) == 1


def test_appearance_choices_are_told_apart_by_screen_readers(app):
    """PC accessibility check 2026-11-20: all six theme tiles were announced as "Theme", and the Colors choices
    as check boxes that couldn't be switched off."""
    from PySide6.QtGui import QAccessible

    from sprigcast.app.segmented import Segmented
    from sprigcast.app.theme import THEMES

    w = _window(_collection(), tab="Look")
    w.show()
    app.processEvents()
    try:
        names = [QAccessible.queryAccessibleInterface(t).text(QAccessible.Text.Name) for t in w.theme_tiles.values()]
        assert names == [f"{label} theme" for label in THEMES.values()] and len(set(names)) == len(names)
        for tile in w.theme_tiles.values():
            assert QAccessible.queryAccessibleInterface(tile).role() == QAccessible.Role.RadioButton
        for button in w.color_preset.buttons.values():
            assert QAccessible.queryAccessibleInterface(button).role() == QAccessible.Role.RadioButton
    finally:
        w.close()
    pick = Segmented([(1, "One"), (2, "Two")], None)  # still: none lit for a value no button stands for
    assert pick.value() is None
    pick.buttons[2].click()
    assert pick.value() == 2 and not pick.buttons[1].isChecked()
    pick.set_value(None)
    assert pick.value() is None


def test_the_new_copy_starts_once_the_old_one_has_ended(tmp_path):
    """Row 120: the closing copy ended before it reached relaunch(). On Linux and a Mac the waiting shell is started
    at the click, and starts the new copy only once the old one is gone, however it ended."""
    import subprocess
    import sys
    import time

    if sys.platform == "win32":
        return
    from sprigcast.app.restart import AFTER_EXIT

    old = subprocess.Popen(["sleep", "0.6"])
    mark = tmp_path / "started"
    waiter = subprocess.Popen(["/bin/sh", "-c", AFTER_EXIT, "x", str(old.pid), "touch", str(mark)])
    time.sleep(0.3)
    assert not mark.exists()  # the old copy is still running
    old.wait()
    waiter.wait(timeout=5)
    assert mark.exists()


def test_on_linux_the_waiting_shell_gets_a_scope_of_its_own_and_a_log(tmp_path, monkeypatch):
    """Row 120 (Ubuntu PC, build 29): from GNOME's desktop the waiting shell went with SprigCast as it closed and
    nothing started again. On Linux it runs in a systemd scope of its own, and writes what it did to the logs."""
    import sys

    from sprigcast.app import restart

    started = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr("shutil.which", lambda tool: "/usr/bin/" + tool)
    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(restart, "restart_command", lambda mac_app=None: ["/opt/SprigCast/SprigCast"])
    monkeypatch.setattr("subprocess.Popen", lambda args, **kw: started.append((args, kw)))
    assert restart.start_after_exit()
    args, kw = started[0]
    assert args[:5] == ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
    assert args[-1] == "/opt/SprigCast/SprigCast" and kw["start_new_session"]
    assert (tmp_path / restart.HELPER_LOG).exists()


def test_search_finds_a_setting_in_the_language_picked_and_in_english(app):
    """Dew's Ubuntu PC in French, build 30 (row 147): searching "language" didn't find Language."""
    from sprigcast.core import lang

    lang.use("fr")
    try:
        w = _window(_collection())
        w.find("langue")
        assert w.current_tab() == "Look"
        w.find("stream delay")
        w.find("language")
        assert w.current_tab() == "Look"
        w.close()
    finally:
        lang.use("en")


def test_search_scrolls_to_the_row_it_found(app):
    """Dew's Ubuntu PC in English, build 30 (row 147): "language" opened Appearance, and Language sat out of
    sight at the bottom of Text and colors."""
    w = _window(_collection())
    try:
        w.find("stream delay")
        w.find("language")
        assert w.current_tab() == "Look"
        assert w._reveal("Language") is w.language
    finally:
        w.close()



def test_record_when_i_go_live_is_one_switch_in_two_places(app):
    """User 2026-12-02: going live and recording start and stop together. (12-29) On Going Live's Also Start and on
    Recording's own card, and the two always agree."""
    col = _collection()
    w = _window(col, tab="General")
    w.ensure_all()
    assert not w.record_with_live.isChecked()
    w.record_with_live.setChecked(True)
    assert w.recording_cards.record_with_live.isChecked()
    assert w.apply() and col.recording.record_when_live
    w.recording_cards.record_with_live.setChecked(False)
    assert not w.record_with_live.isChecked()
    assert w.apply() and not col.recording.record_when_live
    w.close()


def test_apply_with_a_new_theme_paints_it_in_place(app):
    # (user 2026-12-04) a new theme or colors show on Apply with no restart: painted in place, nothing reopens
    from PySide6.QtCore import QSettings

    from sprigcast.app import restyle, theme

    QSettings().setValue(theme.THEME_KEY, "slothbloom")
    w = _window(_collection())
    w.open_tab("Look")
    asked, painted = [], []
    w.restart_requested.connect(lambda: asked.append(True))
    real = restyle.apply_new_look
    restyle.apply_new_look = lambda a: painted.append(True) or True
    try:
        assert w.apply()  # nothing changed: nothing painted
        assert painted == []
        w.theme_mode.buttons["light"].click()
        assert w.apply()
        for _ in range(5):
            app.processEvents()
    finally:
        restyle.apply_new_look = real
    assert painted == [True] and asked == []


def test_apply_with_a_new_text_size_reopens_sprigcast_on_that_page(app):
    # text size is measured into every layout as it is built: SprigCast reopens by itself, back on this page
    from PySide6.QtCore import QSettings

    from sprigcast.app import settings_window as sw
    from sprigcast.app import theme

    QSettings().setValue(theme.TEXT_SIZE_KEY, "normal")
    w = _window(_collection())
    w.open_tab("Look")
    asked = []
    w.restart_requested.connect(lambda: asked.append(True))
    w.text_size.buttons["large"].click()
    assert w.apply()
    for _ in range(5):
        app.processEvents()
    QSettings().setValue(theme.TEXT_SIZE_KEY, "normal")
    assert asked == [True] and QSettings().value(sw.REOPEN_AT) == "Look"
    QSettings().remove(sw.REOPEN_AT)


def test_sound_only_and_mic_files_picks(app):
    """Creator list P1 and P2: Settings → Recording picks a sound-only format and each mic as its own WAV."""
    col = _collection()
    w = _window(col, tab="Recording")
    tabs = w.recording_cards
    assert tabs.sound_only.value() == "off" and not tabs.mic_files.isChecked()
    tabs.sound_only._clicked("flac")
    tabs.mic_files.setChecked(True)
    assert w.apply()
    assert col.recording.sound_only == "flac" and col.recording.mic_files


def test_stream_place_cards_fit_their_words(app):
    """User 2026-12-10: "Horizontal · Enhanced · Test" was cut off by the card's edge, Add Place was a green tile glued
    to it."""
    import time

    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs.append(Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw"))
    w = _window(col)
    w.resize(1280, 800)
    w.show()
    w.open_tab("Stream/Destinations")

    def settle(seconds: float = 0.3) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()

    settle()
    end = time.monotonic() + 5  # (a slow CI runner lays the page's cards a slice a tick: wait for it, not a set time)
    while time.monotonic() < end and not (w.place_grid.cards and w.place_grid.cards[0].isVisible()):
        settle(0.05)
    card = w.place_grid.cards[0]
    assert card.isVisible() and card.sizeHint().width() <= card.width()  # its name and state whole
    w.close()


def test_clips_can_be_any_length_and_saved_to_a_folder_of_your_own(app, tmp_path):
    """User 2026-12-14: "type in your own seconds right now the max default to 60s" and a save folder for clips."""
    col = _collection()
    w = _window(col, tab="Clips")
    page = w.recording_cards
    assert page.clip_seconds.value() == 30
    page.clip_seconds.setValue(180)
    assert page.clips_folder.text() == "" and page.clips_folder.placeholderText().endswith("Clips")
    page.clips_folder.setText(str(tmp_path / "My clips"))
    assert w.apply()
    assert (col.recording.replay_seconds, col.recording.clips_folder) == (180, str(tmp_path / "My clips"))
    page.clip_seconds.setValue(5000)  # past 10 minutes: held at 600
    assert w.apply() and col.recording.replay_seconds == 600
    page.clip_seconds.setValue(45)
    page.clips_folder.clear()
    assert w.apply() and (col.recording.replay_seconds, col.recording.clips_folder) == (45, "")


def test_recordings_and_clips_each_pick_their_sound_tracks(app):
    """User 2026-12-14: "an option to capture specific tracks for recordings n clips ... if I want my game and mic
    only to be in the clip, so I set those tracks", and "tracks already organized just need the selector"."""
    col = _collection()
    col.audio.track_names = ["Track 1", "Game", "Mic", "Track 4", "Track 5"]
    w = _window(col, tab="Clips")
    page = w.recording_cards
    assert page.clip_tracks.value() == [0]  # the Clips mix, as before
    assert page.clip_tracks.buttons[2].accessibleName() == "2 Game" and page.clip_tracks.buttons[4].accessibleName() == "Track 4"
    page.clip_tracks.buttons[2].click()
    page.clip_tracks.buttons[3].click()
    page.clip_tracks.buttons[0].click()  # Clips mix off: game and mic only
    page.clip_tracks.buttons[2].click()
    page.clip_tracks.buttons[3].click()
    assert page.clip_tracks.value() == [3]
    page.clip_tracks.buttons[3].click()  # the last one stays lit
    assert page.clip_tracks.value() == [3]
    page.clip_tracks.buttons[2].click()
    assert w.apply()
    assert col.recording.clip_tracks == [2, 3] and col.recording.clip_track_ids() == ("vod", "voice")
    record = page.record_tracks
    assert record.value() == [1, 3] and record.always == ()  # track 1 is a pick like the others
    record.buttons[2].click()
    assert w.apply() and col.recording.audio_tracks == [1, 2, 3]  # not undone by Settings → Audio's own column
    record.buttons[4].click()
    record.buttons[1].click()  # game on 3 and mic on 4 only (user 2026-12-15): track 1 can go too
    record.buttons[2].click()
    assert w.apply() and col.recording.audio_tracks == [3, 4]
    w.close()


def test_the_clip_length_says_its_limit(app):
    """User 2026-12-15: "change the clip length with a message saying what the limit is"."""
    w = _window(_collection(), tab="Clips")
    w.resize(1024, 700)
    w.show()
    app.processEvents()
    box = w.recording_cards.clip_seconds
    assert "5 to 600 seconds" in box.parentWidget().toolTip()
    assert box.alignment() & Qt.AlignmentFlag.AlignHCenter
    box.setValue(600)
    assert box.lineEdit().width() >= box.fontMetrics().horizontalAdvance("600") + 4
    w.close()


def test_sound_is_still_in_settings_and_each_card_opens_its_page(app):
    w = _window(_collection(), tab="Sound")
    asked = []
    w.on_sound = lambda _settings, page: asked.append(page)
    from sprigcast.app.sound_cards import SoundPage

    page = w.stack.currentWidget().findChild(SoundPage) or w.stack.currentWidget()
    page.wanted.emit("tracks")
    assert asked == ["tracks"]
    w.close()


def test_destinations_made_again_on_screen_are_never_cut(app):
    """2927's size check, 1366x768 (12-29): the card kept its old height until the next tick, its last line cut."""
    from PySide6.QtCore import QPoint

    from sprigcast.core.scene import Output

    col = _collection()
    col.outputs = [Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw", enabled=True)]
    w = _window(col, tab="Going Live")
    w.resize(1366, 728)
    w.show()
    for _ in range(20):
        app.processEvents()
    w.stream_page.outputs += [Output(id=f"k{n}", type="stream", service="kick", canvas="horizontal", key_ref=f"k/{n}")
                              for n in range(3)]
    grid = w.place_grid
    grid.show_places(w.stream_page, 160)
    body = grid.rows_box.parentWidget()
    assert len(grid.rows) == 5
    for row in grid.rows:  # at once, no events in between
        assert row.height() >= 45 and row.mapTo(body, QPoint(0, row.height())).y() <= body.height()
    w.close()


def test_enter_in_the_search_goes_there_and_keeps_settings_open(app):
    """(Dew, PC build 14) Enter in the search moved the keyboard to what it found, then pressed Save: Settings
    closed. "Duck" goes to Sound, marks Ducking, and the window stays."""
    from PySide6.QtTest import QTest

    from sprigcast.app.settings_window import SetCard

    w = _window(_collection(), tab="My Setup")
    w.show()
    w.search.setFocus()
    QTest.keyClicks(w.search, "Duck")
    QTest.keyClick(w.search, Qt.Key.Key_Return)
    assert w.isVisible() and w.result() == 0
    assert w.current_tab() == "Sound"

    def lit():
        return [c.title() for c in w.stack.currentWidget().findChildren(SetCard) if c.found]

    import time

    end = time.time() + 1.0  # (the page's last parts are made a tick apart first: Dew, build 15)
    while not lit() and time.time() < end:
        app.processEvents()
    assert lit() == ["Ducking"]
    assert w.isVisible() and w.result() == 0
    QTest.keyClick(w, Qt.Key.Key_Escape)


def test_the_language_box_shows_every_name_whole(app):
    """(Dew, PC build 14) "Español" was cut to "Españo"."""
    w = _window(_collection(), tab="Look")
    w.show()
    box = w.findChild(QComboBox, "languagePick")
    words = max(box.fontMetrics().horizontalAdvance(box.itemText(i)) for i in range(box.count()))
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

    option = QStyleOptionComboBox()
    box.initStyleOption(option)
    room = box.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                      QStyle.SubControl.SC_ComboBoxEditField, box)
    assert box.width() >= box.sizeHint().width() and room.width() >= words
    w.close()


def test_a_place_that_can_t_go_live_adds_nothing_to_the_upload(caplog):
    """Dew, build 18: a Custom RTMP place with no key ("Needs a stream key") added its bitrate, 10.3 to 16.5 Mbps."""
    import logging

    from sprigcast.app import going_live_cards
    from sprigcast.app.going_live_cards import upload_words
    from sprigcast.core.scene import Output

    caplog.set_level(logging.INFO, logger="sprigcast.app.going_live_cards")
    going_live_cards._LEFT_OUT[0] = 0
    places = [Output(id="t", type="stream", service="twitch", canvas="horizontal", bitrate_kbps=6000, enabled=True),
              Output(id="c", type="stream", service="custom", canvas="horizontal", bitrate_kbps=6000, enabled=True)]
    assert "12.3" in upload_words(places, 160)[0]  # no ready list: as before
    assert "6.2" in upload_words(places, 160, {"t"})[0]
    assert "the upload leaves out 1 place(s) switched on but not ready" in caplog.text
