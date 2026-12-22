"""Which graphics card SprigCast draws on, when the PC has more than one (user 2026-12-01: "the ability to choose the
gpu over the integrated gpu if both are available").

Settings → General → This PC → Graphics card: Automatic, or one card by name. The row shows only on a PC with two
or more cards, and only where SprigCast can act on the choice:

- Windows: the native engine draws on the chosen card. Automatic is Windows' high-performance card (the NVIDIA or
  AMD card of a laptop, sprigcore.cpp preferred_adapter), as it has been since build 10.
- Linux: the drawing (OpenGL) goes to the chosen card through PRIME offload, set before Qt starts. Automatic leaves
  the desktop's own choice. A card is used only after a check in a separate process showed OpenGL starts on it with
  those settings (a driver without offload set up would leave SprigCast with no picture); a card that failed the
  check is said in the log and the desktop's choice is kept.
- macOS: not shown. An app drawing with OpenGL already runs on a MacBook's Radeon (no automatic graphics switching
  in Info.plist), and a Mac with one chip has nothing to choose.

The choice takes effect at the next start: the drawing device is made once, when SprigCast starts.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SETTING = "general/graphics_card"  # "" = Automatic, else the card's name (Linux: its PCI slot, see Card.key)
CHECKED = "general/graphics_card_checked"  # Linux: "<key>=ok" or "<key>=failed" for the card last checked
AUTOMATIC = ""
DRM = Path("/sys/class/drm")
INTEGRATED_VENDORS = {0x8086}  # Intel's chips are always built in; AMD's and NVIDIA's are told apart below
VENDOR_NAMES = {0x8086: "Intel", 0x1002: "AMD", 0x10DE: "NVIDIA"}


@dataclass(frozen=True)
class Card:
    name: str  # as people know it: "NVIDIA GeForce GTX 1070"
    key: str  # what the setting keeps: the name on Windows, the PCI slot on Linux ("0000:01:00.0")
    built_in: bool  # the processor's own graphics, not a card of its own
    driver: str = ""  # Linux: the kernel driver ("nvidia", "amdgpu", "i915", "nouveau")
    index: int = -1  # Windows: the engine's adapter number (sprigcore.adapters order)


def chosen() -> str:
    try:
        from PySide6.QtCore import QSettings

        return str(QSettings().value(SETTING, AUTOMATIC) or AUTOMATIC)
    except Exception:
        return AUTOMATIC


def choose(key: str, settings=None) -> None:
    """Remember the card for the next start. On Linux a card picked again is checked again."""
    from PySide6.QtCore import QSettings

    settings = settings or QSettings()
    settings.setValue(SETTING, key or AUTOMATIC)
    settings.remove(CHECKED)


STARTED_WITH: str | None = None  # the choice this run started with (app/main.py)


def remember_start() -> None:
    global STARTED_WITH
    STARTED_WITH = chosen()


def waiting() -> bool:
    """A card was chosen in Settings that this run doesn't draw on yet (it starts on it next time)."""
    return STARTED_WITH is not None and chosen() != STARTED_WITH


# The cards on this PC -------------------------------------------------------------------------------------

def windows_cards(adapters=None) -> list[Card]:
    """The hardware cards the native engine can draw on, by their adapter number."""
    if adapters is None:
        try:
            from sprigcast import sprigcore

            adapters = sprigcore.adapters() if sprigcore.available() else []
        except Exception:
            adapters = []
    found: list[Card] = []
    names: dict[str, int] = {}  # two of the same card: "... (2)" tells the second apart, by name and in the setting
    for index, info in enumerate(adapters):
        if info.get("software"):
            continue
        built_in = info.get("vendor_id") in INTEGRATED_VENDORS or int(info.get("dedicated_mb", 0)) < 512
        name = info.get("name") or f"Card {index + 1}"
        names[name] = names.get(name, 0) + 1
        if names[name] > 1:
            name = f"{name} ({names[name]})"
        found.append(Card(name, name, built_in, index=index))
    return found


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _lspci_name(slot: str) -> str:
    try:
        out = subprocess.run(["lspci", "-s", slot], capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    # "01:00.0 VGA compatible controller: NVIDIA Corporation GA107M [GeForce RTX 3050 Mobile] (rev a1)"
    _, _, name = out.partition(": ")
    return name.split(" (rev")[0].strip()


def linux_cards(drm: Path = DRM, namer=_lspci_name) -> list[Card]:
    """Each graphics device the kernel lists (card0, card1...), once per PCI slot."""
    found: dict[str, Card] = {}
    try:
        entries = sorted(drm.glob("card[0-9]*"))
    except OSError:
        return []
    for entry in entries:
        if "-" in entry.name:  # card0-HDMI-A-1: a connector, not a card
            continue
        device = entry / "device"
        try:
            slot = device.resolve().name
        except OSError:
            continue
        if slot in found:
            continue
        try:
            vendor = int(_read(device / "vendor") or "0", 16)
        except ValueError:
            vendor = 0
        driver = Path(os.path.realpath(device / "driver")).name if (device / "driver").exists() else ""
        # An AMD chip in the processor has no memory of its own to speak of; a card has hundreds of MB or more.
        try:
            vram = int(_read(device / "mem_info_vram_total") or "0")
        except ValueError:
            vram = 0
        built_in = vendor in INTEGRATED_VENDORS or (vendor == 0x1002 and 0 < vram < 1 << 30)
        name = namer(slot) or f"{VENDOR_NAMES.get(vendor, 'Graphics')} ({slot})"
        found[slot] = Card(name, slot, built_in, driver=driver)
    return list(found.values())


_found: list[Card] | None = None
_finding = threading.Lock()


def warm() -> threading.Thread:
    """Looks the cards up on a thread at start, so Settings never waits for it: lspci took 402 ms on the window's
    thread while Settings warmed up (Ubuntu test PC, 0.6 test build 5)."""
    thread = threading.Thread(target=cards, name="graphics-cards", daemon=True)
    thread.start()
    return thread


def cards() -> list[Card]:
    """This PC's cards, looked up once a run (Settings asks each time it opens)."""
    with _finding:
        return _look_up()


def _look_up() -> list[Card]:
    global _found
    if _found is None:
        if sys.platform == "win32":
            _found = windows_cards()
        elif sys.platform.startswith("linux"):
            _found = linux_cards()
        else:
            _found = []
    return _found


def offered(found: list[Card] | None = None) -> bool:
    """Whether Settings shows the choice: two or more cards, on a system that acts on it."""
    return sys.platform != "darwin" and len(found if found is not None else cards()) >= 2


# Windows: the native engine's adapter -----------------------------------------------------------------------

def engine_adapter(found: list[Card] | None = None, key: str | None = None) -> int:
    """The adapter number for sprigcore.Engine: the chosen card's, or -1 (Automatic: the high-performance one).
    A card no longer in the PC counts as Automatic."""
    key = chosen() if key is None else key
    if not key:
        return -1
    found = windows_cards() if found is None else found
    card = next((c for c in found if c.key == key), None)
    if card is None:
        log.info("graphics card: %s isn't in this PC any more: drawing on the automatic one", key)
        return -1
    return card.index


# Linux: PRIME offload ----------------------------------------------------------------------------------------

def offload_env(card: Card) -> dict[str, str]:
    """The settings that send OpenGL (GLX and EGL) to this card instead of the desktop's."""
    if card.driver == "nvidia":  # NVIDIA's own driver: its render offload (driver 435 and newer)
        env = {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
               "__VK_LAYER_NV_optimus": "NVIDIA_only"}
        egl = Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json")
        if egl.exists():  # Wayland: Qt draws through EGL
            env["__EGL_VENDOR_LIBRARY_FILENAMES"] = str(egl)
        return env
    tag = "pci-" + card.key.replace(":", "_").replace(".", "_")  # Mesa's DRI_PRIME names a card by its slot
    return {"DRI_PRIME": tag}


CHECK_SCRIPT = """
import sys
from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext
app = QGuiApplication(sys.argv[:1])  # the desktop's own platform, as SprigCast itself starts
ctx = QOpenGLContext()
if not ctx.create():
    sys.exit(2)
surface = QOffscreenSurface()
surface.create()
if not ctx.makeCurrent(surface):
    sys.exit(3)
f = ctx.functions()
print(f.glGetString(0x1F01) or "")  # GL_RENDERER
"""


def check_offload(card: Card, run=subprocess.run) -> tuple[bool, str]:
    """(OpenGL starts on this card with offload_env, the renderer it named). Run in a separate Python, so a driver
    that can't do it never takes SprigCast down with it."""
    env = {**os.environ, **offload_env(card)}
    try:
        done = run([sys.executable, "-I", "-c", CHECK_SCRIPT], env=env, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    renderer = (done.stdout or "").strip().splitlines()[-1:] or [""]
    renderer = renderer[0]
    if done.returncode != 0 or not renderer:
        return False, f"exit {done.returncode}"
    if "llvmpipe" in renderer.lower() or "software" in renderer.lower():
        return False, renderer  # it fell back to drawing on the processor: worse than the built-in chip
    return True, renderer


def apply_linux(environ=None, settings=None, found: list[Card] | None = None, check=check_offload) -> str | None:
    """At start, before Qt: point OpenGL at the chosen card. Returns the card's name when it was applied. A card
    is checked once (and again after a failure only when it is picked again in Settings, which clears CHECKED)."""
    environ = os.environ if environ is None else environ
    key = chosen() if settings is None else str(settings.value(SETTING, AUTOMATIC) or AUTOMATIC)
    if not key:
        return None
    found = linux_cards() if found is None else found
    card = next((c for c in found if c.key == key), None)
    if card is None:
        log.info("graphics card: the chosen one (%s) isn't in this PC any more: the desktop's choice is used", key)
        return None
    if any(k in environ for k in ("DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD")):
        log.info("graphics card: the desktop already sends SprigCast to a card (prime-run or similar): kept")
        return None
    if settings is None:
        from PySide6.QtCore import QSettings

        settings = QSettings()
    remembered = str(settings.value(CHECKED, "") or "")
    if remembered == f"{key}=failed":
        log.info("graphics card: %s failed its check before: the desktop's choice is used (pick it again in "
                 "Settings to check again)", card.name)
        return None
    if remembered != f"{key}=ok":
        works, said = check(card)
        settings.setValue(CHECKED, f"{key}={'ok' if works else 'failed'}")
        if not works:
            log.warning("graphics card: OpenGL didn't start on %s (%s): the desktop's choice is used", card.name, said)
            return None
        log.info("graphics card: %s checked, OpenGL starts there (%s)", card.name, said)
    environ.update(offload_env(card))
    log.info("graphics card: drawing on %s (chosen in Settings)", card.name)
    return card.name
