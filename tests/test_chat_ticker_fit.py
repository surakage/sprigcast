"""A Bottom Ticker chat runs the full width of its canvas and stays slim (user 2026-12-08: "i would like the chat to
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
