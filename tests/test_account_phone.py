"""(Petal ACCOUNT-SPEC part 3, user 2027-01-01 "looks good") Settings > Account's phone half: the Devices card and
Sign In a Phone. Run against a fake state until Myrtle's service calls land."""

from __future__ import annotations

import logging
import time

import pytest

from sprigcast.app import account_link as account

DAY = 86400
TODAY = (int(time.time()) // DAY) * DAY
DEVICES = [{"id": "d-pc", "kind": "windows", "last_used": TODAY, "this": True},
           {"id": "d-old", "kind": "iphone", "last_used": TODAY - 20 * DAY, "this": False},
           {"id": "d-new", "kind": "android", "last_used": TODAY, "this": False}]
SIGNED_IN = {"name": "CozyFern", "picture": None, "picture_from": "twitch",
             "linked": [{"service": "twitch", "name": "cozyfern", "picture": None}],
             "last_backup": time.time() - 3600, "auto_backup": True, "trouble": None,
             "two_step": False, "recovery_codes_left": None}
CODE = {"id": "c1", "code": "K7M4P2XD", "link": "https://sprigcast.slothbloom.com/p#K7M4P2XD"}


@pytest.fixture
def app():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("AccountPhoneTest")
    return app


@pytest.fixture
def faked(monkeypatch):
    monkeypatch.setattr(account, "backups", lambda: [])

    def put(state):
        account.fake(state)

    yield put
    account._faked, account._fake = False, None
    account._listeners.clear()  # (a page made here would be rebuilt by the next file's account changes)
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.account_phone import PhonePopup

    for top in QApplication.topLevelWidgets():  # no pop-up, timer or worker answer left for the next test file
        if isinstance(top, PhonePopup):
            top.ticker.stop()
            top.poller.stop()
            top.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    import gc

    gc.collect()


def _texts(widget) -> list[str]:
    from PySide6.QtWidgets import QAbstractButton, QLabel

    return [w.text() for w in widget.findChildren(QLabel) + widget.findChildren(QAbstractButton)
            if w.isVisibleTo(widget) and w.text()]


def test_no_devices_card_until_the_service_keeps_devices(app, faked):
    from sprigcast.app.account_ui import AccountCards
    from PySide6.QtWidgets import QWidget

    faked(dict(SIGNED_IN))
    columns = AccountCards(QWidget()).cards()
    titles = [card.title() for column in columns for card in column]
    assert "Devices" not in titles
    security = next(card for column in columns for card in column if card.title() == "Security")
    assert "All Devices" in _texts(security)  # kept where it was until the Devices card shows
    privacy = next(card for column in columns for card in column if card.title() == "Privacy")
    assert "Phone Backup" not in _texts(privacy)


def test_devices_card_sits_over_privacy_and_takes_all_devices(app, faked):
    from sprigcast.app.account_ui import AccountCards
    from PySide6.QtWidgets import QWidget

    faked({**SIGNED_IN, "devices": list(DEVICES)})
    columns = AccountCards(QWidget()).cards()
    assert [c.title() for c in columns[2]] == ["Devices", "Privacy"]
    security = columns[1][1]
    assert security.title() == "Security" and "All Devices" not in _texts(security)
    kept = _texts(columns[2][1])
    assert kept.index("Phone Backup") < kept.index("Devices and Last Use") < kept.index("Date You Joined")


def test_rows_this_pc_first_then_newest_and_words(app, faked):
    from sprigcast.app.account_phone import devices_card
    from PySide6.QtWidgets import QWidget

    faked({**SIGNED_IN, "devices": list(DEVICES)})
    card = devices_card(QWidget(), account.state())
    names = [row.label.text() for row in card.device_rows]
    assert names == ["Windows PC", "Android Phone", "iPhone"]
    first = card.device_rows[0]
    from sprigcast.core.lang import tr, tt

    assert first.control.text() == tt("This PC") and first.sub.text() == "Used Today"  # ("This Computer" on Linux)
    assert card.device_rows[2].sub.text().startswith("Last Used ")
    assert card.device_rows[1].control.text() == "Sign Out"
    words = _texts(card)
    assert card.sign_in_phone.text() == "Sign In a Phone" and "Sign Out All" in words and tr("This PC too") in words


def test_sign_out_one_device_at_once(app, faked):
    from sprigcast.app.account_phone import devices_card
    from PySide6.QtWidgets import QWidget

    faked({**SIGNED_IN, "devices": list(DEVICES)})
    card = devices_card(QWidget(), account.state())
    card.device_rows[1].control.click()  # no question first
    assert [d["id"] for d in account.state()["devices"]] == ["d-pc", "d-old"]


def test_more_than_six_wait_under_show_all(app, faked):
    from sprigcast.app.account_phone import devices_card
    from PySide6.QtWidgets import QWidget

    many = [DEVICES[0]] + [{"id": f"p{n}", "kind": "android", "last_used": TODAY - n * DAY, "this": False}
                           for n in range(8)]
    faked({**SIGNED_IN, "devices": many})
    card = devices_card(QWidget(), account.state())
    shown = [row for row in card.device_rows if row.isVisibleTo(card)]
    assert len(shown) == 6 and "Show All" in _texts(card)
    next(b for b in card.findChildren(type(card.sign_in_phone)) if b.text() == "Show All").click()
    assert all(row.isVisibleTo(card) for row in card.device_rows)


def test_used_words_go_by_the_services_day():
    from sprigcast.app.account_phone import used_words

    assert used_words(TODAY, now=TODAY + 3600) == "Used Today"
    assert used_words(TODAY - DAY * 19, now=TODAY + 60).startswith("Last Used ")
    assert used_words(0) == ""


def test_phone_pop_up_code_ask_allow_done(app, faked, caplog):
    from sprigcast.app.account_phone import PhonePopup

    faked({**SIGNED_IN, "devices": list(DEVICES), "phone_code": dict(CODE)})
    caplog.set_level(logging.INFO)
    pop = PhonePopup(None)
    pop.new_code()
    assert pop.step == "code" and [l.text() for l in pop.letters] == list("K7M4P2XD")
    assert pop.foot_words.text().startswith("Works once, for 4:") or pop.foot_words.text().startswith("Works once, for 5:")
    assert pop.cancel.isVisibleTo(pop) and not pop.allow.isVisibleTo(pop)
    pop._heard({"state": "asking", "kind": "android"})
    assert pop.step == "ask" and pop.ask_name.text() == "Android Phone"
    assert pop.deny.isDefault() and not pop.allow.isDefault()  # (Petal) Deny is the default button
    pop.allow.click()
    assert pop.step == "done" and pop.done_name.text() == "Android Phone Is Signed In"
    assert pop.done_button.isVisibleTo(pop)
    logged = caplog.text
    assert "code was made" in logged and "asks to sign in (android)" in logged and "allowed" in logged
    assert "K7M4" not in logged and "P2XD" not in logged and "slothbloom.com/p" not in logged  # never the code
    pop.deleteLater()


def test_phone_pop_up_hidden_while_live_then_show_code(app, faked, caplog):
    from sprigcast.app.account_phone import PhonePopup

    faked({**SIGNED_IN, "devices": list(DEVICES), "phone_code": dict(CODE)})
    caplog.set_level(logging.INFO)
    pop = PhonePopup(None, busy=True)
    assert pop.step == "hidden" and all(l.text() == "•" for l in pop.letters)
    assert pop.square.currentIndex() == 1 and pop.show_code.isVisibleTo(pop)
    assert pop.made is None  # no code is made while it's hidden
    pop.show_code.click()
    assert pop.step == "code" and pop.letters[0].text() == "K"
    assert "K7M4" not in caplog.text
    pop.deleteLater()


def test_phone_pop_up_runs_out_and_deny_ends_the_code(app, faked, caplog):
    from sprigcast.app.account_phone import PhonePopup

    faked({**SIGNED_IN, "devices": list(DEVICES), "phone_code": {**CODE, "expires_at": time.time() - 1}})
    caplog.set_level(logging.INFO)
    pop = PhonePopup(None)
    pop.new_code()
    assert pop.step == "ran_out" and pop.new_code_button.isVisibleTo(pop)
    assert pop.foot_words.text() == "That code ran out." and "ran out" in caplog.text
    account.fake({**account.state(), "phone_code": dict(CODE)})
    pop.new_code_button.click()
    assert pop.step == "code"
    pop._heard({"state": "asking", "kind": "iphone"})
    pop.deny.click()
    assert "was denied" in caplog.text
    pop.deleteLater()


def test_two_step_asks_for_the_code_first(app, faked, monkeypatch):
    from sprigcast.app import account_phone, account_ui

    faked({**SIGNED_IN, "two_step": True, "devices": list(DEVICES), "phone_code": {**CODE, "two_step": True}})
    asked = []

    def ask_code(parent, title, action, run, danger=False):
        asked.append(title)
        run("123456")
        return True

    monkeypatch.setattr(account_ui, "ask_code", ask_code)
    pop = account_phone.PhonePopup(None)
    pop.new_code()
    assert asked == ["Sign In a Phone"] and pop.step == "code"
    pop.deleteLater()


def test_ask_and_done_shrink_to_what_they_hold(app, faked):
    """(Petal's check) Let This Phone In? and signed in are as tall as their content; the width stays."""
    from sprigcast.app.account_phone import PHONE_WIDE, PhonePopup

    faked({**SIGNED_IN, "devices": list(DEVICES), "phone_code": dict(CODE)})
    pop = PhonePopup(None)
    pop.new_code()
    pop.show()
    app.processEvents()
    sizes = [pop.size()]
    pop._heard({"state": "asking", "kind": "android"})
    app.processEvents()
    sizes.append(pop.size())
    pop.allow.click()
    app.processEvents()
    sizes.append(pop.size())
    assert len({s.width() for s in sizes}) == 1 and sizes[0].width() <= PHONE_WIDE
    assert sizes[1].height() < sizes[0].height() - 100 and sizes[2].height() < sizes[0].height() - 100
    pop.hide()
    pop.deleteLater()


# Part 3b: an account waiting to be deleted (user 2027-01-01 01:03Z "looks good") ---------------------------------

def test_deleting_banner_dot_menu_and_keep(app, faked, caplog):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import account_ui

    at = time.time() + 3600 * 20
    faked({**SIGNED_IN, "devices": list(DEVICES), "deleting_at": at})
    caplog.set_level(logging.INFO)
    page = account_ui.account_page(QWidget())
    assert page.banner is not None and "will be deleted" in page.banner.words.text()
    privacy = page.card("Privacy")
    assert "Delete Account" not in _texts(privacy)  # hidden while the banner shows
    button = account_ui.AccountButton()
    button.show_state()
    assert "Deleted" in button.accessibleName()  # in words, never the dot alone
    head = account_ui._MenuHead(account.state())
    assert head.when.text().startswith("Deleted ")
    page.banner.keep.click()
    assert not account.state()["deleting_at"] and "Keep My Account worked" in caplog.text


def test_delete_forms_by_sign_in_age_and_two_step(app, faked, monkeypatch):
    from sprigcast.app import account_ui

    faked(dict(SIGNED_IN))
    monkeypatch.setattr(account, "_signed_in_at", {"at": time.time() - 60})
    fresh = account_ui.DeleteAccount(None, wait=not account.fresh_sign_in())
    assert not fresh.wait and not fresh.now_link.isVisibleTo(fresh)
    monkeypatch.setattr(account, "_signed_in_at", {"at": 0.0})
    old = account_ui.DeleteAccount(None, wait=not account.fresh_sign_in())
    assert old.wait and old.now_link.isVisibleTo(old) and "24 hours" in old.first.text()
    old.delete_button.click()
    assert account.state()["deleting_at"] > time.time() + 86000
    # the service says the sign-in is too old after all: the same pop-up turns to its 24-hour words
    faked({**SIGNED_IN, "sign_in_old": True})
    quick = account_ui.DeleteAccount(None, wait=False)
    quick.delete_button.click()
    assert quick.wait and "24 hours" in quick.first.text()
    asked = []
    monkeypatch.setattr(account_ui, "ask_code", lambda *a, **k: asked.append(a[1]) or True)
    faked({**SIGNED_IN, "two_step": True})
    assert account_ui.DeleteAccount.ask(None) and asked == ["Delete Your Account?"]


def test_delete_goes_by_the_services_sign_in_time(faked, monkeypatch):
    monkeypatch.setattr(account, "_signed_in_at", {"at": 0.0})
    faked({**SIGNED_IN, "signed_in_at": time.time() - 120})
    assert account.fresh_sign_in()
    faked({**SIGNED_IN, "signed_in_at": time.time() - 20 * 60})
    assert not account.fresh_sign_in()


def test_petal_check_fixes(app, faked, caplog):
    from sprigcast.app import account_ui
    from sprigcast.app.account_phone import PhonePopup, device_name

    assert device_name("linux") == "Linux PC" and device_name("iphone") == "iPhone"  # no platform words here
    faked({**SIGNED_IN, "devices": list(DEVICES), "phone_code": dict(CODE), "deleting_at": time.time() + 3600 * 20})
    menu = account_ui.account_menu(None, lambda: None, lambda: None, lambda: None)
    assert menu.width() >= 232
    security = account_ui.AccountCards(None).security_card(account.state())
    assert "Recovery Codes" not in _texts(security)  # two-step off: no codes line
    caplog.set_level(logging.INFO)
    pop = PhonePopup(None, busy=True)
    assert pop.letters[0].graphicsEffect() is not None and "color: transparent" in pop.or_type.styleSheet()
    pop.show_code.click()
    assert pop.letters[0].graphicsEffect() is None and "color: transparent" not in pop.or_type.styleSheet()
    pop._heard({"state": "asking", "kind": "android"})
    pop.reject()  # Esc or the window's close on Let This Phone In? is Deny
    app.processEvents()
    import time as _t

    end = _t.time() + 2
    while "was denied" not in caplog.text and _t.time() < end:
        app.processEvents()
    assert "was denied" in caplog.text
