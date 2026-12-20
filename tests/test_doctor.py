import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from sprigcast.app.doctor import Checkup, LastStream, PeakWatch, examine, headline, load_last_streams  # noqa: E402
from sprigcast.core.scene import Canvas, Output, SceneCollection, SourceConfig  # noqa: E402
from sprigcast.core.lang import tr  # noqa: E402  (the PC chip says this system's word)


def _collection(**output):
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic"),
                 SourceConfig(id="desk", kind="audio_output", name="Desktop audio"),
                 SourceConfig(id="cam", kind="camera", name="Webcam")],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", enabled=True,
                        key_ref="tw", bitrate_kbps=6000, **output)],
    )


def _checkup(**kw):
    base = dict(collection=_collection(), has_key=lambda ref: True, render_fps=60, render_ms=4,
                loudest={"mic": -20, "desk": -30}, statuses={"cam": "capturing 1280x720 @ 30"},
                last_streams={"tw": LastStream(kbps=6000, network_pct=5, loss_pct=0, encode_pct=20, bitrate_kbps=6000)})
    base.update(kw)
    return Checkup(**base)


def test_all_clear():
    findings = examine(_checkup())
    assert findings[0].level == "good"
    assert headline(findings) == "Ready to go live"


def test_missing_key_is_the_headline():
    findings = examine(_checkup(has_key=lambda ref: False, statuses={"cam": "camera not found, retrying"}))
    assert findings[0].level == "bad" and findings[0].area == "Keys" and "stream key" in findings[0].text
    webcam = next(f for f in findings if f.area == "Sources")
    assert webcam.title == "Webcam isn't working (camera not found, retrying)" and webcam.fix.startswith("Check")
    assert headline(findings) == "2 things to fix"


def test_slow_upload_suggests_a_lower_bitrate_until_lowered():
    slow = {"tw": LastStream(kbps=5000, network_pct=80, loss_pct=6, encode_pct=20, bitrate_kbps=6000)}
    findings = examine(_checkup(last_streams=slow))
    assert findings[0].area == "Upload" and "4000 kbps" in findings[0].text
    lowered = _checkup(last_streams=slow)
    lowered.collection.outputs[0].bitrate_kbps = 4000
    assert examine(lowered)[0].level == "good"


def test_gpu_and_encoder_and_audio_warnings():
    findings = examine(_checkup(codec="libx264", render_fps=41, gpu_pct=97, loudest={"mic": -70, "desk": 0}))
    text = " ".join(f.text for f in findings)
    assert findings[0].area == "GPU" and "41 of 60 fps" in findings[0].text
    from sprigcast.core.lang import machine_words  # (Lichen, build 22) "GPU" off Windows

    assert machine_words("no graphics-card encoder is working") in text and "97% busy" in text
    assert "Mic hasn't heard anything" in text and "Desktop audio is clipping" in text
    other_card = " ".join(f.text for f in examine(_checkup(codec="h264_amf")))
    assert machine_words("graphics-card encoder") not in other_card  # an AMD or Intel encoder is not a problem


def test_muted_mic_and_no_destination():
    col = _collection()
    col.sources[0].settings["muted"] = True
    col.outputs[0].enabled = False
    text = " ".join(f.text for f in examine(_checkup(collection=col)))
    assert "Mic is muted" in text and "No destination is switched on" in text


def test_peak_watch_forgets_old_peaks():
    watch = PeakWatch(window=3)
    watch.feed({"mic": (-10, -20)}, now=0)
    watch.feed({"mic": (-40, -50)}, now=2)
    assert watch.loudest() == {"mic": -10}
    watch.feed({"mic": (-45, -50)}, now=5)
    assert watch.loudest() == {"mic": -40}


def test_last_streams_round_trip(tmp_path):
    from PySide6.QtCore import QSettings

    from sprigcast.app.doctor import save_last_streams

    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)

    class FakeStreamer:
        output_id, bitrate_kbps, bytes_out, started_at = "tw", 6000, 750_000, 0.0

        def stats(self):
            return {"frames": 600, "dropped_pct": 2.0, "network_pct": 70.0, "encode_ms": 3.0, "budget_ms": 16.7}

    save_last_streams(settings, [("horizontal", FakeStreamer())])
    last = load_last_streams(settings)["tw"]
    assert last.loss_pct == 2.0 and last.network_pct == 70.0 and last.bitrate_kbps == 6000


def test_dialog_shows_findings():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.doctor import DoctorDialog

    app = QApplication.instance() or QApplication([])  # noqa: F841
    dialog = DoctorDialog(lambda: _checkup(has_key=lambda ref: False), listen=0)
    assert "Checking" in dialog.headline.text()
    dialog.finish()
    assert dialog.headline.text().endswith("to fix") and dialog.badge.text() == "✕"
    assert not dialog.busy.isVisibleTo(dialog)


def test_a_source_asleep_off_screen_is_not_a_problem():
    findings = examine(_checkup(has_key=lambda ref: True, statuses={"cam": "paused (not on screen)"}))
    assert not any(f.area == "Sources" for f in findings)


def test_an_empty_browser_page_is_a_note_not_a_reason_to_stop():
    from sprigcast.app import doctor

    findings = doctor._sources(_SourcesCheck())
    assert [f.level for f in findings] == ["info"]


def test_an_empty_media_source_is_idle_and_never_stops_go_live():
    """StreamBridge's raid clip source stays empty (clear on end) until a clip plays."""
    from types import SimpleNamespace as NS

    from sprigcast.app import doctor

    check = NS(collection=NS(sources=[NS(id="media-3", name="StreamBridge Raid Clip Video"),
                                      NS(id="media-4", name="Broken clip")]),
               statuses={"media-3": "no file", "media-4": "can't play: file not found"})
    found = doctor._sources(check)
    idle = [f for f in found if "Raid Clip" in f.text]
    assert [f.level for f in idle] == ["info"] and "isn't working" not in idle[0].text
    assert [f.level for f in found if "Broken clip" in f.text] == ["bad"]  # a file that can't play still stops it


class _SourcesCheck:
    def __init__(self):
        from types import SimpleNamespace as NS

        self.collection = NS(sources=[NS(id="b", name="Alerts")])
        self.statuses = {"b": "No page set"}


def test_too_old_windows_says_so_instead_of_check_its_plugged_in(monkeypatch):
    from types import SimpleNamespace as NS

    from sprigcast.app import doctor
    from sprigcast.core import systems

    monkeypatch.setattr(systems.sys, "platform", "win32")  # (Mac and Linux say "this system", row 179)

    check = NS(collection=NS(sources=[NS(id="v", name="Voice chat")]),
               statuses={"v": "unavailable: needs Windows 10 (2004) or newer"})
    [finding] = doctor._sources(check)
    assert "plugged in" not in finding.text and "this Windows" in finding.text
    assert "needs Windows 10 (2004) or newer" in finding.text


def test_listening_or_getting_ready_is_not_a_problem():
    from types import SimpleNamespace as NS

    from sprigcast.app import doctor
    from sprigcast.app.names import plain_problem, short_status

    fine = ["Listening", "Loading the speech model", "Getting the speech model (45%)", "paused"]
    check = NS(collection=NS(sources=[NS(id=str(i), name="Plugin") for i in range(len(fine) + 1)]),
               statuses={**{str(i): s for i, s in enumerate(fine)}, str(len(fine)): "Add your Google key in Settings"})
    [finding] = doctor._sources(check)
    assert finding.level == "bad" and "Google key" in finding.text  # a real problem still stops go-live
    assert short_status("Listening") == "" and short_status("Getting the speech model (45%)") == "starting"
    assert all(plain_problem(s, "plugin") is None for s in fine)


def test_a_page_video_that_cant_play_is_a_warning_without_plugged_in():
    from types import SimpleNamespace as NS

    from sprigcast.app import doctor
    from sprigcast.app.names import plain_problem, short_status

    check = NS(collection=NS(sources=[NS(id="c", name="[B] Clips"), NS(id="s", name="Music")]),
               statuses={"c": "Video can't play: page uses H.264 (MP4)", "s": "Sound plays on desktop audio"})
    [finding] = doctor._sources(check)
    assert finding.level == "warning" and finding.text.startswith("[B] Clips: a video on its page can't play")
    assert "plugged in" not in finding.text and "H.264" in finding.text
    assert short_status("Sound plays on desktop audio") == "" and short_status(check.statuses["c"]) == "no video"
    text, fix = plain_problem(check.statuses["c"], "browser")
    assert "H.264" in text and fix == "" and plain_problem("Sound plays on desktop audio", "browser") is None


def test_a_place_set_lower_than_the_one_it_shares_an_encoder_with_is_pointed_out():
    """PC live 2026-11-21: 4500 was wanted everywhere, but a place sharing an encoder goes out at the group's rate."""
    col = _collection()
    col.outputs.append(Output(id="yt", type="stream", service="youtube", canvas="horizontal", enabled=True,
                              key_ref="yt", bitrate_kbps=4500))
    found = [f for f in examine(_checkup(collection=col)) if "share" in f.text]
    assert len(found) == 1 and "YouTube (4500 kbps)" in found[0].text and "6000 kbps" in found[0].text
    col.outputs[0].bitrate_kbps = 4500
    assert not [f for f in examine(_checkup(collection=col)) if "share" in f.text]


def test_a_capture_card_sending_a_much_bigger_picture_than_its_source_uses_gets_a_hint():
    """PC 2026-11-21: the HD60 X sent 2560x1440 for a 1280x720 source, taken in whole and shrunk every frame."""
    findings = examine(_checkup(camera_sizes={"cam": ((2560, 1440), (1280, 720))}))
    hint = next(f for f in findings if "sends" in f.text)
    assert hint.level == "info" and hint.area == "Sources"
    assert hint.text == ("Webcam sends 2560 x 1440 for a 1280 x 720 source: "
                         "set the device or console to output 1080p or 720p.")
    assert headline(findings) == "Ready to go live"  # a hint, not a thing to fix
    four_k = examine(_checkup(camera_sizes={"cam": ((3840, 2160), (1920, 1080))}))
    assert any(f.text.endswith("to output 1080p.") for f in four_k)
    for given, used in (((1920, 1080), (1280, 720)), ((1280, 720), (1280, 720)), ((0, 0), (1280, 720))):
        assert not any("sends" in f.text for f in examine(_checkup(camera_sizes={"cam": (given, used)})))


def test_a_scan_or_a_heavy_program_is_said_plainly():
    """PC 2026-11-21, live: a Defender scan held the CPU at 100% and the voice went choppy."""
    findings = examine(_checkup(busy_apps=[("Windows Defender", 38.0), ("Chrome", 31.0), ("Discord", 4.0)]))
    scan = next(f for f in findings if f.area == tr("PC") and f.level == "warning")
    assert scan.text == "Windows Defender is using 38% of the CPU: schedule its scans outside stream hours."
    other = next(f for f in findings if f.area == tr("PC") and f.level == "info")
    assert other.text == "Chrome is using 31% of the CPU: close it if the stream doesn't need it."
    assert not any("Discord" in f.text for f in findings)
    assert headline(findings) == "1 thing to check"
    quiet = examine(_checkup(busy_apps=[("Windows Defender", 3.0), ("Chrome", 9.0)]))
    assert not any(f.area == tr("PC") for f in quiet) and not any(f.area == tr("PC") for f in examine(_checkup()))


def test_a_broken_source_is_named_in_plain_words_with_its_whole_title():
    """Tester row 83: "Mic isn't working (error" was the title, with "[Errno -9996]" in the line under it."""
    from sprigcast.app.doctor import Finding, plain_why

    assert plain_why("error: [Errno -9996] Invalid device info") == "the device can't be opened"
    assert plain_why("camera not found, retrying") == "camera not found, retrying"
    assert plain_why("unavailable: needs a driver: none found.") == "needs a driver, none found"
    f = Finding("bad", "Sources", f"Mic isn't working ({plain_why('error: [Errno 5] Access is denied')}): check it.")
    assert f.title == "Mic isn't working (Access is denied)"


def test_python_drawing_next_to_the_engine_is_said_when_it_lasts():
    """The filter lag (2026-11-30) only showed in the log: Stream doctor says it in plain words."""
    canvas = examine(_checkup(slow_drawing=("horizontal", 30.0)))
    said = [f for f in canvas if f.area == tr("PC")]
    assert said and said[0].level == "warning" and said[0].text.startswith("The horizontal canvas makes")
    assert "work harder" in said[0].text and "restart SprigCast" in said[0].text
    assert examine(_checkup(slow_drawing=("view:Filters", 30.0)))[0].text.startswith("A projector or preview window")
    assert examine(_checkup(slow_drawing=("the sprig open in Build", 30.0)))[0].fix.startswith("Close Build")
    # A blink (a screenshot, a transition playing) or a short while isn't worth saying
    for passing in (("a picture asked for", 60.0), ("a transition", 60.0), ("horizontal", 3.0)):
        assert examine(_checkup(slow_drawing=passing))[0].level == "good"


def test_a_canvas_drawn_slowly_is_named():
    findings = examine(_checkup(slow_drawing=("horizontal", 30.0)))
    assert any(f.area == tr("PC") and f.text.startswith("The horizontal canvas makes SprigCast work harder") for f in findings)


def test_a_source_drawn_less_often_is_named():
    findings = examine(_checkup(slow_sources={"cam": 12.4, "gone": 30.0}))
    slow = [f for f in findings if "slow to draw" in f.text]
    assert len(slow) == 1 and slow[0].level == "info" and slow[0].text.startswith("Webcam is slow to draw (12 ms")


def test_a_plugins_news_never_stops_go_live_and_its_trouble_only_warns(monkeypatch):
    """Dew, build 48: Go Live was refused by "Streamer Punishments isn't working (nothing owed)"."""
    from types import SimpleNamespace as NS

    from sprigcast.app import doctor
    from sprigcast.core import source

    plugin = type("Punish", (), {"__module__": "sprigcast_plugin_punishments"})
    monkeypatch.setitem(source._REGISTRY, "test_punish", plugin)
    names = ("Idle", "Owed", "Taken", "Cam")
    check = NS(collection=NS(sources=[NS(id=n, name=n, kind="camera" if n == "Cam" else "test_punish")
                                      for n in names]),
               statuses={"Idle": "nothing owed", "Owed": "2 owed",
                         "Taken": 'Twitch already has a reward named "Pie" that another app made',
                         "Cam": "camera not found"})
    found = {f.text.split(" ")[0]: f.level for f in doctor._sources(check)}
    assert found == {"Taken": "warning", "Cam": "bad"}  # a built-in leaf that's broken still stops it


def test_a_plugins_news_gets_no_problem_tag_on_its_row(monkeypatch):
    """V1 build 9: Chat Walkers off air showed a warning and "Something's wrong with this source"."""
    from sprigcast.app.names import plain_problem, short_status
    from sprigcast.core import source

    monkeypatch.setitem(source._REGISTRY, "test_walk", type("Walk", (), {"__module__": "sprigcast_plugin_walk"}))
    off_air = "Waiting: walkers come when you go live"
    assert short_status("off air: walkers come while live", "test_walk") == ""
    assert plain_problem(off_air, "test_walk") is None
    assert short_status("couldn't speak: no voice", "test_walk") == "problem"
    assert short_status("camera not found", "camera") == "not found"  # built-in leaves as before


def test_a_clipping_sound_gets_a_one_click_fix_level():
    """Mikedog151's mic at +7 dB (export 2026-12-09-1754): the warning offers Lower by 10 dB, which moves its fader."""
    changed = []
    c = _checkup(loudest={"mic": 7.0, "desk": -30}, set_sound=lambda sid, changes: changed.append((sid, changes)))
    clip = next(f for f in examine(c) if "is clipping" in f.text)
    words, run = clip.act
    assert words == "Lower by 10 dB"
    run()
    assert changed == [("mic", {"volume_db": -10.0})]
    assert next(f for f in examine(_checkup(loudest={"mic": 7.0})) if "is clipping" in f.text).act is None  # no hook


def test_the_doctor_has_its_title_and_a_close_x():
    """(sweep #25, Q2) Stream Doctor's own name at the top and the red × that closes it, like every V1 pop-up."""
    from PySide6.QtWidgets import QApplication, QLabel

    from sprigcast.app.doctor import DoctorDialog

    app = QApplication.instance() or QApplication([])  # noqa: F841
    dialog = DoctorDialog(lambda: _checkup(has_key=lambda ref: False), listen=0)
    assert any(label.text() == "Stream Doctor" for label in dialog.findChildren(QLabel))
    dialog.show()
    dialog.close_x.click()
    assert not dialog.isVisible()


def test_60_fps_on_a_weak_pc_encoding_on_its_cpu_asks_before_going_live():
    """Report 2026-12-13: an AMD E2-7110 (4 GB) went from a clean 720p30 to 720p60 on x264 and streamed at 29-42 fps
    with 1,133 frames never ready. Going live there now asks first, with 30 fps as the way out."""
    weak = ["2 CPU threads", "4 GB of memory"]
    c = _checkup(codec="libx264", weak=weak)
    assert max(cv.fps for cv in c.collection.canvases if cv.enabled) == 60
    found = [f for f in examine(c) if f.area == "Frame rate"]
    assert found and found[0].level == "bad" and "30 fps" in found[0].text and "2 CPU threads" in found[0].text
    assert not [f for f in examine(_checkup(codec="h264_nvenc", weak=weak)) if f.area == "Frame rate"]
    assert not [f for f in examine(_checkup(codec="libx264", weak=[])) if f.area == "Frame rate"]
    for cv in c.collection.canvases:
        cv.fps = 30
    assert not [f for f in examine(c) if f.area == "Frame rate"]


def test_1080p60_on_2400_kbps_is_called_blurry_with_the_fix_the_upload_allows():
    """Zoosie (build 15): Twitch 1080p60 on 2,400 kbps, viewers saw it fuzzy; his upload carried 17 Mbps."""
    col = _collection(fps=60)
    col.outputs[0].bitrate_kbps = 2400
    found = [f for f in examine(_checkup(collection=col, upload_kbps=10000)) if f.area == "Bitrate"]
    assert len(found) == 1 and "1080p at 60 fps on 2400 kbps" in found[0].text and "6000 kbps" in found[0].text
    assert "your upload carries that" in found[0].text
    slow = [f for f in examine(_checkup(collection=col, upload_kbps=3000)) if f.area == "Bitrate"]
    assert "720p · 30 fps instead" in slow[0].text  # what 2400 carries cleanly
    col.outputs[0].size = (1280, 720)
    col.outputs[0].fps = 30
    assert not [f for f in examine(_checkup(collection=col, upload_kbps=3000)) if f.area == "Bitrate"]
