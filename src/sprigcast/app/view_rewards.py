"""Viewers › Rewards (Petal pc-08 view-rewards/shop/queues-*.png, VIEWERS-SPEC.md; user "looks good" 2026-12-28).

Four tabs in the head: Twitch and Kick (your channel point rewards as cards under your folders, another app's locked;
Settings holds the whole reward form; this page is where a reward's cost is set, plugins only pick one), Points Shop
(Root's shop: Waiting for You on top, then an item card each and a dashed + Add) and Queues (which redemptions wait
for each other, a card each, then what's on screen now).
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.app.moderation_pages import (AMBER, CARD_GAP, Card, ModPage, badge, button, logo, mini_x, words)
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SUB = "chat_window/sub/rewards"
def waiting_ink() -> str:
    """Paused and Sold Out: the amber in Dark, the theme's own warning ink in Light (amber on tan doesn't read)."""
    return AMBER if theme.mode_in_use != "light" else theme.WARN


TABS = (("twitch", "Twitch"), ("kick", "Kick"), ("shop", "Points Shop"), ("queues", "Queues"))
CARD_H = 128
QUEUE_H = 168
WAIT_H = 52
WAIT_SHOWN = 3  # Waiting for You scrolls after three
ACROSS = 3


def scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.viewport().setStyleSheet("background: transparent;")
    inner = QWidget()
    inner.setObjectName("rewardsInner")
    inner.setStyleSheet("#rewardsInner { background: transparent; }")
    scroll.setWidget(inner)
    box = QVBoxLayout(inner)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(CARD_GAP)
    return scroll, box


def grid() -> QGridLayout:
    out = QGridLayout()
    out.setContentsMargins(0, 0, 0, 0)
    out.setHorizontalSpacing(CARD_GAP)
    out.setVerticalSpacing(CARD_GAP)
    for column in range(ACROSS):
        out.setColumnStretch(column, 1)
    return out


def add_card(text: str, height: int, clicked: Callable) -> QPushButton:
    add = QPushButton("+ " + tt(text))
    add.setObjectName("addReward")
    add.setCursor(Qt.CursorShape.PointingHandCursor)
    add.setStyleSheet(f"#addReward {{ background: transparent; border: 1px dashed {theme.MUTED}; border-radius: 12px;"
                      f" color: {theme.ACCENT}; font-size: 15px; font-weight: 800; min-height: {height - 2}px;"
                      f" max-height: {height - 2}px; padding: 0px; margin: 0px; }}")
    add.setFixedHeight(height)
    add.clicked.connect(clicked)
    return add


def folder_line(name: str) -> QWidget:
    from sprigcast.app import icons

    line = QWidget()
    line.setStyleSheet("background: transparent;")
    lay = QHBoxLayout(line)
    lay.setContentsMargins(2, 6, 0, 0)
    lay.setSpacing(10)
    mark = QLabel()
    mark.setPixmap(icons.pixmap("folder", theme.MUTED, 18))
    mark.setStyleSheet("background: transparent;")
    lay.addWidget(mark)
    lay.addWidget(words(name, 15, 800, theme.TEXT_BRIGHT))
    lay.addStretch(1)
    return line


class BloomTicks(QWidget):
    """(Petal; user 12-12 "show them in the ones you want") Show In: what's picked in muted words and a Pick Blooms
    button whose list ticks several (none ticked = every bloom). Kept as JSON, so a bloom's comma is safe."""

    textChanged = Signal(str)

    def __init__(self, text: str, blooms: list[str]):
        super().__init__()
        import json

        self.setStyleSheet("background: transparent;")
        self.blooms = blooms
        try:
            self.picked = [str(n) for n in json.loads(text or "[]")]
        except ValueError:
            self.picked = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.note = words("", 13, 600, theme.MUTED)
        self.note.setMinimumWidth(160)
        self.note.setMaximumWidth(260)
        self.note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.note, 1)
        self.pick = button("Pick Blooms", height=32)
        self.pick.clicked.connect(self._menu)
        lay.addWidget(self.pick)
        self._say()

    def text(self) -> str:
        import json

        return json.dumps(self.picked)

    def setText(self, text: str) -> None:  # noqa: N802
        import json

        try:
            self.picked = [str(n) for n in json.loads(text or "[]")]
        except ValueError:
            self.picked = []
        self._say()

    def _say(self) -> None:
        shown = [n for n in self.picked]
        self.note.setText(tt("Every Bloom") if not shown else ", ".join(shown))
        self.note.setToolTip(", ".join(shown))
        self.note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _menu(self) -> None:
        from sprigcast.app.rewards_window import _stay_menu

        menu = _stay_menu(self)
        every = menu.addAction(tt("Every Bloom"))
        every.setCheckable(True)
        every.setChecked(not self.picked)
        every.triggered.connect(lambda: (self.picked.clear(), self._changed(), menu.close()))
        menu.addSeparator()
        for name in self.blooms or []:
            act = menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(name in self.picked)
            act.toggled.connect(lambda on, n=name, e=every: self._tick(n, on, e))
        if not self.blooms:
            menu.addAction(tt("No blooms in this garden")).setEnabled(False)
        menu.exec(self.pick.mapToGlobal(self.pick.rect().bottomLeft()))

    def _tick(self, name: str, on: bool, every) -> None:
        if on and name not in self.picked:
            self.picked.append(name)
        elif not on and name in self.picked:
            self.picked.remove(name)
        every.setChecked(not self.picked)
        self._changed()

    def _changed(self) -> None:
        self._say()
        self.textChanged.emit(self.text())


class PlaceChips(QWidget):
    """(Petal) where a shop item sells: Home's logo chips, filled while on. Kept as "twitch,kick"."""

    textChanged = Signal(str)
    NAMES = (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))

    def __init__(self, text: str):
        super().__init__()
        from sprigcast.app.moderation_pages import place_chip

        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addStretch(1)
        on = set(str(text or "").split(","))
        self.chips = {}
        for key, name in self.NAMES:
            chip = place_chip(key, name, key in on, lambda _on: self.textChanged.emit(self.text()))
            self.chips[key] = chip
            lay.addWidget(chip)
        from sprigcast.app import shown_places

        shown_places.show_mine(self.chips)

    def text(self) -> str:
        return ",".join(k for k, c in self.chips.items() if c.isChecked())

    def setText(self, text: str) -> None:  # noqa: N802
        on = set(str(text or "").split(","))
        for key, chip in self.chips.items():
            chip.blockSignals(True)
            chip.setChecked(key in on)
            chip.blockSignals(False)


def thousands(dialog, keys: tuple[str, ...]) -> None:
    """(Petal) a price box shows 2,500, as the card does."""
    from PySide6.QtWidgets import QAbstractSpinBox

    for key in keys:
        box = getattr(dialog, "fields", {}).get(key)
        spins = [box] if isinstance(box, QAbstractSpinBox) else (box.findChildren(QAbstractSpinBox) if box else [])
        for spin in spins:
            spin.setGroupSeparatorShown(True)


def even_columns(cards: QGridLayout, used: int) -> None:
    """(Petal) a short last row keeps the three columns above: empty cells hold their place."""
    for n in range(used, max(ACROSS, (used + ACROSS - 1) // ACROSS * ACROSS)):
        spare = QWidget()
        spare.setStyleSheet("background: transparent;")
        spare.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        cards.addWidget(spare, n // ACROSS, n % ACROSS)


class Dot(QWidget):
    """A reward's colour as Twitch shows it: a small disc."""

    def __init__(self, colour: str):
        super().__init__()
        self.colour = QColor(colour or theme.ACCENT)
        self.setFixedSize(QSize(14, 14))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.colour)
        p.drawEllipse(1, 1, 12, 12)
        p.end()


class TileCard(QFrame):
    """(Petal) a reward or shop item: name and its switch (or a lock), the price, a status line and Settings."""

    def __init__(self, name: str, price: str, status: str, status_colour: str, on: bool | None,
                 colour: str = "", settings: Callable | None = None, switched: Callable | None = None,
                 menu: Callable | None = None):
        super().__init__()
        from sprigcast.app.live_stage import Switch

        self.setObjectName("tileCard")
        self.setStyleSheet(f"#tileCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        self.setFixedHeight(CARD_H)
        self._menu = menu
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 14, 12)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        if colour:
            top.addWidget(Dot(colour))
        title = words(name, 15, 800, theme.TEXT_BRIGHT)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title.setToolTip(name)
        top.addWidget(title, 1)
        if on is None:  # another app's: a lock, no switch
            from sprigcast.app import icons

            lock = QLabel()
            lock.setPixmap(icons.pixmap("lock", theme.MUTED, 16))
            lock.setStyleSheet("background: transparent;")
            lock.setToolTip(tr("Made by another app, so only that app can change it"))
            top.addWidget(lock)
        else:
            self.switch = Switch()
            self.switch.setChecked(bool(on))
            self.switch.setAccessibleName(tr("{name} On", name=name))
            if switched is not None:
                self.switch.toggled.connect(switched)
            top.addWidget(self.switch)
        box.addLayout(top)
        box.addWidget(words(price, 14, 600, theme.MUTED))
        box.addStretch(1)
        low = QHBoxLayout()
        low.setSpacing(10)
        state = words(status, 14, 800, status_colour)
        state.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        low.addWidget(state, 1)
        if settings is not None:
            go = button("Settings", height=32)
            go.setAccessibleName(tr("{name} Settings", name=name))
            go.clicked.connect(settings)
            low.addWidget(go)
        box.addLayout(low)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._menu is not None:
            self._menu(event.globalPos())


# Twitch and Kick ----------------------------------------------------------------------------------------------


class PlatformTab(QWidget):
    """One platform's rewards: your folders A-Z, then your rewards in no folder, then Other Apps (locked)."""

    say = Signal(str, bool)
    out_changed = Signal(bool)  # (Petal, 01-02) signed out or back: the page's + Add, New Folder, Refresh follow

    def __init__(self, place: str, run: Callable, collection: Callable):
        super().__init__()
        self._was_out: bool | None = None
        self.place = place
        self.run = run
        self.collection = collection
        self.found: list | None = None
        self.find_text = ""
        self._busy = False
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        scroll, self.box = scroll_page()
        box.addWidget(scroll)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.found is None:
            self.load()
        else:
            self.fill()

    def signed_out(self) -> str:
        """Why there's no list ("" when there is one)."""
        from sprigcast import community, rewards

        if self.place == "twitch" and not community._account():
            return "twitch"
        if self.place == "kick" and not QSettings().value(rewards.KICK_REWARDS, False, type=bool):
            return "kick"
        return ""

    def load(self) -> None:
        from sprigcast import rewards
        from sprigcast.app.view_run import clear

        if self.signed_out():
            self.fill()
            return
        if self._busy:
            return
        self._busy = True
        if self.found is None:
            clear(self.box)
            self.box.addWidget(words(tr("Reading your {place} rewards…", place=tt(dict(TABS)[self.place])), 14, 600,
                                     theme.MUTED))
            self.box.addStretch(1)

        def back(found, error) -> None:
            self._busy = False
            if error is not None:
                from sprigcast.app.rewards_window import _words

                self.found = self.found or []
                self.say.emit(_words(error), True)
            else:
                self.found = list(found or [])
            self.fill()

        self.run(lambda: rewards.list_rewards(self.place), back)

    def fill(self) -> None:
        from sprigcast import community
        from sprigcast.app import reward_folders
        from sprigcast.app.view_run import clear

        clear(self.box)
        out = self.signed_out()
        if bool(out) != self._was_out:
            self._was_out = bool(out)
            log.info("rewards page: %s %s, so + Add, New Folder and Refresh %s", self.place,
                     "signed out" if out else "ready", "hide" if out else "show")
            self.out_changed.emit(bool(out))
        if out:
            self._signed_out(out)
            return
        found = [r for r in (self.found or []) if not self.find_text or self.find_text.lower() in r.title.lower()]
        folders = reward_folders.Folders(self.place)
        folders.prune({r.id for r in (self.found or []) if r.id})
        ours = [r for r in found if r.ours]
        filed = {i for ids in folders.folders.values() for i in ids}
        a_z = lambda rows: sorted(rows, key=lambda r: r.title.lower())  # noqa: E731
        groups = [(name, a_z([r for r in ours if r.id in folders.folders[name]])) for name in folders.names()]
        loose = a_z([r for r in ours if r.id not in filed])
        if loose:
            groups.append((tt("Your Rewards") if groups else "", loose))
        others = a_z([r for r in found if not r.ours])
        if others:
            groups.append((tt(reward_folders.OTHER), others))
        shown = 0
        for name, rows in groups:
            if not rows and self.find_text:
                continue
            if name:
                head = folder_line(name)
                if name in folders.folders:
                    head.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    head.customContextMenuRequested.connect(
                        lambda pos, n=name, w=head: self._folder_menu(n, w.mapToGlobal(pos)))
                self.box.addWidget(head)
            cards = grid()
            for n, r in enumerate(rows):
                cards.addWidget(self._card(r, community), n // ACROSS, n % ACROSS)
            if not rows:
                cards.addWidget(words(tr("Right-click a reward to move it here."), 13, 600, theme.MUTED), 0, 0, 1, 3)
            else:
                even_columns(cards, len(rows))
            self.box.addLayout(cards)
            shown += len(rows)
        if not shown:
            self.box.addWidget(words(tr("Nothing matches.") if self.find_text else
                                     tr("No rewards yet. Press + Add to make one."), 14, 600, theme.MUTED))
        self.box.addStretch(1)

    def _signed_out(self, why: str) -> None:
        line = QHBoxLayout()
        line.setSpacing(12)
        if why == "twitch":
            text = tr("Sign in to Twitch to see and make your rewards.")
            go = button("Sign In", "good", height=32)
            go.clicked.connect(self._sign_in)
        else:
            text = tr("Turn on Kick rewards, then sign in to Kick again once so Kick lets SprigCast manage them.")
            go = button("Turn On", "good", height=32)
            go.clicked.connect(self._kick_on)
        note = words(text, 14, 600, theme.TEXT)
        note.setWordWrap(True)
        line.addWidget(note, 1)
        line.addWidget(go)
        self.box.addLayout(line)
        self.box.addStretch(1)

    def _sign_in(self) -> None:
        main = self.window().parent()
        if hasattr(main, "_open_settings"):
            main._open_settings("Destinations")
            self.load()
        else:
            self.say.emit(tr("Sign in under Settings › Going Live › Destinations."), False)

    def _kick_on(self) -> None:
        from sprigcast import rewards

        QSettings().setValue(rewards.KICK_REWARDS, True)
        self.say.emit(tr("Kick rewards are on. Sign in to Kick again once (Settings › Going Live › Destinations), "
                         "then press Refresh."), False)
        self.load()

    def _card(self, r, community) -> TileCard:
        from sprigcast.app.rewards_window import DEFAULT_COLOR

        cost = tr("{n} points", n=f"{int(r.cost):,}")
        if not r.ours:
            return TileCard(r.title, cost, tr("Made by another app"), theme.MUTED, None, r.color or "#888888")
        redeemed = len(community.session_redeems(r.platform, r.id)) if r.id else 0
        if not r.enabled:
            status, ink = tr("Off"), theme.MUTED
        elif r.paused:
            status, ink = tr("Paused"), waiting_ink()
        else:
            status, ink = (tr("{n} Redeemed", n=redeemed) if redeemed else ""), theme.TEXT_BRIGHT
        return TileCard(r.title, cost, status, ink, r.enabled, r.color or DEFAULT_COLOR.get(r.platform, "#9146ff"),
                        settings=lambda _=False, x=r: self.edit(x),
                        switched=lambda on, x=r: self._turn(x, on),
                        menu=lambda at, x=r: self._card_menu(x, at))

    # Changing ---------------------------------------------------------------------------------------------

    def _send(self, reward, then: Callable | None = None) -> None:
        from sprigcast import rewards

        others = list(self.found or [])

        def back(saved, error) -> None:
            if error is not None:
                from sprigcast.app.rewards_window import _words

                self.say.emit(_words(error), True)
                self.fill()
                return
            self.found = [*(x for x in (self.found or []) if x.id != saved.id), saved]
            if then is not None:
                then(saved)
            self.fill()

        self.run(lambda: rewards.save(reward, others), back)

    def _turn(self, reward, on: bool) -> None:
        from dataclasses import replace

        self._send(replace(reward, enabled=bool(on)))

    def edit(self, reward=None) -> None:
        """The reward's whole form (Settings, or + Add with none)."""
        from dataclasses import replace

        from sprigcast import reward_blooms, rewards
        from sprigcast.app.mod_filter_settings import keys_popup
        from sprigcast.app.rewards_window import DEFAULT_COLOR

        new = reward is None
        r = reward or rewards.Reward(platform=self.place, title="", cost=100,
                                     color=DEFAULT_COLOR.get(self.place, "#9146ff"), ours=True)
        twitch = self.place == "twitch"
        import json

        shown_in = reward_blooms.blooms_of(r.platform, r.id) if r.id else []
        blooms = self._bloom_names()
        values = {"title": r.title, "cost": int(r.cost), "prompt": r.prompt, "color": r.color or "#9146ff",
                  "paused": bool(r.paused), "ask_text": bool(r.ask_text), "show_in": json.dumps(shown_in)}
        steps = [("Quick Start", ("title", "cost", "prompt", "color")), ("Options", ("paused", "ask_text", "show_in"))]
        if twitch:
            values.update(skip_queue=bool(r.skip_queue), max_per_stream=int(r.max_per_stream),
                          max_per_viewer=int(r.max_per_viewer), cooldown_s=int(r.cooldown_s))
            steps[1] = ("Options", ("paused", "ask_text", "skip_queue", "show_in"))
            steps.append(("Limits", ("max_per_stream", "max_per_viewer", "cooldown_s")))
        labels = {"title": "Name", "cost": "Cost", "prompt": "Description", "color": "Color", "paused": "Paused",
                  "ask_text": "Viewer Types Something", "skip_queue": "Skip the Queue", "show_in": "Show In",
                  "max_per_stream": "Per Stream", "max_per_viewer": "Per Viewer", "cooldown_s": "Wait Between"}
        got = keys_popup(self, r.title or ("New Reward" if new else "Reward"), "cup", values, tuple(steps), labels,
                         units={"cost": "points", "cooldown_s": "s"},
                         typed={"cost": (1, 10_000_000, 50), "max_per_stream": (0, 1000, 1),
                                "max_per_viewer": (0, 1000, 1), "cooldown_s": (0, 604_800, 30)},
                         on=bool(r.enabled), own_fields={"show_in": lambda text, _d: BloomTicks(text, blooms)},
                         tweak=lambda d: thousands(d, ("cost",)),
                         remove=(lambda x=r: self._delete(x)) if r.id else None, remove_words="Delete Reward",
                         extra={"longest": {"title": rewards.TITLE_MAX[self.place], "prompt": rewards.PROMPT_MAX},
                                "long_text": ("prompt",),
                                "off_at_zero": {"max_per_stream": ("Limit Per Stream", 5),
                                                "max_per_viewer": ("Limit Per Viewer", 1),
                                                "cooldown_s": ("Wait Between Redeems", 60)},
                                "number_only": ("cost", "max_per_stream", "max_per_viewer", "cooldown_s")})
        if got is None:
            return
        v, on = got
        made = replace(r, title=str(v["title"]).strip(), cost=int(v["cost"]), prompt=str(v["prompt"]).strip(),
                       color=str(v["color"] or r.color), enabled=bool(on), paused=bool(v["paused"]),
                       ask_text=bool(v["ask_text"]))
        if twitch:
            made = replace(made, skip_queue=bool(v["skip_queue"]), max_per_stream=int(v["max_per_stream"]),
                           max_per_viewer=int(v["max_per_viewer"]), cooldown_s=int(v["cooldown_s"]))
        try:
            picked = [str(n) for n in json.loads(str(v.get("show_in") or "[]"))]
        except ValueError:
            picked = shown_in
        self._send(made, lambda saved: reward_blooms.set_blooms(saved.platform, saved.id, picked))

    def _bloom_names(self) -> list[str]:
        col = self.collection()
        if col is None:
            return []
        seen, out = set(), []
        try:
            for bloom in col.bloom_choices():
                if bloom.name not in seen:
                    seen.add(bloom.name)
                    out.append(bloom.name)
        except Exception:  # noqa: BLE001 - no garden yet
            return []
        return out

    def _card_menu(self, reward, at) -> None:
        from sprigcast.app import reward_folders

        folders = reward_folders.Folders(self.place)
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self)  # (Petal, build 16 row 22) the shared menu: line icons, a red Delete
        move = menu.addMenu(tt("Move to Folder"))
        where = folders.folder_of(reward.id)
        for name in [None, *folders.names()]:
            act = move.addAction(tt("No Folder") if name is None else name)
            act.setCheckable(True)
            act.setChecked(where == name)
            act.triggered.connect(lambda _=False, n=name: (folders.move(reward.id, n), self.fill()))
        move.addSeparator()
        move.addAction(tt("New Folder…")).triggered.connect(lambda: self.new_folder(reward))
        menu.addSeparator()
        danger(menu.addAction(tt("Delete"))).triggered.connect(lambda: self._delete(reward))
        menu.exec(at)

    def _delete(self, reward) -> None:
        from sprigcast import reward_blooms, rewards
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Delete Reward"), tr("Delete {name} from {place}? Viewers can't redeem it anymore.",
                                                      name=reward.title, place=tt(dict(TABS)[self.place])),
                       tr("Delete"), tr("Keep")):
            return

        def back(_result, error) -> None:
            if error is not None:
                from sprigcast.app.rewards_window import _words

                self.say.emit(_words(error), True)
                return
            reward_blooms.forget(reward.platform, reward.id)
            self.found = [x for x in (self.found or []) if x.id != reward.id]
            self.fill()

        self.run(lambda: rewards.delete(reward), back)

    def new_folder(self, reward=None) -> None:
        from sprigcast.app import reward_folders
        from sprigcast.app.card import ask_text

        name, ok = ask_text(self, tr("New Folder"), tr("Name"), primary=tr("Add"), placeholder=tr("Stream Fun"))
        if not ok or not str(name).strip():
            return
        folders = reward_folders.Folders(self.place)
        made = folders.add(str(name).strip()[:40])
        if reward is not None:
            folders.move(reward.id, made)
        self.fill()

    def _folder_menu(self, name: str, at) -> None:
        from sprigcast.app import reward_folders
        from sprigcast.app.card import ask_text

        from sprigcast.app.menu_look import V1Menu, danger
        from sprigcast.app.message import confirm

        menu = V1Menu("", self)

        def rename() -> None:
            new, ok = ask_text(self, tr("Rename Folder"), tr("Name"), primary=tr("Rename"), text=name)
            if ok and str(new).strip():
                reward_folders.Folders(self.place).rename(name, str(new).strip()[:40])
                self.fill()

        menu.addAction(tt("Rename…")).triggered.connect(rename)
        def remove() -> None:  # (row 23) asks first; its rewards stay, out of the folder
            if confirm(self, tr("Delete Folder"), tr("Delete the folder {name}? Its rewards stay, with no folder.",
                                                     name=name), tr("Delete"), tr("Keep")):
                reward_folders.Folders(self.place).remove(name)
                log.info("rewards: folder %r deleted", name)
                self.fill()

        danger(menu.addAction(tt("Delete Folder"))).triggered.connect(remove)
        menu.exec(at)


# Points Shop --------------------------------------------------------------------------------------------------


class ShopTab(QWidget):
    """Waiting for You (hidden when empty, scrolls after three), then a card per item and a dashed + Add."""

    waiting_changed = Signal(int)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(CARD_GAP)
        self.wait = Card("Waiting for You")
        self.wait_badge = badge(0)
        self.wait.bar.addWidget(self.wait_badge)
        self.wait.bar.addStretch(1)
        no_all = button("Say No to All", height=28)
        no_all.setToolTip(tr("Say no to everything waiting; their points go back"))
        no_all.clicked.connect(self._no_all)
        self.wait.bar.addWidget(no_all)
        self.wait_list = QWidget()
        self.wait_list.setStyleSheet("background: transparent;")
        self.wait_rows = QVBoxLayout(self.wait_list)
        self.wait_rows.setContentsMargins(0, 0, 0, 0)
        self.wait_rows.setSpacing(0)
        self.wait_scroll = QScrollArea()
        self.wait_scroll.setWidgetResizable(True)
        self.wait_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.wait_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wait_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.wait_scroll.viewport().setStyleSheet("background: transparent;")
        self.wait_scroll.setWidget(self.wait_list)
        self.wait.body.addWidget(self.wait_scroll)
        box.addWidget(self.wait)
        scroll, self.box = scroll_page()
        box.addWidget(scroll, 1)
        self._seen = -1
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._look)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._seen = -1
        self.refresh()
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.timer.stop()

    def _look(self) -> None:
        from sprigcast import viewer_requests

        if viewer_requests.VERSION[0] != self._seen:
            self.refresh()

    def refresh(self) -> None:
        from sprigcast import viewer_requests

        self._seen = viewer_requests.VERSION[0]
        self._fill_waiting(viewer_requests.waiting())
        self._fill_items(viewer_requests.load().get("shop") or [])

    def _fill_waiting(self, rows: list[dict[str, Any]]) -> None:
        from sprigcast.app.view_run import clear

        clear(self.wait_rows)
        for n, row in enumerate(rows):
            self.wait_rows.addWidget(self._wait_row(row, n == len(rows) - 1))
        self.wait_scroll.setFixedHeight(min(len(rows), WAIT_SHOWN) * WAIT_H + 2)
        self.wait_badge.setText(str(len(rows)))
        self.wait_badge.setVisible(bool(rows))
        self.wait.setVisible(bool(rows))
        self.waiting_changed.emit(len(rows))

    def _wait_row(self, row: dict[str, Any], last: bool) -> QFrame:
        line = QFrame()
        line.setObjectName("modRowLast" if last else "modRow")
        line.setFixedHeight(WAIT_H)
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        place = str(row.get("key", "")).split(":", 1)[0]
        lay.addWidget(logo(place if place in ("twitch", "youtube", "kick", "tiktok") else "twitch", 20))
        who = words(row.get("name", ""), 14, 800, theme.TEXT_BRIGHT)
        who.setFixedWidth(130)
        lay.addWidget(who)
        what = words(row.get("what", ""), 14, 800, theme.TEXT_BRIGHT)
        what.setFixedWidth(170)
        lay.addWidget(what)
        note = words(str(row.get("note", "")), 14, 600, theme.TEXT)
        note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(note, 1)
        cost = int(row.get("cost") or 0)
        if cost:
            lay.addWidget(words(f"{cost:,}", 14, 600, theme.MUTED))
        yes = button("Approve", "good", height=32)
        yes.clicked.connect(lambda _=False, n=row["n"]: self._answer(n, True))
        lay.addWidget(yes)
        no = button("Say No", height=32)
        no.setToolTip(tr("Say no; their points go back"))
        no.clicked.connect(lambda _=False, n=row["n"]: self._answer(n, False))
        lay.addWidget(no)
        return line

    def _answer(self, n: int, yes: bool) -> None:
        from sprigcast import viewer_requests

        (viewer_requests.approve if yes else viewer_requests.decline)(n)
        self.refresh()

    def _no_all(self) -> None:
        from sprigcast import viewer_requests

        viewer_requests.decline_all()
        self.refresh()

    def _fill_items(self, items: list[dict[str, Any]]) -> None:
        from sprigcast import viewer_requests
        from sprigcast.app.view_run import clear

        clear(self.box)
        unit = viewer_requests._points()[1]
        cards = grid()
        for n, item in enumerate(items):
            if item["stock"] == 0:
                status, ink = tr("Sold Out"), waiting_ink()
            else:
                status, ink = (tr("Waits for My OK") if item["ok"] == "ask" else tr("Happens at Once")), theme.TEXT_BRIGHT
            price = tr("Free") if not item["cost"] else f"{item['cost']:,} {unit.title()}"
            card = TileCard(item["name"], price, status, ink, item["on"], settings=lambda _=False, i=item: self.edit(i),
                            switched=lambda on, i=item: self._keep(i, {**i, "on": bool(on)}),
                            menu=lambda at, i=item: self._item_menu(i, at))
            cards.addWidget(card, n // ACROSS, n % ACROSS)
        if len(items) < viewer_requests.SHOP_MOST:
            n = len(items)
            cards.addWidget(add_card("Add", CARD_H, lambda: self.edit(None)), n // ACROSS, n % ACROSS)
            even_columns(cards, n + 1)
        else:
            even_columns(cards, len(items))
        self.box.addLayout(cards)
        self.box.addStretch(1)

    def _keep(self, old: dict[str, Any] | None, new: dict[str, Any] | None) -> None:
        from sprigcast import viewer_requests

        shop = list(viewer_requests.load().get("shop") or [])
        at = next((n for n, i in enumerate(shop) if old is not None and i["id"] == old["id"]), None)
        if new is None and at is not None:
            shop.pop(at)
        elif at is not None:
            shop[at] = new
        elif new is not None:
            shop.append(new)
        viewer_requests.set_shop(shop)
        self.refresh()

    def _item_menu(self, item: dict[str, Any], at) -> None:
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self)
        danger(menu.addAction(tt("Delete"))).triggered.connect(lambda: self._keep(item, None))
        menu.exec(at)

    def edit(self, item: dict[str, Any] | None) -> None:
        """Quick Start, What It Does (with Also Does) and Limits, in the shared settings frame."""
        from sprigcast import chat_bot, viewer_requests
        from sprigcast.app.mod_filter_settings import keys_popup

        start = item or dict(viewer_requests.ITEM_DEFAULTS, cost=500)
        also = list(start.get("also") or [])
        first = also[0] if also else {}
        does = ("sound:" + first.get("target", "")) if first.get("kind") == "sound" else str(first.get("kind", ""))
        does_choices = [("", tt("Nothing Else"))] + [(k, tt(chat_bot.ACTION_NAMES[k]))
                                                     for k in ("shoutout", "clip", "marker")]
        sounds = self._sounds()
        does_choices += [("sound:" + n, tr("Play {name}", name=n)) for n in sounds]
        if does and does not in dict(does_choices):
            does_choices.append((does, does.removeprefix("sound:")))
        places = start.get("places") or []
        values = {"name": start["name"], "cost": int(start["cost"]), "about": start["about"],
                  "ok": start["ok"], "does": does, "stock": max(0, int(start["stock"])) if start["stock"] >= 0 else 0,
                  "each": int(start["each"]), "cooldown_s": int(start["cooldown_s"]), "level": int(start["level"]),
                  "places": ",".join(places)}
        steps = (("Quick Start", ("name", "cost", "about", "places")), ("What It Does", ("ok", "does")),
                 ("Limits", ("stock", "each", "cooldown_s", "level")))
        labels = {"name": "Name", "cost": "Cost", "about": "What It Is", "ok": "When Bought", "does": "Also Does",
                  "stock": "In Stock", "each": "Each Viewer", "cooldown_s": "Wait Between", "level": "Level Needed",
                  "places": "Places"}
        unit = viewer_requests._points()[1]
        fresh = dict(viewer_requests.ITEM_DEFAULTS)
        got = keys_popup(self, start["name"] or "New Item", "cup", values, steps, labels,
                         units={"cost": unit, "cooldown_s": "s"},
                         typed={"cost": (0, 10_000_000, 50), "stock": (0, 1_000_000, 1), "each": (0, 1000, 1),
                                "cooldown_s": (0, 86_400, 30), "level": (0, 1000, 1)},
                         on=bool(start["on"]),
                         choices={"ok": (("ask", tt("Waits for My OK")), ("now", tt("Happens at Once"))),
                                  "does": does_choices},
                         own_fields={"places": lambda text, _d: PlaceChips(text)},
                         sample=lambda v: shop_sample(v, unit),
                         reset={"ok": fresh["ok"], "does": "", "stock": 0, "each": 0, "cooldown_s": 0, "level": 0,
                                "places": ",".join(fresh["places"])},
                         tweak=lambda d: thousands(d, ("cost",)),
                         remove=(lambda i=item: self._keep(i, None)) if item else None, remove_words="Delete Item",
                         extra={"longest": {"name": 60, "about": 120}, "pick_pills": ("ok",),
                                "off_at_zero": {"stock": ("Limited Stock", 10), "each": ("Limit Each Viewer", 1),
                                                "cooldown_s": ("Wait Between Buys", 60),
                                                "level": ("Needs a Level", 5)},
                                "number_only": ("cost", "stock", "each", "cooldown_s", "level")})
        if got is None:
            return
        v, on = got
        if not str(v["name"]).strip():
            return
        picked = str(v["does"] or "")
        new_also = ([{"kind": "sound", "target": picked[6:]}] if picked.startswith("sound:")
                    else [{"kind": picked}] if picked else []) + also[1:]
        made = {**start, "name": str(v["name"]).strip(), "cost": int(v["cost"]), "about": str(v["about"]),
                "ok": v["ok"], "also": new_also, "stock": int(v["stock"]) if int(v["stock"]) > 0 else
                (-1 if not item or item["stock"] != 0 else 0), "each": int(v["each"]),
                "cooldown_s": int(v["cooldown_s"]), "level": int(v["level"]), "on": bool(on),
                "places": [p for p in str(v.get("places") or "").split(",") if p]}
        if item is None:
            made["id"] = ""
        self._keep(item, made)

    def _sounds(self) -> list[str]:
        win = self.window()
        fn = getattr(win, "_sound_names", None)
        try:
            return list(fn()) if fn is not None else []
        except Exception:  # noqa: BLE001
            return []


def shop_sample(v: dict[str, Any], unit: str):
    """(Petal) the item pop-up's Preview: a viewer's !buy and the bot's answer."""
    from sprigcast.app.view_games import chat_picture

    name = str(v.get("name") or tr("Sing a Song"))
    cost = int(v.get("cost") or 0)
    price = tr("free") if not cost else f"{cost:,} {unit}"
    answer = (tr("@CozyFern sent! The streamer will say yes or no.") if v.get("ok") == "ask"
              else tr("@CozyFern got {name}!", name=name))
    from sprigcast.app import shown_places

    place = shown_places.start()[0]
    return chat_picture([("CozyFern", place, "!shop"),
                         ("sprout_helper", place, tr("1. {name}: {price}", name=name, price=price)),
                         ("CozyFern", place, "!buy 1"),
                         ("sprout_helper", place, answer)])


# Queues -------------------------------------------------------------------------------------------------------


class QueueCard(QFrame):
    def __init__(self, queue: dict[str, Any], tab: "QueuesTab"):
        super().__init__()
        from sprigcast.app.live_stage import Switch

        self.setObjectName("queueCard")
        self.setStyleSheet(f"#queueCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        self.setFixedHeight(QUEUE_H)
        name = queue["name"]
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 14, 12)
        box.setSpacing(6)
        top = QHBoxLayout()
        title = words(tt(name) if queue["built_in"] else name, 15, 800, theme.TEXT_BRIGHT)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(title, 1)
        if queue["built_in"]:
            pill = words(tt("Built In"), 13, 800, theme.ACCENT)
            pill.setStyleSheet(pill.styleSheet() + f"border: 1px solid {theme.PANE_LINE}; border-radius: 12px;"
                                                   " padding: 2px 10px;")
            top.addWidget(pill)
        else:
            out = mini_x()
            out.setFixedSize(QSize(24, 24))
            out.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 22px;"
                              " max-height: 22px; padding: 0px; margin: 0px; }")
            out.setCursor(Qt.CursorShape.PointingHandCursor)
            out.setToolTip(tr("Remove {name}", name=name))
            out.clicked.connect(lambda: tab.remove(name))
            top.addWidget(out)
        box.addLayout(top)
        self.counts = words("", 14, 600, theme.MUTED)
        box.addWidget(self.counts)
        box.addStretch(1)
        self.paused = Switch()
        self.blocking = Switch()
        for label, switch, key, tip in (("Paused", self.paused, "paused", "Hold its redemptions until you turn this off"),
                                        ("One at a Time", self.blocking, "blocking",
                                         "Each waits for the one before it to finish")):
            line = QHBoxLayout()
            line.addWidget(words(tt(label), 14, 800, theme.TEXT_BRIGHT), 1)
            switch.setToolTip(tr(tip))
            switch.setAccessibleName(tr("{name} {what}", name=name, what=tt(label)))
            switch.toggled.connect(lambda on, k=key: tab.set(name, **{k: bool(on)}))
            line.addWidget(switch)
            box.addLayout(line)
        self.update_from(queue)

    def update_from(self, queue: dict[str, Any]) -> None:
        self.counts.setText(tr("{w} waiting · {d} shown", w=queue["waiting"], d=queue["done"]))
        for switch, value in ((self.paused, queue["paused"]), (self.blocking, queue["blocking"])):
            if switch.isChecked() != bool(value):
                switch.blockSignals(True)
                switch.setChecked(bool(value))
                switch.blockSignals(False)


class QueuesTab(QWidget):
    """A card per queue and a dashed + Add Queue, then On Screen Now."""

    say = Signal(str, bool)

    def __init__(self):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        scroll, self.box = scroll_page()
        box.addWidget(scroll)
        self.cards: dict[str, QueueCard] = {}
        self.cards_grid = grid()
        self.box.addLayout(self.cards_grid)
        self.now = Card("On Screen Now")
        self.now_rows = QVBoxLayout()
        self.now_rows.setSpacing(0)
        self.now.body.addLayout(self.now_rows)
        self.box.addWidget(self.now)
        self.box.addStretch(1)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self._names: list[str] = []
        self._now: list = []

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._names = []
        self.refresh()
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.timer.stop()

    def refresh(self) -> None:
        from sprigcast import community
        from sprigcast.app.view_run import clear

        found = community.queues()
        if [q["name"] for q in found] != self._names:
            self._names = [q["name"] for q in found]
            clear(self.cards_grid)
            self.cards = {}
            for n, queue in enumerate(found):
                card = QueueCard(queue, self)
                self.cards[queue["name"]] = card
                self.cards_grid.addWidget(card, n // ACROSS, n % ACROSS)
            n = len(found)
            self.cards_grid.addWidget(add_card("Add Queue", QUEUE_H, self.add), n // ACROSS, n % ACROSS)
        else:
            for queue in found:
                self.cards[queue["name"]].update_from(queue)
        showing = [(q["on"], q["name"]) for q in found if q["on"]]
        if showing != self._now:
            self._now = showing
            clear(self.now_rows)
            for n, (who, name) in enumerate(showing):
                line = QFrame()
                line.setObjectName("modRowLast" if n == len(showing) - 1 else "modRow")
                line.setFixedHeight(48)
                lay = QHBoxLayout(line)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.addWidget(words(who, 14, 800, theme.TEXT_BRIGHT), 1)
                lay.addWidget(words(tt(name) if name == community.MAIN_QUEUE else name, 14, 600, theme.MUTED))
                self.now_rows.addWidget(line)
            if not showing:
                empty = words(tr("Nothing on screen right now."), 14, 600, theme.MUTED)
                empty.setMinimumHeight(48)
                self.now_rows.addWidget(empty)

    def set(self, name: str, **change) -> None:
        from sprigcast import community

        try:
            community.set_queue(name, **change)
        except ValueError as exc:
            self.say.emit(str(exc), True)
        self.refresh()

    def pause_all(self) -> None:
        from sprigcast import community

        every = community.queues()
        on = not (every and all(q["paused"] for q in every))
        community.pause_all(on)
        self.refresh()

    def add(self) -> None:
        from sprigcast import community
        from sprigcast.app.card import ask_text

        name, ok = ask_text(self, tr("New Queue"), tr("Name"), primary=tr("Add"), placeholder=tr("Sounds"))
        if not ok:
            return
        try:
            community.add_queue(name)
        except ValueError as exc:
            self.say.emit(str(exc), True)
            return
        self.refresh()

    def remove(self, name: str) -> None:
        from sprigcast import community
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Remove Queue"), tr("Remove {name}? Plugins that picked it use Redemptions.",
                                                     name=name), tr("Remove"), tr("Keep")):
            return
        try:
            community.remove_queue(name)
        except ValueError as exc:
            self.say.emit(str(exc), True)
        self.refresh()


# The page ------------------------------------------------------------------------------------------------------


class RewardsPage(QWidget):
    """The head (Find a Reward + Add on Twitch/Kick, Shop On on Points Shop, Pause All on Queues, the four tabs);
    the foot's New Folder and Refresh (Twitch/Kick) or Say Yes or No in Chat (Points Shop)."""

    waiting = Signal(int)
    said = Signal(str, bool)

    def __init__(self, run: Callable, collection: Callable[[], Any], parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.page = ModPage("Rewards")
        box.addWidget(self.page)
        head = self.page.head
        self.find_text = QLineEdit()
        self.find_text.setPlaceholderText(tt("Find a Reward"))
        self.find_text.setClearButtonEnabled(True)
        from PySide6.QtWidgets import QLineEdit as _Line

        from sprigcast.app import icons

        self.find_text.addAction(icons.icon("search", theme.MUTED, 16), _Line.ActionPosition.LeadingPosition)
        a11y.name_field(self.find_text)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.find_text.setFixedHeight(32)
        self.find_text.setMinimumWidth(110)  # (Petal 01-02) it gives way first: French's tabs ran out of their bar
        self.find_text.setMaximumWidth(200)
        from sprigcast.app.settings_dialog import FIELD_STYLE

        self.find_text.setStyleSheet(FIELD_STYLE.replace("padding: 6px 12px", "padding: 4px 8px"))
        self.find_text.textChanged.connect(self._find)
        head.addWidget(self.find_text)
        self.shop_words = words(tt("Shop On"), 14, 800, theme.TEXT_BRIGHT)
        head.addWidget(self.shop_words)
        self.shop_on = Switch()
        self.shop_on.setAccessibleName(tr("Shop On"))
        self.shop_on.toggled.connect(self._shop_turned)
        head.addWidget(self.shop_on)
        self.pause = button("Pause All", height=32)
        head.addWidget(self.pause)
        last = str(QSettings().value(SUB, "twitch") or "twitch")
        # (user 12-30) Twitch and Kick only while signed in there; signed in to YouTube alone: the shop and queues
        from sprigcast.app import shown_places

        gone = shown_places.hidden()
        mine = [k for k, _n in TABS if k not in gone]
        self.tabs = Segmented([(k, tt(n)) for k, n in TABS], last if last in mine else mine[0])
        shown_places.show_mine(self.tabs.buttons, gone)
        self.tabs.picked.connect(self._picked)
        self.tabs.setSizePolicy(QSizePolicy.Policy.Minimum, self.tabs.sizePolicy().verticalPolicy())
        head.addWidget(self.tabs)
        self.add = button("+ Add", "good", height=32)
        self.add.clicked.connect(self._add)
        head.addWidget(self.add)
        self.stack = QStackedWidget()
        self.page.well.addWidget(self.stack, 1)
        self.places = {p: PlatformTab(p, run, collection) for p in ("twitch", "kick")}
        for tab in self.places.values():
            tab.say.connect(self.said)
            tab.out_changed.connect(lambda _out: self._picked(self.tabs.value()))
            self.stack.addWidget(tab)
        self.shop = ShopTab()
        self.shop.waiting_changed.connect(self.waiting)
        self.stack.addWidget(self.shop)
        self.queues = QueuesTab()
        self.queues.say.connect(self.said)
        self.pause.clicked.connect(self.queues.pause_all)
        self.stack.addWidget(self.queues)
        folder = button("New Folder", height=34)
        folder.clicked.connect(lambda: self._place_tab().new_folder())
        again = button("Refresh", height=34)
        again.clicked.connect(lambda: self._place_tab().load())
        say_words = words(tt("Say Yes or No in Chat"), 14, 800, theme.TEXT_BRIGHT)
        self.say_switch = Switch()
        self.say_switch.setAccessibleName(tr("Say Yes or No in Chat"))
        self.say_switch.toggled.connect(self._say_turned)
        self.place_foot = [folder, again]
        self.shop_foot = [say_words, self.say_switch]
        self.foot_widgets = [*self.place_foot, *self.shop_foot]
        self._picked(self.tabs.value())

    def _place_tab(self) -> PlatformTab:
        return self.places.get(self.tabs.value(), self.places["twitch"])

    def _picked(self, tab: str) -> None:
        from sprigcast import viewer_requests

        QSettings().setValue(SUB, tab)
        place = tab in self.places
        self.stack.setCurrentWidget(self.places[tab] if place else self.shop if tab == "shop" else self.queues)
        # (Petal, 01-02; row 17 in Chat as in Tools > Rewards) signed out of Twitch, or Kick rewards off: no list,
        # so no tools for one either, only the Sign In line
        place = place and not self.places[tab].signed_out()
        self.find_text.setVisible(place)
        self.add.setVisible(place)
        self.shop_words.setVisible(tab == "shop")
        self.shop_on.setVisible(tab == "shop")
        self.pause.setVisible(tab == "queues")
        data = viewer_requests.load()
        for switch, value in ((self.shop_on, data.get("enabled")), (self.say_switch, data.get("say", True))):
            switch.blockSignals(True)
            switch.setChecked(bool(value))
            switch.blockSignals(False)
        for widgets, shown in ((self.place_foot, place), (self.shop_foot, tab == "shop")):
            for widget in widgets:
                widget.setProperty("tabHidden", not shown)
                if self.isVisible():
                    widget.setVisible(shown)

    def _find(self, text: str) -> None:
        for tab in self.places.values():
            tab.find_text = text.strip()
        self._place_tab().fill()

    def _add(self) -> None:
        self._place_tab().edit(None)

    def _shop_turned(self, on: bool) -> None:
        from sprigcast import viewer_requests

        viewer_requests.set_settings(enabled=bool(on))

    def _say_turned(self, on: bool) -> None:
        from sprigcast import viewer_requests

        viewer_requests.set_settings(say=bool(on))


def waiting_count() -> int:
    """How many shop buys wait for the streamer (the amber badge on Rewards in the menu)."""
    try:
        from sprigcast import viewer_requests

        return len(viewer_requests.waiting())
    except Exception:  # noqa: BLE001 - no file yet
        return 0
