"""App Split (Tools > Sound > App Split, 0.6): sound split into channels the way Elgato Wave Link does it, with no
virtual driver.

A channel is a Sound type (Game, Music, Voice, SFX, TTS, Browser, Other, or one the streamer made): every sound
whose "group" is that name. Apps join a channel by name and are caught per app (sources/app_audio.py, process
loopback on Windows, Core Audio taps on a Mac, PulseAudio/PipeWire streams on Linux). Devices (a mic, a capture
card's own sound input) join a channel too. Each channel says where it goes, Stream, Me (headphones only) or Both,
and has its own headphone volume ("monitor_db" on each of its sounds) so you hear a channel louder or quieter
than the stream gets it.

Everything here is plain data on the garden (SceneCollection), no Qt: the window (Bramble) calls these and then
refreshes the sound like any other Sound change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sprigcast.audio.mixer import MONITOR_DB_RANGE, monitor_db
from sprigcast.core.scene import SceneCollection, SourceConfig
from sprigcast.sources.app_audio import SOUND_TYPES, follows_game, plain_app, wanted_apps

SOUND_KINDS = ("app_audio", "audio_input", "audio_output")
# A channel's app sound type (sources/app_audio.py preset) by channel name; any other channel catches "custom" apps
PRESET_OF = {"Game": "games", "Music": "music", "SFX": "sfx", "TTS": "tts", "Voice": "voice", "Web Pages": "browser"}
CHANNEL_OF_PRESET = {preset: name for name, preset in PRESET_OF.items()}
MODES = ("stream", "me", "both")  # where a channel goes: the stream only, your headphones only, or both
CAPTURE_CARD_NOTE = "Capture cards start in Game. Move it if it isn't a game."
# App Split is for outside apps on the PC (user 2026-12-15): web pages already send their own sound and a game
# capture brings its game's, so the channels are only these, and Application Audio offers the same four.
SPLIT_CHANNELS = ("Music", "SFX", "TTS", "Voice")
SPLIT_PRESETS = tuple(PRESET_OF[name] for name in SPLIT_CHANNELS)


@dataclass
class Channel:
    name: str
    sounds: list[str] = field(default_factory=list)  # source ids
    apps: list[str] = field(default_factory=list)  # app names its app sounds catch (plain_app)
    devices: list[str] = field(default_factory=list)  # device names its device sounds take (a sound's name for
    #                                                     the system default device, never "default")
    others: list[str] = field(default_factory=list)  # names of its other sounds: browser pages, media, plugins
    device_ids: list[str] = field(default_factory=list)  # the sound of each of devices, in the same order
    other_ids: list[str] = field(default_factory=list)  # the sound of each of others
    moved_in: list[str] = field(default_factory=list)  # ids of its devices and others that start elsewhere: × sends
    #                                                   each back there (send_home)
    mode: str = "stream"  # "stream" | "me" | "both": what most of its sounds do (mixed says they differ)
    mixed: bool = False  # its sounds go to different places; picking one sets them all
    headphone_db: float = 0.0  # the first sound's; set_headphones sets them all


_TTS = re.compile(r"tts|text to speech|speech|speaker\.?bot", re.IGNORECASE)
_MUSIC = re.compile(r"music|spotify|song|pretzel|playlist|radio", re.IGNORECASE)
_SFX = re.compile(r"sfx|alert|ad break|chat|tikfinity|streamer\.?bot|sound ?alert|donat|sub|follow|bits",
                  re.IGNORECASE)
_GAME = re.compile(r"game|desktop|discord|steam", re.IGNORECASE)


def auto_group(name: str, kind: str) -> str:
    """Where a sound goes until you move it: mics are Voice; names hint at the rest (the Sound card's types)."""
    if kind == "audio_input":
        return "Voice"
    if plugin_sound(kind):  # (user 2026-12-13) Text to Speech, Critter Catch, Alerts...: all in one place
        return "Plugins"
    if kind == "app_audio" and re.search(r"voice chat", name, re.IGNORECASE):  # named for its type
        return "Voice"
    if _TTS.search(name):
        return "TTS"
    if _MUSIC.search(name):
        return "Music"
    if kind == "browser" or re.search(r"browser", name, re.IGNORECASE):
        return "Web Pages"
    if _SFX.search(name):
        return "SFX"
    if _GAME.search(name) or kind == "audio_output":
        return "Game"
    return "Other"


# Pages plugins make for their own sound (Random Clip Player's raider's clip, Video Requests' player): Plugins too
PLUGIN_PAGES = ("Raider's clip", "Video Requests player")


def sound_home(name: str, kind: str) -> str:
    """The type a sound starts in: a plugin's (its own leaf or a page it made) in Plugins, pages in Web Pages, the
    rest by auto_group."""
    if kind == "browser":
        return "Plugins" if name in PLUGIN_PAGES else "Web Pages"
    return auto_group(name, kind)


def plugin_sound(kind: str) -> bool:
    """A plugin's leaf that makes sound of its own (store plugins and yours: read_block or listed_sound)."""
    if kind in SOUND_KINDS or kind in ("media", "browser", "android_screen"):
        return False
    try:
        from sprigcast.core.source import source_class

        cls = source_class(kind)
    except Exception:  # noqa: BLE001 (a plugin removed since)
        return False
    return str(getattr(cls, "__module__", "")).startswith("sprigcast_plugin_") and (
        bool(getattr(cls, "listed_sound", False)) or hasattr(cls, "read_block"))


def plugin_heard(source: SourceConfig) -> bool:
    """A plugin with a sound of its own (Text to Speech, Alerts...) that can play it: one set to Hide, Chat Only plays
    in chat alone and makes no sound, so no mixer lists it (user's live 2026-12-31: Word Bloom's strip stayed open)."""
    from sprigcast.core import showing
    from sprigcast.core.source import source_class

    try:
        own = bool(getattr(source_class(source.kind), "listed_sound", False)) or plugin_sound(source.kind)
    except Exception:  # noqa: BLE001 (a plugin removed since)
        return False
    return own and not showing.chat_only(source.settings or {})


def has_sound(collection: SceneCollection, source: SourceConfig) -> bool:
    """The sounds the mixer lists: mics, desktop and app sound, media, browser pages whose sound comes here, an
    Android screen with its sound on, and plugins with a sound of their own (Text to Speech, Critter Catch, Alerts:
    user 2026-12-13 "i cant locate the sound for tts, critter catch and other plugins")."""
    if source.kind in SOUND_KINDS:
        return not collection.device_off(source)  # global devices switched off: not listed
    if source.kind == "media":
        return True
    if source.kind == "browser":
        from sprigcast.sources.browser import sound_to_mixer

        return sound_to_mixer(source.settings)
    if source.kind == "android_screen":
        from sprigcast.sources.android_screen import sound_on

        return sound_on(source.settings)
    return plugin_heard(source)


def channel_of(source: SourceConfig) -> str:
    """The channel a sound is in: its Sound type ("group"), else where the mixer puts it (auto_group)."""
    group = str((source.settings or {}).get("group") or "")
    if group:
        return group
    return sound_home(source.name, source.kind)


def mode_of(source: SourceConfig) -> str:
    monitor = (source.settings or {}).get("monitor", False)
    return "me" if monitor == "only" else "both" if monitor else "stream"


def _device_name(source: SourceConfig) -> str:
    device = str((source.settings or {}).get("device") or "")
    return source.name if device.casefold() in ("", "default") else device


def split_member(source: SourceConfig) -> bool:
    """A sound App Split holds: an Application sound catching apps you put in, or a device you added with +.
    Mics, desktop sound, web pages, plugins and a capture's own sound stay in Sound only (user 2026-12-15: "the
    audio splitter is for outside audio like applications on the computer", "the user should be the only one")."""
    settings = source.settings or {}
    if source.kind == "app_audio" and not settings.get("device"):
        return not settings.get("capture_of") and not settings.get("pids")
    return source.kind in SOUND_KINDS and bool(settings.get("split_made") or settings.get("in_split"))


def split_channels(collection: SceneCollection) -> list[Channel]:
    """App Split's channels: Music, SFX, TTS and Voice, each with only what you put in it."""
    return channels(collection, SPLIT_CHANNELS, only=SPLIT_CHANNELS)


def channels(collection: SceneCollection, names: list[str] | tuple[str, ...] = (),
             only: tuple[str, ...] | None = None) -> list[Channel]:
    """Every channel with its sounds: the names given (the Sound types, A to Z) first, then any other a sound is
    in. A channel with no sounds is still listed when named, so apps can be added to it. `only`: just these
    channels, with just App Split's own sounds (split_member)."""
    out = {name: Channel(name) for name in names}
    modes: dict[str, list[str]] = {}
    for source in collection.sources:
        if not has_sound(collection, source):
            continue
        name = channel_of(source)
        if only is not None and (name not in only or not split_member(source)):
            continue
        channel = out.setdefault(name, Channel(name))
        if not channel.sounds:
            channel.headphone_db = monitor_db(source)
        if source.kind != "audio_output":  # desktop sound already plays on your speakers: no Me / Both
            modes.setdefault(name, []).append(mode_of(source))
        channel.sounds.append(source.id)
        settings = source.settings or {}
        if source.kind == "app_audio" and not settings.get("device"):
            channel.apps.extend(a for a in sorted(wanted_apps(settings)) if a not in channel.apps)
        elif source.kind in SOUND_KINDS:
            channel.devices.append(_device_name(source))
            channel.device_ids.append(source.id)
        else:
            channel.others.append(source.name)
            channel.other_ids.append(source.id)
        if not (source.kind == "app_audio" and not settings.get("device")) and (
                settings.get("split_made") or sound_home(source.name, source.kind) != name):
            channel.moved_in.append(source.id)
    for name, seen in modes.items():
        channel = out[name]
        channel.mode = max(MODES, key=lambda m: (seen.count(m), m == seen[0]))  # most of them; ties: the first
        channel.mixed = len(set(seen)) > 1
    return list(out.values())


def suggested_channel(app: str) -> str:
    """Where an app goes when picked from "apps open now": its usual type (Spotify -> Music, Discord -> Voice...),
    else Game (an app you'd split off is most often a game)."""
    plain = plain_app(app)
    for kind in SOUND_TYPES:
        if plain in {plain_app(a) for a in kind.apps}:
            return CHANNEL_OF_PRESET.get(kind.key, "Other")
    return "Game"


def pick_list(collection: SceneCollection, running: list) -> list[tuple[str, str, str]]:
    """The "pick your apps" list: (app as shown, channel it is in now or "", channel suggested), A to Z.
    `running` is sources/app_audio.running_apps() (asked by the window, off the UI thread if it likes), or
    (app, group) pairs from apps_to_pick: then grouped as those come (pick_groups)."""
    running = [r[0] if isinstance(r, tuple) else r for r in running]
    caught = {}
    for source in collection.sources:
        if source.kind == "app_audio" and not source.settings.get("device"):
            for app in wanted_apps(source.settings):
                caught.setdefault(app, channel_of(source))
    out = []
    for app in sorted(set(running), key=str.lower):
        plain = plain_app(app)
        if plain in {"sprigcast", "python", "pythonw"}:
            continue
        out.append((app, caught.get(plain, ""), suggested_channel(app)))
    return out


def pick_groups(collection: SceneCollection, picks: list[tuple[str, str]]) -> list[tuple[str, list]]:
    """App Split's + list in groups, each A to Z: ("Playing Sound Now", ...), ("Games", ...), ("Other Apps
    Open", ...), from app_audio.apps_to_pick(); empty groups left out. Each entry as pick_list gives it."""
    group_of = {plain_app(app): group for app, group in picks}
    rows = pick_list(collection, picks)
    out = []
    for key, title in (("playing", "Playing Sound Now"), ("game", "Games"), ("open", "Other Apps Open")):
        mine = [row for row in rows if group_of.get(plain_app(row[0]), "open") == key]
        if mine:
            out.append((title, mine))
    return out


def _app_sound(collection: SceneCollection, channel: str) -> SourceConfig | None:
    """The channel's app sound: the one catching apps by name (not an output, not a capture's own sound)."""
    return next((s for s in collection.sources if s.kind == "app_audio" and channel_of(s) == channel
                 and not s.settings.get("device") and not s.settings.get("capture_of")
                 and not s.settings.get("pids")), None)


def _picked(source: SourceConfig) -> list[str]:
    """Its apps as a list it owns: a type's usual apps written out the first time one is added or taken away."""
    apps = [str(a) for a in source.settings.get("apps") or [] if str(a).strip()]
    return apps or sorted(wanted_apps(source.settings))


def _join(collection: SceneCollection, channel: str, sound: SourceConfig) -> None:
    """A sound that just came into a channel goes where the channel goes (Stream, Me or Both) at its headphone
    volume, and stays off in a channel that's off, like a Wave Link channel. An app put in a Me channel used to start on the stream (monitor off) and
    the strip still said Me. A channel with nothing else in it leaves the sound as it is."""
    if not split_member(sound):
        return  # a sound only in that Sound type: App Split doesn't set it
    others = [s for s in _members(collection, channel) if s.id != sound.id]
    switched = [s for s in others if s.kind != "audio_output"]  # what says on or off (is_on)
    off = all(s.settings.get("muted") for s in switched) if switched else channel in collection.audio.split_off
    if not others:
        if off:  # an empty channel switched off: off too
            sound.settings = {**sound.settings, "muted": True}
        return
    settings = dict(sound.settings)
    routed = [s for s in others if s.kind != "audio_output"]
    if routed and sound.kind != "audio_output":  # desktop sound already plays on your speakers: it stays Stream
        seen = [mode_of(s) for s in routed]
        mode = max(MODES, key=lambda m: (seen.count(m), m == seen[0]))  # as channels() shows it
        settings["monitor"] = {"stream": False, "me": "only", "both": True}[mode]
    settings["monitor_db"] = monitor_db(others[0])
    if off and sound.kind != "audio_output":
        settings["muted"] = True  # into a channel that's off: off too
    sound.settings = settings


def remove_app(collection: SceneCollection, app: str, keep: str | None = None) -> list[str]:
    """Take an app out of every channel (but `keep`). Returns the ids of the sounds changed."""
    plain, changed = plain_app(app), []
    for source in collection.sources:
        if source.kind != "app_audio" or source.settings.get("device") or source.settings.get("capture_of") \
                or channel_of(source) == keep or plain not in wanted_apps(source.settings):
            continue
        settings = dict(source.settings)
        if "auto_game" not in settings:
            settings["auto_game"] = follows_game(source.settings)  # a Games sound keeps the game in front
        settings["apps"] = [a for a in _picked(source) if plain_app(a) != plain]
        settings["apps_own"] = True  # the last one out leaves none, not the type's usual apps
        source.settings = settings
        changed.append(source.id)
    return changed


def add_app(collection: SceneCollection, channel: str, app: str) -> SourceConfig:
    """Put an app in a channel (like dragging it onto a Wave Link channel): out of any other channel, into the
    channel's app sound, which is made when it has none. Returns that sound."""
    remove_app(collection, app, keep=channel)
    sound = _app_sound(collection, channel)
    if sound is None:
        preset = PRESET_OF.get(channel, "custom")
        others = collection.sources
        taken = preset != "custom" and any(s.kind == "app_audio" and s.settings.get("preset") == preset
                                           for s in others)  # that type is in another channel already
        sound = SourceConfig(id=collection.new_id(f"sound-{preset}"), kind="app_audio", name=channel,
                             settings={"preset": "custom" if taken else preset, "apps": [app], "apps_own": True,
                                       "group": channel,
                                       "auto_game": False, "volume_db": 0.0, "muted": False})
        if channel == "Game" and not taken:
            sound.settings["auto_game"] = True  # the Game channel also catches the full-screen game in front
        collection.sources.append(sound)
        _join(collection, channel, sound)
        return sound
    if plain_app(app) not in wanted_apps(sound.settings):
        settings = dict(sound.settings)
        if "auto_game" not in settings:
            settings["auto_game"] = follows_game(sound.settings)
        settings["apps"] = [*_picked(sound), app]
        settings["apps_own"] = True
        sound.settings = settings
    return sound


def type_sound(collection: SceneCollection, key: str) -> SourceConfig | None:
    """The Application sound already playing a Sound type (Games, Music, Voice chat...): one of that type, or the
    one App Split made for its channel."""
    channel = CHANNEL_OF_PRESET.get(key)
    return next((s for s in collection.sources if s.kind == "app_audio" and not s.settings.get("device")
                 and not s.settings.get("capture_of") and not s.settings.get("pids")
                 and (s.settings.get("preset") == key or (channel is not None and channel_of(s) == channel))), None)


def type_offered(collection: SceneCollection, key: str) -> bool:
    """Whether Sound → + → Application Audio lists this type: not while its channel is off in App Split (user
    2026-12-14: "audio splitter controls application sounds, so if its off in the splitter it does not show up
    in the list"). A type with no channel of its own is always listed."""
    channel = CHANNEL_OF_PRESET.get(key)
    if key not in SPLIT_PRESETS or channel is None:
        return False  # games come with a game capture, web pages bring their own sound (user 2026-12-15)
    return split_enabled(collection) and is_on(collection, channel) and holds_apps(collection, channel)


def split_enabled(collection: SceneCollection) -> bool:
    """App Split's one switch."""
    return bool(getattr(collection.audio, "split_on", True))


def set_split_on(collection: SceneCollection, on: bool) -> list[str]:
    """App Split on or off as a whole. Off: every sound it holds goes silent (how each was is kept in
    "split_held") and desktop sound has its apps again; on: each comes back as it was. Returns the ids changed."""
    if split_enabled(collection) == bool(on):
        return []
    collection.audio.split_on = bool(on)
    changed = []
    for sound in collection.sources:
        if not split_member(sound) or not has_sound(collection, sound):
            continue
        settings = dict(sound.settings)
        if on:
            if "split_held" not in settings:
                continue
            settings["muted"] = bool(settings.pop("split_held"))
        else:
            settings["split_held"] = bool(settings.get("muted"))
            settings["muted"] = True
        sound.settings = settings
        changed.append(sound.id)
    return changed


def holds_apps(collection: SceneCollection, channel: str) -> bool:
    """Whether apps were put in a channel (or it follows the game in front): only those are offered in Sound → +
    → Application Audio, not every type (user 2026-12-15: "only the ones that have things added will show up as
    an option to add so that it only shows what is needed and not just a long list")."""
    return any(s.kind == "app_audio" and not s.settings.get("device") and not s.settings.get("capture_of")
               and (wanted_apps(s.settings) or follows_game(s.settings)) for s in _members(collection, channel))


def usual_left(collection: SceneCollection, key: str, but: str | None = None) -> list[str]:
    """A Sound type's usual apps but the ones another app sound (not `but`) catches: Spotify moved to Game
    stays in Game, not in Music too."""
    from sprigcast.sources.app_audio import TYPES

    elsewhere: set[str] = set()
    for source in collection.sources:
        if source.kind == "app_audio" and not source.settings.get("device") and source.id != but:
            elsewhere |= wanted_apps(source.settings)
    return [a for a in TYPES[key].apps if plain_app(a) not in elsewhere]


def add_type_sound(collection: SceneCollection, key: str) -> SourceConfig:
    """Sound → + → an Application sound of a type: it is that type's App Split channel, and starts empty (user
    2026-12-15: "start all sounds in the splitter blank ... so that the user can set up what they want"). It plays
    only the apps put in the channel, at the channel's Stream / Me / Both and on or off. Games still follow the
    full-screen game in front. Returns the new sound; call type_sound first."""
    from sprigcast.sources.app_audio import TYPES

    kind = TYPES[key]
    channel = CHANNEL_OF_PRESET.get(key)
    settings = {"preset": key, "apps": [], "apps_own": True, "auto_game": bool(kind.auto_game), "volume_db": 0.0,
                "muted": False}
    if channel is not None:
        settings["group"] = channel
    sound = SourceConfig(id=collection.new_id(f"sound-{key}"), kind="app_audio", name=kind.name, settings=settings)
    collection.sources.append(sound)
    _join(collection, channel_of(sound), sound)
    return sound


def add_device(collection: SceneCollection, channel: str, device: str, output: bool = False) -> SourceConfig:
    """Put a device in a channel: a recording device (a mic, a capture card's sound input), or with output=True
    what plays on an output. A sound already taking that device moves; else a new one is made."""
    kind = "audio_output" if output else "audio_input"
    sound = next((s for s in collection.sources if s.kind == kind and s.settings.get("device") == device), None)
    new = sound is None
    if new:
        if collection.audio.global_sources is None:  # pin the global devices before a new one joins
            collection.audio.global_sources = collection.global_device_ids()
        sound = SourceConfig(id=collection.new_id("sound"), kind=kind, name=device,
                             settings={"device": device, "volume_db": 0.0, "muted": False, "split_made": True})
        collection.sources.append(sound)
    joins = new or channel_of(sound) != channel or not split_member(sound)
    sound.settings = {**sound.settings, "group": channel, "in_split": True}  # you put it here: App Split holds it
    if joins:
        _join(collection, channel, sound)
    return sound


def move_sound(collection: SceneCollection, source_id: str, channel: str) -> SourceConfig:
    """Move one sound (an app sound, a device, a capture's own sound) to another channel."""
    sound = collection.source(source_id)
    moved = channel_of(sound) != channel
    sound.settings = {**sound.settings, "group": channel}
    if moved:
        _join(collection, channel, sound)
    return sound


def _members(collection: SceneCollection, channel: str) -> list[SourceConfig]:
    """What App Split holds in a channel (split_member): Stream/Me/Both, headphones and on/off never reach a mic
    or other sound that only shares the channel's Sound type (Bramble 2026-12-15: the plain Mic in Voice)."""
    return [s for s in collection.sources if has_sound(collection, s) and channel_of(s) == channel
            and split_member(s)]


def set_mode(collection: SceneCollection, channel: str, mode: str) -> list[str]:
    """Stream, Me or Both for every sound in the channel. Returns the ids changed."""
    if mode not in MODES:
        raise ValueError(f"mode is one of {MODES}")
    monitor = {"stream": False, "me": "only", "both": True}[mode]
    changed = []
    for sound in _members(collection, channel):
        if sound.kind == "audio_output":
            continue  # desktop sound already plays on your speakers: it stays Stream
        if sound.settings.get("monitor", False) != monitor:
            sound.settings = {**sound.settings, "monitor": monitor}
            changed.append(sound.id)
    return changed


def set_headphones(collection: SceneCollection, channel: str, db: float) -> list[str]:
    """The channel's headphone volume, in dB on top of its stream volume (-60 = silent in your headphones)."""
    low, high = MONITOR_DB_RANGE
    db = round(min(high, max(low, float(db))), 1)
    changed = []
    for sound in _members(collection, channel):
        if float(sound.settings.get("monitor_db", 0.0) or 0.0) != db:
            sound.settings = {**sound.settings, "monitor_db": db}
            changed.append(sound.id)
    return changed


def is_on(collection: SceneCollection, channel: str) -> bool:
    """A channel is on while any of its sounds plays (not muted: an Application sound muted in Sound turns its
    channel off here too); an empty channel as it was switched last."""
    sounds = _switched(collection, channel)
    if not sounds:
        return channel not in collection.audio.split_off
    return any(not s.settings.get("muted") for s in sounds)


def _switched(collection: SceneCollection, channel: str) -> list[SourceConfig]:
    """The sounds that say whether a channel is on: its members but desktop sound, which sits in Game for
    everything else (muting it in Sound mustn't switch Game off, or Games leaves Application Audio)."""
    return [s for s in _members(collection, channel) if s.kind != "audio_output"]


def tidy_split_off(collection: SceneCollection) -> bool:
    """Keep split_off in step with channels that have sounds (one unmuted in Sound and then deleted mustn't leave
    its channel reading off). Returns whether it changed."""
    now = list(collection.audio.split_off)
    for channel in {channel_of(s) for s in collection.sources if s.kind != "audio_output" and has_sound(collection, s)}:
        if not channel:
            continue
        sounds = _switched(collection, channel)
        if not sounds:
            continue
        on = any(not s.settings.get("muted") for s in sounds)
        if on and channel in now:
            now.remove(channel)
        elif not on and channel not in now:
            now.append(channel)
    if now == collection.audio.split_off:
        return False
    collection.audio.split_off = now
    return True


def set_on(collection: SceneCollection, channel: str, on: bool) -> list[str]:
    """Turn a channel on or off: every sound in it unmuted or muted, on the stream and in your headphones. Its
    apps stay out of desktop sound while it's off (split_off), so off is silent. Returns the ids changed."""
    changed = []
    off = [c for c in collection.audio.split_off if c != channel]
    collection.audio.split_off = off if on else [*off, channel]
    for sound in _members(collection, channel):
        if bool(sound.settings.get("muted")) == (not on):
            continue
        sound.settings = {**sound.settings, "muted": not on}
        changed.append(sound.id)
    return changed


def send_home(collection: SceneCollection, source_id: str) -> SourceConfig | None:
    """× on a device, web page or plugin's sound in a channel: a device + made is taken away again (None), unless
    a bloom shows it; anything else goes back to the channel it starts in (a mic to Voice, a page to Browser), as
    before it was moved. Its own Sound type is forgotten."""
    sound = collection.source(source_id)
    shown = any(item.source == source_id for scene in collection.scenes for item in scene.items)
    if sound.settings.get("split_made") and not shown:
        collection.sources = [s for s in collection.sources if s.id != source_id]
        if collection.audio.global_sources is not None:
            collection.audio.global_sources = [i for i in collection.audio.global_sources if i != source_id]
        return None
    settings = {k: v for k, v in sound.settings.items() if k not in ("group", "in_split")}
    sound.settings = settings
    _join(collection, channel_of(sound), sound)
    return sound


def split_off(collection: SceneCollection) -> dict:
    """What the other sounds catch by app, for desktop sound to leave out: {"split_apps": the app names (plain_app,
    A to Z), "split_pids": programs caught by id, "split_game": whether one follows the game in front, "split_by":
    app name -> the sound catching it, for the ones that play (unmuted): desktop sound takes an app back while
    that sound hears nothing of it (sources/audio.py)}. Muted or headphones-only sounds count too: their apps are
    theirs, on or off, not desktop sound's."""
    apps: set[str] = set()
    by: dict[str, str] = {}
    pids: set[int] = set()
    game = False
    off = not split_enabled(collection)  # switched off: desktop has its apps again (a capture's own sound stays out)
    for source in collection.sources:
        if source.kind != "app_audio" or source.settings.get("device"):
            continue
        if off and split_member(source):
            continue
        settings = source.settings or {}
        from sprigcast.sources.app_audio import wanted_pids

        caught = wanted_pids(settings)
        if caught:
            pids |= caught
            continue
        caught_apps = wanted_apps(settings)
        apps |= caught_apps
        if not settings.get("muted"):
            for app in caught_apps:
                by.setdefault(app, source.id)
        game = game or follows_game(settings)
    return {"split_apps": sorted(apps), "split_pids": sorted(pids), "split_game": game,
            "split_by": dict(sorted(by.items()))}


def sync_desktop(collection: SceneCollection) -> list[str]:
    """Desktop sound on the default output is everything else: what app sounds catch is written on it to leave
    out (sources/audio.py), so an app put in a channel plays there and only there (user 2026-12-14: "actually
    splitting the audio and having them play in the correct type"). Returns the ids changed."""
    tidy_split_off(collection)
    wanted = split_off(collection)
    changed = []
    for source in collection.sources:
        if source.kind != "audio_output" or str((source.settings or {}).get("device", "default")) != "default":
            continue
        now = {key: source.settings.get(key) for key in wanted}
        if not any(wanted[key] for key in ("split_apps", "split_pids", "split_game")):
            if any(now.values()):  # nothing split off any more: plain desktop sound again
                source.settings = {k: v for k, v in source.settings.items() if k not in wanted}
                changed.append(source.id)
            continue
        if now != wanted:
            source.settings = {**source.settings, **wanted}
            changed.append(source.id)
    return changed


def capture_channel(capture: SourceConfig) -> str | None:
    """Where a capture's own sound starts: Game for a game or window capture and for a game capture card (HD60,
    4K60, Live Gamer...); None (its own row, by what it is) for a camera-style capture such as a Cam Link."""
    if capture.kind in ("game_capture", "window_capture"):
        return "Game"
    from sprigcast.sources.camera import is_capture_card

    name = str((capture.settings or {}).get("name") or capture.name)
    return "Game" if capture.kind == "camera" and is_capture_card(name) else None


__all__ = ["CAPTURE_CARD_NOTE", "Channel", "MODES", "SPLIT_CHANNELS", "SPLIT_PRESETS", "set_split_on",
           "split_channels", "split_enabled", "split_member", "add_app", "add_device", "add_type_sound", "auto_group", "holds_apps", "capture_channel",
           "channel_of", "channels", "has_sound", "is_on", "mode_of", "move_sound", "pick_list", "remove_app",
           "send_home", "set_headphones", "set_mode", "set_on", "split_off", "suggested_channel", "sync_desktop",
           "type_sound"]
