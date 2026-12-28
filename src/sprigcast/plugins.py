"""Plugins: Python files that add new source kinds.

Put a `.py` file in the plugins folder (Tools → Plugins → Store). At startup SprigCast
imports every file there, and any installed package that declares a `sprigcast.plugins`
entry point. A plugin registers sources exactly like the built-in ones:

    from sprigcast.core.source import Source, register

    @register("my_kind")
    class MySource(Source):
        label = "My source"              # shown under Sources → + → Plugins
        defaults = {"text": "hello"}     # editable in the source's Settings dialog
        ...

A plugin that fails to import is skipped and listed in the status bar; it never stops the app. The sources a plugin
of your own adds are drawn in the plugin helper process (app/plugin_helper.py), so one that raises, hangs or
crashes can't take SprigCast with it; keep a source's work inside the source (it can't reach the window from there).
Plugins run with the same rights as SprigCast itself, so only install ones you trust.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "sprigcast.plugins"
_IN_HELPER = False  # set in the plugin helper process itself (app/plugin_helper.py serve), which runs them


@dataclass
class PluginReport:
    loaded: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)  # name -> error


def load_plugins(folder: Path | None) -> PluginReport:
    import sprigcast.sources  # noqa: F401  built-in kinds first, so a plugin can't silently replace them unnoticed

    report = PluginReport()
    from sprigcast import effects  # (user 2026-12-27) the filters that were plugins, built in: before your own

    for plugin_id, error in effects.load_all().items():
        report.failed[f"{plugin_id}.py"] = error
    if folder is not None and folder.is_dir():
        for path in _store_last(sorted(folder.glob("*.py"))):
            if path.name.startswith("_"):
                continue
            error = load_plugin_file(path)
            if error is None:
                report.loaded.append(path.name)
            else:
                report.failed[path.name] = error
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            ep.load()
            report.loaded.append(ep.name)
        except Exception as exc:
            log.warning("plugin %s failed to load: %s", ep.name, exc)
            report.failed[ep.name] = f"{exc.__class__.__name__}: {exc}"
    return report


def _keep_compiled(path: Path) -> None:
    """Where Python is told not to write compiled files, one beside this plugin all the same.

    The Mac app tells it so (packaging/unix/macos_launcher.c: nothing may be written into the signed app), which also
    left every plugin in your own plugins folder to be compiled again at every start. Never for a file inside
    SprigCast itself."""
    if not sys.dont_write_bytecode or Path(__file__).resolve().parent in path.resolve().parents:
        return
    try:
        about = path.stat()
        compiled = Path(importlib.util.cache_from_source(str(path)))
        head = importlib.util.MAGIC_NUMBER + b"".join(
            (int(n) & 0xFFFFFFFF).to_bytes(4, "little") for n in (0, about.st_mtime, about.st_size))
        if compiled.exists():
            with open(compiled, "rb") as f:
                if f.read(len(head)) == head:
                    return
        import py_compile

        py_compile.compile(str(path), str(compiled), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    except Exception as exc:  # noqa: BLE001 (a plugin that doesn't compile, a folder that can't be written)
        log.debug("plugin %s: no compiled file kept: %s", path.name, exc)


def effects_folder() -> Path:
    """Where the built-in filters' files are."""
    return Path(__file__).parent / "effects"


def load_plugin_file(path: Path) -> str | None:
    """Import one plugin file (again, if it was loaded before). Returns the error, or None."""
    import sprigcast.sources  # noqa: F401

    name = f"sprigcast_plugin_{path.stem}"
    _keep_compiled(path)
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(name, None)
        log.warning("plugin %s failed to load: %s", path.name, exc)
        return f"{exc.__class__.__name__}: {exc}"
    if not _IN_HELPER and path.parent != effects_folder():  # a built-in filter has no sources: nothing for the helper
        try:
            from sprigcast.app import plugin_helper

            plugin_helper.adopt(path, name)  # your own plugin's sources run in the helper process
        except Exception:  # noqa: BLE001 - they run here, as before
            log.warning("plugin %s: its sources run in SprigCast (the helper couldn't take them)", path.name,
                        exc_info=True)
    return None


EXAMPLE = '''"""Example SprigCast plugin: a countdown timer source. Edit or copy it to make your own.

Add it with Sources → + → Plugins → Example countdown. Double-click it to change the minutes and label.
(For a countdown on stream, add Countdown from Tools → Plugins → Store: this one shows how a plugin is made.)
"""

import time

from sprigcast.core.source import register
from sprigcast.sources.text import TextSource


@register("example_countdown")
class CountdownSource(TextSource):
    label = "Example countdown"
    defaults = {**TextSource.defaults, "text": "", "minutes": 5, "label": "Starting in "}

    def __init__(self, source_id, settings):
        super().__init__(source_id, settings)
        self._started = time.monotonic()

    def update(self, settings):
        if settings.get("minutes") != self.settings.get("minutes"):
            self._started = time.monotonic()  # changing the length restarts the countdown
        super().update(settings)

    def _current_text(self):
        left = max(0, int(float(self.settings.get("minutes", 5)) * 60 - (time.monotonic() - self._started)))
        return f"{self.settings.get('label', '')}{left // 60}:{left % 60:02d}"
'''


_NEW_DOC = 'Add it with Sources → + → Plugins → Example countdown. Double-click it to change the minutes and label.\n(For a countdown on stream, add Countdown from Tools → Plugins → Store: this one shows how a plugin is made.)'
_OLD_DOC = 'Add it with Sources → + → Plugins → Countdown. Double-click it to change the minutes and label.'
_NEW_LAB = '    label = "Example countdown"\n    defaults = {**TextSource.defaults, "text": "", "minutes": 5, "label": "Starting in "}'
_OLD_LAB = '    label = "Countdown"\n    defaults = {**TextSource.defaults, "text": "", "minutes": 5, "label": "Starting in "}'
_NEW_KIND, _OLD_KIND = '@register("example_countdown")', '@register("countdown")'
# The example as earlier SprigCasts wrote it: kind "countdown", which the Countdown store plugin owns now. An untouched
# copy is brought up to date (see ensure_example), so it no longer takes the store plugin's kind.
OLD_EXAMPLE = EXAMPLE.replace(_NEW_DOC, _OLD_DOC).replace(_NEW_LAB, _OLD_LAB).replace(_NEW_KIND, _OLD_KIND)
OLD_EXAMPLES = (OLD_EXAMPLE, EXAMPLE.replace(_NEW_KIND, _OLD_KIND))  # before #532, and #532 itself


# (user 2026-12-06 "remove the example countdown") the example isn't written any more and isn't in the + menu. An
# untouched copy an earlier SprigCast wrote is kept, hidden from the menu, so countdowns already made from it go on.
HIDDEN_EXAMPLE = EXAMPLE.replace(
    '    label = "Example countdown"\n',
    '    label = "Example countdown"\n    menu_hidden = True  # no longer offered; ones already added keep working\n')


def ensure_example(folder: Path) -> None:
    """Create the plugins folder, and hide an untouched example an earlier SprigCast wrote there.

    The oldest example was kind "countdown": a countdown made from it is drawn by the Countdown store plugin now, so
    that plugin is added for you (its card, with the same minutes) when an old example is updated."""
    folder.mkdir(parents=True, exist_ok=True)
    example = folder / "countdown_example.py"
    if not example.exists():
        return
    try:
        text = example.read_text(encoding="utf-8")
        if text == HIDDEN_EXAMPLE and not _example_in_use(folder.parent):
            # Hidden and in no garden: it only cost a start in the plugin helper every run (owner's PC, build 19).
            # Kept beside, renamed, so it isn't loaded.
            example.replace(example.with_name("countdown_example.py.unused"))
            log.info("plugins: the hidden countdown example is in no garden; set aside (countdown_example.py.unused)")
            return
        if text not in (EXAMPLE, *OLD_EXAMPLES):
            return  # yours now: left alone
        example.write_text(HIDDEN_EXAMPLE, encoding="utf-8")
        if text in OLD_EXAMPLES:
            store = Path(__file__).parent / "store" / "countdown.py"
            target = folder / "countdown.py"
            if store.exists() and not target.exists():
                import shutil

                shutil.copyfile(store, target)
                log.info("plugins: the old countdown example is the Countdown store plugin's card now")
    except (OSError, ValueError):
        log.warning("could not update the countdown example", exc_info=True)


def _example_in_use(config: Path) -> bool:
    """A garden (or the old single setup file) has a countdown made from the example. Unreadable counts as in use."""
    files = [*(config / "gardens").glob("*.json"), *(config / "paths").glob("*.json"), *config.glob("*.json")]
    for file in files:
        try:
            if "example_countdown" in file.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            return True
    return False


def _store_last(paths: list[Path]) -> list[Path]:
    """Plugin files with the store's after your own, so a store plugin's kinds win over a file that also
    registers them (an edited old countdown example, kind "countdown")."""
    try:
        from sprigcast.plugin_store import catalog, read_header

        ids = {p.id for p in catalog()}
        store = {path for path in paths if (read_header(path) or {}).get("id") in ids}
    except Exception:  # noqa: BLE001 (the order is only a tie-break; loading goes on)
        return paths
    return sorted(paths, key=lambda p: (p in store, p.name))
