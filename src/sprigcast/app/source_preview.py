"""A live picture inside a leaf's pop-up, drawn from the pop-up's unsaved choices (user 2026-11-28: "the pop up
should have preview so you can see what it happening before saving and applying it").

    Window capture
    ┌ Preview ─────────────────────┐
    │ [ the picked window, live ]  │
    └──────────────────────────────┘
    ┌ Window ──────────────────────┐ ...

The engine only draws leaves of the garden it was handed, so while the pop-up is open the copy it gets carries one
leaf more, the draft (DRAFT_ID), made from the pop-up's choices; the garden itself, and what is saved, never has it
(MainWindow._with_draft). A small view of the draft alone wakes it and the pop-up's LiveView shows it, as the phone's
pop-up shows its camera. Closing the pop-up takes the draft out again, so nothing stays open for it.

Two leaves can't open the same camera or capture card, or hook the same game. There the draft is the leaf being
edited itself: the engine's copy of it takes the pop-up's choices (Cancel puts the saved ones back), unless
SprigCast is live or recording, when the picture on air is left alone and the preview shows the leaf as saved. A
camera another leaf already has open shows that leaf's picture.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget
from sprigcast.core import hurry
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

DRAFT_ID = "pop-up-preview"  # the draft leaf's id: only ever in the engine's copy of the garden
WAKE_VIEW = "pop-up-preview"  # a view of it nothing taps: keeps it awake while no engine shows it
OWN_DEVICE = ("camera", "game_capture")  # one leaf at a time can have the device (or the game's hook)
EVERY_MS = 300  # how often the pop-up's choices are looked at
ON_AIR_EVERY_MS = 200  # the preview's pace while live or recording: 5 pictures a second, not 15
SIMULATE_S = 5.0  # a simulated event stays in the Preview this long
FILM_STEP_S = 1 / 20  # a playing event's pictures: 20 a second, fewer when one takes long to paint
# A screen or window a leaf already captures is shown from that leaf, not from a second capture of it: on the Mac
# each pop-up started its own screen helper (10 helpers in one run, build 36), and on Wayland a second capture asks
# the desktop's "share your screen" question again, behind the window (Dew row 185).
SHARED_PICTURE = ("display_capture", "window_capture")


def behind_a_virtual_camera(collection, settings: dict) -> str | None:
    """The virtual camera a leaf uses that this physical camera feeds (Camera Hub's "EƖgato Virtual Camera" for a
    Facecam), else None. Row 213 (build 35): the pop-up's preview opened the Facecam itself, took it from Camera
    Hub, and Hub came back without its blur and LUT, for the rest of the stream."""
    from sprigcast.sources.camera import _plain, is_virtual

    name = str(settings.get("name") or "")
    if not name or is_virtual(name):
        return None
    brand = _plain(name).split()[0]
    for src in collection.sources:
        other = str(src.settings.get("name") or "") if src.kind == "camera" else ""
        if other and is_virtual(other) and _plain(other).split()[0] == brand:
            return other
    return None


def _pace(window, grab) -> None:
    """While live or recording the pop-up's preview comes 5 times a second, not 15: each picture is copied off the
    render thread and turned to RGB on the window's, and on a 4 GB PC paging while live that held the window for
    seconds (Mikedog151, SC-LYWWRD, the camera pop-up opened from Build while live)."""
    if getattr(window, "streaming", None) is not None or getattr(window, "recording", None) is not None:
        grab.every_ms = max(grab.every_ms, ON_AIR_EVERY_MS)


def same_choices(saved: dict, chosen: dict) -> bool:
    """Every choice the pop-up shows is what this leaf already has (keys the pop-up doesn't show don't count)."""
    return bool(chosen) and all(saved.get(key) == value for key, value in chosen.items())


def same_camera(a: dict, b: dict) -> bool:
    if a.get("path") and b.get("path"):
        return a["path"] == b["path"]
    return bool(a.get("name")) and a.get("name") == b.get("name")


class DraftGrab:
    """The pop-up's pictures. show(settings) hands the engine the draft; called like the Filters window's
    EngineGrab (which draws it); stop() takes the draft out again."""

    def __init__(self, window, kind: str, source_id: str | None = None):
        from sprigcast.app.filters_dialog import EngineGrab

        self.window, self.kind = window, kind
        self.source_id = source_id  # the leaf being edited (None: a new one)
        self.engine = window.engine
        self.grab = EngineGrab(self.engine, window.collection)
        _pace(window, self.grab)
        self.every_ms = self.grab.every_ms
        self.target: str | None = None  # the leaf the pictures are of
        self._shown: tuple | None = None
        self._woke: str | None = None

    def busy(self) -> bool:
        """Live or recording: what is on air isn't changed by a pop-up that may yet be cancelled."""
        return getattr(self.window, "streaming", None) is not None or getattr(self.window, "recording", None) is not None

    def _plan(self, settings: dict) -> tuple[str | None, Any]:
        """(the leaf to picture, the draft for the engine or None)."""
        from sprigcast.core.scene import SourceConfig

        collection = self.window.collection
        if self.kind in OWN_DEVICE:
            if self.kind == "camera" and behind_a_virtual_camera(collection, settings) is not None:
                return None, None  # no preview: opening it would take it from the app making the virtual camera
            if self.kind == "camera":
                other = next((s for s in collection.sources if s.kind == "camera" and s.id != self.source_id
                              and same_camera(s.settings, settings)), None)
                if other is not None:
                    return other.id, None  # that leaf has the camera open: its picture
            if self.source_id is not None:
                if self.busy():
                    return self.source_id, None
                return self.source_id, SourceConfig(id=self.source_id, kind=self.kind, name="Preview",
                                                    settings=dict(settings))
        if self.kind in SHARED_PICTURE:
            same = sorted((s for s in collection.sources if s.kind == self.kind and same_choices(s.settings, settings)),
                          key=lambda s: s.id != self.source_id)  # the leaf being edited first
            if same:
                return same[0].id, None  # that leaf's own picture: nothing new is started
        return DRAFT_ID, SourceConfig(id=DRAFT_ID, kind=self.kind, name="Preview", settings=dict(settings))

    def show(self, settings: dict) -> None:
        """The pop-up's choices now. Nothing is sent when they are the ones already shown."""
        try:
            target, draft = self._plan(settings)
            shown = (target, None if draft is None else repr(sorted(draft.settings.items(), key=lambda kv: kv[0])))
            if shown == self._shown:
                return
            self._shown, self.target = shown, target
            if target is None and self.kind == "camera":
                log.info("pop-up preview: %r not opened, %r is made from it by another app",
                         settings.get("name"), behind_a_virtual_camera(self.window.collection, settings))
            if self.kind == "camera" and draft is not None and target == self.source_id:
                saved = next((src.settings for src in self.window.collection.sources if src.id == target), {})
                if not same_camera(saved, draft.settings):
                    # Row 213 (build 35): camera-2 read the Facecam itself for 4 s, then Camera Hub's camera again,
                    # with nothing in the log saying it was this pop-up's preview of a camera not yet saved.
                    log.info("%s: its pop-up previews %r (not saved; the leaf goes back to %r when it closes)",
                             target, draft.settings.get("name"), saved.get("name"))
            self.window._draft_leaf = draft
            self.window._send_whole()
            if self._woke != target and not self.grab.native:  # the native engine's own small views wake it
                canvases = [c for c in self.window.collection.canvases if c.enabled] or self.window.collection.canvases
                if canvases:
                    self.engine.set_view(WAKE_VIEW, canvases[0].id, "source", target)
                    self._woke = target
        except Exception:  # a preview never gets in the pop-up's way
            log.exception("pop-up preview: the %s draft could not be shown", self.kind)

    def __call__(self, _source_id: str, back: Callable, raw: bool, limit: int, **_more) -> None:
        if self.target is None:
            back(None)
            return
        self.grab(self.target, back, False, limit, filters=[])  # as it comes, with no looks

    def stop(self) -> None:
        try:
            self.grab.stop()
            if self._woke is not None:
                self.engine.set_view(WAKE_VIEW, None)
                self._woke = None
            if self._shown is not None:
                self._shown, self.target = None, None
                self.window._draft_leaf = None
                self.window._send_whole()
        except Exception:
            log.exception("pop-up preview: the %s draft could not be let go", self.kind)


class CanvasDraft:
    """(user 2026-12-22 "alerts does not adjust when changed") While a plugin's settings are open, its leaf on Build's
    canvas shows the choices as they're made, before Save: that is the plugin's preview now, at its real place and
    size. Save keeps them; Cancel puts the saved ones back. While live or recording the leaf on air is left alone."""

    # What these do with their times and switches is real (a countdown at 0 may change the bloom, captions start
    # listening again): only how they look and what they say is shown before Save.
    LOOKS_ONLY = frozenset({"countdown", "countdown_timer", "stream_timer", "live_captions", "instant_replay",
                            "break_guard", "goal_tracker"})
    WORDS = ("label", "text", "done_text", "before_text", "during_text")

    def __init__(self, window, config, dialog):
        self.window, self.config, self.dialog = window, config, dialog
        self._was: str | None = None  # the choices last looked at
        self._sent: str | None = None  # and last shown
        self._was = self._sent = self._key(self._choices())
        self.timer = QTimer(dialog, interval=EVERY_MS)
        self.timer.timeout.connect(self.look)
        self.timer.start()

    def busy(self) -> bool:
        return getattr(self.window, "streaming", None) is not None or getattr(self.window, "recording", None) is not None

    def _choices(self) -> dict | None:
        try:
            chosen = self.dialog.canvas_choices()
            # (Dew, build 18: Chat Walkers and Punishments logged "settings changed" on opening) a box nobody touched
            # stays as it's saved, as Save does (to_save): only what was changed is tried on the canvas
            opened = getattr(self.dialog, "_shown_values", None) or {}
            kept = getattr(self.dialog, "_kept", None) or {}  # (not in the form: another platform's rows)
            chosen = {k: v for k, v in chosen.items()
                      if (v != opened[k] if k in opened else k not in kept or v != kept[k])}
        except Exception:  # noqa: BLE001 (a preview never gets in the pop-up's way)
            return None
        if self.config.kind in self.LOOKS_ONLY:
            from sprigcast.core import style

            shown = {*style.style_keys(chosen), *self.WORDS}
            chosen = {**self.config.settings, **{k: v for k, v in chosen.items() if k in shown}}
        return {**self.config.settings, **chosen}

    def _key(self, chosen: dict | None) -> str:
        return repr(sorted((chosen or {}).items(), key=lambda kv: kv[0])) + \
            repr(getattr(self.dialog, "preview_focus", None))

    def look(self) -> None:
        """Shown once they've stood still for a moment (typing sends one, not one a letter)."""
        if not self.dialog.isVisible() or self.busy():
            return
        chosen = self._choices()
        now = self._key(chosen)
        if chosen is None or now != self._was:
            self._was = now
            return
        if now == self._sent:
            return
        self._sent = now
        from sprigcast.core.scene import SourceConfig

        self.window._draft_focus = (self.config.id, getattr(self.dialog, "preview_focus", None))
        self._put(SourceConfig(id=self.config.id, kind=self.config.kind, name=self.config.name, settings=chosen))

    def _put(self, draft) -> None:
        try:
            self.window._draft_leaf = draft
            self.window._send_whole()
        except Exception:
            log.exception("the %s settings could not be shown on the canvas", self.config.kind)

    def stop(self, saved: bool) -> None:
        self.timer.stop()
        self.window._draft_focus = None
        if getattr(self.window, "_draft_leaf", None) is None:
            return
        if saved:  # what's saved next is what's showing: no flash of the old look in between
            self.window._draft_leaf = None
            self.window._engine_dump = None
        else:
            self._put(None)


class LeafGrab:
    """A leaf's picture as saved, for a pop-up whose device can't be opened a second time (a phone over USB)."""

    def __init__(self, window, source_id: str):
        from sprigcast.app.filters_dialog import EngineGrab

        self.source_id = source_id
        self.grab = EngineGrab(window.engine, window.collection)
        _pace(window, self.grab)
        self.every_ms = self.grab.every_ms

    def show(self, _settings: dict) -> None:
        pass

    def __call__(self, _source_id: str, back: Callable, raw: bool, limit: int, **_more) -> None:
        self.grab(self.source_id, back, False, limit, filters=[])

    def stop(self) -> None:
        try:
            self.grab.stop()
        except Exception:
            log.exception("pop-up preview: the view of %s could not be let go", self.source_id)


# (user 2026-12-05 "a preview feature to see the plugin while editing") plugins whose picture comes from their
# settings alone and that start nothing else: a draft of one in the engine is safe while the form is open. One that
# acts on the stream (Break & End Guard ends it), listens to chat or opens a device never gets a draft: it shows
# its sample (Source.sample) instead, painted here, with no engine at all.
DRAFT_KINDS = frozenset({"local_time", "stream_timer", "countdown", "socials", "ticker", "goal_tracker",
                         "next_stream", "name_tag"})


def has_sample(cls) -> bool:
    from sprigcast.core.source import Source

    return cls is not None and getattr(cls, "sample", None) is not None and \
        getattr(cls.sample, "__func__", None) is not Source.sample.__func__


def wants_preview(cls) -> bool:
    """A Preview card in its form: its own sample, a safe draft, or a plugin that asks for one (preview = True)."""
    if cls is None:
        return False
    return has_sample(cls) or getattr(cls, "kind", "") in DRAFT_KINDS or bool(getattr(cls, "preview", False))


class SampleGrab:
    """The Preview card's picture from the form's choices through the plugin's own sample: painted on this thread
    only when the choices change, nothing started anywhere."""

    every_ms = EVERY_MS

    def __init__(self, cls):
        self.cls = cls
        self._settings: dict | None = None
        self._key: str | None = None
        self._frame = None
        self.simulation: str | None = None  # (user 2026-12-05) a made-up event shown for a few seconds
        self._simulate_until = 0.0
        self.focus: str | None = None  # the open tab's made-up event, shown when no Simulate pick is (Dew, V1 b9)
        self.film = None  # the event playing with motion and sound (Source.film)
        self._film_at = 0.0
        self._film_step = FILM_STEP_S
        self._film_due = 0.0
        self._sound = None
        self.device: str | None = None  # Listen through: where its sound is heard
        self.on_air: Callable[[], bool] = lambda: False  # live or recording: pictures only, no sound

    def simulate(self, simulation: str | None, seconds: float = SIMULATE_S) -> None:
        import time

        self._end_film()
        self.simulation = simulation
        self._film_at = self._film_due = time.monotonic()
        make = getattr(self.cls, "film", None)
        if simulation and make is not None and self._settings is not None:
            try:
                self.film = make(dict(self._settings), simulation)
            except Exception:  # its still picture is shown instead
                log.exception("pop-up preview: %s's %s could not be played", getattr(self.cls, "kind", "?"), simulation)
        if self.film is not None:
            seconds, self._film_step = self.film.seconds, FILM_STEP_S
            if not self.on_air():
                from sprigcast.audio.play_here import Playing

                self._sound = Playing(self.film.sound, self.device, self._film_at)
        self._simulate_until = self._film_at + seconds

    def seconds(self) -> float:
        """How long the pick now playing lasts."""
        return self.film.seconds if self.film is not None else SIMULATE_S

    def _end_film(self) -> None:
        stop = getattr(self.film, "stop", None)  # (a film with a video of its own playing)
        self.film = None
        if stop is not None:
            stop()
        if self._sound is not None:
            self._sound.stop()
            self._sound = None

    def _film_picture(self, now: float):
        """The film's picture for now. One that takes long to paint comes less often, so the window stays quick."""
        if now >= self._film_due:
            import time

            self._key = None  # the plain sample is painted afresh afterwards
            try:
                # (Alerts) a film that says steady keeps one box, so a card coming in moves rather than zooms
                self._frame = _with_air(_as_array(self.film.picture(now - self._film_at), self.cls),
                                        crop=not getattr(self.film, "steady", False))
            except Exception:
                log.exception("pop-up preview: %s's preview stopped", getattr(self.cls, "kind", "?"))
                self._end_film()
                return self._frame
            took = time.monotonic() - now
            self._film_step = min(0.5, max(FILM_STEP_S, took * 4))
            self._film_due = now + self._film_step
        return self._frame

    def show(self, settings: dict) -> None:
        self._settings = dict(settings)

    def __call__(self, _source_id: str, back: Callable, raw: bool, limit: int, **_more) -> None:
        settings = self._settings
        if settings is None:
            back(None)
            return
        import time

        if self.simulation is not None and time.monotonic() > self._simulate_until:
            self.simulation = None  # back to the plain sample
            self._end_film()
        if self.film is not None:
            back(self._film_picture(time.monotonic()))
            return
        back(self.picture(settings))

    def picture(self, settings: dict):
        """The sample for these choices, painted when they've changed: a pop-up sizes its Preview by the same picture
        it then shows (it was painted three times on each opening)."""
        simulation = self.simulation or self.focus
        key = repr((sorted(settings.items(), key=lambda kv: kv[0]), simulation))
        if key != self._key:
            self._key, self._frame = key, _with_air(_as_rgba(self.cls, settings, simulation))
            if sample_waiting(self.cls):  # part of it still being painted: painted again on the next look
                self._key = None
        return self._frame

    def stop(self) -> None:
        self._end_film()
        self._settings = self._frame = None


AIR = 0.06  # see-through room round a sample, of its longer side: the card never touches the Preview box's edges


def _with_air(rgba, crop: bool = True):
    """(Dew, V1 build 10: Punishments' card touched the box edges) the sample with a clear margin all round."""
    if rgba is None:
        return None
    import numpy as np

    # (Dew, 0.6 build 1: a card's small words were tiny in the Preview, fine on air) a plugin that draws at the
    # canvas's size leaves most of its picture clear: the Preview shows the part with something on it, so the
    # card fills the box instead of a whole canvas shrunk to it
    if crop:
        rgba = _drawn_part(rgba)

    h, w = rgba.shape[:2]
    pad = max(4, int(min(max(h, w) * AIR, min(h, w) * 0.15)))  # a wide card: room by its height, not its width
    return np.pad(rgba, ((pad, pad), (pad, pad), (0, 0)))


def _drawn_part(rgba):
    """The picture cut to what's drawn on it (alpha above 0); the whole picture when it's all clear or all drawn."""
    import numpy as np

    if rgba.ndim != 3 or rgba.shape[2] != 4:
        return rgba
    alpha = rgba[..., 3]
    rows, cols = np.flatnonzero(alpha.any(axis=1)), np.flatnonzero(alpha.any(axis=0))
    if not len(rows) or not len(cols):
        return rgba
    top, bottom, left, right = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    if (bottom - top) * (right - left) >= 0.9 * alpha.size:
        return rgba
    return np.ascontiguousarray(rgba[top:bottom, left:right])


def sample_waiting(cls) -> bool:
    """(Lichen, 0.7-6: Chat Walkers' Preview kept a first picture with names and no critters, painted while their
    moves were still being painted on a thread) a plugin's `sample_waiting()`: True when its last sample is missing
    something still on its way, so the picture isn't kept and is painted again. The same for a film it didn't wait
    for on the window's thread (core/hurry.py)."""
    if hurry.was_missed():
        return True
    waiting = getattr(cls, "sample_waiting", None)
    try:
        return bool(waiting()) if callable(waiting) else False
    except Exception:  # noqa: BLE001 (a preview never gets in the way)
        return False


def _as_rgba(cls, settings: dict, simulation: str | None = None, wait: bool = False):
    """The sample as a premultiplied RGBA array, or None. simulation: that made-up event painted in. wait: it is only
    painted this once, so it waits for a film still being read (core/hurry.py)."""
    try:
        full = {**dict(getattr(cls, "defaults", {}) or {}), **settings}
        with nullcontext() if wait else hurry.unwaiting():
            made = cls.sample(full, simulation=simulation) if simulation else cls.sample(full)
    except Exception:  # a sample never gets in the form's way
        log.exception("pop-up preview: the %s sample could not be painted", getattr(cls, "kind", "?"))
        return None
    return _as_array(made, cls)


def _as_array(made, cls):
    """A painted picture (a QImage, or an array in the class's channel order) as a premultiplied RGBA array, or None."""
    import numpy as np
    from PySide6.QtGui import QImage

    if isinstance(made, QImage):
        if made.isNull():
            return None
        image = made.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        w, h = image.width(), image.height()
        return np.frombuffer(image.constBits(), np.uint8, count=image.bytesPerLine() * h) \
            .reshape(h, image.bytesPerLine() // 4, 4)[:, :w].copy()
    if made is None or getattr(made, "ndim", 0) != 3:
        return None
    if getattr(cls, "channel_order", "RGBA") == "BGRA":
        made = made[..., [2, 1, 0, 3]]
    return np.ascontiguousarray(made)


def sample_qimage(cls, settings: dict, simulation: str | None = None):
    """The plugin's sample as a QImage (Before and After), or None."""
    from PySide6.QtGui import QImage

    rgba = _as_rgba(cls, settings, simulation, wait=True)
    if rgba is None:
        return None
    h, w = rgba.shape[:2]
    return QImage(rgba.tobytes(), w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()


def with_draft(collection, draft):
    """The garden as the engine gets it while a pop-up previews: the draft added, or (a leaf being edited) its
    settings in place of that leaf's."""
    if draft is None:
        return collection
    for source in collection.sources:
        if source.id == draft.id:
            source.settings = dict(draft.settings)
            return collection
    collection.sources.append(draft.model_copy(deep=True))
    return collection


BESIDE_BELOW = 950  # a screen with less free height than this: a long pop-up's Preview goes beside its settings
BESIDE_WIDTH = 380


def _short_screen(dialog) -> bool:
    from sprigcast.app.card import screen_room

    try:
        room = screen_room(dialog.parentWidget() or dialog)
        return room is not None and room.height() < BESIDE_BELOW and room.width() >= 1000
    except Exception:  # noqa: BLE001
        return False


def _put_beside(dialog, frame) -> None:
    """The pop-up's section cards move to a right-hand column and the Preview card stands left of them, so a long
    pop-up (Camera) needn't scroll on a short screen to show both."""
    from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

    body = dialog.body
    right = QVBoxLayout()
    right.setSpacing(body.spacing())
    while body.count() > 1 and body.itemAt(1).widget() is not None:
        right.addWidget(body.takeAt(1).widget())
    left = QVBoxLayout()
    frame.setFixedWidth(BESIDE_WIDTH)
    left.addWidget(frame)
    left.addStretch(1)
    row = QHBoxLayout()
    row.setSpacing(body.spacing())
    row.addLayout(left)
    row.addLayout(right, 1)
    body.insertLayout(1, row)
    dialog._card.setFixedWidth(dialog._card.width() + BESIDE_WIDTH + body.spacing())


def add_preview(dialog, grab, settings: Callable[[], dict | None], beside: bool = False) -> QWidget | None:
    """A Preview card at the top of a card pop-up, showing `settings()` (the pop-up's choices as leaf settings, or
    None while there is nothing to show) live. Nothing is added without a grab (no engine: tests, other systems).
    beside: on a short screen it stands left of the settings instead (call once every section is in)."""
    if grab is None:
        return None
    from sprigcast.app.card import section
    from sprigcast.app.phone_camera import LiveView

    sims = simulations_of(getattr(grab, "cls", None), settings) if hasattr(grab, "simulate") else []
    if sims:  # (user 2026-12-05) a Simulate icon at the side of the title
        from PySide6.QtWidgets import QHBoxLayout

        from sprigcast.app.card import section_title

        frame, box = section("")
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(section_title(tt("Preview")))
        head.addStretch(1)
        dialog.simulate_button = simulate_button(sims, grab.simulate, dialog)
        head.addWidget(dialog.simulate_button)
        box.addLayout(head)
    else:
        frame, box = section(tt("Preview"))
    view = LiveView(DRAFT_ID, grab)
    view.setFixedHeight(214)
    view.setAccessibleName(tr("Preview"))
    box.addWidget(view)
    home = getattr(dialog, "preview_home", None)
    shape = wide_shape(grab, settings) if home is not None and hasattr(dialog, "preview_across") else None
    if shape is not None:  # a wide card: the Preview across the top, big enough to read its small words
        dialog.preview_across(frame, view, shape)
    elif home is not None:  # the wide, tabbed plugin pop-up: the Preview heads its left column, above the tabs
        home.insertWidget(0, frame)
    elif beside and _short_screen(dialog):
        _put_beside(dialog, frame)
    else:
        dialog.body.insertWidget(1, frame)  # under the heading
    dialog.preview = view
    if getattr(dialog, "_flat", False):  # (0.8 flat) a flat pop-up's Preview is a tinted bar over its picture too
        from sprigcast.app.card import flatten_all

        flatten_all(frame.parentWidget() or frame)
        if getattr(dialog, "flat_bar_h", None):  # the plugin pop-up's bars all one height, side by side
            frame.setProperty("flatBarH", dialog.flat_bar_h)

    def look() -> None:
        if not dialog.isVisible():
            return
        try:
            now = settings()
        except Exception:  # noqa: BLE001
            now = None
        if now is not None:
            grab.show(now)

    timer = QTimer(dialog, interval=EVERY_MS)
    timer.timeout.connect(look)
    timer.start()
    QTimer.singleShot(0, dialog, look)
    dialog.preview_timer = timer
    return view


SIMULATE_HUE = "#3a8fd0"  # Test's sky blue (colour sheet: Apply/Test)
PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}


def simulations_of(cls, settings: Callable[[], dict | None] | dict | None = None) -> list[tuple[str, str, str]]:
    """The plugin's made-up events [(id, label, platform)] (Source.simulations), [] for none or on a failure."""
    ask = getattr(cls, "simulations", None)
    if not callable(ask):
        return []
    try:
        now = settings() if callable(settings) else settings
        return [tuple(s) for s in (ask(dict(now or getattr(cls, "defaults", {}) or {})) or ())]
    except Exception:  # noqa: BLE001
        log.info("pop-up preview: %s's simulations couldn't be listed", getattr(cls, "kind", "?"), exc_info=True)
        return []


def shown(grab, cls, settings: dict):
    """The sample the Preview shows for these choices: the grab's own picture, else one painted here."""
    return grab.picture(settings) if isinstance(grab, SampleGrab) else _with_air(_as_rgba(cls, settings))


WIDE = 1.7  # a sample this many times wider than tall goes across the top of the pop-up (Alerts, Live Captions;
# Dew's sweep 53: the overlay family cards too, Roll Call and Fan Crown were drawn tiny in the left column)


def wide_shape(grab, settings: Callable[[], dict | None]) -> tuple[int, int] | None:
    """(Dew, 0.6 build 1) the sample's size with its margin when it is a wide card, else None. In the left column
    a 1400 px alert was drawn at a fifth of its size, its small words a few pixels tall."""
    cls = getattr(grab, "cls", None)
    if cls is None or getattr(cls, "preview_in_column", False):  # (user 2026-12-08 "not overbearing") Alerts
        return None
    try:
        now = settings() or {}
    except Exception:  # noqa: BLE001
        now = {}
    rgba = shown(grab, cls, now)
    if rgba is None:
        return None
    h, w = rgba.shape[:2]
    return (w, h) if w >= WIDE * h else None


def simulate_button(sims: list[tuple[str, str, str]], run: Callable[[str], None], parent: QWidget | None = None):
    """An icon button (sky blue, a play mark) whose menu lists the events by platform, each with its logo: a pick
    shows that event with made-up data. Nothing reaches a platform, chat or a saved count."""
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app import icons, platform_logos, theme
    from sprigcast.app.menu_look import V1Menu

    button = QPushButton(parent)
    button.setIcon(icons.icon("pack:play", "#ffffff", 15))
    button.setStyleSheet(theme.color_disc(30, SIMULATE_HUE))
    button.setFixedSize(30, 30)
    button.setToolTip(tr("Simulate: show an event with test data"))
    button.setAccessibleName(tr("Simulate"))
    button.setAutoDefault(False)
    from PySide6.QtCore import Qt

    button.setCursor(Qt.CursorShape.PointingHandCursor)
    menu = V1Menu("", button)
    from sprigcast.app import shown_places

    gone = shown_places.chat_hidden()
    listed = [s for s in sims if s[2] not in gone] or sims
    seen: list[str] = []
    for _id, _label, platform in listed:
        if platform not in seen:
            seen.append(platform)
    for platform in seen:
        if platform:  # (tests that belong to no place, as Tier Vote's: no empty title row above them, Aster b16)
            menu.heading(tr(PLATFORM_NAMES.get(platform, platform.title())).upper())
        for sim_id, label, where in listed:
            if where != platform:
                continue
            # (one of no place has no logo: an empty tile looked like a box to tick)
            logo = (platform_logos.icon(platform, 18),) if platform else ()
            action = menu.addAction(*logo, tt(label))
            action.triggered.connect(lambda _=False, i=sim_id: run(i))
    button.setMenu(menu)
    button.sims = sims
    button.sim_menu = menu
    return button
