"""Linux and macOS (output/keys.py): the password store is only asked about entries SprigCast saved (row 88)."""

import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402


@pytest.fixture
def store(monkeypatch):
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("KeysSavedList")
    QSettings().clear()
    from sprigcast.core import password_store, warm
    from sprigcast.output import keys

    asked = []
    saved = {}

    class Errors:
        class NoKeyringError(Exception):
            pass

        class PasswordDeleteError(Exception):
            pass

    fake = types.SimpleNamespace(
        errors=Errors,
        get_password=lambda service, ref: asked.append(("get", ref)) or saved.get(ref),
        set_password=lambda service, ref, value: asked.append(("set", ref)) or saved.__setitem__(ref, value),
        delete_password=lambda service, ref: asked.append(("delete", ref)) or saved.pop(ref, None),
    )
    monkeypatch.setitem(sys.modules, "keyring", fake)
    monkeypatch.setattr(password_store, "gated", lambda: True)
    monkeypatch.setattr(password_store, "ask", lambda what, call: call())
    monkeypatch.setattr(warm, "windows_store_only", lambda: None)
    monkeypatch.setattr(keys, "_present", {})
    yield keys, asked
    QSettings().clear()


def test_a_new_profile_asks_nothing_until_a_key_is_saved(store):
    keys, asked = store
    keys.start_saved_list()
    assert keys.get_key("twitch-token") is None and asked == []  # no box from the desktop at a fresh start
    keys.set_key("twitch-token", "secret")
    assert keys.get_key("twitch-token") == "secret"
    keys.set_key("twitch-token", "")
    assert ("delete", "twitch-token") in asked
    asked.clear()
    assert keys.get_key("twitch-token") is None and asked == []
    keys.set_key("other", "")  # removing what was never saved asks nothing either
    assert asked == []


def test_a_profile_from_before_the_list_asks_as_before(store):
    keys, asked = store
    assert keys.get_key("stream-key-1") is None and asked == [("get", "stream-key-1")]
