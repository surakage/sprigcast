"""Get started: answers -> garden, path, places, canvases and the starter blooms."""

import pytest

from sprigcast.app import getting_started as gs
from sprigcast.core.scene import Canvas, Output, SceneCollection


def _collection():
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60),
                                     Canvas(id="vertical", width=1080, height=1920, fps=60, enabled=False)])


def test_path_names_say_where_the_show_goes():
    assert gs.plan_path_name(gs.Answers(live=False, record=True)) == "Recording"
    assert gs.plan_path_name(gs.Answers(live=True)) == "Live"
    assert gs.plan_path_name(gs.Answers(places=["twitch", "tiktok"])) == "Twitch + TikTok"
    assert gs.plan_path_name(gs.Answers(places=["twitch", "youtube", "kick", "x"])) == "Multistream"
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


def test_places_use_their_service_preset_on_a_canvas_that_is_on():
    c = _collection()
    c.outputs = [Output(id="out-1", type="recording", canvas="horizontal")]
    both = gs.Answers(places=["twitch", "tiktok", "x"], shape="both")
    outs = gs.apply_path(both, c, taken={"out-2"})
    assert [(o.id, o.service, o.canvas) for o in outs] == [
        ("out-3", "twitch", "horizontal"), ("out-4", "tiktok", "vertical"), ("out-5", "x", "horizontal")]
    assert outs[1].size == (720, 1280) and outs[1].fps == 30 and all(o.enabled for o in outs)
    assert outs[0].key_ref == "sprigcast/out-3"
    assert [o.id for o in c.outputs] == ["out-1", "out-3", "out-4", "out-5"]  # the recording output stays
    assert c.recording.canvases == ["horizontal", "vertical"]
    # Landscape only: TikTok goes on the horizontal canvas instead of one that's off
    wide = gs.plan_outputs(gs.Answers(places=["tiktok"], shape="horizontal"), _collection(), set())
    assert wide[0].canvas == "horizontal"
    # Record only: no places
    c2 = _collection()
    assert gs.apply_path(gs.Answers(live=False, record=True, places=["twitch"], shape="vertical"), c2, set()) == []
    assert c2.recording.canvases == ["vertical"]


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
    d = gs.GettingStartedDialog(twitch_account=lambda: "sloth")
    assert not d.go.isEnabled() and not d.places_box.isEnabled()  # places wait, faded, for Go live
    assert d.go.text().endswith("→") and d.go.accessibleName() == "Next"  # read aloud without the arrow
    d.content["music"].click()
    d.shapes["both"].click()
    assert not d.go.isEnabled()
    d.live.click()
    assert d.go.isEnabled() and d.places_box.isEnabled()
    d.places["twitch"].click()
    d.places["kick"].click()
    assert d.places["twitch"].note == "" and d.places["kick"].note == ""  # (user 2026-12-04) picked, no words
    a = d.answers()
    assert (a.content, a.live, a.record, a.shape, a.places) == ("music", True, False, "both", ["twitch", "kick"])
    d.live.click()  # live off: places don't count
    d.record.click()
    assert d.answers().places == [] and d.go.isEnabled()


def test_window_sets_up_garden_path_and_starter(window, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from sprigcast.app.getting_started import GettingStartedDialog

    w = window
    answers = gs.Answers(content="gaming", live=True, record=True, shape="both", places=["twitch", "tiktok"])
    monkeypatch.setattr(GettingStartedDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(GettingStartedDialog, "answers", lambda self: answers)
    monkeypatch.setattr(GettingStartedDialog, "pasted_keys", lambda self: {"tiktok": ("", "rtmp://push.example/live")})
    settings = []
    monkeypatch.setattr(w, "_open_settings", lambda tab="General", output_id=None: settings.append((tab, output_id)))
    assert w.open_getting_started(then_optimize=True) is answers
    shelf = w.gardens.shelf
    assert shelf.garden().name == "Gaming" and shelf.path().name == "Twitch + TikTok"
    assert [g.name for g in shelf.gardens()] == ["Gaming"]  # a fresh install's garden is renamed, not doubled
    assert [(o.service, o.canvas) for o in w.collection.outputs if o.type == "stream"] == [
        ("twitch", "horizontal"), ("tiktok", "vertical")]
    # the server typed on the Stream Keys step is the place's
    assert next(o for o in w.collection.outputs if o.service == "tiktok").server == "rtmp://push.example/live"
    assert all(c.enabled for c in w.collection.canvases)
    shows = {s.name for s in w.collection.scenes if s.kind == "show"}
    assert shows == set(gs.ALL_BLOOMS) | {f"{n} (vertical)" for n in gs.ALL_BLOOMS}  # the example ones replaced
    assert {c.name for c in w.collection.sources if c.kind == "app_audio"} >= {"Games", "Music"}
    # keys still to paste: Settings opens at the first place once Optimize is done (_optimize_then_key)
    assert not settings and w._waiting_place == next(o.id for o in w.collection.outputs if o.type == "stream")

    # Again later (not fresh any more, places set): a new garden and a new path, the old ones kept
    from sprigcast.core.scene import Scene

    w.collection.scenes.append(Scene(id="mine", name="Mine", canvas="horizontal"))
    answers = gs.Answers(content="podcasts", live=False, record=True, shape="vertical")
    assert w.open_getting_started() is answers
    assert [g.name for g in shelf.gardens()] == ["Gaming", "Podcasts"] and shelf.garden().name == "Podcasts"
    assert sorted(p.name for p in shelf.paths()) == ["Recording", "Twitch + TikTok"]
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
    d.record.click()
    d.go.click()
    assert d.pages.currentWidget() is d.gear_page and d.go.text().startswith("Get started") and d.skip.text() == "Back"
    picks = d.gear()
    assert picks.camera is face and picks.capture is card and picks.mic == "default"
    assert not hasattr(d, "sound_pick")  # PC sound isn't asked: it's split by type for everyone
    assert d.mic_pick.findData("Game Capture HD60 X") == -1  # the card's sound isn't offered as a mic
    d.skip.click()  # back, then forward again: devices aren't listed twice
    d.go.click()
    assert calls == [1]
    assert gs.capture_audio(card.name, ["Mic (Wave XLR)", "Game Capture HD60 X"]) == "Game Capture HD60 X"
    assert set(gs.plan_sound()) >= {"games", "music", "voice"}


def test_connect_step_signs_in_only_when_asked():
    pytest.importorskip("PySide6.QtWidgets")
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    opened = []

    def connect_twitch(parent):
        opened.append("twitch")
        return ("Suraruisuh", "live_key")

    def sign_in(key, parent):
        opened.append(key)
        return SimpleNamespace(account="Suraruisuh", key="k", server="")

    d = gs.GettingStartedDialog(twitch_account=lambda: None, connect_twitch=connect_twitch, list_gear=gs.Gear,
                                can_sign_in=lambda k: k == "youtube", sign_in=sign_in)
    d.content["gaming"].click()
    d.shapes["both"].click()
    d.live.click()
    for key in ("twitch", "youtube", "tiktok"):
        d.places[key].click()
    assert opened == []  # picking a place never opens a sign-in
    d.go.click()
    assert d.pages.currentWidget() is d.connect_page and d.step.text() == "2 of 3" and d.go.text().startswith("Skip")
    # every picked place: TikTok has no sign-in, so it gets boxes for its key and its server (new each stream)
    assert list(d.connect_rows) == ["twitch", "youtube", "tiktok"]
    assert d.connect_rows["tiktok"].connect_button.isHidden() and d.connect_rows["tiktok"].server_box is not None
    d.connect_rows["youtube"].connect_button.click()
    d.connect_rows["twitch"].connect_button.click()
    assert opened == ["youtube", "twitch"] and d.go.text().startswith("Next")
    assert d.twitch == ("Suraruisuh", "live_key") and d.fetched["youtube"].account == "Suraruisuh"
    # connected: the red Connect gives way to a green chip with the account, as in Settings
    assert d.connect_rows["twitch"].connect_button.isHidden() and not d.connect_rows["twitch"].chip.isHidden()
    assert "Suraruisuh" in d.connect_rows["twitch"].chip.text()
    d.go.click()
    assert d.pages.currentWidget() is d.gear_page and d.step.text() == "3 of 3"
    d.skip.click()
    assert d.pages.currentWidget() is d.connect_page
    d.skip.click()
    d.skip.click()
    for key in ("twitch", "youtube"):
        d.places[key].click()
    d.go.click()  # only TikTok picked: still its key and server to paste
    assert d.pages.currentWidget() is d.connect_page and list(d.connect_rows) == ["tiktok"]
    assert d.go.text().startswith("Skip")
    d.connect_rows["tiktok"].server_box.setText(" rtmp://push.tiktok.example/live ")
    d.connect_rows["tiktok"].key_box.setText("tt-key")
    assert d.go.text().startswith("Next") and d.connect_rows["tiktok"].state.text() == "Key added"
    assert d.pasted_keys() == {"tiktok": ("tt-key", "rtmp://push.tiktok.example/live")}
    d.skip.click()
    d.live.click()  # record only now: no connect step
    d.record.click()
    d.go.click()
    assert d.pages.currentWidget() is d.gear_page and d.step.text() == "2 of 2"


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

    def get_started(offer_tour=False, then_optimize=False):
        monkeypatch.setattr(modal, "_closing", object())  # the window's close arrived while it was open
        return None

    window = SimpleNamespace(collection=None, open_getting_started=get_started,
                             open_optimizer=lambda **_: opened.append("optimize"),
                             open_starter=lambda: opened.append("starter"), _remind_light=lambda: None)
    monkeypatch.setattr("sprigcast.app.starter.is_fresh", lambda _c: True)
    MainWindow._first_run_steps(window)
    assert opened == [] and not settings.value(optimize.DONE, False, type=bool)


def test_get_started_from_the_menu_goes_on_to_optimize_like_a_first_start(monkeypatch):
    """After "Not now" on the first start, Tools → Get started set things up and never offered Optimize
    (Dew's row 61). It follows now, fitted to the answers; not when Get started was closed."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    opened = []
    answers = SimpleNamespace(live=True, record=False)
    window = SimpleNamespace(open_getting_started=lambda then_optimize=False: answers,
                             open_optimizer=lambda **kw: opened.append(kw))
    window._optimize_then_key = lambda a: MainWindow._optimize_then_key(window, a)
    MainWindow._get_started_from_menu(window)
    assert opened == [{"wants": (True, False)}]
    window.open_getting_started = lambda then_optimize=False: None
    MainWindow._get_started_from_menu(window)
    assert len(opened) == 1


def test_optimize_comes_before_the_stream_key_settings(monkeypatch):
    """Dew row 165 (build 31): after Get started, Settings opened at a place waiting for its key and Optimize
    waited behind it, so a first start sat at 1080p60 "not optimized yet". Optimize goes first now."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    order = []
    window = SimpleNamespace(_waiting_place="out-1", open_optimizer=lambda **kw: order.append("optimize"),
                             _open_settings=lambda tab, output_id: order.append((tab, output_id)))
    MainWindow._optimize_then_key(window, SimpleNamespace(live=True, record=False))
    assert order == ["optimize", ("Stream", "out-1")] and window._waiting_place is None
    MainWindow._optimize_then_key(window, SimpleNamespace(live=True, record=False))
    assert order[2:] == ["optimize"]  # nothing waiting: Settings stays shut


def test_get_started_scrolls_its_steps_on_a_screen_too_short_for_them(monkeypatch):
    """With every row the card is 745 px tall, more than a 768-high screen has free where SprigCast doesn't draw
    itself smaller: the steps scroll there, and Next stays on the card. A roomy screen shows them whole."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import card
    from sprigcast.app import getting_started as gs

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1920, 1400))  # a roomy screen first
    d = gs.GettingStartedDialog(twitch_account=lambda: None)
    d.live.setChecked(True)
    d._changed()
    whole = d.pages.height()
    assert d.pages_scroll.height() == whole
    tall = d.sizeHint().height()
    monkeypatch.setattr(card, "screen_room", lambda _w: QRect(0, 0, 1024, tall - 120))
    d._changed()
    assert d.pages_scroll.height() == whole - 120 and d.pages.height() == whole
    assert d.sizeHint().height() <= tall - 120
    d.close()


def test_a_first_start_is_get_started_then_optimize_and_not_now_ends_it_there(monkeypatch):
    """A new install showed four pop-ups in a row: Get started, Welcome, Starter kit, Pip's tour (user 2026-11-28:
    "Fold them"). Finished, Get started is followed by Optimize alone and the tour is its switch; closed, nothing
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

        def get_started(offer_tour=False, then_optimize=False):
            opened.append(("get started", offer_tour))
            return answers

        w = SimpleNamespace(
            collection=None, open_getting_started=get_started, _remind_light=lambda: None,
            open_optimizer=lambda **how: opened.append(("optimize", how)),
            open_starter=lambda: opened.append("starter"),
            _saved_note=lambda title, **more: opened.append(("note", title, more.get("link"))))
        w._optimize_then_key = lambda a: MainWindow._optimize_then_key(w, a)
        return opened, w

    answers = getting_started.Answers(live=True, record=False, tour=True)
    opened, w = window(answers)
    assert MainWindow._first_run_steps(w) is answers
    assert opened == [("get started", True), ("optimize", {"wants": (True, False)})]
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
    first = gs.GettingStartedDialog(twitch_account=lambda: None, offer_tour=True)
    assert not first.tour.isHidden() and first.answers().tour
    first.tour.setChecked(False)
    assert not first.answers().tour
    later = gs.GettingStartedDialog(twitch_account=lambda: None)  # Tools → Get started
    assert later.tour.isHidden() and not later.answers().tour
    first.close()
    later.close()


def test_get_started_keeps_its_height_whatever_is_picked():
    """The pop-up used to grow and shrink as Go live showed and hid the places."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    d = gs.GettingStartedDialog(twitch_account=lambda: "sloth")
    d.show()
    app.processEvents()
    tall = d.height()
    assert not d.places_box.isHidden() and not d.places_box.isEnabled()
    for step in (d.content["music"], d.shapes["both"], d.live, d.places["twitch"], d.live, d.record):
        step.click()
        app.processEvents()
        assert d.height() == tall
    d.close()
