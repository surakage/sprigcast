"""The games' pictures come in packs, downloaded when a game is added (user 2026-12-29: trim the download)."""
import importlib.util
import io
import json
import shutil
from pathlib import Path

import pytest

from sprigcast import art_packs

ROOT = Path(__file__).resolve().parents[1]


def _maker():
    spec = importlib.util.spec_from_file_location("make_art_packs", ROOT / "packaging" / "art_packs.py")
    made = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(made)
    return made


@pytest.fixture
def build(tmp_path, monkeypatch):
    """A tiny build without its pictures, and the packs beside it."""
    maker, full, slim = _maker(), tmp_path / "full", tmp_path / "slim"
    for folders, _plugins in art_packs.PACKS.values():
        for name in folders:
            (full / name).mkdir(parents=True)
            (full / name / "one.webp").write_bytes(name.encode())
    said = {pack: maker.make_one(pack, tmp_path, full) for pack in art_packs.PACKS}
    (tmp_path / "packs.json").write_text(json.dumps(said))
    shutil.copytree(full, slim)
    maker.take_out(slim, tmp_path / "packs.json")
    monkeypatch.setattr(art_packs, "ASSETS", slim)
    monkeypatch.setattr(art_packs, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(art_packs, "_ready", {})
    return tmp_path, said


def _site(tmp_path, spoil=False):
    def opener(request, timeout=0):
        data = (tmp_path / request.full_url.rsplit("/", 1)[1]).read_bytes()
        return io.BytesIO(data[:-1] + b"x" if spoil else data)
    return opener


def test_run_from_source_every_picture_is_already_here():
    assert all(art_packs.have(pack) for pack in art_packs.PACKS)
    assert art_packs.needed_by("pond_cast") == []
    assert art_packs.folder("pond_cast/lures") == art_packs.ASSETS / "pond_cast" / "lures"  # (always ships)


def test_a_pack_is_fetched_once_checked_and_told(build):
    tmp_path, said = build
    told = []
    art_packs.on_ready(told.append)
    assert art_packs.needed_by("picture_peek") == ["pond_cast", "picture_peek"]
    assert art_packs.size("pond_cast") == said["pond_cast"]["size"]
    art_packs.fetch("pond_cast", opener=_site(tmp_path))
    assert (art_packs.folder("pond_cast/fish") / "one.webp").read_bytes() == b"pond_cast/fish"
    art_packs.tell("pond_cast")
    assert told == ["pond_cast"] and art_packs.needed_by("pond_cast") == []

    def never(*_a, **_k):
        raise AssertionError("downloaded twice")
    art_packs.fetch("pond_cast", opener=never)


def test_a_damaged_download_leaves_nothing_behind(build):
    tmp_path, _said = build
    with pytest.raises(ValueError):
        art_packs.fetch("critters", opener=_site(tmp_path, spoil=True))
    assert not art_packs.have("critters") and not list((tmp_path / "home").iterdir())


def test_the_old_pack_goes_once_the_new_one_is_here(build):
    tmp_path, _said = build
    old = tmp_path / "home" / "critters-0123456789ab"
    old.mkdir(parents=True)
    other = tmp_path / "home" / "pond_cast-0123456789ab"
    other.mkdir()
    art_packs.fetch("critters", opener=_site(tmp_path))
    assert not old.exists() and other.exists()


def test_the_same_pictures_make_the_same_pack(build, tmp_path):
    root, said = build
    again = tmp_path / "again"
    again.mkdir()
    assert _maker().make_one("critters", again, root / "full") == said["critters"]


def test_what_ships_with_sprigcast_stays_small():
    """(user 2026-12-29: "so SprigCast would ship as lightweight at all times") a game's new pictures go in a pack (add
    the folder to art_packs.PACKS): 0.7's grew the download by 88 MB before anyone noticed."""
    packed = [art_packs.ASSETS / name for folders, _plugins in art_packs.PACKS.values() for name in folders]
    ships = sum(f.stat().st_size for f in art_packs.ASSETS.rglob("*")
                if f.is_file() and not any(folder in f.parents for folder in packed))
    assert ships < 12_000_000, f"{ships / 1e6:.1f} MB of store pictures would ship with SprigCast"


def test_a_round_of_picture_peek_asks_for_the_list_and_each_folder_once(build, monkeypatch):
    """(Maple's Mac, build 13: the window held 0.4 s at go-live, reading the packs' list again for every fish.)"""
    from sprigcast import pond_fish
    from sprigcast.store import picture_peek

    tmp_path, _said = build
    art_packs.fetch("pond_cast", opener=_site(tmp_path))
    kinds = {row["kind"] for row in pond_fish.real_rows()}
    for kind in kinds:
        (art_packs.folder("pond_cast/fish") / f"{kind}.webp").write_bytes(b"a fish")
    art_packs._read_list.cache_clear()
    picture_peek._here()
    asked, read = [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: asked.append(self.name) or read(self, *a, **k))
    monkeypatch.setattr(Path, "exists", lambda self, **k: asked.append(self.name) or True)
    assert len(picture_peek._fish_pictures()) == len(kinds) > 50
    assert asked == [art_packs.LIST]
    picture_peek._fish_pictures()
    assert asked == [art_packs.LIST]  # kept for the next round
    monkeypatch.undo()
    picture_peek._here()


def test_picture_peek_takes_in_pictures_that_land_later(build):
    from sprigcast import pond_fish
    from sprigcast.store import picture_peek

    tmp_path, _said = build
    art_packs.on_ready(picture_peek._here)
    picture_peek._here()
    assert not picture_peek._fish_pictures()
    art_packs.fetch("pond_cast", opener=_site(tmp_path))
    (art_packs.folder("pond_cast/fish") / f"{pond_fish.real_rows()[0]['kind']}.webp").write_bytes(b"a fish")
    art_packs.tell("pond_cast")
    assert len(picture_peek._fish_pictures()) == 1
    picture_peek._here()


def test_picture_peek_looks_through_its_pictures_before_going_live(monkeypatch):
    import threading

    from sprigcast.store import picture_peek

    picture_peek._here()
    made = []
    monkeypatch.setattr(picture_peek.sg, "allowed", lambda state, settings: False)
    monkeypatch.setattr(picture_peek, "pictures", lambda settings: made.append(threading.current_thread().name))
    for _ in range(3):
        picture_peek.tick({}, 1.0)
    for thread in threading.enumerate():
        if thread.name == "picture-peek-lists":
            thread.join(5)
    assert made == ["picture-peek-lists"]
    picture_peek._here()
