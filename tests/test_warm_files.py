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
    assert names[0] == "app/__pycache__/projector.cpython-312.pyc"  # loaded soonest
    assert "app/projector.py" not in names  # an import opens only its compiled file (cold starts, 2026-12-12)
    assert "app/zebra.py" in names  # no compiled file: its source is what an import reads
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


def test_pil_is_read_ahead_too():
    """The chat card's first sample imported PIL's ImageOps on the window's thread: 6.8 s (PC, 0.6 build 5)."""
    from sprigcast.app import warm_files

    files = warm_files.other_files()
    assert any(f.name.startswith("ImageOps") for f in files)
    assert any(f.name.startswith("ImagePalette") for f in files)
    assert warm_files.other_files(("no_such_package_here",)) == []
