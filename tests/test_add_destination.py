"""(user 2027-01-02 "Yes to all", Petal pick 1) one Add a Destination window from every + Add."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, Output, SceneCollection  # noqa: E402


class Panel:
    def __init__(self, host, account=""):
        self.host, self.account, self.asked = host, account, []

    def sign_in(self, service, parent=None):
        self.asked.append((service, parent.rows[service].state))
        if self.account:  # the one Sign In: an account, and its destination made (as _signed_in_from_chat)
            self.host.signed[service] = self.account
            self.host._new_destination(service)


class Host:
    """What the window uses of the main window."""

    def __init__(self, account=""):
        self.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
        self.signed, self.keys, self.opened, self.settled = {}, set(), [], []
        self.chat_panel = Panel(self, account)
        self.save = False

    def _has_key(self, ref):
        return ref in self.keys

    def _new_destination(self, service):
        n = len(self.collection.outputs) + 1
        self.collection.outputs.append(Output(id=f"out-{n}", type="stream", service=service, canvas="horizontal",
                                              key_ref=f"sprigcast/out-{n}"))
        return f"out-{n}"

    def _open_place(self, output_id, tab=None, parent=None, places=None, get_key=False, key_open=False):
        self.opened.append((output_id, tab, get_key))
        return self.save

    def _settle_new_place(self, output_id, saved):
        self.settled.append((output_id, saved))
        if not saved:
            self.collection.outputs = [o for o in self.collection.outputs if o.id != output_id]


@pytest.fixture
def window(monkeypatch):
    QApplication.instance() or QApplication([])
    from sprigcast.output import stream_details

    made = []

    def make(host):
        monkeypatch.setattr(stream_details, "account", lambda s: host.signed.get(s, ""))
        from sprigcast.app.add_destination import AddDestination

        w = AddDestination(host)
        made.append(w)
        return w

    yield make
    for w in made:
        w.close()
        w.deleteLater()


def test_the_big_four_say_where_they_stand(window):
    host = Host()
    host.signed["twitch"] = "sprigfan"
    host._new_destination("twitch")
    host._new_destination("kick")
    host.keys.add("sprigcast/out-2")
    w = window(host)
    states = {s: (r.state, r.press.text()) for s, r in w.rows.items()}
    assert states == {"twitch": ("signed in", "Settings"), "youtube": ("not set up", "Sign In"),
                      "kick": ("stream key", "Settings"), "tiktok": ("not set up", "Get Key")}
    assert "sprigfan" in w.rows["twitch"].said.text()
    from sprigcast.app import theme

    assert theme.SAVE_COLORS in w.rows["youtube"].press.styleSheet()  # (pick 2) Sign In is green
    assert theme.APPLY_COLORS in w.rows["tiktok"].press.styleSheet()  # Get Key is sky
    assert w.foot_button.text() == "Done"


def test_sign_in_waits_then_keeps_the_window_open(window):
    host = Host(account="Cozy Fern")
    w = window(host)
    w.show()
    w.rows["youtube"].press.click()
    QApplication.processEvents()
    QApplication.processEvents()
    assert host.chat_panel.asked == [("youtube", "waiting")]  # no check before the platform answers
    assert w.rows["youtube"].state == "signed in" and w.isVisible() and w.changed and w.rows["youtube"].press.isVisible()
    assert [o.service for o in host.collection.outputs] == ["youtube"]


def test_a_sign_in_that_ends_without_an_account_leaves_sign_in(window):
    host = Host()
    w = window(host)
    w.pressed(w.rows["kick"])
    assert w.rows["kick"].state == "not set up" and w.rows["kick"].press.isEnabled() and not w.changed


def test_get_key_makes_tiktok_and_opens_it_on_get_key(window):
    host = Host()
    host.save = True
    w = window(host)
    w.pressed(w.rows["tiktok"])
    assert host.opened == [("out-1", "stream", True)] and host.settled == [("out-1", True)]


def test_more_places_adds_inside_the_same_window_and_nothing_stays_without_save(window):
    host = Host()
    host.signed["twitch"] = "sprigfan"
    host._new_destination("twitch")
    w = window(host)
    w.show()
    w.more.click()
    assert w.pages.currentIndex() == 1 and w.foot_button.text() == "Add"
    keys = [w.places.list.item(r).data(256) for r in range(w.places.list.count())]
    assert {"twitch", "youtube", "kick", "tiktok", "custom"} <= set(keys)  # the big four and My Own Server too
    w.places.search.setText("twitch")
    w.foot_button.click()
    QApplication.processEvents()
    assert host.opened == [("out-2", "stream", False)]  # a second Twitch
    assert host.settled == [("out-2", False)] and len(host.collection.outputs) == 1  # closed without Save: gone
    assert w.pages.currentIndex() == 0 and w.foot_button.text() == "Done"


def test_every_add_opens_it(monkeypatch):
    """Live's + Add, Settings' and Stream Setup's all open the one window."""
    import sprigcast.app.add_destination as ad

    src = os.path.join(os.path.dirname(ad.__file__))
    for name in ("settings_window.py", "stream_setup.py", "main_window.py"):
        with open(os.path.join(src, name), encoding="utf-8") as f:
            assert "open_add_destination(" in f.read(), name
    with open(os.path.join(src, "live_stage.py"), encoding="utf-8") as f:
        assert 'on_destination("add")' in f.read()


def test_waiting_shows_words_only(window):
    """(Petal) a Cancel that can't be pressed looks broken: the sign-in's own card has the working one."""
    from sprigcast.app.add_destination import WAITING

    w = window(Host())
    w.rows["kick"].show_state(WAITING)
    assert w.rows["kick"].press.isHidden() and "Waiting for Your Browser" in w.rows["kick"].said.text()


def test_a_picked_place_keeps_its_logo_in_colour():
    QApplication.instance() or QApplication([])
    from PySide6.QtGui import QIcon

    from sprigcast.app.place_picker import PlaceList

    places = PlaceList()
    icon = places.list.item(0).icon()
    normal = icon.pixmap(24, 24, QIcon.Mode.Normal).toImage()
    picked = icon.pixmap(24, 24, QIcon.Mode.Selected).toImage()
    assert normal == picked
