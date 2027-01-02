from sprigcast.core.lang import machine_words, tr
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from sprigcast.app import optimize  # noqa: E402
from sprigcast.core.scene import Canvas, EncoderSettings, Output, SceneCollection  # noqa: E402


def _collection(**kw):
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=30),
                  Canvas(id="vertical", width=1080, height=1920, fps=30)],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", bitrate_kbps=3000,
                        size=(1280, 720), enabled=True),
                 Output(id="tt", type="stream", service="tiktok", canvas="vertical", bitrate_kbps=6000, enabled=True)],
        stream_encoder=EncoderSettings(preset="p7", b_frames=2, lookahead=True),
        **kw,
    )


STRONG = dict(threads=16, memory_gb=32.0, codec="h264_nvenc")


def test_strong_nvenc_pc_with_good_upload_gets_1080p60_and_tiktok_stays_720p30():
    c = _collection()
    c.outputs[0].size, c.outputs[0].bitrate_kbps = None, 6000
    p = optimize.PcProfile(**STRONG, upload_kbps=20000)
    plan = optimize.plan(p, c)
    assert "1080p at 60 fps on NVENC" in plan.headline
    labels = [ch.label for ch in plan.changes]
    # 6000 + TikTok's 4000 is 51% of 20 Mbps... with audio each, 5800 keeps the upload gauge in the green (60%)
    assert "Twitch: 1920×1080, 60 fps, 5800 kbps" in labels
    assert "TikTok: 720×1280, 30 fps, 4000 kbps" in labels
    assert any(lab.startswith("Horizontal canvas: 60 fps") for lab in labels)
    fps = plan.apply()
    tw, tt = c.outputs
    assert tw.size is None and tw.bitrate_kbps == 5800 and tw.fps == 60  # its own, never left to follow the canvas
    assert tt.size == (720, 1280) and tt.bitrate_kbps == 4000
    assert fps["horizontal"] == 60 and fps["vertical"] == 60  # vertical records at 60 too
    assert tt.fps == 30
    enc = c.stream_encoder
    assert (enc.b_frames, enc.lookahead, enc.preset) == (0, False, "p5")  # stays on the direct NVENC path
    assert c.recording.short_side is None and c.recording.bitrate_kbps == 12000
    assert optimize.plan(p, c, waiting_fps=fps).changes == []  # nothing left to suggest


def test_slow_upload_lowers_the_step_and_shares_upload_between_streams():
    c = _collection()
    p = optimize.PcProfile(**STRONG, upload_kbps=6000)  # 3600 for video (the gauge's green), 1800 each minus audio
    plan = optimize.plan(p, c)
    tw = next(ch for ch in plan.changes if ch.label.startswith("Twitch"))
    assert tw.label == "Twitch: 854×480, 30 fps, 1500 kbps"


def test_weak_pc_gets_light_settings():
    c = _collection()
    p = optimize.PcProfile(threads=4, memory_gb=8.0, codec="h264_qsv", upload_kbps=20000)
    plan = optimize.plan(p, c)
    assert "light side" in plan.headline
    plan.apply()
    # Two canvases recorded and streamed at 720p30 read 133% of a light PC's encoder: 480p30 keeps it green
    assert c.outputs[0].size == (854, 480) and c.recording.short_side == 480
    assert c.stream_encoder.preset == "p3" and c.stream_encoder.multipass == "disabled"


def test_cpu_encoding_follows_the_measured_speed():
    fast = optimize.PcProfile(threads=16, memory_gb=32.0, codec="libx264", x264_ms_720=1.0)
    slow = optimize.PcProfile(threads=8, memory_gb=16.0, codec="libx264", x264_ms_720=5.0)
    assert optimize.target(fast, encodes=1).step == (1080, 60)
    assert optimize.target(slow, encodes=1).step == (720, 60)  # 0.3 of the CPU
    assert optimize.target(slow, encodes=4).step == (480, 30)
    unknown = optimize.PcProfile(threads=16, memory_gb=32.0, codec="libx264")
    assert optimize.target(unknown).step == (720, 30)


def test_record_only_leaves_streams_alone_and_notes_are_given():
    c = _collection()
    p = optimize.PcProfile(**STRONG, wants_stream=False)
    plan = optimize.plan(p, c)
    assert not any(ch.group == "Stream" for ch in plan.changes)
    c2 = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    plan2 = optimize.plan(optimize.PcProfile(**STRONG), c2)
    assert any("No stream set up" in n for n in plan2.notes) and any("Upload not tested" in n for n in plan2.notes)


def test_new_checks_and_rules_can_be_added():
    seen = []
    check = optimize.Check("extra-test", "Extra", lambda p: seen.append(p) or "ok")
    rule = lambda p, c: [optimize.Change("Extra", "Something", "Nothing", lambda: seen.append("applied"))]  # noqa: E731
    optimize.register_check(check, before="upload")
    optimize.register_rule(rule)
    try:
        keys = [c.key for c in optimize.CHECKS]
        assert keys.index("extra-test") == keys.index("upload") - 1
        plan = optimize.plan(optimize.PcProfile(**STRONG), _collection())
        extra = [ch for ch in plan.changes if ch.group == "Extra"]
        plan.apply(extra)
        assert seen == ["applied"]
    finally:
        optimize.CHECKS.remove(check)
        optimize.RULES.remove(rule)


def test_room_grows_with_the_stage():
    c = _collection()
    p = optimize.PcProfile(**STRONG, upload_kbps=18400)
    rooms = [optimize.room(p, c, step) for _, step in optimize.STAGES]
    assert rooms[0][0] < rooms[-1][0] and rooms[0][1] < rooms[-1][1]
    assert rooms[-1][0] <= 60 and rooms[-1][1] <= 60  # the suggestion for a strong PC sits in the green
    assert optimize.room(optimize.PcProfile(**STRONG), c, (1080, 60))[1] is None  # upload untested


def _line(kbps):
    """A connection that carries `kbps`: pieces leave at that pace until the deadline."""
    import time as t

    def sender(deadline, count):
        piece = 16 * 1024
        while t.monotonic() < deadline:
            t.sleep(piece * 8 / 1000 / kbps)
            count(piece)

    return sender


def test_upload_speed_counts_what_leaves_until_the_deadline():
    kbps = optimize.upload_speed(seconds=0.8, sender=_line(16000), connections=1)
    assert 13000 < kbps < 17000

    def offline(deadline, count):
        raise OSError("offline")

    assert optimize.upload_speed(seconds=0.2, sender=offline) is None


def test_x264_speed_measures_something():
    ms = optimize.x264_speed(frames=5, width=320, height=180)
    assert ms is not None and ms > 0


def test_wizard_runs_checks_and_applies_ticked_changes(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.wizard import OptimizeWizard

    QApplication.instance() or QApplication([])

    def fake(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps = 16, 32.0, "h264_nvenc", 20000
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", fake)])
    c = _collection()
    w = OptimizeWizard(c, run_in_thread=False)
    w.test_upload.setChecked(False)
    w.start_checks()
    assert w.pages.currentIndex() == 2 and w.upload.value() == 20.0
    assert "fake" in w.check_list.item(0).text()
    w.change_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    w.upload.setValue(6.0)  # retyped: the suggestions follow
    assert any("1500 kbps" in w.change_list.item(i).text() for i in range(w.change_list.count()))
    w.change_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert w.plan.recommended == (480, 30)  # 6 Mbps, kept in the gauge's green
    assert [b.isChecked() for b in w.stages] == [True, False, False, False, False]  # Seed
    assert w.upload_gauge.pct is not None and w.upload_gauge.pct <= optimize.GREEN_PCT
    w.stages[-1].click()  # Bloom picked by hand: every stream follows, TikTok keeps its limit
    assert w.plan.quality == (1080, 60) and any("dropped frames" in n for n in w.plan.notes)
    assert w.stages[-1].isChecked() and "You Picked" in w.grow_label.text()
    chips = [w.chips.itemAt(i).widget().text() for i in range(w.chips.count()) if w.chips.itemAt(i).widget()]
    assert any("TikTok · 720p30, its limit" in t for t in chips)
    assert w.upload_gauge.pct > 85  # 6 Mbps can't carry it: the gauge goes red
    assert any("Twitch: 1920×1080, 60 fps, 6000 kbps" in w.change_list.item(i).text()
               for i in range(w.change_list.count()))
    w.change_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    w._apply()
    assert w.result() == w.DialogCode.Accepted
    assert len(w.chosen) == w.change_list.count() - 1
    w.plan.apply(w.chosen)


def test_first_run_offers_the_wizard_once(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("OptimizeWindowTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        opened = []
        monkeypatch.setattr(w, "open_optimizer", lambda first_run=False: opened.append(first_run))
        monkeypatch.setattr(w, "open_starter", lambda: opened.append("starter"))
        monkeypatch.setattr(w, "open_getting_started", lambda offer_tour=False: opened.append("guide"))  # closed: None
        # A message waiting for an answer (no graphics driver) is never covered by Get started: the first-run
        # steps wait until it is answered (Windows virtual PC, test build 16, 2026-11-28).
        from PySide6.QtWidgets import QApplication

        from sprigcast.app import main_window

        later = []
        monkeypatch.setattr(QApplication, "activeModalWidget", staticmethod(lambda: w))
        monkeypatch.setattr(main_window.QTimer, "singleShot", staticmethod(lambda ms, call: later.append((ms, call))))
        w.first_run_optimizer()
        assert opened == [] and later == [(1000, w.first_run_optimizer)]  # asked again in a second
        monkeypatch.undo()
        monkeypatch.setattr(w, "open_optimizer", lambda first_run=False: opened.append(first_run))
        monkeypatch.setattr(w, "open_starter", lambda: opened.append("starter"))
        monkeypatch.setattr(w, "open_getting_started", lambda offer_tour=False: opened.append("guide"))
        import keyring

        monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
        w.first_run_optimizer()
        w.first_run_optimizer()
        # fresh: Get started first; closed ("Not now"), so nothing else opens after it (user 2026-11-28)
        assert opened == ["guide"]
        assert any(c.title == machine_words("Optimize for this PC") for c in w._palette_commands())
    finally:
        w.close()
        QSettings().clear()


def _twitch_and_youtube():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", bitrate_kbps=6000, enabled=True),
                 Output(id="yt", type="stream", service="youtube", canvas="horizontal", bitrate_kbps=6000,
                        enabled=True)],
    )


def test_streams_on_one_canvas_get_one_bitrate_so_they_share_an_encoder():
    c = _twitch_and_youtube()
    p = optimize.PcProfile(**STRONG, upload_kbps=40000)
    kbps = {o.id: k for o, _, k in optimize.stream_steps(p, c, (1080, 60))}
    assert kbps == {"tw": 6000, "yt": 6000}  # YouTube would take 9000, but then it needs its own encode


def test_a_clean_stream_proves_the_upload_and_the_gauge_matches_apply():
    # The user's PC: the Twitch test read 11.2 Mbps, yet Twitch + YouTube at 6000 each ran clean.
    c = _twitch_and_youtube()
    p = optimize.PcProfile(**STRONG, upload_kbps=11179)
    tested = optimize.plan(p, c)
    assert "Twitch: 1280×720, 60 fps, 3100 kbps" in [ch.label for ch in tested.changes]
    assert optimize.room(p, c, (1080, 60))[1] <= 100  # the gauge shows the 4000s Apply would set

    p = optimize.PcProfile(**STRONG, upload_kbps=11179)
    p.extra["proven_kbps"] = 2 * (6000 + c.stream_encoder.audio_kbps)
    proven = optimize.plan(p, c)
    assert not [ch for ch in proven.changes if ch.group == "Stream"]  # 6000 each stays
    assert optimize.room(p, c, (1080, 60))[1] <= 80


def test_proven_kbps_only_counts_clean_long_streams():
    from types import SimpleNamespace as NS

    def st(**kw):
        return NS(**{"frames": 3600, "dropped": 0, "reconnects": 0, "autopilot": None, "bitrate_kbps": 6000, **kw})

    assert optimize.proven_kbps([st(), st()], 160, 120) == 12320
    assert optimize.proven_kbps([st(), st()], 160, 20) is None  # too short to prove anything
    assert optimize.proven_kbps([st(), st(dropped=50)], 160, 120) == 0  # the network struggled
    assert optimize.proven_kbps([st(autopilot=NS(steps_down=1))], 160, 120) == 0
    shared = NS(autopilot=NS(steps_down=2))  # four places on one encoder whose auto-pilot stepped down
    assert optimize.proven_kbps([st(shared=shared), st(shared=shared)], 160, 120) == 0


def test_a_place_that_never_connected_does_not_void_what_the_others_proved():
    from types import SimpleNamespace as NS

    def st(**kw):
        return NS(**{"frames": 3600, "dropped": 0, "reconnects": 0, "autopilot": None, "bitrate_kbps": 6000, **kw})

    assert optimize.proven_kbps([st(), st(frames=0)], 160, 3600) == 6160
    assert optimize.proven_kbps([st(frames=0)], 160, 3600) is None


def test_a_lighter_clean_stream_keeps_the_most_proven():
    class Settings(dict):
        def setValue(self, k, v):
            self[k] = v

        def value(self, k, default=None):
            return self.get(k, default)

        def remove(self, k):
            self.pop(k, None)

    s = Settings()
    optimize.remember_proven(s, 12320)
    optimize.remember_proven(s, 4160)  # an hour at 4000 is clean, but 12320 already ran clean
    assert optimize.load_proven(s) == 12320
    optimize.remember_proven(s, None)
    assert optimize.load_proven(s) == 12320
    optimize.remember_proven(s, 0)  # network trouble: start over
    assert optimize.load_proven(s) == 0


class _Kept(dict):
    def setValue(self, k, v):
        self[k] = v

    def value(self, k, default=None):
        return self.get(k, default)

    def remove(self, k):
        self.pop(k, None)


def test_a_month_old_clean_stream_proves_nothing_today():
    """User 2026-12-30: Optimize must follow what really happens; a proof kept forever outlived the line it ran on."""
    import time as _time

    s = _Kept()
    optimize.remember_proven(s, 13660)
    assert optimize.load_proven(s) == 13660
    assert optimize.load_proven(s, now=_time.time() + 31 * 86400) == 0
    s.remove(optimize.PROVEN_AT)  # saved by a build from before its time was kept: still counts
    assert optimize.load_proven(s) == 13660


def test_streams_that_lost_frames_on_the_network_outweigh_the_speed_test():
    """User's PC, 0.7 build 13: the speed test read 36 Mbps the same day three streams at 13.7 Mbps to Twitch
    dropped frames and reconnected. Repeated trouble lowers the plan; one bad evening among clean streams doesn't."""
    now = __import__("time").time()
    bad = [{"when": now - 3600 * i, "kbps": 13660, "ok": False, "v": 2} for i in range(3)]
    assert optimize.trouble_limit(bad, now) == int(13660 * optimize.TROUBLE_SHARE)
    assert optimize.trouble_limit(bad[:1], now) is None  # once is no pattern
    clean = [{"when": now - 86400, "kbps": 13660, "ok": True} for _ in range(5)]
    assert optimize.trouble_limit(clean + bad, now) is None  # it mostly ran clean at that rate
    old = [{"when": now - 20 * 86400, "kbps": 13660, "ok": False, "v": 2} for _ in range(3)]
    assert optimize.trouble_limit(old, now) is None  # more than two weeks ago
    note = optimize.history_note(bad + clean[:1], now)
    assert note.startswith("Your last 4 streams (2 weeks): 1 ran clean at up to 13.7 Mbps and 3 lost frames")
    assert "planned under 13.7 Mbps" in note  # never under what ran clean
    assert "planned under 10.9 Mbps" in optimize.history_note(bad, now)
    # The plan follows it: 36 Mbps on the test, but the streams say less
    p = optimize.PcProfile(**STRONG, upload_kbps=36000)
    p.extra["stream_history"] = bad
    import math

    assert optimize.usable_upload(p) == math.ceil(int(13660 * optimize.TROUBLE_SHARE) / optimize.UPLOAD_SHARE)
    p.extra["stream_history"] = clean + bad
    assert optimize.usable_upload(p) == 36000


def test_a_finished_stream_is_kept_as_clean_or_troubled():
    NS = SimpleNamespace if "SimpleNamespace" in globals() else __import__("types").SimpleNamespace

    def st(**kw):
        return NS(**{"frames": 3600, "dropped": 0, "reconnects": 0, "autopilot": None, "bitrate_kbps": 6000,
                     **kw})

    good = optimize.stream_outcome([st()], 160, 3600)
    assert good["ok"] and good["kbps"] == 6160
    bad = optimize.stream_outcome([st(dropped=500, reconnects=2)], 160, 3600)
    assert not bad["ok"] and bad["kbps"] == 6160
    assert optimize.stream_outcome([st()], 160, 30) is None  # too short to say
    s = _Kept()
    for _ in range(optimize.HISTORY_KEEP + 5):
        optimize.remember_proven(s, 0, bad)
    assert len(optimize.load_history(s)) == optimize.HISTORY_KEEP and optimize.load_proven(s) == 0


def test_upload_speed_adds_up_what_several_connections_carry():
    """PC check 2026-11-19: 11.4 Mbps measured on a line that had carried 23 Mbps of streams for an hour.
    One connection alone tops out below the line; streams to three places are three connections."""
    one = optimize.upload_speed(seconds=1.2, sender=_line(6000), connections=1)
    four = optimize.upload_speed(seconds=1.2, sender=_line(6000), connections=4)
    assert 4500 < one < 6600 and 18000 < four < 26000


def test_canvases_never_end_up_at_two_frame_rates():
    """PC check 2026-11-19: the horizontal canvas was set to 30 fps and the vertical one, with nothing to
    send, kept its 60."""
    c = _collection()
    c.outputs = [o for o in c.outputs if o.id == "tw"]
    for canvas in c.canvases:
        canvas.fps = 60
    p = optimize.PcProfile(**STRONG, upload_kbps=4000, wants_record=False)
    fps = optimize.plan(p, c).apply()
    assert fps == {"horizontal": 30, "vertical": 30}
    p = optimize.PcProfile(**STRONG, upload_kbps=4000)  # recordings at 60 on a strong PC: both canvases 60
    c = _collection()
    fps = optimize.plan(p, c).apply()
    assert fps == {"horizontal": 60, "vertical": 60}
    assert next(o for o in c.outputs if o.id == "tw").fps == 30  # the stream itself stays at what the upload carries


def test_three_places_on_a_fast_line_keep_full_quality():
    c = _collection()
    c.outputs = [Output(id=i, type="stream", service=i, canvas="horizontal", enabled=True)
                 for i in ("twitch", "youtube", "kick")]
    p = optimize.PcProfile(**STRONG, upload_kbps=30000)
    labels = [ch.label for ch in optimize.plan(p, c).changes]
    assert sum("1920×1080, 60 fps, 5800 kbps" in lab for lab in labels) == 3  # 60% of 30 Mbps, shared


def test_the_upload_can_be_tested_again_by_hand_and_shows_in_a_rounded_field(monkeypatch):
    """User 2026-11-19: the pop-up "still shows the old square looking input ... and there is no option to run
    it manually"."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.wizard import OptimizeWizard

    readings = iter([11400, 24300, None])

    def upload(p):
        p.upload_kbps = next(readings)
        p.extra["upload_source"] = "Cloudflare" if p.upload_kbps else None
        return "tested"

    checks = [optimize.Check("encoder", "Video encoder", lambda p: setattr(p, "codec", "h264_nvenc") or "NVENC"),
              optimize.Check("upload", "Upload speed", upload)]
    monkeypatch.setattr(optimize, "CHECKS", checks)
    monkeypatch.setattr(optimize.PcProfile, "weak_reasons", property(lambda self: []))
    c = _collection()
    c.outputs = [Output(id=i, type="stream", service=i, canvas="horizontal", enabled=True)
                 for i in ("twitch", "youtube", "kick")]
    w = OptimizeWizard(c, run_in_thread=False)
    try:
        w.show()
        w.start_checks()
        assert w.pages.currentIndex() == 2 and w.upload.value() == 11.4
        assert w.upload_row.isVisibleTo(w) and w.test_again.isVisibleTo(w)  # Test Again in the footer (Petal 0.7)
        assert "border-radius: 13px" in w.upload.styleSheet() and "width: 0px" in w.upload.styleSheet()
        assert w.plan.quality == (720, 30)
        assert w.grow_label.text().endswith("Your Upload Can Carry") and "2100 kbps" in w.stage_title.text()
        w.test_again.click()  # by hand, without starting over
        assert w.upload.value() == 24.3 and w.profile.upload_kbps == 24300
        assert w.grow_label.text().endswith(machine_words("Your PC Can Grow To", title=True))  # Mac / Computer off Windows
        assert w.plan.quality == (1080, 60) and w.test_again.isEnabled() and w.test_again.text() == "Test again"
        w.test_again.click()  # offline now: what was measured stays
        assert w.profile.upload_kbps == 24300 and "Couldn't measure" in w.upload_label.text()
        w.upload.setValue(30.0)
        assert w.upload_label.text() == "Typed in."
        # The changes, stages and gauges never squeeze into each other.
        QApplication.processEvents()
        assert all(b.height() == 108 for b in w.stages) and w.pc_gauge.height() == w.pc_gauge.H
        assert not w.cancel.autoDefault() and not w.back.autoDefault()
    finally:
        w.close()


def test_places_that_share_an_encoder_cost_the_pc_once():
    """Three places on one canvas at one quality are one encoder: the gauge counted three."""
    c = _collection()
    one = [Output(id="twitch", type="stream", service="twitch", canvas="horizontal", enabled=True)]
    three = [Output(id=i, type="stream", service=i, canvas="horizontal", enabled=True)
             for i in ("twitch", "youtube", "kick")]
    p = optimize.PcProfile(**STRONG, upload_kbps=60000)
    c.outputs = one
    alone = optimize.room(p, c, (1080, 60))[0]
    c.outputs = three
    assert optimize.room(p, c, (1080, 60))[0] == alone
    assert optimize._encodes(p, c) == optimize._encodes(p, _with(c, one))


def _with(c, outputs):
    copy = c.model_copy(deep=True)
    copy.outputs = outputs
    return copy


def _three_places():
    c = _collection()
    c.outputs = [Output(id=i, type="stream", service=i, canvas="horizontal", enabled=True)
                 for i in ("twitch", "youtube", "kick")]
    return c


def test_a_small_upload_is_named_as_the_limit_not_the_pc():
    """User 2026-11-19: "saying my computer is not good enough at 10.6 up speed". Three places share what the
    upload carries; the note says so and what fewer places would get."""
    c = _three_places()
    p = optimize.PcProfile(**STRONG, upload_kbps=10600)
    assert optimize.pc_step(p, c) == (1080, 60) and optimize.upload_is_the_limit(p, c)
    plan = optimize.plan(p, c)
    assert plan.quality == (720, 30)
    note = next(n for n in plan.notes if n.startswith("Your upload"))
    assert "10.6 Mbps" in note and machine_words("not your PC") in note and "6360 kbps, shared by 3 places" in note
    assert "2 places would get 720p · 60 fps." in note and "One place alone would get 1080p · 60 fps." in note

    c.outputs = c.outputs[:1]  # one place: the same upload carries all the PC can do
    assert not optimize.upload_is_the_limit(p, c) and optimize.upload_note(p, c) == ""
    assert optimize.plan(p, c).quality == (1080, 60)

    c = _three_places()
    fast = optimize.PcProfile(**STRONG, upload_kbps=30000)
    assert not optimize.upload_is_the_limit(fast, c) and not [n for n in optimize.plan(fast, c).notes
                                                              if n.startswith("Your upload")]


def test_the_upload_test_says_who_it_is_and_tries_a_second_shape_when_refused(monkeypatch):
    """PC check 2026-11-19: "upload test stopped: HTTP Error 403: Forbidden" on all four connections, with
    Python's own name on the request."""
    import urllib.error
    import urllib.request

    seen = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b""

    def urlopen(request, timeout=None):
        headers = {k.lower(): v for k, v in request.header_items()}
        seen.append(headers)
        assert "python" not in headers["user-agent"].lower()
        if "origin" not in headers:  # the plain shape is refused: the second one is taken
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", None, None)
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    shape = optimize._upload_shape(optimize.UPLOAD_URL)
    assert len(seen) == 2 and "Origin" in shape and "python" not in shape["User-Agent"].lower()


def test_the_real_sender_measures_a_slow_server_without_waiting_for_answers():
    """PC check 2026-11-19 (#711): every connection ended in "The read operation timed out" and the test read
    15 Mbps on a line that carries 23. Bytes count as they leave; a request cut off by the deadline, or an
    answer that never comes, takes nothing away."""
    import socket
    import threading
    import time as t

    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 * 1024)
    server.bind(("127.0.0.1", 0))
    server.listen(8)
    stop = threading.Event()
    rate = 250_000  # bytes a second each connection is read at: 2 Mbps, and never an answer

    def drain(conn):
        conn.settimeout(2)
        try:
            while not stop.is_set():
                if not conn.recv(25_000):
                    break
                t.sleep(0.1)
        except OSError:
            pass
        conn.close()

    def accept():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
            except OSError:
                continue
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 * 1024)
            threading.Thread(target=drain, args=(conn,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.getsockname()[1]}/__up"
        began = t.monotonic()
        kbps = optimize.upload_speed(url, seconds=4.0, sender=optimize._upload_sender(url, {"User-Agent": "t"}),
                                     connections=2)
        assert t.monotonic() - began < 8  # cut off at the deadline, not held by the answer
        assert 2 * rate * 8 / 1000 * 0.6 < kbps < 2 * rate * 8 / 1000 * 1.5, kbps
    finally:
        stop.set()
        server.close()


def test_a_place_keeps_the_frame_rate_optimize_chose_when_the_canvas_does_not_follow():
    """PC 2026-11-19: Optimize set three places to 720p, 30 fps, 2600 kbps and queued the canvas for 30 fps.
    The places were left "same as the canvas", the canvas stayed at 60, and they went out at 60 fps on 2600."""
    c = _three_places()
    p = optimize.PcProfile(**STRONG, upload_kbps=11400)
    plan = optimize.plan(p, c)
    assert plan.quality == (720, 30)
    plan.apply()
    assert [o.fps for o in c.outputs] == [30, 30, 30]  # whatever becomes of the canvas
    for canvas in c.canvases:
        canvas.fps = 60  # the queued change never arrived
    again = optimize.plan(p, c)
    assert not [ch for ch in again.changes if ch.group == "Stream"]  # still 30: nothing to put right


def test_apply_writes_the_path_file_at_once(tmp_path, monkeypatch):
    """PC 2026-11-19: after Apply the path's own file kept the old values until a path switch or a later save."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QDialog

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("OptimizeApplyTest")
    QSettings().clear()
    from sprigcast.app import main_window
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.gardens import PathSettings

    c = _three_places()
    for o in c.outputs:
        o.bitrate_kbps, o.size = 9000, None
    w = MainWindow(c, tmp_path / "scenes.json")
    try:
        shelf = w.gardens.shelf
        assert {o.bitrate_kbps for o in PathSettings.load(shelf.path_file()).outputs} == {9000}

        def modal(wizard):
            wizard.profile = optimize.PcProfile(**STRONG, upload_kbps=40000)
            wizard.plan = optimize.plan(wizard.profile, wizard.collection, wizard.waiting_fps)
            wizard.chosen = list(wizard.plan.changes)
            wizard.close()
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(main_window, "modal", modal)
        assert w.open_optimizer()
        saved = PathSettings.load(shelf.path_file())
        assert [(o.bitrate_kbps, o.fps) for o in saved.outputs] == [(6000, 60)] * 3
    finally:
        w.close()
        QSettings().clear()


def test_a_place_added_reaches_the_path_file_right_away(tmp_path, monkeypatch):
    """PC 2026-11-19: YouTube and Kick added at 21:49, the path file still as written at 21:26, no places."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PathFileTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.gardens import PathSettings

    c = _three_places()
    c.outputs = c.outputs[:1]
    w = MainWindow(c, tmp_path / "scenes.json")
    try:
        file = w.gardens.shelf.path_file()
        assert [o.id for o in PathSettings.load(file).outputs] == ["twitch"]
        w.collection.outputs.append(Output(id="kick", type="stream", service="kick", canvas="horizontal", enabled=True))
        w._after_settings()  # Settings saved
        assert [o.id for o in PathSettings.load(file).outputs] == ["twitch", "kick"]
        written = file.stat().st_mtime_ns
        w._keep_path_file()  # nothing changed: not written again
        assert file.stat().st_mtime_ns == written
        w.collection.outputs.pop()
        w._save_soon()
        w._save_pending()  # closing, or the settle timer
        assert [o.id for o in PathSettings.load(file).outputs] == ["twitch"]
    finally:
        w.close()
        QSettings().clear()


def test_on_a_short_screen_the_suggestions_scroll_and_the_buttons_stay_on_it(monkeypatch):
    """Mikedog151 2026-11-23: on a 1600x900 all-in-one the suggestions needed 895 px of 860, so Windows pushed the
    window past the screen (Apply under the taskbar)."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])

    def fake(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps = 4, 4.0, "libx264", 3000
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", fake)])
    w = OptimizeWizard(_collection(), first_run=True, run_in_thread=False)
    w._room = lambda: 520
    w.show()
    app.processEvents()
    assert w.height() <= 520
    w.test_upload.setChecked(False)
    w.start_checks()
    app.processEvents()
    assert w.height() <= 520 and w.minimumHeight() <= 520  # the pages scroll instead
    assert w.scroll.verticalScrollBar().maximum() > 0
    w.close()


def test_a_small_pc_that_encodes_on_fast_cores_still_stops_at_720p30():
    """A 4 thread, 4 GB virtual PC on a fast host timed x264 quickly and was offered 720p60 at 4500 kbps (sim PC,
    2026-11-28): the timing is the encode alone. A PC with room that encodes on the CPU keeps what it measured."""
    small = optimize.PcProfile(threads=4, memory_gb=4.0, codec="libx264", x264_ms_720=2.0)
    assert optimize.target(small, encodes=2).step == (720, 30)
    little_memory = optimize.PcProfile(threads=8, memory_gb=4.0, codec="libx264", x264_ms_720=1.0)
    assert optimize.target(little_memory, encodes=1).step == (720, 30)
    roomy = optimize.PcProfile(threads=16, memory_gb=32.0, codec="libx264", x264_ms_720=1.0)
    assert optimize.target(roomy, encodes=1).step == (1080, 60)


def test_a_lighter_cpu_preset_reaches_the_setting_x264_follows():
    """Optimize said "superfast preset" and set only the graphics-card preset: the recording still ran veryfast,
    because x264 follows its own CPU usage preset first (sim PC, 2026-11-28)."""
    from sprigcast.core.scene import EncoderSettings

    small = optimize.PcProfile(threads=4, memory_gb=4.0, codec="libx264", x264_ms_720=2.0)
    enc = EncoderSettings()
    wanted = optimize._encoder_wanted(small, optimize.target(small, 2), enc)
    assert wanted["preset"] == "p2" and wanted["x264_preset"] == "superfast"
    card = optimize.PcProfile(threads=16, memory_gb=32.0, codec="h264_nvenc")
    assert "x264_preset" not in optimize._encoder_wanted(card, optimize.target(card, 2), enc)


def test_optimize_checks_and_sets_in_one_click(monkeypatch):
    """Optimize (user 2026-12-01: one feature): no questions, what it sets and why, Fine-tune for the choices."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QDialog

    from sprigcast.app import optimize
    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])

    def fake(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps = 16, 32.0, "h264_nvenc", 20000
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", fake)])
    c = _collection()
    w = OptimizeWizard(c, run_in_thread=False, one_click=True)
    assert w.wants_stream.isChecked()  # the path streams
    w.test_upload.setChecked(False)
    app.processEvents()  # the checks start by themselves
    # (Petal 0.7) one page: the stages, the gauges and a switch for each change; no Adjust step
    assert w.pages.currentIndex() == 2 and w.go.text() == machine_words("Set for This PC", title=True) and not w.cancel.isHidden()
    assert w.back.isHidden()
    from sprigcast.app.wizard import ChangeRow

    rows = [w.change_rows.itemAt(i).widget() for i in range(w.change_rows.count())]
    assert rows and all(isinstance(r, ChangeRow) for r in rows) and len(rows) == len(w.plan.changes)
    rows[0].switch.click()  # off: that change stays as it is
    assert w._ticked() == w.plan.changes[1:]
    w.change_list.item(0).setCheckState(Qt.CheckState.Checked)  # the switch follows the tick
    assert rows[0].switch.isChecked()
    assert w.stage_title.text().startswith(optimize.STAGE_NAME[w.plan.quality])
    w.reject()  # (Maple, Mac build 21) ×, Escape or Cancel on this page changes nothing
    assert w.result() == QDialog.DialogCode.Rejected


def test_a_pc_that_draws_on_its_cpu_keeps_room_for_drawing():
    """Ubuntu virtual PC, build 31 (Dew row 167): 720p30 on x264 left the encoder behind within a second at
    "95% PC room used", as the speed test times the encode alone while the CPU draws every picture too."""
    gpu = optimize.PcProfile(threads=8, memory_gb=16.0, codec="libx264", x264_ms_720=4.0)
    cpu = optimize.PcProfile(threads=8, memory_gb=16.0, codec="libx264", x264_ms_720=4.0,
                             extra={"renderer": "llvmpipe (LLVM 17.0.6, 256 bits)"})
    assert optimize.software_drawn(cpu) and not optimize.software_drawn(gpu)
    assert optimize._px(optimize.pc_target(cpu).step) < optimize._px(optimize.pc_target(gpu).step)


def test_the_x264_speed_test_keeps_its_slower_half(monkeypatch):
    """One reading swung from 18.7 to 7.9 ms two minutes apart (Dew row 166): the slower of two halves is kept."""
    ticks = iter([0.0, 0.2, 1.0, 1.8])  # 200 ms, then 800 ms, for 20 frames each
    monkeypatch.setattr(optimize.time, "perf_counter", lambda: next(ticks))
    assert optimize.x264_speed(frames=40) == 40.0


def test_a_light_pc_fits_its_recordings_even_when_set_up_for_streaming():
    """Row 175 (build 32): Get started said "stream", Optimize picked 480p30 and left recordings at 1080p, 12000
    kbps and veryfast, and a 48 min recording lost 99% of its frames."""
    c = _collection()
    c.recording.encoder.x264_preset = "veryfast"
    p = optimize.PcProfile(threads=4, memory_gb=8.0, codec="libx264", x264_ms_720=17.0, upload_kbps=20000,
                           wants_record=False)
    optimize.plan(p, c).apply()
    assert c.recording.short_side is not None and c.recording.short_side <= 720
    assert c.recording.bitrate_kbps <= 8000 and c.recording.encoder.x264_preset != "veryfast"
    # Never more than its size needs: 480p was given 8000 kbps (Ubuntu test PC, build 33, row 175).
    assert c.recording.bitrate_kbps <= optimize.RECORDING_KBPS[c.recording.short_side]


def test_a_720p_canvas_streams_twitch_at_4500_not_6000():
    """Row 191 (Mac build 32): on a 1280x720 canvas Twitch got 720p60 at 6000 kbps, its 1080p number."""
    c = _collection()
    c.canvases[0].width, c.canvases[0].height = 1280, 720
    c.outputs[0].bitrate_kbps = 6000
    p = optimize.PcProfile(**STRONG, upload_kbps=40000)
    optimize.plan(p, c).apply()
    tw = c.outputs[0]
    assert (tw.fps, tw.bitrate_kbps) == (60, 4500)


def _strong():
    return optimize.PcProfile(threads=16, memory_gb=32.0, codec="h264_nvenc", upload_kbps=40000,
                              cpu_name="AMD Ryzen 7 8700F")


def test_a_pc_that_is_already_full_is_not_given_1080p60():
    """User's PC, 2026-12-03: 1080p60 on four encoders "with room left" while the CPU sat above 90%."""
    c = _collection()
    p = _strong()
    assert optimize.recommended_step(p, c) == (1080, 60)
    p.extra[optimize.BUSY] = 93.0
    assert optimize.recommended_step(p, c) == (720, 30)
    assert "93% busy" in optimize.plan(p, c).headline
    p.extra[optimize.BUSY] = 65.5  # row 212 (build 35): Camera Hub, Stream Deck, Streamer.bot and SprigCast open
    assert optimize.recommended_step(p, c) == (720, 60)
    p.extra[optimize.BUSY] = 40.0
    assert optimize.recommended_step(p, c) == (1080, 60) and optimize.measured_limits(p)[2] == []


def test_slow_drawing_holds_the_frame_rate_then_the_size():
    c = _collection()
    p = _strong()
    p.extra[optimize.DRAW_MS] = 9.0  # fits a 60 fps slot (16.7 ms) with room
    assert optimize.recommended_step(p, c) == (1080, 60)
    p.extra[optimize.DRAW_MS] = 14.0  # most of a 60 fps slot
    assert optimize.recommended_step(p, c) == (1080, 30)
    p.extra[optimize.DRAW_MS] = 26.0  # most of a 30 fps slot too
    assert optimize.recommended_step(p, c) == (720, 30)


def test_the_engines_drawing_test_picks_when_no_garden_is_drawing_yet(monkeypatch):
    """Oak's speed test (sprigcore.speed_test): a typical bloom at 1080p, timed on a device of its own. Used when the
    open garden gives no drawing time (first start, an empty garden); the garden's own reading wins when there is
    one. An engine without the test skips the check."""
    c = _collection()
    p = _strong()
    monkeypatch.setattr(optimize, "_speed_test", lambda: None)
    assert "drawing" not in [ch.key for ch in optimize.CHECKS if ch.when(p)]
    timed = {"width": 1920, "height": 1080, "draw_ms": 4.0, "blur_ms": 9.0, "nv12_ms": 1.0, "cpu_rows_ms": 0.4}
    monkeypatch.setattr(optimize, "_speed_test", lambda: lambda w, h: dict(timed))
    assert "drawing" in [ch.key for ch in optimize.CHECKS if ch.when(p)]
    assert optimize._check_drawing(p) == "4.0 ms a 1080p frame"
    assert optimize.recommended_step(p, c) == (1080, 60)  # 5 ms of a 16.7 ms slot
    p.extra[optimize.SPEED].update(draw_ms=14.0)  # 15 ms with the NV12: most of a 60 fps slot
    assert optimize.recommended_step(p, c) == (1080, 30)
    assert "the drawing test took 15 ms a frame" in optimize.measured_limits(p)[2]
    p.extra[optimize.SPEED].update(draw_ms=40.0, nv12_ms=4.0)  # 44 ms at 1080p, 19.6 at 720p: 720p30 fits
    assert optimize.recommended_step(p, c) == (720, 30)
    p.extra[optimize.SPEED].update(draw_ms=80.0, nv12_ms=10.0)  # 40 ms at 720p, 17.8 at 480p
    assert optimize.recommended_step(p, c) == (480, 30)
    p.extra[optimize.DRAW_MS] = 6.0  # the garden really draws in 6 ms: that counts
    assert optimize.recommended_step(p, c) == (1080, 60)
    monkeypatch.setattr(optimize, "_speed_test", lambda: lambda w, h: None)
    assert optimize._check_drawing(optimize.PcProfile()) == "Couldn't tell"


def test_the_load_check_reads_the_cpu_the_card_and_the_drawing(monkeypatch):
    monkeypatch.setattr(optimize, "cpu_busy", lambda *a, **k: 91.4)
    p = _strong()
    p.extra[optimize.SAMPLES] = [{"draw_ms": 6.0, "fps": 60.0, "target": 60, "gpu": 40.0},
                                 {"draw_ms": 6.5, "fps": 59.8, "target": 60, "gpu": 44.0},
                                 {"draw_ms": 30.0, "fps": 60.0, "target": 60, "gpu": 97.0}]  # one spike doesn't count
    said = optimize._check_load(p)
    assert said == "Processor 91% · Graphics 44% · 6.5 ms a frame"
    assert p.extra[optimize.BUSY] == 91.4 and p.extra[optimize.DRAW_MS] == 6.5 and p.extra[optimize.GPU_BUSY] == 44.0
    assert "load" in [ch.key for ch in optimize.CHECKS]
    monkeypatch.undo()
    busy = optimize.cpu_busy(seconds=0.06, samples=3)
    assert busy is None or 0 <= busy <= 100
    assert optimize._check_load(optimize.PcProfile()) != ""  # nothing from the window: still answers


def test_a_busy_graphics_card_or_frames_already_late_lower_the_pick():
    c = _collection()
    p = _strong()
    p.extra[optimize.GPU_BUSY] = 96.0  # a game has the card
    assert optimize.recommended_step(p, c) == (720, 30)
    p.extra[optimize.GPU_BUSY] = 70.0
    assert optimize.recommended_step(p, c) == (720, 60)
    p.extra["drawn_target"] = 30  # (Maple, Mac build 22) 70% busy at 30 a second: 60 would fill the card
    assert optimize.recommended_step(p, c) == (720, 30)
    assert "graphics card is already 70% busy at 30 frames a second" in optimize.plan(p, c).headline
    del p.extra["drawn_target"]
    p.extra[optimize.GPU_BUSY] = 96.0
    assert "graphics card is already 96% busy" in optimize.plan(p, c).headline
    p = _strong()
    p.extra[optimize.DRAWN], p.extra["drawn_target"] = 0.8, 60  # 48 of 60 before anything is sent
    assert optimize.recommended_step(p, c) == (1080, 30)
    p.extra["drawn_target"] = 30  # behind at 30 too
    assert optimize.recommended_step(p, c) == (720, 30)


def test_the_gauge_never_reads_below_what_is_in_use_now():
    c = _collection()
    p = _strong()
    quiet = optimize.room(p, c, (720, 60))[0]
    p.extra[optimize.BUSY] = 93.0
    assert quiet < 93 and optimize.room(p, c, (720, 60))[0] == 93


def test_the_wizard_collects_readings_from_the_window(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.wizard import OptimizeWizard

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(optimize, "cpu_busy", lambda *a, **k: 30.0)

    def parts(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps = 16, 32.0, "h264_nvenc", 40000
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", parts),
                                             optimize.Check("load", "Load", optimize._check_load)])
    w = OptimizeWizard(_collection(), run_in_thread=False)
    w.loads = lambda: {"draw_ms": 15.0, "fps": 60.0, "target": 60, "gpu": 20.0}
    w.test_upload.setChecked(False)
    w.start_checks()
    assert w.profile.extra[optimize.DRAW_MS] == 15.0 and w.plan.recommended == (1080, 30)


def test_an_intel_mac_on_apples_encoder_is_held_to_720p60(monkeypatch):
    """The user's 2018 MacBook Pro (Intel UHD 630) streaming on VideoToolbox was offered 1080p60 (build 34)."""
    from sprigcast.output import recorder

    monkeypatch.setattr(recorder, "apple_silicon", lambda: False)
    mac = optimize.PcProfile(threads=12, memory_gb=16, codec="h264_videotoolbox", upload_kbps=30_000)
    if not mac.hardware:
        pytest.skip("VideoToolbox doesn't count as a hardware encoder here")
    assert optimize._parts_target(mac).step == (720, 60)
    monkeypatch.setattr(recorder, "apple_silicon", lambda: True)
    assert optimize._parts_target(mac).step == (1080, 60)


def test_optimize_never_raises_a_place_above_what_it_is_set_to():
    """Row 212 (build 35): every place set to 720p60 at 4500 kbps; Optimize raised YouTube's vertical to
    1080x1920 at 9000 kbps on a PC with room. Its own pick only lowers; a stage picked by hand still raises."""
    c = _collection()
    tw, tt = c.outputs
    tt.size, tt.bitrate_kbps, tt.service = (720, 1280), 4500, "youtube"
    tw.size, tw.bitrate_kbps = (1280, 720), 4500
    p = _strong()
    plan = optimize.plan(p, c)
    plan.apply()
    assert min(tw.size) == 720 and tw.bitrate_kbps <= 4500
    assert min(tt.size) == 720 and tt.bitrate_kbps <= 4500
    # Four encodes at 1080p60 read 67% of the PC, yellow: Optimize stays at the 720p60 they're set to, in the green
    # (user's PC, V1, 2026-12-03), so nothing is "kept" below what it suggests.
    assert plan.quality == (720, 60) and optimize.room(p, c, plan.quality)[0] <= optimize.GREEN_PCT
    p.extra[optimize.QUALITY] = (1080, 60)
    labels = [ch.label for ch in optimize.plan(p, c).changes]
    assert "Twitch: 1920×1080, 60 fps, 6000 kbps" in labels


@pytest.mark.parametrize("profile", [
    dict(STRONG, upload_kbps=20000),
    dict(STRONG, upload_kbps=6000),
    dict(threads=8, memory_gb=16.0, codec="h264_nvenc", upload_kbps=12000),
    dict(threads=4, memory_gb=8.0, codec="libx264", x264_ms_720=9.0, upload_kbps=8000),
    dict(threads=2, memory_gb=4.0, codec="libx264", x264_ms_720=30.0, upload_kbps=3000),
])
@pytest.mark.parametrize("record", [False, True])
def test_what_optimize_picks_keeps_every_gauge_green(profile, record):
    """User 2026-12-03: "the whole point of optimize is to suggest the most accurate option to keep all checks in the
    green". Two canvases streaming, with and without recording both: the pick reads at or under GREEN_PCT on both
    gauges whenever the lightest step does."""
    c = _collection()
    c.recording.canvases = ["horizontal", "vertical"]
    p = optimize.PcProfile(**profile, wants_record=record)
    plan = optimize.plan(p, c)
    pc, upload = optimize.room(p, c, plan.quality)
    least_pc, least_upload = optimize.room(p, c, optimize.LADDER[-1])
    assert pc <= max(optimize.GREEN_PCT, least_pc)
    assert upload is None or upload <= max(optimize.GREEN_PCT, least_upload or 0)
    # and the most it can: one step up would leave the green (or there is no step up)
    at = optimize.LADDER.index(plan.quality)
    if at > 0 and least_pc <= optimize.GREEN_PCT and plan.quality == optimize.pc_target(p, optimize._encodes(p, c), c).step:
        up_pc, up_upload = optimize.room(p, c, optimize.LADDER[at - 1])
        assert up_pc > optimize.GREEN_PCT or (up_upload or 0) > optimize.GREEN_PCT or \
            optimize.LADDER[at - 1] > optimize._parts_target(p, optimize._encodes(p, c)).step


def test_a_game_that_already_fills_the_card_is_said_not_room_left(monkeypatch):
    """No setting can be green when the game alone uses 75% of the graphics card: the done page says why and what
    helps, never "with room left for your game"."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])

    def fake(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps = 16, 32.0, "h264_nvenc", 20000
        p.extra[optimize.GPU_BUSY] = 75.0
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", fake)])
    w = OptimizeWizard(_collection(), run_in_thread=False, one_click=True)
    w.test_upload.setChecked(False)
    app.processEvents()
    text = w.headline.text()
    assert "room left" not in text and machine_words("can't keep this PC in the green") in text and "75%" in text
    assert "frame rate" in text
    w.reject()



def test_how_busy_result_is_short_enough_to_fit(monkeypatch):
    """Lichen, build 48 (Ubuntu 1280x800): the "How busy this PC is" result ran past the Optimize window's right
    edge. It's kept short instead of wrapping (the UI keeps its look at every size)."""
    monkeypatch.setattr(optimize, "cpu_busy", lambda: 34.0)
    p = optimize.PcProfile()
    p.extra[optimize.SAMPLES] = [{"gpu": 20.0, "draw_ms": 4.2, "fps": 40, "target": 60}] * 3
    said = optimize._check_load(p)
    assert said == "Processor 34% · Graphics 20% · 4.2 ms a frame · 67% frames on time"
    assert len(said) <= 70  # (0.7: "Processor"/"Graphics" as the rows say, Petal; the row wraps it if need be)


def test_an_over_its_limit_pc_with_nothing_to_lower_is_not_told_it_fits(monkeypatch):
    """Lichen, Ubuntu VM, 0.6 build 5: "over its limit ... expect missed frames" sat above "Everything already fits
    this PC" when the stream was already at the lightest stage."""
    from PySide6.QtWidgets import QApplication, QLabel

    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])

    def fake(p):
        p.threads, p.memory_gb, p.codec, p.upload_kbps, p.x264_ms_720 = 4, 8.0, "libx264", 40000, 23.0
        p.extra[optimize.BUSY] = 85.0
        return "fake"

    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("all", "Everything", fake)])
    w = OptimizeWizard(_collection(), run_in_thread=False, one_click=True)
    w.test_upload.setChecked(False)
    app.processEvents()
    pc, _ = optimize.room(w.profile, w.collection, w.plan.quality)
    assert pc > 100 and tuple(w.plan.quality) == optimize.STAGES[0][1]
    assert "even at the lightest setting" in w.headline.text() and "A lower stage" not in w.headline.text()
    w.plan.changes = []  # the stream already at the lightest stage: nothing for Optimize to change
    monkeypatch.setattr(optimize, "plan", lambda *a, **k: w.plan)
    w._fill_plan()
    rows = [w.change_rows.itemAt(i).widget() for i in range(w.change_rows.count())]
    said = " ".join(r.text() for r in rows if isinstance(r, QLabel))
    assert "already fits" not in said and "Nothing left for Optimize to lower" in said
    w.reject()


def test_a_light_stream_proves_only_what_it_carried():
    from types import SimpleNamespace as NS

    def st(**kw):
        return NS(**{"frames": 12409, "dropped": 0, "reconnects": 0, "autopilot": None, "bitrate_kbps": 6000, **kw})

    # 3.5 minutes of a still "Starting soon" bloom: 204 kbps of a 6000 set (Maple, build 9 Mac, 2026-12-11)
    assert optimize.proven_kbps([st(bytes_out=204 * 1000 // 8 * 210)], 160, 210) == 204
    # close to what was set: it proves the set bitrate
    assert optimize.proven_kbps([st(bytes_out=5900 * 1000 // 8 * 210)], 160, 210) == 6160


def test_a_place_optimize_lowered_for_many_places_comes_back_when_fewer_are_on():
    """Zoosie (build 15): Optimize cut Twitch from 1080p60 6000 to 720p30 2400 for four places, then he streamed to
    two and it was never given back (viewers saw 1080p60 at 2400: fuzzy)."""
    c = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)],
        outputs=[Output(id=f"o{n}", type="stream", service=s, canvas="horizontal", bitrate_kbps=6000, enabled=True,
                        fps=60) for n, s in enumerate(("twitch", "kick", "youtube", "custom"))])
    p = optimize.PcProfile(**STRONG, upload_kbps=17287)
    optimize.plan(p, c).apply()
    tw = c.outputs[0]
    assert tw.bitrate_kbps < 3000 and tw.optimize_cut["was"] == [1920, 1080, 60, 6000]
    for o in c.outputs[2:]:
        o.enabled = False
    p = optimize.PcProfile(**STRONG, upload_kbps=17287)
    optimize.plan(p, c).apply()
    assert tw.bitrate_kbps >= 4500 and min(tw.size or (1920, 1080)) >= 720  # given back, as far as the upload goes
    c.outputs[1].enabled = False  # alone: all the way back to what you had, never past it
    optimize.plan(optimize.PcProfile(**STRONG, upload_kbps=50000), c).apply()
    assert (tw.size, tw.fps, tw.bitrate_kbps) == (None, 60, 6000) and tw.optimize_cut is None


def test_a_place_changed_by_hand_after_optimize_is_yours():
    c = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60)],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", bitrate_kbps=3000,
                        enabled=True, fps=60, optimize_cut={"was": [1920, 1080, 60, 6000],
                                                            "set": [1280, 720, 30, 2400]})])
    optimize.plan(optimize.PcProfile(**STRONG, upload_kbps=50000), c).apply()
    assert c.outputs[0].bitrate_kbps <= 3000  # set by hand since Optimize: never raised past it


def test_a_long_stream_with_a_few_short_dips_is_clean_and_old_trouble_is_ignored():
    """Maple, Mac build 16: three 24/7 streams (5 h, 8 h, 3 h) at 4,160 kbps with 14, 5 and 2 auto-pilot dips of about
    12 s, 0.04% dropped, were kept as trouble; the upload was then said to carry 3.3 Mbps and going live was
    stopped, on a line that carried 9.9 Mbps for 32 hours."""
    import time as _time
    from types import SimpleNamespace as NS

    pilot = NS(steps_down=14, lowered_s=14 * 12.0, pc_busy=0)
    st = NS(frames=532_292, dropped=195, reconnects=0, autopilot=pilot, bitrate_kbps=4000)
    out = optimize.stream_outcome([st], 160, 5 * 3600)
    assert out["ok"] and out["kbps"] == 4160 and out["v"] == optimize.OUTCOME_VERSION
    # Down for a quarter of an hour of the hour: trouble
    st = NS(frames=200_000, dropped=10, reconnects=0, autopilot=NS(steps_down=3, lowered_s=900.0, pc_busy=0),
            bitrate_kbps=4000)
    assert not optimize.stream_outcome([st], 160, 3600)["ok"]
    # Lines kept by builds 14-16 (no "v") that said trouble count for nothing
    now = _time.time()
    kept = [{"when": now - 3600 * i, "kbps": 4160, "ok": False} for i in range(3)]
    assert optimize.trouble_limit(kept, now) is None and optimize.history_note(kept, now) == ""
    # Never under what a recent stream carried cleanly
    mixed = [{"when": now - 3600 * i, "kbps": 13660, "ok": False, "v": 2} for i in range(3)]
    mixed.append({"when": now - 86400, "kbps": 12000, "ok": True, "v": 2})
    assert optimize.trouble_limit(mixed, now) == 12000


def test_the_stream_doctor_is_not_held_by_the_stream_history():
    """The history only guides Optimize: as a check it stopped the 24/7 going live (Maple, Mac build 16)."""
    import json
    import time as _time

    from sprigcast.app import doctor

    s = _Kept()
    s.setValue(optimize.MEASURED, 20600)
    s.setValue(optimize.HISTORY, json.dumps([{"when": _time.time(), "kbps": 4160, "ok": False, "v": 2}] * 3))
    assert doctor.usable_upload(s) == int(20600 * optimize.UPLOAD_SHARE)


def test_the_log_says_how_each_stream_was_kept_and_what_optimize_reads(caplog):
    """docs/log-lines.md: a stream kept as trouble, and the limit it puts on Optimize, show in the log."""
    import logging
    from types import SimpleNamespace as NS

    s = _Kept()
    st = NS(frames=532_292, dropped=195, reconnects=0, autopilot=NS(steps_down=14, lowered_s=168.0, pc_busy=0),
            bitrate_kbps=4000)
    with caplog.at_level(logging.INFO, logger="sprigcast.app.optimize"):
        optimize.remember_proven(s, None, optimize.stream_outcome([st], 160, 5 * 3600))
    line = next(r.getMessage() for r in caplog.records if "stream history keeps" in r.getMessage())
    assert "as clean at 4160 kbps" in line and "place 1: 0.04% dropped, 0 reconnects, 1% of the time lowered" in line
    assert "why" not in optimize.load_history(s)[0]


def _asked_settings(name):
    from PySide6.QtCore import QCoreApplication, QSettings

    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    return QSettings()


def test_a_cancelled_optimize_keeps_nothing_it_measured(monkeypatch):
    """Dew, build 18: cancelled at step 6, the saved upload still went from 36,146 to 30,189 kbps and the Going Live
    header from about 36 to about 30 Mbps. Only Apply keeps what was measured."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])
    s = _asked_settings("OptimizeCancelKeepsNothing")
    s.setValue(optimize.MEASURED, 36146)
    s.setValue(optimize.TWITCH_TEST_OK, True)

    def upload(p):
        p.upload_kbps = 30189
        p.extra["upload_source"] = "Twitch"
        return "30.2 Mbps"

    monkeypatch.setattr(optimize, "_measure_upload", upload)
    fake = [optimize.Check("upload", "Upload speed", optimize._check_upload, when=lambda p: True)]
    monkeypatch.setattr(optimize, "CHECKS", fake)
    w = OptimizeWizard(_collection(), run_in_thread=False, one_click=True)
    app.processEvents()
    w.reject()
    assert int(s.value(optimize.MEASURED)) == 36146
    w = OptimizeWizard(_collection(), run_in_thread=False, one_click=True)
    app.processEvents()
    w._apply()
    assert int(s.value(optimize.MEASURED)) == 30189
    s.clear()


def test_the_twitch_test_stream_is_asked_for_once_before_it_runs(monkeypatch, caplog):
    """Dew, build 18: Optimize's step 7 of 7 started a hidden test stream to Twitch by itself."""
    import logging

    from PySide6.QtWidgets import QApplication

    from sprigcast.app import message
    from sprigcast.app.wizard import OptimizeWizard

    app = QApplication.instance() or QApplication([])
    s = _asked_settings("OptimizeAsksTwitch")
    seen = []
    monkeypatch.setattr(optimize, "_measure_upload",
                        lambda p: seen.append(bool(p.extra.get("no_twitch_test"))) or "fine")
    monkeypatch.setattr(optimize, "CHECKS", [optimize.Check("upload", "Upload speed", optimize._check_upload,
                                                            when=lambda p: True, describe=optimize._upload_label)])
    answers = [False, True]
    asked = []
    monkeypatch.setattr(message, "confirm", lambda *a, **k: asked.append(a[1]) or answers.pop(0))
    with caplog.at_level(logging.INFO, logger="sprigcast.app.wizard"):
        for _ in range(3):
            w = OptimizeWizard(_collection(), run_in_thread=False, one_click=True)
            app.processEvents()
            w.reject()
    assert len(asked) == 2  # no, then yes; not a third time
    assert seen == [True, False, False]  # declined: Cloudflare's test; then Twitch's
    assert any("Twitch test stream was declined" in r.getMessage() for r in caplog.records)
    s.clear()


def test_a_cancel_during_the_checks_is_logged_without_a_made_up_quality(tmp_path, monkeypatch, caplog):
    """Dew, build 18: "closed without changes; the PC carries up to 0p0 ... 0 of 0 change(s) set"."""
    import logging

    import keyring
    from PySide6.QtWidgets import QApplication, QDialog

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    s = _asked_settings("OptimizeCancelLog")
    from sprigcast.app import main_window
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        monkeypatch.setattr(main_window, "modal", lambda wizard: QDialog.DialogCode.Rejected)
        with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
            assert not w.open_optimizer()
        lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("optimize:")]
        assert any("cancelled during the checks" in line for line in lines)
        assert not any("0p0" in line for line in lines)
    finally:
        w.close()
        s.clear()
