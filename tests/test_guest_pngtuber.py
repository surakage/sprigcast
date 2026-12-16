"""(user 2026-12-16 "guest link first") A PNGtuber that follows only the guest link guest's voice."""
import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

H = "horizontal"


@pytest.fixture
def pngtuber(tmp_path):
    """The plugin added for the test and taken away after (it isn't running until added)."""
    import sys

    from PySide6.QtWidgets import QApplication

    from sprigcast import plugin_store
    from sprigcast.core.source import known_kinds

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "pngtuber")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    yield sys.modules["sprigcast_plugin_pngtuber"]
    plugin_store.remove(tmp_path / "plugins", "pngtuber")
    assert "pngtuber" not in known_kinds()


def _col():
    col = SceneCollection(canvases=[Canvas(id=H, width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas=H)], active_scenes={H: "b"})
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic"),
                    SourceConfig(id="g1", kind="browser", name="Zoosie",
                                 settings={"url": "https://x/#r.k", "guest": "room1", "audio_to_mixer": True}),
                    SourceConfig(id="page", kind="browser", name="Alerts", settings={"url": "https://y"})]
    return col


def test_the_mic_list_offers_guest_voices_only(pngtuber):
    col = _col()
    choices = dict(pngtuber._listen_choices(col))
    assert choices["guest"] == "Your guest (Guest Link)" and "sound:page" not in choices
    assert pngtuber.check_listen(col, "Zoosie") == "sound:g1"
    assert pngtuber.check_listen(col, "Your guest") == "guest" and pngtuber.sound_for("guest", col) == "g1"
    col.sources = [c for c in col.sources if c.id != "g1"]
    assert pngtuber.sound_for("guest", col) is None  # nobody on the link: it listens to nothing
    col = _col()
    assert pngtuber.check_listen(col, "sound:g1") == "sound:g1"
    assert pngtuber.sound_for("sound:g1", col) == "g1"
    with pytest.raises(ValueError):
        pngtuber.check_listen(col, "Alerts")


def test_add_a_pngtuber_for_the_guest(pngtuber, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.guest import GuestError

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("GuestPngtuberTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = _col()
    guest = next(c for c in col.sources if c.id == "g1")
    w = MainWindow(col, tmp_path / "s.json")
    try:
        if not any(c.id == "g1" for c in col.sources):
            col.sources.append(guest)  # a guest left from before goes at start: this one came in after
        w._guest_session = object()  # the link is in use (else its leaf is tidied away)
        w.selected_scene_id = "b"
        assert w.guest_pngtuber() is None
        leaf = col.source(w.add_guest_pngtuber())
        name = leaf.name
        assert name == "Zoosie PNGtuber", [c.settings.get("listen_to") for c in col.sources]
        assert leaf.settings["listen_to"] == "guest" and leaf.settings["idle_picture"] == ""  # the Sloth
        assert w.guest_pngtuber() == name
        with_pics = col.source(w.add_guest_pngtuber(tmp_path / "idle.png", tmp_path / "talk.png", guest_id="g1"))
        assert with_pics.name == "Zoosie PNGtuber 2" and with_pics.settings["listen_to"] == "sound:g1" and with_pics.settings["talk_picture"].endswith("talk.png")
        sprig = next(s for s in col.parts() if s.name == name)
        assert sprig.folder == col.plugins_folder().id
        assert any(col.part_of(col.source(i.source)) is sprig for i in col.scene("b").items)
        col.sources = [c for c in col.sources if c.id != "g1"]
        w._guest_session = None
        with pytest.raises(GuestError):
            w.add_guest_pngtuber()
        from sprigcast.core import discord_voice

        url = "https://streamkit.discord.com/overlay/voice/123456789012345678/987654321098765432"
        assert not w.set_discord_widget("https://example.com") and discord_voice.widget() is None
        assert w.set_discord_widget(url) and QSettings().value("discord/voice_widget") == url
        assert w.set_discord_widget("") and discord_voice.widget() is None
    finally:
        w.close()


def test_nobody_on_the_link_never_opens_your_mic(pngtuber):
    col = _col()
    col.sources = [c for c in col.sources if c.id != "g1"]
    tuber = pngtuber.PngtuberSource("t", {**pngtuber.PngtuberSource.defaults, "listen_to": "guest"})
    assert tuber.sound_to_follow(col) is None
    assert tuber._level() == 0.0 and tuber._mic is None
