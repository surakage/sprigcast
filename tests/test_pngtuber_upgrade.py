"""PNGtuber upgrade (user 2026-11-25): half-open mouth, naps, squash, sway and shake, reactions, outfits and
its own settings card."""

import pytest

from sprigcast import plugin_hooks
from sprigcast.control.native import ApiError, NativeApi
from sprigcast.core import drawn
from sprigcast.core.scene import SceneItem, SourceConfig
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")

from test_control_api import _collection  # noqa: E402
from test_pngtuber import _model, _picture, _ready, tuber  # noqa: E402,F401
from test_store_effects import Host  # noqa: E402


def _listed(source, clock, seconds, step=1 / 60):
    out = []
    drawn.ENGINE = True
    try:
        end = clock.now + seconds
        while clock.now < end:
            clock.now += step
            d = source.video_frame()
            if d is not None:
                out.append(d)
    finally:
        drawn.ENGINE = False
    return out


def _settle(d, seconds=3.0):
    """Let the tiles' pictures arrive (they're made on a worker)."""
    import time

    from PySide6.QtWidgets import QApplication

    from sprigcast.app import pngtuber_dialog

    end = time.monotonic() + seconds
    while pngtuber_dialog._loader().waiting and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def _shown_state(source):
    return source._key_state


def test_a_soft_syllable_shows_the_half_open_mouth(tuber, monkeypatch, tmp_path):  # noqa: F811
    folder = _model(tmp_path / "m", half=((200, 150, 100, 255), (90, 20, 20, 255)))
    source, clock, level = _ready(tuber, monkeypatch, folder, shake=False)
    level["mic"] = 10 ** (-34 / 20)  # just over Talks above (-38)
    _listed(source, clock, 0.2)
    assert _shown_state(source) == "half"
    level["mic"] = 10 ** (-20 / 20)
    _listed(source, clock, 0.2)
    assert _shown_state(source) == "talk"


def test_it_naps_after_a_quiet_spell_and_wakes_when_you_talk(tuber, monkeypatch, tmp_path):  # noqa: F811
    folder = _model(tmp_path / "m", sleep=((90, 90, 200, 255), None))
    source, clock, level = _ready(tuber, monkeypatch, folder, sleep_after=30)
    _listed(source, clock, 5)
    assert _shown_state(source) == "idle"
    clock.now += 30
    _listed(source, clock, 0.1)
    assert _shown_state(source) == "sleep"
    level["mic"] = 0.05
    _listed(source, clock, 0.1)
    assert _shown_state(source) != "sleep"
    never, clock2, _ = _ready(tuber, monkeypatch, folder)  # Naps after: Never (the default)
    clock2.now += 3600
    _listed(never, clock2, 0.1)
    assert _shown_state(never) == "idle"


def test_bounce_styles_and_older_settings(tuber):  # noqa: F811
    assert tuber.bounce_style({}) == "hop" and tuber.bounce_style({"bounce": False}) == "off"
    assert tuber.bounce_style({"bounce": False, "bounce_style": "squash"}) == "squash"
    squashed = [tuber.squash_amount(t / 100, 1.0) for t in range(40)]
    assert max(squashed) == round(1000 * tuber.SQUASH) and min(squashed) < 0
    assert -min(squashed) <= 1000 * tuber.HOP / tuber.H  # never taller than the room above it
    assert tuber.squash_amount(1.0, 1.0) == 0


def test_squash_sway_and_shake_move_the_picture_without_new_art(tuber, monkeypatch, tmp_path):  # noqa: F811
    source, clock, level = _ready(tuber, monkeypatch, _model(tmp_path / "m"), bounce_style="squash", sway=True)
    frames = _listed(source, clock, 2.0)
    assert len(frames) > 10  # the sway moves it
    xs = {round(p.transform[4]) for d in frames for p in d.places}
    assert len(xs) > 3
    level["mic"] = 0.3  # loud: a squash and a shake
    loud = _listed(source, clock, 0.3)
    scales = {round(p.transform[3], 3) for d in loud for p in d.places}
    assert min(scales) < 0.97
    arts = {p.key for d in frames + loud for p in d.places if p.key != "fade"}
    assert len(arts) <= 3  # moved, not drawn again


def test_reactions_hop_sparkle_and_shake(tuber, monkeypatch, tmp_path):  # noqa: F811
    source, clock, _level = _ready(tuber, monkeypatch, _model(tmp_path / "m"), bounce_style="off")
    assert _listed(source, clock, 0.1)
    assert _listed(source, clock, 0.3) == []  # still: nothing sent
    source.react("sparkle")
    sparkly = _listed(source, clock, 0.6)
    assert any(p.key == "sparkle" for d in sparkly for p in d.places)
    _listed(source, clock, 1.0)
    assert _listed(source, clock, 0.3) == []  # over: still again
    source.react("hop")  # a hop even with Bounce off
    hops = _listed(source, clock, 0.2)
    assert {round(p.y) for d in hops for p in d.places if p.key != "sparkle"} != {hops[0].places[0].y}
    source.react("Shake")
    assert _listed(source, clock, 0.3)
    with pytest.raises(ValueError):
        source.react("dance")


def _api(tuber, tmp_path, **settings):  # noqa: F811
    folder = _model(tmp_path / "m")
    cozy = _model(tmp_path / "cozy")
    col = _collection()
    settings = {"folder": str(folder), "outfits": [{"name": "Cozy", "folder": str(cozy)},
                                                   {"name": "Sloth", "folder": ""}], **settings}
    col.sources.append(SourceConfig(id="tuber", kind="pngtuber", name="Avatar", settings=settings))
    col.scene("chat-h").items.append(SceneItem(source="tuber"))
    host = Host(col)
    host.instances["tuber"] = create_source("pngtuber", "tuber", settings)
    return col, host, NativeApi(host), cozy


def test_apps_and_hotkeys_play_reactions_and_put_on_outfits(tuber, tmp_path):  # noqa: F811
    col, host, api, cozy = _api(tuber, tmp_path)
    assert {"pngtuber.react", "pngtuber.outfit", "pngtuber.outfits"} <= set(api.all_actions())
    assert api.run("pngtuber.react", {"reaction": "sparkle"}) == {"reaction": "sparkle"}
    assert host.instances["tuber"]._reaction[0] == "sparkle"
    with pytest.raises(ApiError) as err:
        api.run("pngtuber.react", {"reaction": "dance"})
    assert "hop, sparkle, shake" in err.value.message
    assert api.run("pngtuber.outfits", {}) == {"outfit": "", "outfits": ["Cozy", "Sloth"]}
    out = api.run("pngtuber.outfit", {"outfit": "cozy"})
    assert out["outfit"] == "Cozy" and col.source("tuber").settings["folder"] == str(cozy)
    assert col.source("tuber").settings["outfit"] == "Cozy"
    with pytest.raises(ApiError) as err:
        api.run("pngtuber.outfit", {"outfit": "party"})
    assert "Cozy, Sloth" in err.value.message

    keys = dict(plugin_hooks.hotkey_actions(col))
    assert keys["plugin:pngtuber:react:hop"] == "PNGtuber reaction: hop"
    assert keys["plugin:pngtuber:outfit:Sloth"] == "PNGtuber outfit: Sloth"
    notes = []
    assert plugin_hooks.run_hotkey(api, "plugin:pngtuber:outfit:Sloth", notes.append)
    assert col.source("tuber").settings["folder"] == "" and notes == []
    plugin_hooks.run_hotkey(api, "plugin:pngtuber:react:shake", notes.append)
    assert host.instances["tuber"]._reaction[0] == "shake"

    entries = []
    plugin_hooks.fill_item_menu(api, col.source("tuber"), lambda label, fn: entries.append((label, fn)))
    outfits = [(label, fn) for label, fn in entries if label.startswith("Outfit")]
    assert [label for label, _ in outfits] == ["Outfit: Cozy", "Outfit: Sloth"]
    outfits[0][1]()
    assert col.source("tuber").settings["outfit"] == "Cozy"


def test_picked_pictures_join_the_folder(tuber, tmp_path):  # noqa: F811
    folder = _model(tmp_path / "m")
    sleepy = _picture(tmp_path / "Snooze.png", (10, 10, 200, 255))
    settings = {"folder": str(folder), "sleep_picture": str(sleepy)}
    found = tuber.scan(tuber.model_folder(settings), tuber.picked_pictures(settings))
    assert found["default"]["sleep"] == sleepy and found["default"]["idle"].name == "idle.png"
    assert tuber.outfit_name_for({"folder": str(folder)}) == "m"
    assert tuber.outfit_name_for({"idle_picture": str(sleepy)}) == "Snooze"
    assert tuber.outfit_name_for({}) == "Sloth"


def test_the_settings_card_round_trips_and_saves_outfits(tuber, tmp_path):  # noqa: F811
    from sprigcast.app.pngtuber_dialog import NAPS, PngtuberDialog

    folder = _model(tmp_path / "m")
    reacted = []
    d = PngtuberDialog("PNGtuber", {"folder": str(folder), "bounce": False, "talk_at": -40, "sleep_after": 60},
                       listen_choices=[("auto", "Auto (your mic)"), ("sound:mic", "Mic")], level=lambda: -20.0,
                       react=reacted.append, ask_name=lambda title, label, suggested: suggested + " 2")
    try:
        v = d.values()
        assert v["bounce_style"] == "off" and v["talk_at"] == -40 and v["sleep_after"] == 60
        _settle(d)
        assert d.tiles["idle"].picture is not None and d.tiles["half"].borrowed  # no half picture: talk's, dimmed
        d._pick_style("squash")
        d.strength.setValue(150)
        d.nap.setCurrentIndex(0)
        v = d.values()
        assert v["bounce_style"] == "squash" and v["bounce"] and v["bounce_strength"] == 1.5 and v["sleep_after"] == 0
        assert NAPS[0] == 0
        assert d.values()["hold"] == 0.08 and d.values()["yell_at"] == -12.0  # shown as ms, kept in seconds
        d._save_outfit()
        assert d.outfit == "m 2" and d.values()["outfits"][0]["folder"] == str(folder)
        d.folder.setText("")
        d._wear(d.outfits[0])
        assert d.folder.text() == str(folder)
        d.meter._tick()
        assert d.meter.db == -20.0
    finally:
        d.close()


def test_the_window_opens_the_pngtuber_card(tuber, tmp_path, monkeypatch):  # noqa: F811
    from test_build_easy import _window

    from sprigcast.app.pngtuber_dialog import PngtuberDialog

    _col, w = _window(tmp_path, monkeypatch, "PngtuberCard")
    try:
        w._last_levels = (__import__("time").monotonic(), {"mic": (-18.0, -24.0)})
        d = w._pngtuber_dialog("PNGtuber", {"listen_to": "auto"}, None, primary="Add")
        assert isinstance(d, PngtuberDialog) and list(d.step_cards) == ["Quick Start", "Moves", "Voice", "Motion"]
        assert d.meter.level_now() == -18.0  # Auto follows the mic
        d.close()
    finally:
        w.close()


def test_expressions_made_in_its_settings(tuber, tmp_path, monkeypatch):  # noqa: F811
    from sprigcast.app.pngtuber_dialog import PngtuberDialog

    folder = _model(tmp_path / "m")
    _picture(folder / "sad" / "idle.png", (90, 90, 200, 255))
    happy = _picture(tmp_path / "Pog.png", (250, 230, 50, 255))
    grin = _picture(tmp_path / "Grin.png", (250, 230, 50, 255), mouth=(0, 0, 0, 255))
    new_sad = _picture(tmp_path / "Cry.png", (40, 40, 160, 255))
    names = iter(["Happy"])
    d = PngtuberDialog("PNGtuber", {"folder": str(folder)}, ask_name=lambda *a: next(names))
    try:
        assert list(d.face_chips) == ["default", "sad"]
        d._add_face()
        assert d.editing == "happy" and list(d.face_chips) == ["default", "happy", "sad"]
        assert all(t.picture is None for t in d.tiles.values())  # nothing picked yet
        picks = iter([str(happy), str(grin)])
        monkeypatch.setattr("sprigcast.app.pngtuber_dialog.QFileDialog.getOpenFileName",
                            lambda *a, **k: (next(picks), ""))
        d._pick_picture(d.tiles["idle"])
        d._pick_picture(d.tiles["talk"])
        _settle(d)
        assert d.tiles["idle"].picture is not None and d.tiles["blink"].borrowed
        d._edit("sad")  # swap one picture of a folder expression
        monkeypatch.setattr("sprigcast.app.pngtuber_dialog.QFileDialog.getOpenFileName",
                            lambda *a, **k: (str(new_sad), ""))
        d._pick_picture(d.tiles["idle"])
        v = d.values()
        assert v["expression_pictures"] == {
            "happy": {"idle_picture": str(happy), "talk_picture": str(grin)},
            "sad": {"idle_picture": str(new_sad)}}
        assert v["idle_picture"] == ""
    finally:
        d.close()
    assert tuber.expressions_in(v) == ["default", "happy", "sad"]
    found = tuber.scan(tuber.model_folder(v), tuber.picked_pictures(v), tuber.own_expressions(v))
    assert found["sad"]["idle"] == new_sad and found["happy"]["talk"] == grin
    model = tuber.load_model(tuber.model_folder(v), own=tuber.own_expressions(v))
    assert set(model.expressions) == {"default", "happy", "sad"}
    source = create_source("pngtuber", "t", v)
    source._load(tuber.model_key(v))
    assert source._model is not None and "happy" in source._model.pictures


def test_a_garden_finds_and_packs_expression_pictures(tmp_path):
    from sprigcast.core import gardens

    pic = tmp_path / "Pog.png"
    pic.write_bytes(b"x")
    src = SourceConfig(id="t", kind="pngtuber", name="Avatar",
                       settings={"sleep_picture": str(tmp_path / "zz.png"),
                                 "expression_pictures": {"happy": {"idle_picture": str(pic)}}})
    col = _collection()
    col.sources.append(src)
    wanted = gardens.wanted_files(col)
    assert str(pic) in wanted and str(tmp_path / "zz.png") in wanted
    assert gardens.replace_file(col, str(pic), "/new/Pog.png") == 1
    assert src.settings["expression_pictures"]["happy"]["idle_picture"] == "/new/Pog.png"


def test_guest_tile_adds_a_pngtuber_for_the_guest_link_guest(tuber):  # noqa: F811
    """(user 2026-12-16 "add this to the png tuber plugin") the card offers your guest a PNGtuber of their own."""
    from sprigcast.app.pngtuber_dialog import PngtuberDialog

    calls = []

    def add_guest():
        calls.append(1)
        return True, "Added beside yours."

    guest = tuber.GUEST
    dialog = PngtuberDialog("PNGtuber", {}, listen_choices=[("auto", "Your mic (Auto)"), (guest, "Your guest (Guest Link)")],
                            add_guest=add_guest)
    assert dialog.guest_tile is not None and not dialog.guest_tile.isHidden()
    dialog._add_guest(add_guest)
    assert calls == [1] and dialog.guest_words.text() == "Added beside yours." and dialog.guest_add.isHidden()
    dialog.listen.setCurrentIndex(dialog.listen.findData(guest))  # this one is the guest's: no tile
    assert dialog.guest_tile.isHidden()
    assert PngtuberDialog("PNGtuber", {}).guest_tile is None


def test_discord_call_fold_lists_people_and_keeps_the_pick(tuber, monkeypatch):  # noqa: F811
    """(user 2026-12-16 guest PNGtubers, step 2) paste the Voice Widget once; people in the call show in Listens To."""
    from sprigcast.app.pngtuber_dialog import PngtuberDialog
    from sprigcast.core import discord_voice

    state = {"url": "", "people": [("111", "Jamie", False), ("222", "Rin", True)]}
    monkeypatch.setattr(discord_voice, "widget", lambda: state["url"] or None)
    monkeypatch.setattr(discord_voice, "people", lambda: list(state["people"]))

    def set_discord(url):
        if url and not discord_voice.parse_widget(url):
            return False
        state["url"] = url
        return True

    d = PngtuberDialog("PNGtuber", {"listen_to": "discord:222"}, set_discord=set_discord,
                       listen_choices=[("auto", "Your mic (Auto)"), (tuber.GUEST, "Your guest (Guest Link)")])
    assert d.listen.currentData() == "discord:222"  # kept while Discord is off, never Auto
    d._use_discord(set_discord, "https://example.com/nope")
    assert "isn't a Voice Widget" in d.discord_note.text() and not state["url"]
    d._use_discord(set_discord, "https://streamkit.discord.com/overlay/voice/123456/654321")
    labels = [d.listen.itemText(i) for i in range(d.listen.count())]
    assert "Jamie (Discord)" in labels and "Rin (Discord)" in labels and d.listen.currentData() == "discord:222"
    assert not d.discord_off.isHidden()
    state["people"] = [("111", "Jamie", False)]  # Rin left the call: the pick stays
    d._fill_discord()
    assert d.listen.currentData() == "discord:222" and d.values()["listen_to"] == "discord:222"
    d._use_discord(set_discord, "")
    assert not state["url"] and d.discord_off.isHidden()
    d.done(0)


def test_its_settings_keep_every_value_untouched(tuber):  # noqa: F811
    """(Petal's plugins12) the shared pop-up: opening and saving changes nothing, a nap time of your own included."""
    from sprigcast.app.pngtuber_dialog import PngtuberDialog

    saved = {**tuber.PngtuberSource.defaults, "sleep_after": 90, "hold": 0.12, "bounce_strength": 1.35, "talk_at": -41.0,
             "bounce_style": "squash", "sway": True}
    d = PngtuberDialog("PNGtuber", saved)
    try:
        assert d.values() == saved
        assert set(d.tiles) == {"idle", "talk", "half", "yell", "blink", "sleep"}
        d._pick_style("off")
        assert d.values()["bounce"] is False and d.rows["bounce_strength"].isHidden()
    finally:
        d.close()
