"""Audio Split (Tools > Audio Split, 0.6): sound split into channels the way Elgato Wave Link does it, with no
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

from dataclasses import dataclass, field

from sprigcast.audio.mixer import MONITOR_DB_RANGE, monitor_db
from sprigcast.core.scene import SceneCollection, SourceConfig
from sprigcast.sources.app_audio import SOUND_TYPES, follows_game, plain_app, wanted_apps

SOUND_KINDS = ("app_audio", "audio_input", "audio_output")
# A channel's app sound type (sources/app_audio.py preset) by channel name; any other channel catches "custom" apps
PRESET_OF = {"Game": "games", "Music": "music", "SFX": "sfx", "TTS": "tts", "Voice": "voice", "Browser": "browser"}
CHANNEL_OF_PRESET = {preset: name for name, preset in PRESET_OF.items()}
MODES = ("stream", "me", "both")  # where a channel goes: the stream only, your headphones only, or both
CAPTURE_CARD_NOTE = "Capture cards start in Game. Move it if it isn't a game."


@dataclass
class Channel:
    name: str
    sounds: list[str] = field(default_factory=list)  # source ids
    apps: list[str] = field(default_factory=list)  # app names its app sounds catch (plain_app)
    devices: list[str] = field(default_factory=list)  # device names its device sounds take
    mode: str = "stream"  # "stream" | "me" | "both"; "mixed" when its sounds differ
    headphone_db: float = 0.0  # the first sound's; set_headphones sets them all


def channel_of(source: SourceConfig) -> str:
    """The channel a sound is in: its Sound type ("group"); one never put in one goes by what it is."""
    settings = source.settings or {}
    group = str(settings.get("group") or "")
    if group:
        return group
    if source.kind == "app_audio":
        return CHANNEL_OF_PRESET.get(str(settings.get("preset", "")), "Other")
    if source.kind == "audio_input":
        return "Voice"
    return "Game" if source.kind == "audio_output" else "Other"


def mode_of(source: SourceConfig) -> str:
    monitor = (source.settings or {}).get("monitor", False)
    return "me" if monitor == "only" else "both" if monitor else "stream"


def channels(collection: SceneCollection, names: list[str] | tuple[str, ...] = ()) -> list[Channel]:
    """Every channel with its sounds: the names given (the Sound types, A to Z) first, then any other a sound is
    in. A channel with no sounds is still listed when named, so apps can be added to it."""
    out = {name: Channel(name) for name in names}
    for source in collection.sources:
        if source.kind not in SOUND_KINDS:
            continue
        name = channel_of(source)
        channel = out.setdefault(name, Channel(name))
        if not channel.sounds:
            channel.mode, channel.headphone_db = mode_of(source), monitor_db(source)
        elif mode_of(source) != channel.mode:
            channel.mode = "mixed"
        channel.sounds.append(source.id)
        if source.kind == "app_audio" and not source.settings.get("device"):
            channel.apps.extend(a for a in sorted(wanted_apps(source.settings)) if a not in channel.apps)
        elif source.settings.get("device"):
            channel.devices.append(str(source.settings["device"]))
    return list(out.values())


def suggested_channel(app: str) -> str:
    """Where an app goes when picked from "apps open now": its usual type (Spotify -> Music, Discord -> Voice...),
    else Game (an app you'd split off is most often a game)."""
    plain = plain_app(app)
    for kind in SOUND_TYPES:
        if plain in {plain_app(a) for a in kind.apps}:
            return CHANNEL_OF_PRESET.get(kind.key, "Other")
    return "Game"


def pick_list(collection: SceneCollection, running: list[str]) -> list[tuple[str, str, str]]:
    """The "pick your apps" list: (app as shown, channel it is in now or "", channel suggested), A to Z.
    `running` is sources/app_audio.running_apps() (asked by the window, off the UI thread if it likes)."""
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


def _app_sound(collection: SceneCollection, channel: str) -> SourceConfig | None:
    """The channel's app sound: the one catching apps by name (not an output, not a capture's own sound)."""
    return next((s for s in collection.sources if s.kind == "app_audio" and channel_of(s) == channel
                 and not s.settings.get("device") and not s.settings.get("capture_of")
                 and not s.settings.get("pids")), None)


def _picked(source: SourceConfig) -> list[str]:
    """Its apps as a list it owns: a type's usual apps written out the first time one is added or taken away."""
    apps = [str(a) for a in source.settings.get("apps") or [] if str(a).strip()]
    return apps or sorted(wanted_apps(source.settings))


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
                             settings={"preset": "custom" if taken else preset, "apps": [app], "group": channel,
                                       "auto_game": False, "volume_db": 0.0, "muted": False})
        if channel == "Game" and not taken:
            sound.settings["auto_game"] = True  # the Game channel also catches the full-screen game in front
        collection.sources.append(sound)
        return sound
    if plain_app(app) not in wanted_apps(sound.settings):
        settings = dict(sound.settings)
        if "auto_game" not in settings:
            settings["auto_game"] = follows_game(sound.settings)
        settings["apps"] = [*_picked(sound), app]
        sound.settings = settings
    return sound


def add_device(collection: SceneCollection, channel: str, device: str, output: bool = False) -> SourceConfig:
    """Put a device in a channel: a recording device (a mic, a capture card's sound input), or with output=True
    what plays on an output. A sound already taking that device moves; else a new one is made."""
    kind = "audio_output" if output else "audio_input"
    sound = next((s for s in collection.sources if s.kind == kind and s.settings.get("device") == device), None)
    if sound is None:
        if collection.audio.global_sources is None:  # pin the global devices before a new one joins
            collection.audio.global_sources = collection.global_device_ids()
        sound = SourceConfig(id=collection.new_id("sound"), kind=kind, name=device,
                             settings={"device": device, "volume_db": 0.0, "muted": False})
        collection.sources.append(sound)
    sound.settings = {**sound.settings, "group": channel}
    return sound


def move_sound(collection: SceneCollection, source_id: str, channel: str) -> SourceConfig:
    """Move one sound (an app sound, a device, a capture's own sound) to another channel."""
    sound = collection.source(source_id)
    sound.settings = {**sound.settings, "group": channel}
    return sound


def _members(collection: SceneCollection, channel: str) -> list[SourceConfig]:
    return [s for s in collection.sources if s.kind in SOUND_KINDS and channel_of(s) == channel]


def set_mode(collection: SceneCollection, channel: str, mode: str) -> list[str]:
    """Stream, Me or Both for every sound in the channel. Returns the ids changed."""
    if mode not in MODES:
        raise ValueError(f"mode is one of {MODES}")
    monitor = {"stream": False, "me": "only", "both": True}[mode]
    changed = []
    for sound in _members(collection, channel):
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


def capture_channel(capture: SourceConfig) -> str | None:
    """Where a capture's own sound starts: Game for a game or window capture and for a game capture card (HD60,
    4K60, Live Gamer...); None (its own row, by what it is) for a camera-style capture such as a Cam Link."""
    if capture.kind in ("game_capture", "window_capture"):
        return "Game"
    from sprigcast.sources.camera import is_capture_card

    name = str((capture.settings or {}).get("name") or capture.name)
    return "Game" if capture.kind == "camera" and is_capture_card(name) else None


__all__ = ["CAPTURE_CARD_NOTE", "Channel", "MODES", "add_app", "add_device", "capture_channel",
           "channel_of", "channels", "mode_of", "move_sound", "pick_list", "remove_app", "set_headphones",
           "set_mode", "suggested_channel"]
