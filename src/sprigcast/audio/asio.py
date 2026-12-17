"""ASIO audio interfaces (Windows): an interface's own low-delay driver, read and played by the engine
(native/core/src/asio_host.cpp, Steinberg's ASIO SDK under its GPLv3 option). ASIO is a trademark of Steinberg
Media Technologies GmbH.

Each driver's inputs are offered as microphones, one by one and in pairs ("ASIO: Focusrite USB ASIO · In 1
(Analogue 1)", "… · In 1+2 (…)"), and its outputs in pairs as playback devices for monitoring. The label is what
a source saves; :func:`engine_device` turns it into the engine's "asio" device text.

ASIO usually lets one app at a time use an interface, so drivers are only opened to read their channel names
and while something plays or records through them. The names are kept between runs (settings "asio/channels"),
so a driver is opened for them once, not at every start: some drivers take the computer's own sound devices
over while open (Realtek ASIO: "Speakers (UG-08S) went away, retrying" at 9 of 10 starts on the PC, build 9).
Off: SPRIGCAST_NO_ASIO=1 lists none.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time

log = logging.getLogger(__name__)

PREFIX = "ASIO: "
_LABEL = re.compile(r"^ASIO: (?P<driver>.+) · (?P<dir>In|Out) (?P<a>\d+)(?:\+(?P<b>\d+))?(?: \(.*\))?$")
RETRY_S = 60.0  # a driver that wouldn't open (another app holds it) is asked again after this, then twice as long
RETRY_MAX_S = 1800.0  # each time up to this: Realtek ASIO said nothing every few minutes all stream (Zoosie, build 15)

_lock = threading.Lock()
_channels: dict[str, tuple[list[str], list[str]]] = {}
_failed: dict[str, float] = {}  # driver -> when it last wouldn't say its channels
_waits: dict[str, float] = {}  # driver -> how long until it's asked again
_loaded = False  # the names kept from earlier runs read in
SETTING = "asio/channels"


def _read_saved() -> dict[str, tuple[list[str], list[str]]]:
    """Channel names kept from earlier runs, by driver."""
    import json

    from PySide6.QtCore import QSettings

    try:
        raw = json.loads(str(QSettings().value(SETTING, "") or "{}"))
        return {str(k): ([str(n) for n in v[0]], [str(n) for n in v[1]]) for k, v in raw.items()}
    except (ValueError, TypeError, IndexError, AttributeError):
        return {}


def _write_saved(channels: dict[str, tuple[list[str], list[str]]]) -> None:
    import json

    from PySide6.QtCore import QSettings

    QSettings().setValue(SETTING, json.dumps({k: [list(v[0]), list(v[1])] for k, v in channels.items()}))


def forget_kept(driver: str | None = None) -> None:
    """Read a driver's channel names afresh next time (all drivers' with None): its interface changed."""
    with _lock:
        if driver is None:
            _channels.clear()
        else:
            _channels.pop(driver, None)
        kept = dict(_channels)
    try:
        _write_saved(kept)
    except Exception:  # noqa: BLE001 (no settings: kept for this run only)
        log.debug("ASIO: channel names not saved", exc_info=True)


def available() -> bool:
    off = os.environ.get("SPRIGCAST_NO_ASIO", "")
    return sys.platform == "win32" and off in ("", "0")


def is_label(name: str) -> bool:
    return bool(name) and name.startswith(PREFIX) and _LABEL.match(name) is not None


def engine_device(label: str) -> str:
    """The engine's device text for a label: "asio", the driver, the first channel from 0 and how many."""
    match = _LABEL.match(label)
    if not match:
        raise ValueError(f"not an ASIO device: {label!r}")
    first = int(match["a"]) - 1
    count = 2 if match["b"] or match["dir"] == "Out" else 1
    return f"asio\t{match['driver']}\t{max(0, first)}\t{count}"


def _driver_channels(driver: str) -> tuple[list[str], list[str]] | None:
    global _loaded
    with _lock:
        if not _loaded:
            _loaded = True
            try:
                for name, found in _read_saved().items():
                    _channels.setdefault(name, found)
            except Exception:  # noqa: BLE001 (no settings: read from the drivers)
                log.debug("ASIO: kept channel names not read", exc_info=True)
        if driver in _channels:
            return _channels[driver]
        if time.monotonic() - _failed.get(driver, -1e9) < _waits.get(driver, RETRY_S):
            return None
    from sprigcast import sprigcore

    try:
        found = sprigcore.asio_channels(driver)
    except Exception as exc:  # noqa: BLE001 - another app holds it, or the driver is broken
        with _lock:
            again = driver in _failed
            _waits[driver] = min(RETRY_MAX_S, _waits.get(driver, RETRY_S / 2) * 2)
            _failed[driver] = time.monotonic()
            wait = _waits[driver]
        if not again:  # said once; asked again less and less often
            log.info("ASIO %s: no channel list (%s); asked again in %.0f s, then less often", driver, exc, wait)
        return None
    with _lock:
        _channels[driver] = found
        _failed.pop(driver, None)
        _waits.pop(driver, None)
        kept = dict(_channels)
    try:
        _write_saved(kept)
    except Exception:  # noqa: BLE001 (no settings: kept for this run only)
        log.debug("ASIO: channel names not saved", exc_info=True)
    log.info("ASIO %s: %d inputs, %d outputs (names kept for later runs)", driver, len(found[0]), len(found[1]))
    return found


def _drivers() -> list[str]:
    if not available():
        return []
    from sprigcast import sprigcore

    try:
        return sprigcore.asio_drivers()
    except Exception as exc:  # noqa: BLE001
        log.info("no ASIO driver list: %s", exc)
        return []


def _labels(driver: str, names: list[str], kind: str, singles: bool) -> list[str]:
    out: list[str] = []
    for i, name in enumerate(names):
        if singles:
            out.append(f"{PREFIX}{driver} · {kind} {i + 1} ({name})")
        if i % 2 == 0 and i + 1 < len(names):
            out.append(f"{PREFIX}{driver} · {kind} {i + 1}+{i + 2} ({name} + {names[i + 1]})")
    return out


def inputs() -> list[str]:
    """Every installed interface's inputs as microphone choices: each alone, then odd/even pairs."""
    labels: list[str] = []
    for driver in _drivers():
        found = _driver_channels(driver)
        if found:
            labels += _labels(driver, found[0], "In", singles=True)
    return labels


def outputs() -> list[str]:
    """Every installed interface's outputs in pairs, as places to hear the monitor."""
    labels: list[str] = []
    for driver in _drivers():
        found = _driver_channels(driver)
        if found:
            labels += _labels(driver, found[1], "Out", singles=False)
    return labels
