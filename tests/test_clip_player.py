"""The Random Clip Player store plugin (user, 2026-11-27): your own Twitch clips, fetched with SprigCast's own
sign-in (Get Clips, Get Clips Download with channel:manage:clips) and played by SprigCast itself, no browser."""

import io
from types import SimpleNamespace

import pytest

from sprigcast import plugin_hooks, plugin_store
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def cp(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "clip_player")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    import sys

    module = sys.modules["sprigcast_plugin_clip_player"]
    module.POOL = module.Pool()
    monkeypatch.setattr(module, "cache_dir", lambda: tmp_path / "clips")
    yield module
    module.NOW = {"title": "", "by": "", "since": -1e9}
    module.FRAME = module.frame_settings({})
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "clip_player")
    assert not {"clip_player", "clip_title", "clip_frame"} & set(known_kinds())


CLIPS = {"data": [{"id": "a", "title": "That jump", "creator_name": "Mikedog151", "duration": 28.0,
                   "created_at": "2026-11-20T01:00:00Z"},
                  {"id": "b", "title": "Long one", "creator_name": "x", "duration": 90.0, "created_at": "2026-11-21"},
                  {"id": "c", "title": "Short", "creator_name": "y", "duration": 3.0, "created_at": "2026-11-21"},
                  {"id": "d", "title": "Oops", "creator_name": "", "duration": 12.0, "created_at": "2026-11-22"}]}


def test_lists_fetches_and_shuffles_without_repeats(cp, monkeypatch):
    from sprigcast.output import twitch_auth

    asked = []

    def helix(path_for, scope=None):
        path = path_for("42")
        asked.append((path, scope))
        if path.startswith("/clips?"):
            return CLIPS
        clip = path.rsplit("=", 1)[1]
        return {"data": [{"clip_id": clip, "landscape_download_url": f"https://production.assets.clips.twitchcdn.net/{clip}.mp4"}]}

    monkeypatch.setattr(twitch_auth, "helix_get", helix)
    monkeypatch.setattr(cp.urllib.request, "urlopen", lambda req, timeout=0: _Body(b"mp4!"))
    cp.POOL.busy = True
    cp.POOL._work()
    assert asked[0] == ("/clips?broadcaster_id=42&first=20", None)
    assert asked[1][0].startswith("/clips/downloads?editor_id=42&broadcaster_id=42&clip_id=")
    assert asked[1][1] == "channel:manage:clips"
    assert [c["id"] for c in cp.POOL.clips] == ["d", "a"]  # 5-60 s, newest first
    ready = cp.POOL.take()
    assert ready["path"].endswith(".mp4") and open(ready["path"], "rb").read() == b"mp4!"
    seen = {ready["title"]}
    seen.add(cp.POOL.pick()["title"])
    assert seen == {"That jump", "Oops"}  # both before any repeats


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_only_twitch_hosts_and_a_tidy_folder(cp, tmp_path):
    import os
    import time

    assert cp.allowed("https://production.assets.clips.twitchcdn.net/x.mp4")
    assert not cp.allowed("http://production.assets.clips.twitchcdn.net/x.mp4")
    assert not cp.allowed("https://evil.example.com/twitch.tv.mp4")
    folder = tmp_path / "t"
    folder.mkdir()
    for i in range(35):
        f = folder / f"{i}.mp4"
        f.write_bytes(b"x")
        os.utime(f, (time.time() - i, time.time() - i))
    old = folder / "old.mp4"
    old.write_bytes(b"x")
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    cp.tidy(folder)
    assert len(list(folder.glob("*.mp4"))) == 30 and not old.exists()


def test_a_ready_clip_plays_when_live_and_the_title_shows(cp, monkeypatch):
    from sprigcast.sources.media import MediaSource

    files = []
    monkeypatch.setattr(MediaSource, "update", lambda self, s: files.append(s.get("path")) or
                        setattr(self, "settings", dict(s)))
    monkeypatch.setattr(MediaSource, "video_frame", lambda self: None)
    monkeypatch.setattr(cp.POOL, "want", lambda s: None)
    player = create_source("clip_player", "p", {})
    player.video_frame()
    assert "live" in player.status  # off air: waits
    plugin_hooks.output_changed("stream", 1.0)
    cp.POOL.ready = {"path": "/clips/a.mp4", "title": "That jump", "by": "Mikedog151"}
    player.video_frame()
    assert files[-1] == "/clips/a.mp4" and cp.NOW["title"] == "That jump"
    player.update({"gap": 3})
    assert files[-1] == "/clips/a.mp4"  # changing a setting keeps the clip
    title = create_source("clip_title", "t", {})
    card = title.video_frame()
    assert card is not None and card[..., 3].any()
    assert cp.title_words(cp.NOW) == ("That jump", "Clipped by Mikedog151")


def test_the_new_engine_starts_clips_too(cp, monkeypatch):
    """Dew, build 48: the new engine shows a player's pictures itself and calls only engine_tick, so the clip
    player never picked a clip (a 71 s recording on BRB, nothing played)."""
    from sprigcast.sources.media import MediaSource

    files = []
    monkeypatch.setattr(MediaSource, "update", lambda self, s: files.append(s.get("path")) or
                        setattr(self, "settings", dict(s)))
    monkeypatch.setattr(MediaSource, "engine_tick", lambda self: None)
    monkeypatch.setattr(cp.POOL, "want", lambda s: None)
    player = create_source("clip_player", "p", {})
    plugin_hooks.output_changed("stream", 1.0)
    cp.POOL.ready = {"path": "/clips/b.mp4", "title": "Big save", "by": "CRGPlays"}
    player.engine_tick()
    assert files[-1] == "/clips/b.mp4" and cp.NOW["title"] == "Big save" and player.status == "ok"


def test_signed_in_before_the_permission(cp, monkeypatch):
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "_load", lambda: {"scope": [], "user_id": "1", "access_token": "t",
                                                       "expires_at": 9e12})
    monkeypatch.setattr(twitch_auth, "_get", lambda path, token, cid: CLIPS)
    monkeypatch.setattr(cp.time, "sleep", lambda s: None)
    cp.POOL.busy = True
    cp.POOL._work()
    assert "Connect Twitch again" in cp.POOL.problem and not cp.POOL.busy



def _jpg(colour: str) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage

    art = QImage(60, 80, QImage.Format.Format_RGB32)
    art.fill(QColor(colour))
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    art.save(buf, "JPG")
    return bytes(data.data())


def _painted(source):
    import time as _time

    frame, end = source.video_frame(), _time.monotonic() + 5
    while frame is None and _time.monotonic() < end:  # painted on the pictures lane
        _time.sleep(0.02)
        frame = source.video_frame()
    return frame


def test_the_clip_border_joined_with_the_game_cover_art(cp, monkeypatch):
    """User, 2026-12-04: the game's cover with each clip, read from its category, in a border round the clip that
    joins the cover as one shape, its colour changed or the border taken off, the cover in the corner you pick."""
    from sprigcast.output import twitch_auth

    jpg = _jpg("#3a7bd5")
    clips = {"data": [dict(CLIPS["data"][0], game_id="1234")]}
    asked, fetched = [], []

    def helix(path_for, scope=None):
        path = path_for("42")
        asked.append(path)
        if path.startswith("/clips?"):
            return clips
        if path.startswith("/games?"):
            return {"data": [{"id": "1234", "name": "Stream Raiders",
                              "box_art_url": "https://static-cdn.jtvnw.net/ttv-boxart/1234-{width}x{height}.jpg"}]}
        return {"data": [{"landscape_download_url": "https://production.assets.clips.twitchcdn.net/a.mp4"}]}

    def urlopen(req, timeout=0):
        fetched.append(req.full_url)
        return _Body(jpg if req.full_url.endswith(".jpg") else b"mp4!")

    monkeypatch.setattr(twitch_auth, "helix_get", helix)
    monkeypatch.setattr(cp.urllib.request, "urlopen", urlopen)
    cp.POOL.busy = True
    cp.POOL._work()
    ready = cp.POOL.take()
    assert "/games?id=1234" in asked and ready["game"] == "Stream Raiders" and ready["seconds"] == 28.0
    assert fetched[-1] == "https://static-cdn.jtvnw.net/ttv-boxart/1234-285x380.jpg"
    assert ready["cover"].endswith("1234.jpg") and open(ready["cover"], "rb").read() == jpg
    cp.POOL.busy = True
    cp.POOL._work()  # the next clip of the same game: the art is kept, not asked for again
    assert asked.count("/games?id=1234") == 1 and fetched.count(fetched[-1]) == 1
    assert cp.POOL._game(twitch_auth, "") == ("", "")  # no game: the clip plays without a cover

    # The player's settings are its frame's look
    create_source("clip_player", "p", {"border_color": "#ff3040", "cover_at": "top_left"})
    assert cp.FRAME["border_color"] == "#ff3040" and cp.FRAME["cover_at"] == "top_left"
    # The cover stands out past the corner picked, inside the frame
    for at in ("bottom_right", "bottom_left", "top_right", "top_left"):
        x, y, w, h = cp.cover_rect(at, 45, 6)
        assert 0 <= x and x + w <= cp.FRAME_W and 0 <= y and y + h <= cp.FRAME_H
        assert (x + w > cp.MARGIN + cp.VIDEO_W) == ("right" in at) and (x < cp.MARGIN) == ("left" in at)
        assert (y + h > cp.MARGIN + cp.VIDEO_H) == ("bottom" in at) and (y < cp.MARGIN) == ("top" in at)
    assert cp.cover_rect("off", 45, 6) is None

    monkeypatch.setattr(cp.time, "monotonic", lambda: 101.0)
    cp.NOW = {"title": "t", "by": "b", "since": 100.0, "seconds": 28.0, "game": "Stream Raiders",
              "cover": ready["cover"]}
    cp.FRAME = cp.frame_settings({"border_color": "#ff3040", "border_width": 8, "cover_at": "bottom_right"})
    frame_leaf = create_source("clip_frame", "f", {})
    frame = _painted(frame_leaf)
    assert frame is not None and frame.shape[:2] == (cp.FRAME_H, cp.FRAME_W)
    x, y, w, h = cp.cover_rect("bottom_right", 45, 8)
    art = frame[int(y + h / 2), int(x + w / 2)]
    assert art[3] == 255 and art[0] > art[2]  # the cover (blue; B first)
    edge = frame[cp.MARGIN + cp.VIDEO_H // 2, cp.MARGIN]  # the border on the clip's left side
    assert edge[3] == 255 and edge[2] > 200 and edge[0] < 120  # red
    assert frame[cp.MARGIN + cp.VIDEO_H // 2, cp.MARGIN + cp.VIDEO_W // 2, 3] == 0  # the clip shows through
    assert frame[5, 5, 3] == 0  # outside the shape: see-through
    # Border off: no border, the cover still shows
    cp.FRAME = cp.frame_settings({"border": False})
    frame_leaf = create_source("clip_frame", "f2", {})
    frame = _painted(frame_leaf)
    assert frame[cp.MARGIN + cp.VIDEO_H // 2, cp.MARGIN, 3] == 0 and frame[int(y + h / 2), int(x + w / 2), 3] == 255
    # Between clips: nothing
    monkeypatch.setattr(cp.time, "monotonic", lambda: 200.0)
    assert not frame_leaf.video_frame()[..., 3].any()
    assert cp._get(SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="clip_player")])),
                   {})["game"] == "Stream Raiders"


def test_a_new_clip_player_brings_its_frame_in_one_sprig(cp):
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    col.sources.append(config)
    cls = type(create_source("clip_player", "x", {}))
    cls.place_new(col, col.scenes[0], config)
    assert config.settings["volume_db"] == cp.NEW_VOLUME_DB  # Twitch clips are loud (Dew 2026-12-13: +1 dB peaks)
    part = next(s for s in col.scenes if s.kind == "part")
    video, frame = part.items
    assert video.source == "clips-1" and video.bounds == "fit"
    assert col.source(frame.source).kind == "clip_frame"  # on top, so its cover lies over the clip's corner
    k = video.bounds_size[0] / cp.VIDEO_W
    assert abs(frame.scale - k) < 1e-9 and abs(frame.x - (video.x - cp.MARGIN * k)) < 1e-6
    placed = col.scenes[0].items[-1]
    assert col.source(placed.source).kind == PART_KIND  # the bloom shows the sprig: it moves as one
    assert "clip_frame" not in [k for _, k in [("", "")]]  # (the frame isn't offered in + → Plugins: menu_hidden)
    assert getattr(type(create_source("clip_frame", "y", {})), "menu_hidden", False)


def test_the_frame_and_the_sprig_open_the_clip_players_settings(cp):
    """(Lichen, Linux build 15) the pop-up opened empty: a double-click in Build picks the frame (on top), whose
    settings are the clip player's, and the sprig of two things had no leaf to open."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    col.sources.append(config)
    type(create_source("clip_player", "x", {})).place_new(col, col.scenes[0], config)
    frame = next(c for c in col.sources if c.kind == "clip_frame")
    sprig = col.source(col.scenes[0].items[-1].source)
    assert sprig.kind == PART_KIND
    window = SimpleNamespace(collection=col)
    assert MainWindow._settings_owner(window, frame) is config
    assert MainWindow._settings_owner(window, config) is config
    assert MainWindow._sprig_settings_leaf(window, sprig, "horizontal") is config

def test_it_waits_for_the_raid_clip_and_stops_when_the_stream_and_recording_end(cp, monkeypatch):
    from sprigcast.sources.media import MediaSource

    files, stops = [], []
    monkeypatch.setattr(MediaSource, "update", lambda self, s: files.append(s.get("path")) or
                        setattr(self, "settings", dict(s)))
    monkeypatch.setattr(MediaSource, "video_frame", lambda self: None)
    monkeypatch.setattr(MediaSource, "stop_playing", lambda self: stops.append(True))
    monkeypatch.setattr(MediaSource, "recent_state", lambda self: "playing")
    monkeypatch.setattr(cp.POOL, "want", lambda s: None)
    player = create_source("clip_player", "p", {})
    plugin_hooks.output_changed("record", 1.0)  # recording only: it plays too
    cp.POOL.ready = {"path": "/clips/a.mp4", "title": "That jump", "by": "x"}
    player.video_frame()
    assert files[-1] == "/clips/a.mp4"
    cp.hold(True)  # the raid clip plays: yours stops and waits
    cp.POOL.ready = {"path": "/clips/b.mp4", "title": "Next", "by": "x"}
    player.video_frame()
    assert stops == [True] and "raid clip" in player.status and files[-1] == "/clips/a.mp4"
    cp.hold(False)
    monkeypatch.setattr(MediaSource, "recent_state", lambda self: "stopped")
    player.update({"gap": 0})
    player.video_frame()
    assert files[-1] == "/clips/b.mp4"  # yours go on
    monkeypatch.setattr(MediaSource, "recent_state", lambda self: "playing")
    plugin_hooks.output_changed("record", None)  # off air and not recording: the clip stops
    player.video_frame()
    assert stops == [True, True]


def test_the_cover_can_sit_inside_the_clips_corner(cp):
    """User 2026-12-06: on BRB the imported Clips group is cropped to the clip, so the cover standing out past its
    edge was cut. Cover Place "Inside the Corner" keeps all of it within the clip."""
    for at in ("bottom_right", "bottom_left", "top_right", "top_left"):
        x, y, w, h = cp.cover_rect(at, 45, 6, "inside")
        assert cp.MARGIN <= x and x + w <= cp.MARGIN + cp.VIDEO_W
        assert cp.MARGIN <= y and y + h <= cp.MARGIN + cp.VIDEO_H
    assert cp.frame_settings({"cover_place": "inside"})["cover_place"] == "inside"
    assert cp.frame_settings({"cover_place": "outside"})["cover_place"] == "outside"
    assert cp.frame_settings({"cover_place": "nonsense"})["cover_place"] == "inside"  # (2026-12-10) the default now
    assert cp.ClipPlayerSource.defaults["cover_place"] == "inside"
    assert any("cover_place" in keys for title, keys in cp.ClipPlayerSource.cards if title == "Cover Art")
    assert cp.ClipPlayerSource.choices["cover_place"] == cp.COVER_PLACES


def test_the_title_sits_on_the_clip_in_each_style():
    """User 2026-12-08 (mockup 175): the title is drawn by the clip's frame, shown for its seconds, then fades."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store import clip_player as cp

    title = ("A very long clip title that has to fit somewhere neat on the clip", "Clipped by Moss", False)
    pictures = {}
    for style, _name in cp.TITLE_STYLES:
        look = cp.frame_settings({"title_style": style, "border": False, "cover_at": "off"})
        image = cp.paint_frame(look, "", 1.0, title)
        pictures[style] = bytes(image.constBits())
    assert len(set(pictures.values())) == 4  # each style its own, Off draws nothing
    now = {"title": "t", "by": "b", "since": 100.0, "seconds": 30.0}
    look = cp.frame_settings({"title_seconds": 6})
    assert cp.title_step(now, look, 101.0) == cp.TITLE_STEPS
    assert 0 < cp.title_step(now, look, 106.3) < cp.TITLE_STEPS  # fading
    assert cp.title_step(now, look, 107.0) == 0
    assert cp.title_step(now, cp.frame_settings({"title_style": "off"}), 101.0) == 0


def test_add_on_its_card_makes_the_clip_player_not_its_frame(cp):
    """(Lichen, build 15) Add on Random Clip Player opened the frame's empty settings: plugin_kind took the first of
    the plugin's kinds, sorted, and "clip_frame" comes first."""
    from sprigcast.app.plugins_window import plugin_kind

    assert plugin_kind("clip_player") == "clip_player"


def test_no_store_plugin_adds_a_hidden_part_from_its_card(tmp_path):
    """Every store plugin's Add gives a kind that's offered, never a part another leaf brings (menu_hidden)."""
    import sys

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.plugins_window import plugin_kind
    from sprigcast.core.source import source_class

    QApplication.instance() or QApplication([])
    checked = 0
    for plugin in plugin_store.catalog():
        if plugin_store.install(tmp_path / "plugins", plugin) is not None:
            continue
        try:
            kind = plugin_kind(plugin.id)
            if kind is not None:
                checked += 1
                assert not getattr(source_class(kind), "menu_hidden", False), (plugin.id, kind)
        finally:
            plugin_store.remove(tmp_path / "plugins", plugin.id)
            sys.modules.pop(f"sprigcast_plugin_{plugin.id}", None)
    assert checked >= 5


def test_the_frames_settings_open_the_clip_players(tmp_path, monkeypatch, caplog):
    """(Petal 12-31) Settings on the frame said "'clip_frame' sources have no settings to edit"."""
    from test_build_easy import _window

    from sprigcast.core.scene import SourceConfig

    col, w = _window(tmp_path, monkeypatch, "ClipFrameSettings")
    try:
        from sprigcast.core import source
        from sprigcast.store import clip_player

        monkeypatch.setitem(source._REGISTRY, "clip_player", clip_player.ClipPlayerSource)  # (a test above took it out)
        monkeypatch.setitem(source._REGISTRY, "clip_frame", clip_player.ClipFrameSource)
        col.sources += [SourceConfig(id="clips", kind="clip_player", name="Clips"),
                        SourceConfig(id="frame", kind="clip_frame", name="Clips frame")]
        caplog.set_level("INFO")
        assert w._settings_owner(next(s for s in col.sources if s.id == "frame")).id == "clips"
        assert "clip_frame has none of its own, its clip_player's open" in caplog.text
    finally:
        w.close()


def test_a_small_clips_title_is_drawn_bigger_and_never_past_two_lines(qapp):
    """(Petal 12-31) the title's words were too small to read on a clip shown small."""
    from PySide6.QtGui import QFont

    from sprigcast.store import clip_player as cp

    assert cp.title_grow(1.0, "strip") == 1.0 and 1.6 < cp.title_grow(0.5, "strip") <= 1.7
    assert cp.title_grow(0.2, "caption") == 1.4  # its tab stays in the room under the clip
    font = QFont()
    font.setPixelSize(20)
    words, lines = cp._two_lines("one very long clip name " * 6, font, 300)
    assert lines == 2 and words.endswith("\u2026")


def test_the_captions_words_read_on_any_border_and_a_long_one_reaches_the_clips_edge(qapp):
    """(Petal 12-31) white on Twitch's purple was too faint; a full caption stopped 10 px short of the clip's edge."""
    from PySide6.QtGui import QColor

    from sprigcast.store import clip_player as cp

    assert cp._ink_for(QColor("#a970ff")).lightness() < 40 and cp._ink_for(QColor("#1d3b8a")).lightness() > 240
    look = cp.frame_settings({**cp.ClipPlayerSource.defaults, "title_style": "caption"})
    words = ("When you try to speedrun the whole swamp level with a broken controller and chat keeps sending bees",
             "Raid from TheLongestNameOnTwitch25 · Clipped by AnotherVeryLongName25", True)
    for detail in (1.0, 0.5):
        image = cp.paint_frame(look, "", detail, words)
        at = round((cp.MARGIN + cp.VIDEO_H + 26) * detail)
        shown = [x for x in range(image.width()) if image.pixelColor(x, at).alpha() > 128]
        edge = look["border_width"] / 2
        assert abs(shown[0] - (cp.MARGIN - edge) * detail) <= 2
        assert abs(shown[-1] - (cp.MARGIN + cp.VIDEO_W + edge) * detail) <= 2
        last = max(y for y in range(image.height()) if image.pixelColor(image.width() // 2, y).alpha() > 128)
        assert last < image.height() - 1  # it ends inside the picture


def test_added_from_sprigs_it_is_its_own_sprig_not_one_inside_another(cp):
    """(Lichen, Linux build 16) added from the Sprigs side, the clip player's sprig went inside an empty sprig: that
    sprig held only another sprig, so it had no gear and Properties opened it as a group."""
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    folder = SimpleNamespace(id="plugins-folder")
    did = []
    window = SimpleNamespace(collection=col, sprig_canvas="horizontal", selected_scene_id=None,
                             _plugins_folder=lambda: folder, _changed=lambda: did.append("changed"),
                             _refresh_all=lambda: None, _show_part_editor=lambda: did.append("editor"),
                             _say=lambda text: None, _refresh_scenes=lambda: None)
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    cls = type(create_source("clip_player", "x", {}))
    assert MainWindow._new_plugin_sprig(window, cls, config) is True
    parts = [s for s in col.scenes if s.kind == "part"]
    assert len(parts) == 1  # one sprig, the clip player's own
    sprig = parts[0]
    assert window.selected_scene_id == sprig.id and sprig.folder == "plugins-folder"
    kinds = [col.source(i.source).kind for i in sprig.items]
    assert kinds == ["clip_player", "clip_frame"]  # the clip and its frame, no sprig inside it
    assert not any(c.kind == PART_KIND for c in col.sources)  # placed in no bloom yet, and no stray placement
    assert not col.scenes[0].items
    placed = SourceConfig(id="p", kind=PART_KIND, name="x", settings={"scene": sprig.id})
    col.sources.append(placed)
    assert MainWindow._sprig_settings_leaf(window, placed, "horizontal") is config  # its gear opens its settings


def test_a_double_click_on_the_canvas_opens_its_settings_not_the_group(cp):
    """(Dew, build 16) a double-click on Random Clip Player in Build opened its sprig as a group ("Esc to finish")."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    col.sources.append(config)
    type(create_source("clip_player", "x", {})).place_new(col, col.scenes[0], config)
    did = []
    window = SimpleNamespace(collection=col, in_place=None, _shown_scene=lambda _c: col.scenes[0],
                             _edit_source_settings=lambda leaf: did.append(("settings", leaf.id)),
                             _enter_in_place=lambda *a: did.append(("group",)))
    window._sprig_settings_leaf = lambda c, canvas: MainWindow._sprig_settings_leaf(window, c, canvas)
    MainWindow._on_preview_opened(window, "horizontal", len(col.scenes[0].items) - 1)
    assert did == [("settings", "clips-1")]


def test_added_to_a_bloom_it_is_one_sprig_with_a_gear_filed_in_plugins(cp):
    """(Lichen, Linux build 17) added from Tools > Plugins into a bloom, the clip player's sprig showed as "Group · 2
    sprigs" with no gear (its frame counted as a second thing), and it wasn't filed in Plugins, so Add a Sprig didn't
    list it and its search didn't find it."""
    from sprigcast.app import main_window as mw
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    col.sources.append(config)
    before = {s.id for s in col.scenes}
    type(create_source("clip_player", "x", {})).place_new(col, col.scenes[0], config)
    placed = next(c for c in col.sources if c.kind == PART_KIND)
    window = SimpleNamespace(collection=col)
    window._sprig_settings_leaf = lambda c, canvas: MainWindow._sprig_settings_leaf(window, c, canvas)
    assert MainWindow._group_inside(window, placed, "horizontal") is None  # one thing, not a group
    assert window._sprig_settings_leaf(placed, "horizontal") is config  # its row's gear opens the player's settings
    made = [s for s in col.scenes if s.id not in before and s.kind == "part"]
    assert made and all(mw._settings_elsewhere(col.source(i.source)) for i in made[0].items
                        if col.source(i.source).kind != "clip_player")
    # a real group of two things stays a group
    two = Scene(id="g", name="Two", canvas="horizontal", kind="part")
    col.scenes.append(two)
    for sid in ("t1", "t2"):
        col.sources.append(SourceConfig(id=sid, kind="text", name=sid, settings={}))
        two.items.append(type(col.scenes[0].items[0])(source=sid))
    group = SourceConfig(id="pg", kind=PART_KIND, name="Two", settings={"scene": "g"})
    col.sources.append(group)
    assert MainWindow._group_inside(window, group, "horizontal") is not None


def test_the_bloom_path_files_the_new_sprig_in_plugins(cp, caplog):
    """(Lichen, Linux build 17) the same sprig, added to the bloom you're on (Tools > Plugins > Add), is filed in Plugins."""
    import logging

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Break", canvas="horizontal")])
    folder = col.plugins_folder("horizontal")
    config = SourceConfig(id="clips-1", kind="clip_player", name="Random Clip Player", settings={})
    cls = type(create_source("clip_player", "x", {}))
    before = {s.id for s in col.scenes}
    window = SimpleNamespace(collection=col, _plugins_folder=lambda: folder, _changed=lambda: None,
                             _refresh_all=lambda: None)
    caplog.set_level(logging.INFO)
    MainWindow._place_itself(window, cls, config, col.scenes[0])
    made = [s for s in col.scenes if s.id not in before and s.kind == "part"]
    assert made and all(s.folder == folder.id for s in made)
    assert "filed in Plugins" in caplog.text
