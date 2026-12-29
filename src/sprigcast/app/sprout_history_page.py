"""Sprouts > History (Petal's sprouts-test): when each one ran, who or what started it, how it went, and Run Again."""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QLocale, Qt, QTime
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from sprigcast import sprout_history, sprouts
from sprigcast.app import sprout_boxes as boxes
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app import theme
from sprigcast.app.segmented import Segmented
from sprigcast.app.sprout_picker import line, scroll_area
from sprigcast.core.lang import tr, tt

TIME_W, NAME_W, WHO_W = 70, 170, 230
SHOWN = 100


def when_words(at: float) -> str:
    """7:42 PM today, else the day."""
    then, now = time.localtime(at), time.localtime()
    if then[:3] == now[:3]:
        return QLocale().toString(QTime(then.tm_hour, then.tm_min), QLocale.FormatType.ShortFormat)
    return QLocale().standaloneMonthName(then.tm_mon, QLocale.FormatType.ShortFormat) + f" {then.tm_mday}"


def went_words(row: dict[str, Any], garden: words.Garden) -> tuple[str, str]:
    """What happened, and the label it's shown with."""
    went, why = row["went"], str(row.get("why") or "")
    if went == "worked":
        return tt("Worked"), "rowWords"
    if went == "stopped":
        return tt("Stopped"), "rowWords"
    if went == "left":
        asked = row.get("asked")
        said = words.question(asked, garden) if isinstance(asked, dict) and asked.get("test") in words.TEST_WORDS | {"words": ""} else ""
        return f"{tt('Left Out')}: {tt('Only If')} {said}" if said else f"{tt('Left Out')}: {words.reason(why)}" if why else tt("Left Out"), "rowWarn"
    step = row.get("step")
    label = tt(sprouts.STEPS[step][0]) + ": " if step in sprouts.STEPS else ""
    return label + words.reason(why), "rowBad"


class HistoryPage(QWidget):
    def __init__(self, garden: words.Garden, parent: QWidget | None = None):
        super().__init__(parent)
        self.garden = garden
        self.sprout, self.bad_only, self.again = "", False, ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("sproutPane")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(54)
        self.top = QHBoxLayout(bar)
        self.top.setContentsMargins(16, 0, 14, 0)
        self.top.setSpacing(12)
        self.which = QWidget()
        self.top.addWidget(self.which)
        self.pick = Segmented([(False, tt("All")), (True, tt("Didn't Work"))], False)
        self.pick.picked.connect(self._bad_only)
        self.top.addWidget(self.pick)
        self.top.addStretch(1)
        self.clear_button = look.pill("Clear")
        self.clear_button.clicked.connect(self._clear)
        self.top.addWidget(self.clear_button)
        outer.addWidget(bar)
        outer.addWidget(line())
        self.scroll = scroll_area(theme.BG)
        outer.addWidget(self.scroll, 1)
        well = QWidget()
        well.setObjectName("sproutWell")
        well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        col = QVBoxLayout(well)
        col.setContentsMargins(14, 14, 14, 14)
        self.table = look.Panel()
        col.addWidget(self.table)
        col.addStretch(1)
        self.scroll.setWidget(well)

    def fill(self) -> None:
        rows = sprout_history.rows()
        names: dict[str, str] = {}
        for row in rows:
            names.setdefault(row["sprout"], str(row.get("name") or ""))
        if self.sprout not in names:
            self.sprout = ""
        which = boxes.pick_box([("", tt("All Sprouts")), *names.items()], self.sprout, self._which, wide=160)
        self.top.replaceWidget(self.which, which)
        self.which.hide()
        self.which.deleteLater()
        self.which = which
        self.clear_button.setEnabled(bool(rows))
        shown = [r for r in rows if self.sprout in ("", r["sprout"]) and (not self.bad_only or r["went"] in ("bad", "left"))]
        self.setUpdatesEnabled(False)
        look.empty_box(self.table.box)
        for n, row in enumerate(shown[:SHOWN]):
            self.table.box.addWidget(self._row(row, n == 0))
        if not shown:
            none = look.Row(50, True, 14, 12)
            none.line.addWidget(look.Words(tt("Nothing Yet")))
            none.line.addStretch(1)
            self.table.box.addWidget(none)
        self.setUpdatesEnabled(True)
        self.scroll.widget().adjustSize()

    def _row(self, row: dict[str, Any], first: bool) -> QWidget:
        shown = look.Row(47, first, 14, 12)
        shown.line.setSpacing(12)
        at, name = look.Words(when_words(row["at"])), look.Words(str(row.get("name") or ""), "rowName", stretch=True)
        at.wide(TIME_W)
        name.wide(NAME_W)
        who, kind = row.get("who") or {}, row.get("kind") or "you"
        by = who.get("user") or ""
        if kind == "hotkey":
            by = ""
        logo = who.get("platform") if by else ""
        started = look.Words(by or words.when_label(kind), "rowName", stretch=True)
        started.wide(WHO_W - 32)
        shown.line.addWidget(at)
        shown.line.addWidget(name)
        shown.line.addWidget(look.Mark(words.WHEN_ICONS.get(kind, "leaf"), 16, logo=logo or ""))
        shown.line.addWidget(started)
        said, label = went_words(row, self.garden)
        inks = {"rowWords": theme.ACCENT if row["went"] == "worked" else theme.MUTED, "rowWarn": theme.WARN, "rowBad": theme.BAD}
        shown.line.addWidget(look.Mark("check" if row["went"] == "worked" else "info" if row["went"] != "stopped" else "stop", 16, inks[label]))
        shown.line.addWidget(look.Words(said, label, stretch=True), 1)
        again = look.pill("Run Again")
        again.clicked.connect(lambda: self._run_again(row, again))
        again.setEnabled(sprouts.get(row["sprout"]) is not None)
        shown.line.addWidget(again)
        return shown

    def _run_again(self, row: dict[str, Any], button) -> None:
        why = sprouts.run_again(row)
        button.setToolTip(tr(why))
        button.setText(words.reason(why) if why else tt("Started"))
        button.setEnabled(False)

    def _which(self, sprout: str) -> None:
        self.sprout = sprout
        self.fill_soon()

    def _bad_only(self, on: bool) -> None:
        self.bad_only = bool(on)
        self.fill_soon()

    def fill_soon(self) -> None:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self, self.fill)

    def _clear(self) -> None:
        from sprigcast.app import message

        if message.confirm(self.window(), "Clear History", tr("Every row goes. Your Sprouts stay."), tt("Clear"), tt("Cancel")):
            sprout_history.clear()
            self.fill()
