"""Stream Setup: one window for channels, title, picture and what's still missing (user OK 2026-12-29)."""

import os
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import optimize, stream_setup  # noqa: E402
from sprigcast.app.go_live_sheet import own_title  # noqa: E402
from sprigcast.core.scene import Canvas, Output, SceneCollection  # noqa: E402
from sprigcast.output import service_signin, twitch_auth  # noqa: E402
from sprigcast.output import stream_details as sd  # noqa: E402

CHANNELS, STREAM, PICTURE, READY = range(4)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _until(done, seconds=5.0):
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    return done()


class Host:
    """What Stream Setup asks of the main window, noting it."""

    streaming = recording = replay = None

    def __init__(self, *outputs):
        self.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080, fps=60),
                                                    Canvas(id="vertical", width=1080, height=1920, fps=60)],
                                          outputs=list(outputs))
        self.did, self.keys, self.read, self.need, self.saves = [], set(), {}, {}, True
        self.checks = [("Mic heard", True, ""), ("Camera on", False, ""), ("Disk has room", True, "")]
        self.chat_panel = SimpleNamespace(reading=lambda: self.read, needs=lambda: self.need,
                                          sign_in=lambda s, parent: self.did.append(("sign in", s)),
                                          ask_names=lambda parent: self.did.append("names"))

    def _has_key(self, ref):
        return ref in self.keys

    def _new_destination(self, service):
        n = len(self.collection.outputs) + 1
        out = Output(id=f"n{n}", type="stream", service=service, key_ref=f"k{n}", enabled=True,
                     canvas="vertical" if service == "tiktok" else "horizontal", twitch_account=service == "twitch",
                     server="rtmp://x" if service in ("tiktok", "kick") else "")
        self.collection.outputs.append(out)
        return None if service == "twitch" else out.id

    def _open_place(self, output_id, tab=None, parent=None, key_open=False):
        self.did.append(("place", output_id, tab))
        return self.saves

    def _settle_new_place(self, output_id, saved):
        self.did.append(("settle", output_id, saved))

    def _place_action(self, output_id, action):
        self.collection.outputs = [o for o in self.collection.outputs if o.id != output_id]

    def _on_stream_toggled(self, output_id, on):
        self.did.append(("live switch", output_id, on))

    def canvas_choice(self):
        on = [c.id for c in self.collection.canvases if c.enabled]
        return on[0] if len(on) == 1 else "both"

    def show_canvases(self, choice):
        for canvas in self.collection.canvases:
            canvas.enabled = choice in ("both", canvas.id)
        return True

    def streams_changed(self):
        self.did.append("changed")

    def apply_picture(self, plan):
        self.did.append(("picture", plan.quality))
        plan.apply()

    def _garden_snapshot(self):
        return None

    def _garden_checks(self, _snap):
        return self.checks

    def _load_now(self):
        return {}


def _stream(output_id, service, canvas="horizontal", **more):
    more = {"enabled": True, "key_ref": f"key-{output_id}", "bitrate_kbps": 6000, **more}
    return Output(id=output_id, type="stream", service=service, canvas=canvas, **more)


@pytest.fixture
def setup(app, monkeypatch):
    QSettings().clear()
    QSettings().setValue(twitch_auth.LOGIN_SETTING, "")
    signed = {}
    monkeypatch.setattr(sd, "account", lambda s: signed.get(s, ""))
    monkeypatch.setattr(service_signin, "available", lambda s: s in ("youtube", "kick", "tiktok"))

    def checked(p):
        p.threads, p.memory_gb, p.codec = 16, 32, "h264_nvenc"
        return p

    monkeypatch.setattr(stream_setup, "check_pc", checked)
    monkeypatch.setattr(optimize, "CHECKS", [c for c in optimize.CHECKS if c.background])
    monkeypatch.setattr(optimize, "recommended_step", lambda p, c: (720, 60))
    made = []

    def open_it(host, step=CHANNELS, **more):
        d = stream_setup.StreamSetup(host, step, **more)
        d.show()
        made.append(d)
        return d

    open_it.signed = signed
    yield open_it
    for d in made:
        d.jobs.stop()
        d.close()
        d.deleteLater()
    QSettings().clear()


def _rows(d):
    return {r.service: r for r in d.rows}


def test_every_everyday_platform_is_listed_with_what_works_there(setup):
    host = Host(_stream("tw", "twitch", twitch_account=True), _stream("tt", "tiktok", "vertical", server="rtmp://x"))
    host.read = {"twitch": "fern", "kick": "fern"}
    setup.signed["twitch"] = "Fern"
    d = setup(host)
    rows = _rows(d)
    assert [r.service for r in d.rows] == ["twitch", "tiktok", "youtube", "kick"]  # yours first, in your order
    works = {s: [n for n, w in r.works.items() if w.on] for s, r in rows.items()}
    assert works == {"twitch": ["Stream", "Chat", "Alerts"], "tiktok": [], "youtube": [], "kick": ["Chat", "Alerts"]}
    assert rows["twitch"].switch.isChecked() and rows["twitch"].press is None
    # one button each for the rest: Sign In where that gives the key, else Add Key
    assert {s: r.press.text() for s, r in rows.items() if r.press} == {
        "tiktok": "Add Key", "youtube": "Sign In", "kick": "Sign In"}
    rows["kick"].press.click()
    assert host.did == [("sign in", "kick")]


def test_a_row_opens_its_destination_and_a_new_one_is_settled(setup):
    host = Host(_stream("tw", "twitch", twitch_account=True))
    d = setup(host)
    QTest.mouseClick(_rows(d)["twitch"], Qt.MouseButton.LeftButton, pos=_rows(d)["twitch"].rect().center())
    assert _until(lambda: host.did) and host.did == [("place", "tw", None)]
    host.did.clear()
    d.shape.set_value("horizontal")
    _rows(d)["tiktok"].press.click()  # makes it, opens its key, and gives it a tall picture beside the wide one
    assert host.did == [("place", "n2", "stream"), ("settle", "n2", True)] and d.shape.value() == "both"


def test_cancel_puts_the_switches_back_and_done_keeps_them(setup):
    setup.signed["twitch"] = "Fern"
    host = Host(_stream("yt", "youtube"))
    host.keys = {"key-yt"}
    d = setup(host)
    _rows(d)["youtube"].switch.click()
    _rows(d)["twitch"].switch.click()  # signed in, no destination yet: turning it on makes one
    assert [(o.service, o.enabled) for o in host.collection.outputs] == [("youtube", False), ("twitch", True)]
    d.reject()
    assert [(o.service, o.enabled) for o in host.collection.outputs] == [("youtube", True)]
    d = setup(host)
    _rows(d)["youtube"].switch.click()
    d.save()
    assert d.result() == d.DialogCode.Accepted and not host.collection.outputs[0].enabled


def test_live_a_switch_starts_or_stops_there_at_once(setup):
    host = Host(_stream("tw", "twitch", twitch_account=True))
    host.streaming = object()
    d = setup(host)
    _rows(d)["twitch"].switch.click()
    assert ("live switch", "tw", False) in host.did
    d.go(PICTURE)
    assert not d.still.isHidden() and not d.shape.isEnabled() and not any(c.isEnabled() for c in d.cards)
    assert d.profile is None and not d.checking  # nothing is measured while you're live


def test_next_back_and_the_rail(setup):
    d = setup(Host())
    assert d.back_button.text() == "Cancel" and d.next_button.text() == "Next"
    for _ in range(3):
        d.next_button.click()
    assert d.step == READY and d.next_button.text() == "Done" and d.back_button.text() == "Back"
    d.steps[STREAM].click()
    assert d.step == STREAM
    d.back_button.click()
    d.back_button.click()
    assert d.result() == d.DialogCode.Rejected and d.isHidden()


@pytest.fixture
def details(monkeypatch):
    have = {"twitch": sd.Details(title="Cozy", category="Just Chatting", category_id="1", tags=["English"]),
            "youtube": sd.Details(title="Cozy on YouTube"), "kick": sd.Details(title="Kick", category="Art")}
    sent = []
    monkeypatch.setattr(sd, "load", lambda s, ref=None, v=None: have[s])
    monkeypatch.setattr(sd, "save", lambda s, new, thumb="", ref=None: sent.append((s, new)))
    monkeypatch.setattr(sd, "search_categories", lambda s, text: [("9", "Art")] if text.lower() == "art" else [])
    return SimpleNamespace(have=have, sent=sent)


def _type(field, text):
    field.selectAll()
    QTest.keyClicks(field, text) if text else QTest.keyClick(field, Qt.Key.Key_Delete)


def test_the_title_goes_to_every_channel_and_only_when_changed(setup, details):
    setup.signed.update(twitch="Fern", youtube="Fern")
    host = Host(_stream("tw", "twitch", twitch_account=True), _stream("yt", "youtube"))
    host.keys = {"key-yt"}
    d = setup(host, STREAM)
    assert _until(lambda: d.title.text() == "Cozy") and d.category.text() == "Just Chatting"
    d.save()
    assert not details.sent and d.result() == d.DialogCode.Accepted  # nothing typed: nothing sent
    d = setup(host, STREAM)
    assert _until(lambda: d.title.text() == "Cozy")
    _type(d.title, "Sloth night")
    d.save()
    assert _until(lambda: d.result() == d.DialogCode.Accepted)
    assert {s: new.title for s, new in details.sent} == {"twitch": "Sloth night", "youtube": "Sloth night"}


def test_each_channel_can_have_its_own_title(setup, details):
    setup.signed.update(twitch="Fern", youtube="Fern")
    host = Host(_stream("tw", "twitch", twitch_account=True), _stream("yt", "youtube"))
    host.keys = {"key-yt"}
    d = setup(host, STREAM)
    assert d.pick_holder.isHidden()
    d.same.click()
    assert not d.pick_holder.isHidden() and list(d.pick.buttons) == ["twitch", "youtube"]
    d.pick.buttons["youtube"].click()
    assert _until(lambda: d.title.text() == "Cozy on YouTube") and d.category_row.isHidden()
    _type(d.title, "Only here")
    d.pick.buttons["twitch"].click()
    assert d.title.text() == "Cozy"
    d.save()
    assert _until(lambda: d.result() == d.DialogCode.Accepted)
    assert [(s, new.title) for s, new in details.sent] == [("youtube", "Only here")]
    assert own_title("youtube") and own_title("twitch")  # the Go Live sheet leaves them alone too


def test_a_platform_that_says_no_keeps_the_window_open(setup, details, monkeypatch):
    setup.signed["twitch"] = "Fern"
    d = setup(Host(_stream("tw", "twitch", twitch_account=True)), STREAM)
    assert _until(lambda: d.title.text() == "Cozy") and d.same_row.isHidden()  # one channel: nothing to share

    def refuse(*_a):
        raise sd.DetailsError("Twitch is down.")

    monkeypatch.setattr(sd, "save", refuse)
    _type(d.title, "New")
    d.go(READY)
    d.next_button.click()
    assert _until(lambda: d.step == STREAM and d.next_button.isEnabled())
    assert "Twitch is down." in d.told.text() and d.title.text() == "New" and d.isVisible()


def test_a_category_nobody_has_is_said(setup, details):
    setup.signed["twitch"] = "Fern"
    d = setup(Host(_stream("tw", "twitch", twitch_account=True)), STREAM)
    assert _until(lambda: d.title.text() == "Cozy")
    _type(d.category, "Nope")
    d.save()
    assert _until(lambda: d.next_button.isEnabled())
    assert d.told.text() == "Twitch has no category called Nope."


def test_tags_emptied_here_are_emptied_there(setup, details):
    setup.signed["twitch"] = "Fern"
    d = setup(Host(_stream("tw", "twitch", twitch_account=True)), STREAM)
    assert _until(lambda: d.tags.text() == "English")
    _type(d.tags, "")
    d.save()
    assert _until(lambda: d.result() == d.DialogCode.Accepted) and details.sent[0][1].tags == []


def test_nobody_signed_in_points_at_channels(setup):
    d = setup(Host(), STREAM)
    assert not d.nobody.isHidden() and d.title_row.isHidden() and d.tags_row.isHidden() and d.category_row.isHidden()


@pytest.mark.parametrize("best, cards", [
    ((1080, 60), [("Smooth", (720, 60)), ("Best for This PC", (1080, 60))]),
    ((1080, 30), [("Lighter", (720, 30)), ("Best for This PC", (1080, 30)), ("Sharp", (1080, 60))]),
    ((720, 60), [("Lighter", (1080, 30)), ("Best for This PC", (720, 60)), ("Sharp", (1080, 60))]),
    ((480, 30), [("Best for This PC", (480, 30)), ("Sharp", (1080, 60))])])
def test_the_picture_cards_never_repeat_best(best, cards):
    assert stream_setup.picture_cards(best) == cards


def test_a_picture_is_used_only_when_picked(setup):
    host = Host(_stream("tw", "twitch", twitch_account=True, size=(1600, 900), fps=30))
    d = setup(host, PICTURE)
    assert _until(lambda: d.profile is not None) and d.best == (720, 60)
    assert not any(c.isChecked() for c in d.cards)  # set by hand: no card claims to be it
    assert d.hand_size.text() == "900p · 30 FPS"
    d.save()
    assert not [x for x in host.did if x[0] == "picture"]
    d = setup(host, PICTURE)
    assert _until(lambda: d.profile is not None)
    next(c for c in d.cards if c.step == (1080, 60)).click()
    d.save()
    assert ("picture", (1080, 60)) in host.did
    d = setup(host, PICTURE)  # and it's the one lit the next time
    assert _until(lambda: d.profile is not None)
    assert [c.step for c in d.cards if c.isChecked()] == [(1080, 60)]


def test_a_first_setup_gets_best_even_without_opening_picture(setup):
    host = Host(_stream("tw", "twitch", twitch_account=True))
    d = setup(host, first=True)
    d.save()  # at once: it waits for the check
    assert _until(lambda: d.result() == d.DialogCode.Accepted) and ("picture", (720, 60)) in host.did


def test_a_shape_moves_the_places_it_can(setup):
    host = Host(_stream("tw", "twitch", "vertical", twitch_account=True, size=(720, 1280)),
                _stream("tt", "tiktok", "vertical", server="rtmp://x"))
    host.keys = {"key-tt"}
    d = setup(host, PICTURE)
    d.shape.buttons["horizontal"].click()
    d.go(READY)
    assert ("TikTok Needs the Vertical Shape", False, "Picture") in [c[:3] for c in d.checks]
    d.save()
    twitch, tiktok = host.collection.outputs
    assert (twitch.canvas, twitch.size, tiktok.canvas) == ("horizontal", None, "vertical")
    assert host.canvas_choice() == "horizontal"


def test_ready_lists_what_is_missing_with_its_button(setup):
    setup.signed["twitch"] = "Fern"
    host = Host(_stream("tw", "twitch", twitch_account=True), _stream("tt", "tiktok", "vertical", server="rtmp://x"))
    d = setup(host, READY)
    assert [c[:3] for c in d.checks] == [
        ("Signed In to Twitch", True, ""), ("TikTok Needs a Stream Key", False, "Add Key"), ("Mic Heard", True, ""),
        ("No Picture From Your Camera", False, "")]
    d.checks[1][3]()
    assert ("place", "tt", "stream") in host.did
    assert not d.test_button.isHidden()  # only where Twitch is set up
    host.collection.outputs.pop(0)
    d.go(READY)
    assert d.test_button.isHidden()


@pytest.mark.parametrize(("missed", "account", "said"), [
    ("", True, "Twitch Got It"), ("key", True, "Sign In to Twitch Again"), ("key", False, "Add Your Twitch Key"),
    ("sent", True, "Twitch Didn't Answer. Check Your Internet"), ("sent", False, "Check Your Twitch Key and Internet")])
def test_the_twitch_test_says_what_to_do(setup, monkeypatch, missed, account, said):
    monkeypatch.setattr(stream_setup, "test_twitch", lambda collection: missed)
    host = Host(_stream("tw", "twitch", twitch_account=account))
    host.keys = {"key-tw"}
    d = setup(host, READY)
    d.test_button.click()
    assert _until(lambda: d.test_button.isEnabled()) and d.told.text() == said


def test_with_nowhere_to_go_yet_best_is_picked(setup):
    host = Host()
    d = setup(host, PICTURE)
    assert _until(lambda: d.profile is not None)
    assert [c.step for c in d.cards if c.isChecked()] == [d.best] and not d.hand_size.text()


def test_the_upload_test_shows_its_speed(setup, monkeypatch):
    monkeypatch.setattr(stream_setup, "test_upload", lambda p: 24_300)
    d = setup(Host(), PICTURE)
    assert _until(lambda: d.profile is not None)
    d.speed_button.click()
    assert _until(lambda: d.speed_button.isEnabled()) and d.speed.text() == "24 Mbps" and d.profile.upload_kbps == 24_300


def test_paste_a_chat_link_closes_it_for_the_panel(setup):
    d = setup(Host())
    d.paste_button.click()
    assert d.paste_link and d.isHidden()
