"""SprigCast's saved keys go to Credential Manager as "Local computer", not "Enterprise" (user 2026-12-09)."""

from __future__ import annotations

import sys
import types

from sprigcast.core import warm


class WinVaultKeyring:
    persist = warm.ENTERPRISE


def test_the_windows_store_saves_as_local_computer(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    store = WinVaultKeyring()
    warm.local_machine(store)
    assert store.persist == warm.LOCAL_MACHINE


def test_other_stores_are_left_alone(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    store = WinVaultKeyring()
    warm.local_machine(store)
    assert store.persist == warm.ENTERPRISE
    other = types.SimpleNamespace(persist="x")
    monkeypatch.setattr(sys, "platform", "win32")
    warm.local_machine(other)
    assert other.persist == "x"


def _entry(target, persist, user="u", secret="s"):
    return {"Type": 1, "TargetName": target, "UserName": user, "CredentialBlob": secret.encode("utf-16"),
            "Comment": "Stored using python-keyring", "Persist": persist}


class FakeCred:
    CRED_TYPE_GENERIC = 1

    def __init__(self, entries):
        self.entries = entries
        self.written = []

    def CredEnumerate(self, pattern, flags):  # noqa: N802 (win32cred's name)
        import fnmatch

        hits = [e for e in self.entries if fnmatch.fnmatchcase(e["TargetName"], pattern)]
        if not hits:
            raise OSError(1168, "not found")
        return hits

    def CredWrite(self, credential, flags):  # noqa: N802
        self.written.append(credential)


def test_old_enterprise_entries_move_with_the_same_secret():
    cred = FakeCred([
        _entry("twitch/oauth@SprigCast", warm.ENTERPRISE, "twitch/oauth", '{"access_token": "a"}'),
        _entry("SprigCast", warm.ENTERPRISE, "out-3", "live_key"),
        _entry("kick/oauth@SprigCast", warm.LOCAL_MACHINE, "kick/oauth"),  # already local
        _entry("SprigCast control", warm.ENTERPRISE, "secret"),
        _entry("SprigCastOther", warm.ENTERPRISE),  # not ours
        _entry("git:https://github.com", warm.ENTERPRISE),  # not ours
    ])
    assert warm.move_to_local(cred) == 3
    targets = {c["TargetName"]: c for c in cred.written}
    assert set(targets) == {"twitch/oauth@SprigCast", "SprigCast", "SprigCast control"}
    assert targets["twitch/oauth@SprigCast"]["CredentialBlob"] == '{"access_token": "a"}'
    assert targets["twitch/oauth@SprigCast"]["UserName"] == "twitch/oauth"
    assert all(c["Persist"] == warm.LOCAL_MACHINE for c in cred.written)
    assert warm.move_to_local(FakeCred([])) == 0


def test_moving_never_raises():
    class Broken(FakeCred):
        def CredWrite(self, credential, flags):  # noqa: N802
            raise OSError("denied")

    assert warm.move_to_local(Broken([_entry("SprigCast", warm.ENTERPRISE)])) == 0
    assert warm.move_to_local() == 0 or sys.platform == "win32"  # nothing to do off Windows


def test_the_credential_calls_come_from_pywin32_ctypes_first(monkeypatch):
    """The build ships pywin32-ctypes (keyring's), not pywin32: `import win32cred` failed at every start."""
    import sys
    import types

    from sprigcast.core import warm

    fake = types.ModuleType("win32ctypes.pywin32.win32cred")
    pkg, sub = types.ModuleType("win32ctypes"), types.ModuleType("win32ctypes.pywin32")
    sub.win32cred, pkg.pywin32 = fake, sub
    monkeypatch.setitem(sys.modules, "win32ctypes", pkg)
    monkeypatch.setitem(sys.modules, "win32ctypes.pywin32", sub)
    monkeypatch.setitem(sys.modules, "win32ctypes.pywin32.win32cred", fake)
    monkeypatch.setitem(sys.modules, "win32cred", None)  # no pywin32
    assert warm._win32cred() is fake
