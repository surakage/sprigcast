"""(Petal, build 16 review row 38) Larger Preview: a plugin's small Preview gets an expand mark top right; it (or a
click on the picture) opens a card over the same settings window, the rest dimmed, with the whole card drawn as
large as fits. The small Preview stops drawing while it is open. Spec: petal/pc-08/big-preview/BIG-PREVIEW-SPEC.md.

What it draws is the plugin's whole card, sample(settings, Test pick or None), never a step's own close-up
(tab_samples): that is the small Preview's job (Aster, Petal). A step whose sample is one of the plugin's own moments
(Ending Cards' Ad Break) shows that moment: it is a whole card too (Thyme, Petal)."""

from __future__ import annotations

import logging
import time
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SIDE = 44  # the card stands this far in from the window's sides
ICON_DRAWN, ICON_HIT = 28, 32
HEAD_H, FOOT_H = 54, 72
PAD = 18  # round the picture, inside the card


class WholeGrab:
    """The small Preview's pictures, without the open step's close-up: the plugin's whole card, or the Test pick
    playing. Anything else (film, seconds, every_ms) is the small one's own."""

    def __init__(self, grab):
        self.grab = grab
        self._moments: set[str] | None = None  # the plugin's own moments (its made-up events), read once
        self._cut: tuple[int, Any] | None = None  # (the picture, cut to its card): cut again only when it changes

    def _cut_to_card(self, picture):
        """The small Preview's clear margin (AIR) left out: the card fills the larger one, the stage is its edge."""
        if picture is None or getattr(picture, "ndim", 0) != 3:
            return picture
        if self._cut is None or self._cut[0] is not picture:
            from sprigcast.app.source_preview import _drawn_part

            self._cut = (picture, _drawn_part(picture))
        return self._cut[1]

    def __getattr__(self, name: str) -> Any:
        return getattr(self.grab, name)

    def __call__(self, source_id, back, raw, limit, **more) -> None:
        def cut(picture) -> None:
            back(self._cut_to_card(picture))

        focus = getattr(self.grab, "focus", None)
        if focus is None or self.whole(focus):
            self.grab(source_id, cut, raw, limit, **more)
            return
        self.grab.focus = None
        try:
            self.grab(source_id, cut, raw, limit, **more)
        finally:
            self.grab.focus = focus

    def whole(self, focus: str) -> bool:
        """(Thyme, Petal: Ending Cards) a step's sample that is one of the plugin's own moments, a whole card as it
        shows on stream ("ad", "raid"), is kept; a close-up of part of the card (Tier Vote's "tab:tiers") is not."""
        if self._moments is None:
            from sprigcast.app.source_preview import simulations_of

            self._moments = {sim[0] for sim in simulations_of(getattr(self.grab, "cls", None),
                                                               getattr(self.grab, "_settings", None))}
        return focus in self._moments or f"moment:{focus}" in self._moments  # (Ending Cards names "ad" or "moment:ad")

    def size(self, settings: dict | None) -> QSize | None:
        """The whole card's own size (it never grows past it)."""
        picture = getattr(self.grab, "picture", None)
        if picture is None or settings is None:
            return None
        focus, playing = getattr(self.grab, "focus", None), getattr(self.grab, "simulation", None)
        try:
            if focus is not None and not self.whole(focus):
                self.grab.focus = None
            rgba = self._cut_to_card(picture(settings)) if playing is None else None
        except Exception:  # noqa: BLE001 (a preview never stops the pop-up)
            log.debug("larger preview: the card's size couldn't be read", exc_info=True)
            rgba = None
        finally:
            self.grab.focus = focus
        if rgba is None or getattr(rgba, "ndim", 0) != 3:
            return None
        return QSize(int(rgba.shape[1]), int(rgba.shape[0]))


def wanted(dialog) -> bool:
    view = getattr(dialog, "preview", None)
    return view is not None and hasattr(getattr(view, "fetch", None), "picture")


def add_expand(dialog) -> None:
    """The expand mark on the small Preview (after place_test). Nothing for a pop-up without a plugin's sample."""
    if not wanted(dialog) or getattr(dialog, "expand_button", None) is not None:
        return
    from sprigcast.app import icons

    view = dialog.preview
    button = QPushButton(view)
    button.setObjectName("previewExpand")
    button.setIcon(icons.icon("pack:expand", "#eef5f0", ICON_DRAWN - 10))
    button.setIconSize(QSize(ICON_DRAWN - 10, ICON_DRAWN - 10))
    button.setFixedSize(ICON_HIT, ICON_HIT)
    # on the picture's black in both themes: a dark, see-through square with a faint edge (Petal's preview-icon)
    button.setStyleSheet("#previewExpand { background: rgba(20, 28, 24, 0.72); border: 1px solid rgba(238, 245, 240,"
                         " 0.28); border-radius: 9px; padding: 0px; } #previewExpand:hover { background: rgba(40, 54,"
                         " 47, 0.9); border-color: rgba(238, 245, 240, 0.5); }")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tr("Larger Preview"))
    button.setAccessibleName(tr("Larger Preview"))
    button.setAutoDefault(False)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    # (Dew, build 17 trial 2: four real clicks on the mark did nothing on the PC, while a click on the picture opened
    # it) it opens on the press, and says so, so the log shows whether a press ever reaches it
    def pressed() -> None:
        log.info("larger preview: the expand mark was pressed (%s, enabled %s)", getattr(dialog, "kind", "?"),
                 button.isEnabled())
        open_big(dialog)

    button.pressed.connect(pressed)
    view.setCursor(Qt.CursorShape.PointingHandCursor)
    keeper = _Corner(view, button, dialog)
    view.installEventFilter(keeper)
    dialog.expand_button = button
    dialog._expand_keeper = keeper
    keeper.place()


class _Corner(QObject):
    """Keeps the mark top right on the small Preview; a click on the picture opens the larger one too."""

    def __init__(self, view, button, dialog):
        super().__init__(view)
        self.view, self.button, self.dialog = view, button, dialog

    def place(self) -> None:
        inset = 10
        self.button.move(self.view.width() - ICON_HIT - inset, inset)
        self.button.raise_()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if self.button.geometry().contains(event.position().toPoint()):
                log.info("larger preview: a click on the mark came to the picture under it")
            open_big(self.dialog)
            return True
        return False


class BigPreview(QWidget):
    """Over the whole settings window: the dim, and the card on it (head, picture, foot)."""

    def __init__(self, dialog):
        super().__init__(dialog)
        from sprigcast.app import card, icons
        from sprigcast.app.phone_camera import DARK_STAGE, LiveView
        from sprigcast.app.source_preview import DRAFT_ID

        self.dialog = dialog
        self.small = dialog.preview
        self.whole = WholeGrab(self.small.fetch)
        self.setObjectName("bigDim")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("#bigDim { background: rgba(0, 0, 0, 0.55); }")
        self.card = QFrame(self)
        self.card.setObjectName("bigCard")
        self.card.setStyleSheet(f"#bigCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                " border-radius: 18px; }"
                                # (Petal) the head wears the cards' darker head tone, as in the drawing
                                f"#bigHead {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid"
                                f" {theme.PANE_LINE}; border-top-left-radius: 17px; border-top-right-radius: 17px; }}"
                                f"#bigFoot {{ background: transparent; border: none; border-top: 1px solid"
                                f" {theme.PANE_LINE}; }}"
                                f"#bigStage {{ background: {DARK_STAGE}; border: none; }}")
        box = QVBoxLayout(self.card)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        head = QFrame()
        head.setObjectName("bigHead")
        head.setFixedHeight(HEAD_H)
        row = QHBoxLayout(head)
        row.setContentsMargins(20, 0, 20, 0)
        title = QLabel(tt("Preview"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {theme.SECTION_TITLE_PX}px; font-weight: 700;"
                            " background: transparent;")
        row.addWidget(title)
        row.addStretch(1)
        box.addWidget(head)
        stage = QFrame()
        stage.setObjectName("bigStage")
        inner = QVBoxLayout(stage)
        inner.setContentsMargins(PAD, PAD, PAD, PAD)
        self.view = LiveView(DRAFT_ID, self.whole)
        self.view.dark_stage = True
        self.view.stage_fill = DARK_STAGE
        self.view.setAccessibleName(tr("Larger Preview"))
        inner.addWidget(self.view, 0, Qt.AlignmentFlag.AlignCenter)
        self.view.bridge.got.connect(self._came)
        box.addWidget(stage, 1)
        foot = QFrame()
        foot.setObjectName("bigFoot")
        foot.setFixedHeight(FOOT_H)
        line = QHBoxLayout(foot)
        line.setContentsMargins(20, 0, 20, 0)
        self.test = QPushButton(tt("Test"))
        self.test.setObjectName("bigTest")
        self.test.setIcon(icons.icon("pack:play", "#081a33", 14))
        self.test.setStyleSheet(theme.button_style(20, "9px 26px") + theme.APPLY_COLORS + card.PILL_SHAPE)
        self.test.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test.setAutoDefault(False)
        small_test = getattr(dialog, "test_button", None)
        if small_test is None:
            self.test.hide()
        elif small_test.menu() is not None:  # several events: the same menu, and it plays here (place_test)
            self.test.setMenu(small_test.menu())
        else:
            self.test.clicked.connect(lambda _=False: small_test.click())
        self.test.setToolTip(small_test.toolTip() if small_test is not None else "")
        line.addWidget(self.test)
        line.addStretch(1)
        self.done = QPushButton(tt("Done"))
        self.done.setObjectName("bigDone")
        self.done.setStyleSheet(card.CANCEL_PILL)
        self.done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.done.setAutoDefault(False)
        self.done.clicked.connect(lambda _=False: self.close_big())
        line.addWidget(self.done)
        box.addWidget(foot)
        for keys in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):  # Esc and Enter = Done
            QShortcut(QKeySequence(keys), self, activated=self.close_big,
                      context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        dialog.installEventFilter(self)

    def settings(self) -> dict | None:
        return getattr(self.small.fetch, "_settings", None)

    def lay(self) -> None:
        """The card: the window's width less SIDE each side; the picture keeps its shape and never grows past its own
        size or the window's height (1024 x 768: head and foot stay, the picture shrinks)."""
        room = self.dialog.rect()
        self.setGeometry(room)
        width = max(320, room.width() - 2 * SIDE)
        most_w = width - 2 - 2 * PAD
        most_h = max(120, room.height() - 2 * SIDE - HEAD_H - FOOT_H - 2 - 2 * PAD)
        image = self.view.image  # the picture it really draws (with its clear margin), once one has come
        own = (image.size() if image is not None and not image.isNull() else None) \
            or self.whole.size(self.settings()) or QSize(1280, 720)
        k = min(1.0, most_w / max(1, own.width()), most_h / max(1, own.height()))
        shown = QSize(max(1, round(own.width() * k)), max(1, round(own.height() * k)))
        self.view.setFixedSize(shown)
        height = shown.height() + 2 * PAD + HEAD_H + FOOT_H + 2
        self.card.setGeometry((room.width() - width) // 2, max(0, (room.height() - height) // 2), width, height)
        self.drawn_at = shown

    def _came(self, image) -> None:
        """A picture of another shape (a pick that plays, a changed look): the card fits it again."""
        if image is None or image.isNull() or not self.isVisible():
            return
        k = min(self.view.width() / image.width(), self.view.height() / image.height())
        if abs(image.width() * k - self.view.width()) > 2 or abs(image.height() * k - self.view.height()) > 2:
            if self.view.playing():
                return  # (a Test's own picture: the card keeps its size while it plays)
            self.lay()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.dialog and event.type() == QEvent.Type.Resize and self.isVisible():
            self.lay()
        return False

    def open_big(self) -> None:
        started = time.perf_counter()
        self.small.timer.stop()  # the small one stops drawing while this is open
        self.small.paused = True
        self.dialog.big_preview = self.view
        self.lay()
        self.show()
        self.raise_()
        self.done.setFocus()
        log.info("larger preview: %s opened at %d x %d (%.0f ms)", getattr(self.dialog, "kind", "?"),
                 self.drawn_at.width(), self.drawn_at.height(), (time.perf_counter() - started) * 1000)

    def close_big(self) -> None:
        if not self.isVisible():
            return
        self.hide()
        self.view.timer.stop()
        self.dialog.big_preview = None
        self.small.paused = False
        self.small._start()
        log.debug("larger preview: closed, the small Preview draws again")


def open_big(dialog) -> BigPreview | None:
    if not wanted(dialog):
        return None
    big = getattr(dialog, "big_card", None)
    if big is None:
        big = dialog.big_card = BigPreview(dialog)
    big.open_big()
    return big
