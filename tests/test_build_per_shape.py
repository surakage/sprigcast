"""Build lists only the picked shape's blooms and sprigs (user, 2026-11-19): editing vertical shows nothing
made for horizontal, and the other way round. A sprig used on both shows on both."""

from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneFolder, SceneItem, SourceConfig

H, V = "horizontal", "vertical"


def _col() -> SceneCollection:
    P = lambda i, part: SourceConfig(id=i, kind=PART_KIND, name=i, settings={"scene": part})  # noqa: E731
    return SceneCollection(
        canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
        sources=[P("p-game", "game"), P("p-tall", "tall"), P("p-shared", "shared"), P("p-in-h", "inner")],
        scenes=[
            Scene(id="h1", name="Gaming", canvas=H, items=[SceneItem(source="p-game"), SceneItem(source="p-shared")]),
            Scene(id="v1", name="Tall", canvas=V, items=[SceneItem(source="p-tall"), SceneItem(source="p-shared")]),
            Scene(id="game", name="Game", canvas=H, kind="part", folder="desk", items=[SceneItem(source="p-in-h")]),
            Scene(id="inner", name="Inner", canvas=H, kind="part", folder="desk"),
            Scene(id="tall", name="Tall chat", canvas=V, kind="part", folder="phone"),
            Scene(id="shared", name="Alerts", canvas=H, kind="part"),
            Scene(id="unused-v", name="New tall", canvas=V, kind="part"),
        ],
        folders=[SceneFolder(id="desk", name="Desk", canvas=H, holds="part"),
                 SceneFolder(id="phone", name="Phone", canvas=H, holds="part"),
                 SceneFolder(id="empty", name="Just made", canvas=H, holds="part")],
    )


def _names(col, canvas):
    return {(f.name if f else None): sorted(p.name for p in parts) for f, parts in col.grouped_parts_on(canvas)}


def test_each_shape_lists_its_own_sprigs():
    col = _col()
    assert _names(col, V) == {None: ["Alerts", "New tall"], "Phone": ["Tall chat"], "Just made": []}
    assert _names(col, H) == {None: ["Alerts"], "Desk": ["Game", "Inner"], "Just made": []}  # Inner: inside Game


def test_a_sprig_shared_by_a_vertical_bloom_shows_there_too():
    col = _col()
    shared = col.scene("shared")
    assert col.part_on(shared, H) and col.part_on(shared, V)
    assert not col.part_on(col.scene("game"), V) and not col.part_on(col.scene("tall"), H)


def test_a_sprig_reads_as_what_it_shows():
    """Sprigs get the icon of what they hold (user, 2026-11-19), so a renamed one still reads at a glance."""
    S = lambda i, kind: SourceConfig(id=i, kind=kind, name=i)  # noqa: E731
    P = lambda i, part: SourceConfig(id=i, kind=PART_KIND, name=i, settings={"scene": part})  # noqa: E731
    col = SceneCollection(
        canvases=[Canvas(id=H, width=1920, height=1080)],
        sources=[S("cam", "camera"), S("mic", "audio_input"), S("bg", "color"), S("chat", "chat"),
                 S("game", "game_capture"), P("p-cam", "cam-sprig")],
        scenes=[Scene(id="cam-sprig", name="Me", canvas=H, kind="part",
                      items=[SceneItem(source="bg"), SceneItem(source="cam"), SceneItem(source="mic")]),
                Scene(id="wrap", name="Wrapped", canvas=H, kind="part", items=[SceneItem(source="p-cam")]),
                Scene(id="mix", name="Mixed", canvas=H, kind="part",
                      items=[SceneItem(source="chat"), SceneItem(source="game")]),
                Scene(id="colour", name="Wash", canvas=H, kind="part", items=[SceneItem(source="bg")]),
                Scene(id="empty", name="Empty", canvas=H, kind="part")])
    kinds = {s.id: col.sprig_kind(s, H) for s in col.parts()}
    assert kinds == {"cam-sprig": "camera", "wrap": "camera", "mix": "scene", "colour": "color", "empty": "empty"}


def test_empty_and_nested_sprigs_get_their_own_icon():
    """A blank sprig shows an empty icon until something goes in; two or more sprigs inside show a nested one
    (user, 2026-11-19)."""
    S = lambda i, kind: SourceConfig(id=i, kind=kind, name=i)  # noqa: E731
    P = lambda i, part: SourceConfig(id=i, kind=PART_KIND, name=i, settings={"scene": part})  # noqa: E731
    col = SceneCollection(
        canvases=[Canvas(id=H, width=1920, height=1080)],
        sources=[S("cam", "camera"), S("chat", "chat"), P("p-cam", "cams"), P("p-chat", "chats"), P("p-none", "blank")],
        scenes=[Scene(id="cams", name="Cam", canvas=H, kind="part", items=[SceneItem(source="cam")]),
                Scene(id="chats", name="Chat", canvas=H, kind="part", items=[SceneItem(source="chat")]),
                Scene(id="blank", name="Blank", canvas=H, kind="part"),
                Scene(id="nest", name="Nest", canvas=H, kind="part",
                      items=[SceneItem(source="p-cam"), SceneItem(source="p-chat")]),
                Scene(id="one", name="One", canvas=H, kind="part", items=[SceneItem(source="p-none")]),
                Scene(id="nest-and-cam", name="Mix", canvas=H, kind="part",
                      items=[SceneItem(source="p-chat"), SceneItem(source="p-cam"), SceneItem(source="cam")])])
    kinds = {s.id: col.sprig_kind(s, H) for s in col.parts()}
    assert kinds["blank"] == "empty" and kinds["one"] == "empty"  # an empty sprig inside shows nothing
    assert kinds["nest"] == "nested"
    assert kinds["nest-and-cam"] == "scene"  # sprigs plus other things: the plain sprig leaf
    col.scene("blank").items.append(SceneItem(source="chat"))
    assert col.sprig_kind(col.scene("blank"), H) == "chat"  # something added: the icon changes


def test_leaves_tags_are_icons():
    from sprigcast.app import theme
    from sprigcast.app.build_stage import tag_badges

    assert tag_badges("") == []
    assert tag_badges("2 hidden here · filters · problem") == [
        ("hide", "slate"), ("funnel", "violet"), ("flag", "rose")]
    assert tag_badges("waiting") == [("hourglass", "yellow")]


def test_a_capture_card_is_called_one(tmp_path, monkeypatch):
    """Adding the Elgato HD60 X from Video capture: titled Video Capture when opened on a device (mockup 47), full HD, filling the canvas, its own
    icon (PC, 2026-11-19)."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CaptureCardTest")
    QSettings().clear()
    from sprigcast.app.build_stage import ROLE_KIND
    from sprigcast.app.camera_dialog import CameraDialog
    from sprigcast.app.main_window import MainWindow
    from sprigcast.sources.camera import CameraDevice

    card, cam = CameraDevice(0, "Elgato HD60 X", "card"), CameraDevice(1, "Facecam MK.2", "cam")
    dialog = CameraDialog([card], {"name": card.name, "path": card.path})
    assert dialog.heading.text() == "Video Capture" and dialog.settings()["width"] == 1920
    dialog.deleteLater()
    dialog = CameraDialog([cam], {"name": cam.name, "path": cam.path})
    assert dialog.heading.text() == "Video Capture" and dialog.settings()["width"] == 1280
    dialog.deleteLater()

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas=H)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("b")
        w._add_camera(card)
        item = w._item()  # in the bloom's sprig
        assert w._kind_and_swatch(col.source(item.source), H)[0] == "capture_card"
        w._place_new_sources({item.source: (1920, 1080)})
        assert (item.x, item.y, round(item.scale * 1920)) == (0, 0, 1920)  # (user 2026-12-16) a card fills it
    finally:
        w.close()
        QSettings().clear()


def test_new_sources_start_at_their_own_size_but_text(tmp_path, monkeypatch):
    """Text keeps the size its words make (user, 2026-11-19). Since 2026-12-22 a leaf comes in at its own size,
    shrunk only to fit (as OBS: no made-up size); since 2026-12-25 live video (cameras, captures, screens) comes in
    as big as fits the canvas, on either canvas."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("StartSizeTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
                          scenes=[Scene(id="b", name="Main", canvas=H), Scene(id="v", name="Tall", canvas=V)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="window", kind="window_capture", name="Window"))
        w._add_item(SourceConfig(id="screen", kind="display_capture", name="Screen"))
        w._add_item(SourceConfig(id="page", kind="browser", name="Page", settings={"width": 1280, "height": 1024}))
        w._add_item(SourceConfig(id="small", kind="media", name="Clip"))
        w._add_item(SourceConfig(id="cam", kind="camera", name="Cam", settings={"name": "Facecam MK.2"}))
        w._add_item(SourceConfig(id="alert", kind="browser", name="Alert",
                                 settings={"file": str(tmp_path / "alert.html"), "width": 640, "height": 260}))
        w._add_item(SourceConfig(id="words", kind="text", name="Words"))
        w._add_item(SourceConfig(id="mic", kind="audio_input", name="Mic"))
        w._add_item(SourceConfig(id="talk", kind="chat", name="Chat"))  # placed by _add_chat: never refitted
        assert set(w._start_sizes) == {"window", "screen", "page", "small", "cam", "alert"}
        w._place_new_sources({"window": (800, 600), "screen": (2560, 1440), "page": (1280, 1024),
                              "small": (640, 360), "cam": (3840, 2160), "alert": (640, 260)})
        at = {i.source: i for s in col.scenes for i in s.items}
        # (user 2026-12-22, after OBS) every leaf at its real size, centred, shrunk only when bigger than the canvas;
        # (user 2026-12-25) live video (cameras, captures, screens) as big as fits the canvas, its shape kept
        assert (at["window"].x, at["window"].y, at["window"].scale) == (240, 0, 1.8)  # an 800x600 window fits
        assert (at["screen"].x, at["screen"].y, round(2560 * at["screen"].scale)) == (0, 0, 1920)  # too big: fitted
        assert (at["page"].scale, at["page"].x, at["page"].y) == (1.0, 320, 28)  # the Width and Height it was given
        assert (round(640 * at["small"].scale), at["small"].x, at["small"].y) == (640, 640, 360)  # its own size
        assert (round(3840 * at["cam"].scale), at["cam"].x, at["cam"].y) == (1920, 0, 0)  # a 4K camera: shrunk to fit
        assert (round(640 * at["alert"].scale), at["alert"].x) == (640, 640)  # a page from a file: the size it's built
        assert not w._start_sizes
        w._pick_bloom("v")
        from PySide6.QtGui import QImage

        wide = tmp_path / "wide.png"
        QImage(1920, 1080, QImage.Format.Format_RGB32).save(str(wide))
        w._add_item(SourceConfig(id="pic", kind="image", name="Pic", settings={"path": str(wide)}))
        w._place_new_sources({"pic": (1920, 1080)})
        pic = next(i for s in col.scenes for i in s.items if i.source == "pic")
        assert round(1920 * pic.scale) == 1080 and pic.x == 0  # as wide as the tall canvas, not past it
        # a small webcam and a 720p capture card come in as big as fits, on the tall canvas too
        w._add_item(SourceConfig(id="webcam", kind="camera", name="Webcam", settings={"name": "USB Camera"}))
        w._add_item(SourceConfig(id="card", kind="camera", name="Card", settings={"name": "HD60 X"}))
        w._place_new_sources({"webcam": (640, 480), "card": (1280, 720)})
        at = {i.source: i for s in col.scenes for i in s.items}
        assert (round(640 * at["webcam"].scale), at["webcam"].x, at["webcam"].y) == (1080, 0, 555)
        assert (round(1280 * at["card"].scale), at["card"].x, round(at["card"].y)) == (1080, 0, 656)
    finally:
        w.close()
        QSettings().clear()


def test_a_picture_added_before_its_file_is_placed_by_the_file(tmp_path, monkeypatch):
    """An image leaf with no picture yet shows the 64 px missing pattern; it waits for its file instead of
    being fitted to the pattern (11.25x: a 4K picture then read X 20000, W 4000, Ubuntu sim, Dew row 186)."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PictureLaterTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    big = tmp_path / "big.png"
    QImage(3840, 2160, QImage.Format.Format_RGB32).save(str(big))
    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas=H)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="pic", kind="image", name="Pic", settings={"path": ""}))
        w._place_new_sources({"pic": (64, 64)})  # the missing-picture pattern
        assert "pic" in w._start_sizes
        col.source("pic").settings["path"] = str(big)
        w._place_new_sources({"pic": (64, 64)})  # the engine hasn't read the new file yet: the file's size wins
        pic = next(i for s in col.scenes for i in s.items if i.source == "pic")
        assert (round(3840 * pic.scale), pic.x, pic.y) == (1920, 0, 0) and not w._start_sizes  # shrunk to fit
    finally:
        w.close()
        QSettings().clear()


def test_leaves_drops_land_anywhere_on_a_tall_sprig_row():
    """A sprig's Leaves row is tall (its contents under it): a drop over its lower half goes after it, its upper
    half before it, not only Qt's few pixels at the edges (PC, 2026-11-20)."""
    from PySide6.QtWidgets import QApplication, QListWidgetItem

    QApplication.instance() or QApplication([])
    from sprigcast.app.build_stage import ROLE_CHILDREN, ROLE_NAME, InsideList

    view = InsideList()
    view.resize(320, 600)
    for name, children in (("Cam", []), ("Sprig", [(0, "a", False), (0, "b", False), (0, "c", False)]), ("Chat", [])):
        row = QListWidgetItem(name)
        row.setData(ROLE_NAME, name)
        row.setData(ROLE_CHILDREN, children)
        view.addItem(row)
    view.show()
    QApplication.processEvents()
    tall = view.visualItemRect(view.item(1))
    assert tall.height() > 60
    assert view._slot_at(tall.top() + tall.height() * 0.3) == 1
    assert view._slot_at(tall.top() + tall.height() * 0.7) == 2
    assert view._slot_at(view.visualItemRect(view.item(2)).bottom() + 20) == 3
    moved = []
    view.moved.connect(lambda a, b: moved.append((a, b)))
    view.setCurrentRow(0)

    class Drop:  # what dropEvent reads
        def __init__(self, y):
            from PySide6.QtCore import QMimeData, QPointF
            self._pos, self._mime = QPointF(10, y), QMimeData()

        def mimeData(self):
            return self._mime

        def position(self):
            return self._pos

        def setDropAction(self, _a):
            pass

        def accept(self):
            pass

    view.dropEvent(Drop(tall.top() + tall.height() * 0.7))  # Cam dropped on the lower half of the sprig
    assert moved == [(0, 1)]
    # One row down, dropped on the upper half of the row below: it goes below that row too (PC build 6: these
    # did nothing), and dropped on its own row it stays.
    moved.clear()
    view.dropEvent(Drop(tall.top() + tall.height() * 0.3))
    assert moved == [(0, 1)]
    cam = view.visualItemRect(view.item(0))
    view.dropEvent(Drop(cam.top() + cam.height() * 0.8))
    assert moved == [(0, 1)]
    view.setCurrentRow(2)  # Chat, going up onto the sprig's lower half: above it
    view.dropEvent(Drop(tall.top() + tall.height() * 0.7))
    assert moved == [(0, 1), (2, 1)]


def test_live_never_shows_the_empty_card_of_a_bloom_picked_in_build(tmp_path, monkeypatch):
    """An empty bloom picked in Build has a card in its middle. Going to Live left the card over the on-air
    picture (build 44650482934, 2026-11-20)."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("EmptyCardTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)],
                          sources=[SourceConfig(id="wall", kind="color", name="Wall")],
                          scenes=[Scene(id="air", name="Main", canvas=H, items=[SceneItem(source="wall")]),
                                  Scene(id="new", name="New", canvas=H)],
                          active_scenes={H: "air"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._set_mode("build")
        w._pick_bloom("new")
        assert w.previews[H].hint is not None and col.active_scenes[H] == "air"
        w._set_mode("live")
        assert w.previews[H].hint is None and w.engine.staged == {}
        w._set_mode("build")
        assert w.previews[H].hint is not None
    finally:
        w.close()
        QSettings().clear()


def test_a_plugin_added_in_an_open_sprig_goes_on_each_of_its_canvases():
    """Dew, build 51: + Add → Plugins put the plugin only on the canvas in view. Blooms hold sprigs, so it is added
    with a sprig open: that sprig's vertical layout gets the plugin's sprig too, shaped for that canvas."""
    from sprigcast.core.scene import SourceConfig
    from test_control_api import _collection

    col = _collection()
    frame = col.scene("p-frame")
    tall = col.add_shape(frame, "vertical", "p-frame-v")
    col.sources.append(SourceConfig(id="snap", kind="color", name="Snap", settings={}))
    made = col.own_sprig(tall, "snap", (36, 64), "Snap")  # added while looking at the vertical layout
    placed = {c.settings.get("scene") for i in tall.items + frame.items
              for c in col.sources if c.id == i.source and c.kind == "scene"}
    assert made.id in placed
    assert {s.canvas for s in col.shapes(made)} == {"horizontal", "vertical"}
    assert made.canvas == "vertical"  # it starts where it was added
    assert sum(1 for i in frame.items for c in col.sources if c.id == i.source and c.settings.get("scene") == made.id) == 1
    assert sum(1 for i in tall.items for c in col.sources if c.id == i.source and c.settings.get("scene") == made.id) == 1



def test_new_leaves_start_in_the_canvas_shape_and_pages_fill_it(tmp_path, monkeypatch):
    """(user 2026-12-08) "added to the horizontal gives the horizontal version while on vertical gives the vertical
    version ... do not set placement to 1280 x 720 overlays when added should show the best size at start"."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("StartShapeTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
                          scenes=[Scene(id="b", name="Main", canvas=H), Scene(id="v", name="Tall", canvas=V)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("v")
        w._add_item(SourceConfig(id="page", kind="browser", name="Page", settings={"url": "https://example.com"}))
        assert (col.source("page").settings["width"], col.source("page").settings["height"]) == (1080, 1920)
        w._place_new_sources({"page": (1080, 1920)})
        page = next(i for s in col.scenes for i in s.items if i.source == "page")
        assert (page.x, page.y, round(1080 * page.scale)) == (0, 0, 1080)  # the whole tall canvas, ready to adjust
        w._add_item(SourceConfig(id="phone", kind="display_capture", name="Phone"))
        w._place_new_sources({"phone": (1080, 1920)})
        phone = next(i for s in col.scenes for i in s.items if i.source == "phone")
        assert round(1920 * phone.scale) == 1920  # a screen fills the tall canvas too (user 2026-12-16)
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="mine", kind="browser", name="Mine", settings={"width": 500, "height": 300}))
        assert col.source("mine").settings["width"] == 500  # a size the user set is kept
    finally:
        w.close()
        QSettings().clear()


def test_the_control_api_starts_leaves_by_the_same_rule():
    """Maple, build 15: through the API a 1920x1080 page hung 840 px off a vertical canvas (user 2026-12-16: pages
    fill the canvas, pictures come in at their own size, nothing past the canvas)."""
    import sprigcast.sources  # noqa: F401 (registers the built-in kinds)
    from sprigcast.core.scene import SceneItem

    col = SceneCollection(canvases=[Canvas(id=V, width=1080, height=1920)],
                          sources=[SourceConfig(id="page", kind="browser", name="Page",
                                                settings={"width": 1920, "height": 1080}),
                                   SourceConfig(id="paint", kind="color", name="Paint",
                                                settings={"width": 1920, "height": 1080}),
                                   SourceConfig(id="dot", kind="color", name="Dot",
                                                settings={"width": 100, "height": 100})],
                          scenes=[Scene(id="v", name="Tall", canvas=V)])
    layout = col.scene("v")
    for source_id in ("page", "paint", "dot"):
        item = SceneItem(source=source_id)
        col.starting_place(item, col.source(source_id).kind, layout)
        layout.items.append(item)
    page, paint, dot = layout.items
    assert (round(1920 * page.scale), page.x, round(page.y)) == (1080, 0, 656)  # as wide as the tall canvas
    assert round(1920 * paint.scale) == 1080  # bigger than the canvas: fitted inside it
    assert (dot.x, dot.y, dot.scale) == (0, 0, 1.0)  # small: OBS's place, as big as it is


def test_text_from_the_api_starts_a_little_in_like_the_plus_menu():
    """Maple, build 15: item.add with a text leaf sat at 0, 0 on both canvases; the + menu puts it 5% in, below
    TikTok's tabs on a tall canvas."""
    import sprigcast.sources  # noqa: F401 (registers the built-in kinds)
    from sprigcast.core.scene import SceneItem

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
                          sources=[SourceConfig(id="words", kind="text", name="Words", settings={"text": "Hi"})],
                          scenes=[Scene(id="b", name="Main", canvas=H), Scene(id="v", name="Tall", canvas=V)])
    wide, tall = SceneItem(source="words"), SceneItem(source="words")
    col.starting_place(wide, "text", col.scene("b"))
    col.starting_place(tall, "text", col.scene("v"))
    assert (wide.x, wide.y, wide.scale) == (96, 54, 1.0)
    assert (tall.x, tall.y) == (54, 230.4)


def test_a_new_camera_read_smaller_than_the_canvas_is_asked_for_a_sharper_size(tmp_path, monkeypatch):
    """User 2026-12-25: "make sure when resizing it does not blur or lose the quality". A capture card read at 1280x720
    and fitted to a 1920x1080 canvas would be blown up 1.5x: it's asked for 1920x1080 and fitted again when that
    comes (or the device's own answer, after a few seconds). A webcam only on a computer with room to spare."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.sources import camera

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SharpCameraTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)], scenes=[Scene(id="b", name="Main", canvas=H)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="card", kind="camera", name="Card", settings={"name": "Elgato HD60 X"}))
        w._place_new_sources({"card": (1280, 720)})
        card = col.source("card")
        assert (card.settings["width"], card.settings["height"]) == (1920, 1080)
        assert "card" in w._start_sizes  # waits for the new picture
        w._place_new_sources({"card": (1280, 720)})  # the old picture still: not fitted again yet
        assert "card" in w._start_sizes
        w._place_new_sources({"card": (1920, 1080)})
        item = next(i for s in col.scenes for i in s.items if i.source == "card")
        assert (round(1920 * item.scale), item.x, item.y) == (1920, 0, 0) and not w._start_sizes
    finally:
        w.close()
        QSettings().clear()
    canvas = Canvas(id=H, width=1920, height=1080)
    webcam = SourceConfig(id="w", kind="camera", name="Webcam", settings={"name": "USB Camera"})
    assert camera.sharp_read_size(webcam, canvas, roomy=False) is None  # a light PC keeps the light size
    assert camera.sharp_read_size(webcam, canvas, roomy=True) == (1920, 1080)
    custom = SourceConfig(id="c", kind="camera", name="C", settings={"name": "USB Camera", "capture_mode": "custom"})
    assert camera.sharp_read_size(custom, canvas, roomy=True) is None  # a device mode set by hand stays
    small = Canvas(id=H, width=1280, height=720)
    assert camera.sharp_read_size(webcam, small, roomy=True) is None  # already covers the canvas
    tall = Canvas(id=V, width=1080, height=1920)
    assert camera.sharp_read_size(webcam, tall, roomy=True) is None  # 1280 wide covers a 1080-wide tall canvas


def test_keep_original_size_brings_a_new_camera_in_at_its_own_size(tmp_path, monkeypatch):
    """User 2026-12-25: "main thing that can set in there setting keep original size". Settings › Building › New
    Leaves › Keep Original Size: a new camera comes in at the size it's read, centred, and isn't asked for more."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.preview import KEEP_SIZE_KEY

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("KeepSizeTest")
    QSettings().clear()
    QSettings().setValue(KEEP_SIZE_KEY, True)
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)], scenes=[Scene(id="b", name="Main", canvas=H)])
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._pick_bloom("b")
        w._add_item(SourceConfig(id="card", kind="camera", name="Card", settings={"name": "Elgato HD60 X"}))
        w._place_new_sources({"card": (1280, 720)})
        card = col.source("card")
        assert "width" not in card.settings and not w._start_sizes  # not asked for a bigger size
        item = next(i for s in col.scenes for i in s.items if i.source == "card")
        assert (round(1280 * item.scale), item.x, item.y) == (1280, 320, 180)
    finally:
        w.close()
        QSettings().clear()
