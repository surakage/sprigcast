"""(user 2026-12-19) "the audio file should only show up in the sound area and it should not have two separate
settings, combine both settings ... make sure when you add audio file it does not create a leaf in the leaves area"."""

def test_an_audio_file_is_in_sound_only_with_one_settings_window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QFileDialog

    from sprigcast.app import main_window as mw
    from sprigcast.app.main import load_collection
    from sprigcast.app.sound_pop import SoundPop
    from test_media import _sound

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("OneAudioSettings")
    QSettings().clear()
    monkeypatch.setattr(mw, "ask_name", lambda parent, short, original: short)
    ding = _sound(tmp_path / "ding.wav")
    col = load_collection(tmp_path / "scenes.json")
    w = mw.MainWindow(col, tmp_path / "scenes.json")
    try:
        monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (ding, "")))
        w._add_media(sound=True)
        sound = next(s for s in col.sources if s.kind == "media")
        # No leaf anywhere: it plays with the bloom in view through its Plays In
        assert not any(i.source == sound.id for scene in col.scenes for i in scene.items)
        bloom = col.bloom_key(col.active_scenes[col.canvases[0].id])
        assert sound.settings["plays"] == "bloom" and sound.settings["blooms"] == [bloom]

        seen = []

        def look(pop):
            seen.append(pop)
            assert isinstance(pop, SoundPop) and pop.file_parts is not None
            assert pop.pages.currentIndex() == 0 and pop.wave.path == ding  # its picture, first
            assert pop.more_pages.count() == 3  # More: Playlist, Playback, Sound
            assert pop.where.isHidden()  # its file has a row of its own, not a Source
            pop.page_pick.chip("sound").click()
            assert pop.more_pages.currentIndex() == 2
            pop.file_parts.loop.setChecked(True)  # kept as it's made, no Save
            pop._keep_file()
            assert col.source(sound.id).settings["loop"] is True
            pop.reject()

        monkeypatch.setattr(mw, "modal", look)
        # Its leaf gear (from older gardens) opens the same one window
        w._edit_source_settings(sound)
        assert len(seen) == 1
    finally:
        w.close()
        app.processEvents()
