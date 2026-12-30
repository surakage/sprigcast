"""A plugin's ordinary status ("Waiting: walkers come when you go live") is a calm note, not a problem (Dew, V1
build 9). The rules for what counts as trouble are names.PLUGIN_TROUBLE (Root, PR 1305)."""

from sprigcast.app import names


def test_a_plugin_status_is_a_note_not_a_problem(monkeypatch):
    monkeypatch.setattr(names, "from_a_plugin", lambda kind: kind == "chat_walkers")
    status = "Waiting: walkers come when you go live"
    assert names.plugin_note(status, "chat_walkers") == "Waiting: walkers come when you go live."
    assert names.short_status(status, "chat_walkers") == ""
    assert names.plain_problem(status, "chat_walkers") is None
    assert names.status_summary(status, None, "chat_walkers") == ""


def test_real_plugin_trouble_stays_a_problem(monkeypatch):
    monkeypatch.setattr(names, "from_a_plugin", lambda kind: kind == "chat_walkers")
    status = "couldn't reach Twitch"
    assert names.plugin_note(status, "chat_walkers") == ""
    assert names.short_status(status, "chat_walkers") == "problem"
    assert names.plain_problem(status, "chat_walkers") is not None


def test_sprigcast_own_sources_get_no_note():
    assert names.plugin_note("off air", "camera") == ""
    assert names.short_status("off air", "camera") == "problem"


def test_notes_and_trouble_are_said_in_the_chosen_language(monkeypatch):
    """(Poppy, 2026-12-30) The capital and the full stop went on before the look-up, and the thing's name was put in
    the sentence first, so every one of these showed in English."""
    from sprigcast.core import lang

    monkeypatch.setattr(names, "from_a_plugin", lambda kind: kind == "chat_walkers")
    assert names.plugin_note("5 walking", "chat_walkers") == "5 walking."
    assert names.plain_problem("disconnected", "audio_input")[0].startswith("The mic was unplugged.")
    lang.use("es")
    try:
        assert names.plugin_note("nothing owed", "chat_walkers") == "Nada pendiente."
        assert names.plugin_note("5 walking", "chat_walkers") == "5 caminando."
        assert names.plugin_note("2 of 5 places taken", "chat_walkers") == "2 de 5 puestos ocupados."
        assert names.plugin_note("Mossy_Maple holds it", "chat_walkers") == "La tiene Mossy_Maple."
        assert names.plain_problem("disconnected", "audio_input")[0].startswith("El micro se desconectó.")
        assert names.plain_problem("couldn't start captions", "camera")[0].startswith("Algo va mal con esta cámara: ")
    finally:
        lang.use(lang.ENGLISH)
