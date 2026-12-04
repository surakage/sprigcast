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
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

DRAFT_ID = "pop-up-preview"  # the draft leaf's id: only ever in the engine's copy of the garden
WAKE_VIEW = "pop-up-preview"  # a view of it nothing taps: keeps it awake with the Python engine
OWN_DEVICE = ("camera", "game_capture")  # one leaf at a time can have the device (or the game's hook)
EVERY_MS = 300  # how often the pop-up's choices are looked at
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


class LeafGrab:
    """A leaf's picture as saved, for a pop-up whose device can't be opened a second time (a phone over USB)."""

    def __init__(self, window, source_id: str):
        from sprigcast.app.filters_dialog import EngineGrab

        self.source_id = source_id
        self.grab = EngineGrab(window.engine, window.collection)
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

    frame, box = section(tt("Preview"))
    view = LiveView(DRAFT_ID, grab)
    view.setFixedHeight(214)
    view.setAccessibleName(tr("Preview"))
    box.addWidget(view)
    if beside and _short_screen(dialog):
        _put_beside(dialog, frame)
    else:
        dialog.body.insertWidget(1, frame)  # under the heading
    dialog.preview = view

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
