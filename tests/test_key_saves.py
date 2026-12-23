"""(Dew, PC 2026-12-23) The Twitch sign-in was lost at an update: two saves at once in Windows Credential Manager.
keyring's own save there moves the entry under the bare name "SprigCast" to "<name>@SprigCast" before writing the
new one, so a Kick or YouTube save racing a Twitch one could put the old Twitch sign-in back. Tried here with
keyring's real Windows class on a stand-in Credential Manager that answers a little late."""

import random
import threading
import time
import types

import pytest

keyring = pytest.importorskip("keyring")
W = pytest.importorskip("keyring.backends.Windows")

from sprigcast.output import keys  # noqa: E402

STORE: dict = {}


class NotFound(Exception):
    winerror = 1168
    funcname = "CredRead"


class Cred:
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_ENTERPRISE = 3

    @staticmethod
    def CredRead(Type, TargetName):  # noqa: N802,N803 (Windows' names)
        time.sleep(random.uniform(0, 0.0004))
        if TargetName not in STORE:
            raise NotFound()
        return dict(STORE[TargetName])

    @staticmethod
    def CredWrite(c, flags):  # noqa: N802
        time.sleep(random.uniform(0, 0.0004))
        STORE[c["TargetName"]] = {"UserName": c["UserName"], "CredentialBlob": c["CredentialBlob"].encode("utf-16-le")}

    @staticmethod
    def CredDelete(Type, TargetName):  # noqa: N802,N803
        STORE.pop(TargetName, None)


@pytest.fixture
def vault(monkeypatch):
    monkeypatch.setattr(W, "win32cred", Cred, raising=False)
    monkeypatch.setattr(W, "pywintypes", types.SimpleNamespace(error=NotFound), raising=False)
    monkeypatch.setattr(W, "missing_deps", [], raising=False)
    backend_class = type("StandIn", (W.WinVaultKeyring,), {"priority": 5})
    backend_class.__name__ = "WinVaultKeyring"
    backend = backend_class.__new__(backend_class)
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    monkeypatch.setattr(keyring, "get_password", lambda s, u: backend.get_password(s, u))
    monkeypatch.setattr(keyring, "set_password", lambda s, u, p: backend.set_password(s, u, p))
    monkeypatch.setattr(keyring, "delete_password", lambda s, u: backend.delete_password(s, u))
    monkeypatch.setattr(keys, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(keys, "known_missing", lambda key_ref: False)  # (Linux here: no saved-names list)
    monkeypatch.setattr(keys, "_note_saved", lambda key_ref, there: None)
    from sprigcast.core import warm

    monkeypatch.setattr(warm, "local_machine", lambda b: None)
    STORE.clear()
    return backend


def test_saves_at_once_never_bring_an_old_sign_in_back(vault):
    lost = 0
    for _ in range(150):
        STORE.clear()
        keys.set_key("kick/oauth", "k0")
        keys.set_key("twitch/oauth", "OLD")
        a = threading.Thread(target=keys.set_key, args=("twitch/oauth", "NEW"))
        b = threading.Thread(target=keys.set_key, args=("kick/oauth", "k1"))
        a.start(), b.start(), a.join(), b.join()
        lost += keys.get_key("twitch/oauth") != "NEW" or keys.get_key("kick/oauth") != "k1"
    assert lost == 0


def test_an_entry_keyring_saved_before_reads_and_saves_as_before(vault):
    vault.set_password("SprigCast", "twitch/oauth", "from an older build")  # keyring's own way: the bare name
    vault.set_password("SprigCast", "kick/oauth", "kick")  # moves Twitch's to twitch/oauth@SprigCast
    assert keys.get_key("twitch/oauth") == "from an older build"
    keys.set_key("twitch/oauth", "new")
    assert keys.get_key("twitch/oauth") == "new" and keys.get_key("kick/oauth") == "kick"
    assert vault.get_password("SprigCast", "twitch/oauth") == "new"  # an older build reads the same
    keys.set_key("kick/oauth", "kick 2")  # the bare entry is Kick's: written there too
    assert vault.get_password("SprigCast", "kick/oauth") == "kick 2"
    keys.set_key("twitch/oauth", "")
    assert keys.get_key("twitch/oauth") is None and keys.get_key("kick/oauth") == "kick 2"
