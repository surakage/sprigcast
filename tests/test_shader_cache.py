"""Next-level engine item 12: compiled looks kept on disk between runs (native/core/src/shader_cache.h) come back
exactly, only for the text they were made from, never from a cut-short file, and not at all when turned off. Built
alone with g++. Also: sprigcore tells the engine where the folder is."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from test_frame_budget import CORE

DRIVER = r"""
#include "shader_cache.h"
#include <cstdio>
#include <string>
#include <vector>
namespace fs = std::filesystem;
int main(int argc, char **argv) {
    const std::string what = argc > 1 ? argv[1] : "";
    const std::string key = "ps_4_0 L1 47\nfloat4 sc_main() : SV_Target { return 1; }";
    std::vector<uint8_t> code(3000);
    for (size_t i = 0; i < code.size(); ++i) code[i] = static_cast<uint8_t>(i * 7);
    std::vector<uint8_t> back;
    if (what == "save") {
        sc::shader_cache::save(key, code.data(), code.size());
        std::printf("saved\n");
    } else if (what == "load") {
        std::printf("%s\n", sc::shader_cache::load(key, back) ? (back == code ? "same" : "different") : "none");
    } else if (what == "other") {  // another text, put in this one's file (as a hash clash would)
        const fs::path dir = sc::shader_cache::folder();
        fs::rename(sc::shader_cache::file_for(dir, key), sc::shader_cache::file_for(dir, key + " "));
        std::printf("%s\n", sc::shader_cache::load(key + " ", back) ? "used" : "none");
    } else if (what == "cut") {
        const fs::path file = sc::shader_cache::file_for(sc::shader_cache::folder(), key);
        fs::resize_file(file, fs::file_size(file) - 10);
        std::printf("%s\n", sc::shader_cache::load(key, back) ? "used" : "none");
    } else if (what == "many") {
        for (int i = 0; i < 300; ++i) sc::shader_cache::save(key + std::to_string(i), code.data(), code.size());
        size_t files = 0;
        for (const auto &f : fs::directory_iterator(sc::shader_cache::folder())) files += f.path().extension() == ".shader";
        std::printf("%zu\n", files);
    }
    return 0;
}
"""


@pytest.fixture
def driver(tmp_path):
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("no g++")
    (tmp_path / "driver.cpp").write_text(DRIVER)
    exe = tmp_path / "driver"
    subprocess.run([compiler, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(CORE),
                    str(tmp_path / "driver.cpp"), "-o", str(exe)], check=True)
    folder = tmp_path / "Shader cache"

    def run(what: str, **extra: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("SPRIGCAST_")}
        env["SPRIGCAST_SHADER_CACHE"] = str(folder)
        env.update(extra)
        return subprocess.run([str(exe), what], check=True, capture_output=True, text=True, env=env).stdout.strip()

    run.folder = folder
    return run


def test_a_compiled_look_comes_back_exactly_at_the_next_start(driver):
    assert driver("load") == "none"
    assert driver("save") == "saved"
    assert driver("load") == "same"
    assert not list(driver.folder.glob("*.part"))  # written whole, then put in place


def test_a_kept_shader_is_used_only_for_its_own_text_and_only_whole(driver):
    driver("save")
    assert driver("other") == "none"
    driver("save")
    assert driver("cut") == "none"


def test_the_folder_never_grows_past_its_cap(driver):
    assert int(driver("many")) <= 256


def test_the_shader_cache_has_an_off_switch(driver):
    driver("save", SPRIGCAST_NO_SHADER_CACHE="1")
    assert not driver.folder.exists()
    driver("save")
    assert driver("load", SPRIGCAST_NO_SHADER_CACHE="1") == "none"


def test_sprigcore_tells_the_engine_where_to_keep_compiled_looks(monkeypatch):
    from sprigcast import sprigcore

    monkeypatch.delenv("SPRIGCAST_SHADER_CACHE", raising=False)
    monkeypatch.delenv("SPRIGCAST_NO_SHADER_CACHE", raising=False)
    sprigcore._tell_shader_cache()
    assert os.environ["SPRIGCAST_SHADER_CACHE"].endswith("Shader cache")
    monkeypatch.setenv("SPRIGCAST_SHADER_CACHE", "/somewhere/else")
    sprigcore._tell_shader_cache()
    assert os.environ["SPRIGCAST_SHADER_CACHE"] == "/somewhere/else"  # one set by hand wins
    monkeypatch.setenv("SPRIGCAST_NO_SHADER_CACHE", "1")
    assert sprigcore.shader_cache_folder() is None
