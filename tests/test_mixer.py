

def test_a_plugin_sound_without_a_gain_plays_as_it_comes():
    """V1 build 8: Alerts (and Text to Speech) have no `gain`; the mixer logged an error a minute and played them at
    nothing. They set their own level in read_block, so they play at 1 (0 when muted)."""
    from sprigcast.audio.mixer import source_gain

    class Plugin:
        settings: dict = {}

    class Muted:
        settings = {"muted": True}

    class Leveled:
        settings: dict = {}
        gain = 0.5

    assert source_gain(Plugin()) == 1.0 and source_gain(Muted()) == 0.0 and source_gain(Leveled()) == 0.5
