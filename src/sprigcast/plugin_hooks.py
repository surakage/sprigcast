"""What a plugin can add to SprigCast besides sources and filters: hotkeys and right-click entries.

    from sprigcast.plugin_hooks import register_hotkeys, register_item_menu

    # Hotkeys: list (id, label) pairs for Tools → Hotkeys; run(api, id) when one is pressed.
    register_hotkeys(lambda collection: [("roll:cam", "Barrel roll: Cam")], lambda api, hid: ...)
    # run may return a short note for the status bar, e.g. not_here("Cam") when it isn't on air.

    # After each saved screenshot: shots is [{"shape", "path", "image"}, ...].
    register_on_screenshot(lambda api, shots: ...)
    # After each saved clip (Save Replay): paths is its files, one a canvas ([Path, ...]).
    register_on_clip(lambda api, paths: ...)
    # Just before one is taken (shapes: canvas ids); may return after(shots), called once it's saved or failed ([]).
    register_before_screenshot(lambda api, shapes: ...)

    # Right-click on something in a bloom: add(menu_label, callback) for each entry you want there.
    register_item_menu(lambda api, source, add: add("Barrel roll", lambda: ...))
    # The same, given that one item (a Place: its effects list, id, name and kind) to act on it alone.
    register_place_menu(lambda api, place, add: add("Pixelate", lambda: ...))

    # Sound levels, about 15 times a second: {source id: (peak dBFS, RMS dBFS)}, plus "master".
    register_level_watcher(lambda api, levels: ...)

    # Right-click on a chat line in the Chat panel: add(label, callback) (message is a chat.ChatMessage).
    register_chat_menu(lambda message, add: add("Pin on stream", lambda: ...))

    # Subs, follows, cheers and other events from your chats (chat.ChatMessage with a kind), on the UI thread.
    # wants(collection) says whether your chats must be read for it (e.g. a Goal tracker is in the garden).
    register_event_watcher(lambda api, message: ..., wants=lambda collection: True)

    # An entry of your own in the Tools menu.
    register_tool("My window…", lambda api: ...)

`api` is the SprigCast API (control/native.py NativeApi): api.run("filter.set", {...}), api.col (the
scenes and sources), api.host (the app). Plugin actions for apps go through control.native.register_action.
Hotkey ids are stored as "plugin:<id>", so keep them stable.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

log = logging.getLogger(__name__)

PREFIX = "plugin:"
_HOTKEYS: list[tuple[Callable[[Any], list[tuple[str, str]]], Callable[[Any, str], None]]] = []
_ON_SCREENSHOT: list[Callable[[Any, list[dict]], None]] = []
_ITEM_MENUS: list[Callable[[Any, Any, Callable[[str, Callable[[], None]], None]], None]] = []
_PLACE_MENUS: list[Callable[[Any, Any, Callable[[str, Callable[[], None]], None]], None]] = []


def _same(a, b) -> bool:
    """The same function from the same plugin (added again after a remove): it replaces the old one."""
    def where(fn):
        code = getattr(fn, "__code__", None)
        return (getattr(fn, "__module__", None), getattr(fn, "__qualname__", None),
                getattr(code, "co_firstlineno", None))

    return where(a) == where(b) and where(a)[0] is not None


def register_hotkeys(list_fn: Callable[[Any], list[tuple[str, str]]], run_fn: Callable[[Any, str], None]) -> None:
    _HOTKEYS[:] = [h for h in _HOTKEYS if not _same(h[0], list_fn)]
    _HOTKEYS.append((list_fn, run_fn))


def register_item_menu(fn: Callable[[Any, Any, Callable[[str, Callable[[], None]], None]], None]) -> None:
    _ITEM_MENUS[:] = [f for f in _ITEM_MENUS if not _same(f, fn)]
    _ITEM_MENUS.append(fn)


def register_place_menu(fn: Callable[[Any, Any, Callable[[str, Callable[[], None]], None]], None]) -> None:
    """Right-click entries that act on the one item clicked (a Place), not its source everywhere it shows."""
    _PLACE_MENUS[:] = [f for f in _PLACE_MENUS if not _same(f, fn)]
    _PLACE_MENUS.append(fn)


_LEVEL_WATCHERS: list[Callable[[Any, dict], None]] = []
_LEVELS_NEEDED: dict[tuple[str, str], Callable[[], bool] | None] = {}  # (module, name) -> register_level_watcher's needed
_TOOLS: list[tuple[str, Callable[[Any], None]]] = []


def register_level_watcher(fn: Callable[[Any, dict], None], needed: Callable[[], bool] | None = None) -> None:
    """fn(api, levels) about 15 times a second, on the UI thread, with the levels the meters show:
    {source id: (peak dBFS, RMS dBFS)} after volume, plus "master". Keep it very quick.
    A plugin loaded again (an update) replaces its own watcher rather than adding a second.
    needed() says whether it follows anything now (very quick, asked at every poll): while nobody does, a weak PC's
    window may hand the levels over a few at a time (levels_followed). Without it, always."""
    _LEVELS_NEEDED[(getattr(fn, "__module__", ""), getattr(fn, "__qualname__", ""))] = needed
    key = (getattr(fn, "__module__", ""), getattr(fn, "__qualname__", ""))
    _LEVEL_WATCHERS[:] = [f for f in _LEVEL_WATCHERS
                          if (getattr(f, "__module__", ""), getattr(f, "__qualname__", "")) != key] + [fn]


def levels_followed() -> bool:
    """Whether something moves with the sound now, so each reading has to be heard in time."""
    for fn in _LEVEL_WATCHERS:
        needed = _LEVELS_NEEDED.get((getattr(fn, "__module__", ""), getattr(fn, "__qualname__", "")))
        if needed is None or needed():
            return True
    return False


def levels_heard(api, levels: dict) -> None:
    for fn in list(_LEVEL_WATCHERS):
        if not _alive(fn):
            continue
        try:
            fn(api, levels)
        except Exception:
            log.exception("a plugin's level watcher failed; it won't be asked again")
            _LEVEL_WATCHERS.remove(fn)  # 15 times a second: one failure would fill the log
            return


def register_tool(label: str, fn: Callable[[Any], None]) -> None:
    """An entry in the Tools menu; fn(api) when it's picked."""
    global _TOOLS
    _TOOLS = [(lab, f) for lab, f in _TOOLS if lab != label] + [(label, fn)]  # a plugin loaded again replaces its own


def tools() -> list[tuple[str, Callable[[Any], None]]]:
    """(label, fn) for plugins still added, A-Z. Each fn writes a log line when it's picked, and its error."""
    def logged(label: str, fn: Callable[[Any], None]) -> Callable[[Any], None]:
        def run(api):
            log.info(f"plugin tool: {label}")
            try:
                return fn(api)
            except Exception:
                log.exception("plugin tool %r failed", label)
                return None

        return run

    return sorted(((lab, logged(lab, fn)) for lab, fn in _TOOLS if _alive(fn)), key=lambda t: t[0].lower())


def register_on_screenshot(fn: Callable[[Any, list[dict]], None]) -> None:
    """fn(api, shots) after each saved screenshot: one dict per shape with "shape", "path" and "image"
    (a QImage of what was on air). Called on the UI thread; keep it quick."""
    _ON_SCREENSHOT[:] = [f for f in _ON_SCREENSHOT if not _same(f, fn)]
    _ON_SCREENSHOT.append(fn)


_ON_CLIP: list[Callable[[Any, list], None]] = []


def register_on_clip(fn: Callable[[Any, list], None]) -> None:
    """fn(api, paths) after each saved clip (Save Replay): its files, one a canvas (horizontal, vertical), as Paths.
    Called on the UI thread; keep it quick (read the files on a worker)."""
    _ON_CLIP[:] = [f for f in _ON_CLIP if not _same(f, fn)]
    _ON_CLIP.append(fn)


def clip_saved(api, paths: list) -> None:
    """The main window: a clip's files are written."""
    for fn in list(_ON_CLIP):
        if not _alive(fn):
            continue
        try:
            fn(api, list(paths))
        except Exception:  # noqa: BLE001 (a plugin's mistake never stops the clip)
            log.warning("plugin %s: its clip hook failed", _owner(fn), exc_info=True)


_BEFORE_SCREENSHOT: list[Callable[[Any, list[str]], Any]] = []


def register_before_screenshot(fn: Callable[[Any, list[str]], Any]) -> None:
    """fn(api, shapes) on the UI thread just before a screenshot of these canvases is grabbed (Snap freezes the
    screen here). It may return after(shots): called once the screenshot is saved (after the screenshot
    hooks), or with [] if it failed. Keep it quick."""
    _BEFORE_SCREENSHOT.append(fn)


def screenshot_starting(api, shapes: list[str]) -> list[Callable[[list[dict]], None]]:
    afters = []
    for fn in _BEFORE_SCREENSHOT:
        if not _alive(fn):
            continue
        try:
            after = fn(api, list(shapes))
        except Exception:
            log.exception("a plugin's before-screenshot hook failed")
            continue
        if callable(after):
            afters.append(after)
    return afters


def screenshot_done(afters, shots: list[dict]) -> None:
    for after in afters:
        try:
            after(shots)
        except Exception:
            log.exception("a plugin's after-screenshot hook failed")


def screenshot_taken(api, shots: list[dict]) -> None:
    for fn in _ON_SCREENSHOT:
        if not _alive(fn):
            continue
        try:
            fn(api, shots)
        except Exception:
            log.exception("a plugin's screenshot hook failed")


def _alive(fn) -> bool:
    """A removed plugin's hooks stay registered until restart; skip them once its module is gone. A plugin added
    again (or updated) loads as a new module under the same name: only the new one's hooks count, or Snap
    would print every screenshot twice."""
    import sys

    module = getattr(fn, "__module__", "") or ""
    if not module.startswith("sprigcast_plugin_"):
        return True
    loaded = sys.modules.get(module)
    if loaded is None:
        return False
    fn_globals = getattr(getattr(fn, "__func__", fn), "__globals__", None)
    return fn_globals is None or fn_globals is vars(loaded)


def hotkey_actions(collection, owners: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """Every plugin's hotkeys: (action id, label). owners: filled in with whose each one is ({action id: plugin id})."""
    out = []
    for list_fn, _ in _HOTKEYS:
        if not _alive(list_fn):
            continue
        try:
            mine = [(PREFIX + hid, label) for hid, label in list_fn(collection)]
            out += mine
            if owners is not None:
                owners.update(dict.fromkeys((action for action, _ in mine), _list_owner(list_fn)))
        except Exception:
            log.exception("a plugin's hotkey list failed")
    return out


def _list_owner(list_fn) -> str:
    """The plugin a hotkey list belongs to: said by the list (list_fn.plugin), else its file's name."""
    module = getattr(list_fn, "__module__", "") or ""
    return getattr(list_fn, "plugin", "") or module.removeprefix("sprigcast_plugin_").rpartition(".")[2]


def run_hotkey(api, action: str, say: Callable[[str], None] | None = None) -> bool:
    """Run a plugin hotkey ("plugin:<id>"). True if a plugin knew it.

    A hotkey that can't do anything right now explains itself instead of failing silently: its
    run(api, id) returns a short note ("Not in this bloom: Cam frame"), or raises an ApiError,
    and say(note) shows it (the status bar).
    """
    if not action.startswith(PREFIX):
        return False
    hid = action[len(PREFIX):]
    for list_fn, run_fn in _HOTKEYS:
        if not _alive(run_fn):
            continue
        note = None
        try:
            if not any(h == hid for h, _ in list_fn(api.col)):
                continue
            note = run_fn(api, hid)
            said = f": {note}" if isinstance(note, str) and note else ""
            log.info(f"plugin hotkey {hid}{said}")  # no arguments: its own message (logbook.Floods counts each)
        except Exception as exc:
            if getattr(exc, "code", None):  # an ApiError: the plugin said no ("isn't placed yet"), not a crash
                log.info("plugin hotkey %s: %s", hid, exc)
                note = getattr(exc, "message", str(exc))
            else:
                log.exception("plugin hotkey %s failed", hid)
                note = "That hotkey's plugin hit a problem (it's in the log)."
        if isinstance(note, str) and note and say is not None:
            say(note)
        return True
    # (Dew, build 16) this showed only in the status bar while the listener had an old key: the log says which key
    log.info("plugin hotkey %s: no added plugin has it (plugin taken out, or the listener has an old key)", hid)
    if say is not None:
        say("That hotkey's plugin isn't added any more.")
    return False


def on_air(col, source_id: str) -> bool:
    """Is this source showing in a bloom that's on air now (any shape), directly or inside a sprig?"""
    return source_id in on_air_sources(col)


def on_air_sources(col) -> set[str]:
    return _walk_on_air(col)[0]


def _walk_on_air(col) -> tuple[set[str], set[str]]:
    """Every source showing in a bloom on air now, however deep in sprigs. Each bloom and sprig is walked once,
    with lookups by id: the walk it replaces went through every sprig again for each path to it, looking each
    item's source up in the whole list, and a Freeze hotkey on a big sprig held the window 1 s (PC 2026-11-18)."""
    configs = {s.id: s for s in col.sources}
    scenes = {s.id: s for s in col.scenes}
    stack = [scenes[i] for i in col.active_scenes.values() if i in scenes]
    found: set[str] = set()
    walked: set[str] = set()
    while stack:
        scene = stack.pop()
        if scene.id in walked:
            continue
        walked.add(scene.id)
        for item in scene.items:
            if not item.visible:
                continue
            found.add(item.source)
            config = configs.get(item.source)
            part = col.part_of(config) if config is not None else None
            if part is not None:
                stack.append(col.shape_for(part, scene.canvas))
    return found, walked


def not_here(name: str) -> str:
    """The note a hotkey shows when what it works on isn't in the bloom on air."""
    from sprigcast.core.lang import tr

    return tr("Not in this bloom: {name}", name=name)


def _logged(add: Callable[[str, Callable[[], None]], None], where: str) -> Callable[[str, Callable[[], None]], None]:
    """add(label, callback) whose callback writes a log line when it's picked, and the error if it fails
    (user 2026-12-25 "make sure all plug-ins submit log entries if used")."""
    def logged_add(label: str, callback: Callable[[], None], *rest, **named):
        def run(*args, **kwargs):
            log.info(f"plugin {where}: {label}")
            try:
                return callback(*args, **kwargs)
            except Exception:
                log.exception("plugin %s %r failed", where, label)
                return None

        return add(label, run, *rest, **named)

    return logged_add


def fill_item_menu(api, source, add: Callable[[str, Callable[[], None]], None], place=None) -> None:
    """place: the Place clicked (Place.of), for the entries that act on that item alone."""
    add = _logged(add, "right-click entry")
    for fn, what in [*((f, source) for f in _ITEM_MENUS), *((f, place) for f in (_PLACE_MENUS if place else ()))]:
        if not _alive(fn):
            continue
        try:
            fn(api, what, add)
        except Exception:
            log.exception("a plugin's right-click entries failed")


_CHAT_MENUS: list[Callable[[Any, Callable[[str, Callable[[], None]], None]], None]] = []


def register_chat_menu(fn: Callable[[Any, Callable[[str, Callable[[], None]], None]], None]) -> None:
    """fn(message, add) when a chat line is right-clicked in the Chat panel; add(label, callback) for each entry."""
    _CHAT_MENUS[:] = [f for f in _CHAT_MENUS if not _same(f, fn)]
    _CHAT_MENUS.append(fn)


def fill_chat_menu(message, add: Callable[[str, Callable[[], None]], None]) -> None:
    add = _logged(add, "chat entry")
    for fn in list(_CHAT_MENUS):
        if not _alive(fn):
            continue
        try:
            fn(message, add)
        except Exception:
            log.exception("a plugin's chat entries failed")


# One item in a bloom or sprig: effects on it alone ------------------------------------------------

class Place:
    """One item in a bloom or sprig, for effects on it alone (Pixelate, Blackout, Barrel roll): the same
    camera elsewhere is left alone (user 2026-11-20). It looks like a source to filter_on, filter_off and
    find_filter: id is its item key, filters is the item's own effects list."""

    def __init__(self, scene, item, source):
        from sprigcast.core.scene import item_key

        self.scene, self.item, self.source = scene, item, source
        self.id = item_key(scene.id, source.id)
        self.kind = source.kind
        self.name = f"{source.name} in {scene.name}"

    @property
    def filters(self):
        return self.item.effects

    @staticmethod
    def of(col, scene, source_id: str):
        item = next((i for i in scene.items if i.source == source_id), None) if scene is not None else None
        source = col.source(source_id) if item is not None else None
        return Place(scene, item, source) if source is not None else None


def target_by_id(col, target_id: str):
    """A source by id, or a Place by its item key ("scene id/source id"); None when it's gone."""
    if "/" in target_id:
        scene_id, source_id = target_id.split("/", 1)
        scene = next((s for s in col.scenes if s.id == scene_id), None)
        return Place.of(col, scene, source_id)
    return next((s for s in col.sources if s.id == target_id), None)


def places_in(col, holder_ids: set[str], source_ids: set[str]) -> list[Place]:
    """The items showing any of these sources in these blooms or sprigs (each of their shapes)."""
    out = []
    for scene in col.scenes:
        if scene.id in holder_ids or scene.shape_of in holder_ids or scene.linked_to in holder_ids:
            for item in scene.items:
                if item.source in source_ids:
                    out.append(Place(scene, item, col.source(item.source)))
    return out


def place_targets(api, data: dict, what: str = "source") -> list:
    """What an app's call names: {"source": ...} alone is that source everywhere; with "in" (a bloom's or a
    sprig's name or id) it's only the items in there. {"sprig": ..., "in": ...} is that sprig placed in there."""
    holder = data.get("in")
    if holder is None:
        return []
    from sprigcast.control.native import ApiError

    col = api.col
    scene = next((s for s in col.scenes if s.id == holder), None) or \
        next((s for s in col.scenes if s.name == holder and s.shape_of is None), None)
    if scene is None:
        raise ApiError("not_found", f"No bloom or sprig called {holder!r}.")
    if what == "sprig":
        sprig = api._sprig(data)
        ids = {s.id for s in col.shapes(sprig)} | {sprig.id}
        sources = {c.id for c in col.sources if c.kind == "scene" and c.settings.get("scene") in ids}
    else:
        sources = {api._source(data, "source").id}
    found = places_in(col, {scene.id}, sources)
    if not found:
        raise ApiError("not_allowed", f"That isn't in {scene.name}.")
    return found


def place_on_air(col, place) -> bool:
    """Is this item's bloom or sprig showing in a bloom on air now?"""
    return place.scene.id in _walk_on_air(col)[1]


# Timed filters: "pixelate the camera for 15 seconds" -----------------------------------------------

_RUNS: dict[tuple[str, str], int] = {}  # (source id, filter kind) -> the newest trigger, so a re-trigger extends


def find_filter(source, kind: str):
    return next((f for f in source.filters if f.kind == kind), None)


def _one_set(col, source) -> list:
    """A sprig's placements that keep the same filters as this one (its other canvas's), and itself first."""
    if isinstance(source, Place) or not col.shares_filters(source):
        return [source]
    return [source, *(t for t in col.filter_twins(source) if col.shares_filters(t))]


def having(api, data: dict, sources: list, kind: str) -> list:
    """A call's "added": true keeps to the places that have this filter (on either canvas): a punishment on a sprig's
    own Flip never adds one to the blooms where that sprig has none."""
    if data.get("added") is not True:
        return sources
    kept = [s for s in sources if any(find_filter(t, kind) is not None for t in _one_set(api.col, s))]
    if not kept:
        from sprigcast.control.native import ApiError

        raise ApiError("not_found", "That filter isn't added there.", field="added")
    return kept


def alike(col, sources: list, kind: str) -> dict[str, Any]:
    """{id: the source whose filter says how it plays}: a sprig with the same filters on both canvases plays one way
    on both, the first one's that has it; anything else goes by its own."""
    out: dict[str, Any] = {}
    for source in sources:
        if source.id not in out:
            both = _one_set(col, source)
            lead = next((s for s in both if find_filter(s, kind) is not None), source)
            out |= {s.id: lead for s in both}
    return out


def filter_on(api, source, kind: str, name: str, settings: dict | None = None, seconds: float = 0.0,
              commit: bool = True):
    """Switch on a source's filter of this kind (adding it the first time), and off again after seconds.

    seconds 0 keeps it on until filter_off. Triggering again while it's on restarts the time.
    commit False: the caller commits once after switching on several (a sprig's sources). Returns the filter.
    """
    from sprigcast.core.filters import filter_kind
    from sprigcast.core.scene import Filter, new_filter_id

    flt = find_filter(source, kind)
    if flt is None:
        taken = {f.id for s in api.col.sources for f in s.filters} | {f.id for f in source.filters}
        info = filter_kind(kind)
        flt = Filter(id=new_filter_id(taken), kind=kind, name=name, settings=dict(info.defaults) if info else {})
        source.filters.append(flt)
    flt.settings = {**flt.settings, **(settings or {})}
    flt.enabled = True
    key = (source.id, kind)
    run = _RUNS.get(key, 0) + 1
    _RUNS[key] = run
    if commit:
        api.host.commit("filters")
    if seconds > 0:
        from PySide6.QtCore import QTimer

        def later():
            if _RUNS.get(key) != run:
                return  # triggered again (or switched off) since
            now = target_by_id(api.col, key[0])  # the collection may be a new copy now
            if now is not None:
                filter_off(api, now, kind)

        QTimer.singleShot(int(seconds * 1000), later)
    return flt


def filter_off(api, source, kind: str) -> bool:
    """Switch the filter off (it stays on the source with its settings). True if it was on."""
    flt = find_filter(source, kind)
    _RUNS[(source.id, kind)] = _RUNS.get((source.id, kind), 0) + 1  # a pending timer does nothing now
    if flt is None or not flt.enabled:
        return False
    flt.enabled = False
    api.host.commit("filters")
    return True


# Live and recording: when they started ------------------------------------------------------------

_EVENT_WATCHERS: list[tuple[Callable[[Any, Any], None], Callable[[Any], bool]]] = []


def register_event_watcher(fn: Callable[[Any, Any], None], wants: Callable[[Any], bool] | None = None) -> None:
    """fn(api, message) for each event from your chats (a sub, follow, cheer...: a chat.ChatMessage with a kind),
    on the UI thread. wants(collection): True while your chats must be read for it."""
    _EVENT_WATCHERS[:] = [w for w in _EVENT_WATCHERS if not _same(w[0], fn)]
    _EVENT_WATCHERS.append((fn, wants or (lambda collection: False)))


def _owner(fn) -> str:
    """The plugin a hook came from, for the log ("word_bloom"), from its module's name."""
    module = str(getattr(fn, "__module__", "") or "")
    return module.removeprefix("sprigcast_plugin_").removeprefix("sprigcast.store.") or "?"


def chat_wanted(collection) -> bool:
    """Whether a plugin needs your chats read (its wants said so)."""
    for _fn, wants in list(_EVENT_WATCHERS):
        try:
            if _alive(wants) and wants(collection):
                return True
        except Exception:  # noqa: BLE001 (a plugin's mistake never stops chat)
            log.warning("plugin %s: its chat check failed", _owner(wants), exc_info=True)
    return False


def event_heard(api, message) -> None:
    """The main window: an event came from a chat (chat lines without a kind are left out)."""
    if not getattr(message, "kind", ""):
        return
    for fn, _wants in list(_EVENT_WATCHERS):
        if not _alive(fn):
            continue
        try:
            fn(api, message)
        except Exception:  # noqa: BLE001 (was a debug line no log showed, user 2026-12-25)
            log.warning("plugin %s: a %s event failed", _owner(fn), getattr(message, "kind", "?"), exc_info=True)


_OUTPUT_SINCE: dict[str, float] = {}  # "stream" / "record" -> time.monotonic() when it started
_OUTPUT_SESSION: dict[str, Any] = {}  # "stream" / "record" -> the session running now (its paths, elapsed...)
_SEEN_BY_VIEWERS: list[bool | None] = [None]  # the stream reaches a place viewers see (None: not told, so yes)


def output_changed(what: str, started_at: float | None, session: Any = None) -> None:
    """The main window: going live / recording ("stream" / "record") started at started_at (time.monotonic()),
    or stopped (None). session: the recording running (Live captions times its captions file to it)."""
    if started_at is None:
        _OUTPUT_SINCE.pop(what, None)
        _OUTPUT_SESSION.pop(what, None)
        if what == "stream":
            _SEEN_BY_VIEWERS[0] = None
    else:
        _OUTPUT_SINCE[what] = float(started_at)
        if session is not None:
            _OUTPUT_SESSION[what] = session
        if what == "stream":  # (Dew 12-31) live now: a TikFinity left waiting minutes between tries tries at once
            try:
                from sprigcast.chat import tikfinity

                tikfinity.poke()
            except Exception:  # noqa: BLE001
                log.debug("tiktok: couldn't try TikFinity at going live", exc_info=True)


def output_session(what: str) -> Any:
    """The recording ("record") running now, or None: .paths (its files) and .elapsed (seconds of it written,
    paused time left out). A plain read, safe from any thread."""
    return _OUTPUT_SESSION.get(what)


def output_since(what: str) -> float | None:
    """When going live ("stream") or recording ("record") started (time.monotonic()), or None while it's off.
    A plain read: safe from the render thread, costs nothing."""
    return _OUTPUT_SINCE.get(what)


def viewers_changed(seen: bool | None) -> bool | None:
    """The main window, when going live or adding/stopping a place: does the stream reach any place viewers see?
    False while every place is a test viewers never see (Twitch's Test Only). None: can't tell (counts as seen).
    Returns what it was before."""
    was, _SEEN_BY_VIEWERS[0] = _SEEN_BY_VIEWERS[0], seen
    return was


def live_for_viewers() -> float | None:
    """Like output_since("stream"), but None while the stream only goes to test places viewers never see (Twitch's
    Test Only), so nothing writes in chat, changes rewards, runs ads or counts viewers for it (Dew 2026-12-23: a
    Test Only stream had Critter Catch post 22 lines in real Twitch chat). A test place sent together with a real
    place counts as live. Use output_since("stream") for things only seen in the picture (timers, looks).
    A plain read: safe from any thread, costs nothing."""
    since = output_since("stream")
    return None if since is None or _SEEN_BY_VIEWERS[0] is False else since
