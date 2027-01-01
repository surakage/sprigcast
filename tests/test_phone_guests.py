"""Tools › Phone & Guests (0.7 batch 2): Your Phones, Add a Phone and Guest Link in one rail window."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(devices=(), sessions=(), leaves=()):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import phone_chat_window as pcw
    from sprigcast.control.pairing import Pairing
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    class Server:
        listening, port = True, 4455
        pairing = Pairing(list(devices))

    Server.sessions = list(sessions)
    win = QWidget()
    win.control = Server()
    sources = [SourceConfig(id=i, kind="browser", name=n, settings={"phone": i}) for i, n in leaves]
    win.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=sources,
                                     scenes=[Scene(id="b1", name="Gameplay", canvas="horizontal", kind="show",
                                                   items=[SceneItem(source=i) for i, _ in leaves])])
    win._guest_session = None
    pcw.needs_turning_on = lambda settings: False
    return win


def test_opens_on_add_a_phone_until_one_is_paired_and_the_code_runs_only_there(monkeypatch):
    _app()
    from sprigcast.app import phone_chat_window as pcw
    from sprigcast.app.phone_guests import PhoneGuestsWindow

    saved = pcw.needs_turning_on
    try:
        win = _window()
        w = PhoneGuestsWindow(win, lan_address=lambda: "192.168.1.4")
        assert w.current_page() == "add"
        w._show("add")
        assert win.control.pairing.code and not w.pairer.on_card.isHidden()
        w.open_page("phones")
        assert w.pairer.on_card.isHidden() and not win.control.pairing.code  # no code works while none shows
        w.open_page("add")
        assert win.control.pairing.code
        w.done(0)
        assert not win.control.pairing.code
    finally:
        pcw.needs_turning_on = saved


def test_your_phones_shows_each_phone_connected_first_with_forget_and_used_in():
    _app()
    from PySide6.QtWidgets import QLabel, QPushButton

    from sprigcast.app import phone_chat_window as pcw
    from sprigcast.app.phone_guests import PhoneGuestsWindow
    from sprigcast.control.pairing import Device

    class Here:
        key = "k1"

    saved = pcw.needs_turning_on
    try:
        devices = [Device(id="d1", name="SprigCast Companion", key="k1", added="2026-12-20", feeds="cam1"),
                   Device(id="d2", name="Phone chat", key="k2", added="2026-12-21")]
        win = _window(devices, [Here()], [("cam1", "Phone Camera")])
        w = PhoneGuestsWindow(win, lan_address=lambda: "192.168.1.4")
        assert w.current_page() == "phones"
        w._show("phones")
        page = w._phones_page
        cards = w.cards.phone_cards  # (Petal pc-08/link) a Settings card per phone, the connected one first
        assert cards[0].say.text().startswith("Connected") and cards[0].device_id == "d1"
        assert cards[0].control_row.label.text() == "Control From Anywhere"  # the Companion app only
        assert not hasattr(cards[1], "control_row")  # a phone's browser page: chat only
        chips = [c.text() for c in page.findChildren(QLabel) if c.objectName() == "usedChip"]
        assert chips == ["Phone Camera · Gameplay"]
        forget = [b for b in page.findChildren(QPushButton) if b.objectName() == "forgetPhone"]
        assert len(forget) == 2
        forget[1].click()
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()
        assert [d.id for d in win.control.pairing.devices] == ["d1"]
        w.done(0)
    finally:
        pcw.needs_turning_on = saved


def test_guest_link_card_is_lent_to_the_page_and_given_back(monkeypatch):
    _app()
    from sprigcast.app import co_stream_card, guest
    from sprigcast.app import phone_chat_window as pcw
    from sprigcast.app.phone_guests import PhoneGuestsWindow

    saved = pcw.needs_turning_on
    room = dict(room="abcdefghijklmnop", key="k" * 32, guest_url="https://guest.slothbloom.com/g/abc",
                host_url="https://guest.slothbloom.com/h#x")
    monkeypatch.setattr(guest, "state", lambda s: {"state": "waiting", "words": "Waiting"})
    try:
        win = _window()
        win.start_guest_link = lambda: guest.Session(**room, ask=True)
        w = PhoneGuestsWindow(win, "guest", lan_address=lambda: "192.168.1.4")
        w._show("guest")
        card = win._guest_link_card
        assert card.lent_to is w and card._scroll.widget() is None
        assert co_stream_card.open_guest_link(win) is card and not card.isVisible()  # the page, not a second card
        w.done(0)
        assert card.lent_to is None and card._scroll.widget() is not None
        assert card.session is not None  # the link keeps going
    finally:
        pcw.needs_turning_on = saved
