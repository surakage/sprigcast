"""Tools › Twitch Extension (0.7, Petal's ext-* mockups): three steps, then Paired + It Shows + What Viewers See."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sprigcast import extension_link as ext


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _settle():
    import time

    app = _app()
    end = time.time() + 0.3
    while time.time() < end:  # a page made in a shown window is shown on the next turn of the loop
        app.processEvents()
        time.sleep(0.01)


def _main(kinds=()):
    from PySide6.QtWidgets import QWidget

    from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

    main = QWidget()
    main.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                      sources=[SourceConfig(id=k, kind=k, name=k) for k in kinds])
    return main


def _link(monkeypatch, auth=""):
    link = ext.Link()
    monkeypatch.setattr(ext, "LINK", link)
    monkeypatch.setattr(link, "auth", lambda: auth)
    # no real calls to the helper: with a made-up key it answers 401 and the link turns "not connected" mid-test
    monkeypatch.setattr(ext, "_post", lambda *a, **k: {})
    link.status = "connected" if auth else "not connected: get a code from the extension's setup page"
    return link


def _bot(monkeypatch, points=False, commands=False, board=()):
    from sprigcast import chat_bot

    data = {"enabled": True, "points": {"enabled": points, "places": ["twitch"], "name": "Leaves"},
            "commands": [{"name": "discord", "reply": "Join us", "places": ["twitch"], "enabled": True,
                          "who": "everyone"}] if commands else []}
    monkeypatch.setattr(chat_bot, "load", lambda: data)
    monkeypatch.setattr(chat_bot, "leaders", lambda period="month", count=10: [
        {"key": f"twitch:{i}", "name": n, "score": s, "points": 0} for i, (n, s) in enumerate(board)][:count])


def test_not_paired_shows_the_three_steps_and_opens_once(monkeypatch):
    _app()
    _link(monkeypatch)
    _bot(monkeypatch)
    from sprigcast.app.extension_window import open_twitch_extension

    main = _main()
    window = open_twitch_extension(main)
    window._show("link")
    _settle()
    assert window.state_chip.text().endswith("Not Connected")
    assert window.steps.isVisibleTo(window) and not window.paired_row.isVisibleTo(window)
    assert window.card.code_row.isVisibleTo(window)
    assert open_twitch_extension(main) is window
    window.close()


def test_it_shows_only_what_is_really_sent(monkeypatch):
    _app()
    _bot(monkeypatch, points=True, commands=True, board=[("CozyFern", 12480)])
    from sprigcast.app.extension_window import shown_parts, top_points

    tabs = [p[2] for p in shown_parts(_main(("chat_walkers", "text", "chat_walkers", "break_guard")).collection)]
    # each plugin once; a text leaf has no tab; (Heather PR 2621) four tabs, Walker Wins beside the walkers
    assert tabs == ["Critters › Partner And Moves", "Home › Boards", "Home › On Stream Now", "Home › Chat Commands",
                    "Home › Boards"]
    from sprigcast.app import extension_window

    assert [extension_window.group_of(t) for t in tabs] == ["Critters", "Home", "Home", "Home", "Home"]
    assert "PerksCard" in [cls for *_rest, cls in extension_window.EXTRA_PAGES]
    # (Heather PR 2621) the four tabs along the bottom are always there
    four = [("Home", "Home"), ("Play", "Play"), ("Shop", "Shop"), ("Critters", "Critters")]
    assert extension_window.tab_words([]) == four == extension_window.tab_words([("", "", "Critters › Critter Dex", "")])
    assert top_points() == [("CozyFern", 12480)]
    _bot(monkeypatch)
    assert shown_parts(_main().collection) == [] and top_points() == []  # points off: no board, nothing made up


def test_paired_shows_disconnect_and_it_shows(monkeypatch):
    _app()
    _link(monkeypatch, auth="123.key")
    _bot(monkeypatch, commands=True)
    from sprigcast.app.extension_window import ExtensionWindow

    window = ExtensionWindow(_main(("critter_catch",)))
    window.show()
    window._show("link")
    _settle()
    window._shown()
    assert window.state_chip.text().endswith("Connected") and window.paired_row.isVisibleTo(window)
    assert not window.steps.isVisibleTo(window) and window.shows.isVisibleTo(window)
    assert window.shows_box.count() == 3  # Critter Catch (its Dex and its Basket button) and Commands
    window.close()


def test_new_kinds_get_their_rows(monkeypatch):
    """(Heather 12-23) Mallow's games and the points games' Biggest Wins board; a kind without words still shows."""
    _app()
    _bot(monkeypatch, points=True)
    from sprigcast import chat_bot
    from sprigcast.app import extension_window

    monkeypatch.setattr(ext, "KINDS", (*ext.KINDS, "picture_peek", "brand_new_game"))
    parts = extension_window.shown_parts(_main(("picture_peek", "brand_new_game")).collection)
    assert parts[0][1] == "Leaves won guessing the hidden picture" and parts[0][2:] == ("Home › Boards", "picture")
    assert parts[1][1] == "Shown in the extension while it's on" and parts[1][3] == "plug"
    data = chat_bot.load()
    data["games"] = {"enabled": True}
    assert ("Biggest Wins", "This month's biggest points-game wins, by name", "Home › Boards", "cup") in \
        extension_window.shown_parts(_main().collection)


def test_fishing_book_row_and_memes_only_with_pictures(monkeypatch):
    """(Heather PR 2383) Pond Cast's Fish page under You; Critter Memes' row only when the extension shows its tab."""
    import types

    _app()
    _bot(monkeypatch)
    from sprigcast.app import extension_window

    monkeypatch.setattr(ext, "KINDS", (*ext.KINDS, "pond_cast", "critter_memes"))
    menus = {"pics": []}
    fake = types.SimpleNamespace(menu=lambda s: {"cam": False, "templates": [], "critters": False, **menus})
    monkeypatch.setattr(ext, "_loaded", lambda kind: fake if kind == "critter_memes" else None)
    parts = extension_window.shown_parts(_main(("pond_cast", "critter_memes")).collection)
    assert [p[2] for p in parts] == ["Home › Boards", "Shop › Pond Cast", "Critters › Fishing Book"]
    assert parts[2][0] == "Fishing Book"
    menus["pics"] = [["my:1", "Me"]]
    parts = extension_window.shown_parts(_main(("pond_cast", "critter_memes")).collection)
    assert [p[2] for p in parts] == ["Home › Boards", "Shop › Pond Cast", "Critters › Fishing Book",
                                     "Shop › Critter Memes"]


def test_viewer_requests_are_cards_over_the_same_typed_list(monkeypatch):
    """(Petal's picks 2027-01-02, user "Yes to all") each request is a card; the same "name, price" list is saved."""
    from sprigcast import viewer_requests
    from sprigcast.app import extension_card as cards

    _app()
    _bot(monkeypatch, points=True)
    typed = "Sing a song, 1,000\nSing, dance, and twirl, 250\nRead chat aloud\nTop 10, 0\nHydrate now 50"
    data = {"enabled": True, "say": False, "list": typed, "waiting": [], "shop": []}
    saved = []
    monkeypatch.setattr(viewer_requests, "load", lambda: data)
    monkeypatch.setattr(viewer_requests, "set_settings", lambda on, text, say: saved.append((on, text, say)))
    # old lists open as cards with nothing lost: a comma in a name stays, a line with no price keeps its card
    assert cards.request_cards(typed) == [("Sing a song", "1000"), ("Sing, dance, and twirl", "250"),
                                          ("Read chat aloud", ""), ("Top 10", "0"), ("Hydrate now", "50")]
    assert viewer_requests.parse(cards.request_lines(cards.request_cards(typed))) == viewer_requests.parse(typed)
    assert cards.request_lines([("Top 10", "")]) == "Top 10, 0"  # not read back as "Top" for 10
    card = cards.RequestsCard()
    assert [t.value() for t in card.tiles][2] == ("Read chat aloud", "")
    # (Petal) no price is free, as the typed list always was: a quiet "Free", no red
    assert card.tiles[2].price.placeholderText() and "border" not in card.tiles[2].price.styleSheet()
    assert viewer_requests.parse("Sing a song, 1,000")[0] == {"id": "sing-a-song", "name": "Sing a song", "cost": 1000}
    assert card.tiles[0].price.text() == "1,000" and not card.save_button.isEnabled()
    card._remove(card.tiles[0])  # gone at once, Undo until Save
    assert len(card.tiles) == 4 and card.undo_button.isVisibleTo(card) and card.save_button.isEnabled()
    card._undo()
    assert card.tiles[0].value() == ("Sing a song", "1000") and not card.save_button.isEnabled()
    card._add()  # a card with no name holds Save back, its name box in red
    card.tiles[-1].price.setText("10")
    assert "border" in card.tiles[-1].name.styleSheet() and not card.save_button.isEnabled()
    card._remove(card.tiles[-1])
    card.tiles[2].price.setText("75")
    assert card.save_button.isEnabled()
    card._save()
    assert saved[-1] == (True, "Sing a song, 1000\nSing, dance, and twirl, 250\nRead chat aloud, 75\nTop 10, 0\n"
                               "Hydrate now, 50", False)


def test_viewer_requests_stop_at_thirty_and_say_when_the_points_shop_is_used(monkeypatch):
    from sprigcast import viewer_requests
    from sprigcast.app import extension_card as cards

    _app()
    _bot(monkeypatch, points=True)
    data = {"enabled": True, "say": True, "list": "\n".join(f"Thing {n}, {n}" for n in range(1, 31)), "waiting": [],
            "shop": []}
    monkeypatch.setattr(viewer_requests, "load", lambda: data)
    card = cards.RequestsCard()
    assert len(card.tiles) == viewer_requests.LIST_MOST and not card.add_button.isEnabled()
    card._add()
    assert len(card.tiles) == viewer_requests.LIST_MOST
    data["list"] = ""
    card.refresh()
    assert not card.tiles and card.empty_add.isVisibleTo(card) and not card.add_button.isVisibleTo(card)
    assert card.badge.text() == ""  # on but empty: not "Off"
    data["shop"] = [viewer_requests.tidy_item({"name": "Hat"})]
    data["list"] = "Sing a song, 1000"
    card.refresh()
    assert card.shop_note.isVisibleTo(card) and not card.cards.isEnabled() and not card.add_button.isVisibleTo(card)
