"""Cover art store plugin (user, 2026-12-04): the box art of the category you're streaming in, from Twitch or
Kick, kept up to date by itself; and every plugin says what it works with."""

import io

import pytest

from sprigcast import plugin_store
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def ca(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "cover_art")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    import sys

    module = sys.modules["sprigcast_plugin_cover_art"]
    module.COVER = module.Cover()
    monkeypatch.setattr(module, "art_dir", lambda: tmp_path / "art")
    yield module
    plugin_store.remove(tmp_path / "plugins", "cover_art")
    assert "cover_art" not in known_kinds()


def _jpg() -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage

    art = QImage(60, 80, QImage.Format.Format_RGB32)
    art.fill(QColor("#3a7bd5"))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    art.save(buf, "JPG")
    return bytes(data.data())


def test_reads_the_twitch_category_and_shows_its_art(ca, monkeypatch):
    from sprigcast.output import twitch_auth

    asked, fetched, jpg = [], [], _jpg()

    def helix(path_for, scope=None):
        path = path_for("42")
        asked.append(path)
        if path.startswith("/channels?"):
            return {"data": [{"game_id": "509658", "game_name": "Just Chatting"}]}
        return {"data": [{"box_art_url": "https://static-cdn.jtvnw.net/ttv-boxart/509658-{width}x{height}.jpg"}]}

    monkeypatch.setattr(twitch_auth, "helix_get", helix)
    monkeypatch.setattr(ca.urllib.request, "urlopen", lambda req, timeout=0: fetched.append(req.full_url) or _Body(jpg))
    leaf = create_source("cover_art", "c", {})
    assert not leaf.video_frame()[..., 3].any()  # nothing read yet: hidden
    ca.COVER.where = "twitch"
    ca.COVER._read("twitch")
    assert asked == ["/channels?broadcaster_id=42", "/games?id=509658"]
    assert fetched == ["https://static-cdn.jtvnw.net/ttv-boxart/509658-285x380.jpg"]
    assert ca.COVER.name == "Just Chatting" and open(ca.COVER.path, "rb").read() == jpg
    ca.COVER._read("twitch")  # the same category again: the art kept is used
    assert len(fetched) == 1
    import time

    frame, end = leaf.video_frame(), time.monotonic() + 5
    while frame is None and time.monotonic() < end:
        time.sleep(0.02)
        frame = leaf.video_frame()
    assert frame.shape[:2] == (ca.H, ca.W)
    middle = frame[ca.H // 2, ca.W // 2]
    assert middle[3] == 255 and middle[0] > middle[2]
    assert frame[0, 0, 3] == 0  # rounded corner
    assert type(leaf).own_sprig_corner == "bottom_right"


def test_no_category_or_signed_out_hides_it(ca, monkeypatch):
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for, scope=None: {"data": [{"game_id": ""}]})
    ca.COVER.where = "twitch"
    ca.COVER._read("twitch")
    assert ca.COVER.path == ""

    def signed_out(path_for, scope=None):
        raise twitch_auth.TwitchAuthError("Connect Twitch first")

    monkeypatch.setattr(twitch_auth, "helix_get", signed_out)
    ca.COVER._read("twitch")
    assert ca.COVER.path == "" and not ca.COVER.busy
    assert not ca.allowed("https://evil.example.com/a.jpg") and not ca.allowed("http://static-cdn.jtvnw.net/a.jpg")
    assert ca.allowed("https://files.kick.com/images/subcategories/15/banner/x.webp")


def test_every_plugin_says_what_it_works_with():
    plugins = plugin_store.catalog()
    assert plugins and all(p.works_with for p in plugins), [p.id for p in plugins if not p.works_with]
    by_id = {p.id: p.works_with for p in plugins}
    assert by_id["clip_player"].startswith("Twitch clips") and "Kick" in by_id["cover_art"]
    assert plugin_store.works_with({"works_with": "Spotify", "systems": ["win32"]}) == "Spotify (Windows only)"
    assert plugin_store.works_with({"works_with": "x (Windows only)", "systems": ["win32"]}) == "x (Windows only)"
