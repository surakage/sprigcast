"""A sound file that plays on the blooms picked for it (user 2026-12-19: "add an option for auto play on specific
blooms right now i have to manually play my starting soon background music")."""

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.render.engine import Engine


class Sound:
    """A sound file as the engine sees it: follows_air, settings, and what it was told."""

    asleep = False
    follows_air = True

    def __init__(self, settings):
        self.settings = settings
        self.told = []

    def set_hidden(self, hidden):
        self.told.append(hidden)


def _engine(sources):
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=64, height=36), Canvas(id="vertical", width=36, height=64)],
        sources=[SourceConfig(id=i, kind="media", name=i, settings=dict(src.settings)) for i, src in sources.items()],
        scenes=[Scene(id="soon", name="Starting Soon", canvas="horizontal"),
                Scene(id="game", name="Gaming", canvas="horizontal", items=[SceneItem(source="placed")]),
                Scene(id="brb", name="Be Right Back", canvas="horizontal")],
        active_scenes={"horizontal": "game"},
    )
    col.canvases[1].enabled = False
    engine = Engine.__new__(Engine)
    engine._collection, engine._transitions, engine._told_hidden = col, {}, {}
    engine._visible_fresh, engine._visible = True, set()
    engine._sources = sources
    return engine, col


def test_music_in_sound_only_plays_while_a_picked_bloom_is_on_air():
    music = Sound({"blooms": ["soon", "brb"]})  # its Plays In, picked on its strip or in its settings
    lone = Sound({})  # only in Sound, nothing picked: left for Play, as before
    placed = Sound({})
    engine, col = _engine({"music": music, "lone": lone, "placed": placed})
    engine._show_hidden({"placed"})
    assert music.told == [True] and lone.told == [] and placed.told == [False]  # Gaming on air
    col.active_scenes["horizontal"] = "soon"
    engine._show_hidden(set())
    assert music.told == [True, False] and placed.told == [False, True]  # Starting Soon: the music starts
    col.active_scenes["horizontal"] = "brb"
    engine._show_hidden(set())
    assert music.told == [True, False]  # Be Right Back is picked too: it carries on, not told again
    col.active_scenes["horizontal"] = "game"
    engine._show_hidden({"placed"})
    assert music.told == [True, False, True] and lone.told == []


def test_a_placed_sound_with_plays_in_follows_its_picks_only():
    """Placed in Gaming but Plays In Starting Soon: it would only play muted in Gaming, so it waits."""
    music = Sound({"blooms": ["soon"]})
    engine, col = _engine({"placed": music})
    engine._show_hidden({"placed"})
    assert music.told == [True]
    col.active_scenes["horizontal"] = "soon"
    engine._show_hidden(set())
    assert music.told == [True, False]


def test_a_sound_file_leaf_moves_to_sound_only_and_keeps_its_blooms():
    """(user 2026-12-19 via Bramble) sound files live in Sound, not Leaves: one placed in a sprig plays with the
    blooms that sprig is in, picked as its Plays In; one played by hand stays by hand."""
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=64, height=36)],
        sources=[SourceConfig(id="music", kind="media", name="Starting Soon 2", settings={"path": "C:/m/lofi.mp3"}),
                 SourceConfig(id="ding", kind="media", name="Ding", settings={"path": "C:/m/ding.wav", "plays": "hand"}),
                 SourceConfig(id="clip", kind="media", name="Intro", settings={"path": "C:/v/intro.mp4"}),
                 SourceConfig(id="old", kind="media", name="Old", settings={"path": "C:/m/old.ogg",
                                                                            "blooms": ["brb"]})],
        scenes=[Scene(id="soon", name="Starting Soon", canvas="horizontal",
                      items=[SceneItem(source="music"), SceneItem(source="clip"), SceneItem(source="ding")]),
                Scene(id="brb", name="Be Right Back", canvas="horizontal"),
                Scene(id="end", name="Ending", canvas="horizontal",
                      items=[SceneItem(source="old"), SceneItem(source="music", visible=False)])],
        active_scenes={"horizontal": "soon"},
    )
    assert sorted(col.sound_files_off_leaves()) == ["ding", "music", "old"]
    settings = {c.id: c.settings for c in col.sources}
    assert settings["music"]["plays"] == "bloom" and settings["music"]["blooms"] == ["soon"]  # a hidden leaf: not
    assert settings["music"]["only"] == "sound"
    assert settings["ding"]["plays"] == "hand" and "blooms" not in settings["ding"]
    assert settings["old"]["blooms"] == ["brb", "end"]  # its own pick kept
    assert [i.source for s in col.scenes for i in s.items] == ["clip"]  # the video stays a leaf
    assert col.sound_files_off_leaves() == []  # once


def test_a_sound_file_in_a_sprig_gets_the_blooms_that_sprig_is_in():
    from sprigcast.core.scene import PART_KIND

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=64, height=36)],
        sources=[SourceConfig(id="music", kind="media", name="Music", settings={"path": "C:/m/lofi.mp3"}),
                 SourceConfig(id="p-wait", kind=PART_KIND, name="Waiting", settings={"scene": "wait"})],
        scenes=[Scene(id="wait", name="Waiting", canvas="horizontal", kind="part", items=[SceneItem(source="music")]),
                Scene(id="soon", name="Starting Soon", canvas="horizontal", items=[SceneItem(source="p-wait")]),
                Scene(id="brb", name="Be Right Back", canvas="horizontal", items=[SceneItem(source="p-wait")]),
                Scene(id="game", name="Gaming", canvas="horizontal")],
        active_scenes={"horizontal": "soon"},
    )
    assert col.sound_files_off_leaves() == ["music"]
    assert col.source("music").settings["blooms"] == ["soon", "brb"]
    assert col.scene("wait").items == []
