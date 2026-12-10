"""S3: going back to the version the last update replaced (kept by Setup in {app}\\previous, Pollen's PR 1515)."""

import json

from sprigcast import go_back


def _python(folder, version, test=0):
    pkg = folder / "Lib" / "site-packages" / "sprigcast"
    pkg.mkdir(parents=True)
    (folder / "SprigCast.exe").write_bytes(b"MZ")
    (pkg / "__init__.py").write_text(f'"""SprigCast."""\n\n__version__ = "{version}"\n')
    if test:
        (pkg / "build.json").write_text(json.dumps({"kind": "test", "test": test, "commit": "abc1234"}))


def test_nothing_kept_hides_going_back(tmp_path):
    assert go_back.kept(tmp_path) is None
    (tmp_path / "previous" / "python").mkdir(parents=True)  # a folder with no program in it
    assert go_back.kept(tmp_path) is None
    assert go_back.start(1, app=tmp_path) is False


def test_the_kept_version_is_named(tmp_path):
    _python(tmp_path / "previous" / "python", "0.6.0", test=4)
    (tmp_path / "previous" / "kept.txt").write_text("2026-12-09 21:40:12\n")
    kept = go_back.kept(tmp_path)
    assert kept.label == "Beta 0.6 test build 4" and kept.kept_on == "2026-12-09 21:40:12"
    _python(tmp_path / "other" / "previous" / "python", "0.5.0")
    assert go_back.kept(tmp_path / "other").label == "Beta 0.5"


def test_the_swap_waits_then_moves_both_ways_with_undo(tmp_path):
    command = go_back.swap_command(tmp_path / "SprigCast's", 4242, restart=True)
    script = command[-1]
    assert command[0] == "powershell.exe" and "-WindowStyle" in command
    assert "WaitForExit(180000)" in script and "-Id 4242" in script
    assert "SprigCast''s" in script  # quoted for PowerShell
    moves = script.index("Move-Item -LiteralPath $old -Destination $stage"), \
        script.index("Move-Item -LiteralPath $now -Destination $old"), \
        script.index("Move-Item -LiteralPath $stage -Destination $now")
    assert list(moves) == sorted(moves)
    assert script.rstrip().endswith("-WorkingDirectory '" + str(tmp_path / "SprigCast''s") + "'")
    assert "Start-Process" not in go_back.swap_command(tmp_path, 1, restart=False)[-1]


def test_the_helpers_words_are_read_once(tmp_path):
    (tmp_path / "previous").mkdir()
    (tmp_path / "previous" / go_back.LOG_NAME).write_text("going back: swapped\n")
    assert go_back.report(tmp_path) == "going back: swapped"
    assert go_back.report(tmp_path) is None


def test_the_window_starts_the_swap_then_closes(monkeypatch):
    """(S3) MainWindow.go_back_a_version: refuses while live or recording; otherwise starts the helper and closes."""
    import os

    from sprigcast import go_back
    from sprigcast.app.main_window import MainWindow

    class Bar:
        said = []

        def showMessage(self, text, ms=0):  # noqa: N802
            self.said.append(text)

    class Fake:
        streaming = recording = None
        closed = False
        bar = Bar()

        def statusBar(self):  # noqa: N802
            return self.bar

        def close(self):
            self.closed = True

    started = []
    monkeypatch.setattr(go_back, "start", lambda pid, restart=True, app=None: started.append(pid) or True)
    live = Fake()
    live.streaming = object()
    MainWindow.go_back_a_version(live)
    assert not started and not live.closed and live.bar.said
    ok = Fake()
    MainWindow.go_back_a_version(ok)
    assert started == [os.getpid()] and ok.closed
    monkeypatch.setattr(go_back, "start", lambda pid, restart=True, app=None: False)
    gone = Fake()
    MainWindow.go_back_a_version(gone)
    assert not gone.closed
