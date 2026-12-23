"""Menus with group headings and a job tile on each row (user 2026-12-23 "categorized with icons", "all right
clicks?")."""

from __future__ import annotations


def test_job_tiles_go_by_an_entrys_first_words_and_never_on_names():
    from sprigcast.app.menu_look import job_tile

    assert job_tile("Rename…") == ("pencil", "teal")
    assert job_tile("Remove") == ("trash", "red")
    assert job_tile("Show Transition") == ("fade", "magenta")
    assert job_tile("Zoom in\tCtrl+=") == ("search", "slate")
    assert job_tile("Gameplay") is None and job_tile("Newcastle") is None


def test_every_job_tile_is_a_pack_icon_on_a_known_colour():
    from sprigcast.app import icon_pack
    from sprigcast.app.menu_look import JOB_TILES

    for words, name, kind in JOB_TILES:
        drawn = icon_pack.APP_NAMES.get(name, name)
        assert drawn in icon_pack.PATHS or name in icon_pack.KIND, words
        assert kind in icon_pack.TILE, words


def test_group_rows_heads_each_group_in_place_of_its_line():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.menu_look import GROUP, V1Menu, group_rows, job_tile

    menu = V1Menu("")
    menu.addAction("Open Sprig")
    menu.addSeparator()
    menu.addAction("Rename…")
    menu.addSeparator()
    menu.addAction("Copy")
    menu.addAction("Gameplay").setCheckable(True)
    group_rows(menu, (("Set Up", ("Rename",)), ("Copy", ("Copy",)), ("Nowhere", ("Nothing",))))
    rows = [("#" if a.property(GROUP) else "") + a.text() for a in menu.actions() if not a.isSeparator()]
    assert rows == ["Open Sprig", "#Set Up", "Rename…", "#Copy", "Copy", "Gameplay"]
    assert not any(a.isSeparator() for a in menu.actions())  # each line gave way to its heading
    menu._ready()
    icons = {a.text(): not a.icon().isNull() for a in menu.actions() if not a.property(GROUP)}
    assert icons == {"Open Sprig": True, "Rename…": True, "Copy": True, "Gameplay": False}
    plain = V1Menu("")
    plain.setProperty("menuPlain", True)
    plain.addAction("Copy")
    plain._ready()
    assert plain.actions()[0].icon().isNull() and job_tile("Copy")
