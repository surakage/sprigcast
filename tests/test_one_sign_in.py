"""One Sign In pop-up for every platform (user 2026-12-29: straight to authorize, no code to copy)."""

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from sprigcast.app import signin_dialog  # noqa: E402
from sprigcast.output import oauth_loopback, service_signin, twitch_auth  # noqa: E402
from sprigcast.output.oauth_loopback import Cancelled, SignInError  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def settings():
    QSettings().remove(service_signin.KICK_POWERS)
    yield
    QSettings().remove(service_signin.KICK_POWERS)


def _wait_until(test, seconds=4.0):
    end = time.time() + seconds
    while not test() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    return test()


class Flow:
    def __init__(self, finish, url="https://id.example/authorize"):
        self.url, self._finish = url, finish

    def finish(self, cancelled):
        return self._finish(cancelled)


def _waits(cancelled):
    cancelled.wait(10)
    raise Cancelled("Sign-in canceled.")


def _device(monkeypatch, approved: threading.Event):
    code = twitch_auth.DeviceCode("dev", "ABCD1234", "https://www.twitch.tv/activate?device-code=ABCD1234", 0.01,
                                  time.time() + 60)

    def poll(_code):
        if not approved.is_set():
            raise twitch_auth.Pending()
        return {"login": "sprig"}

    monkeypatch.setattr(twitch_auth, "start_device_flow", lambda: code)
    monkeypatch.setattr(twitch_auth, "poll_device_flow", poll)
    monkeypatch.setattr(twitch_auth, "fetch_stream_key", lambda: "live_key")


def test_twitch_goes_straight_to_the_approve_page(monkeypatch):
    monkeypatch.setattr(twitch_auth, "browser_ready", lambda: True)
    asked, opened = [], []
    done = service_signin.Fetched(account="sprig", key="k")
    monkeypatch.setattr(service_signin, "begin", lambda s: asked.append(s) or Flow(lambda c: done))
    dialog = signin_dialog.SignInDialog("twitch", open_url=lambda u: opened.append(u) or True)
    assert asked == ["twitch"] and opened == ["https://id.example/authorize"]
    assert dialog.code.text() == ""  # no code to copy
    assert _wait_until(lambda: dialog.result() == QDialog.DialogCode.Accepted) and dialog.fetched is done
    dialog.deleteLater()


def test_use_a_code_shows_one_and_opens_no_browser(monkeypatch):
    approved, opened = threading.Event(), []
    _device(monkeypatch, approved)
    monkeypatch.setattr(twitch_auth, "browser_ready", lambda: True)
    monkeypatch.setattr(service_signin, "begin", lambda s: Flow(_waits))
    dialog = signin_dialog.SignInDialog("twitch", open_url=lambda u: opened.append(u) or True)
    dialog.use_code_button.click()
    assert _wait_until(lambda: dialog.code.text() == "ABCD1234")
    assert len(opened) == 1 and dialog.copy_button.isEnabled()  # only the first page, before the code was asked for
    approved.set()
    assert _wait_until(lambda: dialog.fetched is not None)
    assert dialog.fetched.account == "sprig" and dialog.fetched.key == "live_key"
    dialog.deleteLater()


def test_without_the_browser_way_the_code_is_filled_in(monkeypatch):
    approved, opened = threading.Event(), []
    _device(monkeypatch, approved)
    monkeypatch.setattr(twitch_auth, "browser_ready", lambda: False)
    dialog = signin_dialog.SignInDialog("twitch", open_url=lambda u: opened.append(u) or True)
    assert _wait_until(lambda: opened)
    assert "device-code=ABCD1234" in opened[0] and dialog.pages.currentIndex() == 0  # still just the ring
    dialog.reject()
    assert _wait_until(lambda: not dialog._thread.is_alive())
    dialog.deleteLater()


def test_a_busy_port_offers_a_code_that_works(monkeypatch):
    approved = threading.Event()
    _device(monkeypatch, approved)
    monkeypatch.setattr(twitch_auth, "browser_ready", lambda: True)

    def busy(_service):
        raise SignInError("Port 51588 is busy.")

    monkeypatch.setattr(service_signin, "begin", busy)
    dialog = signin_dialog.SignInDialog("twitch", open_url=lambda u: True)
    assert "busy" in dialog.why.text() and not dialog.use_code_button.isHidden()
    dialog.use_code_button.click()
    assert _wait_until(lambda: dialog.code.text() == "ABCD1234")
    dialog.reject()
    dialog.deleteLater()


def test_try_again_starts_over():
    tries = []

    def begin(_service):
        tries.append(1)
        if len(tries) == 1:
            raise SignInError("Kick was asleep.")
        return Flow(lambda c: service_signin.Fetched(account="sprig", key="k"))

    dialog = signin_dialog.SignInDialog("kick", begin=begin, open_url=lambda u: True)
    assert dialog.error == "Kick was asleep."
    dialog.again_button.click()
    assert _wait_until(lambda: dialog.fetched is not None) and dialog.error is None
    dialog.deleteLater()


@pytest.mark.parametrize("error", [oauth_loopback.NotSaved("x", "CredWrite 1783"), twitch_auth.NotSaved("CredWrite 1783")])
def test_a_refused_password_store_is_said_plainly(error, caplog):
    def finish(_cancelled):
        raise error

    dialog = signin_dialog.SignInDialog("youtube", begin=lambda s: Flow(finish), open_url=lambda u: True)
    assert _wait_until(lambda: dialog.problem.text() == "Your Sign-In Wasn't Saved")
    assert "refused" in dialog.why.text() and "CredWrite" not in dialog.why.text()
    assert "CredWrite 1783" in caplog.text  # the technical words are for the log
    dialog.reject()
    dialog.deleteLater()


def test_an_unexpected_error_never_shows_its_raw_words():
    def finish(_cancelled):
        raise ValueError("list index out of range")

    dialog = signin_dialog.SignInDialog("youtube", begin=lambda s: Flow(finish), open_url=lambda u: True)
    assert _wait_until(lambda: dialog.error is not None)
    assert "index" not in dialog.why.text()
    dialog.reject()
    dialog.deleteLater()


def test_open_again_on_kick_asks_for_the_key_alone(monkeypatch):
    powers = []

    def begin(_service):
        powers.append(QSettings().value(service_signin.KICK_POWERS, False, type=bool))
        if len(powers) == 1:  # as service_signin does: a refusal is remembered for the next try
            QSettings().setValue(service_signin.KICK_POWERS, True)
        return Flow(_waits)

    monkeypatch.setattr(service_signin, "begin", begin)
    dialog = signin_dialog.SignInDialog("kick", open_url=lambda u: True)
    assert powers == [True]
    dialog.open_button.click()
    assert _wait_until(lambda: len(powers) == 2)
    dialog.reject()
    dialog.deleteLater()


def test_youtubes_turn_on_page_is_a_link(monkeypatch):
    def refused(_service):
        raise SignInError("Live streaming isn't on yet. Turn it on at youtube.com/features, then sign in again.")

    opened = []
    dialog = signin_dialog.SignInDialog("youtube", begin=refused, open_url=lambda u: opened.append(u) or True)
    assert "href='https://www.youtube.com/features'" in dialog.why.text()
    dialog.why.linkActivated.emit("https://www.youtube.com/features")
    assert opened == ["https://www.youtube.com/features"]
    dialog.reject()
    dialog.deleteLater()
