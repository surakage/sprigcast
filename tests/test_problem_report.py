import io
import json
import os
import sys
import urllib.error
import zipfile
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import problem_report, tester_report  # noqa: E402
from sprigcast.app.crash_report import Crash  # noqa: E402

CRASH = Crash(started="2026-11-16 21:42:05", cause="access violation", module="nvcuda64.dll",
              where="render.py, line 120 in draw")


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def logs(tmp_path, monkeypatch):
    folder = tmp_path / "Logs"
    folder.mkdir()
    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(folder))
    (folder / f"sprigcast {datetime.now():%Y-%m-%d}.log").write_text(
        "WARNING stream dropped in C:\\Users\\surar\\Videos\n", encoding="utf-8")
    monkeypatch.setattr(tester_report.Scrubber, "for_this_pc",
                        classmethod(lambda cls, secrets=(): cls(secrets, ["surar"])))
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    return folder


def _read(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode("utf-8") for n in z.namelist()}


def test_with_the_box_ticked_it_is_the_export_report_plus_the_note(app, logs, tmp_path):
    path = problem_report.make(tmp_path / "r.zip", "Switched to BRB as surar, then it froze.", True, CRASH)
    files = _read(path)
    assert "about.txt" in files and any(n.startswith("logs/sprigcast ") for n in files)
    assert files["note.txt"] == "Switched to BRB as you, then it froze.\n"
    assert "Crash: Access violation in nvcuda64.dll (at render.py, line 120 in draw)" in files["summary.txt"]
    assert "surar" not in "".join(files.values())
    rows = problem_report.contents(path)
    assert rows[0][0] == "Your note"
    system = {"win32": "Windows build", "darwin": "macOS version"}.get(sys.platform, "Linux distro and version")
    assert ("summary.txt", f"Version, {system}, what crashed") in rows  # each system's own (Maple, Mac build 21)
    assert any(name == "Log" for name, _ in rows)


def test_unticked_it_is_only_the_note_version_and_cause(app, logs, tmp_path):
    files = _read(problem_report.make(tmp_path / "r.zip", "", False, CRASH))
    assert sorted(files) == ["summary.txt"]
    assert "SprigCast " in files["summary.txt"] and "Report: crash" in files["summary.txt"]


def test_send_posts_the_zip_and_returns_the_number(tmp_path):
    path = tmp_path / "r.zip"
    path.write_bytes(b"PK\x03\x04zip")
    seen = {}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(request, timeout):
        seen.update(url=request.full_url, body=request.data, headers=dict(request.header_items()))
        return Reply(json.dumps({"id": "SC-7F3K2M"}).encode())

    assert problem_report.send(path, "crash", "Access violation in nvcuda64.dll", url="https://x/v1/report",
                               opener=opener) == "SC-7F3K2M"
    assert seen["url"] == "https://x/v1/report" and seen["body"] == b"PK\x03\x04zip"
    assert seen["headers"]["Content-type"] == "application/zip"
    assert seen["headers"]["X-sprigcast-kind"] == "crash"

    def offline(request, timeout):
        raise urllib.error.URLError("no connection")

    with pytest.raises(OSError, match="no connection"):
        problem_report.send(path, "crash", opener=offline)


def test_crash_card_reads_like_the_mock(app):
    card = problem_report.ReportCard(None, CRASH)
    texts = [w.text() for w in card.findChildren(type(card.send_button))]
    assert card.windowTitle() == "SprigCast Closed Unexpectedly"
    assert "Send Report" in texts and "Not Now" in texts and "See What's Sent" in texts
    assert card.include.isChecked()
    assert problem_report.crash_line(CRASH).startswith("Access violation in nvcuda64.dll · started ")
    plain = problem_report.ReportCard(None)
    assert plain.windowTitle() == "Report a Problem" and plain.kind() == "problem"


def _run(app, thread):
    thread.join(10)
    for _ in range(20):
        app.processEvents()


def test_send_report_from_the_help_menu_and_fall_back_to_the_desktop(app, logs, tmp_path, monkeypatch):
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="h1", name="Main", canvas="horizontal")],
                          active_scenes={"horizontal": "h1"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        help_menu = [a.menu() for a in w.menuBar().actions() if a.text() == "&Help"][0]
        assert "Send Feedback…" in [a.text() for a in help_menu.actions()]
        from sprigcast.app import feedback_card

        w.report_problem()  # Help → Send Feedback opens "Help SprigCast Grow"
        assert any(isinstance(c, feedback_card.FeedbackCard) and c.isVisible() for c in app.topLevelWidgets())
        sent = []
        card = problem_report.ask(w, sender=lambda path, kind, cause: sent.append((kind, path)) or "SC-ABC234",
                                  show_result=False)
        assert card.isVisible() and not card.isModal()  # it doesn't hold the window (it froze it 404-660 ms)
        card.accept()  # Send report
        _run(app, card.upload)
        assert sent and sent[0][0] == "problem"

        desktop = tmp_path / "Desktop"
        monkeypatch.setattr(tester_report, "default_folder", lambda: desktop)

        def offline(path, kind, cause):
            raise OSError("no connection")

        card = problem_report.ask(w, CRASH, sender=offline, show_result=False)
        from PySide6.QtWidgets import QApplication

        # The crash card doesn't hold the window (or the Control API, which runs on its events) either.
        assert card.isVisible() and not card.isModal() and QApplication.activeModalWidget() is None
        assert w.isEnabled()
        card.accept()
        _run(app, card.upload)
        saved = list(desktop.glob("SprigCast report *.zip"))
        assert len(saved) == 1 and "summary.txt" in zipfile.ZipFile(saved[0]).namelist()
    finally:
        w.close()


def test_the_inbox_config_serves_the_address_the_app_sends_to():
    import tomllib
    from pathlib import Path
    from urllib.parse import urlparse

    config = tomllib.loads((Path(__file__).parents[1] / "integrations/report-inbox/wrangler.toml").read_text())
    hosts = [r["pattern"] for r in config.get("routes", []) if r.get("custom_domain")]
    assert urlparse(problem_report.REPORT_URL).hostname in hosts  # top level, not filed under a table
    assert config["ratelimits"][0]["simple"] == {"limit": 5, "period": 60}


# Send Feedback (V1) ------------------------------------------------------------------------------------------


def _picture(path, w, h, noisy=False):
    import numpy as np
    from PySide6.QtGui import QImage

    if noisy:  # a photo: doesn't squeeze, so it goes as a JPG
        data = np.random.default_rng(1).integers(0, 255, (h, w, 4), dtype=np.uint8)
        data[..., 3] = 255
        image = QImage(data.tobytes(), w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
    else:
        image = QImage(w, h, QImage.Format.Format_RGB32)
        image.fill(0x336699)
    image.setText("Location", "surar's house")  # details a picture can carry; never sent
    assert image.save(str(path))
    return path


def test_feedback_has_its_kind_title_pictures_and_clip(app, logs, tmp_path):
    shots = [_picture(tmp_path / "a.png", 3840, 2160), _picture(tmp_path / "b.jpg", 640, 360)]
    (tmp_path / "notes.txt").write_text("not a picture")
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"\0" * 5000)
    path = problem_report.make(tmp_path / "r.zip", "The Idea button is lovely.", False, kind="idea",
                               title="  Let me   pick\nthe chip colour as surar ", clip=clip,
                               images=[*shots, tmp_path / "notes.txt"])
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        summary = z.read("summary.txt").decode()
        big = z.read("attachments/picture 1.png")
    assert "Report: idea" in summary and "Title: Let me pick the chip colour as you" in summary
    assert {"attachments/picture 1.png", "attachments/picture 2.png", "attachments/clip.mp4"} <= set(names)
    assert not any("picture 3" in n for n in names)  # the text file isn't a picture
    from PySide6.QtGui import QImage

    shrunk = QImage.fromData(big)
    assert (shrunk.width(), shrunk.height()) == (1920, 1080) and b"surar" not in big
    rows = dict(problem_report.contents(path))
    assert rows["Picture 1"].endswith("KB") and rows["Clip"].startswith("Screen clip")


def test_a_photo_goes_as_jpg_and_what_doesnt_fit_is_named(app, logs, tmp_path, monkeypatch):
    photo = _picture(tmp_path / "photo.png", 1600, 900, noisy=True)
    data, ext = problem_report.picture_bytes(photo)
    assert ext == "jpg" and data[:2] == b"\xff\xd8"
    monkeypatch.setattr(problem_report, "INBOX_MAX", len(data) + problem_report.ROOM_KEPT + 4096)
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"\0" * 50_000)
    path = problem_report.make(tmp_path / "r.zip", "", False, kind="bug", images=[photo, photo], clip=clip)
    with zipfile.ZipFile(path) as z:
        assert "attachments/picture 1.jpg" in z.namelist() and "attachments/picture 2.jpg" not in z.namelist()
        assert "Left out (over the 8 MB a report can be): picture 2, the clip" in z.read("summary.txt").decode()


def test_feedback_kind_and_title_reach_the_inbox(app, logs, tmp_path):
    sent = []
    thread = problem_report.send_report(None, "note", False, sender=lambda p, k, c: sent.append((k, c)) or "SC-1",
                                        show_result=False, kind="question", title="Where do\nclips go?")
    thread.join(10)
    assert sent == [("question", "Where do clips go?")]
    thread = problem_report.send_report(None, "", False, sender=lambda p, k, c: sent.append((k, c)) or "SC-2",
                                        show_result=False, kind="nonsense")
    thread.join(10)
    assert sent[-1] == ("problem", "")


def test_the_automatic_chips(app, monkeypatch):
    from types import SimpleNamespace

    from sprigcast.app import logbook

    monkeypatch.setattr(logbook._warnings, "count", 0)
    camera = SimpleNamespace(kind="camera", name="Camera", settings={"name": "Facecam MK.2"})
    card = SimpleNamespace(kind="camera", name="HD60 X", settings={})
    window = SimpleNamespace(collection=SimpleNamespace(sources=[camera, SimpleNamespace(kind="image", name="x",
                                                                                         settings={}), card]))
    chips = problem_report.auto_summary(window)
    assert chips[0] == "Log · No Warnings" and chips[-1] == "Facecam MK.2 · HD60 X"
    assert chips[2] == logbook._version() and "×" in chips[1]
    logbook._warnings.handle(__import__("logging").makeLogRecord({"levelno": 30, "msg": "x"}))
    logbook._warnings.handle(__import__("logging").makeLogRecord({"levelno": 40, "msg": "y"}))
    assert problem_report.auto_summary(None)[0] == "Log · 2 Warnings"


def test_a_window_screenshot(app):
    from PySide6.QtWidgets import QLabel

    w = QLabel("SprigCast")
    w.resize(320, 200)
    path = problem_report.grab_screenshot(w, "window")
    from PySide6.QtGui import QImage

    assert path.suffix == ".png" and QImage(str(path)).width() == 320
    assert problem_report.grab_screenshot(None, "canvas") is None  # nothing drawing: no picture, no error


def test_a_screen_clip_records_the_canvas_while_nothing_is_live(app, monkeypatch):
    import time
    from types import SimpleNamespace

    import av
    import numpy as np

    from sprigcast.output import recorder
    from sprigcast.render.engine import Frame

    monkeypatch.setattr(recorder, "resolve_codec", lambda enc=None, streaming=False: "libx264")
    taps, sound = {}, {}
    w, h = 640, 360
    engine = SimpleNamespace(
        add_frame_tap=lambda cid, cb, size=None: taps.__setitem__(cid, cb),
        remove_frame_tap=lambda cid, cb: taps.pop(cid, None),
        mixer=SimpleNamespace(add_tap=lambda cb, tracks: sound.__setitem__("cb", cb),
                              remove_tap=lambda cb: sound.pop("cb", None)))
    window = SimpleNamespace(engine=engine, collection=SimpleNamespace(
        canvases=[SimpleNamespace(id="horizontal", enabled=True, width=w, height=h, fps=30)]))
    got = []
    clip = problem_report.start_clip(window, seconds=60, done=got.append)
    assert "horizontal" in taps and "cb" in sound
    t0 = time.perf_counter() + 0.3
    data = np.full((h, w, 4), 90, dtype=np.uint8).tobytes()
    for i in range(45):
        taps["horizontal"](Frame("horizontal", w, h, data, t0 + i / 30))
        if i % 10 == 0:
            time.sleep(0.05)
    clip.stop()
    assert not taps and not sound  # untapped at once: nothing more is encoded
    deadline = time.monotonic() + 20
    while not got and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert got and got[0] is not None and got[0].suffix == ".mp4"
    with av.open(str(got[0])) as f:
        stream = f.streams.video[0]
        assert (stream.codec_context.width, stream.codec_context.height) == (640, 360)  # x264: 480p at most
