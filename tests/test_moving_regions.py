"""Next-level engine item 7: the boxes the engine tells the encoder about (native/core/src/compose_math.h
sc::moved_boxes, sent with sc::writer_regions) cover what changed since an output's last frame and nothing that
stood still, and give no hint when a change can't be placed. Built alone with g++ against a small stand-in for the
compositor's renderer."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from test_frame_budget import CORE

DRIVER = r"""
#include "compose_math.h"
#include <cstdio>
#include <map>
#include <unordered_map>
#include <vector>

struct Snap {
    std::vector<sc_scene> scenes;
    std::vector<sc_item> items;
    std::vector<sc_effects> effects;
    std::map<uint64_t, size_t> by_id;
};
struct Piece { int size_w = 0, size_h = 0; };
struct R {
    Snap &snap;
    std::map<uint64_t, std::pair<int, int>> sizes;  // source or sprig -> its picture's size
    const sc_scene *laid_over(const sc_item &, int, int) const { return nullptr; }
    const sc_item &shown_by(const sc_item &it) { return it; }
    bool piece_for(const sc_item &it, Piece &p) {
        auto found = sizes.find(it.part ? it.part : it.source);
        if (found == sizes.end()) return false;
        p.size_w = found->second.first;
        p.size_h = found->second.second;
        return true;
    }
    int first_shown(const sc_item *, int, int, int) { return 0; }
    std::map<uint64_t, std::vector<sc::Cut>> lists;  // a source drawn from a list -> where the list changed
    bool list_moved(uint64_t id, uint64_t, std::vector<sc::Cut> &out) const {
        auto found = lists.find(id);
        if (found == lists.end()) return false;
        out = found->second;
        return true;
    }
};

sc_item item(uint64_t source, uint64_t part, float x, float y, int effects = -1) {
    sc_item it{};
    it.source = source;
    it.part = part;
    it.x = x;
    it.y = y;
    it.scale = 1;
    it.scale_y = -1;
    it.fade = 1;
    it.effects = effects;
    return it;
}

void say(const char *name, bool hint, const std::vector<float> &out) {
    std::printf("%s %d %zu", name, hint ? 1 : 0, out.size() / 4);
    for (float f : out) std::printf(" %.4f", f);
    std::printf("\n");
}

int main() {
    Snap snap;
    // The canvas (scene 1, 1920 x 1080): a camera top left, a sprig holding a clock top middle, a picture bottom right.
    snap.items.push_back(item(10, 0, 0, 0));
    snap.items.push_back(item(100, 100, 640, 0));
    snap.items.push_back(item(11, 0, 1280, 720));
    snap.items.push_back(item(12, 0, 0, 0));  // the sprig's own item
    snap.scenes.push_back(sc_scene{1, 1920, 1080, 0, 3});
    snap.scenes.push_back(sc_scene{100, 640, 360, 3, 1});
    snap.by_id[1] = 0;
    snap.by_id[100] = 1;
    R r{snap, {{10, {640, 360}}, {11, {640, 360}}, {12, {640, 360}}, {100, {640, 360}}}, {}};
    std::unordered_map<uint64_t, uint64_t> changed_at;
    std::vector<float> out;
    auto run = [&](const char *name, uint64_t since) {
        out.clear();
        const bool hint = sc::moved_boxes<Piece>(r, snap.items.data(), 3, 1920, 1080, changed_at, since, out);
        say(name, hint, out);
    };
    changed_at[10] = 5;
    run("camera", 4);    // the camera had a new picture after frame 4
    run("nothing", 5);   // nothing after frame 5
    r.lists[10] = {sc::Cut{64, 180, 128, 216}, sc::Cut{600, 0, 640, 36}};
    run("list", 4);      // drawn from a list: only where that changed
    r.lists[10].clear();
    run("same_list", 4); // the list came again as it was
    r.lists.clear();
    changed_at[12] = 6;
    run("clock", 5);     // the clock inside the sprig, after frame 5
    run("both", 4);
    snap.effects.push_back(sc::default_effects());
    snap.effects[0].scroll[0] = 1.0f;
    snap.items[2].effects = 0;
    run("scroll", 6);    // a scrolling picture moves by itself
    snap.effects[0].scroll[0] = 0.0f;
    snap.effects[0].spin_turns = 1.0f;
    run("spin", 6);      // a spinning one can't be placed: no hint
    snap.effects[0].spin_turns = 0.0f;
    snap.effects[0].shake_seconds = 1.0f;
    run("shake", 6);     // nor a shaking one
    snap.effects[0].shake_seconds = 0.0f;
    snap.effects[0].flash_seconds = 1.0f;
    run("flash", 6);     // a flash changes its own box
    snap.effects[0].flash_seconds = 0.0f;
    snap.items[2].effects = -1;
    r.sizes.erase(10);
    run("unknown", 4);   // a new picture whose size isn't known: no hint
    r.sizes[10] = {640, 360};
    for (int i = 0; i < 40; ++i) {
        snap.items.insert(snap.items.begin(), item(200 + i, 0, static_cast<float>(i * 40), 500));
        r.sizes[200 + i] = {32, 32};
        changed_at[200 + i] = 9;
    }
    snap.scenes[0].item_count = 43;
    snap.scenes[1].first_item = 43;
    out.clear();
    const bool many = sc::moved_boxes<Piece>(r, snap.items.data(), 43, 1920, 1080, changed_at, 8, out);
    say("many", many, out);
    std::printf("on %d\n", sc::moving_regions_on() ? 1 : 0);
    return 0;
}
"""


def _run(tmp_path, off: bool = False) -> dict[str, list[str]]:
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    include = CORE.parent / "include"
    subprocess.run([compiler, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(CORE), "-I", str(include),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    env = dict(os.environ)
    env.pop("SPRIGCAST_NO_MOVING_REGIONS", None)
    if off:
        env["SPRIGCAST_NO_MOVING_REGIONS"] = "1"
    lines = subprocess.run([str(exe)], check=True, capture_output=True, text=True, env=env).stdout.splitlines()
    return {line.split()[0]: line.split()[1:] for line in lines}


def _boxes(row: list[str]) -> list[tuple[float, ...]]:
    numbers = [float(x) for x in row[2:]]
    return [tuple(numbers[i:i + 4]) for i in range(0, len(numbers), 4)]


def test_the_encoder_is_told_only_where_the_canvas_changed(tmp_path):
    got = _run(tmp_path)
    pad_x, pad_y = 16 / 1920, 16 / 1080
    camera = (0.0, 0.0, 640 / 1920 + pad_x, 360 / 1080 + pad_y)
    clock = (640 / 1920 - pad_x, 0.0, 1280 / 1920 + pad_x, 360 / 1080 + pad_y)
    corner = (1280 / 1920 - pad_x, 720 / 1080 - pad_y, 1.0, 1.0)

    def same(a, b):
        return len(a) == len(b) and all(abs(x - y) < 1e-3 for box_a, box_b in zip(a, b) for x, y in zip(box_a, box_b))

    assert got["camera"][:2] == ["1", "1"] and same(_boxes(got["camera"]), [camera])
    assert got["nothing"] == ["1", "0"]  # still: no boxes (the encoder is told nothing moved)
    assert got["list"][:2] == ["1", "2"] and same(_boxes(got["list"]), [
        (64 / 1920 - pad_x, 180 / 1080 - pad_y, 128 / 1920 + pad_x, 216 / 1080 + pad_y),
        (600 / 1920 - pad_x, 0.0, 640 / 1920 + pad_x, 36 / 1080 + pad_y)])
    assert got["same_list"] == ["1", "0"]
    assert got["clock"][:2] == ["1", "1"] and same(_boxes(got["clock"]), [clock])  # found inside its sprig
    assert same(_boxes(got["both"]), [camera, clock])
    assert got["scroll"][:2] == ["1", "1"] and same(_boxes(got["scroll"]), [corner])
    assert got["spin"] == ["0", "0"]      # turning by itself: no hint
    assert got["shake"] == ["0", "0"]
    assert got["flash"][:2] == ["1", "1"] and same(_boxes(got["flash"]), [corner])
    assert got["unknown"] == ["0", "0"]   # size not known: no hint
    assert got["many"][0] == "0"          # more than 32 boxes: no hint (the caller lets go of what was found)
    assert got["on"] == ["1"]


def test_moving_regions_have_an_off_switch(tmp_path):
    assert _run(tmp_path, off=True)["on"] == ["0"]
