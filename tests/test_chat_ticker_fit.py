"""A Ticker chat runs the full width of its canvas and stays slim (user 2026-12-08: "i would like the chat to
always fill the width of the canvas its added to while keeping the slim look")."""

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _world(look="ticker", **item):
    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
                          scenes=[Scene(id="b", name="B", canvas="h"), Scene(id="t", name="T", canvas="v")],
                          active_scenes={"h": "b", "v": "t"})
    col.sources.append(SourceConfig(id="chat", kind="chat", name="Chat",
                                    settings={"chat_look": look, "width": 1200, "height": 64}))
    placed = SceneItem(source="chat", x=300, y=980, scale=1.6, **item)  # stretched to the width by hand: tall
    col.scene("b").items.append(placed)
    return col, placed


def test_a_ticker_fills_the_width_and_keeps_its_slim_height_and_its_bottom():
    col, placed = _world()
    bottom = placed.y + 64 * 1.6
    assert col.fit_tickers()
    assert col.source("chat").settings["width"] == 1920
    assert placed.x == 0 and placed.scale == 1.0 and placed.scale_y is None
    assert abs(placed.y + 64 - bottom) < 0.01  # stays on the bottom edge it had, 64 tall
    assert not col.fit_tickers()  # nothing new: nothing moves


def test_on_both_canvases_each_place_runs_its_canvas_width():
    col, placed = _world()
    tall = SceneItem(source="chat", x=0, y=0, scale=1.0)
    col.scene("t").items.append(tall)
    col.fit_tickers()
    assert col.source("chat").settings["width"] == 1920
    assert abs(1920 * tall.scale - 1080) < 0.01 and tall.y == 0  # top half: keeps its top


def test_other_chat_looks_and_turned_places_are_left_alone():
    col, placed = _world(look="card")
    assert not col.fit_tickers() and placed.scale == 1.6
    col, placed = _world(rotation=90.0)
    assert not col.fit_tickers() and placed.scale == 1.6


def test_at_the_top_its_box_flips_to_hang_from_the_top_edge():
    """(user 2026-12-08) "a top version and bottom so the box flips to accommodate what side it's on"."""
    import numpy as np
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import Line
    from sprigcast.sources.chat import ChatBox

    col, placed = _world()
    col.fit_tickers()
    assert col.source("chat").settings.get("ticker_edge", "bottom") == "bottom"
    placed.y = 10  # moved up to the top
    assert col.fit_tickers() and col.source("chat").settings["ticker_edge"] == "top" and placed.y == 10

    line = [Line(ChatMessage("twitch", "Moplet", "hi garden!"), 0.0)]
    corners = {}
    for edge in ("top", "bottom"):
        frame = ChatBox({"chat_look": "ticker", "width": 800, "height": 64, "ticker_edge": edge}).draw(line, 0.0)
        alpha = np.asarray(frame)[..., 3]
        corners[edge] = (int(alpha[0, -1]), int(alpha[-1, -1]))  # the right end's top and bottom corner
    assert corners["top"][0] > 0 and corners["top"][1] == 0  # flat on the top edge, round below
    assert corners["bottom"][0] == 0 and corners["bottom"][1] > 0


def test_a_big_garden_is_walked_once():
    """Dew, build 6: fitting a Bottom Ticker held the window 2.2 s in a big garden (a walk for each place)."""
    import time

    from sprigcast.core.scene import PART_KIND

    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080)])
    parts = []
    for i in range(60):
        part = Scene(id=f"p{i}", name=f"P{i}", canvas="h", kind="part")
        col.scenes.append(part)
        parts.append(part)
        col.sources.append(SourceConfig(id=f"ps{i}", name=f"PS{i}", kind=PART_KIND, settings={"scene": part.id}))
    col.sources.append(SourceConfig(id="t", name="T", kind="chat", settings={"chat_look": "ticker"}))
    for part in parts[:30]:
        part.items.append(SceneItem(source="t"))
    for j in range(30):
        parts[j + 30].items.append(SceneItem(source=f"ps{j}"))
    for i in range(90):
        col.scenes.append(Scene(id=f"b{i}", name=f"B{i}", canvas="h", kind="show",
                                items=[SceneItem(source=f"ps{(i * 8 + j) % 60}") for j in range(8)]))
    shown = col.shown_all("h")
    assert all(col.view_region(p) == col.view_region(p, shown) for p in parts)
    few = {"p3", "p7", "p40"}  # asked about some only: the same answers, and what doesn't lead to them isn't walked
    some = col.shown_all("h", few)
    assert {k: some[k] for k in few} == {k: shown[k] for k in few} and len(some) < 8
    assert col.shown_all("h", set()) == {}
    start = time.perf_counter()
    col.fit_tickers()
    assert time.perf_counter() - start < 0.25  # 0.5 s before, 0.01 s now
