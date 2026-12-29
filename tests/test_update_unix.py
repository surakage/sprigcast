"""Updates on a Mac and Linux (user 2026-11-29: Check for updates works there too, with the right Mac download)."""

import os
import subprocess
import sys
import tarfile
import time

from sprigcast import update, update_unix


def test_each_computer_gets_its_own_download(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert update_unix.system_and_chip(arm64=True) == ("macos", "arm64")
    assert update_unix.system_and_chip(arm64=False) == ("macos", "x86_64")  # the user's 2018 MacBook Pro
    assert update_unix.archive_name("0.5.0", ("macos", "x86_64")) == "SprigCast-0.5.0-macos-x86_64.zip"
    assert update_unix.hashes_name(("macos", "arm64")) == "SHA256-macos-arm64.txt"
    monkeypatch.setattr(sys, "platform", "linux")
    assert update_unix.system_and_chip("x86_64") == ("linux", "x86_64")
    assert update_unix.archive_name("0.5.0", ("linux", "x86_64")) == "SprigCast-0.5.0-linux-x86_64.tar.gz"


def _release(names):
    return {"tag_name": "test-0.5-27", "prerelease": True, "body": "notes",
            "assets": [{"name": n, "browser_download_url": f"https://example.invalid/{n}", "size": 10} for n in names]}


def test_a_release_offers_the_mac_its_own_chips_download(monkeypatch):
    names = ["SprigCast-Setup-0.5.0.exe", "SHA256.txt", "SprigCast-0.5.0-macos-arm64.zip", "SHA256-macos-arm64.txt",
             "SprigCast-0.5.0-macos-x86_64.zip", "SHA256-macos-x86_64.txt",
             "SprigCast-0.5.0-linux-x86_64.tar.gz", "SHA256-linux-x86_64.txt"]
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(update_unix, "_apple_chip", lambda: False)
    found = update.release_from_json(_release(names), tests=True)
    assert found.installer_name == "SprigCast-0.5.0-macos-x86_64.zip"
    assert found.hashes_url.endswith("SHA256-macos-x86_64.txt")
    monkeypatch.setattr(update_unix, "_apple_chip", lambda: True)
    assert update.release_from_json(_release(names), tests=True).installer_name.endswith("macos-arm64.zip")
    monkeypatch.setattr(sys, "platform", "win32")
    assert update.release_from_json(_release(names), tests=True).installer_name == "SprigCast-Setup-0.5.0.exe"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert update.release_from_json(_release(names[:2]), tests=True) is None  # no Mac download in it


def test_the_app_is_found_only_in_a_download_and_never_from_source(tmp_path):
    linux = tmp_path / "SprigCast"
    (linux / "python" / "bin").mkdir(parents=True)
    (linux / "SprigCast").write_text("#!/bin/sh\n")
    assert update_unix.app_dir(str(linux / "python" / "bin" / "python3.12")) == linux
    mac = tmp_path / "Applications" / "SprigCast.app"
    (mac / "Contents" / "MacOS").mkdir(parents=True)
    (mac / "Contents" / "MacOS" / "SprigCast").write_bytes(b"")
    (mac / "Contents" / "Resources" / "python" / "bin").mkdir(parents=True)
    assert update_unix.app_dir(str(mac / "Contents" / "Resources" / "python" / "bin" / "python3.12")) == mac
    assert update_unix.app_dir(str(tmp_path / "src" / ".venv" / "bin" / "python")) is None
    assert update_unix.can_replace(linux) and not update_unix.can_replace(None)


def test_linux_unpacks_the_download_and_swaps_the_app_once_sprigcast_closes(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    built = tmp_path / "built" / "SprigCast"
    built.mkdir(parents=True)
    (built / "SprigCast").write_text("new")
    archive = tmp_path / "Updates" / "SprigCast-0.5.0-linux-x86_64.tar.gz"
    archive.parent.mkdir()
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(built, arcname="SprigCast")
    staged = update_unix.unpack(archive, archive.parent)
    assert (staged / "SprigCast").read_text() == "new" and update_unix.signature_problem(staged) is None
    app = tmp_path / "home" / "SprigCast"
    app.mkdir(parents=True)
    (app / "SprigCast").write_text("old")
    running = subprocess.Popen(["sleep", "1"])  # SprigCast, closing a moment later
    update_unix.launch(staged, running.pid, False, archive.parent / update.HELPER_LOG, app=app)
    running.wait()
    deadline = time.monotonic() + 10
    while (app / "SprigCast").read_text() != "new" and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(0.3)
    assert (app / "SprigCast").read_text() == "new" and not (tmp_path / "home" / "SprigCast.old").exists()
    assert "updated in place" in update.helper_report(archive.parent)


def test_a_copy_run_from_source_is_sent_to_the_download_page(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert not update.can_update(os.path.join("/nowhere", ".venv", "bin", "python"))


def test_the_log_and_the_pop_up_say_why_a_mac_copy_cant_update(tmp_path, monkeypatch):
    """Mac build 29 (2026-11-30, row 138): Check for updates sent the user to the download page and nothing said
    why. A copy macOS runs from its read-only translocated copy is told to move to Applications."""
    from sprigcast.app import updates

    monkeypatch.setattr(sys, "platform", "darwin")
    translocated = "/private/var/folders/x/T/AppTranslocation/ABC/d/SprigCast.app/Contents/Resources/python/bin/py"
    why = update_unix.why_not(translocated)
    assert "App Translocation" in why and updates.update_unix_hint(why) == update_unix.MOVE_TO_APPLICATIONS
    assert update_unix.why_not(str(tmp_path / "src" / ".venv" / "bin" / "python")).startswith("run from source")
    mac = tmp_path / "Applications" / "SprigCast.app"
    (mac / "Contents" / "MacOS").mkdir(parents=True)
    (mac / "Contents" / "MacOS" / "SprigCast").write_text("")
    (mac / "Contents" / "Resources" / "python" / "bin").mkdir(parents=True)
    python = str(mac / "Contents" / "Resources" / "python" / "bin" / "python3.12")
    assert update_unix.why_not(python) == ""
    monkeypatch.setattr(update_unix, "can_replace", lambda app: False)
    why = update_unix.why_not(python)
    assert "can't be written" in why and str(tmp_path) not in why  # the folder by kind, never its path
    assert updates.update_unix_hint(why) == update_unix.MOVE_TO_APPLICATIONS


def test_a_copy_already_in_applications_is_never_told_to_move_there(tmp_path, monkeypatch):
    """Maple, build 49: started straight from its binary in /Applications, a copy that couldn't write its folder
    offered to move to Applications. It's there already: moving can't help, so it isn't offered."""
    from sprigcast.app import mac_move

    monkeypatch.setattr(sys, "platform", "darwin")
    mac = tmp_path / "SprigCast.app"
    (mac / "Contents" / "MacOS").mkdir(parents=True)
    (mac / "Contents" / "MacOS" / "SprigCast").write_text("")
    (mac / "Contents" / "Resources" / "python" / "bin").mkdir(parents=True)
    python = str(mac / "Contents" / "Resources" / "python" / "bin" / "python3.12")
    monkeypatch.setattr(update_unix, "can_replace", lambda app: False)
    monkeypatch.setattr(update_unix, "place_kind", lambda folder: "Applications")
    why = update_unix.why_not(python)
    assert "can't be written" in why and update_unix.MOVE_TO_APPLICATIONS not in why
    assert not mac_move.should_offer(python)


def test_an_appimage_updates_to_the_appimage_and_is_swapped_as_one_file(tmp_path, monkeypatch):
    """A1 (2026-12-09): Linux also ships as one .AppImage file. A copy run from it (its runtime sets APPIMAGE)
    downloads the next AppImage, and the helper swaps that file in place of the old one."""
    monkeypatch.setattr(sys, "platform", "linux")
    app = tmp_path / "Apps" / "SprigCast-x86_64.AppImage"
    app.parent.mkdir()
    app.write_text("old")
    env = {"APPIMAGE": str(app)}
    assert update_unix.appimage(env) == app and update_unix.appimage({}) is None
    assert update_unix.appimage({"APPIMAGE": str(tmp_path / "gone")}) is None
    assert update_unix.archive_name("0.6.0", ("linux", "x86_64"), env) == "SprigCast-0.6.0-linux-x86_64.AppImage"
    assert update_unix.archive_name("0.6.0", ("linux", "x86_64"), {}) == "SprigCast-0.6.0-linux-x86_64.tar.gz"
    assert update_unix.archive_name("0.6.0", ("macos", "arm64"), env).endswith(".zip")  # never on a Mac
    monkeypatch.setenv("APPIMAGE", str(app))
    assert update_unix.app_dir() == app
    download = tmp_path / "Updates" / "SprigCast-0.6.0-linux-x86_64.AppImage"
    download.parent.mkdir()
    download.write_text("new")
    staged = update_unix.unpack(download, download.parent)
    assert staged.read_text() == "new" and os.access(staged, os.X_OK)
    running = subprocess.Popen(["sleep", "1"])
    update_unix.launch(staged, running.pid, False, download.parent / update.HELPER_LOG, app=app)
    running.wait()
    deadline = time.monotonic() + 10
    while app.read_text() != "new" and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(0.3)
    assert app.read_text() == "new" and os.access(app, os.X_OK)
    assert not (app.parent / (app.name + ".old")).exists()


def test_the_macs_chip_is_asked_once_for_all_the_releases(monkeypatch):
    """Twice for each of 50 releases, a program started each time, held the window for 4 s (24/7 Mac, 0.7 build 8)."""
    from types import SimpleNamespace

    from sprigcast.core import processes

    asked = []
    monkeypatch.setattr(processes, "run_light", lambda args, **kw: asked.append(args) or SimpleNamespace(stdout="1\n"))
    monkeypatch.setattr(update_unix.sys, "platform", "darwin")
    update_unix._apple_chip.cache_clear()
    try:
        for version in range(50):
            assert update_unix.archive_name(f"0.{version}.0") == f"SprigCast-0.{version}.0-macos-arm64.zip"
            assert update_unix.hashes_name() == "SHA256-macos-arm64.txt"
        assert len(asked) == 1
    finally:
        update_unix._apple_chip.cache_clear()
