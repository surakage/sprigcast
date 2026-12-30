import time

import numpy as np
import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig, Stinger, Transition
from sprigcast.render.compositor import cover_rect, shape_reach
from sprigcast.render.engine import Engine, stinger_path
from sprigcast.render.stinger import StingerPlayer, fit_size


def collection(active: str, transition: Transition | None = None, vertical: bool = False) -> SceneCollection:
    canvases = [Canvas(id="h", width=64, height=36)]
    scenes = [Scene(id="a", name="A", canvas="h", items=[SceneItem(source="red")]),
              Scene(id="b", name="B", canvas="h", items=[SceneItem(source="green")])]
    active_scenes = {"h": active}
    if vertical:
        canvases.append(Canvas(id="v", width=36, height=64))
        scenes += [Scene(id="va", name="VA", canvas="v", items=[SceneItem(source="red")]),
                   Scene(id="vb", name="VB", canvas="v", items=[SceneItem(source="green")])]
        active_scenes["v"] = "v" + active
    sources = [SourceConfig(id=c, kind="color", name=c) for c in ("red", "green")]
    return SceneCollection(canvases=canvases, sources=sources, scenes=scenes, active_scenes=active_scenes,
                           transition=transition or Transition())


def test_switching_scene_starts_a_fade_from_the_old_scene():
    engine = Engine(collection("a"))
    engine._start_transitions(collection("a"), collection("b"))
    running = engine._transitions["h"]
    assert running.outgoing.id == "a" and running.duration == 0.3 and running.settings.kind == "fade"


def test_other_edits_and_cuts_do_not_transition():
    engine = Engine(collection("a"))
    engine._start_transitions(collection("a"), collection("a"))
    assert engine._transitions == {}
    engine._start_transitions(collection("a"), collection("b", Transition(kind="cut")))
    assert engine._transitions == {}


@pytest.mark.parametrize("kind", ["move", "slide", "swipe", "wipe", "leaf", "bloom"])
def test_every_kind_runs_for_its_duration(kind):
    engine = Engine(collection("a"))
    engine._start_transitions(collection("a"), collection("b", Transition(kind=kind, duration_ms=500)))
    assert engine._transitions["h"].settings.kind == kind and engine._transitions["h"].duration == 0.5


def test_old_transition_files_still_load():
    assert Transition.model_validate({"kind": "fade", "duration_ms": 300}).stinger.path == ""


def test_stinger_without_a_clip_falls_back_to_a_fade():
    engine = Engine(collection("a"))
    engine._start_transitions(collection("a"), collection("b", Transition(kind="stinger")))
    assert engine._transitions["h"].settings.kind == "fade"


def test_vertical_canvas_uses_its_own_clip_when_set():
    t = Transition(kind="stinger", stinger=Stinger(path="wide.webm", vertical_path="tall.webm"))
    assert stinger_path(t, Canvas(id="h", width=1920, height=1080)) == "wide.webm"
    assert stinger_path(t, Canvas(id="v", width=1080, height=1920)) == "tall.webm"
    t.stinger.vertical_path = ""
    assert stinger_path(t, Canvas(id="v", width=1080, height=1920)) == "wide.webm"


def test_cover_rect_fills_the_canvas():
    assert cover_rect((1920, 1080), (1920, 1080)) == (0.0, 0.0, 1.0, 1.0)
    x, y, w, h = cover_rect((1920, 1080), (1080, 1920))  # a wide clip on a tall canvas: crop the sides
    assert y == 0.0 and h == 1.0 and w == pytest.approx((1080 / 1920) / (1920 / 1080)) and x == pytest.approx((1 - w) / 2)


def test_fit_size_only_shrinks():
    assert fit_size((1920, 1080), (3840, 3840)) == (1920, 1080)
    assert fit_size((3840, 2160), (1920, 1920)) == (1920, 1080)


def test_leaf_and_bloom_reach_every_corner():
    for kind in ("leaf", "bloom"):
        for size in ((1920, 1080), (1080, 1920)):
            assert shape_reach(kind, size, 0.0) > 0.5


# Stinger clips --------------------------------------------------------------------------------------


def make_clip(path, frames=15, fps=30, size=(64, 36), alpha=128):
    av = pytest.importorskip("av")
    if "libvpx-vp9" not in av.codecs_available or "libopus" not in av.codecs_available:
        pytest.skip("no VP9/Opus encoder")
    out = av.open(str(path), "w")
    video = out.add_stream("libvpx-vp9", rate=fps)
    video.width, video.height, video.pix_fmt = size[0], size[1], "yuva420p"
    video.options = {"auto-alt-ref": "0", "deadline": "realtime", "cpu-used": "8"}
    audio = out.add_stream("libopus", rate=48000)
    audio.layout = "stereo"
    for i in range(frames):
        picture = np.zeros((size[1], size[0], 4), np.uint8)
        picture[...] = (0, 0, 255, alpha)
        frame = av.VideoFrame.from_ndarray(picture, format="rgba").reformat(format="yuva420p")
        frame.pts = i
        for packet in video.encode(frame):
            out.mux(packet)
    for packet in video.encode():
        out.mux(packet)
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(int(48000 * frames / fps)) / 48000)).astype(np.float32)
    data = np.stack([tone, tone], 1).reshape(1, -1)
    for start in range(0, data.shape[1] // 2 - 960, 960):
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(data[:, start * 2:(start + 960) * 2]),
                                           format="flt", layout="stereo")
        frame.sample_rate, frame.pts = 48000, start
        for packet in audio.encode(frame):
            out.mux(packet)
    for packet in audio.encode():
        out.mux(packet)
    out.close()
    return str(path)


def test_player_keeps_see_through_parts_and_sound(tmp_path):
    player = StingerPlayer(make_clip(tmp_path / "s.webm"))
    player.start()
    try:
        assert player.ready.wait(5) and player.error is None
        assert player.duration == pytest.approx(0.5, abs=0.05)
        frame = player.frame_at(0.0)
        assert frame.shape == (36, 64, 4) and 110 < frame[0, 0, 3] < 150 and frame[0, 0, 2] > 240
        assert player.frame_at(0.0) is None  # nothing new
        time.sleep(0.2)  # let it decode ahead
        assert player.frame_at(0.2) is not None
        deadline = time.time() + 2
        while time.time() < deadline and np.abs(player.read_block(1024)).max() < 0.1:
            time.sleep(0.02)
        assert np.abs(player.read_block(1024)).max() > 0.1  # the clip's sound
    finally:
        player.close()
    assert not player._thread.is_alive()


def test_player_reports_a_bad_file(tmp_path):
    bad = tmp_path / "nope.webm"
    bad.write_bytes(b"not a video")
    player = StingerPlayer(str(bad))
    player.start()
    assert player.ready.wait(5) and player.error


@pytest.fixture(scope="module")
def compositor():
    pytest.importorskip("moderngl")
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


def pixel(comp, canvas_id, w, h, x, y):
    return tuple(np.frombuffer(comp.read(canvas_id), dtype=np.uint8).reshape(h, w, 4)[y, x])


def _upload_colours(comp, size):
    comp.upload("red", np.full((size[1], size[0], 4), (255, 0, 0, 255), np.uint8))
    comp.upload("green", np.full((size[1], size[0], 4), (0, 255, 0, 255), np.uint8))


@pytest.mark.parametrize("kind", ["fade", "slide", "swipe", "wipe", "leaf", "bloom"])
def test_kinds_go_from_old_to_new_on_both_shapes(compositor, kind):
    for canvas in (Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)):
        size = (canvas.width, canvas.height)
        _upload_colours(compositor, size)
        old = Scene(id="a", name="A", canvas=canvas.id, items=[SceneItem(source="red")])
        new = Scene(id="b", name="B", canvas=canvas.id, items=[SceneItem(source="green")])
        sizes = {"red": size, "green": size}
        greens = []
        for progress in (0.0, 0.5, 0.999):
            compositor.render(canvas, new, sizes, old, progress, Transition(kind=kind))
            img = np.frombuffer(compositor.read(canvas.id), dtype=np.uint8).reshape(size[1], size[0], 4)
            greens.append(round(float(img[..., 1].mean()) / 255, 3))
        assert greens[0] == 0.0 and 0.0 < greens[1] < 1.0 and greens[2] == 1.0, (kind, canvas.id, greens)
        compositor.end_transition(canvas.id)
        kept = compositor.targets[canvas.id].in_fbo
        assert kept is not None  # kept for the next switch: making them each time cost a frame
        compositor.render(canvas, old, sizes, new, 0.5, Transition(kind=kind))  # reused, not made again
        assert compositor.targets[canvas.id].in_fbo is kept
        compositor.end_transition(canvas.id)
        compositor.prune(now=time.monotonic() + compositor.TRANSITION_KEEP_S + 1)  # no switch for a while
        assert compositor.targets[canvas.id].in_fbo is None


def test_slide_moves_the_way_it_says(compositor):
    canvas = Canvas(id="h", width=64, height=36)
    _upload_colours(compositor, (64, 36))
    old = Scene(id="a", name="A", canvas="h", items=[SceneItem(source="red")])
    new = Scene(id="b", name="B", canvas="h", items=[SceneItem(source="green")])
    sizes = {"red": (64, 36), "green": (64, 36)}
    compositor.render(canvas, new, sizes, old, 0.5, Transition(kind="slide", direction="left"))
    assert pixel(compositor, "h", 64, 36, 60, 18)[1] == 255  # new comes in from the right
    assert pixel(compositor, "h", 64, 36, 2, 18)[0] == 255
    compositor.render(canvas, new, sizes, old, 0.5, Transition(kind="slide", direction="down"))
    assert pixel(compositor, "h", 64, 36, 30, 2)[1] == 255  # moving down: new comes from the top
    assert pixel(compositor, "h", 64, 36, 30, 33)[0] == 255


def test_engine_plays_a_stinger_over_the_switch(compositor, tmp_path):
    clip = make_clip(tmp_path / "s.webm", alpha=255)
    t = Transition(kind="stinger", stinger=Stinger(path=clip, cut_ms=200))
    engine = Engine(collection("a", t, vertical=True))
    _upload_colours(compositor, (64, 64))
    sizes = {"red": (64, 64), "green": (64, 64)}
    engine._start_transitions(collection("a", t, vertical=True), collection("b", t, vertical=True))
    running = engine._transitions["h"]
    assert running.stinger is engine._transitions["v"].stinger  # one player for both shapes
    assert running.stinger.ready.wait(5)
    now = time.perf_counter()
    extra = engine._transition_step(compositor, "h", now)
    assert extra["overlay"] == running.stinger.id and not extra["cut"]
    assert running.stinger in engine.mixer._extras  # its sound goes to the mixer
    canvas = engine._collection.canvases[0]
    compositor.render(canvas, engine._collection.scenes[1], sizes, **extra)
    assert pixel(compositor, "h", 64, 36, 32, 18)[2] > 240  # the opaque blue clip covers everything
    extra = engine._transition_step(compositor, "h", now + 0.25)
    assert extra["cut"]
    assert engine._transition_step(compositor, "h", now + 1.0) is None  # done
    assert "h" not in engine._transitions and running.stinger in engine.mixer._extras  # vertical still plays
    assert engine._transition_step(compositor, "v", now + 1.0) is None
    assert engine.mixer._extras == [] and running.stinger.id not in compositor.textures
    assert not running.stinger._thread.is_alive()


def test_a_stinger_clip_is_opened_ahead_of_the_switch(compositor, tmp_path):
    """User 2026-11-21: the stinger was "a bit spotty, a slight slow down". Opened at the switch, the clip's file,
    decoder and first pictures came all at once with the bloom's cameras waking; now it waits, opened ahead."""
    clip = make_clip(tmp_path / "s.webm", alpha=255)
    t = Transition(kind="stinger", stinger=Stinger(path=clip, cut_ms=200))
    engine = Engine(collection("a", t))
    engine._warm_stingers(engine._collection)
    engine._wait_warm()  # opened on a thread of its own, never on the render thread
    assert len(engine._warm) == 1
    ahead = next(iter(engine._warm.values()))
    assert ahead.ready.wait(5)
    engine._start_transitions(collection("a", t), collection("b", t))
    running = engine._transitions["h"]
    assert running.stinger is ahead and engine._warm == {}  # the switch takes the one waiting
    now = time.perf_counter()
    assert engine._transition_step(compositor, "h", now)["overlay"] == ahead.id
    assert engine._transition_step(compositor, "h", now + 1.0) is None
    assert not ahead._thread.is_alive()
    engine._wait_warm()
    again = next(iter(engine._warm.values()))  # opened again for the next switch
    assert again is not ahead
    engine._warm_stingers(collection("a"))  # no stinger any more: let go of
    assert engine._warm == {} and not again._thread.is_alive()


def test_a_stinger_file_replaced_after_it_was_opened_ahead_is_opened_again(compositor, tmp_path):
    """User 2026-12-30: their overlay's theme switch copies that theme's stinger over the file SprigCast plays. The
    one opened ahead still held the old file, so the next switch plays the new file, opened again."""
    clip = make_clip(tmp_path / "s.webm", alpha=255)
    t = Transition(kind="stinger", stinger=Stinger(path=clip, cut_ms=200))
    engine = Engine(collection("a", t))
    engine._warm_stingers(engine._collection)
    engine._wait_warm()
    ahead = next(iter(engine._warm.values()))
    assert ahead.ready.wait(5)
    make_clip(tmp_path / "s.webm", frames=20, alpha=200)  # the theme switch puts another clip in its place
    engine._start_transitions(collection("a", t), collection("b", t))
    running = engine._transitions["h"]
    assert running.stinger is not ahead and engine._warm == {}
    assert not ahead._thread.is_alive()  # the old one is let go
    engine._transition_step(compositor, "h", time.perf_counter() + 1.0)
    engine._wait_warm()
    engine._warm_stingers(collection("a"))


def test_engine_falls_back_to_a_fade_when_the_clip_will_not_open(compositor, tmp_path):
    bad = tmp_path / "bad.webm"
    bad.write_bytes(b"nope")
    t = Transition(kind="stinger", stinger=Stinger(path=str(bad)))
    engine = Engine(collection("a", t))
    engine._start_transitions(collection("a", t), collection("b", t))
    assert engine._transitions["h"].stinger.ready.wait(5)
    extra = engine._transition_step(compositor, "h", time.perf_counter())
    assert extra["transition"].kind == "fade"


# The panel and the Live chip ------------------------------------------------------------------------


def test_panel_fits_narrow_cards_and_live_chip_picks_a_transition(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QFormLayout

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionsPanel, summary

    from PySide6.QtWidgets import QWidget

    t = Transition()
    host = QWidget()  # a card inside the window, as in the app: Windows holds a window itself to its layout's
    host.resize(500, 400)  # minimum size, so a top-level panel never got as narrow as 220 there
    panel = TransitionsPanel(t, lambda: None)
    panel.setParent(host)
    panel.setGeometry(0, 0, 220, 400)
    host.show()
    app.processEvents()
    assert panel.width() == 220
    assert panel._columns == 3 and panel.form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows
    panel.setGeometry(0, 0, 400, 400)
    app.processEvents()
    assert panel._columns == 3 and panel.form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.DontWrapRows
    host.close()
    assert summary(Transition(kind="leaf", duration_ms=500)) == "Leaf · 500 ms"
    assert summary(Transition(kind="stinger")) == "Stinger"

    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("TransitionChipTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = collection("a")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        chip = w.live_panel.transition_chip
        assert chip.text() == "Fade · 300 ms" and w.live_panel.chip_words.text() == chip.text()
        # (V1) The chip opens the transition's pop-up: the nine choices, Duration and Between Blooms.
        assert chip.menu() is None
        w.show()
        chip.click()
        card = w.live_stage.transitions_card
        assert card.isVisible() and card.isWindow() and w.live_transitions.pop
        assert w.live_transitions.picture.isVisibleTo(card) and w.live_transitions.rules_button.isVisibleTo(card)
        w.live_transitions.kind_buttons["bloom"].click()
        assert col.transition.kind == "bloom" and chip.text().startswith("Bloom")
        card.hide()
        assert w.transitions_panel.kind_buttons["bloom"].isChecked()
    finally:
        w.close()
        QSettings().clear()


# Transition table -------------------------------------------------------------------------------------


def test_rules_pick_the_transition_for_each_switch():
    from sprigcast.core.scene import TransitionRule

    col = collection("a", vertical=True)
    col.scenes[3].linked_to = "b"  # vb is b's vertical twin
    col.scenes[2].linked_to = "a"
    col.transition_rules = [
        TransitionRule(from_scene="", to_scene="b", transition=Transition(kind="stinger")),
        TransitionRule(from_scene="b", to_scene="a", transition=Transition(kind="bloom")),
    ]
    assert col.transition_for("a", "b").kind == "stinger"
    assert col.transition_for("va", "vb").kind == "stinger"  # the twin follows its bloom's rule
    assert col.transition_for("b", "a").kind == "bloom"
    col.transition_rules.append(TransitionRule(from_scene="a", to_scene="b", transition=Transition(kind="cut")))
    assert col.transition_for("a", "b").kind == "cut"  # from and to both named beats "any"
    col.transition_rules = []
    assert col.transition_for("a", "b") is col.transition


def test_engine_uses_the_rule_and_rules_for_deleted_blooms_go(tmp_path):
    from sprigcast.core.scene import TransitionRule

    old = collection("a")
    new = collection("b")
    new.transition_rules = [TransitionRule(from_scene="a", to_scene="b", transition=Transition(kind="leaf"))]
    engine = Engine(old)
    engine._start_transitions(old, new)
    assert engine._transitions["h"].settings.kind == "leaf"
    data = new.model_dump()
    data["transition_rules"].append({"from_scene": "gone", "to_scene": "b"})
    assert len(SceneCollection.model_validate(data).transition_rules) == 1


def test_rules_table_adds_edits_and_removes():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionsPanel

    col = collection("a")
    edits = []
    panel = TransitionsPanel(col.transition, lambda: edits.append(1), collection=col)
    assert panel.rules_count.text() == "None"
    dialog = panel.rules_dialog()  # Between Blooms opens in its own pop-up (V1 mockups 20 and 21)
    assert not dialog.empty.isHidden()
    dialog.add()  # a new switch opens its page
    rule = col.transition_rules[0]
    assert rule.to_scene == "a" and rule.transition == col.transition and edits  # starts as the card's own
    assert rule.transition is not col.transition
    assert dialog.stack.currentIndex() == 1 and dialog.rule is rule
    assert dialog.to_pick._full.startswith("A") and dialog.page_title.text().startswith("Into A")
    assert panel.rules_count.text() == "1 rule"
    dialog._set_end("from_scene", "b")
    assert rule.from_scene == "b" and dialog.from_pick._full.startswith("B")
    dialog._set_kind("stinger")
    assert rule.transition.kind == "stinger" and dialog.settings_card.isVisibleTo(dialog)
    assert dialog.panel.clip.isVisibleTo(dialog.panel) and not dialog.panel.choices.isVisibleTo(dialog.panel)
    dialog._set_kind("cut")
    assert not dialog.settings_card.isVisibleTo(dialog)  # a cut has nothing of its own to set
    dialog.back()
    assert dialog.stack.currentIndex() == 0 and len(dialog.row_widgets()) == 1
    dialog.open_rule(rule)
    dialog.remove_button.click()
    assert col.transition_rules == [rule]  # Remove asks once
    dialog.remove_button.click()
    assert col.transition_rules == [] and dialog.row_widgets() == [] and dialog.stack.currentIndex() == 0


def test_a_long_sound_list_scrolls_instead_of_pushing_panels_away():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.live_stage import FitScroll

    body = QWidget()
    rows = QVBoxLayout(body)
    rows.addWidget(QLabel("one"))
    scroll = FitScroll(body)
    short = scroll.maximumHeight()
    for i in range(30):
        rows.addWidget(QLabel(f"sound {i}"))
    app.processEvents()
    assert scroll.maximumHeight() > short  # grows with the list...
    assert scroll.minimumSizeHint().height() <= FitScroll.SHORTEST  # ...but can shrink and scroll



def test_live_has_blooms_sound_and_transitions_cards_kept_in_step(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LiveBottomRowTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    col = collection("a")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        stage = w.live_stage
        assert w.live_side.sound_card.parentWidget() is stage.bottom
        assert w.live_tiles.parentWidget() is stage.blooms_card
        w.live_transitions.set_kind("leaf")  # the Live card and the Build panel stay in step
        assert col.transition.kind == "leaf" and w.transitions_panel.kind_buttons["leaf"].isChecked()
        w.transitions_panel.set_kind("wipe")
        assert w.live_transitions.kind_buttons["wipe"].isChecked()
        assert "live" not in next(p for k, p in w.panels.panels.items() if k == "transitions").modes
    finally:
        w.close()
        QSettings().clear()


def test_live_card_picks_the_transition_from_a_drop_down():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionsPanel

    t = Transition()
    panel = TransitionsPanel(t, lambda: None, compact=True)
    assert panel.kind_pick.text().startswith("Fade")
    assert not panel.kind_buttons["fade"].parentWidget().isVisibleTo(panel)  # no pill grid on the short card
    next(a for a in panel.kind_pick.menu().actions() if a.text() == "Stinger").trigger()
    assert t.kind == "stinger" and panel.kind_pick.text().startswith("Stinger")


def test_live_card_keeps_deeper_settings_in_a_pop_up():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionsPanel

    t = Transition(kind="slide")
    seen = []
    panel = TransitionsPanel(t, lambda: seen.append(t.kind), compact=True, collection=collection("a", t))
    panel.resize(300, 400)
    panel.show()
    assert panel.length.isVisibleTo(panel)
    assert not panel.direction_buttons["left"].isVisibleTo(panel)  # direction lives in the pop-up
    assert not panel.softness.isVisibleTo(panel) and not panel.clip.isVisibleTo(panel)
    dialog = panel.settings_dialog()
    assert set(dialog.tabs) == {"transition"} and dialog.tabs["transition"].isChecked()
    from sprigcast.app.between_blooms import BetweenBloomsDialog

    assert isinstance(panel.rules_dialog(), BetweenBloomsDialog)  # Between Blooms has its own pop-up (V1)
    assert dialog.panel.picture.wide
    dialog.panel.direction_buttons["up"].click()
    assert t.direction == "up" and seen
    dialog.panel.set_kind("stinger")
    assert panel.kind_pick.text().startswith("Stinger")  # the card follows the pop-up
    assert panel.clip_note.isVisibleTo(panel) and not panel.length.isVisibleTo(panel)
    assert dialog.panel.clip.isVisibleTo(dialog.panel) or not dialog.isVisible()
    panel.close()


def test_picture_runs_cleanly_from_a_to_b_for_every_kind():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import numpy as np
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import transitions_panel
    from sprigcast.app.transitions_panel import KINDS, TransitionPicture

    def pixels(image):
        image = image.convertToFormat(image.Format.Format_RGBA8888)
        bits = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
        return bits.reshape(image.height(), image.bytesPerLine())[:, : image.width() * 4].reshape(
            image.height(), image.width(), 4).astype(int)

    for kind, _label, _tip in KINDS:
        t = Transition(kind=kind, duration_ms=300)
        picture = TransitionPicture(lambda t=t: t, wide=True)
        picture.resize(320, 180)
        a, b = pixels(picture.frame(0.0)), pixels(picture.frame(1.0))
        assert (a != b).any(), kind
        middle = pixels(picture.frame(0.5))
        assert middle.shape == a.shape
        assert picture.progress_at(0) == 0.0 and picture.progress_at(picture.loop_ms() - 1) == 1.0
        if kind == "fade":  # a true crossfade: every pixel halfway between A and B
            assert np.abs(middle[..., :3] - (a[..., :3] + b[..., :3]) / 2).max() <= 2
    # The preview is a picture of the change, not a screen size: no "1280×720" badge.
    assert "1280×720" not in open(transitions_panel.__file__, encoding="utf-8").read()


def test_pop_up_screen_height_never_follows_its_width():
    """PC 2026-11-19: the gear on Live's Transitions card closed SprigCast (stack overflow in Qt6Widgets). The
    pop-up's screen set its height from its width inside a scroll area, so at some pop-up heights the scroll bar
    and the screen's height chased each other inside Qt. Run before the fix, this test ends the test run."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionPicture, TransitionsPanel

    t = Transition(kind="fade")
    picture = TransitionPicture(lambda: t, wide=True)
    for width in (300, 373, 384, 600):
        picture.resize(width, picture.height())
        app.processEvents()
        assert picture.height() == TransitionPicture.WIDE_HEIGHT
    panel = TransitionsPanel(t, lambda: None, compact=True, collection=collection("a", t))
    dialog = panel.settings_dialog()
    dialog.show()
    app.processEvents()
    for height in range(360, 800, 2):  # every height where the page just fits or just doesn't
        for width in (481, 470):
            dialog.resize(width, height)
            app.processEvents()
            app.processEvents()
    assert dialog.panel.picture.height() == TransitionPicture.WIDE_HEIGHT
    dialog.close()
    panel.close()


def test_a_stinger_switch_shows_its_clips_and_a_long_name_never_widens_the_pop_up(monkeypatch):
    """User 2026-11-19: the clip for vertical canvases must be in plain sight. V1 (mockup 21): a switch's page shows
    the stinger's Horizontal and Vertical clips on its card; a long file name is cut short, never past the card."""
    from PySide6.QtWidgets import QApplication, QFileDialog

    QApplication.instance() or QApplication([])
    from sprigcast.app.between_blooms import BetweenBloomsDialog
    from sprigcast.core.scene import ANY, Canvas, Scene, SceneCollection, Stinger, Transition, TransitionRule

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="Starting Soon", canvas="horizontal")])
    long_name = "C:/clips/hidden-slothbloom-stinger-with-a-very-long-name-indeed.webm"
    col.transition_rules = [
        TransitionRule(from_scene=ANY, to_scene="a", transition=Transition(kind="stinger", stinger=Stinger(path=long_name))),
        TransitionRule(from_scene="a", to_scene=ANY, transition=Transition(kind="fade")),
    ]
    changed = []
    dialog = BetweenBloomsDialog(col, lambda: changed.append(1))
    dialog.show()
    QApplication.processEvents()
    try:
        rows = dialog.row_widgets()
        assert [r.rule.to_scene for r in rows] == ["a", ANY]  # by the bloom they go to, Any Bloom last
        assert rows[0].how.text() == "Stinger" and rows[1].how.text() == "Fade · 300 ms"
        width = dialog.width()
        rows[0].click()
        QApplication.processEvents()
        panel = dialog.panel
        assert panel.clip.isVisibleTo(dialog) and panel.tall_clip.isVisibleTo(dialog)
        assert panel.tall_clip.pick.text() == "Same Clip" and not panel.tall_clip.clear.isVisibleTo(dialog)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("C:/clips/tall.webm", ""))
        panel.tall_clip.pick.click()
        assert col.transition_rules[0].transition.stinger.vertical_path == "C:/clips/tall.webm" and changed
        assert panel.tall_clip.clear.isVisibleTo(dialog)
        panel.tall_clip.clear.click()
        assert col.transition_rules[0].transition.stinger.vertical_path == ""
        QApplication.processEvents()
        assert dialog.width() <= max(width, 560) + 1  # the long name is cut short, the card keeps its width
        pick = panel.clip.pick
        assert pick.full.endswith("indeed.webm") and pick.mapTo(dialog, pick.rect().topRight()).x() < dialog.width()
    finally:
        dialog.close()


def test_a_switch_sends_only_the_blooms_on_air(compositor):
    """PC live 2026-11-21: a whole collection for a switch had the engine compare every source in the switch frame
    ("commands 31.4 ms"). A switch alone is SwitchBlooms: the engine's own copy takes the blooms on air."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.events import ReplaceCollection, SwitchBlooms

    t = Transition(kind="fade", duration_ms=300)
    engine = Engine(collection("a", t))
    engine._sync_sources(compositor)
    sources = dict(engine._sources)
    engine.commands.put(SwitchBlooms({"h": "b"}))
    assert engine._drain_commands(compositor)
    assert engine._collection.active_scenes["h"] == "b" and "h" in engine._transitions
    assert engine._sources == sources  # nothing opened or compared again

    sent = []
    ui = SimpleNamespace(collection=collection("a", t), engine=SimpleNamespace(send=sent.append))
    MainWindow._send_to_engine(ui)
    ui.collection.set_active("b")
    MainWindow._send_to_engine(ui)
    ui.collection.sources[0].settings["color"] = "#ffffff"
    ui.collection.set_active("a")
    MainWindow._send_to_engine(ui)
    assert [type(m) for m in sent] == [ReplaceCollection, SwitchBlooms, ReplaceCollection]
    assert sent[1].active_scenes["h"] == "b"


def test_a_bloom_pointed_at_wakes_its_sources_without_drawing_them():
    engine = Engine(collection("a"))
    assert "green" not in engine._shown_sources()
    engine.peek = frozenset({"b"})
    assert "green" in engine._shown_sources() and "green" not in engine._visible_sources()


def test_between_blooms_lists_switches_by_bloom_and_searches_a_long_list():
    """User 2026-11-25: with a lot of blooms one long list "will look crazy long". V1 (mockup 20): one row per switch,
    ordered by the bloom it goes to (A-Z, Any Bloom last); the search disc narrows them, and a long list shows it."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.between_blooms import BetweenBloomsDialog
    from sprigcast.core.scene import ANY, Canvas, Scene, SceneCollection, Transition, TransitionRule

    names = ["Starting Soon", "Be Right Back", "Gameplay", "Just Chatting", "Ending Soon"]
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id=f"s{i}", name=n, canvas="horizontal") for i, n in enumerate(names)])
    col.transition_rules = [TransitionRule(from_scene=ANY, to_scene=f"s{i}", transition=Transition(kind="leaf"))
                            for i in range(5)]
    col.transition_rules += [TransitionRule(from_scene="s2", to_scene="s1", transition=Transition(kind="cut")),
                             TransitionRule(from_scene="s0", to_scene=ANY, transition=Transition(kind="fade"))]
    dialog = BetweenBloomsDialog(col, lambda: None)
    order = [(r.from_scene, r.to_scene) for r in dialog.shown_rules()]
    assert order == [(ANY, "s1"), ("s2", "s1"), (ANY, "s4"), (ANY, "s2"), (ANY, "s3"), (ANY, "s0"), ("s0", ANY)]
    assert len(dialog.row_widgets()) == 7
    assert not dialog.search.isHidden()  # 7 switches: the search shows open
    dialog.search.setText("gameplay")
    assert [(r.from_scene, r.to_scene) for r in dialog.shown_rules()] == [("s2", "s1"), (ANY, "s2")]
    assert len(dialog.row_widgets()) == 2
    dialog.search.setText("nothing like it")
    assert dialog.row_widgets() == [] and not dialog.empty.isHidden()
    dialog.search.clear()
    col.transition_rules = col.transition_rules[:2]
    dialog = BetweenBloomsDialog(col, lambda: None)
    assert dialog.search.isHidden() and len(dialog.row_widgets()) == 2  # a short list: the disc opens it
    dialog._toggle_search()
    assert not dialog.search.isHidden()
    # A new switch copies the card's transition into the first bloom (A-Z) that has no switch yet.
    dialog.add()
    assert col.transition_rules[-1].to_scene == "s4" and col.transition_rules[-1].transition.kind == "fade"


@pytest.mark.parametrize("easing,at_quarter", [("linear", 0.25), ("smooth", 0.0625), ("ease_in", 0.015625),
                                               ("ease_out", 0.578125)])
def test_fade_and_slide_follow_their_easing(easing, at_quarter):
    """Easing isn't only the Move's: Fade, Slide and the rest speed up and settle the same way (sc_transition.easing
    where the engine times it)."""
    from sprigcast import sprigcore

    for kind in ("fade", "slide"):
        t = Transition(kind=kind, duration_ms=1000, easing=easing)
        engine = Engine(collection("a"))
        engine._start_transitions(collection("a"), collection("b", t))
        running = engine._transitions["h"]
        step = engine._transition_step(None, "h", running.began + 0.25)
        assert step["progress"] == pytest.approx(at_quarter)
        assert sprigcore.transition_spec(t).easing == sprigcore.MOVE_EASINGS.index(easing) + 1


def test_a_springs_overshoot_is_held_at_the_end():
    t = Transition(kind="fade", duration_ms=1000, easing="spring")
    engine = Engine(collection("a"))
    engine._start_transitions(collection("a"), collection("b", t))
    running = engine._transitions["h"]
    assert engine._transition_step(None, "h", running.began + 0.8)["progress"] == 1.0


def test_choosing_a_stinger_fills_its_vertical_video_beside_it(tmp_path):
    """PC, 2026-12-04: night-canopy-stinger-vertical.webm sat beside the stinger but had to be set by hand."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.transitions_panel import TransitionsPanel

    for name in ("night.webm", "night-vertical.webm", "leaf.webm", "leaf_vertical.webm", "plain.webm", "mine.webm"):
        (tmp_path / name).write_bytes(b"")
    t = Transition(kind="stinger")
    panel = TransitionsPanel(t, lambda: None)
    panel._set_clip(str(tmp_path / "night.webm"))
    assert t.stinger.vertical_path == str(tmp_path / "night-vertical.webm")
    assert panel.tall_clip.clear.isVisibleTo(panel)
    panel._set_clip(str(tmp_path / "leaf.webm"))  # the old twin follows the new clip
    assert t.stinger.vertical_path == str(tmp_path / "leaf_vertical.webm")
    panel._set_clip(str(tmp_path / "plain.webm"))  # none beside it: the same clip, not the old one's twin
    assert t.stinger.vertical_path == ""
    panel._set_tall_clip(str(tmp_path / "mine.webm"))  # one chosen by hand stays
    panel._set_clip(str(tmp_path / "night.webm"))
    assert t.stinger.vertical_path == str(tmp_path / "mine.webm")


def test_a_stingers_length_is_read_off_the_window_thread():
    """(Mike, build 20) opening the clip on the window's thread held start-up 5-18 s on a cold disk."""
    import threading

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.transitions_panel import TransitionsPanel

    app = QApplication.instance() or QApplication([])
    where = []

    def probe(path):
        where.append(threading.current_thread() is threading.main_thread())
        return 2.5

    t = Transition(kind="stinger", stinger=Stinger(path="C:/s/leaf.webm"))
    panel = TransitionsPanel(t, lambda: None, probe)
    end = time.monotonic() + 5
    while panel._probed[1] is None and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert where == [False] and panel._probed == ("C:/s/leaf.webm", 2.5)
    assert "2.5" in panel.clip_length.text() and panel.cut_at.maximum() == 2500
