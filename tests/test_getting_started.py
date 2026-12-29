"""Get started: answers -> garden, path, places, canvases and the starter blooms."""

import pytest

from sprigcast.app import getting_started as gs
from sprigcast.core.scene import Canvas, Output, SceneCollection


def _collection():
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60),
                                     Canvas(id="vertical", width=1080, height=1920, fps=60, enabled=False)])


def test_path_names_say_how_the_show_goes_out():
    assert gs.plan_path_name(gs.Answers(live=False, record=True)) == "Recording"
    assert gs.plan_path_name(gs.Answers(live=True)) == "Live"
    assert gs.free_name("Gaming", ["gaming", "Gaming 2"]) == "Gaming 3"
    assert gs.free_name("Gaming", ["Music"]) == "Gaming"


def test_blooms_fit_the_show():
    blooms, names = gs.plan_blooms(gs.Answers(content="podcasts"))
    assert "Gaming" not in blooms and names == {"Just Chatting": "Podcast"}
    blooms, names = gs.plan_blooms(gs.Answers(content="tutorials"))
    assert "Gaming" in blooms and names == {"Gaming": "Screen", "Just Chatting": "Intro"}
    assert gs.plan_blooms(gs.Answers(content="gaming")) == (list(gs.ALL_BLOOMS), {})
    blooms, names = gs.plan_blooms(gs.Answers(content="music"))
    assert "Gaming" not in blooms and names == {"Just Chatting": "Performance"}


def test_each_show_catches_only_the_sounds_it_uses():
    """(user 2026-12-04) a podcast gets a podcast set-up, music gets music: the choice means something."""
    podcast = set(gs.plan_sound(gs.Answers(content="podcasts")))
    assert "voice" in podcast and "games" not in podcast and "music" not in podcast
    music = set(gs.plan_sound(gs.Answers(content="music")))
    assert "music" in music and "games" not in music and "voice" not in music
    assert "games" in set(gs.plan_sound(gs.Answers(content="esports")))
    assert set(gs.plan_sound(gs.Answers(content="other"))) == set(gs.plan_sound())
    assert "Podcast" in gs.plan_summary("podcasts") and "Voice chat" in gs.plan_summary("podcasts")


def test_the_path_starts_without_places_and_records_the_shape_picked():
    """Stream Setup adds the places (2026-12-29)."""
    c = _collection()
    c.outputs = [Output(id="out-1", type="recording", canvas="horizontal"),
                 Output(id="out-2", type="stream", service="twitch", canvas="horizontal")]
    gs.apply_path(gs.Answers(live=True, record=True, shape="both"), c)
    assert [o.id for o in c.outputs] == ["out-1"]  # the recording output stays
    assert c.recording.canvases == ["horizontal", "vertical"] and c.recording.record_when_live
    gs.apply_path(gs.Answers(live=False, record=True, shape="vertical"), c)
    assert c.recording.canvases == ["vertical"] and not c.recording.record_when_live


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("GetStartedTest")
    QSettings().clear()
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    yield w
    w.close()
    QSettings().clear()


def test_dialog_needs_a_show_a_shape_and_live_or_record():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    d = gs.GettingStartedDialog()
    assert not d.go.isEnabled() and d.go.text() == "Next" and d.go.accessibleName() == "Next"
    assert d.mode_pick.value() is None and d.shape_pick.value() is None  # nothing picked for you
    d.content["music"].click()
    d.shapes["both"].click()
    assert not d.go.isEnabled()
    d.modes["live"].click()
    assert d.go.isEnabled()
    a = d.answers()
    assert (a.content, a.live, a.record, a.shape) == ("music", True, False, "both")
    d.modes["record"].click()
    a = d.answers()
    assert (a.live, a.record) == (False, True) and d.go.isEnabled()
    d.modes["both"].click()
    a = d.answers()
    assert (a.live, a.record) == (True, True)
    assert list(d.step_chips) == ["show", "gear"]  # where to go live is Stream Setup's


def test_you_get_pictures_every_bloom_and_closes_the_last_row():
    """You Get shows a picture per bloom (3 across), "Add More Later" closes a short last row, and the colour key
    names only what's drawn (petal/pc-07 README §1)."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    d = gs.GettingStartedDialog()
    d.content["podcasts"].click()
    d.modes["record"].click()
    d.shapes["horizontal"].click()
    tiles = [d.bloom_tiles.itemAt(i).widget() for i in range(d.bloom_tiles.count())]
    assert [t.shown for t in tiles] == ["Podcast", "Outro", "Add More Later"]
    assert "Alerts" not in d.colour_key.text() and "Camera" in d.colour_key.text()
    d.content["gaming"].click()
    d.modes["live"].click()
    tiles = [d.bloom_tiles.itemAt(i).widget() for i in range(d.bloom_tiles.count())]
    assert len(tiles) == 6 and tiles[-1].shown == "Add More Later" and "Game" in d.colour_key.text()
    assert d.you_get_title.text() == "You Get"
    d.close()


def test_window_sets_up_garden_path_and_starter(window, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from sprigcast.app.getting_started import GettingStartedDialog

    w = window
    answers = gs.Answers(content="gaming", live=True, record=True, shape="both")
    monkeypatch.setattr(GettingStartedDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(GettingStartedDialog, "answers", lambda self: answers)
    assert w.open_getting_started() is answers
    shelf = w.gardens.shelf
    assert shelf.garden().name == "Gaming" and shelf.path().name == "Live"
    assert [g.name for g in shelf.gardens()] == ["Gaming"]  # a fresh install's garden is renamed, not doubled
    assert not [o for o in w.collection.outputs if o.type == "stream"]  # Stream Setup, which opens next, adds them
    assert all(c.enabled for c in w.collection.canvases)
    shows = {s.name for s in w.collection.scenes if s.kind == "show"}
    assert shows == set(gs.ALL_BLOOMS) | {f"{n} (vertical)" for n in gs.ALL_BLOOMS}  # the example ones replaced
    assert {c.name for c in w.collection.sources if c.kind == "app_audio"} >= {"Games", "Music"}
    # Again later (not fresh any more, places set): a new garden and a new path, the old ones kept
    from sprigcast.core.scene import Scene

    w.collection.scenes.append(Scene(id="mine", name="Mine", canvas="horizontal"))
    answers = gs.Answers(content="podcasts", live=False, record=True, shape="vertical")
    assert w.open_getting_started() is answers
    assert [g.name for g in shelf.gardens()] == ["Gaming", "Podcasts"] and shelf.garden().name == "Podcasts"
    assert sorted(p.name for p in shelf.paths()) == ["Live", "Recording"]
    assert not any(o.type == "stream" for o in w.collection.outputs)
    assert [c.id for c in w.collection.canvases if c.enabled] == ["vertical"]
    shows = {s.name for s in w.collection.scenes if s.kind == "show"}
    # recording only: no Starting Soon or Be Right Back, and the Ending screen is the Outro
    assert {"Podcast", "Podcast (vertical)", "Outro (vertical)"} <= shows and "Gaming" not in shows


def test_gear_step_lists_devices_once_and_finds_the_capture_card():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.sources.camera import CameraDevice

    QApplication.instance() or QApplication([])
    calls = []
    face, card = CameraDevice(0, "Elgato Facecam MK.2", "p0"), CameraDevice(1, "Game Capture HD60 X", "p1")

    def gear():
        calls.append(1)
        return gs.Gear(cameras=[face, card], mics=["Mic (Wave XLR)", "Game Capture HD60 X"],
                       speakers=["Game (Elgato Virtual Audio)", "Music (Elgato Virtual Audio)",
                                 "Voice Chat (Elgato Virtual Audio)", "Speakers (Realtek)"])

    d = gs.GettingStartedDialog(list_gear=gear)
    d.content["gaming"].click()
    d.shapes["horizontal"].click()
    d.modes["record"].click()
    d.go.click()
    assert d.pages.currentWidget() is d.gear_page and d.go.text() == "Get Started" and d.skip.text() == "Back"
    assert d.you_get_title.text() == "Your Setup" and d.step_chips["gear"].state == "now"
    picks = d.gear()
    assert picks.camera is face and picks.capture is card and picks.mic == "default"
    assert not hasattr(d, "sound_pick")  # PC sound isn't asked: it's split by type for everyone
    assert d.mic_pick.findData("Game Capture HD60 X") == -1  # the card's sound isn't offered as a mic
    d.skip.click()  # back, then forward again: devices aren't listed twice
    d.go.click()
    assert calls == [1]
    assert gs.capture_audio(card.name, ["Mic (Wave XLR)", "Game Capture HD60 X"]) == "Game Capture HD60 X"
    assert set(gs.plan_sound()) >= {"games", "music", "voice"}


def test_a_capture_card_fills_the_gaming_bloom():
    from sprigcast.app.starter import StarterChoice, build_starter

    c = _collection()
    build_starter(c, StarterChoice(capture={"name": "HD60 X", "width": 1920, "height": 1080}, monitor=(1, 2560, 1440),
                                   capture_audio="Game Capture HD60 X", blooms=["Gaming"], vertical=False,
                                   names={"Gaming": "Console"}))
    assert [s.name for s in c.scenes if s.kind == "show"] == ["Console"]
    kinds = {x.kind for x in c.sources}
    assert "display_capture" not in kinds  # the card, not the screen
    assert any(x.name == "Capture card" for x in c.sources)
    assert any(x.kind == "audio_input" and x.settings["device"] == "Game Capture HD60 X" for x in c.sources)


def test_nothing_more_opens_once_the_window_is_closing(monkeypatch):
    """SprigCast closed with Get started open: Optimize and the Starter kit then opened during the close, which
    took its whole 20 s (sim PC, 2026-11-28). Optimize is left to be offered at the next start."""
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings

    from sprigcast.app import getting_started, modal, optimize
    from sprigcast.app.main_window import MainWindow

    settings = QSettings()
    settings.remove(getting_started.DONE)
    settings.remove(optimize.DONE)
    opened = []

    def get_started(offer_tour=False):
        monkeypatch.setattr(modal, "_closing", object())  # the window's close arrived while it was open
        return None

    window = SimpleNamespace(collection=None, open_getting_started=get_started,
                             open_optimizer=lambda **_: opened.append("optimize"),
                             open_starter=lambda: opened.append("starter"), _remind_light=lambda: None)
    monkeypatch.setattr("sprigcast.app.starter.is_fresh", lambda _c: True)
    MainWindow._first_run_steps(window)
    assert opened == [] and not settings.value(optimize.DONE, False, type=bool)


def test_get_started_goes_on_to_stream_setup_or_optimize():
    """Going live: Stream Setup, which also picks the picture. Only recording: Optimize. Closed: neither."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    opened = []
    window = SimpleNamespace(open_getting_started=lambda: gs.Answers(live=True, record=False),
                             open_optimizer=lambda **kw: opened.append(("optimize", kw)),
                             open_stream_setup=lambda **kw: opened.append(("setup", kw)))
    window._after_get_started = lambda a: MainWindow._after_get_started(window, a)
    MainWindow._get_started_from_menu(window)
    assert opened == [("setup", {"first": True, "record": False})]
    window.open_getting_started = lambda: gs.Answers(live=False, record=True)
    MainWindow._get_started_from_menu(window)
    assert opened[1:] == [("optimize", {"wants": (False, True)})]
    window.open_getting_started = lambda: None
    MainWindow._get_started_from_menu(window)
    assert len(opened) == 2


def test_get_started_fits_the_screen_and_scrolls_its_steps_there(monkeypatch):
    """One size for every step: as big as it needs up to SIZE, never bigger than the screen; on a short screen
    the steps scroll and Next stays on the card."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import card
    from sprigcast.app import getting_started as gs

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1920, 1400))  # a roomy screen first
    d = gs.GettingStartedDialog()
    assert d.width() == gs.GettingStartedDialog.SIZE[0] and d.height() <= gs.GettingStartedDialog.SIZE[1]
    d.close()
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1024, 600))
    d = gs.GettingStartedDialog()
    assert d.width() <= 1024 and d.height() <= 600 and not d.go.isHidden()
    d.close()


def test_a_first_start_is_get_started_then_stream_setup_and_not_now_ends_it_there(monkeypatch):
    """A new install showed four pop-ups in a row: Get started, Welcome, Starter kit, Pip's tour (user 2026-11-28:
    "Fold them"). Finished, Get started is followed by Stream Setup alone and the tour is its switch; closed, nothing
    else opens and a quiet note says where it lives."""
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings

    from sprigcast.app import getting_started, optimize, tour
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr("sprigcast.app.starter.is_fresh", lambda _c: True)
    settings = QSettings()

    def window(answers):
        for key in (getting_started.DONE, optimize.DONE, tour.OFFERED):
            settings.remove(key)
        opened = []

        def get_started(offer_tour=False):
            opened.append(("get started", offer_tour))
            return answers

        w = SimpleNamespace(
            collection=None, open_getting_started=get_started, _remind_light=lambda: None,
            open_optimizer=lambda **how: opened.append(("optimize", how)),
            open_stream_setup=lambda **how: opened.append(("setup", how)),
            open_starter=lambda: opened.append("starter"),
            _saved_note=lambda title, **more: opened.append(("note", title, more.get("link"))))
        w._after_get_started = lambda a: MainWindow._after_get_started(w, a)
        return opened, w

    answers = getting_started.Answers(live=True, record=False, tour=True)
    opened, w = window(answers)
    assert MainWindow._first_run_steps(w) is answers
    assert opened == [("get started", True), ("setup", {"first": True, "record": False})]
    assert settings.value(tour.OFFERED, False, type=bool)  # never asked in a pop-up of its own

    opened, w = window(None)  # "Not now"
    assert MainWindow._first_run_steps(w) is None
    assert opened == [("get started", True), ("note", "Set up whenever you like", "Get started")]
    assert settings.value(optimize.DONE, False, type=bool)  # not opened at the next start either
    opened.clear()
    assert MainWindow._first_run_steps(w) is None and opened == []  # a later start: nothing


def test_get_started_shows_the_tour_switch_only_on_a_first_start():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import getting_started as gs

    _app = QApplication.instance() or QApplication([])
    first = gs.GettingStartedDialog(offer_tour=True)
    assert not first.tour.isHidden() and first.answers().tour
    first.tour.setChecked(False)
    assert not first.answers().tour
    later = gs.GettingStartedDialog()  # Tools → Get started
    assert later.tour.isHidden() and not later.answers().tour
    first.close()
    later.close()


def test_get_started_keeps_its_height_whatever_is_picked():
    """The pop-up used to grow and shrink as Go live showed and hid the places: now every step is one size."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    d = gs.GettingStartedDialog()
    d.show()
    app.processEvents()
    tall, wide = d.height(), d.width()
    for step in (d.content["music"], d.shapes["both"], d.modes["live"], d.go, d.skip, d.modes["record"]):
        step.click()
        app.processEvents()
        assert (d.height(), d.width()) == (tall, wide)
    d.close()
