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



def test_linking_keeps_both_placements_filters_and_then_they_go_on_both_canvases():
    """(user 2026-12-30) "If I add a filter on horizontal add it to the vertical counterpart". Linked, the bloom
    placements share filters; the vertical one's own (Mosaic, Freeze with punishments aimed at them) aren't lost."""
    from sprigcast.core.scene import Filter

    col = _garden()
    col.scene("bv").linked_to = "b1"  # Just Chatting switches on both canvases together
    col.source("p1").filters = [Filter(id="f1", kind="color_correction", name="Color")]
    col.source("pv").filters = [Filter(id="f2", kind="pixelate", name="Mosaic", enabled=True)]
    assert col.filter_twins(col.source("p1")) == []  # two separate sprigs: nothing carries over yet
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    h, v = col.source("p1"), col.source("pv")
    assert col.filter_twins(h) == [v]
    assert [(f.kind, f.enabled) for f in h.filters] == [("color_correction", True), ("pixelate", False)]
    assert [(f.kind, f.enabled) for f in v.filters] == [("pixelate", True), ("color_correction", False)]
    assert v.filters[0].id == "f2"  # its own keep their ids: hotkeys and cards still find them
    h.filters = [*h.filters, Filter(id="f9", kind="blur", name="Blur")]  # a new one on horizontal ...
    col.share_filters(h)
    assert "blur" in {f.kind for f in v.filters} and "pixelate" in {f.kind for f in v.filters}  # ... goes on both


def test_after_linking_only_the_changed_filter_carries_over_and_unlinking_keeps_the_placements():
    """Dew, build 13: the first change after linking switched the vertical one's own filters off and the horizontal
    one's on; unlinking gave the blooms a new placement (filters, hotkeys and cards aimed at it gone) and kept the
    "(Vertical)" name."""
    from sprigcast.core.scene import Filter

    col = _garden()
    col.scene("bv").linked_to = "b1"
    col.source("p1").filters = [Filter(id="f1", kind="blur", name="Blur", enabled=True)]
    col.source("pv").filters = [Filter(id="f2", kind="pixelate", name="Mosaic", enabled=True)]
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    h, v = col.source("p1"), col.source("pv")
    h.filters[0].settings = {"size": 9}  # one change on horizontal: only Blur's settings carry
    col.share_filters(h)
    assert {f.kind: (f.enabled, f.settings) for f in v.filters} == {"pixelate": (True, {}), "blur": (False, {"size": 9})}
    v.filters[0].enabled = False  # a punishment ends on the vertical one: only that switch carries
    col.share_filters(v)
    assert {f.kind: f.enabled for f in h.filters} == {"blur": True, "pixelate": False}
    vertical = col.scene("sv")
    assert vertical.name == "Camera (Vertical)" and vertical.own_name == "Camera"
    col.unlink_sprig(vertical)
    assert vertical.name == "Camera" and vertical.own_name is None
    assert col.scene("bv").items[0].source == "pv" and col.part_of(col.source("pv")) is vertical
    assert "f2" in [f.id for f in col.source("pv").filters]  # its own filter, same id


def test_the_control_api_links_unlinks_and_joins():
    from sprigcast.control.native import NativeApi
    from test_control_native import FakeHost, _ok

    col = _garden()
    api = NativeApi(FakeHost(col))
    assert _ok(api, "sprig.link", sprig="sv", horizontal="s1") == {"sprig": "Camera (Vertical)", "to": "Camera"}
    assert col.scene("sv").shape_of == "s1"
    # (Dew, build 13) a linked vertical sprig is found by its id and its name: renaming it renames the sprig
    assert _ok(api, "sprig.rename", sprig="Camera (Vertical)", name="Cam")["sprigId"] == "s1"
    assert _ok(api, "sprig.rename", sprig="sv", name="Camera")["sprig"] == "Camera"
    _ok(api, "sprig.unlink", sprig="sv")
    assert col.scene("sv").shape_of is None and col.scene("sv").name == "Camera"  # its own name back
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


def _nested():
    """Two groups, "Camera" wide and its tall twin, each holding a sprig of its own (a picture) beside the camera."""
    col = _garden()
    canvas = {"s1": col.scene("s1").canvas, "sv": col.scene("sv").canvas}
    for n, (outer, colour) in enumerate((("s1", "#111111"), ("sv", "#222222"))):
        col.sources += [SourceConfig(id=f"in{n}", kind="color", name="Card", settings={"color": colour}),
                        SourceConfig(id=f"np{n}", kind=PART_KIND, name=f"Inner {n}", settings={"scene": f"n{n}"})]
        col.scenes.append(Scene(id=f"n{n}", name=f"Inner {n}", canvas=canvas[outer], kind="part",
                                items=[SceneItem(source=f"in{n}", x=7 + n)]))
        col.scene(outer).items.append(SceneItem(source=f"np{n}", x=60 + n, scale=0.5))
    return col


def test_a_group_with_a_sprig_inside_links_and_keeps_both_layouts():
    """(user 2026-12-29 "Allow it to link")"""
    col = _nested()
    vertical, main = col.scene("sv"), col.scene("s1")
    assert any(p is main for p in col.link_choices(vertical))
    col.link_sprig(vertical, main)
    assert [i.source for i in vertical.items] == ["c1", "np0"] and (vertical.items[1].x, vertical.items[1].scale) == (61, 0.5)
    inner = col.shape_for(col.scene("n0"), vertical.canvas)
    assert inner.id == "n1" and inner.shape_of == "n0" and inner.name == "Inner 0 (Vertical)"
    assert (inner.items[0].source, inner.items[0].x) == ("in0", 8), "its settings are the wide one's, its place its own"
    assert not {"in1", "np1", "cv"} & {s.id for s in col.sources}


def test_unlinking_a_group_with_a_sprig_inside_shares_nothing_any_more():
    col = _nested()
    vertical = col.scene("sv")
    col.link_sprig(vertical, col.scene("s1"))
    col.unlink_sprig(vertical)
    inner = col.part_of(col.source(vertical.items[1].source))
    assert inner is not None and inner.id not in ("n0", "n1") and inner.canvas == vertical.canvas
    thing = col.source(inner.items[0].source)
    assert inner.items[0].x == 8 and thing.id != "in0" and thing.settings["color"] == "#111111"
    thing.settings["color"] = "#abcdef"
    assert col.source("in0").settings["color"] == "#111111"


def test_a_sprig_inside_holding_something_else_cant_link():
    col = _nested()
    col.source("in1").kind = "text"
    assert not any(p.id == "s1" for p in col.link_choices(col.scene("sv")))


def test_what_a_bloom_hides_in_it_stays_hidden_and_its_other_blooms_take_the_name():
    col = _nested()
    vertical = col.scene("sv")
    placed = [c for c in col.sources if c.kind == PART_KIND and c.settings.get("scene") == "sv"]
    placed[0].settings["hide"] = ["np1"]
    placed[0].name = vertical.name
    col.link_sprig(vertical, col.scene("s1"))
    assert placed[0].settings["hide"] == ["np0"] and placed[0].name == "Camera (Vertical)"


def test_linking_points_cards_and_hotkeys_at_what_the_vertical_sprig_holds_now():
    """Gift strip thread, build 14: after linking the vertical Elgato, its punishment cards showed "part-68" with no
    filter, and its Freeze hotkey on part-68/capture-4 went (capture-4 became capture-2)."""
    col = _garden()
    col.sources.append(SourceConfig(id="pun", kind="punishments", name="Punishments", settings={
        "effects": "Freeze | filter | sv | 10 | 100\nOther | filter | sv2 | 5 | 50", "list": [{"target": "sv"}]}))
    col.hotkeys = {"plugin:freeze:item:sv/cv": "Ctrl+Alt+F", "scene:b1": "Ctrl+1"}
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    settings = col.source("pun").settings
    assert settings["effects"] == "Freeze | filter | s1 | 10 | 100\nOther | filter | sv2 | 5 | 50"  # (not sv2)
    assert settings["list"] == [{"target": "s1"}]
    assert col.hotkeys == {"plugin:freeze:item:sv/c1": "Ctrl+Alt+F", "scene:b1": "Ctrl+1"}


def test_keys_on_the_vertical_sprig_itself_work_while_linked_and_come_back_after():
    """Dew, build 15: "T15 V" had Freeze and Flip keys on the sprig itself; while linked they were gone from Hotkeys."""
    col = _garden()
    col.hotkeys = {"plugin:freeze:sprig:sv": "Ctrl+F", "plugin:hang:sprig:sv:sideways": "Ctrl+H",
                   "plugin:hang:sprig:s1:sideways": "Ctrl+J", "plugin:freeze:sprig:sv2": "Ctrl+K"}
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    assert col.hotkeys["plugin:freeze:sprig:s1"] == "Ctrl+F"
    assert col.hotkeys["plugin:hang:sprig:s1:sideways"] == "Ctrl+J"  # the horizontal sprig's own key wins
    assert "plugin:freeze:sprig:s2" not in col.hotkeys and col.hotkeys["plugin:freeze:sprig:sv2"] == "Ctrl+K"
    live = col.live_hotkeys()  # the vertical's own rest while linked: one action per combo is listened for
    assert "plugin:freeze:sprig:sv" not in live and live["plugin:freeze:sprig:s1"] == "Ctrl+F"
    col.unlink_sprig(col.scene("sv"))
    assert col.live_hotkeys() == col.hotkeys
    assert col.hotkeys == {"plugin:freeze:sprig:sv": "Ctrl+F", "plugin:hang:sprig:sv:sideways": "Ctrl+H",
                           "plugin:hang:sprig:s1:sideways": "Ctrl+J", "plugin:freeze:sprig:sv2": "Ctrl+K"}


def test_the_control_api_finds_a_linked_vertical_sprig_by_its_old_id():
    from sprigcast.control.native import NativeApi
    from test_control_native import FakeHost

    col = _garden()
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    api = NativeApi(FakeHost(col))
    assert api._sprig({"sprig": "sv"}).id == "s1"  # a punishment or Sprout saved before linking still plays
    col.scene("sv").own_name = "T15 V"
    assert api._sprig({"sprig": "T15 V"}).id == "s1"  # one that names it in words too (Dew, build 15)


def test_removing_a_sprig_frees_its_hotkeys():
    """Dew, build 15: after part-43 was removed, its Freeze and Flip keys stayed saved in the garden."""
    col = _garden()
    col.hotkeys = {"plugin:freeze:sprig:sv": "F7", "plugin:hang:sprig:sv:sideways": "F8",
                   "plugin:freeze:item:sv/cv": "F9", "plugin:freeze:sprig:sv2": "F10", "scene:bv": "F11"}
    col.remove_sprig(col.scene("sv"))
    assert col.hotkeys == {"plugin:freeze:sprig:sv2": "F10", "scene:bv": "F11"}


def test_the_listener_takes_the_gardens_keys_when_they_change():
    """Dew, build 16: after linking, the key still fired the vertical's resting action until Settings was applied."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    col = _garden()
    col.hotkeys = {"plugin:freeze:sprig:sv": "Ctrl+F"}
    told = []
    window = SimpleNamespace(collection=col, hotkeys=SimpleNamespace(apply=told.append, mode="global"))
    window._apply_hotkeys = lambda: MainWindow._apply_hotkeys(window)
    window.statusBar = lambda: SimpleNamespace(showMessage=lambda *a: None)
    MainWindow._keys_follow(window)
    assert told == [{"plugin:freeze:sprig:sv": "Ctrl+F"}]
    MainWindow._keys_follow(window)
    assert len(told) == 1  # nothing changed: the listener isn't touched
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    MainWindow._keys_follow(window)
    assert told[-1] == {"plugin:freeze:sprig:s1": "Ctrl+F"}
    col.remove_sprig(col.scene("s1"))
    MainWindow._keys_follow(window)
    assert told[-1] == {}


def test_the_log_says_what_happens_to_a_sprigs_keys(caplog):
    """(user 12-31: "make sure the log is updated to track it and similar issues") builds 15 and 16 lost, kept and
    shadowed sprig keys with nothing in the log: linking, unlinking and removing say how many keys moved, and keys
    left on a sprig the garden no longer has are named when the keys are applied."""
    import logging
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    caplog.set_level(logging.INFO)
    col = _garden()
    col.hotkeys = {"plugin:freeze:sprig:sv": "Ctrl+F", "plugin:freeze:item:sv/cv": "F9"}
    col.link_sprig(col.scene("sv"), col.scene("s1"))
    assert "link: sv lends 1 key(s) on itself to s1 while linked" in caplog.text
    col.unlink_sprig(col.scene("sv"))
    assert "unlink: sv takes back 1 key(s) it lent to s1" in caplog.text
    col.remove_sprig(col.scene("sv"))
    assert "remove: 2 hotkey(s) on sv went with it" in caplog.text

    col.hotkeys = {"plugin:freeze:sprig:gone-1": "F7", "plugin:freeze:item:s1/gone-2": "F8", "scene:bv": "F11"}
    assert col.keys_aimed_at_nothing() == ["plugin:freeze:sprig:gone-1", "plugin:freeze:item:s1/gone-2"]
    told = []
    window = SimpleNamespace(collection=col, hotkeys=SimpleNamespace(apply=told.append, mode="global"))
    window.statusBar = lambda: SimpleNamespace(showMessage=lambda *a: None)
    caplog.clear()
    MainWindow._apply_hotkeys(window)
    MainWindow._apply_hotkeys(window)
    assert caplog.text.count("name a sprig or thing the garden no longer has") == 1  # once, not at every apply
    col.hotkeys = {"scene:bv": "F11"}
    window._apply_hotkeys = lambda: MainWindow._apply_hotkeys(window)
    caplog.clear()
    MainWindow._keys_follow(window)
    assert "the listener follows the garden's keys (0 new, 2 gone, 0 changed)" in caplog.text
    assert "no longer has" not in caplog.text


def test_removing_a_sprig_names_only_the_things_that_went():
    """Dew, build 16: sprig.remove answered "sources_removed": ["T Sound"], a bloom's name, and that bloom stayed."""
    col = _garden()
    col.sources.append(SourceConfig(id="px", kind=PART_KIND, name="T Sound", settings={"scene": "s2"}))
    col.scene("sv").items.append(SceneItem(source="px"))  # another sprig placed only inside it
    assert col.remove_sprig(col.scene("sv")) == ["Camera"]  # its camera cv, not the sprig placed in it
