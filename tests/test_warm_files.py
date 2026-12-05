"""Code files not loaded yet are read ahead off the window's thread: right after an install the first read of one
waited on the virus scanner for 4 s with the window standing still (V1 build 5, build 40)."""

from sprigcast.app import warm_files


def _package(tmp_path):
    pkg = tmp_path / "sprigcast"
    for rel in ("__init__.py", "app/__init__.py", "app/main_window.py", "app/projector.py", "app/zebra.py",
                "app/__pycache__/projector.cpython-312.pyc", "core/scene.py", "store/move.py"):
        f = pkg / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 10)
    return pkg


def test_only_files_not_loaded_yet_are_read_and_the_soonest_first(tmp_path):
    pkg = _package(tmp_path)
    files = warm_files.files_to_warm(pkg, {"sprigcast", "sprigcast.app", "sprigcast.app.main_window"})
    names = [str(p.relative_to(pkg)).replace("\\", "/") for p in files]
    assert "app/main_window.py" not in names and "__init__.py" not in names  # loaded already
    assert names[:2] == ["app/__pycache__/projector.cpython-312.pyc", "app/projector.py"]  # loaded soonest
    assert names.index("app/zebra.py") < names.index("store/move.py") < names.index("core/scene.py")


def test_reading_counts_what_it_read_and_skips_what_is_gone(tmp_path):
    pkg = _package(tmp_path)
    files = warm_files.files_to_warm(pkg, set())
    assert warm_files.warm(files + [tmp_path / "gone.py"]) == (len(files), 10 * len(files))


def test_it_runs_on_its_own_thread():
    thread = warm_files.start()
    assert thread.name == "sprigcast-warm-files" and thread.daemon
    thread.join(30)
    assert not thread.is_alive()
