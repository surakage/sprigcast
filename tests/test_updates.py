"""Auto updater: finding a release, downloading and checking its installer, and never updating on air."""

import hashlib
import io
import os
import urllib.error
from pathlib import Path

import pytest

from sprigcast import __version__, update


@pytest.fixture(autouse=True)
def _windows_releases(monkeypatch):
    """These read Windows' Setup from each release (Mac and Linux downloads: test_update_unix.py)."""
    monkeypatch.setattr(update, "windows", lambda: True)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SETUP = b"pretend installer " * 1000
SETUP_HASH = hashlib.sha256(SETUP).hexdigest()


def _release_json(version="9.0.0", **extra):
    data = {
        "tag_name": f"v{version}",
        "draft": False,
        "prerelease": False,
        "body": "### Live screen\n\n- Something nice.",
        "html_url": f"https://github.com/surakage/sprigcast/releases/tag/v{version}",
        "assets": [
            {"name": f"SprigCast-Setup-{version}.exe", "size": len(SETUP),
             "browser_download_url": f"https://example.test/SprigCast-Setup-{version}.exe"},
            {"name": "SHA256.txt", "size": 200, "browser_download_url": "https://example.test/SHA256.txt"},
        ],
    }
    data.update(extra)
    return data


class _Reply(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def _opener(pages: dict[str, bytes]):
    def open_(request, timeout=None):
        url = request.full_url
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return _Reply(pages[url])
    return open_


# Versions and releases ----------------------------------------------------------------


def test_versions_compare_by_number():
    assert update.parse_version("v0.2.10") == (0, 2, 10)
    assert update.parse_version("0.3.0-beta") is None
    assert update.is_newer("0.2.10", "0.2.9")
    assert not update.is_newer("0.2.0", "0.2.0")
    assert not update.is_newer("0.1.9", "0.2.0")
    assert not update.is_newer("nightly", "0.2.0")


def test_a_release_needs_its_installer_and_hashes():
    release = update.release_from_json(_release_json())
    assert release.version == "9.0.0"
    assert release.installer_name == "SprigCast-Setup-9.0.0.exe"
    assert release.installer_size == len(SETUP)
    assert "Something nice" in release.notes
    no_hashes = _release_json()
    no_hashes["assets"] = no_hashes["assets"][:1]
    assert update.release_from_json(no_hashes) is None
    assert update.release_from_json(_release_json(prerelease=True)) is None
    assert update.release_from_json(_release_json(draft=True)) is None


def test_no_releases_yet_is_not_an_error():
    assert update.fetch_latest(opener=_opener({})) is None
    import json

    pages = {update.LATEST_URL: json.dumps(_release_json()).encode()}
    assert update.fetch_latest(opener=_opener(pages)).version == "9.0.0"


def test_hash_for_reads_the_workflows_sha256_file():
    text = (f"{'A' * 64}  sprigcast_camera.dll\n{SETUP_HASH.upper()}  SprigCast-Setup-9.0.0.exe\n"
            "Defender found nothing\n")
    assert update.hash_for(text, "SprigCast-Setup-9.0.0.exe") == SETUP_HASH
    assert update.hash_for(text, "SprigCast-Setup-1.0.0.exe") is None


# Download and checks ------------------------------------------------------------------


def test_download_hashes_and_never_leaves_a_half_file(tmp_path):
    seen = []
    target = tmp_path / "SprigCast-Setup-9.0.0.exe"
    got = update.download("https://example.test/s.exe", target, progress=lambda d, t: seen.append((d, t)),
                          opener=_opener({"https://example.test/s.exe": SETUP}))
    assert got == SETUP_HASH and target.read_bytes() == SETUP
    assert seen[-1] == (len(SETUP), len(SETUP))
    with pytest.raises(InterruptedError):
        update.download("https://example.test/s.exe", tmp_path / "b.exe", cancelled=lambda: True,
                        opener=_opener({"https://example.test/s.exe": SETUP}))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["SprigCast-Setup-9.0.0.exe"]


def test_verify_wants_the_listed_hash_and_an_unbroken_signature(tmp_path):
    path = tmp_path / "s.exe"
    ok = lambda _p: "NotSigned"  # noqa: E731 (unsigned builds pass until signing starts)
    assert update.verify(path, SETUP_HASH, SETUP_HASH, signature=ok) is None
    assert update.verify(path, SETUP_HASH, SETUP_HASH, signature=lambda _p: "Valid") is None
    assert "fingerprint" in update.verify(path, SETUP_HASH, "0" * 64, signature=ok)
    assert "fingerprint" in update.verify(path, SETUP_HASH, None, signature=ok)
    assert "signature" in update.verify(path, SETUP_HASH, SETUP_HASH, signature=lambda _p: "HashMismatch")
    # Mikedog151's E2 (12-16): PowerShell didn't answer in time, which isn't an untrusted signature
    late = update.verify(path, SETUP_HASH, SETUP_HASH, signature=lambda _p: update.SIGNATURE_UNCHECKED)
    assert "couldn't check" in late and "Try Update again" in late and "doesn't trust" not in late


def test_setup_waits_for_sprigcast_to_close_then_runs_silently():
    command = update.installer_command(Path("C:/Users/O'Neil/Updates/SprigCast-Setup-9.0.0.exe"), 4242, restart=True)
    script = command[-1]
    assert command[0] == "powershell.exe" and "Hidden" in command
    assert script.index("Get-Process -Id 4242") < script.index("Start-Process")
    assert "O''Neil" in script  # quoted for PowerShell
    assert "'/SILENT'" in script and "'/restartapp=1'" in script
    assert "restartapp" not in update.installer_command(Path("s.exe"), 1, restart=False)[-1]
    assert "'/NOCAMERA=1'" in script  # no context-free permission prompt; Virtual Cam asks when started
    assert "/LOG=" in script and update.SETUP_LOG in script  # Setup's own log, for a slow update
    assert "-PassThru" in script and "Setup finished" in script  # how long Setup took


def test_setup_log_shows_the_slow_steps(tmp_path):
    (tmp_path / update.HELPER_LOG).write_text("Setup started\nSetup finished (exit 0)\n", encoding="utf-8")
    (tmp_path / update.SETUP_LOG).write_text(
        "2026-11-27 09:37:52.100   Log opened.\n"
        "2026-11-27 09:37:53.000   Starting the installation process.\n"
        "2026-11-27 09:39:50.500   Installing the file: python\\SprigCast.exe\n"
        "2026-11-27 09:39:51.000   Installation process succeeded.\n", encoding="utf-8")
    report = update.helper_report(tmp_path)
    assert "total 118.9 s" in report
    assert "117.5 s after: Starting the installation process. -> Installing the file" in report
    assert "Log opened" not in report.split("slow steps:")[1].split("total")[1]  # a 0.9 s step isn't listed
    assert not (tmp_path / update.SETUP_LOG).exists()
    assert update.setup_slow_steps(tmp_path) is None


def test_only_an_installed_copy_updates_itself(tmp_path):
    (tmp_path / "python").mkdir()
    exe = tmp_path / "python" / "pythonw.exe"
    exe.write_bytes(b"")
    assert update.installed_dir(str(exe)) is None  # running from source
    (tmp_path / "unins000.exe").write_bytes(b"")
    assert update.installed_dir(str(exe)) == tmp_path.resolve()


def test_setup_restarts_the_app_only_for_in_app_updates():
    iss = (Path(__file__).parent.parent / "packaging" / "sprigcast.iss").read_text(encoding="utf-8")
    assert "skipifnotsilent; Check: RestartAfterUpdate" in iss
    assert "{param:restartapp|0}" in iss


def test_release_notes_come_from_the_changelog():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "release_notes", Path(__file__).parent.parent / "packaging" / "release_notes.py")
    notes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(notes)
    text = "# Changelog\n\n## 0.3.0\n\n- New.\n\n## 0.2.0 (tested)\n\n- Old.\n"
    assert notes.section(text, "0.3.0") == "- New."
    assert notes.section(text, "0.2.0") == "- Old."
    assert notes.section(text, "0.2") is None
    beta = "## Beta 0.4 (not released yet)\n\n### Added\n\n- Newer.\n\n## Version 1 (2027-01-01)\n\n- Whole.\n"
    assert notes.section(beta, "0.4.0") == "### Added\n\n- Newer."
    assert notes.section(beta, "1.0.0") == "- Whole."
    assert notes.section(beta, "0.4.1") is None
    changelog = (Path(__file__).parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    assert notes.section(changelog, __version__), "every released version needs a CHANGELOG section"


# The window side ----------------------------------------------------------------------


@pytest.fixture
def qt(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QMainWindow

    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("UpdatesTest")
    QSettings().clear()
    window = QMainWindow()
    yield app, window
    QSettings().clear()


def _updater(qt, monkeypatch, busy=False):
    from sprigcast.app import updates

    _app, window = qt
    state = {"busy": busy}
    updater = updates.Updater(window, busy=lambda: state["busy"], installed=True)
    shown, messages = [], []
    monkeypatch.setattr(updater, "show_prompt", lambda release, back=False, by_itself=False: shown.append(release))
    monkeypatch.setattr(updater, "_message", lambda title, text: messages.append(title))
    return updater, state, shown, messages


def test_a_new_version_found_while_live_never_pops_up(qt, monkeypatch):
    """User 2026-12-28 (24/7 Mac, live): "it should only pop up automatically when the app first open after that it
    will need to be manually updated". Settings still says it's there, and Check now shows it."""
    from sprigcast.app import updates

    updater, state, shown, _ = _updater(qt, monkeypatch, busy=True)
    release = update.release_from_json(_release_json())
    updater._on_checked(release, False, "")
    assert shown == [] and updates.found_this_run() == release.label
    state["busy"] = False
    qt[0].processEvents()
    assert shown == []  # not later either, once off air
    updater.offer(release)  # a connected app asked, now off air: shown as a check by hand
    assert shown == [release]


def test_the_opening_pop_up_waits_until_start_up_has_settled_and_nothing_else_is_open(qt, monkeypatch):
    """Mike's 4-core laptop, build 11: the pop-up came while SprigCast still loaded and held the window 2.3 s."""
    from PySide6.QtWidgets import QDialog

    from sprigcast.app import updates

    updater, state, shown, _ = _updater(qt, monkeypatch)
    monkeypatch.setattr(updater, "check", lambda manual=True: None)
    monkeypatch.setattr(updates, "HELD_RETRY_MS", 0)
    clock = [100.0]
    monkeypatch.setattr(updates.time, "perf_counter", lambda: clock[0])

    def beats(count, seconds):
        for _ in range(count):
            clock[0] += seconds
            if updater._settling is not None:
                updater._settle_beat()

    updater.start()
    updater._settling.setInterval(10_000_000)  # the beats here come by hand
    release = update.release_from_json(_release_json())
    updater._on_checked(release, False, "")
    beats(20, 0.6)  # the window is late every time: still starting
    assert shown == [] and updater._settling is not None
    beats(updates.SETTLE_BEATS - 1, 0.25)
    assert shown == []
    other = QDialog(qt[1])  # you opened something meanwhile
    other.setModal(True)
    other.show()
    beats(1, 0.25)
    qt[0].processEvents()
    assert shown == [] and updater._settling is None
    other.close()
    for _ in range(5):
        qt[0].processEvents()
    assert shown == [release]
    # A PC that never settles still gets it, and one that went live meanwhile never does.
    updater.start()
    updater._settling.setInterval(10_000_000)
    updater._on_checked(release, False, "")
    state["busy"] = True
    beats(1, updates.SETTLE_MOST_S + 1)
    assert updater._settling is None and updater._held is None and shown == [release]
    state["busy"] = False
    updater.start()
    updater._settling.setInterval(10_000_000)
    updater._on_checked(release, False, "")
    beats(1, updates.SETTLE_MOST_S + 1)
    assert shown == [release, release]


def test_skipped_versions_only_hide_automatic_checks(qt, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast.app import updates

    updater, _state, shown, messages = _updater(qt, monkeypatch)
    release = update.release_from_json(_release_json())
    QSettings().setValue(updates.SKIPPED, "9.0.0")
    updater._on_checked(release, False, "")
    assert shown == []
    updater._on_checked(release, True, "")
    assert shown == [release]
    current = update.release_from_json(_release_json(__version__))
    updater._on_checked(current, True, "")
    updater._on_checked(None, True, "offline")
    assert messages == ["You're up to date", "Couldn't check for updates"]
    updater._on_checked(None, False, "offline")  # automatic checks stay quiet
    assert len(messages) == 2


def test_automatic_checks_respect_the_setting_and_the_wait(qt, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast.app import updates

    updater, *_ = _updater(qt, monkeypatch)
    started = []
    monkeypatch.setattr(updates.threading, "Thread", lambda **kw: type("T", (), {
        "start": lambda self: started.append(kw["args"])})())
    QSettings().setValue(updates.AUTO_CHECK, False)
    updater.check(manual=False)
    assert started == []
    QSettings().setValue(updates.AUTO_CHECK, True)
    updater.check(manual=False)
    assert started == [(False,)]
    updater._checking = False
    updater.check(manual=False)  # the opening check is made once a run: nothing else is automatic
    assert started == [(False,)]
    updater.check(manual=True)  # asking always checks
    assert started == [(False,), (True,)]
    updater._checking = False
    updater.check(manual=True)  # and again, as often as you ask
    assert started == [(False,), (True,), (True,)]
    assert not hasattr(updater, "_timer")  # no check on a timer while SprigCast stays open (user 2026-12-02)


def test_a_download_finished_while_live_is_never_installed(qt, monkeypatch, tmp_path):
    """User 2026-12-28: "do not ever let it update when the streamer is live". Not on closing SprigCast either: a
    streamer who closes and opens it again mid-stream would wait for Setup."""
    from sprigcast.app import updates

    updater, state, *_ = _updater(qt, monkeypatch)
    installer = tmp_path / "SprigCast-Setup-9.0.0.exe"
    installer.write_bytes(SETUP)
    launched = []
    monkeypatch.setattr(updates.update, "launch_installer", lambda path, pid, restart: launched.append(restart))
    updater.restart = True
    state["busy"] = True  # went live while it downloaded
    updater._on_downloaded(str(installer), "")
    assert updater.pending is None and updater.install_on_quit() is False
    state["busy"] = False
    updater._cancel.clear()
    monkeypatch.setattr(updates.QTimer, "singleShot", lambda *a: None)
    updater._on_downloaded(str(installer), "")
    assert updater.pending == installer
    state["busy"] = True  # went live between the download and the restart
    updater._restart_now()
    assert updater.pending is None and launched == []


def test_going_live_stops_a_download(qt, monkeypatch, tmp_path):
    import threading

    from sprigcast.app import updates

    updater, state, *_ = _updater(qt, monkeypatch)
    release = update.release_from_json(_release_json())
    monkeypatch.setattr(updates, "downloads_dir", lambda: tmp_path)
    monkeypatch.setattr(update, "fetch_newest", lambda channel: None)
    monkeypatch.setattr(update, "fetch_hash", lambda r: SETUP_HASH)
    going, live = threading.Event(), threading.Event()

    def download(url, dest, progress=None, cancelled=lambda: False):
        going.set()
        assert live.wait(5)
        if cancelled():
            raise InterruptedError
        return SETUP_HASH

    monkeypatch.setattr(update, "download", download)
    updater._prompt = updates.UpdatePrompt(release, busy=False, installed=True)
    said = []
    updater.downloaded.connect(lambda *a: said.append(a))
    updater._go(release)
    assert going.wait(5) and updater._prompt.is_working
    state["busy"] = True
    updater.on_air()
    live.set()
    updater._download_thread.join(5)
    qt[0].processEvents()
    assert said == [] and updater.pending is None
    prompt = updater._prompt
    assert not prompt.is_working and not prompt.go_button.isEnabled() and "once you stop" in prompt.status.text()
    assert prompt.skip_button.isEnabled() and prompt.later_button.isEnabled()
    before = updater._download_thread
    updater._go(release)  # pressed anyway while live: nothing starts
    assert updater._download_thread is before


def test_check_now_answers_the_first_press(qt, monkeypatch):
    """User 2026-12-28: "it took a few taps for it to finally give feedback". A press while the opening check ran did
    nothing, and nothing in Settings said a check was running."""
    from sprigcast.app import updates

    updater, _state, _shown, messages = _updater(qt, monkeypatch)
    monkeypatch.setattr(updates.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    said = []
    updater.looking.connect(lambda: said.append("looking"))
    updater.answered.connect(lambda error: said.append(f"answered {error}".strip()))
    updater.check(manual=False)
    assert said == ["looking"]
    updater.check(manual=True)  # pressed while it runs
    updater._on_checked(update.release_from_json(_release_json(__version__)), False, "")
    assert said == ["looking", "answered"] and messages == ["You're up to date"]
    updater.check(manual=True)
    updater._on_checked(None, True, "offline")
    assert said[-1] == "answered offline" and messages[-1] == "Couldn't check for updates"


def test_settings_says_a_check_is_running(qt, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import updates
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    monkeypatch.setattr(updates.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    monkeypatch.setattr(updates, "_found", None)
    monkeypatch.setattr(update, "private_copy", lambda stamp=None: False)
    host = QWidget()
    host.updater = updater = updates.Updater(host, busy=lambda: False, installed=True)
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    window = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC", parent=host,
                            check_updates=lambda: updater.check(manual=True))
    button, label, seen = window.check_updates_button, window.update_state, []
    monkeypatch.setattr(updater, "_message", lambda *a: seen.append((label.text(), button.isEnabled())))
    button.click()
    assert label.text() == "Checking…" and not button.isEnabled()
    updater._on_checked(None, True, "offline")
    updater.check(manual=True)
    updater._on_checked(update.release_from_json(_release_json(__version__)), True, "")
    assert seen == [("Couldn't check for updates", True), ("● Up to Date", True)]  # before its pop-up, not after


def test_a_bad_download_is_never_kept(qt, monkeypatch, tmp_path):
    updater, *_ = _updater(qt, monkeypatch)
    updater._on_downloaded(str(tmp_path / "x.exe"), "The download doesn't match the release's fingerprint.")
    assert updater.pending is None
    assert updater.install_on_quit() is False


def test_the_prompt_never_offers_update_now_on_air(qt):
    from sprigcast.app.updates import UpdatePrompt

    release = update.release_from_json(_release_json())
    assert UpdatePrompt(release, busy=False, installed=True).go_button.text() == "Update now"
    live = UpdatePrompt(release, busy=True, installed=True)
    assert not live.go_button.isEnabled() and "once you stop" in live.status.text()
    live.set_mode(False, True)  # the stream ended with the pop-up still open
    assert live.go_button.isEnabled() and live.go_button.text() == "Update now" and not live.status.text().strip()
    assert UpdatePrompt(release, busy=False, installed=False).go_button.text() == "Open download page"


def test_settings_has_check_now_and_the_auto_switch(qt, monkeypatch):
    import keyring
    from PySide6.QtCore import QSettings

    from sprigcast.app import updates
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    asked = []
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    window = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC",
                            check_updates=lambda: asked.append(1))
    window.check_updates_button.click()
    assert asked == [1]
    window.auto_updates.setChecked(False)
    assert window.apply()
    assert QSettings().value(updates.AUTO_CHECK, True, type=bool) is False


def test_the_update_popup_holds_its_notes_and_buttons():
    """It opened at the pop-up's smallest size, the notes over the buttons and no sloth (2026-11-22)."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast import update
    from sprigcast.app import updates

    QApplication.instance() or QApplication([])
    release = update.Release("9.0.0", "### Added\n\n- One thing\n- Another", "https://example.invalid", "x", 1, "y")
    host = QWidget()
    seen = {}

    def fake_modal(dialog):
        dialog.show()
        QApplication.processEvents()
        prompt = dialog.findChild(updates.UpdatePrompt)
        seen["size"] = (dialog.width(), dialog.height())
        seen["notes_below_title"] = prompt.notes.geometry().top() > 0
        seen["buttons_below_notes"] = prompt.go_button.geometry().top() >= prompt.notes.geometry().bottom()
        seen["html"] = prompt.notes.toHtml()
        size = dialog.size()
        prompt.working(True)
        prompt.show_status("Downloading… 124 MB of 163 MB", (124, 163))
        QApplication.processEvents()
        notes_bottom = prompt.notes.geometry().bottom()
        seen["progress_below_notes"] = prompt.status.geometry().top() > notes_bottom + 8 \
            and prompt.bar.geometry().top() > prompt.status.geometry().bottom()
        seen["buttons_below_bar"] = prompt.go_button.geometry().top() > prompt.bar.geometry().bottom()
        seen["same_size"] = dialog.size() == size  # its room was kept: nothing jumps when the download starts
        seen["go"] = prompt.go_button.text()
        prompt.working(False)
        prompt.show_status("The download didn't finish. Check your connection and try again. " * 3)
        QApplication.processEvents()
        seen["long_fits"] = prompt.go_button.geometry().top() > prompt.status.geometry().bottom() \
            and prompt.status.geometry().top() > prompt.notes.geometry().bottom()
        seen["go_back"] = prompt.go_button.text()
        dialog.reject()

    old = updates.modal
    updates.modal = fake_modal
    try:
        updates.Updater(host, lambda: False, installed=True).show_prompt(release)
    finally:
        updates.modal = old
    assert seen["size"][0] >= updates.UpdatePrompt.WIDTH and seen["size"][1] > updates.UpdatePrompt.NOTES_HEIGHT + 150
    assert seen["buttons_below_notes"] and "Another" in seen["html"]
    assert seen["progress_below_notes"] and seen["buttons_below_bar"] and seen["same_size"]  # PC, builds 2-7
    assert seen["go"] == "Downloading…" and seen["go_back"] == "Update now"
    assert seen["long_fits"]  # a longer message grows the pop-up rather than running into the notes


# Test builds and channels --------------------------------------------------------------


def _test_json(minor=5, number=1, **extra):
    data = _release_json("0.%d.0" % minor, tag_name=f"test-0.{minor}-{number}", prerelease=True,
                         body=f"Test build {number}")
    data.update(extra)
    return data


def test_test_builds_count_only_on_the_test_channels():
    assert update.release_from_json(_test_json()) is None  # the stable reading skips pre-releases
    build = update.release_from_json(_test_json(number=3), tests=True)
    assert build.version == "0.5.0" and build.test == 3 and build.label == "Beta 0.5 test build 3"
    assert build.skip_id == "test-0.5-3" and build.installer_name == "SprigCast-Setup-0.5.0.exe"
    assert update.release_from_json(_test_json(tag_name="test-2026-11-27j"), tests=True) is None  # old date tags
    assert update.release_from_json(_test_json(number=0, tag_name="test-0.5-0"), tests=True) is None


def test_a_published_version_beats_every_test_build_of_it():
    one, nine = (update.release_from_json(_test_json(number=n), tests=True) for n in (1, 9))
    stable = update.release_from_json(_release_json("0.5.0"))
    next_test = update.release_from_json(_test_json(minor=6, number=1), tests=True)
    assert one.key < nine.key < stable.key < next_test.key
    test_two = update.current_key("0.5.0", {"kind": "test", "test": 2})
    assert update.newer_than_this(nine, test_two) and not update.newer_than_this(one, test_two)
    assert update.newer_than_this(stable, test_two)
    assert not update.newer_than_this(nine, update.current_key("0.5.0", {}))  # a release copy never goes back
    assert update.newer_than_this(stable, update.current_key("0.5.0", {"kind": "test", "run": "449"}))
    assert update.pick([one, nine, stable, next_test], update.STABLE) is stable
    assert update.pick([one, nine, stable], update.TESTS) is nine
    assert update.pick([one, nine, stable], update.BOTH) is stable
    assert update.pick([], update.BOTH) is None


def test_the_test_channels_read_the_release_list():
    import json

    listing = [_test_json(number=2), _test_json(number=1), _release_json("0.4.0"),
               _test_json(tag_name="test-2026-11-27j"), {"draft": True, "tag_name": "test-0.5-3", "prerelease": True}]
    opener = _opener({update.RELEASES_URL: json.dumps(listing).encode(),
                      update.LATEST_URL: json.dumps(_release_json("0.4.0")).encode()})
    assert update.fetch_newest(update.BOTH, opener=opener).tag == "test-0.5-2"
    assert update.fetch_newest(update.TESTS, opener=opener).test == 2
    assert update.fetch_newest(update.STABLE, opener=opener).version == "0.4.0"
    assert update.fetch_newest("nonsense", opener=opener).version == "0.4.0"
    assert update.fetch_newest(update.BOTH, opener=_opener({})) is None


def test_test_builds_default_to_both_and_check_more_often(monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings

    from sprigcast.app import updates

    assert update.default_channel({}) == update.STABLE
    assert update.default_channel({"kind": "test", "test": 1}) == update.BOTH
    monkeypatch.setattr(update, "build_stamp", lambda: {"kind": "test", "test": 4})
    QSettings().remove(updates.CHANNEL)
    assert updates.channel() == update.BOTH
    QSettings().setValue(updates.CHANNEL, update.TESTS)
    assert updates.channel() == update.TESTS
    QSettings().setValue(updates.CHANNEL, "weird")
    assert updates.channel() == update.BOTH
    QSettings().remove(updates.CHANNEL)
    assert updates.channel_choice_shown() != update.private_copy()  # A5: Stable or Test builds, in Settings now


def test_the_prompt_names_test_builds(qt, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast import __version__, display_version
    from sprigcast.app import updates

    # This copy's own beta, so test builds 2 and 3 are of it; a point release (0.6.1) is past its beta's test
    # builds (test-0.6-N are 0.6.0), so its next test builds are the next beta's.
    _major, minor, patch = (int(part) for part in __version__.split("."))
    minor += 1 if patch else 0
    monkeypatch.setattr(updates, "test_build", lambda: 2)
    prompt = updates.UpdatePrompt(update.release_from_json(_test_json(minor, number=3), tests=True), False, True)
    texts = [label.text() for label in prompt.findChildren(updates.QLabel)]
    assert f"SprigCast Beta 0.{minor} test build 3 is ready" in texts
    assert any(t.startswith(f"You have {display_version()} test build 2") for t in texts)
    updater, _state, shown, _ = _updater(qt, monkeypatch)
    build = update.release_from_json(_test_json(minor, number=3), tests=True)
    monkeypatch.setattr(update, "build_stamp", lambda: {"kind": "test", "test": 2})
    QSettings().setValue(updates.SKIPPED, f"test-0.{minor}-3")
    updater._on_checked(build, False, "")
    assert shown == []
    QSettings().remove(updates.SKIPPED)
    updater._on_checked(build, False, "")
    assert shown == [build]


def test_a_tester_who_skipped_builds_sees_every_change_since_theirs():
    builds = [update.release_from_json(_test_json(number=n, body=f"- Change {n}"), tests=True) for n in (1, 2, 3, 4)]
    on_two = update.current_key("0.5.0", {"kind": "test", "test": 2})
    newest = update.with_notes_since(builds, builds[3], on_two)
    assert newest.test == 4 and newest.notes.index("test build 4") < newest.notes.index("test build 3")
    assert "Change 3" in newest.notes and "Change 2" not in newest.notes
    assert update.with_notes_since(builds, builds[3], update.current_key("0.5.0", {"kind": "test", "test": 3})) \
        is builds[3]  # one build behind: its own notes
    stable = update.release_from_json(_release_json("0.5.0"))
    assert update.with_notes_since(builds + [stable], stable, on_two) is stable


def test_a_test_build_shows_what_changed_and_never_its_tester_guide():
    """User 2026-12-28: "when updating it does not show the changelog". Test builds' release text was the tester
    guide, and the pop-up showed that."""
    guide = (Path(__file__).parent.parent / "docs" / "tester-guide.md").read_text(encoding="utf-8")
    old = update.release_from_json(_test_json(number=3, body=guide), tests=True)
    assert old.notes == ""
    new = update.release_from_json(_test_json(number=4, body=f"## What's new\n\n- A fix\n\n{guide}"), tests=True)
    assert new.notes == "- A fix"
    joined = update.with_notes_since([old, new], new, update.current_key("0.5.0", {"kind": "test", "test": 2}))
    assert joined.notes == "- A fix"  # nothing from the build that only had the guide
    assert "What's new" in update.release_from_json(_release_json(body="## What's new\n\n- Kept")).notes


def test_the_setup_helper_leaves_sprigcasts_job_and_says_what_it_did(tmp_path, monkeypatch):
    started = []

    class Popen:
        def __init__(self, command, creationflags=0, **kw):
            if creationflags & 0x01000000:
                raise PermissionError("the job doesn't allow breakaway")
            started.append((command, creationflags))

    monkeypatch.setattr(update.subprocess, "Popen", Popen)
    monkeypatch.setattr(update.subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000, raising=False)
    monkeypatch.setattr(update.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(update.subprocess, "DETACHED_PROCESS", 0x00000008, raising=False)
    update.launch_installer(tmp_path / "SprigCast-Setup-0.5.0.exe", 42, restart=True)
    command, flags = started[0]  # tried outside the job first, then inside it
    assert flags & 0x08000000 and not flags & 0x00000008  # a hidden console, not none
    script = command[-1]
    assert "update-helper.log" in script and "Setup did not start" in script
    assert script.index("Get-Process -Id 42") < script.index("Start-Process")
    (tmp_path / update.HELPER_LOG).write_text("waiting\nSetup started\n", encoding="utf-8")
    (tmp_path / "old.exe").write_text("x")
    update.clear_old(tmp_path)
    assert (tmp_path / update.HELPER_LOG).exists()  # kept for the next start to read
    assert update.helper_report(tmp_path) == "waiting\nSetup started"
    assert update.helper_report(tmp_path) is None


def test_a_failed_check_says_why_and_where_to_get_it_by_hand():
    """A tester only ever saw "Check your connection": a limited network or a certificate Windows couldn't
    confirm read the same as being offline (2026-11-27)."""
    import socket
    import ssl
    import urllib.error

    from sprigcast import update as u

    test, release = {"tag": "test-0.5-10"}, {}
    limited = urllib.error.HTTPError(u.RELEASES_URL, 403, "rate limit exceeded", {}, None)
    assert "limiting checks" in u.trouble(limited, test) and "sprigcast.slothbloom.com/test" in u.trouble(limited, test)
    cert = urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed"))
    assert "certificate" in u.trouble(cert, test)
    assert "couldn't find" in u.trouble(urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), release)
    assert "took too long" in u.trouble(TimeoutError(), release)
    offline = u.trouble(OSError("nope"), release, fallback="The download didn't finish.")
    assert offline.startswith("The download didn't finish. Check your connection")
    assert offline.endswith("sprigcast.slothbloom.com.") and "github" not in offline.lower()


def test_only_the_opening_check_and_asked_checks_are_made(qt, monkeypatch):
    """User 2026-12-02: updates are looked for two ways only: once when SprigCast opens, and when you ask. Both are
    made even while live (an update found by the opening check while live isn't popped up; user 2026-12-28)."""
    import threading

    updater, state, _shown, _ = _updater(qt, monkeypatch, busy=True)
    asked = []

    class NoThread:
        def __init__(self, target=None, args=(), **more):
            asked.append(args)

        def start(self):
            pass

    monkeypatch.setattr(threading, "Thread", NoThread)
    updater.check(manual=False)  # the check when SprigCast opens
    assert asked == [(False,)]
    updater._checking = False
    updater.check(manual=False)
    assert asked == [(False,)]  # never a second automatic one in the same run
    updater.check(manual=True)
    assert asked[-1] == (True,) and len(asked) == 2  # asked for by hand: made even while live


def test_taking_an_old_offer_gets_the_newest_build(qt, monkeypatch, tmp_path):
    """PC 2026-12-02: build 33's offer sat open from 04:00 to 17:35, after build 34 was out. Update now installed 33,
    which started and at once offered 34. The download now asks what is newest first."""
    from sprigcast.app import updates

    updater, *_ = _updater(qt, monkeypatch)
    offered = update.release_from_json(_release_json("9.0.0"))
    newest = update.release_from_json(_release_json("9.1.0"))
    got = []
    monkeypatch.setattr(updates, "downloads_dir", lambda: tmp_path)
    monkeypatch.setattr(update, "fetch_newest", lambda channel: newest)
    monkeypatch.setattr(update, "fetch_hash", lambda release: got.append(release) or None)

    def no_download(*a, **k):
        raise InterruptedError

    monkeypatch.setattr(update, "download", no_download)
    updater._download_worker(offered)
    assert got == [newest]
    got.clear()
    monkeypatch.setattr(update, "fetch_newest", lambda channel: (_ for _ in ()).throw(OSError("offline")))
    updater._download_worker(offered)
    assert got == [offered]  # no answer: the one that was offered


def test_private_build_is_not_offered_test_builds() -> None:
    # Dew's V1 check: the V1 look build (no test build number) was offered older build 38 at every start.
    from sprigcast import update as up

    assert up.private_copy({"kind": "test", "run": "123", "commit": "dc708bf"})
    assert not up.private_copy({"kind": "test", "test": 38, "commit": "53d690b"})
    assert not up.private_copy({})


def test_a_private_build_is_never_offered_an_update(qt, monkeypatch):
    # The V1 look build offered build 38; Update put the old look back on the user's PC (2026-12-03).
    from sprigcast.app import updates

    updater, *_ = _updater(qt, monkeypatch)
    started, messages = [], []
    monkeypatch.setattr(updates.threading, "Thread", lambda **kw: type("T", (), {
        "start": lambda self: started.append(kw["args"])})())
    monkeypatch.setattr(updates.update, "private_copy", lambda stamp=None: True)
    monkeypatch.setattr(updater, "_message", lambda title, text: messages.append(title))
    updater.check(manual=False)
    updater.check(manual=True)
    assert started == [] and messages == ["Private build"]


def test_a_staged_release_reaches_testers_first():
    """S4: a published version stays a pre-release for 3 days; testers get it, stable copies wait for latest."""
    staged = _release_json("9.1.0", prerelease=True)
    assert update.release_from_json(staged) is None  # stable never reads it
    r = update.release_from_json(staged, tests=True)
    assert r is not None and r.staged and r.test == 0 and r.version == "9.1.0"
    test = update.release_from_json(_release_json("9.0.0", tag_name="test-9.0-4", prerelease=True), tests=True)
    plain = update.release_from_json(_release_json("9.0.0"))
    assert update.pick([plain, test, r], update.BOTH) is r
    assert update.pick([plain, test, r], update.TESTS) is r
    assert update.pick([plain, test, r], update.STABLE) is plain


def test_settings_offers_go_back_when_a_version_is_kept(qt, monkeypatch):
    """(S3) Updates shows Go Back to <the kept version>, asks first, then the window closes SprigCast and swaps;
    off while live or recording, hidden when nothing is kept."""
    import keyring

    from sprigcast import go_back
    from sprigcast.app import message
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])

    def window(kept, **kw):
        monkeypatch.setattr(go_back, "kept", lambda app=None: kept)
        w = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC", **kw)
        w.check_updates_button  # noqa: B018 - makes the Updates card
        return w

    assert window(None).go_back_button is None
    kept = go_back.Kept("Beta 0.6 test build 7", "2026-12-10 05:40:00")
    w = window(kept)
    assert w.go_back_button.text() == "Go Back to Beta 0.6 test build 7" and w.go_back_button.isEnabled()
    asked, wanted = [], []
    w.go_back_requested.connect(lambda: wanted.append(1))
    monkeypatch.setattr(message, "confirm", lambda *a, **k: asked.append(a[1]) or False)
    w.go_back_button.click()
    assert asked == ["Go Back a Version"] and not wanted  # Stay: nothing happens
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    w.go_back_button.click()
    assert wanted == [1]
    live = window(kept, streaming=True)
    assert not live.go_back_button.isEnabled()


def test_back_to_stable_offers_the_stable_version_and_pins_it(qt, monkeypatch):
    """(user 2026-12-10 "add rollback to stable build") a test build's Go Back to Stable: the newest stable version
    goes in the update pop-up as a go-back; going ahead pins that release (no newer test build swapped in) and
    updates follow Stable from then on."""
    from PySide6.QtCore import QSettings

    from sprigcast.app import updates

    updater, _state, _shown, messages = _updater(qt, monkeypatch)
    offered = []
    monkeypatch.setattr(updater, "show_prompt", lambda release, back=False, by_itself=False: offered.append((release, back)))
    stable = update.release_from_json(_release_json("0.5.0"))
    updater._on_stable_found(stable, "")
    assert offered == [(stable, True)]
    updater._on_stable_found(None, "")
    assert messages == ["Couldn't go back to stable"]
    QSettings().setValue(updates.CHANNEL, update.TESTS)
    monkeypatch.setattr(updater, "_download_worker", lambda release: None)
    updater._go(stable, pinned=True)
    updater._download_thread.join(2)
    assert updater._pinned and QSettings().value(updates.CHANNEL) == update.STABLE


def test_settings_offers_go_back_to_stable_on_a_test_build(qt, monkeypatch):
    import keyring

    from sprigcast import go_back
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    monkeypatch.setattr(go_back, "kept", lambda app=None: None)
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])

    def window(test, **kw):
        monkeypatch.setattr(update, "is_test_copy", lambda stamp=None: test)
        monkeypatch.setattr(update, "private_copy", lambda stamp=None: False)
        w = SettingsWindow(col, default_recordings_folder="C:/Videos", encoder="NVENC",
                           check_updates=lambda: None, **kw)
        w.check_updates_button  # noqa: B018 - makes the Updates card
        return w

    assert window(False).stable_button is None
    w = window(True)
    asked = []
    w.back_to_stable_requested.connect(lambda: asked.append(1))
    assert w.stable_button.text() == "Go Back to Stable" and w.stable_button.isEnabled()
    w.stable_button.click()
    assert asked == [1]
    assert not window(True, recording=True).stable_button.isEnabled()


def test_the_opening_pop_up_closes_when_you_go_live(qt, monkeypatch):
    """24/7 Mac (user 2026-12-28): the opening check's pop-up opened off air and stayed up once it went live."""
    updater, _state, _shown, _ = _updater(qt, monkeypatch)
    closed = []

    class Dialog:
        def reject(self):
            closed.append(True)

    updater._dialog, updater._by_itself = Dialog(), True
    updater.on_air()
    assert closed == [True]
    updater._by_itself = False  # one you asked for stays
    updater.on_air()
    assert closed == [True]
