"""Stream keys live in the operating system's credential store (Windows Credential Manager),
never in scenes.json. Outputs only keep the name of the entry (`key_ref`).

On Linux the store is the desktop's own (Secret Service: GNOME Keyring, KWallet). A PC without one can't save
a key, and saving says so in plain words (core/systems.py)."""

from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)

KEYRING_SERVICE = "SprigCast"

# Every read, save and delete of the password store waits for the others (Dew, PC 2026-12-23: the Twitch sign-in
# was lost at an update). All our entries share one service name, and on Windows keyring's own save is a read,
# then two writes: it moves the entry saved under the bare name "SprigCast" to "<name>@SprigCast", then writes the
# new one bare. Two saves at once (a Twitch renewal and a YouTube or Kick one) could move an old Twitch sign-in
# back over the new one: 249 of 400 tries on a stand-in Credential Manager, 0 with this lock.
STORE_LOCK = threading.RLock()

# What we learned about each entry this run. Loading keyring costs several MB (it scans installed
# packages to pick a backend), so screens that only show "key missing" hints use probably_has_key()
# and the credential store is first opened when a key is really needed (going live, editing keys).
_present: dict[str, bool] = {}
# Called (on whatever thread read the store) when a guess turned out wrong or right the other way: what showed
# "Ready" from the guess is drawn again. Destinations said "Twitch · Ready" while Garden check, opened after the
# store was read, said "Needs a stream key" (Dew row 71).
on_learned: list = []


def _learned(key_ref: str, there: bool) -> None:
    before = _present.get(key_ref, True)
    _present[key_ref] = there
    if before != there:
        for told in list(on_learned):
            try:
                told()
            except Exception:
                log.exception("keys: a listener failed")


# Linux and macOS: the names of the entries SprigCast has saved in the system's password store (QSettings, names
# only, never a secret). There, merely asking the store opens the desktop's "Choose password for new keyring" box
# on a PC that signs in by itself, and a fresh start asked about a Twitch sign-in nobody had made: the box came up
# on every fresh start with nothing explained (Ubuntu test PC, row 88). So once this list exists (a new profile
# starts it empty: start_saved_list), an entry not on it is known not to be there and the store isn't asked.
# Profiles from before the list keep asking as they did.
SAVED_LIST = "keys/saved"


def _saved_list() -> list[str] | None:
    """The saved entries' names, or None where there's no list (Windows, a profile from before it)."""
    from sprigcast.core import password_store

    if not password_store.gated():
        return None
    try:
        from PySide6.QtCore import QSettings

        settings = QSettings()
        if not settings.contains(SAVED_LIST):
            return None
        value = settings.value(SAVED_LIST, [])
        if isinstance(value, str):
            value = [value] if value else []
        return [str(v) for v in (value or [])]
    except Exception:  # noqa: BLE001  no settings to hand (a test, a tool): ask the store as before
        return None


def _note_saved(key_ref: str, there: bool) -> None:
    from sprigcast.core import password_store

    if not password_store.gated():
        return
    try:
        from PySide6.QtCore import QSettings

        names = _saved_list() or []
        if there and key_ref not in names:
            names.append(key_ref)
        elif not there and key_ref in names:
            names.remove(key_ref)
        else:
            if QSettings().contains(SAVED_LIST):
                return
        QSettings().setValue(SAVED_LIST, names)
    except Exception:  # noqa: BLE001
        log.debug("keys: saved list not updated", exc_info=True)


def start_saved_list() -> None:
    """A new profile (first start): nothing is saved yet, so nothing is asked of the store until something is."""
    from sprigcast.core import password_store

    if not password_store.gated():
        return
    from PySide6.QtCore import QSettings

    if not QSettings().contains(SAVED_LIST):
        QSettings().setValue(SAVED_LIST, [])


def known_missing(key_ref: str) -> bool:
    names = _saved_list()
    return names is not None and key_ref not in names


def key_known(key_ref: str | None) -> bool:
    """Whether this run knows if the key is there (the store answered, or the saved list says it isn't), rather
    than guessing (Petal, build 18 B2: My Setup said "Ready to Stream" from the guess while Live said "Needs a Stream
    Key" from the store)."""
    return not key_ref or key_ref in _present or known_missing(key_ref)


def learn(key_refs) -> None:
    """Ask the store about each key not known yet (on a worker: the store can be slow). Nothing is logged but
    whether each was found; never the key."""
    for ref in key_refs:
        if ref and ref not in _present:
            try:
                get_key(ref)
            except Exception as error:  # noqa: BLE001 - a store that can't be read stays a guess
                log.info("keys: couldn't ask the store about %s (%s)", ref.split(":")[0], type(error).__name__)


def probably_has_key(key_ref: str | None) -> bool:
    """Cheap guess for hints: an output only gets a key_ref when a key is saved for it."""
    if not key_ref:
        return False
    if key_ref not in _present and known_missing(key_ref):  # Linux/Mac: the saved list says so before the store
        return False  # answers (Dew row 161: "Ready" right after a restart, then "Needs a stream key")
    return _present.get(key_ref, True)


def get_key(key_ref: str | None) -> str | None:
    if not key_ref:
        return None
    if known_missing(key_ref):
        _learned(key_ref, False)
        return None
    try:
        from sprigcast.core.warm import windows_store_only

        windows_store_only()
        import keyring

        from sprigcast.core import password_store

        try:
            def read():
                with STORE_LOCK:
                    return keyring.get_password(KEYRING_SERVICE, key_ref)

            key = password_store.ask(f"reading {key_ref}", read) or None
        except password_store.Unavailable:
            return None  # said once by password_store; the key may well be there (_present left as it was)
        _learned(key_ref, key is not None)
        if key:
            from sprigcast.core import privacy

            privacy.remember_secret(key)  # a stream key or a sign-in: never in a log line
        return key
    except Exception as exc:  # no backend (some Linux setups), locked store, ...
        log.warning("could not read stream key %s: %s", key_ref, exc)
        return None


def set_key(key_ref: str, key: str) -> None:
    """Save a key, or delete it when key is empty. Raises if the credential store is unavailable."""
    from sprigcast.core.warm import windows_store_only

    windows_store_only()
    import keyring

    from sprigcast.core import password_store

    if key:
        from sprigcast.core import privacy
        from sprigcast.core.warm import local_machine

        privacy.remember_secret(key)
        backend = keyring.get_keyring() if sys.platform == "win32" else None
        if backend is not None:  # "Local computer" in Credential Manager, not Enterprise
            local_machine(backend)

        def save():
            with STORE_LOCK:
                if backend is not None and type(backend).__name__ == "WinVaultKeyring":
                    _windows_save(backend, key_ref, key)
                else:
                    keyring.set_password(KEYRING_SERVICE, key_ref, key)

        try:
            password_store.ask(f"saving {key_ref}", save)
        except keyring.errors.NoKeyringError as exc:
            from sprigcast.core import systems

            if systems.is_linux():
                raise RuntimeError(systems.NO_KEY_STORE) from exc
            raise
    elif not known_missing(key_ref):
        try:
            def delete():
                with STORE_LOCK:
                    keyring.delete_password(KEYRING_SERVICE, key_ref)

            password_store.ask(f"removing {key_ref}", delete)
        except (keyring.errors.PasswordDeleteError, keyring.errors.NoKeyringError, password_store.Unavailable):
            pass  # nothing saved, or nowhere it could have been saved
    _note_saved(key_ref, bool(key))
    _learned(key_ref, bool(key))


def _windows_save(backend, key_ref: str, key: str) -> None:
    """Save one entry in Windows Credential Manager without touching any other entry.

    keyring's own save moves whatever is under the bare name "SprigCast" (another key's entry) to its own
    "<name>@SprigCast" first, so a save racing another (here, or in a second SprigCast while one updates) could put
    an old value back. Here the entry is written under its own "<key_ref>@SprigCast", which keyring reads when the bare
    entry belongs to another name, and the bare entry is written too only when it holds this same name (keyring
    reads that one first). Readable by keyring, and by older builds, as before."""
    if len(key) > 1280:  # Credential Manager's 2560 bytes, as UTF-16: say so, not "The stub received bad data"
        raise RuntimeError(f"{key_ref} is too long for Windows Credential Manager ({len(key)} of 1280 characters)")
    compound = backend._compound_name(key_ref, KEYRING_SERVICE)
    backend._set_password(compound, key_ref, key)
    bare = backend._read_credential(KEYRING_SERVICE)
    if bare and bare["UserName"] == key_ref:
        backend._set_password(KEYRING_SERVICE, key_ref, key)
