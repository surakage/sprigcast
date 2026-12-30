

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

    class Faded:  # (Alder 12-29: Text to Speech at -20 dB played at 1.0)
        settings = {"volume_db": -20.0}

    assert abs(source_gain(Faded()) - 0.1) < 1e-9


def test_the_api_lists_a_plugins_own_sound():
    import sprigcast.store.text_to_speech  # noqa: F401 (registers the plugin)
    from sprigcast.control.api import ControlApi
    from sprigcast.core.scene import SourceConfig

    from sprigcast.control.native import NativeApi

    for api in (ControlApi, NativeApi):  # both doors (Alder, build 12: sound.volume said TTS "has no sound")
        has = getattr(api, "_has_sound")
        assert has(SourceConfig(id="t", kind="text_to_speech", name="TTS")), api
        assert not has(SourceConfig(id="i", kind="image", name="Logo")), api
