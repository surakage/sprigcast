"""Groups (user 2026-12-27 "add a group system"): a group is a sprig holding several things. The core's
SceneCollection.group / ungroup (Build's Group and Ungroup call them) and the Control API's group.* actions."""

import pytest
from test_control_api import FakeHost

from sprigcast.control.native import ApiError, NativeApi, answer
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="cam", kind="color", name="Cam"), SourceConfig(id="logo", kind="color", name="Logo"),
                 SourceConfig(id="game", kind="color", name="Game")],
        scenes=[Scene(id="live-h", name="Live", canvas="horizontal",
                      items=[SceneItem(source="game"), SceneItem(source="cam", x=100, y=200, scale=0.5),
                             SceneItem(source="logo", x=300, y=50, scale=2.0, rotation=15.0)]),
                Scene(id="solo", name="Solo", canvas="horizontal")],
        active_scenes={"horizontal": "live-h"},
    )


@pytest.fixture
def api():
    return NativeApi(FakeHost(_collection()))


def test_group_then_ungroup_puts_everything_back_where_it_was():
    col = _collection()
    bloom = col.scene("live-h")
    before = [it.model_copy(deep=True) for it in bloom.items]
    part, placement = col.group(bloom, [1, 2], "Corner")
    assert [it.source for it in bloom.items] == ["game", placement.id]
    things = col.ungroup(bloom, 1)
    assert [it.source for it in bloom.items] == ["game", "cam", "logo"] and things == bloom.items[1:]
    assert [it.model_dump() for it in bloom.items] == [it.model_dump() for it in before]
    assert all(s.id != part.id for s in col.scenes) and all(c.id != placement.id for c in col.sources)


def test_ungroup_takes_on_the_groups_move_and_size():
    col = _collection()
    bloom = col.scene("live-h")
    _part, _placement = col.group(bloom, [1, 2], "Corner")
    group = bloom.items[1]
    group.x, group.y, group.scale, group.visible = 10.0, 20.0, 0.5, False
    cam, logo = col.ungroup(bloom, 1)
    assert (cam.x, cam.y, cam.scale) == (60.0, 120.0, 0.25)
    assert (logo.x, logo.y, logo.scale, logo.rotation) == (160.0, 45.0, 1.0, 15.0)
    assert not cam.visible and not logo.visible  # a hidden group's things stay hidden


def test_a_group_other_blooms_use_stays_for_them():
    col = _collection()
    bloom, solo = col.scene("live-h"), col.scene("solo")
    part, placement = col.group(bloom, [1, 2], "Corner")
    other = SourceConfig(id="corner-2", kind="scene", name="Corner", settings={"scene": part.id})
    col.sources.append(other)
    solo.items.append(SceneItem(source=other.id))
    col.ungroup(bloom, 1)
    assert col.scene(part.id) is part and [it.source for it in part.items] == ["cam", "logo"]
    assert col.source(other.id) and all(c.id != placement.id for c in col.sources)


@pytest.mark.parametrize("change, words", [
    (lambda it: setattr(it, "rotation", 90.0), "turned"),
    (lambda it: setattr(it, "flip_x", True), "mirrored"),
    (lambda it: setattr(it, "crop", (4, 0, 0, 0)), "cropped"),
    (lambda it: (setattr(it, "bounds", "fit"), setattr(it, "bounds_size", (300.0, 200.0))), "Bounds"),
])
def test_ungroup_refuses_what_its_things_cant_take_on(change, words):
    col = _collection()
    bloom = col.scene("live-h")
    col.group(bloom, [1, 2], "Corner")
    change(bloom.items[1])
    with pytest.raises(ValueError, match=words):
        col.ungroup(bloom, 1)
    assert len(bloom.items) == 2  # nothing changed


def test_ungroup_of_something_else_is_refused():
    col = _collection()
    with pytest.raises(ValueError, match="isn't a group"):
        col.ungroup(col.scene("live-h"), 0)


def test_group_make_and_ungroup_over_the_api(api):
    out = api.run("group.make", {"bloom": "Live", "items": ["Cam", "Logo"], "name": "Corner"})
    assert out["group"] == "Corner" and "scenes" in api.host.commits
    assert [api.col.source(i.source).kind for i in api.col.scene("live-h").items] == ["color", "scene"]
    reply = answer(api, {"do": "group.ungroup", "id": 1, "bloom": "Live", "groupId": out["groupId"]})
    assert reply["result"] == {"ungrouped": "Corner", "items": ["Cam", "Logo"]}
    assert [i.source for i in api.col.scene("live-h").items] == ["game", "cam", "logo"]


def test_group_make_needs_two_things_in_one_place(api):
    for data in ({"bloom": "Live", "items": ["Cam"], "name": "Corner"},
                 {"bloom": "Live", "items": ["Cam", "Logo"], "name": " "}):
        with pytest.raises(ApiError) as caught:
            api.run("group.make", data)
        assert caught.value.code == "bad_request"
    with pytest.raises(ApiError) as caught:
        api.run("group.make", {"bloom": "Live", "items": ["Cam", "Nope"], "name": "Corner"})
    assert caught.value.code == "not_found"


def test_ungroup_refusal_comes_back_in_words(api):
    out = api.run("group.make", {"bloom": "Live", "items": ["Cam", "Logo"], "name": "Corner"})
    api.col.scene("live-h").items[1].rotation = 45.0
    reply = answer(api, {"do": "group.ungroup", "id": 7, "bloom": "Live", "group": out["group"]})
    assert reply["id"] == 7 and not reply["ok"] and reply["error"]["code"] == "not_allowed"
    assert "turned" in reply["error"]["message"]


def test_group_names_act_on_sprigs(api):
    made = api.run("group.make", {"bloom": "Live", "items": ["Cam", "Logo"], "name": "Corner"})
    reply = answer(api, {"do": "group.rename", "id": 1, "group": "Corner", "name": "Top Corner"})
    assert reply["ok"], reply
    assert api.col.scene(made["groupId"]).name == "Top Corner"
    assert [g["name"] for g in answer(api, {"do": "groups.list", "id": 2})["result"]["sprigs"]] == ["Top Corner"]
    reply = answer(api, {"do": "group.remove", "id": 3, "groupId": made["groupId"]})
    assert reply["ok"] and reply["result"]["removed"] == "Top Corner"


def test_an_ungrouped_bloom_stays_ungrouped_when_sprigcast_opens_again(tmp_path):
    """User 2026-12-28: "sprigcast keep creating new groups I ungroup ... all the blooms in general". Each start ran
    wrap_blooms, which put an ungrouped bloom's things back in a new group named after it ("Video Request 2")."""
    from sprigcast.app.main import load_collection

    col = _collection()
    assert col.wrap_old_blooms()  # an older garden: every bloom wrapped in one sprig, once
    bloom = col.scene("live-h")
    assert len(bloom.items) == 1
    col.ungroup(bloom, 0)
    loose = [it.source for it in bloom.items]
    assert loose == ["game", "cam", "logo"]
    path = tmp_path / "scenes.json"
    col.save(path)
    again = load_collection(path)
    assert [it.source for it in again.scene("live-h").items] == loose
    assert not any(s.name.startswith("Live ") for s in again.scenes)  # no "Live 2" made



def test_a_garden_from_before_this_is_wrapped_once_then_left_alone():
    """Saved before blooms_wrapped existed: wrapped on the first start, as before, and never after."""
    col = _collection()
    assert not col.blooms_wrapped
    assert col.wrap_old_blooms() and col.blooms_wrapped
    col.ungroup(col.scene("live-h"), 0)
    col.scene("solo").items = [SceneItem(source="cam")]
    groups = [s.id for s in col.scenes if s.kind == "part"]
    assert col.wrap_old_blooms() == []
    assert [s.id for s in col.scenes if s.kind == "part"] == groups
