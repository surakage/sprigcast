"""A sprig's placement (a "scene" source, one per place it's put) goes with its last place, and ones left in a saved
garden with nothing using them are tidied on load (Dew 12-31: item.remove left six, source.remove couldn't see them)."""

import logging

import pytest
from test_control_api import FakeHost, _collection

from sprigcast.control.native import NativeApi
from sprigcast.core.scene import PART_KIND, SceneCollection, SourceConfig


@pytest.fixture
def api():
    return NativeApi(FakeHost(_collection()))


def _placements(col):
    return {s.id for s in col.sources if s.kind == PART_KIND}


def test_item_remove_takes_the_sprigs_placement_with_its_last_place(api, caplog):
    api.run("sprig.addToBlooms", {"sprig": "Frame", "blooms": ["BRB"]})
    made = {i.source for b in ("brb-h", "brb-v") for i in api.col.scene(b).items} & _placements(api.col)
    assert len(made) == 2
    before = _placements(api.col) - made
    caplog.set_level(logging.INFO)
    api.run("item.remove", {"item": "Frame", "bloom": "BRB"})
    assert _placements(api.col) == before  # both shapes' placements went, every other one stayed
    assert "its placement went too" in caplog.text
    assert "placed-sprig entries nothing used were removed" in caplog.text


def test_a_saved_garden_keeps_placements_something_still_names(caplog):
    col = _collection()
    col.sources.append(SourceConfig(id="part-src-174", kind=PART_KIND, name="Roll Call", settings={"scene": "p-frame"}))
    col.sources.append(SourceConfig(id="part-src-175", kind=PART_KIND, name="Fan Crown", settings={"scene": "p-frame"}))
    col.sources.append(SourceConfig(id="part-src-1750", kind="color", name="Named", settings={"of": "part-src-175"}))
    caplog.set_level(logging.INFO, logger="sprigcast.core.scene")
    loaded = SceneCollection.from_json(col.model_dump_json())
    ids = {s.id for s in loaded.sources}
    assert "part-src-174" not in ids  # nothing uses it
    assert "part-src-175" in ids  # another entry names it: kept
    assert _placements(loaded) - {"part-src-175"} == _placements(col) - {"part-src-174", "part-src-175"}
    assert "garden: 1 placed-sprig entries nothing used were removed" in caplog.text
