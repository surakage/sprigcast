"""Real pictures of V1 on this computer's own system (Windows, macOS or Linux), at its own fonts and scaling.

Run by .github/workflows/v1-pictures.yml on GitHub's Windows, macOS and Linux runners (user 2026-12-03: "screenshots
look good but on the actual PC they look washed, flat and not accurate"; "all three should be good"). Each picture
is made in its own run of the app: python .github/shots/realshots.py <outdir> [only-these-names...]
"""
import os, subprocess, sys, tempfile

SCREENS = {  # name: (window size, code run once the main window is up)
    "live": ((1920, 1040), "w._set_mode('live')"),
    "build": ((1920, 1040), "w._set_mode('build')"),
    "live-1366": ((1366, 740), "w._set_mode('live')"),
    "build-1366": ((1366, 740), "w._set_mode('build')"),
    "live-1024": ((1024, 700), "w._set_mode('live')"),
    "end-stream": ((1600, 900), "from sprigcast.app import message as m\nQTimer.singleShot(300, lambda: m.confirm(w, 'End the Stream?', \"You'll go offline everywhere you're live.\", 'End Stream', 'Keep Streaming'))"),
    "notice": ((1600, 900), "w.statusBar().showMessage('Offline. Last stream 0:00:09', 60000)"),
    "garden-check": ((1600, 900), "w._open_garden_check()"),
    "doctor": ((1600, 900), "w._open_doctor()"),
    "hotkeys": ((1600, 900), "w.open_hotkeys()"),
    "plugin-store": ((1600, 900), "w.open_plugin_store()"),
    "shortcuts": ((1600, 900), "w._show_shortcuts()"),
    "report": ((1600, 900), "w.report_problem()"),
    "about": ((1600, 900), "w._show_about()"),
    "support": ((1600, 900), "w._open_tip_page()"),
    "twitch-place": ((1600, 900), "w.collection.outputs[0].enhanced = True\nw._open_place('tw')"),
    "optimize": ((1600, 900), "w.open_optimizer()"),
    "settings-general": ((1600, 900), "w._open_settings('General')"),
    "settings-appearance": ((1600, 900), "w._open_settings('Appearance')"),
    "settings-stream": ((1600, 900), "w._open_settings('Stream')"),
    "settings-audio": ((1600, 900), "w._open_settings('Audio')"),
    "settings-video": ((1600, 900), "w._open_settings('Video')"),
    "settings-recording": ((1600, 900), "w._open_settings('Recording')"),
}
THEMES = ("slothbloom", "morning")  # Dark, Light
SCALES = ("1", "1.25")


SHOT_TIMEOUT_S = 90  # one picture; a stuck one is skipped and named TIMEOUT


def one(outdir, name, theme, scale):
    (width, height), code = SCREENS[name]
    # Its own APPDATA and LOCALAPPDATA: the picture app must never write the user's connection.json or api.json
    # (it overwrote connection.json, which Stream Deck reads; PC, V1 build 3 check).
    away = tempfile.mkdtemp(prefix="sprigcast-shots-")
    env = dict(os.environ, QT_SCALE_FACTOR=scale, SHOT_W=str(width), SHOT_H=str(height),
               APPDATA=os.path.join(away, "Roaming"), LOCALAPPDATA=os.path.join(away, "Local"))
    tag = f"{name}-{'dark' if theme == 'slothbloom' else 'light'}-{scale.replace('.', '_')}x"
    # Output to a file, not a pipe: on a timeout subprocess.run kills the shot and then waits for its pipes, which
    # the page helper it started still holds, so the Windows and macOS jobs waited until the job's limit (2026-12-04).
    import tempfile

    with tempfile.TemporaryFile("w+") as log:
        proc = subprocess.Popen([sys.executable, __file__, "--one", outdir, theme, tag, code], env=env, stdout=log,
                                stderr=subprocess.STDOUT, text=True)
        try:
            proc.wait(timeout=SHOT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            log.seek(0)
            said = log.read().strip().splitlines()
            print(tag, "TIMEOUT", said[-8:], flush=True)  # what the shot said last, to see where it stood
            return
        log.seek(0)
        print(tag, log.read().strip().splitlines()[-1:] or "", flush=True)


def _kill_tree(proc):
    """The shot and everything it started (the page helper and its renderers)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=30)
    else:
        try:
            import psutil

            for child in psutil.Process(proc.pid).children(recursive=True):
                child.kill()
        except Exception:  # noqa: BLE001 (psutil missing or the shot already gone)
            pass
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def shoot(outdir, theme, tag, code):
    import pathlib, tempfile, time
    import keyring
    keyring.get_password = lambda *a: None
    from PySide6.QtCore import QCoreApplication, QSettings, QTimer
    from PySide6.QtWidgets import QApplication
    QCoreApplication.setOrganizationName("SprigCastRealShots"); QCoreApplication.setApplicationName("Shots")
    app = QApplication([])
    QSettings().clear(); QSettings().setValue("general/theme", theme)
    QSettings().setValue("control/enabled", False)  # no control server: the user's own SprigCast has 4455
    from sprigcast.app import theme as th
    th.apply_theme(app)
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import ANY, Stinger, Transition, TransitionRule, Canvas, Output, Scene, SceneCollection, SceneItem, SourceConfig
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="bg", kind="color", name="Moss", settings={"color": "#224433ff"}),
          SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"group": "Voice"}),
          SourceConfig(id="game", kind="audio_output", name="Game", settings={"group": "Game"}),
          SourceConfig(id="music", kind="audio_output", name="Music", settings={"group": "Music"}),
          SourceConfig(id="alerts", kind="audio_output", name="Alerts", settings={"group": "SFX"})],
        scenes=[Scene(id="a", name="Starting Soon", canvas="horizontal", items=[SceneItem(source="bg")]), Scene(id="b", name="Gameplay", canvas="horizontal", items=[SceneItem(source="bg")]), Scene(id="c", name="Just Chatting", canvas="vertical", items=[SceneItem(source="bg")]), Scene(id="d", name="Be Right Back", canvas="horizontal", items=[SceneItem(source="bg")])],
        active_scenes={"horizontal": "a"},
        transition_rules=[TransitionRule(from_scene=ANY, to_scene="d", transition=Transition(kind="stinger", stinger=Stinger(path="C:/clips/leaves-wipe.webm", vertical_path="C:/clips/leaves-wipe-tall.webm", cut_ms=450, volume_db=-6))),
                          TransitionRule(from_scene="b", to_scene=ANY, transition=Transition(kind="fade", duration_ms=600))],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw", enabled=True),
                 Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="k/yt", enabled=True),
                 Output(id="kk", type="stream", service="kick", canvas="vertical", key_ref="k/kk", enabled=False)])
    w = MainWindow(col, pathlib.Path(tempfile.mkdtemp()) / "scenes.json")
    w.show(); w.resize(int(os.environ["SHOT_W"]), int(os.environ["SHOT_H"]))
    for _ in range(40):
        app.processEvents(); time.sleep(0.01)

    def grab():
        for _ in range(60):
            app.processEvents(); time.sleep(0.01)
        tops = [x for x in app.topLevelWidgets() if x.isVisible() and x is not w and x.width() > 60]
        target = max(tops, key=lambda x: x.width() * x.height()) if tops else w
        target.grab().save(os.path.join(outdir, tag + ".png"))
        print("saved", type(target).__name__, target.width(), target.height())
        os._exit(0)
    QTimer.singleShot(7000, grab)
    exec(code, {"w": w, "app": app, "QTimer": QTimer})
    app.exec()


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        shoot(*sys.argv[2:6])
    else:
        out = sys.argv[1]
        os.makedirs(out, exist_ok=True)
        names = sys.argv[2:] or list(SCREENS)
        for name in names:
            for theme in THEMES:
                for scale in SCALES:
                    one(out, name, theme, scale)
