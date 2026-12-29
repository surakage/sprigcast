"""One sprig in many places (user 2026-12-29): same-named sprigs join, a vertical sprig links to a horizontal one."""

from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _garden():
    def cam(sid, device="cam0", **more):
        return SourceConfig(id=sid, kind="camera", name="Camera", settings={"device": device, **more})

    def place(sid, part):
        return SourceConfig(id=sid, kind=PART_KIND, name="Camera", settings={"scene": part})

    return SceneCollection(
        canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
        sources=[cam("c1"), cam("c2"), cam("c3", device="cam1"), cam("cv"),
                 place("p1", "s1"), place("p2", "s2"), place("p3", "s3"), place("pv", "sv")],
        scenes=[
            Scene(id="s1", name="Camera", canvas="h", kind="part", items=[SceneItem(source="c1")]),
            Scene(id="s2", name="Camera", canvas="h", kind="part", items=[SceneItem(source="c2")]),
            Scene(id="s3", name="camera", canvas="h", kind="part", items=[SceneItem(source="c3")]),
            Scene(id="sv", name="Camera", canvas="v", kind="part", items=[SceneItem(source="cv", x=40, scale=0.5)]),
            Scene(id="b1", name="Just Chatting", canvas="h", kind="show", items=[SceneItem(source="p1", x=10)]),
            Scene(id="b2", name="Gaming", canvas="h", kind="show", items=[SceneItem(source="p2", x=900, scale=0.3)]),
            Scene(id="b3", name="BRB", canvas="h", kind="show", items=[SceneItem(source="p3")]),
            Scene(id="bv", name="Just Chatting", canvas="v", kind="show", items=[SceneItem(source="pv", y=50)]),
        ],
        active_scenes={"h": "b1", "v": "bv"},
    )


def test_same_named_sprigs_that_look_the_same_join_and_keep_each_place():
    col = _garden()
    join, differ = col.same_name_groups()
    assert [[p.id for p in g] for g in join] == [] and [[p.id for p in g] for g in differ] == [["s1", "s2", "s3"]]
    col.scene("s3").name = "Camera 3"  # a different camera: its own sprig
    join, differ = col.same_name_groups()
    assert [[p.id for p in g] for g in join] == [["s1", "s2"]] and differ == []
    assert col.join_same_named() == 1
    assert "s2" not in {s.id for s in col.scenes} and "c2" not in {s.id for s in col.sources}
    gaming = col.scene("b2").items[0]
    assert col.part_of(col.source(gaming.source)).id == "s1" and (gaming.x, gaming.scale) == (900, 0.3)
    col.source("c1").settings["device"] = "cam9"  # what affects one affects all
    assert {col.part_of(col.source(b.items[0].source)).items[0].source for b in (col.scene("b1"), col.scene("b2"))} == {"c1"}
    assert col.join_same_named() == 0


def test_a_thing_placed_differently_inside_stays_apart():
    col = _garden()
    col.scene("s3").name = "Camera 3"
    col.scene("s2").items[0].x = 300
    join, differ = col.same_name_groups()
    assert join == [] and [[p.id for p in g] for g in differ] == [["s1", "s2"]]
    col.join_sprig(col.scene("s2"), col.scene("s1"))  # Make One: the first one's settings win
    assert "s2" not in {s.id for s in col.scenes}


def test_a_vertical_sprig_links_to_a_horizontal_one_and_back():
    col = _garden()
    vertical = col.scene("sv")
    assert [p.id for p in col.link_choices(vertical)][:1] == ["s1"]
    col.link_sprig(vertical, col.scene("s1"))
    assert vertical.shape_of == "s1" and vertical.name == "Camera (Vertical)"
    assert vertical.items[0].source == "c1" and (vertical.items[0].x, vertical.items[0].scale) == (40, 0.5)
    assert "cv" not in {s.id for s in col.sources} and col.linked_sprig(vertical).id == "s1"
    bloom = col.scene("bv").items[0]
    assert col.shape_for(col.part_of(col.source(bloom.source)), "v") is vertical and bloom.y == 50
    assert col.link_choices(col.scene("s2")) == []  # horizontal: nothing to link to
    col.unlink_sprig(vertical)
    assert vertical.shape_of is None and vertical.items[0].source != "c1"
    assert col.source(vertical.items[0].source).settings == col.source("c1").settings
    assert col.part_of(col.source(col.scene("bv").items[0].source)) is vertical



def test_the_control_api_links_unlinks_and_joins():
    from sprigcast.control.native import NativeApi
    from test_control_native import FakeHost, _ok

    col = _garden()
    api = NativeApi(FakeHost(col))
    assert _ok(api, "sprig.link", sprig="sv", horizontal="s1") == {"sprig": "Camera (Vertical)", "to": "Camera"}
    assert col.scene("sv").shape_of == "s1"
    _ok(api, "sprig.unlink", sprig="sv")
    assert col.scene("sv").shape_of is None
    assert _ok(api, "sprig.join", sprig="s2", into="s1")["into"] == "Camera"
    assert "s2" not in {s.id for s in col.scenes}


def test_groups_join_and_link_too():
    """(user 2026-12-29 "can it work for groups?") Same kinds of things in the same order."""
    col = _garden()
    col.scene("s3").name = "Camera 3"
    for sid, part in (("t1", "s1"), ("t2", "s2"), ("tv", "sv")):
        col.sources.append(SourceConfig(id=sid, kind="text", name="Name", settings={"text": "Sura"}))
        col.scene(part).items.append(SceneItem(source=sid, y=500))
    assert col.join_same_named() == 1 and "t2" not in {s.id for s in col.sources}
    vertical = col.scene("sv")
    col.link_sprig(vertical, col.scene("s1"))
    assert [i.source for i in vertical.items] == ["c1", "t1"] and vertical.items[1].y == 500
    col.unlink_sprig(vertical)
    assert len({i.source for i in vertical.items}) == 2 and not {"c1", "t1"} & {i.source for i in vertical.items}
