import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication

from sprigcast.audio.mixer import BLOCK


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_just_me_never_reaches_the_stream():
    from tests.sound import Mixer

    class Src:
        def __init__(self, sid, settings):
            self.id, self.settings, self.gain, self.kind = sid, settings, 1.0, "audio_output"

        def read_block(self, n):
            return np.full((n, 2), 0.25, np.float32)

    mixer = Mixer(lambda levels: None)
    heard = []
    mixer.add_monitor_tap(heard.append)
    mixer.set_sources([Src("a", {"monitor": "only"}), Src("b", {})])
    out = mixer.tick()
    assert np.allclose(out, 0.25) and np.allclose(heard[-1], 0.25)  # stream: b only; speakers: a only


def test_groups_show_only_what_is_playing(app, monkeypatch):
    from sprigcast.app import theme
    from sprigcast.app.sound_card import GROUP_COLOURS, Sound, SoundCard, auto_group

    assert auto_group("Mic", "audio_input") == "Voice"
    assert auto_group("Spotify", "audio_output") == "Music"
    assert auto_group("Alerts (Vertical)", "audio_output") == "SFX"
    assert auto_group("Text to speech", "app_audio") == "TTS" and auto_group("Speaker.bot", "audio_output") == "TTS"
    assert auto_group("Overlay", "browser") == "Web Pages"
    assert auto_group("Desktop audio", "audio_output") == "Game"
    changes = []
    mic_first = []
    card = SoundCard(lambda sid, ch: changes.append((sid, ch)), lambda sid: changes.append((sid, "filters")),
                     mic_first.append)
    card.mic_first.click()
    assert mic_first == [True]
    card.set_mic_first(False)
    assert mic_first == [True] and not card.mic_first.isChecked()
    card.resize(264, 600)
    card.show()
    card.show_sound([Sound("mic", "Mic", group="Voice"), Sound("al", "Alerts", group="SFX"),
                     Sound("tts", "TTS", group="SFX", pinned=True), Sound("sp", "Spotify", group="Music", muted=True)])
    card.edit.click()  # Edit: the list of types and their sounds
    assert set(card.group_meters) == {"Voice", "SFX", "Music"}
    shown = lambda: {sid for sid, row in card.rows.items() if row.isVisibleTo(card)}  # noqa: E731
    sub = lambda g: card.parts[g]["sub"].text()  # noqa: E731
    card.set_levels({"mic": (-60, -60), "al": (-60, -60), "tts": (-60, -60), "sp": (-60, -60)}, now=100.0)
    assert shown() == {"mic", "al", "tts", "sp"}
    assert sub("Voice") == "quiet" and sub("SFX") == "2 quiet" and sub("Music") == "Spotify muted"
    # SFX plays: the group lights up in its colour and names what's playing.
    card.set_levels({"al": (-10, -20), "mic": (-60, -60)}, now=101.0)
    assert sub("SFX") == "Alerts"
    # Version 1: a type's name is always the brightest text ink, playing or quiet (its dot and bar carry the color)
    assert all(theme.TEXT_BRIGHT in card.parts[g]["name"].styleSheet() for g in ("SFX", "Voice"))
    card.set_levels({"al": (-60, -60)}, now=106.0)  # quiet again for longer than LINGER_S
    assert sub("SFX") == "2 quiet"
    # Speech between words: the last slice is quiet, but the loudest moment since the last update counts.
    card.set_levels({"mic": (-14, -58)}, now=107.0)
    assert sub("Voice") == "Mic" and card.meters["mic"].level > 0.7
    card.set_levels({"mic": (-60, -60)}, now=112.0)
    assert card.editing
    card.edit.click()
    assert shown() == set() and card.tiles.isVisibleTo(card)  # back to a tile per sound
    changes.clear()
    # Tune one sound in its own pop-up (Version 1 mockup 41).
    def tune_it(pop):
        tune = pop.tune
        assert card.pop is pop and tune.title.text() == "Mic"
        tune.balance.setValue(-50)
        pop.mono.click()  # the pop-up's switch sends the change through the page's own box
        tune.delay.setValue(120)
        tune.goes["clips"].click()  # keep the mic out of saved clips
        tune.hear["only"].click()
        assert ("mic", {"tracks": ["stream", "recording"]}) in changes
        assert card.sounds["mic"].tracks == ("stream", "recording")
        tune.group.setCurrentText("Other")
        assert ("mic", {"balance": -0.5}) in changes and ("mic", {"mono": True}) in changes
        assert ("mic", {"delay_ms": 120}) in changes and ("mic", {"monitor": "only"}) in changes
        assert ("mic", {"group": "Other"}) in changes
        assert tune.balance_label.text() == "-50"  # (user 2026-12-05) Balance: minus is left
        assert tune.hear["only"].isChecked() and not tune.hear[True].isChecked()
        assert not tune.goes["stream"].isEnabled()  # "just me" goes nowhere else
        pop.mute.click()  # the top's Mute mutes the sound
        assert ("mic", {"muted": True}) in changes
        seen.append(pop)
        return 1

    seen = []
    import sprigcast.app.sound_card as sound_card

    monkeypatch.setattr(sound_card, "modal", tune_it)
    card.rows["mic"].click()  # rows open the pop-up even from a shut group (via Edit, or click())
    assert seen and card.pop is None and card.tuning is None


def test_new_audio_filters_keep_the_block_shape():
    from sprigcast.core.filters import AudioChain, filter_kinds
    from sprigcast.core.scene import Filter

    labels = {k.label for k in filter_kinds("audio")}
    assert {"Equalizer", "Expander", "Upward Compressor", "Noise Suppression", "Invert Polarity",
            "Gain", "Noise Gate", "Compressor", "Limiter"} <= labels
    rng = np.random.default_rng(1)
    x = (rng.standard_normal((BLOCK, 2)) * 0.1).astype(np.float32)
    for kind in ("eq3", "expander", "upward_compressor", "noise_suppression"):
        chain = AudioChain([Filter(id="f", kind=kind, name=kind)])
        for _ in range(4):
            y = chain.process(x)
            assert y.shape == x.shape and y.dtype == np.float32 and np.isfinite(y).all()
    flipped = AudioChain([Filter(id="f", kind="invert_polarity", name="flip")]).process(x)
    assert np.allclose(flipped, -x)
    louder = AudioChain([Filter(id="f", kind="eq3", name="eq", settings={"low_db": 12.0})])
    low = np.repeat(np.sin(np.arange(BLOCK * 8) * 2 * np.pi * 80 / 48000)[:, None] * 0.1, 2, 1).astype(np.float32)
    out = np.concatenate([louder.process(low[i:i + BLOCK]) for i in range(0, len(low), BLOCK)])
    assert np.abs(out[-BLOCK:]).max() > 0.25  # +12 dB on an 80 Hz tone


def test_dragging_a_sound_rows_bar_sets_its_volume(app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from sprigcast.app.sound_card import Sound, SoundCard, VolumeMeter

    changes = []
    card = SoundCard(lambda sid, ch: changes.append((sid, ch)), lambda sid: None)
    card.resize(320, 400)
    card.show()
    card.show_sound([Sound("mic", "Mic", group="Voice")])
    card.set_editing(True)
    card.show_sound([Sound("mic", "Mic", group="Voice")])
    meter = card.meters["mic"]
    assert isinstance(meter, VolumeMeter) and meter.db == 0
    row = card.rows["mic"]
    QTest.mouseClick(meter, Qt.MouseButton.LeftButton, pos=QPoint(6, meter.height() // 2))
    assert changes[-1] == ("mic", {"volume_db": -60.0})
    assert card.rows["mic"].level.value() == -60.0  # (0.8) the level in its number box
    card.show_sound([Sound("mic", "Mic", group="Voice", volume_db=-60.0)])
    assert card.rows["mic"] is row  # a volume change doesn't rebuild the rows (a drag keeps going)
    QTest.mouseDClick(meter, Qt.MouseButton.LeftButton, pos=QPoint(20, meter.height() // 2))
    assert changes[-1] == ("mic", {"volume_db": 0.0})
    card.close()


def test_ducking_filter_follows_another_sound_through_the_mixer():
    import numpy as np

    from tests.sound import Mixer
    from sprigcast.core.filters import AudioChain
    from sprigcast.core.scene import Filter

    class Fake:
        def __init__(self, sid, value):
            self.id, self.value, self.kind, self.gain, self.settings = sid, value, "audio_output", 1.0, {}
            self.audio_chain = None

        def read_block(self, n):
            return np.full((n, 2), self.value, dtype=np.float32)

    music, mic = Fake("music", 0.5), Fake("mic", 0.0)
    music.audio_chain = AudioChain([Filter(id="d", kind="ducking", name="Ducking",
                                           settings={"sound_id": "mic", "amount_db": -20.0, "attack_ms": 10})])
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([music, mic])
    mixer.followed = frozenset({"mic"})
    for _ in range(5):
        out = mixer.tick()
    assert out[-1, 0] == pytest.approx(0.5)  # mic quiet: music as it was
    mic.value = 0.2  # talking
    for _ in range(20):
        out = mixer.tick()
    assert out[-1, 0] == pytest.approx(0.5 * 10 ** (-20 / 20) + 0.2, abs=0.01)
    mic.value = 0.0
    for _ in range(200):
        out = mixer.tick()
    assert out[-1, 0] == pytest.approx(0.5, abs=0.01)  # back up after the hold and fade


def test_low_cut_and_de_esser_keep_the_block_shape():
    import numpy as np

    from sprigcast.core.filters import AudioChain
    from sprigcast.core.scene import Filter

    t = np.arange(4096) / 48000
    rumble = np.repeat(np.sin(2 * np.pi * 30 * t)[:, None], 2, axis=1).astype(np.float32)
    chain = AudioChain([Filter(id="l", kind="low_cut", name="Low Cut", settings={"hz": 150})])
    out = np.concatenate([chain.process(rumble[i:i + 1024]) for i in range(0, 4096, 1024)])
    assert out.shape == rumble.shape and np.abs(out[2048:]).max() < 0.2  # 30 Hz rumble mostly gone
    chain = AudioChain([Filter(id="s", kind="de_esser", name="De-esser")])
    assert chain.process(rumble[:1024]).shape == (1024, 2)


def test_a_new_set_of_sounds_reuses_the_rows(app):
    """PC test, 2026-11-20: after a garden switch, making every group and row again held the window 332 ms
    while live. Rows are now used again, and still act for the sound they show."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from sprigcast.app.sound_card import Sound, SoundCard

    changes = []
    card = SoundCard(lambda sid, ch: changes.append((sid, ch)), lambda sid: None)
    card.resize(320, 600)
    card.show()
    card.set_editing(True)
    card.show_sound([Sound("mic", "Mic", group="Voice"), Sound("game", "Game", group="Game"),
                     Sound("pc", "Desktop", group="Game", muted=True)])
    rows = set(map(id, card.rows.values()))
    card.show_sound([Sound("mic2", "Other mic", group="Voice", volume_db=-6.0),
                     Sound("music", "Music", group="Game", muted=True), Sound("x", "Extra", group="Game")])
    assert set(map(id, card.rows.values())) == rows  # the same widgets, showing the new sounds
    assert card.names["mic2"].text() == "Other mic" and card.rows["mic2"].level.value() == -6.0
    # (Dew's sweep 45) every row says its volume: (0.8) in its number box, muted in words
    assert card.notes["music"].text() == "muted" and card.rows["music"].level.isHidden()
    assert card.rows["x"].level.value() == 0.0 and not card.rows["x"].level.isHidden()
    assert card.parts["Game"]["count"] == 2 and card.parts["Game"]["ids"] == ["music", "x"]
    meter = card.meters["x"]
    QTest.mouseClick(meter, Qt.MouseButton.LeftButton, pos=QPoint(6, meter.height() // 2))
    assert changes[-1] == ("x", {"volume_db": -60.0})
    card.parts["Game"]["mute"].click()  # mutes the group's sounds now, not the old ones
    assert ("x", {"muted": True}) in changes and not any(sid in ("game", "pc") for sid, _ in changes)
    card.show_sound([Sound("solo", "Solo", group="Voice")])  # fewer sounds: the rest wait unseen
    assert list(card.parts) == ["Voice"] and card.rows["solo"].isVisible()
    card.show_sound([])
    assert not card.rows
    card.close()


def test_page_on_desktop_says_so(app):
    from sprigcast.app.sound_card import Sound, SoundCard

    card = SoundCard(lambda *_: None, lambda *_: None, lambda *_: None)
    card.set_editing(True)
    card.show_sound([Sound("a", "Alerts", group="Web Pages"), Sound("b", "Countdown", group="Web Pages"),
                     Sound("c", "Sound Alerts", group="Web Pages", desktop=True)])
    card.set_levels({}, now=100.0)
    assert card.parts["Web Pages"]["sub"].text() == "2 quiet, 1 on desktop"
    assert card.notes["c"].text() == "on desktop"
    card.show_sound([Sound("c", "Sound Alerts", group="Web Pages", desktop=True)])
    card.set_levels({}, now=101.0)
    assert card.parts["Web Pages"]["sub"].text() == "1 on desktop"


def _tiles_card(app, count, playing=()):
    from sprigcast.app import sound_card as sc

    card = sc.SoundCard(lambda *_: None, lambda *_: None)
    card.resize(520, 264)
    card.show()
    card.show_sound([sc.Sound(f"s{i:02}", f"Sound {i:02}", group="Music") for i in range(count)])
    app.processEvents()
    card.set_levels({sid: (-10.0, -10.0) for sid in playing}, now=100.0)
    return card


def test_a_live_cell_sets_volume_and_opens_settings_as_builds_rows(app):
    """(user 12-27 "update the audio to match the style on build") a Live cell is Build's Rows cell: its fader sets
    the volume, its gear opens that sound's settings."""
    from sprigcast.app import sound_card as sc

    changes, opened = [], []
    card = sc.SoundCard(lambda sid, ch: changes.append((sid, ch)), lambda *_: None)
    card.open_tune = opened.append
    card.tiles.on_open = opened.append
    card.resize(520, 264)
    card.show()
    card.show_sound([sc.Sound("mic", "Mic", group="Voice", volume_db=-6.0, kind="audio_input")])
    tile = card.tiles.tiles["mic"]
    assert tile.meter.db == -6.0 and tile.meter.across and tile.meter.slim
    tile.meter.changed.emit(-12.0)
    assert changes == [("mic", {"volume_db": -12.0})] and card.sounds["mic"].volume_db == -12.0 and tile.db == -12.0
    tile.gear.click()
    assert opened == ["mic"]
    card.close()


def test_live_shows_a_tile_per_sound_that_lights_up_and_mutes(app):
    """0.7 Live (user 2026-12-22): Live only shows. A tile per sound, lit while it plays; a click mutes it."""
    from sprigcast.app import sound_card as sc

    changes = []
    card = sc.SoundCard(lambda sid, ch: changes.append((sid, ch)), lambda *_: None)
    card.resize(520, 264)
    card.show()
    card.show_sound([sc.Sound("mic", "Mic", group="Voice"), sc.Sound("song", "Spotify", group="Music", muted=True)])
    assert not card.rows  # Edit's list isn't made until Edit
    tile = card.tiles.tiles["mic"]
    card.set_levels({"mic": (-10.0, -20.0), "song": (-10.0, -20.0)}, now=100.0)
    assert tile.lit and tile.meter.level > 0.8 and not card.tiles.tiles["song"].lit
    card.set_levels({"mic": (-60.0, -60.0)}, now=110.0)
    assert not tile.lit
    tile.click()
    assert changes == [("mic", {"muted": True})] and tile.muted
    card.tiles.tiles["song"].click()
    assert changes[-1] == ("song", {"muted": False})
    card.close()


def test_sound_lines_fill_columns_and_never_overlap(app):
    """(0.8 flat layout, user OK 12-23) a flat line per sound, top to bottom then the next column; every line the same
    height, inside the pane, none on another."""
    from sprigcast.app import sound_tiles as st

    for count in (1, 2, 3, 5, 7, 12, 30):
        card = _tiles_card(app, count)
        tiles = card.tiles
        boxes = [tiles.tiles[sid].geometry() for sid in tiles.shown] + ([tiles.more.geometry()] if not tiles.more.isHidden() else [])
        for i, box in enumerate(boxes):
            assert not any(box.intersects(other) for other in boxes[:i]), count
            last_pill = i == len(boxes) - 1 and not tiles.more.isHidden()  # "+N Quiet" is a pill in its cell
            assert (last_pill or box.height() == tiles._line_h()) and box.right() < tiles.width() \
                and box.bottom() < tiles.height(), count
        cells = [tiles.tiles[sid].geometry() for sid in tiles.shown]
        rows = -(-len(boxes) // tiles.across())
        assert len({b.x() for b in cells}) == -(-len(cells) // rows), count  # a column each, no more
        if -(-len(boxes) // tiles.across()) > 1:
            assert boxes[1].x() == boxes[0].x(), count  # top to bottom first
        waiting = count - len(tiles.shown)
        assert tiles.more.isHidden() == (waiting == 0), count
        assert len(tiles.shown) <= tiles.across() * tiles.rows(), count
        assert tiles.row_h() in (st.ROW_H, st.ROW_H_SMALL)
        card.close()


def test_a_quiet_sound_gives_its_tile_to_one_that_starts_and_no_other_moves(app):
    card = _tiles_card(app, 20, playing=("s00", "s01"))
    tiles = card.tiles
    waiting = 20 - len(tiles.shown)
    assert waiting > 0 and tiles.more.text() == f"+{waiting} Quiet"
    before = list(tiles.shown)
    assert "s19" not in before
    card.set_levels({"s19": (-10.0, -10.0)}, now=101.0)
    assert "s19" in tiles.shown and sum(a != b for a, b in zip(before, tiles.shown)) == 1
    assert {"s00", "s01"} <= set(tiles.shown)
    tiles.more.click()  # every sound, in Edit's list
    assert card.editing and len(card.rows) == 20
    card.close()


def test_a_type_kept_on_live_never_waits_under_quiet(app):
    from PySide6.QtCore import QSettings

    from sprigcast.app import sound_card as sc

    QSettings().remove(sc.MAIN_KEY)
    card = _tiles_card(app, 20)
    card.show_sound([*card.sounds.values(), sc.Sound("z", "Zed", group="SFX")])
    assert "z" not in card.tiles.shown
    card.set_main("SFX", True)
    assert card.tiles.shown[0] == "z"
    card.set_main("SFX", False)
    QSettings().remove(sc.MAIN_KEY)
    card.close()


def test_an_empty_card_says_when_its_sounds_wait_for_a_bloom_on_air(app):
    """Maple, Mac build 13: Mic and Desktop audio sat in sprigs with no bloom on air, and the card said "No mic or
    desktop audio yet" though the garden had both."""
    from sprigcast.app.sound_card import Sound, SoundCard

    card = SoundCard(lambda sid, ch: None, lambda sid: None)
    card.show_sound([], waiting=2)
    assert "once a bloom they're in is on air" in card._empty.label.text() and "2" in card._empty.label.text()
    card.show_sound([])
    assert card._empty.label.text().startswith("No mic or desktop audio yet")
    card.show_sound([Sound("mic", "Mic", group="Voice")], waiting=1)
    assert card._empty.isHidden()


def test_a_wide_card_shows_every_sound_in_more_columns(app):
    """(user 12-27, as Build's Rows) columns of cells at least COLUMN_LEAST wide; a taller pane holds more cells."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_tiles import SoundTiles

    tiles = SoundTiles(lambda *_: None, lambda *_: None, lambda: None)
    sounds = [Sound(f"s{i}", f"Sound {i}", group="Game") for i in range(14)]
    tiles.resize(554, 212)
    tiles.show_sounds(sounds, frozenset(), lambda _g: "#50c878")
    assert tiles.across() == 2 and len(tiles.shown) == 2 * tiles.rows() - 1 and not tiles.more.isHidden()
    tiles.resize(1088, 264)
    tiles._place()
    assert tiles.across() == 4 and len(tiles.shown) == 14 and tiles.more.isHidden()


def test_a_wide_card_keeps_every_line_the_same_width(app):
    """Every column's lines the same width, the hairline between columns, the last column's lines from its top."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_tiles import SoundTiles

    tiles = SoundTiles(lambda *_: None, lambda *_: None, lambda: None)
    sounds = [Sound(f"s{i}", f"Sound {i}", group="Game") for i in range(14)]
    tiles.resize(1500, 220)
    tiles.show_sounds(sounds, frozenset(), lambda _g: "#50c878")
    across = tiles.across()
    assert across >= 3 and len(tiles.shown) == 14
    widths = {tiles.tiles[sid].width() for sid in tiles.shown}
    assert max(widths) - min(widths) <= 1
    rows = -(-14 // across)
    last = tiles.tiles[tiles.shown[(across - 1) * rows]]
    assert last.y() == 0 and len(tiles._columns) == across - 1


def test_typing_a_level_in_a_rows_box_sets_its_volume():
    """(0.8 flat, Petal pc-08) Live's Sound rows: the level is a number box with dB outside; typing sets it."""
    from sprigcast.app.sound_card import Sound, SoundCard

    seen = []
    card = SoundCard(lambda sid, change: seen.append((sid, change)), lambda _sid: None)
    card.resize(320, 400)
    card.show()
    card.set_editing(True)
    card.show_sound([Sound("mic", "Mic", group="Voice", volume_db=-3.0)])
    row = card.rows["mic"]
    assert row.level.value() == -3.0 and row.level.unit.text() == "dB"
    row.level.box.setValue(-7.5)
    assert seen[-1] == ("mic", {"volume_db": -7.5}) and row.meter.db == -7.5


def test_the_pill_says_more_when_a_hidden_sound_is_playing(app):
    """(Petal 12-27, accurate info) "+N Quiet" only when every hidden sound is quiet; "+N More" when one plays."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_tiles import SoundTiles

    tiles = SoundTiles(lambda *_: None, lambda *_: None, lambda: None)
    sounds = [Sound(f"s{i}", f"Sound {i}", group="Game") for i in range(14)]
    tiles.resize(554, 160)
    tiles.show_sounds(sounds, frozenset(f"s{i}" for i in range(14)), lambda _g: "#50c878")
    assert tiles.more.text().endswith("Quiet")
    hidden = next(s.id for s in sounds if s.id not in tiles.tiles)
    tiles.set_lit(frozenset({*tiles.shown, hidden}))
    assert "More" in tiles.more.text()


def test_two_columns_fill_the_cards_height_and_the_pill_has_the_last_cell(app):
    """(Petal 12-29) 446 px is two columns, not one; three rows share the height, "+N" in the grid's last place."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_tiles import SoundTiles

    tiles = SoundTiles(lambda *_: None, lambda *_: None, lambda: None)
    tiles.resize(446, 200)
    tiles.show_sounds([Sound(f"s{i}", f"Sound {i}", group="Game") for i in range(14)], frozenset(), lambda _g: "#50c878")
    assert tiles.across() == 2 and len(tiles.shown) == 5
    assert max(t.geometry().bottom() for t in tiles.tiles.values()) >= 195
    last = tiles.tiles[tiles.shown[-1]].geometry()
    assert tiles.more.y() > last.bottom() and tiles.more.x() > 223 and tiles.more.geometry().bottom() < 200


def test_one_column_scrolls_every_cell_in_its_box(app):
    """(Petal 12-27) a narrow card: every sound a cell, the list scrolling in its own box, not three and a pill."""
    from sprigcast.app import sound_card as sc

    card = sc.SoundCard(lambda *_: None, lambda *_: None)
    card.resize(380, 264)
    card.show()
    card.show_sound([sc.Sound(f"s{i:02}", f"Sound {i:02}", group="Music") for i in range(10)])
    app.processEvents()
    assert card.tiles.across() == 1 and len(card.tiles.shown) == 10 and card.tiles.more.isHidden()
    assert card.tiles.height() > card.tiles_box.viewport().height()
    card.close()


def test_a_click_just_beside_a_sounds_gear_opens_settings_not_mute(app):
    """(Petal, build 16) Live's gear looks 20 px: a click that just missed it landed on the cell and muted the sound
    while live. Just right of it and just above it open its settings now."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_tiles import SoundTiles

    muted, opened = [], []
    tiles = SoundTiles(lambda sid, on: muted.append(sid), lambda *_: None, lambda: None, on_open=opened.append)
    tiles.resize(554, 212)
    tiles.show_sounds([Sound("mic", "Mic", group="Voice")], frozenset(), lambda _g: "#50c878")
    tiles.show()
    app.processEvents()
    tile = tiles.tiles["mic"]
    gear = tile.gear.geometry()
    for spot in (QPoint(min(tile.width() - 1, gear.right() + 4), gear.center().y()),
                 QPoint(gear.center().x(), max(0, gear.top() - 2))):
        assert not gear.contains(spot)
        QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=spot)
    assert opened == ["mic", "mic"] and muted == []
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(30, tile.height() // 2))  # the cell: mutes
    assert muted == ["mic"]


def test_lives_sound_card_scrolls_only_when_its_tiles_cant_fit(app):
    """(Petal, build 16) six sounds at 1920 x 1080: a scroll bar with empty room under the tiles, beside the title."""
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QWidget

    from sprigcast.app.live_stage import FitScroll

    class Tiles(QWidget):
        def sizeHint(self):  # noqa: N802 (a big wish)
            return QSize(400, 600)

        def minimumSizeHint(self):  # noqa: N802 (what it can make do with)
            return QSize(200, 120)

    scroll = FitScroll(Tiles())
    scroll.fills = True
    scroll._fit()
    scroll.resize(400, 300)
    scroll.show()
    scroll._bar()
    assert scroll.verticalScrollBarPolicy() == scroll.verticalScrollBarPolicy().ScrollBarAlwaysOff
    scroll.resize(400, 100)
    scroll._bar()
    assert scroll.verticalScrollBarPolicy() != scroll.verticalScrollBarPolicy().ScrollBarAlwaysOff
    scroll.close()
