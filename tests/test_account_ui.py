"""(Petal ACCOUNT-SPEC, user 12-30 "they look good" / "looks good") the optional account's PC screens.

The account service isn't in the app yet, so these run against a fake state: every screen opens, fits, and calls
the client with the shapes the accounts backend (integrations/account/README.md) answers with."""

from __future__ import annotations

import time

import pytest

from sprigcast.app import account_link as account

SIGNED_IN = {"name": "Suraruisuh", "picture": None, "picture_from": "twitch",
             "linked": [{"service": "twitch", "name": "suraruisuh", "picture": None},
                        {"service": "discord", "name": "suraruisuh", "picture": None}],
             "last_backup": time.time() - 3600, "auto_backup": True, "trouble": None,
             "two_step": False, "recovery_codes_left": None}


@pytest.fixture
def app():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("AccountTest")
    return app


@pytest.fixture
def signed_in(monkeypatch):
    monkeypatch.setattr(account, "backups", lambda: [
        {"id": "b3", "at": time.time() - 600, "blooms": 6, "plugins": 4},
        {"id": "b2", "at": time.time() - 90000, "blooms": 5, "plugins": 4},
        {"id": "b1", "at": time.time() - 200000, "blooms": 5, "plugins": 3}])
    account.fake(SIGNED_IN)
    yield
    monkeypatch.setattr(account, "_faked", False)
    monkeypatch.setattr(account, "_fake", None)


def test_a_build_without_the_client_hides_everything(monkeypatch):
    monkeypatch.setattr(account, "_client", lambda: None)
    assert not account.available() and not account.signed_in()
    with pytest.raises(account.NotReady):
        account.back_up_now()


def test_account_button_and_menu(app, signed_in):
    from sprigcast.app import account_ui

    button = account_ui.AccountButton()
    button.set_size(36)
    button.show_state()
    assert button.width() == 36
    menu = account_ui.account_menu(button, lambda: None, lambda: None, lambda: None)
    assert menu.width() == 232 or menu.sizeHint().width() <= 240
    account.fake({**SIGNED_IN, "trouble": "backup_failed"})
    button.show_state()


def test_account_page_signed_in_and_out(app, signed_in):
    from PySide6.QtWidgets import QPushButton, QWidget

    from sprigcast.app import account_ui

    host = QWidget()
    page = account_ui.account_page(host)
    words = {b.text() for b in page.findChildren(QPushButton)}
    assert any("Back Up" in w for w in words)
    account.fake(None)
    app.processEvents()
    words = {b.text() for b in page.findChildren(QPushButton) if not b.isHidden()}
    assert any("Twitch" in w for w in words)  # (Petal) the Sign In card holds the five sign-ins
    host.deleteLater()


def test_popups_open(app, signed_in):
    from sprigcast.app import account_ui

    popups = [account_ui.SignInPopup(), account_ui.YourPicture(), account_ui.DeleteAccount(),
              account_ui.RecoveryCodes([f"abcd-{n:04d}" for n in range(10)]),
              account_ui.TurnOnTwoStep({"secret": "JBSWY3DPEHPK3PXPJBSWY3DP",
                                        "otpauth": "otpauth://totp/SprigCast:me?secret=JBSWY3DPEHPK3PXP"}),
              account_ui.MakeAccount(account.NoAccount("kick", "suraruisuh")),
              account_ui.RecoverAccount(), account_ui.LinkNewSignIn(state=SIGNED_IN),
              account_ui.CodePopup("Enter Your Code", "Sign In", lambda code: True)]
    for popup in popups:
        popup.show()
        app.processEvents()
        assert popup.width() >= 380, type(popup).__name__
        popup.done(0)
        popup.deleteLater()


def test_restore_refuses_while_live_and_picks_the_newest(app, signed_in, monkeypatch):
    from sprigcast.app import account_ui

    restored = []
    monkeypatch.setattr(account, "restore", lambda backup_id: restored.append(backup_id) or "/kept")
    live = account_ui.RestoreBackup(busy=True)
    assert not live.restore_button.isEnabled()
    live.deleteLater()
    ok = account_ui.RestoreBackup()
    ok._restore()
    assert restored == ["b3"] and ok.kept == "/kept"  # the newest is picked; the client kept this PC's copy
    ok.deleteLater()


def test_the_client_shape_becomes_the_screens(monkeypatch):
    """Root's client (PR 3047): state()["account"] and its backups, read the way the screens show them."""
    import types

    client = types.SimpleNamespace(
        state=lambda: {"signed_in": True, "auto_backup": True, "problem": "", "account": {
            "name": "Suraruisuh", "two_step": True, "recovery_codes_left": 7,
            "picture": {"kind": "link", "from": "l1", "url": "https://x/p.png"},
            "links": [{"id": "l1", "place": "twitch", "name": "suraruisuh", "picture": "https://x/p.png"}],
            "backups": [{"id": "b9", "made": 1798000000000, "blooms": 4, "plugins": 2}]}},
        backups=lambda: [{"id": "b9", "made": 1798000000000, "blooms": 4, "plugins": 2}])
    module = types.SimpleNamespace(one=lambda: client)
    monkeypatch.setattr(account, "_client", lambda: module)
    monkeypatch.setattr(account, "_faked", False)
    seen = account.state()
    assert seen["picture_from"] == "twitch" and seen["linked"][0]["id"] == "l1"
    assert seen["two_step"] and seen["recovery_codes_left"] == 7
    assert account.backups()[0]["at"] == 1798000000  # milliseconds read as seconds
    assert seen["last_backup"] == 1798000000


def test_code_boxes_take_a_pasted_code(app):
    from sprigcast.app import account_ui

    boxes = account_ui.CodeBoxes()
    boxes.put("12 34 56")
    assert boxes.code() == "123456"
    boxes.clear()
    assert boxes.code() == ""


def test_round_picture_falls_back_to_the_sloth(app):
    from sprigcast.app import account_ui

    assert not account_ui.round_picture(None, 36).isNull()
    assert not account_ui.picture_of(None, 36).isNull()
