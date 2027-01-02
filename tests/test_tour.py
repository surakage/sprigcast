"""The tour with Pip: offered once at the first start, lights up each spot, waits on its "try it" stops."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture()
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("TourTest")
    QSettings().clear()
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    w.resize(1366, 728)
    w.show()
    app.processEvents()
    yield w
    w.close()
    QSettings().clear()


def _settle():
    from PySide6.QtWidgets import QApplication

    for _ in range(5):
        QApplication.processEvents()


def test_every_stop_says_where_it_is_and_the_estimate_counts_try_it_stops_longer():
    from sprigcast.app import tour

    every = tour.stops()
    assert {s.area for s in every} >= {"Live", "Build", "Settings", "Menus"}
    tries = [s for s in every if s.done is not None]
    # make a bloom, open its sprig, add a camera, add a screen; (user 2026-12-20) make a sprig, fill it, put it in
    # your blooms, add an audio file, put your bloom on air; (user 2026-12-20 "how to create a command, how to create a
    # reward, how to create timed messages") the Tools ones, said inside their windows
    assert [s.title for s in tries] == ["Make a bloom", "Open a group", "Add your camera", "Add your screen",
                                        "Make a sprig", "Fill your sprig", "Put it in your blooms",
                                        "Add an audio file", "On air and off air", "Make a reward",
                                        "Make a command", "Add a timed message", "Put an app in a channel"]
    assert [s.inside for s in tries[-4:]] == ["rewards", "chat_bot/commands", "chat_bot/timed", "sound/split"]
    n = len(tries)
    assert tour.minutes(every) == round(((len(every) - n) * tour.PLAIN_S + n * tour.TRY_S) / 60)
    assert all(s.text and s.title for s in every)


def test_the_tour_is_offered_once_and_never_again(window, monkeypatch):
    from sprigcast.app import tour

    asked = []
    monkeypatch.setattr(tour, "ask", lambda w: asked.append(True) or False)
    tour.offer(window)
    tour.offer(window)
    assert asked == [True]
    assert any(a.text() == "Take the Tour with Pip" for m in window.menuBar().actions() if m.menu()
               for a in m.menu().actions())


def test_a_stop_lights_up_its_spot_and_a_try_it_stop_waits(window):
    from sprigcast.app import tour

    stops = [s for s in tour.stops() if s.settings is None]
    t = tour.start(window, full=True)
    t.stops = stops
    t._go(next(i for i, s in enumerate(stops) if s.title == "Go live"))
    _settle()
    live = window.live_side.live
    spot = t.shade.hole
    assert window.mode == "live" and spot is not None
    assert spot.contains(live.mapTo(window, live.rect().center()))
    assert window.rect().contains(t.card.geometry())  # the card stays inside the window
    assert t.card.next.isEnabled() and not t.card.skip.isVisible()

    at = next(i for i, s in enumerate(stops) if s.title == "Add your camera")
    t._go(at)
    _settle()
    assert window.mode == "build" and not t.card.next.isEnabled() and t.card.skip.isVisible()
    scene = window.collection.scene(window.selected_scene_id)
    from sprigcast.core.scene import SceneItem, SourceConfig

    window.collection.sources.append(SourceConfig(id="cam-new", kind="camera", name="Cam"))
    scene.items.append(SceneItem(source="cam-new"))
    t._look()
    assert t.card.next.isEnabled()  # done: Next lights up
    t.card.next.click()
    assert t.at == at + 1

    t.end()
    _settle()
    assert t.card is None and t.shade is None  # nothing left over the window


def test_the_menus_are_lit_up_in_the_menu_bar(window):
    from sprigcast.app import tour

    from PySide6.QtWidgets import QWidget

    menus = [s for s in tour.stops() if s.area == "Menus"]
    t = tour.Tour(window, menus)
    t.start()
    _settle()
    chip = window.findChild(QWidget, "shelfChip")  # (V1) Gardens lights the header's garden and path chip
    if chip is not None and chip.isVisible():
        assert t.shade.hole is not None and t.shade.hole.contains(chip.mapTo(window, chip.rect().center()))
    t.end()
    t = tour.Tour(window, [s for s in menus if s.title in ("Tools", "Help")])
    t.start()
    _settle()
    bar = window.menuBar()
    if bar.isVisible():  # a Mac keeps its menu bar
        assert t.shade.hole is not None and t.shade.hole.top() <= bar.height()
    else:  # elsewhere the menus are behind the header's menu button (Version 1): shown open, the way there
        assert len(t.opened) == 2  # (user 2026-12-08) the button's list and the Tools menu beside it
        listed, opened = t.opened
        assert t.shade.hole is not None and t.shade.hole.contains(opened.geometry().center())
        assert opened.geometry().right() < listed.geometry().left()  # opens to the left, as the real one
    t.end()


def test_the_phone_and_search_stops_show_all_their_words(window):
    """Phone Camera and Android Screen are part of the basic set-up; each stop's card is as tall as its words
    (Your phone's last line was cut off)."""
    from sprigcast.app import tour

    stops = [s for s in tour.stops() if s.settings is None]
    titles = [s.title for s in stops]
    assert "Your phone" in titles and "Search" in titles
    t = tour.start(window, full=True)
    t.stops = stops
    for title in ("Your phone", "Blooms, sprigs and groups", "Sprigs and plugins", "Search"):
        t._go(titles.index(title))
        _settle()
        text = t.card.text
        assert text.height() >= text.heightForWidth(text.width())
    t.end()
    _settle()


def test_the_tour_covers_blooms_sprigs_leaves_and_the_new_tools(window):
    """(user 2026-12-08) the tour covers the main points: blooms, sprigs, leaves, the new tools and the V1 areas."""
    from sprigcast.app import tour
    from sprigcast.app.library import PART_ROOT

    stops = tour.stops()
    titles = [s.title for s in stops]
    for title in ("Blooms, sprigs and groups", "Sprigs and groups", "Its Card, Place and Crop", "Sprigs and plugins",
                  "Chat and Activity", "Rewards", "Chat Bot", "Timed messages", "App Split", "Make a sprig",
                  "Put it in your blooms", "Add an audio file", "On air and off air"):
        assert title in titles
    t = tour.Tour(window, stops)
    t._go(titles.index("Sprigs and plugins"))
    _settle()
    assert window.library.tab == PART_ROOT  # the stop opens the Sprigs tab and lights it up
    assert t._spot() is not None
    t._go(titles.index("Sprigs and groups"))
    _settle()
    assert window.library.tab == ""  # back on Blooms for the leaves
    assert t._spot() is not None
    t.end()


def test_a_mac_shows_its_menus_once(tmp_path, monkeypatch):
    """(user 2026-12-08) on a Mac the menus are in the Mac's own menu bar only: no menu button in the window."""
    import sys

    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("TourTestMac")
    QSettings().clear()
    from sprigcast.app import main_window as mw
    from sprigcast.app.main import load_collection

    monkeypatch.setattr(mw.sys, "platform", "darwin")
    w = mw.MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    w.show()
    app.processEvents()
    try:
        assert not w.menu_button.isVisible()
        assert w.palette_button.isVisible() and w.settings_button.isVisible()
    finally:
        w.close()
        QSettings().clear()


def test_on_a_mac_the_tour_says_mac_keys_and_shows_the_menus_from_the_top(window, monkeypatch):
    """(user 2026-12-09) the tour fits each system: ⌘ keys and the Mac's menu bar on a Mac, Ctrl and ☰ elsewhere."""
    import sys

    from sprigcast.app import tour

    every = {s.title: s for s in tour.stops()}
    assert "Ctrl+K" in every["Search"].text and "☰" in every["Tools"].text
    monkeypatch.setattr(sys, "platform", "darwin")
    mac = {s.title: s for s in tour.stops()}
    assert "Ctrl" not in mac["Search"].text and "⌘" in mac["Search"].text
    assert "⌘" in mac["The canvas"].text and "Mac" in mac["Record"].text
    assert "menu bar at the top of your screen" in mac["Tools"].text
    t = tour.Tour(window, [mac["Chat Bot"]])
    t.start()
    _settle()
    assert len(t.opened) == 2  # the Tools menu, hanging from the top of the window, and its Chat group
    assert t.shade.hole is not None and t.shade.hole.contains(t.opened[-1].geometry().center())
    t.end()


def test_tools_stops_open_their_window_and_wait_for_the_work(window, monkeypatch):
    """(user 2026-12-20) Make a command: Chat Bot opens on Commands, the card is said inside it, and Next waits
    until a command is there; closing the window by hand brings the card back to the main window."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtTest import QTest

    from sprigcast import chat_bot
    from sprigcast.app import tour
    from sprigcast.app.chat_window import ChatWindow, page_for

    monkeypatch.setattr(chat_bot, "save", lambda data: data, raising=False)
    opened = []

    def open_chat_bot(page="commands"):  # shown, not modal: the test goes on while it's open (the one Chat window)
        opened.append(ChatWindow(page_for(page)[0], window))
        opened[-1].show()

    monkeypatch.setattr(window, "open_chat_bot", open_chat_bot)

    def wait_for(test, ms=3000):
        for _ in range(ms // 25):
            if test():
                return
            QTest.qWait(25)

    walk = tour.Tour(window)
    at = next(i for i, s in enumerate(walk.stops) if s.title == "Make a command")
    walk._go(at)
    wait_for(lambda: walk.tool_window() is not None and walk.host is walk.tool_window(), 3000)
    bot = walk.tool_window()
    assert isinstance(bot, ChatWindow) and walk.host is bot
    assert not walk.card.next.isEnabled()
    # (user 2026-12-20 "pip is blocking") the card never sits on the + it points at
    lit = walk.shade.hole
    assert lit is not None
    lit = QRect(bot.mapToGlobal(lit.topLeft()), lit.size())
    card = walk.card.geometry() if walk.card.isWindow() else QRect(walk.card.mapToGlobal(QPoint(0, 0)), walk.card.size())
    assert not card.intersects(lit)
    bot.data["commands"].append({"name": "!discord", "aliases": [], "enabled": True})
    walk._look()
    assert walk.card.next.isEnabled()
    bot.reject()
    wait_for(lambda: walk.host is window, 2000)
    assert walk.host is window
    walk.end()


def test_a_try_stop_that_cant_be_done_here_is_only_explained(window, monkeypatch):
    """(user 2026-12-20 "if a user does not have it available pip will just explain and not do an hands on"):
    not signed in to Twitch and no Kick Rewards: Make a reward just says how, opens nothing and waits for nothing."""
    from sprigcast.app import tour

    from dataclasses import replace

    walk = tour.Tour(window)
    at = next(i for i, s in enumerate(walk._asked) if s.title == "Make a reward")

    walk._asked[at] = replace(walk._asked[at], can=lambda t: False)
    walk._go(at)
    said = walk.stops[at]
    assert said.done is None and said.inside is None and said.text.startswith("Once you sign in")
    assert walk.host is window and walk.tool_window("rewards") is None
    assert walk.card.next.isEnabled() and not walk.card.skip.isVisible()
    walk.end()


def test_the_card_keeps_off_a_tall_plugins_list(window):
    """(Lichen, 0.7 builds 1 and 2, Ubuntu 1085 x 675) with many plugins the Plugins list runs the window's height:
    a narrower card sits beside it instead of over its top right."""
    from sprigcast.app import tour

    names = [f"Plugin {n}" for n in range(18)]
    window._plugin_entries = lambda: ([(n, f"k{i}") for i, n in enumerate(names)],
                                      {f"k{i}": "" for i in range(len(names))})
    window.resize(1085, 675)
    _settle()
    stops = tour.stops()
    t = tour.Tour(window, stops)
    t._go([s.title for s in stops].index("Sprigs and plugins"))
    _settle()
    t._place()
    card = t.card.geometry()
    assert t.opened and not any(card.intersects(m.geometry()) for m in t.opened)
    assert t.card.width() >= t.card.least_width()
    t.end()


def test_every_stop_still_finds_what_it_points_at(window):
    """(user 2026-12-25 "automatically update pip to match anything that changes and locations") a UI change that
    moves, renames or takes away what a stop lights up, the menus it draws open, the entries it rings, the Settings
    page or the Tools window page it is said on fails here, so the tour is updated in the same change and ships
    right with every build. A stop that only finds its spot once something is set up is set up first."""
    from sprigcast.app import tour
    from sprigcast.app.chat_window import PAGES as CHAT_PAGES
    from sprigcast.app.settings_window import TABS
    from sprigcast.app.sound_window import SoundWindow

    pages = {"chat_bot": {p[0] for p in CHAT_PAGES if isinstance(p, tuple)}, "rewards": {""},
             "sound": {p[0] for p in SoundWindow.PAGES if isinstance(p, tuple)}}
    stops = tour.stops()
    t = tour.Tour(window, stops)
    missing = []
    for at, stop in enumerate(stops):
        name = f"{at + 1} {stop.title}"
        if stop.settings is not None:
            if stop.settings.partition("/")[0] not in TABS:
                missing.append(f"{name}: no Settings page {stop.settings!r}")
            continue
        if stop.inside is not None:
            kind, _, page = stop.inside.partition("/")
            if kind not in tour.TOOL_WINDOWS or page not in pages.get(kind, set()):
                missing.append(f"{name}: no Tools window page {stop.inside!r}")
            continue
        t._go(at)
        _settle()
        if stop.target is not None and stop.target(t) is None:
            missing.append(f"{name}: nothing to light up")
        if stop.opens is not None:
            opens = stop.opens(t)
            pictures = tour._menu_path(opens, stop.path, stop.ring) if opens is not None else []
            if len(pictures) != len(stop.path) + 1:
                missing.append(f"{name}: the way through {stop.path!r} isn't in the menu any more")
                continue
            menu = opens.menu
            for step in stop.path:
                menu = next(a.menu() for a in menu.actions() if a.menu() is not None
                            and tour._plain(a.text()) == tour._plain(tour.tr(step)))
            there = {tour._plain(a.text()) for a in menu.actions() if a.text()}
            for entry in stop.ring:
                if tour._plain(tour.tr(entry)) not in there:
                    missing.append(f"{name}: {entry!r} isn't in the menu")
    t.end()
    # (Petal's picks 2027-01-02) the short tour is made of these same stops: each of its steps is still there
    from sprigcast.core import systems

    short = tour.short_stops()
    wanted = [pair for pair in tour.SHORT if systems.has("screen_capture") or pair[1] != "Add your screen"]
    if [(s.area, s.title) for s in short[:-1]] != wanted or short[-1].title != stops[-1].title:
        missing.append(f"short tour: {[s.title for s in short]} isn't {[p[1] for p in wanted]} and the last card")
    for stop in stops:  # the short tour says a stop's opening: the start of its own text, never a text of its own
        if stop.lead and not stop.text.startswith(stop.lead):
            missing.append(f"{stop.title}: its short-tour opening isn't how its text starts")
    assert not missing, "Pip's tour points at things that moved; update src/sprigcast/app/tour.py:\n" + "\n".join(missing)


def test_a_click_takes_the_drawn_menus_away_and_plain_stops_keep_clicks(window):
    """(Lichen, 0.7 build 4) clicks went through the dimmed window, and the menus the tour drew stayed over the
    next tab. On a plain stop only the lit spot takes clicks; a click outside Pip's card takes drawn menus away."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import tour

    stops = tour.stops()
    t = tour.Tour(window, stops)
    t._go([s.title for s in stops].index("Go live"))
    _settle()
    assert not t.shade.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    hole = t.shade.hole
    assert t.shade.mask().contains(hole.topLeft() + (hole.bottomRight() - hole.topLeft()) / 2) is False
    assert t.shade.mask().contains(window.rect().bottomLeft() + type(hole.topLeft())(4, -4))
    t._go([s.title for s in stops].index("Tools"))
    _settle()
    if not t.opened:  # a Mac's own menu bar: nothing drawn here
        t.end()
        return
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window, press)
    _settle()
    assert t.opened == []
    t._go([s.title for s in stops].index("Make a bloom"))  # a try-it stop: clicks go through
    _settle()
    assert t.shade.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    t.end()


def test_keys_move_the_tour_and_a_bloom_opens_its_sprig_for_add_a_leaf(window):
    """(Dew, 0.7 build 5) arrows and Enter did nothing; "the green + beside Leaves" lit the + beside Sprigs while a
    bloom was open; Make a reward counted Twitch's list coming in as a reward made."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.app import tour

    stops = tour.stops()
    titles = [s.title for s in stops]
    t = tour.Tour(window, stops)
    t._go(titles.index("Go live"))
    _settle()
    QTest.keyClick(t.card, Qt.Key.Key_Right)
    _settle()
    assert t.at == titles.index("Go live") + 1
    QTest.keyClick(t.card, Qt.Key.Key_Left)
    _settle()
    assert t.at == titles.index("Go live")
    t.card.next.setFocus()
    QTest.keyClick(t.card.next, Qt.Key.Key_Return)
    _settle()
    assert t.at == titles.index("Go live") + 1

    window._set_mode("build")
    blooms = [s for s in window.collection.scenes if s.kind == "show"]
    window.selected_scene_id = blooms[0].id
    window._refresh_scenes()
    window._refresh_sources()
    _settle()
    t._go(titles.index("Add your camera"))
    _settle()
    # (Petal left-column-final) Add under the bloom: the bloom stays open and its Add row lights up
    assert window._scene().kind == "show"
    assert t._spot() is not None

    seen = {"lists": {}, "place": "twitch"}
    t.tool_window = lambda: type("Rewards", (), seen)()
    made = tour._grew(tour._own_rewards, "rewards")
    t.at_start["rewards"] = tour._own_rewards(t)  # None: the list hasn't come back yet
    assert not made(t)
    seen["lists"] = {"twitch": [type("R", (), {"ours": True, "id": "a"})()] * 3}
    assert not made(t), "the list coming in isn't a reward made"
    seen["lists"] = {"twitch": [type("R", (), {"ours": True, "id": "a"})()] * 4}
    assert made(t)
    t.end()


def test_dews_build6_finds_add_row_unfolds_a_made_sprig_only_and_keys_anywhere(window):
    """(Dew, 0.7 build 6) a folded bloom still lights its Add row; Fill your sprig and Put it in your blooms only use
    a sprig made on this tour (skipped: said, nothing opened, nothing done); Its Card picks a thing with a card;
    the card's keys work with the focus elsewhere."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.app import tour
    from sprigcast.app.library import ROLE_OPEN, ROLE_ROW

    stops = tour.stops()
    titles = [s.title for s in stops]
    t = tour.Tour(window, stops)
    t.start()
    window._set_mode("build")
    blooms = [s for s in window.collection.scenes if s.kind == "show"]
    window.selected_scene_id = blooms[0].id
    window._refresh_scenes()
    window._refresh_sources()
    _settle()
    tree = window.scene_tree
    todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while todo:
        row = todo.pop(0)
        if row.data(0, ROLE_ROW) == "bloom" and row.data(0, ROLE_OPEN):
            row.setExpanded(False)
        todo.extend(row.child(i) for i in range(row.childCount()))
    t._go(titles.index("Add your camera"))
    _settle()
    assert t._spot() is not None, "the folded bloom is unfolded and its Add row lit"

    shown = window.selected_scene_id
    t._go(titles.index("Fill your sprig"))
    _settle()
    assert t.stops[t.at].done is None, "no sprig made on this tour: only said"
    assert window.selected_scene_id == shown, "no real sprig was opened as the new one"
    t._go(titles.index("Put it in your blooms"))
    _settle()
    assert t.stops[t.at].done is None

    t._go(titles.index("Its Card, Place and Crop"))
    _settle()
    item = window._item()
    if item is not None:
        source = window.collection.source(item.source)
        assert window.collection.part_of(source) is None, "a group has no card of its own"

    t._go(titles.index("Go live"))
    _settle()
    window.setFocus()
    QTest.keyClick(window, Qt.Key.Key_Right)
    _settle()
    assert t.at == titles.index("Go live") + 1
    t.end()


def test_make_a_sprig_keeps_the_one_made_for_fill_and_put_it_in(window):
    from sprigcast.app import tour

    stops = tour.stops()
    titles = [s.title for s in stops]
    t = tour.Tour(window, stops)
    t.start()
    make = stops[titles.index("Make a sprig")]
    t._go(titles.index("Make a sprig"))
    _settle()
    assert not make.done(t)
    from sprigcast.core.scene import Scene

    collection = window.collection
    part = Scene(id=collection.new_id("part"), name="My Camera", canvas=collection.scenes[0].canvas, kind="part")
    collection.scenes.append(part)
    assert make.done(t) and t.made_sprig == part.id
    t._go(titles.index("Fill your sprig"))
    _settle()
    assert t.stops[t.at].done is not None
    assert window.selected_scene_id == part.id
    t.end()


def test_dews_build18_finds_esc_leaves_end_goes_back_and_enter_never_goes_live(window, monkeypatch):
    """(Dew, build 18) started in Build, End Tour left you on Live; Esc did nothing; a stray Enter on the Go live
    step is risky; Record's card was about 90 words; Blooms said "Your scenes"."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.app import tour

    stops = tour.stops()
    titles = [s.title for s in stops]
    record = stops[titles.index("Record")].text
    assert len(record.split()) <= 35 and "Trim and Export" in record
    assert not stops[titles.index("Blooms")].text.startswith("Your scenes")

    window._set_mode("build")
    t = tour.Tour(window, stops)
    t.start()
    _settle()
    assert window.mode == "live"
    t.end()
    _settle()
    assert window.mode == "build"

    window._set_mode("build")
    t = tour.Tour(window, tour.stops())
    t.start()
    _settle()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    _settle()
    assert t.at == -1 and window.mode == "build"

    t = tour.Tour(window, tour.stops())
    t.start()
    t._go(titles.index("Go live"))
    _settle()
    pressed = []
    monkeypatch.setattr(window.live_side.live, "click", lambda *a: pressed.append(1))
    window.live_side.live.clicked.connect(lambda *a: pressed.append(1))
    window.live_side.live.setFocus()
    QTest.keyClick(window.live_side.live, Qt.Key.Key_Return)
    _settle()
    assert not pressed and t.at == titles.index("Go live") + 1
    t.end()


def test_the_tour_button_opens_the_short_tour_and_its_last_card_offers_the_full_one(window):
    """(Petal's picks 2027-01-02 part 5, user "Yes to all") 8 steps from the full tour's own, Done and Full Tour."""
    from sprigcast.app import tour

    t = tour.start(window)
    _settle()
    assert t.short and t.stops[0].title == "Live and Build" and t.card.where.text().endswith(f"OF {len(t.stops) - 1}")
    t._go(len(t.stops) - 1)
    _settle()
    assert t.card.full.isVisible() and t.card.next.text() == "Done"
    t.card.full.click()
    _settle()
    full = window._tour
    assert full is not t and not full.short and len(full.stops) == len(tour.stops())
    full._go(len(full.stops) - 1)
    _settle()
    assert not full.card.full.isVisible()
    full.end()
    _settle()
