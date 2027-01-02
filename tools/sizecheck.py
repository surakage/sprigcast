"""Size check (U1, 2026-12-09): every window and pop-up at 1024x768, 1280x800, 1366x768, 1920x1080 and 4K, failing on
anything cut or off its screen. Layout cuts kept coming back one screen at a time (the Linux leaf panel at 1280, the
Rewards bottom, the Captions pop-up), and only the main window and Settings were checked before.

    python tools/sizecheck.py                 # every screen, every window: a table, exit 1 when anything is cut
    python tools/sizecheck.py 1280x800        # one screen
    python tools/sizecheck.py 1280x800 rewards optimize   # one screen, some windows
    python tools/sizecheck.py --pictures out  # also a picture of each window with a problem
    SIZECHECK_ALL_PICTURES=1 python tools/sizecheck.py --pictures out   # a picture of every window

Each screen runs in its own process on Qt's offscreen platform, given that screen's size and pixel ratio, with the
system's own fonts (so CI runs it on Windows, macOS and Linux). Each window is opened the way the app opens it; a
pop-up is checked once it's up (QDialog.exec is swapped for "show, check, close"), a window once its opener returns.

What counts as cut:
- "off screen": the window runs past the free part of its screen (a taskbar or Ubuntu's top bar and dock taken off).
- "outside": a shown widget runs past the edge of the widget holding it (a scroll area's contents excepted, below).
- "sideways": a scroll area with no sideways scroll bar holds contents wider than it shows (the leaf panel at 1280).
- "text": a label or button's words are wider than the room it has, with no wrapping or … of its own.
- "smallest": any of those again once a window you can resize is dragged down to its smallest size
  (app/size_limits.py; SIZECHECK_SMALLEST=0 skips it).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# name: (width, height, pixel ratio, free part as (left, top, right, bottom) taken off for the system's bars)
# A window that fails to open with one of these is a fault in the code (or in this check's own list), not this machine.
CODE_FAULTS = (NameError, ImportError, AttributeError, TypeError)

SCREENS = {
    "1024x768": (1024, 768, 1.0, (0, 0, 0, 48)),     # a small laptop, Windows taskbar
    "1280x800": (1280, 800, 1.0, (64, 32, 0, 0)),     # Ubuntu: top bar and the dock on the left (Lichen's VM)
    "1366x768": (1366, 768, 1.0, (0, 0, 0, 48)),     # the most common laptop, Windows taskbar
    "1920x1080": (1920, 1080, 1.0, (0, 0, 0, 48)),
    "4K": (3840, 2160, 1.5, (0, 0, 0, 72)),          # 4K at Windows' usual 150%: 2560x1440 in Qt's pixels
}

# name: code run with the main window as `w` (and `col`, its collection). Pop-ups opened through exec are checked
# as they come up; anything shown without exec is checked once the code returns.
WINDOWS = {
    "main-live": "w._set_mode('live')",
    "main-live-editing": "w._set_mode('live'); w.live_side.set_editing(True)",
    "main-live-sounds": "live_sounds(w, col)",
    "main-build": "w._set_mode('build')",
    "main-build-sprig-vertical": ("w._set_mode('build'); w.selected_scene_id = next((x.id for x in col.scenes "
                                  "if x.kind == 'part'), w.selected_scene_id); w.canvas_tabs.setCurrentIndex(1)"),
    "main-build-leaf": "w._set_mode('build'); pick_leaf(w, col)",
    "main-build-names": "w._set_mode('build'); long_names(w, col)",
    "main-build-ad-break": "w._set_mode('build'); ad_break_card(w, col)",
    "main-build-word-bloom": "w._set_mode('build'); word_bloom_card(w, col)",
    "word-bloom-settings": "w._edit_source_settings(word_bloom_card(w, col))",
    "main-build-critter-catch": "w._set_mode('build'); plugin_card(w, col, 'critter_catch', 'Critter Catch')",
    "critter-catch-settings": "w._edit_source_settings(plugin_card(w, col, 'critter_catch', 'Critter Catch'))",
    "acorn-toss-settings": "w._edit_source_settings(plugin_card(w, col, 'acorn_toss', 'Acorn Toss'))",
    "chat-walkers-settings": "w._edit_source_settings(plugin_card(w, col, 'chat_walkers', 'Chat Walkers'))",
    "chat-walkers-fights-on": ("c = plugin_card(w, col, 'chat_walkers', 'Chat Walkers'); c.settings.update(duels=True, "
                               "royale=True, viewer_royale=True, teams=True, tourney=True); w._edit_source_settings(c)"),
    "settings-my-setup": "w._open_settings('My Setup')",
    "settings-general-startup": "w._open_settings('General/Startup')",
    "settings-general-going-live": "w._open_settings('General/Going Live')",
    "settings-general-editing": "w._open_settings('General/Editing')",
    "settings-general-privacy": "w._open_settings('General/Privacy')",
    "settings-general-backup": "w._open_settings('General/Backup')",
    "settings-look-theme": "w._open_settings('Look/Theme')",
    "settings-look-preview": "w._open_settings('Look/Preview')",
    "settings-stream-destinations": "w._open_settings('Stream/Destinations')",
    "settings-stream-quality": "w._open_settings('Stream/Quality')",
    "settings-video-canvases": "w._open_settings('Video/Canvases')",
    "settings-video-virtual-camera": "w._open_settings('Video/Virtual Camera')",
    "settings-video-this-pc": "w._open_settings('Video/This PC')",
    "settings-recording-where": "w._open_settings('Recording/Where')",
    "settings-recording-quality": "w._open_settings('Recording/Quality')",
    "settings-recording-clips": "w._open_settings('Recording/Clips')",
    "settings-hotkeys": "w._open_settings('Hotkeys')",
    "settings-connections-apps": "w._open_settings('Connections/Apps')",
    "settings-connections-remote-control": "w._open_settings('Connections/Remote Control')",
    "settings-updates-updates": "w._open_settings('Updates/Updates')",
    "settings-updates-about": "w._open_settings('Updates/About')",
    "settings-place": "w._open_settings('Stream', output_id=next(o.id for o in col.outputs))",
    "plugin-store": "w.open_plugin_store()",
    "brand-kit": "w.open_brand_kit()",
    "rewards": "w.open_rewards()",
    "phone-chat": "w.open_phone_chat()",
    "chat-bot": "w.open_chat_bot()",
    "chat-bot-automod": "w.open_chat_bot('automod')",
    "chat-bot-sap": "w.open_chat_bot('sap')",
    "chat-bot-add-sap": ("__import__('sprigcast.app.modal', fromlist=['x']).modal(__import__('sprigcast.app.sap_page', fromlist=['x']).AddSapDialog(w, "
                         "lambda job, back: None))"),
    "chat-bot-presets": ("__import__('sprigcast.app.modal', fromlist=['x']).modal(__import__('sprigcast.app.ready_made', fromlist=['x']).ReadyMadeDialog(w, "
                         "{'lurk'}))"),
    "chat-bot-replies": ("__import__('sprigcast.app.modal', fromlist=['x']).modal(__import__('sprigcast.app.chat_bot_window', fromlist=['x']).RepliesDialog(w, "
                         "{'twitch': 'Go show {target} some love! They were last seen playing {targetgame}. ' * 4}, "
                         "['twitch', 'kick', 'youtube'], 'so'))"),
    "add-sound": "w._sound_strip_menu(None, None)",
    "sound-devices": "w.open_sound('devices')",
    "sound-split": "w.open_sound('split')",
    "sound-loudness": "w.open_sound('loudness')",
    "sound-sounds": "w.open_sound('sounds')",
    "sound-ducking": "w.open_sound('ducking')",
    "sound-tracks": "w.open_sound('tracks')",
    "lights": "w.open_lights()",
    "lights-two": "two_lights(); lights_page('lights')",
    "lights-rules": "two_lights(); lights_page('rules')",
    "lights-color": "two_lights(True); lights_page('lights')",
    "lights-viewers": "two_lights(True); lights_page('viewers')",
    "optimize": "w.open_optimizer()",
    "getting-started": "w.open_getting_started()",
    "garden-check": "w._open_garden_check()",
    "doctor": "w._open_doctor()",
    "shortcuts": "w._show_shortcuts()",
    "about": "w._show_about()",
    "support": "w._open_tip_page()",
    "report": "w.report_problem()",
    "ducking": "w.open_sound('ducking')",
    "stream-details": "w.open_stream_details()",
    "help": "w.open_help()",
    "phone-guests-add": "w.open_phone_guests('add')",
    "phone-guests-guest": "w.open_phone_guests('guest')",
    "ext-requests": "w.open_twitch_extension().open_page('requests')",
    "ext-earnings": "w.open_twitch_extension().open_page('earnings')",
    "ext-waiting": "w.open_twitch_extension().open_page('waiting')",
    "ext-perks": "w.open_twitch_extension().open_page('perks')",
    "sound-types": "w._edit_sound_type()",
    "live-states": "w._edit_states(col.scenes[0].id)",
    "guest-link": "w.open_guest_link()",
    "co-stream": "__import__('sprigcast.app.co_stream_card', fromlist=['x']).ask_co_stream(w)",
    "place-twitch": "w._open_place(col.outputs[0].id)",
    "sound-pop": "w._open_sound_pop(first_sound(col))",
    "sound-pop-more": "__import__('PySide6.QtCore', fromlist=['x']).QTimer.singleShot(0, lambda: w._sound_pop._turn(1)); w._open_sound_pop(first_sound(col))",
    "sound-pop-file": "w._open_sound_pop(sound_file(col))",
    "sound-pop-file-more": "__import__('PySide6.QtCore', fromlist=['x']).QTimer.singleShot(0, lambda: w._sound_pop._turn(1)); w._open_sound_pop(sound_file(col))",
    "filters": "w._open_filters(first_sound(col))",
    "palette": "w._open_palette()",
}
# Every leaf kind's settings pop-up is added by name "leaf-<kind>" (see _leaf_windows).

SETTLE = float(os.environ.get("SIZECHECK_SETTLE", "2.5"))  # seconds a window gets to finish laying itself out
NOT_TEXT = ("QLineEdit", "QTextEdit", "QPlainTextEdit", "QSpinBox", "QDoubleSpinBox", "QComboBox")


def _leaf_kinds() -> list[str]:
    from sprigcast.core import source

    return sorted(source._REGISTRY)


# The parent: runs each screen in its own process --------------------------------------------------------------------

def _config(name: str) -> Path:
    width, height, ratio, _bars = SCREENS[name]
    data = {"synchronousWindowSystemEvents": True, "windowFrameMargins": False,
            "screens": [{"name": name, "x": 0, "y": 0, "width": int(width / ratio), "height": int(height / ratio),
                         "logicalDpi": int(os.environ.get("SIZECHECK_DPI", "96")), "logicalBaseDpi": 96, "dpr": ratio}]}
    path = Path(tempfile.mkdtemp(prefix="sizecheck-")) / "screen.json"
    path.write_text(json.dumps(data))
    return path


SCREEN_S = int(os.environ.get("SIZECHECK_SCREEN_S", "420"))  # one screen's windows (macOS CI: ~20 min); a hung window is stopped sooner (faulthandler, WINDOW_S)


def _watch(args: list[str], env: dict, cwd: Path, log: Path):
    """Run the child, passing its log on line by line; stop it (and what it started) after SCREEN_S."""
    started = time.monotonic()
    shown = 0
    with open(log, "w", encoding="utf-8", errors="replace") as err:
        child = subprocess.Popen(args, env={**env, "PYTHONUNBUFFERED": "1"}, cwd=cwd, stderr=err)
        while True:
            try:
                code = child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                code = None
            text = log.read_text(encoding="utf-8", errors="replace")
            if len(text) > shown:
                for line in text[shown:].splitlines():
                    if line.startswith(("start ", "open ", "skip ", "FIND ", "Thread", "  File", "Fatal", "Current thread", "Traceback")):
                        print(f"  | {line}", file=sys.stderr, flush=True)
                shown = len(text)
            if code is not None:
                return code
            if time.monotonic() - started > SCREEN_S:
                print(f"  | stopped after {SCREEN_S} s", file=sys.stderr, flush=True)
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(child.pid)], capture_output=True, check=False)
                else:
                    child.kill()
                child.wait(timeout=30)
                return "timeout"


def run(screens: list[str], names: list[str], pictures: str | None) -> int:
    found: dict[str, dict] = {}
    for screen in screens:
        out = Path(tempfile.mkdtemp(prefix="sizecheck-")) / "result.json"
        config = _config(screen)
        # (Windows CI) Qt splits the platform's settings at ":", so "configfile=C:\\…" lost its drive and Qt stopped:
        # the child runs in the file's folder and names it alone
        env = {**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={config.name}",
               "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "src"), os.environ.get("PYTHONPATH", "")])),
               "QT_SCALE_FACTOR": "1"}
        args = [sys.executable, str(Path(__file__).resolve()), "--child", screen, str(out),
                str(Path(pictures).resolve()) if pictures else "", *names]
        started = time.monotonic()
        log = config.parent / "child.log"
        # (Windows CI ran 35 minutes with nothing said) the child's lines are passed on as they come, so a hang
        # names the window it hung on, and a child past SCREEN_S is stopped with everything it started
        code = _watch(args, env, config.parent, log)
        if not out.exists():
            print(log.read_text(encoding="utf-8", errors="replace")[-6000:], file=sys.stderr)
            found[screen] = {"(screen)": [f"the check stopped (exit {code})"]}
            continue
        found[screen] = json.loads(out.read_text())
        print(f"{screen}: {len(found[screen])} windows in {time.monotonic() - started:.0f} s", flush=True)
    bad = 0
    for screen, windows in found.items():
        for name, problems in windows.items():
            for problem in problems:
                bad += 1
                print(f"CUT  {screen:<10} {name:<22} {problem}")
    print(f"{bad} problems" if bad else "Everything fits.")
    return 1 if bad else 0


# The child: one screen --------------------------------------------------------------------------------------------

def _free(screen_name: str, geometry):
    from PySide6.QtCore import QRect

    left, top, right, bottom = SCREENS[screen_name][3]
    ratio = SCREENS[screen_name][2]
    return QRect(geometry.x() + int(left / ratio), geometry.y() + int(top / ratio),
                 geometry.width() - int((left + right) / ratio), geometry.height() - int((top + bottom) / ratio))


def _shown(widget) -> bool:
    return widget.isVisible() and widget.width() > 0 and widget.height() > 0


def _scrolled_contents(widget) -> bool:
    """A scroll area's contents (or its viewport): allowed to be bigger than what shows; checked on their own."""
    from PySide6.QtWidgets import QAbstractScrollArea

    parent = widget.parentWidget()
    if parent is None:
        return False
    holder = parent.parentWidget()
    return isinstance(holder, QAbstractScrollArea) and parent is holder.viewport() or isinstance(parent,
                                                                                                    QAbstractScrollArea)


def _label(widget) -> str:
    name = type(widget).__name__
    words = ""
    text = getattr(widget, "text", None)
    if callable(text):
        try:
            words = str(text())[:30]
        except Exception:  # noqa: BLE001
            words = ""
    title = widget.objectName() or ""
    return f"{name}{'#' + title if title else ''}{' “' + words + '”' if words else ''}"


def _text_cut(widget) -> str | None:
    from PySide6.QtWidgets import QAbstractButton, QLabel

    name = type(widget).__name__
    if name in NOT_TEXT or getattr(widget, "elides", False):
        return None
    if isinstance(widget, QLabel):
        if widget.wordWrap() or widget.pixmap() is not None and not widget.pixmap().isNull():
            return None
        text = widget.text()
        if not text or widget.textFormat() == 1 or "<" in text:  # rich text: measured by its own layout
            return None
        if type(widget).paintEvent is not QLabel.paintEvent:
            return None  # draws its own words (an elided label)
        need = max(widget.fontMetrics().horizontalAdvance(line) for line in text.split("\n"))
        room = widget.contentsRect().width() - 2 * widget.margin() - 2 * widget.indent() if widget.indent() > 0 \
            else widget.contentsRect().width() - 2 * widget.margin()
        if need > room + 2:
            return f"text cut: {_label(widget)} needs {need} px, has {room}"
        return None
    if isinstance(widget, QAbstractButton):
        text = widget.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
        if not text or type(widget).paintEvent is not type(widget).__mro__[1].paintEvent and \
                type(widget).__module__.startswith("sprigcast"):
            return None  # a button that draws itself
        need = widget.fontMetrics().horizontalAdvance(text)
        if not widget.icon().isNull():
            need += widget.iconSize().width() + 4
        hint = widget.minimumSizeHint().width()
        room = widget.width()
        if need > room and hint > room + 2:
            return f"text cut: {_label(widget)} needs {hint} px, has {room}"
    return None


def _cut_early(widget) -> str | None:
    """(Lichen, build 19) "…" where the whole words fit: a label that cuts its own words, fitted before it had its
    style or its width, and not fitted again."""
    full = getattr(widget, "_full", None)
    if full is None:
        full = getattr(widget, "full", None)
    if not isinstance(full, str) or not full:
        return None
    try:
        shown = getattr(widget, "_shown") if hasattr(widget, "_shown") else widget.text()
    except Exception:  # noqa: BLE001 (no words of its own)
        return None
    if not isinstance(full, str) or not full or not isinstance(shown, str) or shown == full or "…" not in shown:
        return None
    room = widget.contentsRect().width()
    icon = getattr(widget, "icon", None)
    if callable(icon) and hasattr(widget, "iconSize") and not icon().isNull():
        room -= widget.iconSize().width() + 8
    need = widget.fontMetrics().horizontalAdvance(full)
    if need <= room:
        return f"cut early: {_label(widget)} shows {shown!r} with room for {full!r} ({need} of {room} px)"
    return None


def check(window, screen_name: str) -> list[str]:
    """What's cut or off the screen in this window right now."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QScrollArea, QWidget

    QApplication.processEvents()
    problems: list[str] = []
    screen = window.screen() or QApplication.primaryScreen()
    free = _free(screen_name, screen.geometry())
    frame = window.frameGeometry()
    if not free.adjusted(-1, -1, 1, 1).contains(frame):
        problems.append(f"off screen: {frame.x()},{frame.y()} {frame.width()}x{frame.height()} on a free "
                        f"{free.width()}x{free.height()} at {free.x()},{free.y()}")
    for widget in window.findChildren(QWidget):
        if not _shown(widget) or widget.isWindow() or QWidget.window(widget) is not window:
            continue
        parent = widget.parentWidget()
        if parent is None:
            continue
        if isinstance(widget, QScrollArea) and widget.widget() is not None:
            from PySide6.QtCore import Qt

            inner = widget.widget()
            if (widget.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff and _shown(inner)
                    and inner.width() > widget.viewport().width() + 1):
                problems.append(f"sideways: {_label(widget)} shows {widget.viewport().width()} px of "
                                f"{inner.width()} ({_label(inner)}, inside {_label(window)})")
        if not _scrolled_contents(widget) and not isinstance(parent, QAbstractScrollArea):
            room = QRect(0, 0, parent.width(), parent.height()).adjusted(-1, -1, 1, 1)
            if not room.contains(widget.geometry()) and room.intersects(widget.geometry()):
                # only the part showing counts: a widget hidden past an edge on purpose (a slide-out) is skipped
                visible = widget.visibleRegion().boundingRect()
                if visible.width() < widget.width() - 1 or visible.height() < widget.height() - 1:
                    g = widget.geometry()
                    problems.append(f"outside: {_label(widget)} at {g.x()},{g.y()} {g.width()}x{g.height()} in "
                                    f"{_label(parent)} {parent.width()}x{parent.height()}")
        cut = _text_cut(widget) or _cut_early(widget)
        if cut and widget.visibleRegion().boundingRect().width() > 0:
            problems.append(cut)
    return problems


def child(screen_name: str, out: str, pictures: str, names: list[str]) -> None:
    import faulthandler

    # (Windows CI: every screen stopped at 420 s before the first window) the start says where it waits too
    print(f"start {screen_name}: Qt", file=sys.stderr, flush=True)
    faulthandler.dump_traceback_later(150, exit=True, file=sys.stderr)
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings, QTimer
    from PySide6.QtGui import QScreen
    from PySide6.QtWidgets import QApplication, QDialog, QWidget
    import shiboken6

    keyring.get_password = lambda *a: None
    app = QApplication([sys.argv[0]])
    QCoreApplication.setOrganizationName("SprigCastSizeCheck")
    QCoreApplication.setApplicationName(screen_name)
    QSettings().clear()
    QSettings().setValue("tour/offered", True)
    if os.environ.get("SIZECHECK_THEME"):  # a picture run in another theme, e.g. "morning" for Light
        QSettings().setValue("general/theme", os.environ["SIZECHECK_THEME"])
    real_free = QScreen.availableGeometry
    QScreen.availableGeometry = lambda self: _free(screen_name, self.geometry())  # the bars taken off
    from sprigcast.app import theme

    if os.environ.get("SIZECHECK_BASE_PT"):  # the system's own text size: GNOME gives Qt 11 pt (Lichen's Ubuntu)
        base = app.font()
        base.setPointSizeF(float(os.environ["SIZECHECK_BASE_PT"]))
        app.setFont(base)
    theme.apply_theme(app)
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SceneItem, SourceConfig

    folder = Path(tempfile.mkdtemp(prefix="sizecheck-garden-"))
    if os.environ.get("SIZECHECK_GARDEN"):  # a fuller garden than the starter one (long names, many sounds)
        import shutil

        shutil.copy(os.environ["SIZECHECK_GARDEN"], folder / "scenes.json")
    col = load_collection(folder / "scenes.json")
    def startup_exec(dialog) -> int:  # a CI runner has no graphics driver: the "can't start its graphics"
        print(f"start {screen_name}: answered {dialog.windowTitle()!r} at start", file=sys.stderr, flush=True)
        dialog.reject() if hasattr(dialog, "reject") else dialog.close()  # message waited for a click forever
        return 0

    QDialog.exec = startup_exec
    QDialog.exec_ = startup_exec
    print(f"start {screen_name}: main window", file=sys.stderr, flush=True)
    w = MainWindow(col, folder / "scenes.json")
    print(f"start {screen_name}: shown", file=sys.stderr, flush=True)
    free = _free(screen_name, app.primaryScreen().geometry())
    w.setGeometry(free)
    if os.environ.get("SIZECHECK_WINDOW"):  # a window smaller than the screen, e.g. Lichen's 1085x675 on 1280x800
        ww, wh = (int(v) for v in os.environ["SIZECHECK_WINDOW"].lower().split("x"))
        w.setGeometry(free.x(), free.y(), min(ww, free.width()), min(wh, free.height()))
    w.show()
    app.processEvents()
    faulthandler.cancel_dump_traceback_later()
    results: dict[str, list[str]] = {}
    current = {"name": ""}

    def settle(seconds: float = 0.4) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)

    def record(window) -> None:
        problems = check(window, screen_name)
        for _ in range(3):  # (a slow CI runner caught Settings half laid out) only what stays cut counts
            if not problems:
                break
            settle(1.5)
            again = check(window, screen_name)
            problems = [p for p in again if p in problems] if again != problems else again
            if again == problems:
                break
        if window is not w and os.environ.get("SIZECHECK_FIND"):  # (a tool) the smallest width and height that fit
            opened = window.size()
            window.setMinimumSize(0, 0)

            def fits(width: int, height: int) -> bool:
                window.resize(width, height)
                settle(0.6)
                return not [p for p in check(window, screen_name) if not p.startswith("off screen")]

            def least(lo: int, hi: int, at) -> int:
                while hi - lo > 8:
                    mid = (lo + hi) // 2
                    lo, hi = (lo, mid) if fits(*at(mid)) else (mid, hi)
                return hi

            wide = least(300, opened.width(), lambda x: (x, opened.height()))
            tall = least(200, opened.height(), lambda y: (opened.width(), y))
            print(f"FIND {current['name']} {type(window).__name__} opened {opened.width()}x{opened.height()} "
                  f"least width {wide} least height {tall} both-ok {fits(wide, tall)}", file=sys.stderr, flush=True)
            window.resize(opened)
            settle(0.4)
            problems = check(window, screen_name)
        if window is not w and os.environ.get("SIZECHECK_SMALLEST", "1") != "0" and window.minimumSize() != window.maximumSize():
            # (user 12-27: "i shrunk the plugin store and it clipped and warped") a pop-up you can resize is
            # checked again at the smallest size it lets you drag it to
            small = window.minimumSize()
            window.resize(small)
            settle(SETTLE)
            problems += [f"smallest {window.width()}x{window.height()}: {p}" for p in check(window, screen_name)
                         if not p.startswith("off screen")]  # (where it sits is the opener's; this is its size)
        if window is not w:
            problems = [f"[{type(window).__name__}] {p}" for p in problems]
        results.setdefault(current["name"], []).extend(problems)
        if pictures and (problems or os.environ.get("SIZECHECK_ALL_PICTURES")):
            Path(pictures).mkdir(parents=True, exist_ok=True)
            window.grab().save(str(Path(pictures) / f"{screen_name}-{current['name']}-{type(window).__name__}.png"))

    def fake_exec(dialog) -> int:
        dialog.show()
        settle(SETTLE)  # (Settings builds its pages in slices after it shows)
        step = int(os.environ.get("SIZECHECK_STEP", "0") or 0)  # a plugin's tabbed steps: check this tab (from 1)
        pill = getattr(dialog, "step_pill", None)
        if step and pill is not None and pill.group.button(step - 1) is not None:
            pill.group.button(step - 1).click()
            settle(SETTLE)
        if current["name"] == "chat-bot" and hasattr(dialog, "keys"):
            # (Hemlock 12-25) the Chat window grew taller than the screen after Setup, then any page: walk them all,
            # so a page that asks for more height than the screen has shows here
            for key in dialog.keys:
                dialog.open_page(key)
                settle(0.2)
            dialog.open_page(dialog.keys[0])
            settle(SETTLE)
        try:
            record(dialog)
        finally:
            dialog.reject() if hasattr(dialog, "reject") else dialog.close()
        return 0

    QDialog.exec = fake_exec
    QDialog.exec_ = fake_exec

    def pick_leaf(win, collection) -> None:
        show = collection.active_scene("horizontal")
        collection.sources.append(SourceConfig(id="sizecheck-leaf", kind="color", name="Color Leaf",
                                               settings={"width": 640, "height": 360}))
        show.items.append(SceneItem(source="sizecheck-leaf"))
        win.selected_scene_id = show.id
        win._refresh_sources()
        win.source_list.setCurrentRow(0)

    def long_names(win, collection) -> None:
        """Lichen, build 19 Ubuntu: "Night backg…" beside a lone lock, "Bloom pa…" beside Also in, "Starting soon (v…"."""
        show = collection.active_scene("horizontal")
        show.name = "Starting soon (vertical)"
        for sid, name, locked in (("sizecheck-night", "Night background", True), ("sizecheck-panel", "Bloom panel", False)):
            collection.sources.append(SourceConfig(id=sid, kind="color", name=name, settings={"width": 640, "height": 360}))
            item = SceneItem(source=sid)
            item.locked = locked
            show.items.append(item)
        win.selected_scene_id = show.id
        win._refresh_scenes()
        win._refresh_sources()
        win.source_list.setCurrentRow(len(show.items) - 1)

    def ad_break_card(win, collection) -> None:
        """(user 2026-12-19) the Ad Break card on Vertical, its sprig picked: the box must be the card."""
        import sprigcast.store.ad_break  # noqa: F401 (registers its kind, as an added store plugin does)
        from sprigcast.core.source import source_class

        canvas = collection.canvases[1] if len(collection.canvases) > 1 else collection.canvases[0]
        show = collection.active_scene(canvas.id)
        cls = source_class("ad_break")
        collection.sources.append(SourceConfig(id="sizecheck-ad", kind="ad_break", name="Ad Break",
                                               settings=dict(cls.defaults)))
        collection.own_sprig(show, "sizecheck-ad", tuple(cls.own_sprig), "Ad Break", cls.own_sprig_corner,
                             cls.own_sprig_height)
        win._changed()
        win.canvas_tabs.setCurrentIndex(collection.canvases.index(canvas))
        win.selected_scene_id = show.id
        win._refresh_all()
        win.source_list.setCurrentRow(0)

    def word_bloom_card(win, collection):
        """(user 2026-12-19) Word Bloom's game card in its own sprig on Horizontal; the leaf, for its settings."""
        return plugin_card(win, collection, "word_bloom", "Word Bloom")

    def plugin_card(win, collection, kind: str, name: str):
        """A store plugin in its own sprig on Horizontal, picked in the list; the leaf, for its settings."""
        import importlib

        from sprigcast.core.source import source_class

        importlib.import_module(f"sprigcast.store.{kind}")  # registers its kind, as an added store plugin does

        show = collection.active_scene("horizontal")
        cls = source_class(kind)
        config = SourceConfig(id=f"sizecheck-{kind}", kind=kind, name=name, settings=dict(cls.defaults))
        collection.sources.append(config)
        collection.own_sprig(show, config.id, tuple(cls.own_sprig), name, getattr(cls, "own_sprig_corner", None),
                             getattr(cls, "own_sprig_height", None))
        win._changed()
        win.selected_scene_id = show.id
        win._refresh_all()
        win.source_list.setCurrentRow(0)
        return config

    def live_sounds(win, collection) -> None:
        """Live with a sound in each group, Web Pages among them (Lichen, build 19: its last letter was cut)."""
        show = collection.active_scene("horizontal")
        for group in ("Web Pages", "Music", "SFX", "TTS"):
            sid = "sizecheck-" + group.lower().replace(" ", "-")
            collection.sources.append(SourceConfig(id=sid, kind="app_audio", name=group + " Sound",
                                                   settings={"group": group}))
            show.items.append(SceneItem(source=sid))
        win._refresh_sources()
        win._set_mode("live")
        from sprigcast.app.sound_card import Sound

        QSettings().setValue("live/sound_main_types", "Game|Music|SFX|TTS|Voice|Web Pages")
        win.live_side.show_sound([Sound("v", "Microphone", group="Voice", voice=True), Sound("g", "Game", group="Game")]
                                 + [Sound(f"s{n}", g + " Sound", group=g) for n, g in
                                    enumerate(("Web Pages", "Music", "SFX", "TTS"))])
        if os.environ.get("SIZECHECK_TRACE"):
            from PySide6.QtWidgets import QLabel

            QTimer.singleShot(1500, lambda: [print("label", repr(x.text()), x.width(), x.sizeHint().width(),
                                                   x.minimumSizeHint().width(), file=sys.stderr)
                                             for x in win.live_side.findChildren(QLabel) if x.text() in
                                             ("Web Pages", "Music", "Game", "Voice")])

    def two_lights(color: bool = False) -> None:
        """Tools > Lights with the user's two Key Lights as Control Center names them (user 2026-12-20), answering:
        nothing is asked of the network. color: and a LIFX strip, which takes colors, with viewers' colors on."""
        from sprigcast import key_lights as kl

        items = [kl.Light("elgato:a", "Elgato Key Light E920", "127.0.0.1", 9123),
                 kl.Light("elgato:b", "Elgato Key Light MK.2 5837", "127.0.0.1", 9124)]
        if color:
            items.append(kl.Light("lifx:c", "Desk Strip", "127.0.0.1", 56700, "lifx", 2500, 9000))
        kl._STORE = kl.Store(items, {}, {"on": True} if color else {})
        for x in items:
            lid = x.id
            kl._KNOWN[lid] = kl.State(True, 40, 4800, "#8000ff" if x.kind == "lifx" else "")
            kl._REACHABLE[lid] = True
        kl.read_all = kl.read = lambda *a: None
        kl.save = lambda: None
        old = getattr(w, "_lights_window", None)
        if old is not None:
            old.refresh()

    def first_sound(collection) -> str:
        return next(s.id for s in collection.sources if s.kind in ("audio_input", "audio_output", "wasapi_input",
                                                                     "wasapi_output") or "audio" in s.kind)

    def sound_file(collection) -> str:  # a sound file leaf, made for the check
        made = SourceConfig(id="sizecheck-sound-file", kind="media", name="Lofi Night Loop",
                            settings={"only": "sound"})
        if not any(s.id == made.id for s in collection.sources):
            collection.sources.append(made)
        return made.id

    windows = dict(WINDOWS)
    for kind in _leaf_kinds():
        windows[f"leaf-{kind}"] = f"leaf_settings(w, col, {kind!r})"

    def lights_page(page: str) -> None:
        """Brand Kit's Lights (0.7), on one of its own pages: the window's own page first, then the Lights part's."""
        kit = w.open_lights()
        kit.ensure("lights")
        kit._finish_lights()
        kit._lights.show_page(page)

    def leaf_settings(win, collection, kind: str) -> None:
        config = SourceConfig(id=f"sizecheck-{kind}", kind=kind, name=kind.replace("_", " ").title(), settings={})
        collection.sources.append(config)
        try:
            win._edit_source_settings(config)
        finally:
            collection.sources.remove(config)

    chosen = [n for n in windows if not names or n in names or any(n.startswith(p.rstrip("*")) for p in names
                                                                    if p.endswith("*"))]
    for name in chosen:
        current["name"] = name
        print(f"open {screen_name} {name}", file=sys.stderr, flush=True)
        # a window that hangs says where, then the screen stops (CI: Windows ran past 15 minutes with no word)
        faulthandler.dump_traceback_later(180, exit=True, file=sys.stderr)
        before = {id(x) for x in QApplication.topLevelWidgets() if x.isVisible()}
        try:
            exec(windows[name], {"w": w, "col": col, "pick_leaf": pick_leaf, "first_sound": first_sound, "sound_file": sound_file, "live_sounds": live_sounds, "long_names": long_names, "ad_break_card": ad_break_card,
                                   "word_bloom_card": word_bloom_card, "plugin_card": plugin_card,
                                 "two_lights": two_lights,
                                 "leaf_settings": leaf_settings, "lights_page": lights_page, "QTimer": QTimer})
            settle(SETTLE if name.startswith("main-") else 0.3)
        except Exception as error:  # noqa: BLE001  (a window that can't open here is named...)
            results.setdefault(name, [])
            print(f"skip {screen_name} {name}: {type(error).__name__}: {error}", file=sys.stderr)
            if isinstance(error, CODE_FAULTS):
                # ... but a fault in the code is a failure: Picture's settings failed to open on every system for
                # days ("CardDialog" not imported) with the check green, only "skip" in its log (Petal, build 16)
                results[name].append(f"didn't open: {type(error).__name__}: {error}")
                traceback.print_exc()
            elif os.environ.get("SIZECHECK_TRACE"):
                traceback.print_exc()
        if name.startswith("main-"):
            record(w)
        for top in QApplication.topLevelWidgets():  # windows shown without exec (Garden Check, Chat Bot...)
            if not shiboken6.isValid(top):  # closing one window can delete another listed here (its own pop-up)
                continue
            if (top is not w and id(top) not in before and isinstance(top, QWidget) and top.isVisible()
                    and top.isWindow() and type(top).__name__ not in ("QMenu", "V1Menu", "QToolTip", "Notes")):
                record(top)
                top.close()
        settle(0.1)
        faulthandler.cancel_dump_traceback_later()
        results.setdefault(name, [])
    QScreen.availableGeometry = real_free
    Path(out).write_text(json.dumps(results))
    os._exit(0)  # (no teardown: pages and helpers would keep it waiting)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
    else:
        rest = sys.argv[1:]
        pictures = None
        if "--pictures" in rest:
            at = rest.index("--pictures")
            pictures = rest[at + 1]
            del rest[at:at + 2]
        screens = [r for r in rest if r in SCREENS] or list(SCREENS)
        names = [r for r in rest if r not in SCREENS]
        sys.exit(run(screens, names, pictures))
