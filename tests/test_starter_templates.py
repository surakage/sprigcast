"""Get started's show templates: each bloom shows one sprig named after it, holding shared sprigs with their own
leaves, placed inside the canvas (user 2026-12-04)."""

import pytest

from sprigcast.app import getting_started as gs
from sprigcast.app.starter import StarterChoice, build_starter
from sprigcast.app.starter_templates import LAYOUTS, PIECES, preview_boxes
from sprigcast.core.scene import PART_KIND, Canvas, SceneCollection


def _garden():
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                     Canvas(id="vertical", width=1080, height=1920)], sources=[], scenes=[])


def _build(show, live=True, places=("twitch",), camera=True):
    col = _garden()
    blooms, names = gs.plan_blooms(gs.Answers(content=show, live=live, record=not live))
    made = build_starter(col, StarterChoice(
        camera={"name": "Cam", "width": 1920, "height": 1080} if camera else None, monitor=(0, 1920, 1080),
        blooms=blooms, names=names, show=show, live=live, places=list(places)))
    return col, made


@pytest.mark.parametrize("show", [k for k, _l, _i in gs.CONTENT])
def test_every_bloom_shows_its_own_sprig_with_shared_sprigs_inside(show):
    col, made = _build(show)
    sources = {s.id: s for s in col.sources}
    for bloom in (col.scene(i) for i in made):
        assert len(bloom.items) == 1 and sources[bloom.items[0].source].kind == PART_KIND  # blooms hold sprigs only
        sprig = col.bloom_sprig(bloom)
        assert sprig.name == bloom.name.removesuffix(" (vertical)")
        canvas = col.canvas(bloom.canvas)
        shape = col.shape_for(sprig, canvas.id)
        assert shape.canvas == canvas.id  # each shape has its own layout
        for item in shape.items:
            part = col.part_of(sources[item.source])
            if part is None:
                continue
            assert part.name in PIECES and part.items  # a shared sprig with its own leaves
            w, h = PIECES[part.name]
            drawn_w, drawn_h = w * item.scale, h * item.scale
            assert -1 <= item.x and item.x + drawn_w <= canvas.width + 1  # placed inside the canvas
            assert -1 <= item.y and item.y + drawn_h <= canvas.height + 1
    again = SceneCollection.from_json(col.model_dump_json())
    assert len(again.scenes) == len(col.scenes)


def test_shows_get_their_own_pieces():
    def pieces(show, **kw):
        col, _made = _build(show, **kw)
        return {p.name for p in col.parts() if p.name in PIECES}

    assert {"Webcam", "Guest", "Lower Third"} <= pieces("podcasts")
    assert "Now Playing" in pieces("music")
    assert "Scoreboard" in pieces("esports") and "Scoreboard" in pieces("sports")
    assert "Topic Bar" in pieces("tutorials")
    # recording only: nobody chats or follows
    assert not {"Chat Box", "Alerts"} & pieces("chatting", live=False)
    # the chat box only with a place whose chat SprigCast shows
    assert "Chat Box" not in pieces("chatting", places=("tiktok",))
    assert "Chat Box" in pieces("chatting", places=("kick",))


def test_shared_sprigs_are_made_once_and_the_camera_once():
    col, _made = _build("gaming")
    names = [p.name for p in col.parts()]
    assert names.count("Webcam") == 1 and names.count("Alerts") == 1
    assert sum(1 for s in col.sources if s.kind == "camera") == 1


def test_no_camera_leaves_a_spot_for_one():
    col, _made = _build("chatting", camera=False)
    webcam = next(p for p in col.parts() if p.name == "Webcam")
    texts = [s.settings.get("text") for s in col.sources if s.kind == "text"]
    assert "Your Camera" in texts and webcam.items


def test_portrait_spots_keep_out_of_the_phone_apps_buttons_and_captions():
    for key, layout in LAYOUTS.items():
        for spot in layout.spots:
            if spot.port is None or spot.piece == "Webcam":
                continue
            x, y, w, h = spot.port
            assert y >= 0.11 and y + h <= 0.78, (key, spot.piece)


def test_previews_follow_the_answers():
    fill, boxes = preview_boxes("Just Chatting", "chatting", live=False)
    assert fill == "camera" and "Chat Box" not in {p for p, _b in boxes}
    assert preview_boxes("Just Chatting", "podcasts")[0] == "duo"


def test_record_only_has_no_waiting_screens_and_an_outro():
    blooms, names = gs.plan_blooms(gs.Answers(content="gaming", live=False, record=True))
    assert "Starting soon" not in blooms and "Be right back" not in blooms and names["Ending"] == "Outro"


def test_both_records_whenever_you_go_live():
    col = _garden()
    gs.apply_path(gs.Answers(content="gaming", live=True, record=True), col, set())
    assert col.recording.record_when_live
    gs.apply_path(gs.Answers(content="gaming", live=True, record=False), col, set())
    assert not col.recording.record_when_live
