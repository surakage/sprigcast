import os
import sys

import pytest

# Tests draw with Qt's "offscreen" platform. On Windows it finds no fonts of its own (Qt no longer ships any) and
# draws every letter as the same box, so "hi chat" and "HI CHAT" came out alike on the PC (2026-11-17). Point it at
# Windows' fonts, as the real app's Windows platform uses, before anything starts Qt.
# Browser pages are drawn in SprigCast itself in tests (the helper process has tests of its own, which start
# one on purpose): a window test with a browser source doesn't start Chromium in another process.
os.environ.setdefault("SPRIGCAST_BROWSER_IN_PROCESS", "1")
# The native engine draws everything in the app. Tests have nothing drawn unless they ask for the native one
# (or check the default itself, tests/test_sprigcore.py).
os.environ.setdefault("SPRIGCAST_ENGINE", "python")
# Plugin sources run in SprigCast in tests, unless a test starts the plugin helper itself (test_plugin_helper.py).
os.environ.setdefault("SPRIGCAST_PLUGINS_IN_PROCESS", "1")
# The capture helper is another program too: tests capture in the engine, tests/test_capture_helper.py aside.
os.environ.setdefault("SPRIGCAST_CAPTURE_IN_ENGINE", "1")
# So is the program that copies the settings while SprigCast runs (tests/test_settings_keeper.py starts it).
os.environ.setdefault("SPRIGCAST_SETTINGS_COPY_HERE", "1")
# Phones find the PC by mDNS while the API listens on the home network: tests don't answer on the machine's network
# (tests/test_phone_mdns.py starts it itself).
os.environ.setdefault("SPRIGCAST_NO_MDNS", "1")
# The New Year fireworks would play over the first window a test opens in January (tests/test_holiday_effect.py
# turns them on).
os.environ.setdefault("SPRIGCAST_NO_FIREWORKS", "1")
os.environ["SPRIGCAST_LANGUAGE"] = "en"  # tests read the English text (core/lang.py); tests of a language pick it
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))


def pytest_configure(config):
    config.addinivalue_line("markers", "real_accounts: plugin rewards checked per Twitch account")
    _collect_on_main_thread()
    _settings_in_a_folder()
    _no_real_password_store()


def _no_real_password_store():
    """A test's worker can outlive it, and the fixture below has put keyring back by then: it asked for the machine's
    own store and loaded its Linux code on that thread while the next test drew, and the whole run crashed
    (Segmentation fault in shibokensupport, 2026-12-30). A store that holds nothing answers it instead."""
    try:
        import keyring
        from keyring.backends import null
    except ImportError:
        return
    keyring.set_keyring(null.Keyring())


def _collect_on_main_thread():
    """As the app does (core/pacing.py): a collection on a test's stream or encoder thread used to free a closed
    page's widgets there, and the whole run crashed (Fatal Python error, 2026-11-18)."""
    from sprigcast.core import pacing

    pacing.collect_on_main_thread()


def _settings_in_a_folder():
    """Settings written by tests go to .ini files in a temporary folder, never the registry. On the PC, tests
    had left HKCU\\Software\\SprigCastTests and SprigCastAddMenuTest behind (2026-11-17), and a test that forgot
    to change the app's name would have written into the user's real SprigCast settings."""
    import atexit
    import shutil
    import tempfile

    try:
        from PySide6.QtCore import QSettings
    except ImportError:
        return
    folder = tempfile.mkdtemp(prefix="sprigcast-test-settings-")
    atexit.register(shutil.rmtree, folder, True)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    for scope in (QSettings.Scope.UserScope, QSettings.Scope.SystemScope):
        QSettings.setPath(QSettings.Format.IniFormat, scope, folder)


def _no_link_watch():
    """Tests make streams to servers that don't exist: the watch that asks a quiet stream's server whether it
    still answers (output/link_watch.py) stays off, so no test reaches out to the network."""
    from sprigcast.output import link_watch

    link_watch.WATCH.enabled = False


_no_link_watch()


@pytest.fixture
def qapp():
    """The app, for a test that makes widgets (pytest-qt has one too, but the check machines don't have pytest-qt)."""
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _rewards_on_any_account(monkeypatch, request):
    """Plugin rewards are per Twitch account (community.on_this_account, user 2026-12-16); tests that aren't about
    that use their picked ids as they are. tests/test_reward_gone.py checks the real thing."""
    if "real_accounts" in request.keywords:
        return
    from sprigcast import community

    monkeypatch.setattr(community, "_this_accounts", lambda key, picked: picked)
    monkeypatch.setattr(community, "on_this_account", lambda reward_id: bool(reward_id))


@pytest.fixture(autouse=True)
def _twitch_login_read_each_time(monkeypatch):
    """The login is kept 30 s in the app (twitch_auth.kept_login); tests change it between calls, so it's read each
    time here. tests/test_twitch_login_kept.py checks the keeping."""
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "LOGIN_KEPT_S", 0.0)
    monkeypatch.setattr(twitch_auth, "_login_kept", [None, -1e9])


@pytest.fixture(autouse=True)
def _keys_kept_in_memory(monkeypatch):
    """Stream keys and sign-ins saved by tests stay in memory, never in Windows Credential Manager (entries
    like "sprigcast/out-1@SprigCast" outlived a test run on the PC). A test can still patch keyring itself."""
    try:
        import keyring
    except ImportError:
        yield
        return
    saved: dict[tuple[str, str], str] = {}

    def delete_password(service, name):
        if saved.pop((service, name), None) is None:
            raise keyring.errors.PasswordDeleteError(name)

    monkeypatch.setattr(keyring, "get_password", lambda service, name: saved.get((service, name)))
    monkeypatch.setattr(keyring, "set_password", lambda service, name, value: saved.__setitem__((service, name), value))
    monkeypatch.setattr(keyring, "delete_password", delete_password)
    from sprigcast.core import password_store

    # The in-memory store answers at once, but a loaded CI runner once took over WAIT_S (1.5 s) to start and join
    # its thread: "the password box is open", a critical box, and test_stream_dialog sat in it until the 5-minute
    # timeout (PR 1584). Tests of the wait itself set their own.
    monkeypatch.setattr(password_store, "WAIT_S", 30.0)
    password_store.reset()  # a store one test made say no is asked again by the next
    _forget_saved_list()  # the store starts empty here, so does the list of what's in it (Linux, macOS)
    yield
    password_store.reset()
    _forget_saved_list()


def _forget_saved_list():
    try:
        from PySide6.QtCore import QSettings

        from sprigcast.output.keys import SAVED_LIST
    except ImportError:
        return
    QSettings().remove(SAVED_LIST)


@pytest.fixture(autouse=True)
def _twitch_sign_in_read_each_time(monkeypatch):
    """Tests swap the password store under twitch_auth: its kept copy (KEPT_S) would carry one test's sign-in into
    the next. tests/test_twitch_auth.py checks the kept copy itself."""
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "KEPT_S", 0.0)


@pytest.fixture(autouse=True)
def _frames_faster_than_real_time(monkeypatch):
    """Tests hand an encoder a second of frames in a few milliseconds, often before it has opened.

    In the app that queue is kept short while the encoder opens (Recorder.opening_queue); here every
    frame has to arrive, so let the whole queue fill as it does once the encoder runs.
    """
    from sprigcast.output import recorder

    monkeypatch.setattr(recorder.Recorder, "opening_queue", recorder.VIDEO_QUEUE)


@pytest.fixture(autouse=True)
def _no_profile_pictures(monkeypatch):
    """Alerts ask for viewers' profile pictures over the network; tests/test_avatars.py hands them in itself."""
    from sprigcast.core import avatars

    monkeypatch.setattr(avatars, "ON", [False])
    avatars.forget()


@pytest.fixture(autouse=True)
def _category_read_afresh():
    """The shared channel category (sprigcast/channel_info.py) is kept for a minute: each test reads its own."""
    from sprigcast import channel_info

    channel_info.forget()


@pytest.fixture(autouse=True)
def _reward_spam_gate_off(monkeypatch):
    """Plugin tests redeem one reward again and again with the same redemption id; the spam gate
    (community.gate) has its own tests in tests/test_reward_gate.py."""
    from sprigcast import community

    monkeypatch.setattr(community, "GATE_ON", False)
    community.gate_clear()
    community.stage_clear()  # (one redemption on screen at a time: tests/test_reward_stage.py)
    monkeypatch.setattr(community, "_queues_file", lambda: None)  # queues made in a test stay in memory


@pytest.fixture(autouse=True)
def _cards_show_at_once(monkeypatch):
    """Overlay cards fade in and out (core/showing.py) and show for their seconds when placed; tests check what a card
    shows, so here it is there (or gone) at once and a new leaf starts hidden. Fades have their own tests in
    tests/test_showing.py."""
    from sprigcast.core import showing

    monkeypatch.setattr(showing, "FADE_IN", 0.0)
    monkeypatch.setattr(showing, "FADE_OUT", 0.0)
    monkeypatch.setattr(showing, "PLACED", False)
    monkeypatch.setattr(showing, "EDITING", False)  # (a main window in Build sets it; never carried to the next test)
    monkeypatch.setattr(showing, "SAMPLES", set())


@pytest.fixture(autouse=True)
def _chat_bot_fresh(monkeypatch):
    """The chat bot keeps its settings, bot sign-in and cooldowns in memory: each test starts with none, and no
    file (a test that wants one points chat_bot._path at tmp_path)."""
    from sprigcast import chat_bot

    monkeypatch.setattr(chat_bot, "_path", lambda: None)
    chat_bot._DATA.clear()
    chat_bot._BOT_TOKENS[0] = None
    chat_bot._BROADCASTERS.clear()
    chat_bot.RUN.reset()
    chat_bot._LEDGER.clear()
    chat_bot._STORE.clear()
    chat_bot._OWNERS.update(at=-1e9, now=None)
    monkeypatch.setattr(chat_bot, "_signed_in", lambda platform: "me")  # points need an account on that place
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: None)
    from sprigcast import chat_extras

    monkeypatch.setattr(chat_extras, "_path", lambda: None)
    from sprigcast import chat_ai

    monkeypatch.setattr(chat_ai, "_path", lambda: None)  # Tools > AI: no settings or memory file, nothing heard
    monkeypatch.setattr(chat_ai, "_memory_path", lambda: None)
    chat_ai._DATA.clear()
    chat_ai._MEM.clear()
    chat_ai._MEM_READ[0] = False
    chat_ai.RECENT.clear()
    chat_ai._TALK.clear()
    chat_ai._UNLEARNED[0] = 0
    chat_ai._LEARN_FROM[0] = chat_ai._AUTO_FROM[0] = None
    chat_ai._LEARN_NOT_BEFORE[0] = -1e9
    chat_ai._AUTO_HEARD[0] = 0
    chat_ai.join_reset()
    chat_ai._VOICED.clear()
    chat_ai._VOICING[0] = 0
    from sprigcast import slothbloom_ai

    slothbloom_ai._READ[0] = False
    for kept in (slothbloom_ai._KEPT, slothbloom_ai.MONTH, slothbloom_ai._REST):
        kept.clear()
    for kept in (chat_ai.LAST, chat_ai.AUTO, chat_ai._SAID):
        kept.clear()
    chat_ai.SPEC.clear()
    chat_bot._RECAP_LAST[0] = -1e9
    # A window left by an earlier test streams nowhere: timed messages would go nowhere (tests that care set it)
    monkeypatch.setattr(chat_extras, "live_places", lambda: None)
    chat_extras.reset()
    from sprigcast import chat_unfollows

    monkeypatch.setattr(chat_unfollows, "_path", lambda: None)
    chat_unfollows.reset()
    from sprigcast import youtube_names

    monkeypatch.setattr(youtube_names, "_path", lambda: None)
    youtube_names.reset()
    chat_bot._REFUSED.clear()
    from sprigcast import sprouts

    monkeypatch.setattr(sprouts, "_path", lambda name="": None)
    sprouts.reset()


@pytest.fixture(autouse=True)
def _no_engine_lists_left_on():
    """A native bridge a test made and never closed would leave store plugins handing over lists of pictures
    (core/drawn.py ENGINE) in the next test."""
    from sprigcast.core import drawn

    drawn.ENGINE = drawn.FACES = drawn.BEAUTY = drawn.WARP = False
    yield
    drawn.ENGINE = drawn.FACES = drawn.BEAUTY = drawn.WARP = False


@pytest.fixture(autouse=True)
def _sources_closed_after_each_test():
    """Removed sources close on a helper thread (core/retire.py): let it finish and end after each test, so
    no test sees another's closing thread (some count threads)."""
    yield
    from sprigcast.core import retire

    retire.RETIRER.settle()


@pytest.fixture(autouse=True)
def _engines_stopped_after_each_test():
    """An engine a test stopped without waiting (Engine.stop(wait=False)) finishes on its "sprigcast-stop" thread:
    let it end within the test. Left running into the next test, its thread collected Python's garbage while that
    test built Qt widgets on the main thread, and the run crashed (Fatal Python error: Segmentation fault in
    retire.stop_all, Linux CI 2026-12-11, PR 1705)."""
    yield
    import threading

    for thread in threading.enumerate():
        if thread.name == "sprigcast-stop" and thread is not threading.current_thread():
            thread.join(15.0)


_EXIT_STATUS: list[int] = []


def pytest_sessionfinish(session, exitstatus):
    """Close what the tests left open and let Qt delete it while Python still runs. Left to the interpreter's own
    shutdown, Qt's wrappers were torn down after the modules they need, and the run ended in a crash (a segfault
    in Shiboken's unregisterWrapper) after every test had passed."""
    import gc

    _EXIT_STATUS[:] = [int(exitstatus)]  # pytest_unconfigure leaves with it

    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        gc.collect()


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """Last of all, once pytest has printed its summary: leave without the interpreter's own shutdown. Even after
    pytest_sessionfinish let Qt delete what it could, 3 of 25 Linux CI runs (2026-12-12/13, main included) still
    crashed on the way out after every test had passed: Shiboken and Qt objects torn down in whatever order
    the interpreter frees modules, with no Python left to say where (the summary was the last line, then exit
    code 123 from xargs). There's nothing left to check at that point, so the run ends with pytest's own exit
    code. SPRIGCAST_TESTS_SLOW_EXIT=1 keeps the normal shutdown, to look for such a crash on purpose."""
    if os.environ.get("SPRIGCAST_TESTS_SLOW_EXIT") == "1" or not _EXIT_STATUS:
        return
    import atexit

    atexit._run_exitfuncs()  # the settings folder and anything else registered still goes
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001 (a closed stream: nothing more to write anyway)
            pass
    os._exit(_EXIT_STATUS[0])


@pytest.fixture(autouse=True)
def _text_drawn_in_place(monkeypatch):
    """In the app a text that changes is drawn again on a worker (sources/text.py DRAW_ASIDE); tests that change
    a text check the new picture on the very next frame, so here it's drawn in place. test_text_plugins checks
    the worker path."""
    from sprigcast.core import painted
    from sprigcast.sources import image, text

    monkeypatch.setattr(text, "DRAW_ASIDE", False)
    monkeypatch.setattr(image, "DECODE_ASIDE", False)  # likewise a picture shown again (test_sources checks it)
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)  # and clock cards (test_text_plugins checks the lane)


@pytest.fixture(autouse=True)
def _every_feature_offered(monkeypatch):
    """Tests run on Linux but test every feature: each system's own list (core/systems.has) is tested where a
    test patches it back (tests/test_platform_only.py)."""
    from sprigcast.core import systems

    monkeypatch.setattr(systems, "has", lambda feature: True)
    monkeypatch.setattr(systems, "runs_here", lambda made_for: True)


@pytest.fixture(autouse=True)
def _awake_holds_nothing(monkeypatch):
    """A test that starts a recording on Linux or a Mac would start systemd-inhibit or caffeinate (core/awake.py):
    tests/test_awake.py checks those with stand-ins."""
    from sprigcast.core import awake

    monkeypatch.setattr(awake, "_hold_elsewhere", lambda: [])


@pytest.fixture(autouse=True)
def _capture_takes_the_windows_path(monkeypatch):
    """The capture tests were written for Windows and run on Linux CI too, so they keep the Windows path there.
    tests/test_linux_screen_capture.py turns X11 back on."""
    from sprigcast.sources import x11_enum

    monkeypatch.setattr(x11_enum, "here", lambda: False)


@pytest.fixture(autouse=True)
def _sound_plays_the_windows_way(monkeypatch):
    """Monitoring tests were written for Windows (the engine or PyAudioWPatch) and run on Linux CI too.
    tests/test_monitor_mac_linux.py picks the Mac's and Linux's ways itself."""
    from sprigcast.audio import monitor

    monkeypatch.setattr(monitor, "BACKEND", "wasapi")


@pytest.fixture
def store_imports_undone():
    """For a test that imports store plugins straight (sprigcast.store.x) to look at them all: everything they
    register (leaf kinds, effects, actions, hotkeys, menus) is taken back afterwards, and the modules forgotten, so
    later tests still find a plugin absent until it's added (test_plugin_store, test_pngtuber, test_store_effects)."""
    from sprigcast import plugin_hooks
    from sprigcast.control import native
    from sprigcast.core import filters, source

    dicts = [source._REGISTRY, source._ELSEWHERE, filters._KINDS, native._PLUGIN_ACTIONS,
             native._PLUGIN_EVENT_GROUPS]
    sets = [native._PLUGIN_EVENTS, native._PLUGIN_EVENT_NAMES]
    lists = ["_HOTKEYS", "_ON_SCREENSHOT", "_ITEM_MENUS", "_PLACE_MENUS", "_LEVEL_WATCHERS", "_TOOLS",
             "_BEFORE_SCREENSHOT", "_CHAT_MENUS", "_EVENT_WATCHERS"]
    kept = ([dict(d) for d in dicts], [set(s) for s in sets],
            {name: list(getattr(plugin_hooks, name)) for name in lists}, set(sys.modules))
    yield
    for d, was in zip(dicts, kept[0]):
        d.clear()
        d.update(was)
    for s, was in zip(sets, kept[1]):
        s.clear()
        s.update(was)
    for name, was in kept[2].items():
        getattr(plugin_hooks, name)[:] = was
    for name in set(sys.modules) - kept[3]:
        if name.startswith(("sprigcast.store.", "sprigcast_plugin_")):
            del sys.modules[name]


@pytest.fixture(autouse=True)
def _pc_never_too_busy_to_send(monkeypatch):
    """Auto-pilot keeps the bitrate when the whole PC is busy and the sender barely sent (output/autopilot.py
    BUSY_CPU): a loaded CI runner would hold the steps the steering tests expect. tests/test_autopilot.py sets it."""
    from sprigcast.output import autopilot

    monkeypatch.setattr(autopilot, "BUSY_CPU", 2.0)


@pytest.fixture(autouse=True)
def _no_ui_burst_left_over():
    """A pop-up made in one test starts a ui burst (theme.ui_burst, from CardDialog's first line); without an event
    loop its end timer never runs, and the next test saw "a pop-up is being made" (the preview held its repaint).
    Each test ends with the usual lock hand-over back."""
    yield
    import sys

    theme = sys.modules.get("sprigcast.app.theme")
    if theme is not None and getattr(theme, "_usual_switch", None) is not None:
        sys.setswitchinterval(theme._usual_switch)
        theme._usual_switch = None


@pytest.fixture(autouse=True)
def _a_fresh_quote_book():
    """The Chat Bot's quote book (chat_quotes.py) is a SQLite file: each test gets an empty one in memory."""
    from sprigcast import chat_quotes

    chat_quotes.use(":memory:")
    yield
    chat_quotes.close()


@pytest.fixture(autouse=True)
def _every_starter_line_is_answered():
    """partners.starter answers a viewer's same !starter line once in a couple of seconds (two plugins hear it);
    each test starts with nobody answered yet."""
    from sprigcast import partners

    partners._STARTED.clear()
    yield


@pytest.fixture(scope="module")
def drawing():
    """Sapwood's drawing on its own, for tests that look at pixels (tests/drawing.py)."""
    from sprigcast import sprigcore

    if not sprigcore.drawing_available():
        pytest.skip("libsprigcore isn't built here")
    from drawing import Drawing

    made = Drawing()
    yield made
    made.close()


@pytest.fixture
def on_screen(monkeypatch):
    """A garden drawn by the whole engine, one tick at a time (tests/drawing.py OnScreen): on_screen(collection)."""
    from sprigcast import sprigcore

    if not sprigcore.drawing_available():
        pytest.skip("libsprigcore isn't built here")
    from drawing import OnScreen

    monkeypatch.setenv("SPRIGCAST_ENGINE", "native")
    monkeypatch.setenv("SPRIGCAST_NO_REST", "1")
    sprigcore._lib.cache_clear()  # looked for while SPRIGCAST_ENGINE said python
    if sys.platform == "win32":  # there it is that same file
        sprigcore._media_lib.cache_clear()
    made = []

    def show(collection) -> OnScreen:
        made.append(OnScreen(collection))
        return made[-1]

    yield show
    for one in made:
        one.close()
    sprigcore._lib.cache_clear()
    if sys.platform == "win32":
        sprigcore._media_lib.cache_clear()
