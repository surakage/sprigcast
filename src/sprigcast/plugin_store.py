"""The plugin store: optional plugins you can add to SprigCast from Tools → Plugins → Store.

Store plugins ship with SprigCast in sprigcast/store/ but stay switched off until you install one:
installing copies its file into your plugins folder and loads it straight away, so nothing in the
core app pays for plugins you don't use. Removing deletes the copy (what it added leaves at the next
start).

Each store plugin starts with a PLUGIN dict, read without running the file:

    PLUGIN = {"id": "slide_show", "name": "Slide show", "version": 1,
              "about": "Plays every picture in a folder, one after another.", "adds": "Source",
              "new": "What changed in this version, in a line (shown when it updates)."}
"""

from __future__ import annotations

import ast
import copy
import logging
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from sprigcast import art_packs, codepack
from sprigcast.core import systems as _systems
from sprigcast.core.lang import tr, tt
from sprigcast.plugins import PluginReport, load_plugin_file

log = logging.getLogger(__name__)

STORE_DIR = Path(__file__).parent / "store"


@dataclass(frozen=True)
class StorePlugin:
    id: str
    name: str
    version: int
    about: str
    adds: str
    file: Path
    new: str = ""  # what changed in this version, said when it updates
    works_with: str = ""  # what it works with or needs ("Twitch clips", "Any Sprig"), shown on its card
    platforms: tuple[str, ...] = ()  # it needs a sign-in on one of these ("twitch", "youtube", "kick"); () none
    # (user 2026-12-24 "for each plugin list system requirements in the plugin store") rows of (label, words) for
    # its page's System Requirements: Systems always, then Sign-In, Needs and Download when it has them
    requirements: tuple[tuple[str, str], ...] = ()
    sign_in: bool = True  # False: its platforms are only for viewers' extras, it's never greyed for a sign-in


# Store plugins brought up to date at this start (refresh_installed), for the "updated" note once the window is up.
updated_at_start: list[str] = []
# Updates asked for while live or recording, held until both stop (Tools → Plugins → Store).
waiting: dict[str, StorePlugin] = {}


_headers: dict[str, tuple[tuple[int, int], dict | None]] = {}  # path -> ((mtime, size), header), see read_header


def read_header(path: Path) -> dict | None:
    """The PLUGIN dict at the top of a plugin file, or None. Never runs the file.

    Only the PLUGIN lines are parsed, and the answer is kept until the file changes: parsing whole store
    plugins every time the list was read froze the window 336 ms at start on the PC (2026-11-16)."""
    try:
        stat = path.stat()
    except OSError:
        return None
    key, stamp = str(path), (stat.st_mtime_ns, stat.st_size)
    known = _headers.get(key)
    if known is not None and known[0] == stamp:
        return dict(known[1]) if known[1] is not None else None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    head = _parse_header(text, str(path))
    _headers[key] = (stamp, head)
    return dict(head) if head is not None else None


def _parse_header(text: str, filename: str) -> dict | None:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("PLUGIN") and "=" in line), None)
    if start is not None:  # the assignment alone: a few lines, however big the plugin
        for end in range(start + 1, min(len(lines), start + 200) + 1):
            try:
                tree = ast.parse("\n".join(lines[start:end]), filename=filename)
            except SyntaxError:
                continue
            return _header_in(tree)
    try:
        return _header_in(ast.parse(text, filename=filename))  # written some other way: the whole file
    except (SyntaxError, ValueError):
        return None


def _header_in(tree) -> dict | None:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PLUGIN" for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                return None
            return value if isinstance(value, dict) and value.get("id") else None
    return None


_ACTION_NAME = re.compile(r'register_action\(\s*"([a-zA-Z0-9_]+\.[a-zA-Z0-9_]+)"')


def actions_in(text: str) -> list[str]:
    """The Control API actions a plugin file registers ("roll.spin"), read without running it."""
    return _ACTION_NAME.findall(text)


_shipped: list[tuple[Path, dict]] | None = None  # SprigCast's own store folder's headers, read once a run (catalog)


def catalog(store_dir: Path = STORE_DIR) -> list[StorePlugin]:
    """The store's plugins, A-Z. SprigCast's own store folder ships with the app and doesn't change while it runs,
    so its files are read once a run: reading them again (a stat of every file) held the window 1,345 ms when a
    leaf's settings opened mid-stream on the PC (build 17, 2026-12-17)."""
    global _shipped
    if store_dir == STORE_DIR:
        if _shipped is None:
            _shipped = _headers_in(store_dir)
        found = _shipped
    else:
        found = _headers_in(store_dir)
    out = []
    for path, head in found:
        if head["id"] in RETIRED:  # a retired plugin's file left by an older install
            continue
        if not _systems.runs_here(head.get("systems")):
            continue  # made for other systems: not offered here (user 2026-11-29)
        out.append(StorePlugin(id=str(head["id"]), name=str(head.get("name", head["id"])),
                               version=int(head.get("version", 1)), about=str(head.get("about", "")),
                               adds=str(head.get("adds", "")), file=path, new=str(head.get("new", "")),
                               works_with=works_with(head), platforms=platforms_of(head),
                               requirements=requirements(head), sign_in=bool(head.get("sign_in", True))))
    return sorted(out, key=lambda p: p.name.lower())


def _headers_in(store_dir: Path) -> list[tuple[Path, dict]]:
    pack = codepack.current() if store_dir == STORE_DIR else None  # an installed SprigCast has them in one file
    if pack is not None and pack.headers:
        return [(store_dir / name, copy.deepcopy(head)) for name, head in sorted(pack.headers.items())
                if not name.startswith("_")]
    found = []
    for path in sorted(store_dir.glob("*.py")):
        if not path.name.startswith("_") and (head := read_header(path)) is not None:
            found.append((path, head))
    return found


PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}


def platforms_of(head: dict) -> tuple[str, ...]:
    """The platforms a plugin needs a sign-in on (PLUGIN "platforms"; one of them is enough), in the header's order."""
    return tuple(str(p) for p in (head.get("platforms") or ()) if str(p) in PLATFORM_NAMES)


def needs_sign_in(platforms: tuple[str, ...]) -> str:
    """"" when a plugin can work now (it needs no platform, or one of its platforms is signed in), else what to do,
    for its grayed-out row in the plugin lists: "Sign in to Twitch", "Sign in to Twitch, YouTube or Kick" (user
    2026-12-06: a plugin for a platform you're not signed in to shows grayed out, needing a sign-in). Cheap:
    QSettings only, no credential store or web call."""
    if not platforms:
        return ""
    from sprigcast.app.accounts_page import signed_in_as

    if any(signed_in_as(p) for p in platforms if p != "tiktok"):
        return ""
    if "tiktok" in platforms:  # TikTok has no sign-in: it's read through the TikFinity app once turned on
        from sprigcast.chat import tikfinity

        if tikfinity.enabled():
            return ""
    names = [PLATFORM_NAMES[p] for p in platforms if p != "tiktok"]
    said = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1] if names else ""
    if "tiktok" in platforms:
        from sprigcast.chat import tikfinity

        if not tikfinity.SUPPORTED:  # TikTok comes through TikFinity's Windows app only
            return f"Sign in to {said}" if said else "TikTok needs the TikFinity app, which runs on Windows only"
        return (f"Sign in to {said} or turn on Tools › Chat › TikFinity" if said
                else "Get TikFinity and turn it on in Tools › Chat › TikFinity")
    return f"Sign in to {said}"


def kind_needs_sign_in(kind: str) -> str:
    """needs_sign_in for a plugin's source or effect kind ("" for kinds that aren't from a store plugin)."""
    import sys

    from sprigcast.core.source import source_class

    cls = source_class(kind)
    head = getattr(sys.modules.get(getattr(cls, "__module__", "") or ""), "PLUGIN", None)
    return needs_sign_in(platforms_of(head)) if isinstance(head, dict) and head.get("sign_in", True) else ""


SYSTEM_NAMES = {"win32": "Windows", "darwin": "Mac", "linux": "Linux"}


def _listed(names: list[str], last: str = "and") -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {last} " + names[-1]


def requirements(head: dict) -> tuple[tuple[str, str], ...]:
    """What a plugin needs, for its Store page: only facts from its header, never a guess. PLUGIN "needs" (short
    lines: "A microphone", "The internet, to fetch your clips") and "download" (what it fetches the first time, with
    its real size) add to what "systems" and "platforms" already say. No weight word until the per-plugin cost is
    measured on a real PC (Hemlock + Dew, 2026-12-24)."""
    systems = [SYSTEM_NAMES.get(str(s), str(s)) for s in (head.get("systems") or ())]
    # (README, Info.plist: Windows 10 1809 or newer, macOS 14 or newer)
    names = {"Windows": "Windows 10 or 11", "Mac": "macOS 14 or newer"}
    systems = [names.get(s, s) for s in systems]
    rows = [("Systems", _listed(systems) + " only" if systems else "Windows 10 or 11, macOS 14 or newer, and Linux")]
    # (PLUGIN "sign_in": False) its platforms are for viewers' extras: it works with none of them signed in
    platforms = [PLATFORM_NAMES[p] for p in platforms_of(head)] if head.get("sign_in", True) else []
    if platforms:
        rows.append(("Sign-In", platforms[0] if len(platforms) == 1 else _listed(platforms, "or") + " (any one)"))
    needs = head.get("needs") or ()
    if isinstance(needs, str):
        needs = (needs,)
    needs = [str(n).strip() for n in needs if str(n).strip()]
    rows.append(("Needs", "\n".join(needs) if needs else "Nothing extra"))
    download = str(head.get("download", "") or "").strip()
    if download:
        rows.append(("Download", download))
    rows.extend(cost_rows(str(head.get("id", ""))))
    return tuple(rows)


# (user 2026-12-24 "also add the cpu memory ... minimum requirement for it to run smoothly") SprigCast's own minimum
# (README "What it needs": the 4 GB, 2-core laptop testers stream on) and what each plugin adds, from real
# measurements only (store/assets/costs.json, written by Hemlock's script from a real-PC run). Weight words are
# Hemlock's: Light under 25 MB and 3% of one core, Medium under 75 MB and 10%, Heavy above.
APP_MINIMUM = "4 GB of memory for one 720p30 canvas, 8 GB for both"
NOT_MEASURED = "Not measured yet"
_costs: dict | None = None


def _cost_table() -> dict:
    global _costs
    if _costs is None:
        import json

        try:
            data = json.loads((Path(__file__).with_name("store") / "assets" / "costs.json").read_text("utf-8"))
            _costs = data.get("plugins", {}) if isinstance(data, dict) else {}
        except (OSError, ValueError):
            _costs = {}
    return _costs


def weight(memory_mb: float, cpu: float) -> str:
    worse = max(0 if memory_mb < 25 else 1 if memory_mb < 75 else 2, 0 if cpu < 3 else 1 if cpu < 10 else 2)
    return ("Light", "Medium", "Heavy")[worse]


def cost_rows(plugin_id: str) -> list[tuple[str, str]]:
    """The Your Computer row (SprigCast's own minimum) and the Plugin Uses row (this plugin's measured memory and
    processor, or
    Not measured yet)."""
    rows = [("Your Computer", "SprigCast's own minimum: " + APP_MINIMUM)]
    cost = _cost_table().get(plugin_id)
    try:
        memory = float(cost["memory_mb"])
    except (TypeError, KeyError, ValueError):
        rows.append(("Plugin Uses", NOT_MEASURED))
        return rows
    try:  # memory only until the real-PC run gives the processor (cloud CPU reads too high: software drawing)
        cpu = float(cost["cpu"])
    except (KeyError, TypeError, ValueError):
        cpu = None
    from sprigcast.core.lang import tr

    where = _where(str(cost.get("measured", "") or "").strip())
    mb = max(0, round(memory))
    # whole tr() templates (Poppy, 2026-12-26): Spanish and French word these lines their own way
    if cpu is None:
        words = (tr("About {mb} MB of memory (measured {where}); processor not measured yet", mb=mb, where=where)
                 if where else tr("About {mb} MB of memory; processor not measured yet", mb=mb))
    else:
        core = f"{max(0.0, round(cpu, 1)):g}"
        heavy = tr(weight(memory, cpu))
        words = (tr("{weight}: about {mb} MB of memory and {cpu}% of one core (measured {where})", weight=heavy,
                    mb=mb, cpu=core, where=where) if where else
                 tr("{weight}: about {mb} MB of memory and {cpu}% of one core", weight=heavy, mb=mb, cpu=core))
    rows.append(("Plugin Uses", words))
    return rows


def _where(where: str) -> str:
    """Where a cost was measured ("in a test machine, 12-24"), in the chosen language. English keeps it exactly as
    written ("on a PC" is the real machine, so no PC-word swap); other languages look up "in a test machine, {date}"."""
    from sprigcast.core import lang

    found = re.match(r"^(.+), (\d{1,2}-\d{1,2})$", where)
    if not where or lang.chosen() == lang.ENGLISH or not found:
        return where
    return lang.tr(found.group(1) + ", {date}", date=found.group(2))


def works_with(head: dict) -> str:
    """What a plugin works with, as its card says it: its own line, and "Windows only" (or Mac, Linux) when it's
    made for some systems only."""
    line = str(head.get("works_with", "") or "").strip()
    systems = head.get("systems") or []
    names = {"win32": "Windows", "darwin": "Mac", "linux": "Linux"}
    only = " and ".join(names.get(str(s), str(s)) for s in systems) + " only" if systems else ""
    if only and only.lower() not in line.lower():
        line = f"{line} ({only})" if line else only
    return line


def kind_works_with(kind: str) -> str:
    """What a plugin's source or effect kind works with (its plugin's works_with line), or ""."""
    import sys

    from sprigcast.core.source import source_class

    cls = source_class(kind)
    head = getattr(sys.modules.get(getattr(cls, "__module__", "") or ""), "PLUGIN", None)
    return works_with(head) if isinstance(head, dict) else ""


def plugin_kinds() -> set[str]:
    """Every source kind a loaded store plugin (or a plugin file of your own) registered."""
    import sys

    from sprigcast.core.source import _REGISTRY

    return {kind for kind, cls in list(_REGISTRY.items())
            if isinstance(getattr(sys.modules.get(getattr(cls, "__module__", "") or ""), "PLUGIN", None), dict)}

def installed_path(plugins_dir: Path, plugin_id: str) -> Path:
    return plugins_dir / f"{plugin_id}.py"


def installed_version(plugins_dir: Path | None, plugin_id: str) -> int | None:
    if plugins_dir is None:
        return None
    path = installed_path(plugins_dir, plugin_id)
    if not path.exists():
        return None
    head = read_header(path) or {}
    return int(head.get("version", 0))


def is_store_file(path: Path) -> bool:
    """A plugin in your folder that came from the store (so the store's list shows it, not "your plugins")."""
    head = read_header(path)
    return head is not None and any(p.id == head["id"] for p in catalog())


def install(plugins_dir: Path, plugin: StorePlugin, report: PluginReport | None = None) -> str | None:
    """Copy the plugin into the plugins folder and load it now. Returns an error, or None when it worked."""
    plugins_dir.mkdir(parents=True, exist_ok=True)
    target = installed_path(plugins_dir, plugin.id)
    updating = target.exists()
    shutil.copyfile(plugin.file, target)
    log.info("plugin store: %s %s v%d", "updated" if updating else "installed", plugin.id, plugin.version)
    error = load_plugin_file(target)
    if report is not None:
        report.failed.pop(target.name, None)
        if error is None:
            if target.name not in report.loaded:
                report.loaded.append(target.name)
        else:
            report.failed[target.name] = error
    if error is None:
        art_packs.added(plugin.id)
    return error


# Store plugins taken out of SprigCast (see docs/REVISIT.md): an added copy is deleted at start, so it never loads.
RETIRED = ("auto_clip", "background_remover")


def _differs(a: Path, b: Path) -> bool:
    try:
        return a.read_bytes() != b.read_bytes()
    except OSError:
        return False


def refresh_installed(plugins_dir: Path | None) -> list[str]:
    """Bring store plugins you added up to the version that ships with this SprigCast (before they
    load, at start), and delete retired ones. Your own plugins and ones you never added are left alone.
    Returns the ids updated."""
    global PLUGINS_DIR
    PLUGINS_DIR = plugins_dir
    if plugins_dir is None or not plugins_dir.is_dir():
        return []
    for plugin_id in RETIRED:
        target = installed_path(plugins_dir, plugin_id)
        if target.exists():
            try:
                target.unlink()
                log.info("plugin store: removed %s (retired from SprigCast)", plugin_id)
            except OSError as exc:
                log.warning("plugin store: couldn't remove retired %s: %s", plugin_id, exc)
    _built_in_now(plugins_dir)
    updated = []
    for plugin in catalog():
        have = installed_version(plugins_dir, plugin.id)
        if have is not None and have < plugin.version:
            shutil.copyfile(plugin.file, installed_path(plugins_dir, plugin.id))
            log.info("plugin store: updated %s v%d -> v%d", plugin.id, have, plugin.version)
            updated.append(plugin.id)
        elif have == plugin.version and _differs(plugin.file, installed_path(plugins_dir, plugin.id)):
            # The same version made another way (a V1 build and a test build on one PC share the plugins folder):
            # this SprigCast's own copy, quietly, so each build runs the plugin it was made with (Dew, V1 build 9).
            shutil.copyfile(plugin.file, installed_path(plugins_dir, plugin.id))
            log.info("plugin store: %s v%d matched to this build's copy", plugin.id, have)
    updated_at_start[:] = updated
    return updated


PLUGINS_DIR: Path | None = None  # the plugins folder, as refresh_installed was given it at start
HAD_FILE = ".built_in_filters_had.json"  # which of the now built-in plugins this PC had added, kept for its gardens
GRADIENT = "gradient"  # (user 2026-12-28) part of the Color source now (sources/color.py)


def _built_in_now(plugins_dir: Path) -> None:
    """(user 2026-12-27) the filter plugins are part of SprigCast now (sprigcast/effects): a copy added from the store
    is deleted, so only the built-in one loads. Which ones this PC had is kept (HAD_FILE): a garden's filters of a
    plugin that was never added did nothing, and are switched off once rather than starting to draw
    (SceneCollection.adopt_built_in_filters, Oak's note)."""
    from sprigcast.effects import BUILT_IN

    had_path = plugins_dir / HAD_FILE
    had = set(built_in_had(plugins_dir))
    found = False
    for plugin_id in (*BUILT_IN, GRADIENT):
        target = installed_path(plugins_dir, plugin_id)
        if not target.exists():
            continue
        found = True
        had.add(plugin_id)
        try:
            target.unlink()
            log.info("plugin store: removed %s (built into SprigCast now)", plugin_id)
        except OSError as exc:
            log.warning("plugin store: couldn't remove %s, now built in: %s", plugin_id, exc)
    if found or not had_path.exists():
        try:
            import json

            had_path.write_text(json.dumps(sorted(had)), encoding="utf-8")
        except OSError as exc:
            log.warning("plugin store: couldn't note which filter plugins were added: %s", exc)


def built_in_had(plugins_dir: Path | None) -> list[str]:
    """The old filter plugins this PC had added before they were built in ([] when none, or not known)."""
    if plugins_dir is None:
        return []
    try:
        import json

        got = json.loads((plugins_dir / HAD_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(g) for g in got] if isinstance(got, list) else []


def adopt_built_in(collection) -> list[str]:
    """A garden opened: what it had from plugins that are built in now. Filters of ones this PC never added are
    switched off, once (SceneCollection.adopt_built_in_filters); a Gradient plugin's sources are Colors
    (SceneCollection.adopt_gradients). Returns the names of all it changed; logged."""
    had = built_in_had(PLUGINS_DIR)
    off = collection.adopt_built_in_filters(had)
    if off:
        log.info("garden: %d filter%s of plugins never added left off, now they're built in: %s", len(off),
                 "" if len(off) == 1 else "s", ", ".join(off))
    known = PLUGINS_DIR is None or GRADIENT in had  # (no plugins folder, as in safe mode: nothing to go by)
    gradients = collection.adopt_gradients(known)
    if gradients:
        log.info("garden: %d Gradient source%s now Color%s: %s", len(gradients),
                 " is" if len(gradients) == 1 else "s are", "" if known else ", hidden (the plugin was never added)",
                 ", ".join(gradients))
    return off + gradients


BEFORE = " Before: "  # in a "new" line: the newest change first, then what earlier updates changed


def whats_new(text: str) -> str:
    """A plugin's "new" line in the chosen language. Each change has its own translation, so a new one put in front
    doesn't turn the whole note back to English (Poppy, es/fr 2026-12-30)."""
    first, *earlier = text.split(BEFORE)
    return " ".join([tr(first), *(tr("Before: {what}", what=tr(change)) for change in earlier)])


def update_note(plugin_ids: list[str]) -> tuple[str, str] | None:
    """The note after store plugins updated: ("Death count updated", what's new), or a count with the names."""
    plugins = {p.id: p for p in catalog()}
    found = [plugins[i] for i in plugin_ids if i in plugins]
    if not found:
        return None
    if len(found) == 1:
        return tr("{name} updated", name=tt(found[0].name)), whats_new(found[0].new)
    names = sorted(tt(p.name) for p in found)
    return tr("{n} plugins updated", n=len(found)), tr("{names} and {last}", names=", ".join(names[:-1]), last=names[-1])


def remove(plugins_dir: Path, plugin_id: str, report: PluginReport | None = None) -> None:
    target = installed_path(plugins_dir, plugin_id)
    if target.exists():
        target.unlink()
        log.info("plugin store: removed %s", plugin_id)
    forget(plugin_id)
    if report is not None:
        if target.name in report.loaded:
            report.loaded.remove(target.name)
        report.failed.pop(target.name, None)


def forget(plugin_id: str) -> None:
    """A loaded plugin's sources, filters, actions, hotkeys and menus taken away now."""
    from sprigcast.core.source import unregister_module

    unregister_module(f"sprigcast_plugin_{plugin_id}")  # leaves the + → Plugins menu now

    sys.modules.pop(f"sprigcast_plugin_{plugin_id}", None)  # its hotkeys and menu entries go quiet too
    from sprigcast.core.filters import unregister_filters

    unregister_filters(f"sprigcast_plugin_{plugin_id}")
    from sprigcast.control.native import unregister_actions

    unregister_actions(f"sprigcast_plugin_{plugin_id}")


_REGISTERS = re.compile(r"""(?:@register|register_filter)\(\s*["'](\w+)["']""")


def provides(plugin: StorePlugin) -> set[str]:
    """The source and effect kinds a store plugin adds ("slideshow", "barrel_roll"), read from its file."""
    try:
        return set(_REGISTERS.findall(plugin.file.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return set()


def needed(collection, plugins_dir: Path | None, store_dir: Path = STORE_DIR) -> list[tuple[StorePlugin, list[str]]]:
    """Store plugins a garden uses but this PC hasn't added (after an import: "add these for them to work"),
    each with the names of what waits on it. Once one is added its leaves and effects work, no new import."""
    from sprigcast.core.filters import filter_kind
    from sprigcast.core.source import source_class

    waiting: dict[str, list[str]] = {}  # kind -> names
    for config in collection.sources:
        if source_class(config.kind) is None:
            waiting.setdefault(config.kind, []).append(config.name)
        for f in config.filters:
            if filter_kind(f.kind) is None:
                waiting.setdefault(f.kind, []).append(config.name)
    for scene in collection.scenes:
        for item in scene.items:
            for f in getattr(item, "effects", []):
                if filter_kind(f.kind) is None:
                    waiting.setdefault(f.kind, []).append(scene.name)
    if not waiting:  # (Mikedog151, build 20: reading every store plugin's file held start 971 ms) nothing waits
        return []
    out = []
    for plugin in catalog(store_dir):
        if installed_version(plugins_dir, plugin.id) is not None:
            continue
        names = sorted({n for kind in provides(plugin) for n in waiting.get(kind, [])}, key=str.lower)
        if names:
            out.append((plugin, names))
    return out
