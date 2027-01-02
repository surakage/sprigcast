# SprigCast control API

Let stream tools, control decks, bots, scripts and plugins drive SprigCast.

> **Preview.** This API is still taking shape: action names, fields and events may change between
> versions. `hello` says `"api": 0, "preview": true` until it settles at `"api": 1`.

Turn it on in **Settings → Connections**, then connect a WebSocket to:

```
ws://127.0.0.1:4455/sprigcast
```

SprigCast listens on `127.0.0.1` and on `::1`, so `localhost` connects just as fast.

The port and password are the ones shown in Settings → Connections. Apps on other devices can connect only when "Let phones and other computers on my network connect" is on (an Expert settings row).

## Places and ids

`place.changed` says when one place you stream to changes while the others carry on. `state` and `was` are `connecting`, `live`, `reconnecting` or `stopped`. `reconnects` counts how often it lost its connection or a new try failed, and `dropped` is true when it had been live. A drop is `was: "live", state: "reconnecting"`; each failed try sends it again with one more in `reconnects`; back again is `was: "reconnecting", state: "live"`.

```json
{"event": "place.changed", "place": "out-5", "name": "Kick (horizontal)", "service": "kick", "shape": "horizontal", "state": "reconnecting", "was": "live", "reconnects": 1, "dropped": true}
```

Wherever a place is asked for, its id (`out-5`), its name (`Kick (horizontal)`) or its service (`kick`) will do.

A new source's id says what it is: `capture-3` (a camera or capture card), `display-1`, `window-2`, `game-1`, `audio-in-1`, `audio-out-1`, `app-audio-1`. Sources made earlier keep the id they have. Either spelling finds the source: `camera-3` and `capture-3` are the same one, so an id an app saved keeps working.

## Words

| Word | Meaning |
| --- | --- |
| bloom | a show you put on air (a scene) |
| sprig | a reusable part placed inside blooms, with optional Live states |
| item | one thing inside a bloom or sprig |
| shape | a canvas: `horizontal` or `vertical` |
| sound | anything in the mixer |
| place | somewhere you stream to (Twitch, YouTube…) |
| garden | a whole set of blooms, sprigs and sources (OBS's scene collection) |
| path | where and how you go out: places, encoder and recording settings (OBS's profile) |

Things are named by **name or id**. Any action that changes a bloom takes `shape`: `both` (the default), or one shape.

## Connecting

```
server → {"hello": {"app": "SprigCast", "version": "0.1.0", "api": 0, "preview": true, "auth": {"salt": "…", "challenge": "…"}}}
app    → {"auth": "<answer>", "events": ["bloom", "sound"]}
server → {"welcome": {"api": 0, "events": ["bloom", "sound"]}}
```

`auth` is `null` when no password is set. Then send `{"events": "all"}` (or a list, or `"none"`) to start. Add `"name": "My app"` to that first message and SprigCast's log names your app by it (an app paired with a code is named by its pairing instead). It's only for the log.

The password answer is `base64(sha256(base64(sha256(password + salt)) + challenge))`. This is the same as obs-websocket's, so existing client code can be reused.

### Pair a device (no password to copy)

In SprigCast, **Settings → Connections → Pair a device** shows a 6-digit code for 2 minutes. The app sends it once, instead of `auth`, with a name for itself:

```
app    → {"pair": "123456", "name": "Stream Deck", "events": "all"}
server → {"paired": {"key": "sc_…", "name": "Stream Deck"}}
server → {"welcome": {"api": 0, "events": [...]}}
```

Keep the `key`: from then on use it exactly where the password goes (the `auth` answer, `Authorization: Bearer`, `?password=`, and the OBS-compatible door). Each device has its own key; **Remove** next to it in Settings → Connections stops it at once without changing the password for anything else. A wrong or expired code closes with `4011`. Five wrong codes within a minute lock pairing for a minute: the code is cancelled and every try is refused (web links answer `429`) until the minute is up, then press Pair a device for a new code.

Web links can pair too, even while **Allow web links** is off (the key also opens the WebSocket):

```
GET http://127.0.0.1:4455/api/pair?code=123456&name=Streamer.bot
→ {"ok": true, "result": {"key": "sc_…", "name": "Streamer.bot"}}
```

### Apps on this PC

While the API runs, SprigCast writes `%LOCALAPPDATA%\Slothbloom\SprigCast\api.json` (`app`, `port`, `path`, `password`) so apps on the same PC connect with nothing typed, the way Elgato's OBS plugin reads obs-websocket's settings. The `password` there is this PC's own key, not your password, and it changes when the password does. The file is removed when the API stops.

It also writes `%APPDATA%\SprigCast\connection.json` for apps that find SprigCast by themselves (THSV StreamBridge): `app`, `version`, `port`, `path` (`/sprigcast`), `obsCompatible` (OBS-style connection on), `passwordSet` and `pid`. It never holds the password or a key, so those apps still ask you for the password. It is removed when the API stops.

The password and paired keys are stored encrypted for your Windows account (DPAPI), not as plain text.

## Asking

```
app    → {"id": "7", "do": "bloom.show", "bloom": "BRB", "shape": "both"}
server → {"id": "7", "ok": true, "result": {…}}
server → {"id": "7", "ok": false, "error": {"code": "not_found", "message": "No bloom called 'BRB'."}}
```

Error codes:

| Code | Meaning |
| --- | --- |
| `bad_request` | a field is missing or has the wrong type |
| `not_found` | no such bloom, sprig, item, sound, source, filter or place; the error also has `what` (bloom, sprig, source, item, filter, shape, state, place, hotkey, kind) and `name` (what was asked for) |
| `not_allowed` | it can't be done here, e.g. putting a sprig on air |
| `busy` | already doing it, e.g. already live |
| `unknown_action` | no such action |
| `doctor_warnings` | going live or recording would have asked first (the Stream doctor, low space): nothing started; `warnings` lists why, and `force: true` goes ahead |
| `places_differ` | stream.start was given `places` and the places switched on aren't exactly those: nothing started; `places` lists the ones switched on |
| `plugin_missing` | the action comes with a store plugin that isn't added; the message names it |
| `declined` | the person at the PC said no (Don't Send), or no one answered in time: nothing was sent |
| `failed` | something went wrong inside SprigCast |

These codes are never renamed; new ones may be added. `app.actions` returns every action with its fields, so a plugin can build its menus from it.

### Features

`app.info` has `features`: names of what this SprigCast can do, so an app can check instead of guessing from the shape of an answer. Names are only ever added. `api` stays 0 (preview) until SprigCast's first public release; the features list is what to check. `app.info` also has `build`: the version as SprigCast shows it, which names a test build ("0.2.0 test build 44958599961 (478ea9a)"; the same as `version` for a release). `version` stays the plain version number. `app.info` also has `canvases`: each canvas's `id`, `width`, `height`, `fps` and `enabled`, for placing things in canvas pixels.

| Feature | What it means |
| --- | --- |
| `bloom.new` | bloom.new, bloom.remove, source.new, item.add |
| `places.status` | stream.status places, place.start, place.stop |
| `youtube.viewers` | youtube.viewers |
| `viewers.counts` | viewers.counts |
| `screenshot.source` | screenshot.take with source or bloom |
| `away.mode` | away.start, away.back, away.toggle, away.set, away.status; away.changed events |
| `phone.anywhere` | Control From Anywhere: phone.anywhere gives a paired phone its secret (home network only) |
| `phone.needs` | Needs You from a phone: needs.list, needs.allow, needs.skip and the needs.changed event |
| `chat.unban` | chat.unban undoes a chat.ban (the phone's Undo after "{name} Banned"); chat.ban answers banId on YouTube |
| `phone.handoff` | Move the stream to the phone: handoff.start (held; dry: true tests it) and handoff.cancel |
| `phone.handoff.youtube` | handoff.start answers `youtube`, when the PC is live there: `{broadcastId, streamId}` of the broadcast viewers watch (null when YouTube shows none), so the phone sends to that same key |
| `details.youtubeLive` | details.get answers `youtubeLive`: YouTube shows the stream live now; `waiting` is then false |
| `plugins.enabled` | plugins.list: id, enabled, store plugins not added |
| `plugin.missing` | plugin_missing error |
| `effects.autoend` | hide.*, roll.spin, freeze.* end by themselves after seconds (1-600); a new call restarts the time |
| `source.rotate` | source.rotate |
| `start.warnings` | stream.start / record.start answer doctor_warnings, force: true goes ahead |
| `canvas.size` | app.info canvases: id, width, height, fps, enabled |
| `item.scale_xy` | item.place scale_x / scale_y |
| `events.effect` | effect.ended |
| `events.plugins` | plugins.changed |
| `events.lists` | sources.changed, items.changed |
| `notfound.what` | not_found errors carry what and name |
| `page.api` | Web page sources: window.sprigcast (app, version, visible, bloom...) and its events |
| `effects.freeze` | freeze.start / freeze.stop / freeze.toggle (Freeze plugin), effect.ended "freeze.start" |
| `looks.timed` | look.flash, look.shake, look.blur, look.tint and look.stop: built in (no plugin), each off by itself after `seconds`. One flash at a time: `startsIn` says how long one waits |
| `record.pause` | record.pause / resume / toggle_pause / chapter, record.status paused, record.paused event |
| `place.bandwidth_test` | place.set bandwidth_test (Twitch test mode); places.list says it where there is one |
| `place.bitrate` | place.set bitrateKbps (500-50000) for the next Go live; places.list says each place's bitrateKbps |
| `place.audio` | place.set audio stream or vod (VOD-safe sound for that place); places.list says each place's audio |
| `screenshot.bloom_off_air` | screenshot.take {bloom, shape}: any bloom on its canvas without putting it on air |
| `item.place_full` | item.place crop, bounds, bounds_width/height, bounds_align, align |
| `item.edit` | item.lock, item.remove, item.duplicate, source.remove, source.refresh |
| `groups` | group.make, group.ungroup; group.* and groups.list name the sprig.* actions |
| `chat.polls` | poll.start, poll.end, poll.status, prediction.start, prediction.settle; the events `poll.changed` and `prediction.changed` (group "chat") |
| `twitch.pins` | twitch.pin, twitch.unpin and chat.announce: pins and announcements in Twitch's own chat |
| `points.shop` | shop.get, shop.set and shop.answer: the Points Shop (Viewer Requests grown into a shop) |
| `blocked.sync` | blockedWords.sync: Auto Mod's Blocked Words and Twitch's blocked terms kept as one list |
| `twitch.moderation` | moderation.needs, moderation.held, moderation.unban, moderation.suspicious, moderation.warn and moderation.channels: Twitch's own moderation; the event `moderation.needs` (group "chat") |
| `edit.undo` | edit.undo / edit.redo; {"steps", "one_step": true}: all or none, one undo step |
| `steps.dry_run` | {"steps", "dry_run": true}: nothing kept; answers the layouts and overlaps it would make |
| `events.item_moved` | item.moved when something is moved, sized, cropped or turned |
| `filters.share` | a placed sprig's filters follow on its other canvases; filters.share, filters.list same_on_both_canvases |
| `sound.monitor` | sound.monitor (off, on, only); sounds.list and sound.changed carry monitor |
| `app.optimize` | app.optimize opens Optimize without holding the answer; optimize.finished when it closes |
| `app.checkUpdates` | app.checkUpdates: available, version, current; the update pop-up shows when one is out |
| `sound.ducking` | sounds.list says ducking (true or false); sound.micFirst answers on; the sound.ducking event {on} when it changes |
| `filters.shape` | filter.* and filters.list take shape (both, horizontal, vertical) for a sprig's placements on one canvas |
| `layout.get` | layout.get: every item's place, crop, bounds, source size and canvas box; flat, overlaps |
| `source.state` | source.get loaded, state ("capturing 1920x1080", "camera not found, retrying"), size, cameraSize, asleep |
| `places.size` | places.list size [w, h] and fps (what is sent: the place's own, else its shape's), and enhanced on Twitch |
| `screenshot.bloom_id` | screenshot.take: every canvas or bloom picture says bloom and bloomId (null: nothing on air there) |
| `clip.save_note` | clip.save answers clip (true: a clip is being saved) and, when it is false, a note saying why and when one can be |
| `screenshot.skipped` | screenshot.take {bloom}: every shape it's in, skipped names a shape left out; canvas pictures are on black |
| `places.ready` | places.list name, ready, problem ("Needs a stream key"): why a place can't go live yet |
| `events.place_changed` | `place.changed`: one place started, dropped, is trying again, came back or stopped |
| `places.names` | A place answers to its name ("Twitch (horizontal)") as well as its id; places.list `fullName`; stream.status places `state` and `reconnects` |
| `source.id_aliases` | A source answers to its id with its kind's older or newer prefix too (`camera-3` and `capture-3` are the same source) |
| `app_audio.pids` | app_audio settings pids: [process id, ...] catches those processes' trees instead of apps |
| `sound.musicMode` | sound.musicMode {sound, on}; sounds.list carries musicMode |
| `item.transition` | item.transition: a leaf's Show and Hide transitions (none, fade, slide, swipe) |
| `phone.link` | phone.cameras says code, fingerprint, pcId and streamCaps; the event group "phone" (asked for by name) brings phone.keyframe and phone.health; the PC answers mDNS as `_sprigcast._tcp` on the home network |
| `phone.usb` | phone.cameras says `usb` (true while a phone plugged in by cable reaches this PC through `adb reverse` of the page's and the API's ports; only while adb already runs on the PC); the app can then use 127.0.0.1; the event phone.usb {usb, model} (group "phone") says when a phone links or unlinks |
| `phone.tally` | phone.cameras `onAir`; the event `phone.tally` {code, onAir} (group "phone") when a Phone leaf goes on or off air while live or recording |
| `phone.away` | phone.away {code, on}: Camera From Anywhere through the guest link (home network only); phone.cameras `away` {on, room, state}; the event `phone.away` (group "phone") when its state changes |
| `phone.thumb` | phone.thumb: a small JPEG of a Phone leaf for the companion app's leaf cards |
| `stream.marker` | stream.marker: a Twitch stream marker and/or a recording chapter, answering where it went |
| `sprouts` | sprouts.list, sprouts.run, sprouts.signal, sprouts.values, sprouts.setValue and sprouts.stop: the streamer's own "when this happens, do these things"; the event `sprouts.changed` |
| `browser.h264` | Only when Web pages play H.264/AAC themselves (video tags, streaming players); without it MP4 files still play, converted |

### Step lists

Send several actions in one message, with waits between them. One answer comes back when the
last step is done:

```
app    → {"id": "8", "steps": [
            {"do": "item.show", "bloom": "Main", "item": "Alert"},
            {"wait": 5000},
            {"do": "item.hide", "bloom": "Main", "item": "Alert"}]}
server → {"id": "8", "ok": true, "result": {"steps": [{"ok": true, …}, {"ok": true, "waited": 5000}, {"ok": true, …}]}}
```

- `wait` is in milliseconds (all the waits together: at most 10 minutes). SprigCast keeps running while it waits.
- A list holds at most 100 steps.
- A failing step stops the list. Send `"stopOnError": false` to carry on.

#### Several changes as one

Add `"one_step": true` to a step list and its steps are taken together: all of them work, or nothing changes. They are saved and drawn once, and are one step for undo (Ctrl+Z in SprigCast, or `edit.undo`). The answer's `result` has `applied` (true or false) next to `steps`.

Add `"dry_run": true` instead and nothing is kept at all. The answer says where things would end up: `result.layouts` holds a `layout.get` answer (with `overlaps`) for each bloom or sprig the steps name.

```
app    → {"id": "9", "dry_run": true, "steps": [
            {"do": "item.place", "bloom": "Main", "item": "Chat", "shape": "vertical", "x": 40, "y": 1200}]}
server → {"id": "9", "ok": true, "result": {"steps": [{"ok": true, …}], "applied": false, "dry_run": true,
            "layouts": [{"bloom": "Main", "shapes": {"vertical": {"canvas": {…}, "items": […], "overlaps": […]}}}]}}
```

Only changes to the garden can be taken as one, so they can all be taken back: `item.add`, `item.place`, `item.order`, `item.show`, `item.hide`, `item.toggle`, `item.lock`, `item.remove`, `item.duplicate`, `source.new`, `source.set`, `source.rename`, `source.rotate`, `source.remove`, `filter.add`, `filter.set`, `filter.remove`, `filter.move`, `sound.mute`, `sound.volume`, `sound.balance`, plus `items.list` and `layout.get`. Anything else, or a `wait`, is refused with `bad_request` and nothing is done.

`edit.undo` and `edit.redo` are SprigCast's own undo and redo (the last 50 changes to the garden, whoever made them). They answer `{"undone": true}` or `{"redone": true}`, false when there was nothing to undo or redo.

## Events

Events arrive as `{"event": "<name>", …}`. Apps get the groups they asked for:

| Group | Events |
| --- | --- |
| `bloom` | `bloom.shown` (bloom, bloomId, shape), `blooms.changed` |
| `item` | `item.changed` (bloom or sprig, shape, item, itemId, visible; inside a sprig also `blooms`: the blooms whose own sprig it is), `items.changed` (bloom or sprig, shape, items: [{item, itemId}], top first) when something is added to or taken out of a bloom or sprig, `item.moved` (bloom or sprig, shape, item, itemId, x, y, scale_x, scale_y, rotation, align, crop, bounds) when something is moved, sized, cropped or turned, by hand or by an app |
| `sprig` | `sprig.state` (sprig, sprigId, state) |
| `sound` | `sound.changed` (id, name, muted, volumeDb, balance) |
| `filter` | `filter.changed` (source, id, name, kind, on, settings, added), `filter.removed`, `effect.ended` (source, sourceId, effect: hide.pixelate, hide.blackout, roll.spin or freeze.start, reason: ended or replaced) |
| `source` | `source.changed` (source, sourceId, settings), `sources.changed` (sources: [{id, name, kind}], added, removed, renamed: [{from, to}]) |
| `output` | `stream.changed`, `record.changed`, `clips.changed`, `camera.changed` (on), `record.paused` (paused), `clip.saved` (files), `record.saved` (files), `place.changed` (place, name, service, shape, state, was, reconnects, dropped) |
| `transition` | `transition.changed` (kind, ms) |
| `media` | `media.changed` (media, id, file, loop, state: playing, paused, stopped or ended, position, duration) |
| `garden` | `garden.changed` (garden), `gardens.changed` (gardens) |
| `path` | `path.changed` (path), `paths.changed` (paths) |
| `custom` | `custom` (data), sent by another app with `app.broadcast` |
| `plugin` | `plugins.changed` (plugins, added, removed: plugin ids) when a plugin is added or removed, and events sent by added plugins (`<plugin>.<what>`, see below) |
| `alert` | Your Twitch channel's events, while a plugin that reacts to them is added and Twitch is connected: `alert.follow`, `alert.sub`, `alert.resub`, `alert.gift`, `alert.cheer`, `alert.raid`, `alert.redeem`, `alert.online`, `alert.offline` (kind, platform, user, userId, amount: bits, raid viewers, subs given, months or points, text, reward, rewardId, tier: 1, 2, 3 or prime, test, id). `events.test` {kind} sends a made-up one to try your alerts (nothing is said in chat). Follows, subs and bits need Twitch connected again once after updating |
| `chat` | Chat lines from Twitch, YouTube and Kick as the Chat panel reads them, only when asked for by name: `chat.received` (platform, id, user, userId, text, color, badges, action, notice, kind, amountText, time), `chat.deleted` (platform, id), `chat.cleared` (platform, userId: a whole user's lines, or all of them when empty), `chat.status` (places: each chat connected, connecting, failed or off), `chat.pinned` (platform, id, until), `chat.unpinned` (platform, id). `chat.received` also has `parts` (the words in order: `{text}` or an emote picture `{emote, url, w, h}`), `badgeInfo` (`{id, title, url}` per badge) `first` (their first line in the channel) and `room` (YouTube: the live video it was written in; a channel live twice, horizontal and vertical, has a chat for each and both are read). `chat.recent` answers the last 50. Chat is read for apps only while one asks for it |
| `meters` | `meters` (levels per sound: peakDb, rmsDb), about 15 a second, only when asked for by name |

**Phone chat.** SprigCast serves a small page at `http://<this PC>:<port>/phone`, on the API's own port, to this
PC and the home network only (never a public address). It reads chat and sends it with `chat.send`, over the API
like any other app, with its own paired key: Tools → Phone & Guests → Phone Chat shows a QR code of the page with a pairing code
after `#pair=`. It needs "Let phones and other computers on my network connect" and "Ask for a password" on in Settings → Connections (the window offers to
turn them on).

Every app also gets `app.closing` just before SprigCast closes (or turns its API off), whatever groups it asked
for. The connection closes next. Look again in a second or two: it's often a restart.

## Examples

```json
{"do": "bloom.show", "bloom": "Just Chatting"}
{"do": "bloom.show", "bloom": "Shorts", "shape": "vertical"}
{"do": "item.toggle", "bloom": "Gaming", "item": "Webcam"}
{"do": "sprig.state", "sprig": "Cam frame", "state": "Alert showing"}
{"do": "sound.mute", "sound": "Mic"}
{"do": "sound.volume", "sound": "Music", "change": -6}
{"do": "filter.set", "source": "Facecam", "filter": "Mist", "on": true}
{"do": "filter.set", "source": "Facecam", "filter": "Tone", "settings": {"saturation": 0.4}}
{"do": "source.set", "source": "Goal text", "settings": {"text": "Sub goal: 42 / 50"}}
{"do": "clip.save"}
{"do": "media.restart", "media": "Intro video"}
{"do": "media.play", "media": "Hype music"}
{"do": "screenshot.take", "shape": "vertical", "width": 540, "save": false, "data": true}
{"do": "stream.toggle"}
```

## Every action

### app

| Action | What it does | Fields |
| --- | --- | --- |
| `app.actions` | Every action with what it does and its fields (fields starting with ? are optional). | none |
| `app.broadcast` | Send your own event to every connected app. | `data`: any object |
| `app.checkUpdates` | Look for a newer SprigCast now, as Check for updates does. Answers `available`, `version` (the newer one, else null) and `current`. When one is out SprigCast shows its update pop-up too (while live or recording it waits until both are off). Send it on its own, not as a step. | none |
| `app.info` | Version, API version, the shapes that are on, each canvas's size, event groups and features. | none |
| `app.protocol` | The whole API described for programs: every action with typed fields, every event, error code and reason, as in docs/api/protocol.json (also served at /api/protocol.json). | |
| `app.optimize` | Open Optimize for this PC, as its button does. Answers at once: `opened`, or `note` saying why not (live, recording, clips on, or a pop-up open). The `optimize.finished` event (group output) says `applied`, `changes` and `restart` when it closes. | none |
| `app.stats` | Frames per second, render time and memory; `costsBy`: what each source costs the drawing, in ms a second ("Not in the garden": a source the engine still draws that no leaf uses); `engineLate` (frames late since start), `renderMsMax`, `previewCapFps`, `engineSources` next to `gardenSources` (the sources in use). | none |
| `plugins.list` | The plugins that are added (enabled) and the store's others (not enabled), each with the actions it brings. | none |
| `plugins.simulate` | Show a made-up event on a plugin leaf, as right-click > Preview does. Nothing is sent to a platform or chat and no count changes. `not_allowed` reason `not_on_screen` when no bloom on screen shows the leaf (nobody would see or hear it); `busy` when the leaf has it but can't show it right now (another Preview is still showing, or what it needs isn't on the bloom); `bad_request` when it has no such one. | `source`, `simulation` ("twitch:follow") |
| `plugins.simulations` | The made-up Twitch, YouTube and Kick events a plugin leaf's right-click > Preview offers. | `source` |

### bloom

| Action | What it does | Fields |
| --- | --- | --- |
| `bloom.current` | The bloom on air in each shape. | none |
| `bloom.new` | Make an empty bloom (with its own sprig, where what you add goes). | `name`: name, `shape` (optional): both (default: every canvas), horizontal or vertical |
| `bloom.quickLayout` | Lay a bloom (or sprig) out in one click, as Build's Quick Layout: its camera and its game, screen or page put in a common place made for each canvas's shape. Everything else stays where it is; `edit.undo` puts it back. Answers `moved` (leaves moved per canvas; 0: nothing to lay out). | `layout`: camCorner, gameCam or justChatting, `bloom` (optional), `sprig` (optional), `shape` (optional): both (default), horizontal or vertical |
| `bloom.startFromCanvas` | Every leaf in one shape takes its place from the other canvas, scaled to fit: a draft to adjust (Build's Start From Other Canvas). Answers how many were `placed`. | `shape`: horizontal or vertical, the shape to change, `bloom` (optional), `sprig` (optional) |
| `bloom.remove` | Remove a bloom (in every shape). Its sources stay while other blooms use them. | `bloom`: name or id |
| `bloom.rename` | Give a bloom a new name, as renaming it in Build: its twins on the other canvases that carried its name follow ("Main (Vertical)" becomes "Stream (Vertical)"), and so does its own sprig. A name already taken gets a number. Answers `bloom`, `bloomId`, `twins` (`{bloom, bloomId}`) and its own `sprig` (null when it has none of its own). | `bloom`: name or id, `name`: new name |
| `bloom.show` | Put a bloom on air. | `bloom`: name or id, `shape` (optional): both (default), horizontal or vertical |
| `blooms.list` | Every bloom, its shapes and which shapes it's on air in. | none |

### camera

| Action | What it does | Fields |
| --- | --- | --- |
| `camera.set` | Turn SprigCast Camera (the virtual camera) on or off (no on: toggle). It must be set up once in Settings first. | `on`: optional, true or false |
| `camera.toggle` | Turn SprigCast Camera on if it's off, off if it's on. | |
| `camera.status` | Whether SprigCast Camera is on. | none |

### clip

| Action | What it does | Fields |
| --- | --- | --- |
| `clip.save` | Save the last seconds as a clip (gets clips ready first if they're off). Answers with the file names at once; the clip.saved event says when they are written. clip is true when a clip is being saved; when it is false, note says why and when one can be. | none |
| `clips.set` | Keep clips ready (on) or stop (off), and set how long a clip is and which sound tracks it keeps (Settings → Recording → Clips). Clips that are ready start again with the new length or tracks. Answers what `clips.status` does, with `on` as asked: the window turns clips on or off a moment later, and `clips.changed` follows. | `on` (optional: true or false), `seconds` (optional: 5 to 600), `tracks` (optional: any of 0, the Clips mix, and tracks 1-5, e.g. `[1, 3]`); at least one |
| `clips.status` | Whether clips are ready, how long a clip is (`seconds`), which shapes and sound `tracks` it keeps (0 the Clips mix, 1-5 the tracks), `trackNames` for 0-5 as Settings names them, and the last clip's files. | none |

### audio split

Tools → Sound → App Split: four channels (Music, SFX, TTS, Voice), each holding the apps and devices you put in it. Every answer is what `audioSplit.get` says.

| Action | What it does | Fields |
| --- | --- | --- |
| `audioSplit.get` | Whether App Split is `on`, and each channel's `name`, `on`, `mode` (`stream`, `me` or `both`), `mixed` (its sounds differ), `streamDb`, `headphoneDb`, `apps`, `devices` (`{device, soundId}`) and `soundIds`. | none |
| `audioSplit.set` | Turn App Split on or off as a whole (no on: toggle). Off: its sounds go silent and desktop sound has their apps again; on: each comes back as it was. | `on` (optional): true or false |
| `audioSplit.toggle` | Turn App Split off if it's on, on if it's off. | none |
| `audioSplit.setChannel` | Change one channel: `on`, who hears it (`mode`), its stream volume (its sounds move together, each keeping its own level) and its headphone volume. Send only what changes; at least one. | `channel`: Music, SFX, TTS or Voice, `on` (optional): true or false, `mode` (optional): stream, me or both, `streamDb` (optional): -60 to 26, `headphoneDb` (optional): -60 to 0, on top of the stream volume |
| `audioSplit.addApp` | Put an app in a channel (out of any other): its sound plays there and only there. | `channel`: Music, SFX, TTS or Voice, `app`: the app's name, e.g. Spotify.exe |
| `audioSplit.removeApp` | Take an app out of every channel: desktop sound has it again. `not_found` when it isn't in one. | `app`: the app's name |

### leaf record

A leaf (camera, capture card, screen, window, game or phone) records a file of its own next to the recording, with the sounds sent to it, for editing. Every answer is what `leafRecord.list` says.

| Action | What it does | Fields |
| --- | --- | --- |
| `leafRecord.list` | The `leaves` with a file of their own (`{leafId, leaf, sounds: [{soundId, sound}]}`), how many can at once here (`most`: 3 with a graphics card's encoder, 1 on the CPU), and whether it's `recording` now. | none |
| `leafRecord.set` | Turn a leaf's own file on or off (no on: toggle). `not_allowed` with reason `kind` for other leaves or `full` past `most`; `busy` with reason `recording` while recording. | `leaf`: name or id, `on` (optional): true or false |
| `leafRecord.sendSound` | Put a sound in a recorded leaf's file, or take it out (no on: toggle). With none sent, a leaf's file has its own sound (a capture card's). `not_allowed` reason `not_recorded` when the leaf has no file; `busy` while recording. | `sound`: name or id, `leaf`: name or id, `on` (optional): true or false |

### edit

| Action | What it does | Fields |
| --- | --- | --- |
| `edit.redo` | Redo the change that was last undone. Answers `{"redone": true}`, false when there was nothing to redo. | none |
| `edit.undo` | Undo the last change to the garden (as Ctrl+Z in SprigCast). Answers `{"undone": true}`, false when there was nothing to undo. | none |

### filter

| Action | What it does | Fields |
| --- | --- | --- |
| `filter.add` | Add a filter to a source or a placed sprig. | `kind`: kind from filters.kinds, `name` (optional): its name, `settings` (optional): {key: value}, `on` (optional): true (default) or false, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filter.move` | Move a filter to a new place in the list (0 = top). | `filter`: name, id or kind, `index`: new position, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filter.remove` | Remove a filter from a source or a placed sprig. | `filter`: name, id or kind, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filter.set` | Turn a filter on or off and/or change some of its settings (others stay). | `filter`: filter name, id or kind, `on` (optional): true or false, `settings` (optional): {key: value}, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filter.toggle` | Turn a filter on if off, off if on. | `filter`: name, id or kind, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filters.kinds` | Filter kinds you can add, with their settings and limits. | none |
| `filters.list` | A source's or a placed sprig's filters, top to bottom. | `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |
| `filters.share` | A placed sprig: the same filters on both canvases (the usual), or its own on each. | `on`: true or false, `source` (optional): name or id, `sprig` (optional): a sprig instead: its filters where it's placed, `in` (optional): with sprig: only where it's placed in this bloom or sprig (both canvases), `shape` (optional): with sprig: both (default), horizontal or vertical: only its placements on that canvas |

**Filter names.** A filter is found by its id, its name, its kind, or its kind's name today or before the one-word names (2026-11-21), so `"Chroma Key"` and `"Greenscreen"` both find a `chroma_key` filter. Kinds never change: Spin `barrel_roll`, Curtain `blackout`, Mist `blur`, Greenscreen `chroma_key`, Tone `color_correction`, Colorcut `color_key`, Mood `lut`, Lightcut `luma_key`, Mosaic `pixelate`, Drift `scroll`, Frame `shape`, Crisp `sharpen`, Outline `stroke`; Freeze, Glow and Shadow kept their names.

A sprig placed in a bloom has a placement on each canvas, and each placement has filters of its own. They're kept the same: change one (in the Filters window or with any request here) and the other canvas follows. `filters.share` with `on: false`, or unticking **Same on both canvases** in its Filters window, lets each canvas keep its own. Name the sprig with `sprig` to change its filters wherever it's placed, or add `in` for one bloom: `{"do": "filter.set", "sprig": "Elgato", "in": "Gameplay", "filter": "barrel_roll", "on": true}`. A placement that doesn't have the filter is passed over. `filters.list` says `same_on_both_canvases` for a placed sprig. A source's filters were always one list on every canvas.

### garden

| Action | What it does | Fields |
| --- | --- | --- |
| `garden.new` | Make a garden and switch to it: empty, or a copy of one. | `name`: name for it, `copy` (optional): garden to copy |
| `garden.switch` | Switch to another garden. | `garden`: name |
| `gardens.list` | Every garden (a whole set of blooms) A-Z, and the one in use. | none |

### hotkey

| Action | What it does | Fields |
| --- | --- | --- |
| `hotkey.list` | Hotkey actions and what they do. | none |
| `hotkey.run` | Do what a hotkey does (hotkey.list shows them). Answers `{"hotkey", "note"}`: note says why when it couldn't, e.g. "Not in this bloom: Facecam", else null. | `hotkey`: hotkey action id |

### item

| Action | What it does | Fields |
| --- | --- | --- |
| `item.add` | Put a source in a bloom (in its own sprig, as Build's + does: not a group or a plugin's sprig) or a sprig, on top (a plugin starts readable, in a free corner). Answers the item's id. | `source`: name or id, `bloom` (optional): bloom to add to, `sprig` (optional): sprig to add to, `shape` (optional): both (default), horizontal or vertical, `visible` (optional): true (default) or false |
| `item.duplicate` | Copy something: a new source with the same settings and filters, placed the same way, on top. Not for sprigs. Answers `item`, `name`, `shapes`. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical, `name` (optional): the copy's name |
| `item.hide` | Hide something inside a bloom or sprig. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `item.lock` | Lock something in place in Build, or unlock it (no `locked`: toggle). | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical, `locked` (optional): true or false |
| `item.toggleLock` | Lock it if unlocked, unlock it if locked. | `item`, `bloom`, `sprig`, `shape` (as `item.lock`) |
| `item.transition` | How something inside a bloom or sprig shows or hides: `none` (it pops), `fade`, `slide` or `swipe`, from a side, over some ms. Played whenever its eye, a hotkey, a Seed, an app or a sprig's state shows or hides it. Only the fields you give change; answers both. | `item`: name or id, `bloom`/`sprig`/`shape` (optional) as item.lock, `onShow` (optional): {kind, direction (left, right, up, down), ms}, `onHide` (optional): the same |
| `item.order` | Bring something forward or send it back. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical, `to`: top, bottom, up (one step) or down (one step) |
| `item.swap` | Show another source in a leaf's place, keeping its place, size, turn and its own effects (Build's Swap With). Both sources stay in the garden; a locked leaf is left alone. Answers `source` and how many were `swapped`. | `item`: name or id, `source`: the source to show, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `item.place` | Move, size or turn something inside a bloom or sprig (only the fields you give change). | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical, `x` (optional): left edge, canvas pixels, `y` (optional): top edge, `scale` (optional): size, 1 = as big as the source, `scale_x` (optional): width only, 1 = as wide as the source, `scale_y` (optional): height only, 1 = as tall as the source, `rotation` (optional): degrees clockwise, `dx` (optional): pixels to move right (negative: left), `dy` (optional): pixels to move down (negative: up), `crop` (optional): `{left, top, right, bottom}` in source pixels (the sides you give change), `bounds` (optional): off, fit, fill or stretch, `bounds_width`, `bounds_height` (optional): the box in canvas pixels, `bounds_align` (optional): where the picture sits in its box, `align` (optional): the point it turns around, top_left to bottom_right (the picture stays where it is) |
| `item.remove` | Take something out of a bloom or sprig. Its source stays. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `item.show` | Show something inside a bloom or sprig. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `item.status` | Whether something inside a bloom or sprig is shown. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `item.toggle` | Show it if hidden, hide it if shown. | `item`: name or id, `bloom` (optional): bloom it's in, `sprig` (optional): sprig it's in, `shape` (optional): both (default), horizontal or vertical |
| `items.list` | What's inside a bloom or sprig, per shape. | `bloom` (optional): name or id, `sprig` (optional): name or id |

Blooms hold sprigs, so `{"bloom": "Chatting", "item": "Cam"}` also finds the Cam inside Chatting's own sprig.

### layout

| Action | What it does | Fields |
| --- | --- | --- |
| `layout.get` | Where everything in a bloom or sprig sits, per shape, top of the stack first. | `bloom` or `sprig`: name or id, `shape` (optional): both (default), horizontal or vertical, `flat` (optional): true for only the things themselves (no sprigs), `overlaps` (optional): true to also list overlapping pairs |

`layout.get` reads the garden; it draws nothing and changes nothing, so it works for blooms that aren't on air. It answers `{"bloom" or "sprig": name, "id", "shapes": {"horizontal": {"canvas": {"width", "height"}, "items": [...]}}}`. Each item has:

- `id`, `name`, `kind` (`sprig` for a nested sprig, else the source's kind), `sprig`, `visible`, `locked`, and `shown` (visible, and so is every sprig it's inside).
- Its place as saved: `x`, `y` (top-left of its box before turning), `scale_x`, `scale_y`, `rotation` (degrees clockwise, around the `align` point), `align`, `crop` (`left`, `top`, `right`, `bottom` in source pixels) and `bounds` (`mode`: off, fit, fill or stretch; `width`, `height`; `align`).
- `source_size`: the source's own `width` and `height` in pixels. A sprig is as big as its canvas. `null` when SprigCast doesn't know yet (a source that hasn't drawn); then `size`, `corners` and `box` are `null` too.
- `size`: its box before turning. `corners`: the box's four corners on the canvas (top-left, top-right, bottom-left, bottom-right). `box`: the upright rectangle around those corners (`x`, `y`, `width`, `height`), in the canvas pixels of the bloom or sprig you asked for.
- A sprig has `items`: what's inside it. Their `x`, `y` and scales are in the sprig's own pixels, and their `corners` and `box` are where they end up on the canvas you asked for. `in` lists the sprigs an item is inside.

With `overlaps`, each shape also has `overlaps`: `[{"a", "a_name", "a_in", "b", "b_name", "b_in", "box"}]` for each pair of shown things whose boxes share more than a pixel. Boxes are upright rectangles, so two turned things may be listed when only their corners' rectangles touch.

### media

| Action | What it does | Fields |
| --- | --- | --- |
| `media.list` | Every video and sound file, with what it's doing (playing, paused, stopped, ended). | none |
| `media.loop` | Loop it or not (no on: toggle). | `media`: name or id, `on` (optional): true or false |
| `media.toggleLoop` | Loop it if it doesn't, stop looping if it does. | `media`: name or id |
| `media.next` | A playlist's next file (a single file: nothing). | `media`: name or id |
| `media.pause` | Pause where it is. | `media`: name or id |
| `media.play` | Play (from the start if it ended or was stopped). | `media`: name or id |
| `media.previous` | A playlist's file before, or this one from the start when it's a few seconds in. | `media`: name or id |
| `media.restart` | Play from the start. | `media`: name or id |
| `media.set` | Change how a sound file plays, as its settings window in Sound does: only the fields sent change. Answers as `media.status`; a video is `bad_request`, and so is `crossfade` or `loopList` on a file with no playlist. | `media`: name or id, `plays` (optional): `bloom` (while a bloom it's in is on air), `hand` (Play or its key) or `open` (from when SprigCast opens), `backOnAir` (optional): `restart` or `resume`, `fadeIn` / `fadeOut` (optional): seconds, 0 to 10, `crossfade` (optional): a playlist's crossfade, 0 to 12 seconds (0 off), `loopList` (optional): true or false |
| `media.seek` | Jump to a time. | `media`: name or id, `seconds` (optional): time from the start, `change` (optional): seconds to move (negative: back) |
| `media.shuffle` | Play a playlist in a mixed order or as listed (no on: toggle). | `media`: name or id, `on` (optional): true or false |
| `media.status` | What a video or sound file is doing, where it is and how long it is. A playlist adds `playlist`, `shuffle`, `loopList`, `crossfade` (seconds) and, once loaded, `track` and `tracks`; a sound file adds `plays`, `backOnAir`, `fadeIn` and `fadeOut`. | `media`: name or id |
| `media.stop` | Stop and show nothing (play starts from the beginning). | `media`: name or id |
| `media.toggle` | Pause if playing, else play. | `media`: name or id |

### place

| Action | What it does | Fields |
| --- | --- | --- |
| `place.set` | Switch a place on or off for the next Go live, and/or its test mode (Twitch: the stream reaches Twitch but viewers never see it). | `place`: id from places.list, `on` (optional): true or false, `bandwidth_test` (optional): true or false (only places whose service has a test mode), `bitrateKbps` (optional): 500 to 50000: its bitrate for the next Go live, `audio` (optional): stream (everything) or vod (VOD-safe: less the sounds kept out of VODs), `enhanced` (optional, Twitch): Enhanced Broadcasting on or off (`not_allowed` reason `platform` where this computer doesn't have it), `enhancedMaxKbps` (optional, Twitch): 0 to 100000, the most bandwidth for all qualities together (0: Twitch decides), `enhancedMaxTracks` (optional, Twitch): 0 to 5, the most qualities (0: Twitch decides) |
| `place.start` | While live: start sending to one more place (switched on for next time too). | `place`: id from places.list |
| `place.stop` | While live: stop sending to one place (the others keep going; the last one ends the stream). | `place`: id from places.list |
| `places.list` | Where the stream goes, each one's `service`, `name` (Twitch, YouTube, Facebook...), `shape`, `on`, `bitrateKbps`, and `ready` with `problem` saying why it can't go live yet ("Needs a stream key", "Needs a server URL", a canvas that's off), else null. `bandwidth_test` where the service has a test mode. Twitch places add `enhanced`, `enhancedMaxKbps` and `enhancedMaxTracks` (0: Twitch decides). A place added without its key stays off until it has one. | none |

### path

| Action | What it does | Fields |
| --- | --- | --- |
| `path.new` | Make a path and switch to it: empty, or a copy of one. | `name`: name for it, `copy` (optional): path to copy |
| `path.switch` | Switch to another path (not while live or recording). | `path`: name |
| `paths.list` | Every path (where and how you go out: places, encoder, recording) A-Z, and the one in use. | none |

### record

| Action | What it does | Fields |
| --- | --- | --- |
| `stream.marker` | Mark this moment: a Twitch stream marker while live on Twitch, and a chapter in the recording while recording. Answers `ok` and `where` (`recording`, `twitch`). | `label` (optional): the mark's name (default: Chapter 1, 2...) |
| `record.chapter` | Add a chapter mark to the recording at this moment (editors and players list them). | `name` (optional): the chapter's name (default: Chapter 1, 2...) |
| `record.pause` | Pause the recording. The file stays open; record.resume carries on in it. | none |
| `record.resume` | Carry on recording in the same file after record.pause. | none |
| `record.start` | Start recording. If the drive is nearly full, nothing starts: doctor_warnings says so. | `force` (optional): true: record anyway |
| `record.status` | Recording or not, for how long, the file, and whether it's paused. | none |
| `record.stop` | Stop recording. Answers `file` and `files` (one per canvas) as they are being written; the `record.saved` event names them once they're closed and finished. With Save as MP4 on, the .mkv files become .mp4 files then, so open the files `record.saved` names. | none |
| `record.toggle` | Start or stop recording (starting answers like record.start). | `force` (optional): true: record anyway |
| `record.toggle_pause` | Pause, or carry on after a pause. | none |

### screenshot

| Action | What it does | Fields |
| --- | --- | --- |
| `screenshot.take` | A picture of what's on air in each shape, or of one source or bloom. | `shape` (optional): both (default), horizontal or vertical, `source` (optional): just this source (a camera...), name or id, `bloom` (optional): just this bloom, name or id, `width` (optional): shrink to this width in pixels (keeps the shape), `save` (optional): true (default): save PNGs in the recordings folder, under Screenshots, `data` (optional): true: send the picture back as base64 PNG (for bots and pages; large) |


`screenshot.take` with `bloom` pictures that bloom on the `shape` you name, whether it's on air or not. A bloom on air is pictured as its canvas. A bloom off air is drawn on its own canvas without being put on air: its sources wake for the moment it takes (up to about 4 seconds for cameras and web pages), then rest again, and its shot has `"on_air": false`. That isn't done while live or recording (`not_allowed`), so the stream never pays for it. With `shape` both (the default) you get a picture for each shape the bloom is in; a shape left out is named in `skipped` (`shape`, `why`): the bloom has no layout for that canvas (its vertical look is a bloom of its own: ask for that one by name), or it's on air on one canvas only. A canvas's or bloom's picture is on black with nothing see-through, as viewers get it; a single source's picture keeps its see-through parts. With no `shape`, a bloom named by one canvas's own id (or a name only that one has, such as the vertical bloom's) is pictured on that canvas. Every canvas or bloom picture says which bloom it shows: `bloom` (its name) and `bloomId` (that canvas's own bloom id), both null when nothing is on air there.

### sound

| Action | What it does | Fields |
| --- | --- | --- |
| `sound.balance` | Left/right: -1 left, 0 middle, 1 right. | `sound`: name or id, `balance`: -1 to 1 |
| `sound.micFirst` | Lower everything else while your mic talks (ducking). Answers `on`; `sounds.list` says `ducking` and the `sound.ducking` event says when it changes. | `on`: true or false |
| `sound.monitor` | Who hears a sound: `off` (the stream only), `on` (the stream and your headphones) or `only` (your headphones, never the stream): Monitor Off / On / Only in SprigCast. `sounds.list` and `sound.changed` say each sound's `monitor`. Desktop audio can only be off. | `sound`: name or id, `mode`: off, on or only |
| `sound.musicMode` | Music Mode for one sound (music, instruments): it stays stereo, skips the filters made for speech, never lowers other sounds (ducking), and recordings carry it at 320 kbps. `sounds.list` says each sound's `musicMode`. | `sound`: name or id, `on`: true or false |
| `sound.type` | Put a sound in one of your Sound types, as the Sound card's Type does (App Split's channels and Live's main types follow it). `Browser`, the type's old name, still works and means Web Pages. `not_found` when there's no such type. | `sound`: name or id, `type`: a type's name from `sounds.list` `soundTypes` |
| `sound.mute` | Mute or unmute a sound (no muted: toggle). | `sound`: name or id, `muted` (optional): true or false |
| `sound.toggle` | Mute it if it's on, unmute it if it's muted. | `sound`: name or id |
| `sound.vodSafe` | Put a sound in or out of the VOD-safe mix (no on: toggle). Places set to VOD-safe sound (place.set audio vod) hear it only while it's on: mute the show's music on YouTube while Twitch keeps it. | `sound`: name or id, `on` (optional): true or false |
| `sound.volume` | Set a sound's volume in dB, or change it by some dB. | `sound`: name or id, `db` (optional): new volume, -100 to 26, `change` (optional): dB to add (negative to lower) |
| `sounds.list` | Every sound in the mixer with its volume, mute, monitor, VOD-safe, Music Mode and Sound `type`, whether ducking is on, and `soundTypes`: your Sound types in order (`{name, color}`; Browser is called Web Pages since 2026-12-15). | none |

### source

| Action | What it does | Fields |
| --- | --- | --- |
| `source.get` | A source's settings. | `source`: name or id |
| `source.new` | Make a source (a browser page, text, image...). Put it in a bloom with item.add. A web page from a known service (Streamlabs, StreamElements, Sound Alerts, TikFinity...) gets its usual size and sound unless you send them, as the web page card does, and the answer's `recognized` says which (`{page, service}`, or null). A media leaf takes `file` as its `path`. Settings the kind doesn't have are kept but named in `unknown` (a misspelling, most likely). | `name`: name, `kind`: browser, text, image, color, media..., `settings` (optional): {key: value}, e.g. url, width, height |
| `source.rename` | Give a source a new name. | `source`: name or id, `name`: new name |
| `source.refresh` | Load a web page source again, now. `not_allowed` while the page isn't open (off screen): it loads fresh when it's shown. | `source`: name or id |
| `source.standBy` | Show the joke "Please Stand By" card in place of a camera, capture card or phone leaf, or take it down (`on`, default: switch it). The stream goes on; the camera stays open, so it comes back at once. `source.changed` says when it changes (`settings.stand_by`). Hotkey `stand-by:<source id>` does the same. | `source`, `on?` |
| `source.remove` | Remove a source, taking it out of every bloom and sprig it's in. Answers `removed`, `places`. | `source`: name or id |
| `source.rotate` | Turn a source to an angle wherever it's shown (0: upright again). | `source`: name or id, `degrees`: clockwise, -3600 to 3600 |
| `source.set` | Change some of a source's settings: text, a browser page's url, an image file, a color... Answers `unknown` naming settings the kind doesn't have, as `source.new` does. | `source`: name or id, `settings`: {key: value} |
| `sources.list` | Every source (cameras, text, browser pages, images, sounds...). | none |

A Color source's settings: `color`, `width`, `height` and `fill` (solid, straight, round). A straight or round fill fades from `color` to `end_color`, through `middle_color` when it isn't empty; `angle` (0 to 360) turns a straight one. A garden's old Gradient plugin sources are Colors now: their `shape` is `fill` and their `start_color` is `color`.

A Text source's settings (`source.get` shows them all, `source.set` changes the ones you give): `text`, `font`, `size`, `color`, `bold`, `italic`, `letter_case` (as_typed, lower, upper), `align` (left, center, right), `wrap_width`, `line_spacing`, `outline_color`, `outline_width`, `gradient`, `gradient_color`, `gradient_direction` (across, down), `shadow`, `shadow_color`, `shadow_distance`, `shadow_blur`, `box`, `box_color`, `box_padding`, `box_corners`. To show a text file and follow it as it changes: `file` (its path), `read_file` (true) and `file_lines` (all, first, last). Colors are `#rrggbbaa`.

### sprig

| Action | What it does | Fields |
| --- | --- | --- |
| `sprig.remove` | Remove a sprig in every shape, and take it out of every bloom. Sources only it used go too, except sounds (mics, desktop and app sounds), which always stay. | `sprig`: name or id |
| `sprig.link` | Make a vertical sprig the vertical layout of a horizontal one: it takes the horizontal sprig's things and settings, keeps where and how big each thing is, and is called "<name> (Vertical)". Only sprigs or groups holding the same kinds of things, in the same order, can be linked. | `sprig`, `horizontal` |
| `sprig.unlink` | A linked vertical sprig becomes its own again, with its own copy of each thing (same settings, same place). | `sprig` |
| `sprig.join` | Make one sprig of two (Garden Check's Make One): every bloom that showed `sprig` shows `into` there instead, each where it was; `into`'s settings win and `sprig` goes. | `sprig`, `into` |
| `sprig.rename` | Give a sprig a new name, in every shape and every bloom it's in. A name already taken gets a number. Answers `sprig` and `sprigId`. | `sprig`: name or id, `name`: new name |
| `sprig.addToBlooms` | Put a sprig in several blooms at once (Build's Add to Blooms), on every canvas each bloom has. A bloom that already shows it, or is inside it, is skipped. Answers `added` and `skipped` (bloom names). | `sprig`: name or id, `blooms`: a list of bloom names or ids |
| `sprig.copyForBloom` | Give one bloom (and its twins) its own copy of a sprig, so changing it there leaves the other blooms that use it alone (Build's edit-once line). Answers the copy's `sprig` and `sprigId`. `not_allowed` with reason `not_in_bloom` when the bloom doesn't show it. | `sprig`: name or id, `bloom`: the bloom that gets the copy |
| `sprig.state` | Switch a sprig to one of its Live states (null: as built). | `sprig`: name or id, `state`: state name or null |
| `sprigs.list` | Every sprig, its Live states and the state showing. | none |

### group

A group is a sprig that holds several things (Build's Group and Ungroup). `group.addToBlooms`, `group.copyForBloom`, `group.remove`, `group.rename`, `group.state` and `groups.list` are the sprig actions above under their group names: give `group` (or `groupId`) where they take `sprig` (`sprigId`). App feature: `groups`.

| Action | What it does | Fields |
| --- | --- | --- |
| `group.make` | Put some things of a bloom (or of a sprig) in a new group, placed where they were, so nothing moves on screen. Answers `group` and `groupId`. `not_found` when they aren't all in one place; `not_allowed` with reason `locked` for a locked thing. | `items`: two or more names or ids, `name`: the group's name, `bloom` or `sprig`: where they are, `shape`: optional |
| `group.ungroup` | Take a group apart where it's placed: its things go straight into the bloom (or sprig) and its twins, where the group was, looking the same. Other blooms that use the group keep it; a group nothing uses any more goes. Answers `ungrouped` and `items` (their names). `not_allowed` with reason `cant_ungroup` while the group is turned, mirrored, cropped, in a box, or has its own filters, effects, transitions or Live states (the message says which); `locked` while it's locked. | `group`: name or id, `bloom` or `sprig`: where it is, `shape`: optional |

### stream

| Action | What it does | Fields |
| --- | --- | --- |
| `stream.start` | Go live to every place that's switched on; the answer lists them (places). If the Stream doctor would warn first, nothing starts: doctor_warnings lists them. places: the ids you expect to go live; if the places switched on differ, nothing starts (places_differ lists them). | `force` (optional): true: go live past the doctor's warnings; `places` (optional): list of place ids from places.list: go live only if exactly these are switched on |
| `stream.status` | Live or not, for how long, dropped frames, and each place on its own. | none |
| `stream.stop` | End the stream. | none |
| `stream.toggle` | Go live, or end the stream (going live answers like stream.start). | `force` (optional): true: go live past the doctor's warnings |

### transition

| Action | What it does | Fields |
| --- | --- | --- |
| `transition.get` | The usual transition, its length and (Move) how it moves. | none |
| `transition.set` | Change the usual transition, its length and (Move) how it moves. | `kind` (optional): cut, fade, move, slide, swipe, wipe, leaf, bloom, stinger, `ms` (optional): length in milliseconds, 50 to 20000, `easing` (optional): Move only: smooth, ease_out, ease_in, linear, spring, `unmatched` (optional): Move only, what only one bloom shows: fade, scale, slide |

### youtube

| Action | What it does | Fields |
| --- | --- | --- |
| `youtube.viewers` | While live on YouTube: how many watch, in all and on each YouTube stream (read from YouTube at most once a minute; never waits). Not live there or not signed in: live false. | none |

The answer while live: `{"live": true, "viewers": 4, "broadcasts": [{"canvas": "horizontal", "viewers": 3}, {"canvas": "vertical", "viewers": 1}], "updatedAt": "2026-11-26T23:20:00Z"}`. `viewers` is null until the first read is in (a few seconds after going live or the first ask). A vertical stream that joins the horizontal one through YouTube's Dual stream is counted once, with it. Nobody asking: nothing is read from YouTube.

### viewers

| Action | What it does | Fields |
| --- | --- | --- |
| `viewers.counts` | While live: how many watch on each platform (YouTube, Twitch, Kick), read at most once a minute; never waits. A platform not live: live false; viewers null: no number yet. | none |

### phone

| Action | What it does | Fields |
| --- | --- | --- |
| `phone.log` | Save the companion app's log lines on this PC, so reports and opt-in log sharing carry them with the PC's logs. One rolling file per paired device (`phone-<name>.log`, about 1 MB plus one older copy) in SprigCast's logs folder; lines are cleaned again with the PC's privacy rules. Answers `saved`. | `lines` (up to 500, each up to 2000 characters), `all` (optional: a whole Send Logs Now batch) |
| `phone.streamKeys` | The companion app asks for the stream keys saved in SprigCast, to go live from the phone. Only a paired device can ask (`not_allowed`, reason `not_paired`, otherwise). The first call shows **Send Your Stream Keys?** on the PC and answers `waiting`; ask again every 2 seconds. After Send it answers `places`: `{place, service, name, shape, server, key}` for each Twitch, YouTube, Kick and TikTok place with a saved key (a sign-in-only place has none; TikTok goes with its own server URL, and without one it stays). Don't Send, or no answer in 60 seconds, answers `declined`. Keys are never written to the logs. | none |
| `phone.cameras` | The garden's Phone Camera and Phone Screen leaves: `cameras` [{source, sourceId, name, kind (`camera` or `screen`), url, live, state, paired, code, fingerprint, battery, onAir, bloom}], plus `pcId`, `usb` and `streamCaps`. `battery` is what the app last said ({pct, charging}) or null. `bloom` is the bloom it shows in: the one on air, else the first holding it (left out when none). `url` is the phone's page (https on the home network, empty without one). | |
| `phone.thumb` | A small picture of a Phone leaf as SprigCast shows it now, for the companion app's leaf cards: `jpeg` (base64), `width`, `height`. Ask while the card is on screen, at most every 10 s. | `code` (the leaf's pairing code), `maxSide` (optional, 32-480, default 160) |
| `phone.addLeaf` | Add a Phone Camera or Phone Screen leaf to the bloom on air, as **+ Add** does, for a companion app whose garden has none yet. While live or recording it's added hidden, so viewers don't see it before you do. Answers `sourceId` (for `phone.cameraKey`), `name`, `code`, `bloom` and `visible`. | `kind` (optional: `camera`, the default, or `screen`), `bloom` (optional) |
| `phone.cameraKey` | A new phone key for one Phone Camera leaf, as typing its pairing code gives, so an app already paired with SprigCast (the companion app) sends its phone's camera without pairing again. Answers `url` and `key` (send as `X-Key`). The leaf's Forget phones still cuts it off. | `source` (name or id of a Phone Camera leaf) |
| `phone.away` | Camera From Anywhere for one Phone Camera leaf: when the phone is away from home it sends its camera through the guest link (no TURN relay, so a network that blocks direct calls can't connect). Answered only on this PC and the home network. `on` true answers `secret` (32 bytes, base64url, no padding; the same one while the switch stays on) and `room`; both sides make the room's names from the secret: room = first 16 letters of b64u(HMAC-SHA256(secret, "room")), host key = b64u(HMAC(secret, "host")), pass = b64u(HMAC(secret, "pass")). SprigCast keeps the room and one watch socket while it's on; the phone joins as the guest with its pass, and the same leaf shows the call until it ends or the phone is home. `on` false forgets the secret and ends the room. phone.cameras gives `away` {on, room, state}; event `phone.away` says when the state changes (off, connecting, watching, in use, no internet, taken over, pair again). | `code` (the leaf's pairing code), `on` (true or false) |
| `phone.update` | The companion app says how its phone is doing, when it changes (at most every 30 s). The Phone Camera window shows "Battery 54%, charging"; phone.cameras carries it; under 15% is noted once in the log. `paused` true (the app's Privacy Pause) shows the leaf's Stand By card until `paused` false; send it with each update. | `code` (the leaf's pairing code), `battery` ({pct 0-100, charging true or false}), `paused?` |

### chat

| Action | What it does | Fields |
| --- | --- | --- |
| `chat.recent` | The last chat lines (up to 50, oldest first) as `lines`, and `reading`: how each chat's reading is going. Lines are kept only while an app asks for chat (`events: ["chat"]`). | `count` (optional: 1 to 50, the default 50) |
| `chat.send` | Say something in chat. It goes out on a helper thread; `sent` lists where it's going. | `text`, `platform` (optional: `twitch`, `youtube`, `kick` or `all`, the default), `as` (optional: `me`, the default, or `bot` for the Chat bot account where one is signed in), `room` (optional, YouTube: one live stream's chat, a `chat.received` line's `room`; without it the line goes to each live stream) |
| `chat.status` | How reading each chat is going: `places` has `{platform, state, why}` for Twitch, YouTube and Kick, state `connected`, `connecting`, `failed` (why says what) or `off` (why `no channel named (Chat panel, Names)` when chat is read but that place has no channel). The `chat.status` event says when it changes. | none |
| `chat.checkNow` | You went live from somewhere else (a phone): chats still waiting for a stream to start look again now. Ask again 15 to 45 s later too. Answers `checking`: the chats being read. | none |
| `chat.delete` | Delete one chat line, as the Chat panel does (Twitch, YouTube). Answers `done`, or `not_allowed` with a `reason`: `platform` (the place doesn't allow it), `owner` (the channel's owner or an announcement), `not_reading` (that chat isn't read now), `sign_in_again`. | `platform`, `id` (from `chat.received`; the last 200 lines are kept) |
| `chat.timeout` | Time a chatter out (Twitch, YouTube, Kick). Same answers as `chat.delete`. | `platform`, `userId`, `seconds` (1 to 1209600) |
| `chat.ban` | Ban a chatter (Twitch, YouTube, Kick). Same answers as `chat.delete`, plus `banId` on YouTube (for `chat.unban`). | `platform`, `userId` |
| `chat.unban` | Undo a `chat.ban` (the phone's Undo). Answers `undone`. YouTube needs the `banId` `chat.ban` gave. | `platform`, `userId`, `banId` |
| `automod.get` | Auto Mod (Tools → Chat → Chat Bot → Auto Mod): `settings` (the keys below), `done` (since SprigCast opened: `matched`, `acted`, `failed`, `held_back`, and `rules` with matches by rule), `rules` and `actions`. Settings: `on` (watch Twitch, YouTube and Kick chat; a matched line stays off your stream), `act` (also act on the platform as your account), `places`, `level` (`light`, `balanced`, `strict` or `custom`: setting one of the first three sets every rule and its numbers, and changing any of them by hand makes it `custom`), `action` (`observe`, `warn`, `delete`, `timeout`, `ban`: what a match gets while `ladder` is off), `timeout_s`, `warning`, `rules` (`bot`, `sales`, `word`, `site`, `first_link`, `links`, `caps`, `letters`, `emotes`, `symbols`, `language`, `long`, `repeat`: each on or off), `bot_ban` (spam-bot phrases ban at once), `bot_phrases`, `words`, `sites`, `max_links`, `caps_percent`, `caps_min_letters`, `max_repeat_letters`, `max_emotes`, `symbols_percent`, `symbols_min`, `languages` (the alphabets chat may use: `latin`, `cyrillic`, `greek`, `arabic`, `hebrew`, `cjk`, `hangul`, `thai`, `devanagari`), `language_percent`, `language_min`, `max_length`, `repeat_count`, `repeat_window_s`, `trust_subs`, `ladder` (a chatter's matches climb `ladder_steps`, each `{action, seconds}`: a warning, 1 minute, 10 minutes, then a ban as it comes; `ladder_reset_s` without a match starts them over), `rule_actions` (a filter's own action, `{rule: {action, seconds}}`: always that, no step up the ladder; action `default` takes it out), `rule_warnings` (`{rule: text}`), `permit_s`, `mod_commands` (moderators' `!permit`, `!nuke`, `!warn`, `!lock`), `log_monthly`, `per_minute`, `cooldown_s`. The owner, mods, VIPs, events and known chat bots are never acted on. | none |
| `automod.set` | Change some of Auto Mod's `settings` (the others stay; `rules` merge one by one). Answers them all, tidied to their limits; an unknown key is `bad_request`. | `settings` (an object of the keys above) |
| `automod.test` | Which rules a line would break, nothing done to anyone: `rules` (keys) and `words` (as the tab shows them). | `text` |
| `automod.bans` | Auto Mod's ban log (the tab's Recent Bans, kept across restarts), newest first: `id`, `when` (seconds since 1970), `platform`, `user`, `rule`, `text`, `places`, `undone`. | none |
| `automod.unban` | Undo one of those bans everywhere it was made, as Recent Bans' Undo. A connected app gets `undone` once every place answered (`failed` if one didn't); a web link or step gets `queued`. | `ban`: its id from `automod.bans` |
| `moderation.needs` | What waits on you as a Twitch moderator in your own chat, oldest first: `held` (lines Twitch's AutoMod held: `id`, `userId`, `user`, `text`, `why`, `at`), `unban` (unban requests: `id`, `userId`, `user`, `text`, `at`), `suspicious` (accounts Twitch marked: `userId`, `user`, `status` `active_monitoring` or `restricted`, `why` (`ban evader`, `shared ban`, `added by a mod`), `evader` (`possible`, `likely` or empty), `sharedBans`, `lines` (their last three), `at`), and `warned` (how many still have to accept a warning). `at` is seconds since 1970. The `moderation.needs` event (group `chat`) says when it changed: `kind` and `count`. A Twitch sign-in from before this asks to connect Twitch again once. | none |
| `moderation.held` | Allow or deny a line AutoMod held. Twitch keeps one about five minutes. A connected app gets `done`; a web link or step gets `queued`. | `held`: its id from `moderation.needs`; `allow`: true shows it, false keeps it out |
| `moderation.unban` | Approve (unbans them) or deny an unban request. | `request`: its id from `moderation.needs`; `approve`; `note` (optional, what they see, 500 at most) |
| `moderation.suspicious` | Mark a chatter monitored (their lines are flagged for mods) or restricted (only mods see their lines), or clear the mark. | `userId`; `status`: `monitored`, `restricted` or `none` |
| `moderation.warn` | A real Twitch warning in your chat: they can't chat again until they accept it. | `userId`; `reason` (what they see, 500 at most) |
| `moderation.channels` | The Twitch channels your account moderates (not your own), by name: `channels` (`id`, `login`, `name`). | none |
| `poll.start` | One poll everywhere you're live: Twitch's and YouTube's own polls, and on Kick and TikTok chatters type the choice's number (or `!vote 2`), one vote each; Ignore List accounts don't count. Votes add up into one result. A place where it can't run is in `failed` with why (YouTube takes 4 choices at most); it fails only when it can run nowhere. Answers as `poll.status`'s `poll`. | `title` (60 at most), `choices` (2 to 5, 25 characters each), `seconds` (15 to 1800, default 120), `places` (optional: `twitch`, `youtube`, `kick`, `tiktok`), `pointsPerVote` (optional: Twitch channel points per extra vote) |
| `poll.end` | End the running poll everywhere and count it (YouTube's count comes when it closes). It also ends by itself when its time runs out. | none |
| `poll.status` | The running or last poll: `poll` (`title`, `choices`, `seconds`, `places`, `started`, `ends`, `open`, `totals`, `byPlace`, `failed`, `winners`: the choices' numbers from 0) and the Twitch prediction: `prediction` (`id`, `title`, `outcomes` with `id`, `title`, `users`, `points`, `window`, `started`, `state` `open`, `locked`, `resolved` or `canceled`, `winner`). | none |
| `prediction.start` | A Twitch prediction (channel points; Twitch keeps them). | `title` (45 at most), `outcomes` (2 to 10, 25 characters each), `seconds` (30 to 1800) |
| `prediction.settle` | `lock` stops guesses, `resolve` pays out the `outcome` that won, `cancel` gives the points back. | `settle`: `lock`, `resolve` or `cancel`; `outcome` (resolve: its id or title) |
| `twitch.pin` | Pin a line in your Twitch chat for 30 to 1800 seconds, or until the stream ends. It replaces a line already pinned. YouTube and Kick have no pin; `chat.pin` pins a line on your stream. | `id` (the line's id from `chat.recent`), `seconds` (optional) |
| `twitch.unpin` | Unpin it. | `id` |
| `chat.announce` | A Twitch announcement in your chat. YouTube and Kick have none. | `text` (500 at most), `color` (optional: `primary`, `blue`, `green`, `orange`, `purple`) |
| `blockedWords.sync` | Make Auto Mod's Blocked Words and Twitch's own blocked terms hold the same words; nothing is removed from either. Answers `toTwitch`, `fromTwitch` and `failed` (counts). | none |
| `shop.get` | The Points Shop: `on`, `sayInChat`, `items` (each `id`, `name`, `cost`, `about`, `ok` (`ask`: waits for your OK; `now`: happens at once), `also` (what it does at once, as a chat command's Also Does: `{kind, target, back_s}`), `stock` (-1: no limit), `each` (per viewer per stream, 0: no limit), `cooldown_s`, `level` (chat level it needs), `places`, `on`) and `waiting` (bought items waiting for your OK: `n`, `name`, `what`, `cost`, `note`, `at`). Viewers buy with `!buy` in any chat (`!shop` lists it), the Twitch extension or the phone; points come from the Chat Bot. With no items, the typed Viewer Requests list is the shop. | none |
| `shop.set` | Change the shop; answers as `shop.get`. | `on`, `sayInChat`, `shopItems` (every item, replacing the list; each as `shop.get` gives it), all optional |
| `shop.answer` | Yes or no to a waiting one (a no gives the points back). | `waitingId` (its `n`), `yes` |
| `chatbot.list` | The Chat Bot for the phone's Bot tab: `commands` (`name` with `!`, `about` (the reply, short), `level` `everyone`, `subs` or `mods` (VIP-only shows as `subs`), `alsoDoes` (what else it does, in words), `on`, `places` (where it's said: `twitch`, `youtube`, `kick`, `tiktok`), `group`, `asks`: `user` when the reply names someone, `words` when it uses what's typed after it), `timers` (`id`, `name`, `everyMin`, `on`, `places`; commands and timers also carry `refused` `{place: why}` when a place turned their last line down), `timersPaused`, `youtubeLines` (today's bot lines on YouTube, whose chat costs quota: `day`, `sent`, `games`, `limit`, `gameLimit`, `quotaGone`), `automod` (`on`) and `games` (`on`: the points games). On YouTube a reply goes to the live stream's chat its line came from; timed messages go to each live stream, each counted. The `chatbot.changed` event (group `chat`) says when it changed: `timersPaused`, `automod`, `games`, or neither when commands were added, removed or renamed. | none |
| `chatbot.run` | Run a command as you: Mod level, no cooldown, on each place it's on (its Also Does once). Answers `sent`, and `why` when it couldn't. | `command` (with or without `!`), `args` (optional: the words after it) |
| `chatbot.timers` | Pause or resume every timed message. Answers `paused` and sends `chatbot.changed`. | `paused` |
| `chatbot.games` | Turn the Chat Bot's points games (`!roulette`, `!slots`, `!coinflip`, `!duel`, `!pot`, `!bigwins`) on or off for the phone or the Stream Deck, or leave `on` out to read them. A duel or pot already open still pays out. Answers `on` and `pointsOn` (the games need Points on too), and sends `chatbot.changed` with `games` when it changed. | `on` (optional) |
| `chatbot.unfollows` | Unfollows (Twitch only, private): who stopped following your Twitch channel and when, from a look at your whole follower list every 30 minutes while tracking is on (off at first). Answers `on`, `login`, `checked`, `followers`, `problem` and `unfollows` (`{id, name, left, back}` newest first). | `track` (optional): true / false; `checkNow` (optional): true to look again now; `forget` (optional): a viewer id, or `all` |
| `sprouts.list` | Your Sprouts (when this happens, do these things): `sprouts` (`{id, name, on}`), `running` and `waiting` (`{id, sprout, name, user, platform, step, skipped, trying}`, the next in line first). The `sprouts.changed` event says when to read it again. | none |
| `sprouts.run` | Start a Sprout, or put it in the line. Answers as `sprouts.list` without `sprouts`. | `sprout`: name or id; `values` (optional): what its `{value:name}` fill-ins say this time, like `{"color": "red"}` |
| `sprouts.signal` | Send a signal: every Sprout that waits for it starts, or goes on. Answers `started`, how many it started. | `name`: the signal's name; `words` (optional): what it says, the Sprouts' `{message}` |
| `sprouts.values` | The values your Sprouts keep. Answers `values`: `name`, `kind` (text, whole, decimal, yesno or list), `start`, `each`, `lasts`, `now`, `viewers`. | none |
| `sprouts.setValue` | Set one. Answers `now`. A value each viewer has their own of can't be set here. | `name`; `words`: what it is now |
| `sprouts.stop` | Stop a Sprout, or all of them; what it changed goes back at once. Answers `stopped`, how many were running. | `sprout` (optional): name or id; `waiting` (optional): true for the ones in line too (their points go back) |
| `chatbot.stats` | Command Stats for this stream (or the last one, until you go live again): `commands` (`{name: {used, top}}`), `timers` (`{id: times sent}`), `never` (turned-on commands nobody used) and `last` (the stream before's). | none |
| `chatbot.try` | Test Chat: what the Chat Bot would answer if someone typed this line. Sends nothing, starts no cooldown, counts nothing. Answers `reply`, `does` (what Also Does would do) and `why` there's no reply. A reply with a Sap in it reads the site, at most 3 seconds. | `text`: the chat line, `platform` (optional): twitch (default), youtube or kick, `who` (optional): everyone (default), subscribers, vips or moderators, `user` (optional): the name it's from |
| `chatbot.quotes` | The quote book behind !quote and !addquote: a page of `quotes` (`{id, text, addedBy, platform, game, at}`, newest first; `id` is the quote's number and never shifts after a delete), `total` matching and `all` in the book. `add` saves a new quote; `number` with `text` or `game` changes it; `number` with `delete` true deletes it. `changed` is the quote added or changed. | `search` (optional): words, or #n; `offset`, `limit` (optional, 50, up to 200); `add` (optional); `number` (optional); `text` (optional); `game` (optional); `delete` (optional): true |
| `chatbot.raffle` | The raffle viewers join with !join: how many are in (`entries`), and with `draw` true a `winner` (`{user, platform}`, null when nobody joined), which empties it as !raffle does. Nothing is said in chat. | `draw` (optional): true to pick a winner |
| `points.get` | One viewer's Chat Bot Points: `points` (to spend), `month` and `earned` (all time), and `rank` on this month's board (0: none). `not_found` when they have none yet. | `platform`: twitch, youtube, kick or tiktok, `user`: their name |
| `points.top` | The points board, as !top: `top` (`{user, platform, score, points}`), highest first. | `period` (optional): month (default), all or points, `count` (optional): 1 to 50 (10) |
| `points.give` | Give a viewer points, or take some with a negative amount, as a moderator's !givepoints. Answers their new `points`. | `platform`, `user`, `amount`: -1000000 to 1000000, not 0 |
| `points.games` | Turn the points games (!roulette, !slots, !coinflip, !duel, !pot) on or off; no `on` toggles. With `game`, only that one. Answers `on` and each game's own on (`games`). | `game` (optional): roulette, slots, coinflip, duel or pot, `on` (optional): true or false |
| `points.bigWins` | The games' board, as !bigwins: `wins` (`{user, platform, best}`) and the longest `streak` (`{user, best}`, or null). | `count` (optional): 1 to 10 (10) |
| `giveaway.get` | The Chat Bot's ticket giveaway (!giveaway, !ticket): `giveaway` (`{open, cost, most, tickets, people}`), or null when none runs. Every giveaway and bet call needs Chat Bot Points on (`not_allowed` reason `points_off`); none says anything in chat. | |
| `giveaway.open` | Open a giveaway, as !giveaway open (a closed one opens again, keeping its tickets). Answers `giveaway`. | `cost` (optional): points a ticket, 0 to 1000000 (0: free), `most` (optional): tickets one viewer can hold, 1 to 1000 (both default to the Chat Bot's) |
| `giveaway.close` | No new tickets, as !giveaway close; drawing still works. | |
| `giveaway.draw` | Pick a winner, as !giveaway draw: each ticket is one chance (times Sub and VIP luck), and the winner's tickets leave, so drawing again picks someone else. Answers `winner` (`{user, platform, tickets}`, or null with no tickets) and `giveaway`. | |
| `giveaway.end` | End it, as !giveaway end (points spent stay spent), or with `refund` as !giveaway cancel (every ticket paid back). Answers `people` still in and `refunded`. | `refund` (optional): true or false (false) |
| `bet.get` | The Chat Bot's bet (!bet): `bet` (`{title, locked, choices: [{name, points, people}]}`), or null when none runs. | |
| `bet.open` | Open a bet, as !bet open: viewers type !bet 1 100 to put 100 points on the first choice. `busy` while another runs. Answers `bet`. | `title`: the question, `choices`: 2 to 5 names |
| `bet.lock` | No new bets, as !bet lock; it still waits to be settled. | |
| `bet.settle` | Say which choice won, as !bet win: the pool is split by what each winner put in (nobody on it: every bet given back). Answers `choice` (its name), `pool`, `winners`, `top` (`{user, points}` or null) and `returned`. | `choice`: 1 for the first |
| `bet.cancel` | Cancel the bet, as !bet cancel: every bet given back. Answers `returned` (how many). | |
| `look.flash` | Brighten something to white for a moment, then fade back. One at a time over everything: one asked for too soon waits (`startsIn`). | `source` or `sprig`, `in`, `seconds`, `soft` (all optional) |
| `look.shake` | Shake something for a moment. | `source` or `sprig`, `in`, `seconds`, `strength` (all optional) |
| `look.blur` | Blur something for a while. | `source` or `sprig`, `in`, `seconds`, `size` (all optional) |
| `look.tint` | Color something for a while. | `source` or `sprig`, `in`, `seconds`, `color`, `strength` (all optional) |
| `look.stop` | Take these looks off early. | `source` or `sprig`, `in`, `look` (all optional) |
| `voice.list` | The voices `voice.set` knows. | |
| `voice.set` | Change the streamer's voice for a while. One at a time: one asked for while another plays waits its turn (`startsIn`). | `voice`, `seconds`, `source` (optional) |
| `voice.stop` | Back to the normal voice now, and none waiting. | `source` (optional) |
| `chatbot.saps` | The Chat Bot's Saps (live data from a website, set up in Chat Bot → Sap): `name`, `site`, `style`, `cacheS`, `hasKey`, `preset`. Keys and links are never sent. | none |
| `chatbot.sap` | One Sap field's value as chat would show it (`{sap: "apex", field: "rp.gained"}`). Answers the last value read at once, never waiting on the site, and reads it again in the background when it's old; empty until read once. | `sap`: the Sap's name, `field` (optional): a field, e.g. `rp` or `rp.high` |
| `chat.modes.get` | Chat modes where an app may set them (Twitch only for now): `places` → `twitch` → `slow` (seconds, 0 off), `followersOnly` (minutes, -1 off), `subsOnly`, `emoteOnly`, `shield`. A place or key that's missing can't be set there. Answers once Twitch does (a connected app only; others get `places` empty). | none |
| `chat.modes.set` | Change some chat modes (the others stay). Answers the modes as `chat.modes.get` and sends `chat.modes.changed`; a web link or step gets `queued`. | `place` (optional, `twitch`), `slow` (seconds 3 to 120, 0 off), `followersOnly` (minutes, -1 off), `subsOnly`, `emoteOnly`, `shield` (all optional) |
| `chat.clear` | Clear the whole chat where an app may (Twitch). Answers `cleared`. | `place` (optional, `twitch`) |
| `automod.addDefaults` | Put back SprigCast's own entries missing from one list (the tab's Add Missing Defaults); answers `added`. | `list`: `bot_phrases`, `bot_sales`, `words` or `sites` |
| `chat.pin` | Pin a chat line on stream with the Pinned message plugin (`plugin_missing` without it). Answers and sends `chat.pinned` with `until`. | `platform`, `id`, `seconds` (optional: 1 to 3600; without it the line stays until `chat.unpin`) |
| `chat.unpin` | Take the pinned line down; sends `chat.unpinned`. | none |
| `details.get` | Your stream's details on a platform, as the Stream Details card shows them, read with SprigCast's sign-in (Settings → Stream; `not_allowed` reason `not_signed_in` without one): `title`, `category` (`{id, name}` or null), `tags`, `canCategory`, `canTags`, `limits` (`{title, tags, tagLength, tagLetters}`), and for YouTube `description`, `privacy`, `videoCategoryId`, `videoCategories`, `waiting` (a stream set up and not live yet), `youtubeLive` (YouTube shows it live now), and `youtubePrivacy`: the privacy the waiting stream really has on YouTube (`privacy` is your choice for it; Save sets it), or null with nothing waiting. Check it before going live to be sure a stream is private. Answers once the platform does (a connected app only). | `platform` (`twitch`, `youtube` or `kick`) |
| `details.set` | Change them, as the card's Save does: only the fields sent change. Answers the details as saved. Kick has no tags; YouTube has no category search (it uses `videoCategoryId`). | `platform`, `title` (optional, not empty), `categoryId` (optional: Twitch, Kick; `""` for none), `tags` (optional: Twitch up to 10 of 25 letters, YouTube 500 letters in all), `description`, `privacy` (`public`, `unlisted`, `private`), `latency` (optional, YouTube: `normal`, `low`, `ultraLow`; before the stream starts), `videoCategoryId` (optional, YouTube) |
| `details.categories` | Twitch or Kick categories matching what was typed (2 letters or more): `categories` `[{id, name}]`, at most 12. | `platform` (`twitch` or `kick`), `query` |

### reward

Channel point rewards on Twitch (and Kick). Only rewards SprigCast made (in Tools → Chat → Rewards) can be paused; another
app's answers `not_allowed` with reason `not_mine`. A connected app's message waits for Twitch or Kick; a web link
or a step uses the rewards SprigCast read last.

| Action | What it does | Fields |
| --- | --- | --- |
| `rewards.list` | Every reward: `reward`, `rewardId`, `platform`, `cost`, `on`, `paused`, `mine` and its settings. | `platform` (optional: `twitch`, the default, or `kick`) |
| `reward.pause` | Pause one: viewers see it but can't redeem it. | `reward` (name or id; `rewardId`: only an id), `platform` (optional) |
| `reward.resume` | Let viewers redeem it again. | `reward`, `platform` (optional) |
| `reward.toggle` | Pause it if it's open, open it if it's paused. | `reward`, `platform` (optional) |

The answer: `{"platforms": {"youtube": {"live": true, "viewers": 4, "broadcasts": [...]}, "twitch": {"live": true, "viewers": 5}, "kick": {"live": false}}, "updatedAt": "2026-11-26T23:20:00Z"}`. A platform is live when SprigCast is sending to one of its places. `viewers` is null until the first read is in, or while the platform doesn't show the stream as live yet. `"signedIn": false` means SprigCast has no Twitch or Kick sign-in to read it with (Settings → Stream). YouTube's entry is youtube.viewers's answer. Each platform is read only while it's live and someone keeps asking, at most once a minute, with the sign-in SprigCast already has.

## Web page sources

A web page source's settings (`source.new`, `source.set`): `url`, `width`, `height`, `zoom` (0.25 to 5, 1 for none), `css`, the style switches `see_through`, `hide_scrollbars` and `outline_text` (true or false), `keep_running`, `reload_on_air`, and its Sound as one pick, `sound`: `sprigcast` (its own strip in Sound), `speakers` (your speakers only) or `off` (kept as `mute` and `audio_to_mixer`).

Pages shown by a Web page source get `window.sprigcast` (the same object as `window.obsstudio`, so overlays made for OBS keep working). Fields: `app` ("SprigCast"), `version`, `visible` (shown in a bloom on air), `bloom` (the bloom on air in the shape the page is shown in), `blooms` ({shape: bloom}), `shape`, `streaming`, `recording`. Events on `window`: `sprigcastVisibleChanged` and `sprigcastStateChanged` (detail: the fields above), and OBS's `obsSourceVisibleChanged`, `obsSourceActiveChanged`, `obsSceneChanged`, `obsStreamingStarted` / `obsStreamingStopped`, `obsRecordingStarted` / `obsRecordingStopped`. `getCurrentScene` answers the bloom on air. The state is looked at about once a second.

## Store plugins

Plugins added from **Tools → Plugins → Plugin store** bring their own actions. They're in `app.actions` only while the plugin is added; without it they answer `plugin_missing`, naming the plugin to add. `plugins.list` shows every store plugin with `enabled` true or false. Timed effects (`hide.blackout`, `hide.pixelate`, `roll.spin`, `freeze.start`, `seconds` up to 600) end by themselves, and a new call on the same thing restarts the time.

Curtain, Mosaic and Spin take `in` (a bloom's or sprig's name or id): then only the item in there changes, and the same source elsewhere stays as it is. `{"source": "Facecam", "in": "Gameplay"}` is the camera in Gameplay; `{"sprig": "Cam frame", "in": "Gameplay"}` is that sprig placed in Gameplay. Without `in`, it's the source everywhere it shows. Switching a Spin filter on (`filter.set` with `on: true`, `filter.toggle`, or its tick in Filters) rolls once with the filter's own time and turns; `roll.spin` rolls every time it's called and switches the filter off again when it lands.

| Action | Plugin | What it does | Fields |
| --- | --- | --- | --- |
| `hide.pixelate` | Mosaic | Pixelate a source for a while. | `source` or `sprig`, `in` (optional), `seconds` (optional; 0 = until shown again), `size` (optional block size) |
| `hide.blackout` | Curtain | Black a source out for a while. | `source` or `sprig`, `in` (optional), `seconds` (optional) |
| `hide.toggle` | Curtain and Mosaic | Hide it until toggled back, or show it. | `source` or `sprig`, `in` (optional), `how` (optional): pixelate or blackout |
| `hide.show` | Curtain and Mosaic | Show it again now. | `source` or `sprig`, `in` (optional) |
| `roll.spin` | Spin | Spin a sprig (everywhere it's shown) or one thing, then it lands where it was. | `sprig` or `source`, `in`, `added` (true: only where it has that filter already), `seconds`, `turns`, `direction` (all optional) |
| `freeze.start` | Freeze | Hold a sprig (everywhere it's shown) or one thing still on the frame showing now, then it's live again. Called again while frozen, it keeps the picture and restarts the time. | `sprig` or `source`, `in` (optional: a bloom or sprig, to freeze only the one in there), `added` (optional; true: only where it has that filter already), `seconds` (optional; 0 = until `freeze.stop`) |
| `freeze.stop` | Freeze | Let it move again now. | `sprig` or `source`, `in` (optional) |
| `freeze.toggle` | Freeze | Freeze until toggled back, or let it go. | `sprig` or `source`, `in` (optional) |
| `deaths.add` | Death count | One more death (or `amount` more). The gravestone pops up with the new count. | `amount` (optional, default 1), `source` (optional) |
| `deaths.remove` | Death count | One less death (or `amount` less), never below 0. | `amount` (optional, default 1), `source` (optional) |
| `deaths.set` | Death count | Set the count to a number. | `count`, `source` (optional) |
| `deaths.reset` | Death count | Back to 0. | `source` (optional) |
| `deaths.show` | Death count | Pop the gravestone up with the count as it is. | `source` (optional) |
| `deaths.get` | Death count | The count, without showing it. | `source` (optional) |
| `pngtuber.expression` | PNGtuber | Show one of the model's expressions (case doesn't matter). | `expression`, `seconds` (optional; then back to the one before), `source` (optional) |
| `pngtuber.next` | PNGtuber | The next expression (default first, then A-Z). | `seconds` (optional), `source` (optional) |
| `pngtuber.reset` | PNGtuber | Back to the default expression. | `source` (optional) |
| `pngtuber.expressions` | PNGtuber | The model's expressions and the one showing. | `source` (optional) |
| `timer.start` | Stream timer | Start a stopwatch or countdown, or carry on after a pause. `minutes` starts a fresh countdown of that length. | `minutes` (optional), `source` (optional) |
| `timer.pause` | Stream timer | Pause it. | `source` (optional) |
| `timer.toggle` | Stream timer | Start, or pause if it's going (one button for both). | `source` (optional) |
| `timer.reset` | Stream timer | Back to the start, stopped. | `source` (optional) |
| `timer.add` | Stream timer | More time on a countdown (or a stopwatch); negative takes some off. | `seconds`, `source` (optional) |
| `timer.get` | Stream timer | Where it is, without changing it. | `source` (optional) |
| `countdown.start` | Countdown | Start the countdown, or carry on after a pause. `minutes` starts a fresh one of that length. | `minutes` (optional), `source` (optional; default the ones on air) |
| `countdown.pause` | Countdown | Pause it. | `source` (optional; default the ones on air) |
| `countdown.toggle` | Countdown | Start, or pause if it's going (one button for both). | `source` (optional; default the ones on air) |
| `countdown.reset` | Countdown | Back to the start, stopped. | `source` (optional; default the ones on air) |
| `countdown.add` | Countdown | More time; negative takes some off. | `seconds`, `source` (optional; default the ones on air) |
| `countdown.get` | Countdown | Where it is, without changing it. | `source` (optional; default the ones on air) |
| `nowplaying.get` | Now playing | The song on the Now playing card. | |
| `replay.play` | Instant replay | Play the last seconds back on stream. | `source` (optional; default every Instant replay), `seconds` (1-120, default its Seconds), `speed` (0.25-1; 0.5 is slow motion) |
| `replay.stop` | Instant replay | End a replay that's playing (it wipes out). | `source` (optional) |
| `visualizer.set` | Audio visualizer | Change the look: style, colors, sensitivity. | `style` (bars, wave, circle or line), `color`, `peak_color` (#rrggbb), `sensitivity` (0.05 to 10), `source` (optional; default every visualizer), all optional |
| `livecount.set` | Live count | Add a platform SprigCast doesn't read itself (Facebook...). Send it at least every 3 minutes; `viewers` below 0 takes it off. | `platform`, `viewers` |
| `livecount.get` | Live count | The total, each platform's number, and whether you're live. | |
| `hydrate.show` | Hydration | Show the "Time for a sip" card now (and count a sip). | |
| `hydrate.snooze` | Hydration | Put the next reminder off. | `minutes` (optional, default 10) |
| `hydrate.get` | Hydration | `{"sips", "showing", "nextInSeconds"}`. | |
| `break.start` | Break & End Guard | A break now: your Break bloom goes on air, then what was on before comes back. | `minutes` (optional; default its Break minutes) |
| `break.end` | Break & End Guard | End the break now and put back what was on air. | |
| `break.later` | Break & End Guard | Put the next break off. | `minutes` (optional, default 30) |
| `break.pause` | Break & End Guard | Pause it (breaks and the stream limit hold still), or resume it. | `on` (optional; no `on`: toggle) |
| `end.later` | Break & End Guard | Move the stream limit later. | `minutes` (optional, default 60) |
| `end.in` | Break & End Guard | The stream limit this many minutes from now, sooner or later (0.5 is 30 seconds); `not_allowed` while no limit runs. | `minutes` (optional, default 15) |
| `break.get` | Break & End Guard | `{"onBreak", "breakLeft", "nextBreakIn", "endIn", "ending"}` (seconds or null; `ending`: the step of the end running now, `ad`, `wait`, `raid` or `offline`, else null). | |
| `end.stop` | Break & End Guard | Stop the ending (ad, raid, offline): stay live. | |
| `adbreak.get` | Ad break countdown | `{"nextAdIn", "adLeft", "duration"}` (seconds or null). | |
| `adbreak.snooze` | Ad break countdown | Push Twitch's next ad break back 5 minutes, while you have snoozes left. | |
| `clips.next` | Random Clip Player | Skip to the next clip. | |
| `clips.get` | Random Clip Player | `{"title", "by", "problem"}` of the clip playing. | |
| `wordcount.get` | Chat word counter | `{"count", "word"}`. | |
| `wordcount.add` | Chat word counter | More (or fewer, negative). | `amount` (optional, default 1) |
| `wordcount.reset` | Chat word counter | Back to 0. | |
| `wheel.get` | Lucky Leaf Wheel | `{"state", "mode", "round", "rounds", "scores"}`, and while a puzzle is up `category`, `board` (4 rows of 15: a space where there is no tile, `_` for a hidden letter), `called` and `wedge`. `state`: `stopped`, `joining`, `spinning`, `calling`, `turning`, `tossup`, `between`, `over` or `paused`. | |
| `wheel.start` | Lucky Leaf Wheel | Start a new game (a paused one carries on). | |
| `wheel.end` | Lucky Leaf Wheel | End the game now; Leaves are paid for the scores so far. | |
| `wheel.spin` | Lucky Leaf Wheel | Spin the wheel, when it waits for a spin. | |
| `wheel.call` | Lucky Leaf Wheel | Play chat's letter now, without waiting for the clock. | |
| `wheel.skip` | Lucky Leaf Wheel | Show this puzzle's answer and go to the next one. | |
| `wheel.pause` / `wheel.resume` | Lucky Leaf Wheel | Pause the game (the clock stops), and carry on. | |
| `wordbloom.get` | Word Bloom | `{"state", "level", "letters", "found", "words", "goal", "earned", "secondsLeft", "month", "best"}` (the level's parts only while one plays). `state`: `playing`, `between`, `waiting`, `stopped`, `paused`, `over` (a level wasn't passed: game over) or `ended` (ended by hand: waits for `wordbloom.start`). | |
| `wordbloom.start` | Word Bloom | Start a game (a new one from level 1 after one ended; a paused one carries on). | |
| `wordbloom.end` | Word Bloom | End the game now (its finds count); nothing starts until `wordbloom.start`. | |
| `wordbloom.next` | Word Bloom | End this level now (its finds count) and start the next. | |
| `wordbloom.restart` | Word Bloom | This level again with new letters. | |
| `wordbloom.startOver` | Word Bloom | Start over at level 1. | |
| `wordbloom.shuffle` | Word Bloom | Shuffle the petals. | |
| `wordbloom.pause` | Word Bloom | Pause the game (the card waits). | |
| `wordbloom.resume` | Word Bloom | Carry on after a pause. | |
| `wordbloom.practice` | Word Bloom | A practice round while not live (nothing is saved or said in chat). | |
| `pondcast.get` | Pond Cast | `{"paused", "waiting", "spot", "season", "time", "weather", "frenzy", "casting", "caught", "lost", "fight", "tournament", "month"}`. `weather`: `clear`, `rain`, `fog`, `storm` or `snow`; `frenzy`: true during a feeding frenzy. `season`: `winter`, `spring`, `summer` or `fall`; `time`: `day` or `night`. `fight` (null when none): `{"reels", "need", "helpers", "secondsLeft"}`. `lost`: `snapped` or `away` after a lost fish. `tournament` (null when none): `{"secondsLeft", "score", "top"}`. | |
| `pondcast.book` | Pond Cast | `{"viewer", "what"}` (both optional). A viewer's Fishing Book (`fish`: each with `cm`, `kg`, `stars`, `n`, `at`, `spot`, `helped`) and the boards `longest`, `heaviest` and `helpers`; `what` keeps the boards to one type or one fish. | |
| `pondcast.skip` | Pond Cast | End the cast on the pond now. | |
| `pondcast.clear` | Pond Cast | Empty the line of waiting casts. | |
| `pondcast.pause` | Pond Cast | Pause the pond. | |
| `pondcast.resume` | Pond Cast | Carry on after a pause. | |
| `pondcast.move` | Pond Cast | Move to the next fishing spot. | |
| `pondcast.tournament` | Pond Cast | Start a tournament, or end the one on now. | |
| `tiervote.get` | Tier Vote | `{"state", "mode", "topic", "tiers", "month", "skipped", "picks", "ideas"}`, and `item`, `votes`, `pick`, `secondsLeft`, `clockPaused` while chat votes. `mode` is `chat` or `mine`; with `mine`, `state` is `ranking` while you sort and `tray` lists what has no tier yet. `ideas` is `{"topic", "open", "in", "waiting": [{"item", "by"}]}`. | |
| `tiervote.start` | Tier Vote | The next list now, or the one named. | `list`? (its topic, or its number) |
| `tiervote.next` | Tier Vote | Place this item now. | |
| `tiervote.stop` | Tier Vote | Stop (the card waits). | |
| `tiervote.pause` | Tier Vote | Pause this item's clock (votes still count). | |
| `tiervote.resume` | Tier Vote | The clock goes on from where it stopped. | |
| `tiervote.skip` | Tier Vote | Leave this item off the list, whatever its votes. | |
| `tiervote.move` | Tier Vote | Put an item in a tier. With Who Ranks on I Drag any item moves, and no `tier` puts it back in the tray; in a list chat votes on, an item already placed moves to another tier. | `item`, `tier`? (a tier's name or its row's number), `at`? (its place in the tier, from 0) |
| `tiervote.finish` | Tier Vote | I Drag: my list is done (it's said in chat and saved as a picture). | |
| `tiervote.pick` | Tier Vote | Your own tier for this item, beside chat's (hidden until it lands). | `tier` (a tier's name or its row's number) |
| `tiervote.ask` | Tier Vote | Ask chat for ideas for a list. | `topic`? |
| `tiervote.approve` | Tier Vote | Let one of chat's ideas in, or all of them. | `item`? |
| `picturepeek.get` | Picture Peek | `{"state", "month"}`, and `secondsLeft` while chat guesses, or `name` and `winner` once it shows. | |
| `picturepeek.start` | Picture Peek | Start a round now, also before you go live. | |
| `picturepeek.next` | Picture Peek | The next picture now. | |
| `picturepeek.reveal` | Picture Peek | Show the answer now. | |
| `picturepeek.stop` | Picture Peek | Stop (the card waits). | |
| `letterrace.get` | Letter Race | `{"state", "letter", "category", "answers", "month", "mode", "round", "winners"}` (`mode`: `classic`, `fastest`, `many` or `longest`; `winners`: this game's best three as `{"name", "leaves"}`), and `secondsLeft` while answering or in review. | |
| `letterrace.start` | Letter Race | Start a round now, also before you go live. | |
| `letterrace.next` | Letter Race | Score this round now and start the next. | |
| `letterrace.stop` | Letter Race | Stop (the card waits). | |
| `acorns.throw` | Acorn Toss | Throw something at the stream. | `item` (acorn, berry, pinecone, leaves or mud; optional, default acorn), `x`, `y` (0 to 1, optional) |
| `acorns.clear` | Acorn Toss | Wipe every splat and sticky mess off the stream. | |
| `acorns.pause` | Acorn Toss | Pause Throws: viewers' throws stop and the screen is cleaned; nothing is taken from anyone meanwhile. Answers `paused`. | |
| `acorns.resume` | Acorn Toss | Take viewers' throws again. Answers `paused`. | |
| `acorns.togglePause` | Acorn Toss | Pause viewers' throws, or take them again. Answers `paused`. | |
| `acorns.special` | Acorn Toss | Play one special now as a test; nothing is paid. Answers `played` (its id). | `special` (owl, rain, tar, barrage, quake and the rest), `x`, `y` (0 to 1), `name` (who threw it), `note` (its message; all optional but `special`) |
| `acorns.get` | Acorn Toss | `{"paused", "onStream", "onScreen"}`: are throws paused, is Acorn Toss on stream, how many throws are on screen. | |
| `bingo.get` | Critter Bingo | The game of Critter Bingo now. | |
| `bingo.start` | Critter Bingo | Start a game. | |
| `bingo.call` | Critter Bingo | Call the next critter now. | |
| `bingo.mark` | Critter Bingo | Tick one of Your Squares off: it happened on stream. | `name` |
| `bingo.stop` | Critter Bingo | End the game. | |
| `quiz.get` | Canopy Quiz | The game on now, its board, the clue and the scores. | |
| `quiz.start` | Canopy Quiz | Start a new game (a paused one carries on). | |
| `quiz.open` | Canopy Quiz | Open a tile; none for SprigCast's pick. | `column`, `row` (from 1, top left first; optional) |
| `quiz.close` | Canopy Quiz | Open answers now (while the clue is read), or close them and show the answer. | |
| `quiz.answers` | Canopy Quiz | Every different answer to the clue on now (or the last one), how many typed it and whether it counts, with the right answer (for the host). | |
| `quiz.accept` | Canopy Quiz | Count an answer right after all (everyone who typed it). | `answer` |
| `quiz.reject` | Canopy Quiz | Count an answer wrong after all (everyone who typed it). | `answer` |
| `quiz.undo` | Canopy Quiz | Take back the last right-or-wrong ruling. | |
| `quiz.skip` | Canopy Quiz | Drop the clue on now (nobody scores) and go back to the board. | |
| `quiz.nextRound` | Canopy Quiz | Go to the next round now (or the end, in the last round). | |
| `quiz.pause` | Canopy Quiz | Pause the game (the clock stops). | |
| `quiz.resume` | Canopy Quiz | Carry on after a pause. | |
| `quiz.end` | Canopy Quiz | End the game now; Leaves are paid for the scores so far. | |
| `crittercatch.recap` | Critter Catch | Show this stream's Stream Recap card on the stage for 20 seconds. | |
| `faces.wear` | Critter Faces | Put on a Critter Faces filter for a while. | `face`, `seconds`, `name` |
| `faces.off` | Critter Faces | Take a viewer's Critter Faces pick off now (your own filter comes back). | |
| `memes.show` | Critter Memes | Show a meme. | `picture` (`c:<critter>` or `my:<your picture>`), `top`, `bottom`, `name`, `mood`, `look` |
| `memes.skip` | Critter Memes | Take the meme on screen off now. | |
| `doodles.takeDown` | Doodle Patch | Take the viewer's drawing on screen off now (also `doodles.take_down`). | |
| `voiceChanger.get` | Voice Changer | Whether the voice changer is on, the voice picked and the mic it is linked to (also `voice_changer.get`). | |
| `voiceChanger.switch` | Voice Changer | Switch it on or off; no `on` flips it. The voice picked is kept (also `voice_changer.switch`). | `on` (optional) |
| `emotes.burst` | Emote wall | Send a shower of one emote across the Emote wall. | `emote` (an https picture link), `count` (optional, default 40) |
| `emotes.clear` | Emote wall | Take every emote off the Emote wall. | |
| `firstfive.resetMonth` | First Five | Start this month's First Five scores again (no winner is said). | |
| `goal.get` | Goal tracker | Every goal's name, count, target and `raiseBy` (Raise Target By; 0: it stays). | |
| `goal.add` | Goal tracker | Add to a goal (below 0 takes off). | `goal` (1, 2 or 3), `amount` (optional, default 1) |
| `goal.set` | Goal tracker | Set a goal's count, target and Raise Target By (a met goal's target goes up by this much; 0: it stays). | `goal` (1, 2 or 3), `count`, `target`, `raiseBy` (all optional; at least one) |
| `battles.get` | Critter Battles | The battle on now (`a`, `b`, `left`, `winner`, or null), how many are `waiting` and how many challenges are `asked`. | |
| `battles.test` | Critter Battles | A made-up battle now (even off air), to see how it looks. | |
| `battles.clear` | Critter Battles | End the battle on now and drop the waiting ones and open challenges; nobody wins and nothing is said in chat. Answers `ended` and `dropped`. | |
| `hang.start` | Flip | Flip a sprig (everywhere it's shown) or one thing sideways or upside down for a while. | `sprig` or `source`, `in`, `added` (true: only where it has that filter already), `how` (`sideways`, `upside_down` or `both`), `seconds` (no seconds: its usual time; 0: until `hang.stop`) (all optional) |
| `hang.stop` | Flip | Flip it back. | `sprig` or `source`, `in` (optional) |
| `hang.toggle` | Flip | Flip it until toggled again, or back if it's hanging. | `sprig` or `source`, `in`, `how` (all optional) |
| `move.play` | Glide | Move something in a bloom the way its Glide filter says (or back where it was). | `source` or `sprig`, `in`, `back` (all optional) |
| `move.toggle` | Glide | Move it there if it's home, or back home if it's there. Answers `at`: `moved` or `home`. | `source` or `sprig`, `in` (optional) |
| `move.value` | Slide | Slide a setting the way its Slide filter says (or back). | `source` or `sprig`, `in`, `back` (all optional) |
| `move.camera` | Pan & Zoom | Turn a webcam's pan, tilt and zoom the way its Pan & Zoom filter says (or back). | `source` or `sprig`, `in`, `back` (all optional) |
| `pngtuber.outfit` | PNGtuber | Put on one of the PNGtuber's saved outfits. | `outfit`, `source` (optional; default all of them) |
| `pngtuber.outfits` | PNGtuber | The saved outfits and the one it's wearing. | `source` (optional) |
| `pngtuber.react` | PNGtuber | A quick reaction, for a follow, a sub or a raid. | `reaction` (`hop`, `sparkle` or `shake`), `source` (optional) |
| `queue.list` | Built in (reward queues) | Every queue: blocking, paused, what's on screen, how many wait. | |
| `queue.pause` | Built in (reward queues) | Pause a queue (none given: every queue): its redemptions wait. | `queue` (its name) |
| `queue.resume` | Built in (reward queues) | Resume a queue (none given: every queue). | `queue` (its name) |
| `replay.save` | Instant replay | Save This Replay: the replay that just played (or the last seconds) as a file in the recordings folder's Clips. Answers with the file names; `replay.saved` says when each is written. | `source` (optional; default all) |
| `replay.status` | Instant replay | Each Instant replay: on air, seconds ready, playing, and chat's cooldown left. | `source` (optional) |
| `walkers.house` | Chat Walkers | Keep this many house walkers on the hill (the garden's own, marked "(house)"; 0 for none) until SprigCast closes. The House Walkers setting is the saved one. A house walker never gets or takes points. | `count` (0 to 30) |
| `walkers.royale` | Chat Walkers | Open a Battle Royale now. House walkers join when the join time is up, so it runs even if no viewer joins. | `entry` (optional): points to get in, default 0 |
| `pin.set` | Pinned message | Pin words on stream. | `text`, `user` (optional) |
| `pin.clear` | Pinned message | Take the pinned message down. | |
| `pin.get` | Pinned message | `{"text", "user"}` (null when nothing is pinned). | |
| `nametag.show` | Name tag | Slide the name tag in again. | |
| `ticker.hide` | News ticker | Stop showing a message (it stays in Messages). | `number` (1 is the first) or `text` (its words), `source` (optional; default every News ticker) |
| `ticker.show` | News ticker | Show a message again. | `number` or `text`, `source` (optional) |
| `ticker.toggle` | News ticker | Show a message if it's off, hide it if it's on. | `number` or `text`, `source` (optional) |
| `ticker.add` | News ticker | A new message at the end (on). | `text`, `source` (optional) |
| `ticker.remove` | News ticker | Take a message out. | `number` or `text`, `source` (optional) |
| `ticker.set` | News ticker | Every message at once. | `messages` (one a line, or a list), `source` (optional) |
| `ticker.get` | News ticker | `{"source", "messages": [{"number", "text", "on"}]}`. | `source` (optional; default the first) |

**Death count** answers every `deaths.*` action with `{"count": N}` and sends a `deaths.changed` event (`{"count": N}`, `plugin` group) after each change. Without `source` it changes every Death count you've added. The count is saved with your blooms, so it survives a restart. Adding a Death count (+ → Plugins → Death count) makes a sprig of its own on top of the bloom, like Snap: a gravestone grows out of the ground at the bottom, flips to the new number, holds for a few seconds (its Seconds setting) and sinks back.

**PNGtuber** answers with `{"expression": "happy", "expressions": ["default", "happy", ...]}` and sends a `pngtuber.expression` event (`{"expression": ...}`, `plugin` group) after each change. An expression set without `seconds` is saved with your blooms; one with `seconds` isn't. Its model is a folder of pictures named idle, talk, blink, talk_blink, yell and yell_blink (only idle and talk are needed); an expression is a folder inside it with its own set, or files named `happy_idle.png`. Pictures named anything else can be picked as its Idle picture and Talk picture instead. It moves with a sound you have in SprigCast (Auto: your mic), so muting the mic quiets it, or a mic straight from Windows.

**Instant replay** keeps the last Seconds (default 20) of what you picked in its settings: one sprig or source, plus an optional one in a corner (a camera). It keeps nothing while its bloom is off air or its eye is off, so `replay.play` then answers `not_allowed` ("Instant replay isn't on air."), as it does while one is already playing. It answers `{"playing": [names]}` and sends `replay.started` (`source`, `sourceId`, `seconds`, `speed`) and `replay.ended` (`source`, `sourceId`, `reason`: ended, stopped or failed) in the `plugin` group. Adding it (+ → Plugins → Instant replay) makes a sprig of its own that fills the canvas, on top of the bloom; it's see-through except while a replay plays. Its `capture` and `corner` settings (`source.set`, `source.new`) take a sprig or source by name or id and are kept as `sprig:<id>` or `source:<id>`; a name it can't find, a sound-only source or one that isn't in any bloom is refused with `bad_request` saying which.

**Stream timer** has three modes: Time live (counts up from going live, or from recording with Count from; it runs by itself, so the `timer.*` controls answer `bad_request` for it), Countdown (Minutes, or Until a time of day such as `8:30 PM`) and Stopwatch. Every `timer.*` action answers `{"source", "mode", "seconds", "running", "done", "text"}` and sends `timer.changed` with the same fields; `timer.done` (`{"source": name}`) comes when a countdown reaches 0 on screen. Without `source` they work on every stopwatch and countdown you've added. Where a stopwatch or countdown is is saved with your blooms, so it carries on after a restart. With Restart when shown on (the default), a countdown starts over each time it comes on screen, for a "Starting soon" bloom. The card sits in the top left corner of the bloom in every shape.

**Countdown** counts down Minutes, or to a time of day (Until, such as `8:30 PM`; that one runs by itself, so the controls answer `bad_request` for it). Every `countdown.*` action answers `{"source", "sources", "seconds", "running", "done", "text"}`: `source` is the countdown the numbers are about and `sources` names every countdown the action was for. Each one it changed sends `countdown.changed` (`{"source", "seconds", "running", "done", "text"}`); `countdown.done` (`{"source": name}`) comes when it reaches 0 on screen. Without `source` they work on the Countdowns on air now (in the bloom showing, eye on), and on every Countdown when none is on air; `countdown.get` answers for the one on air, else the first. Pass `source` (name or id) to pick one. With Restart when shown on (the default) it starts over each time it comes on screen, for a "Starting soon" bloom. The card sits in the top left corner of the bloom in every shape, with a vine along its bottom that shrinks as the time runs out.

**Now playing** shows the song Windows says is playing (Spotify, YouTube Music, browsers and most players; no keys or sign-in), with its cover, a time bar and sound bars, in the bottom left corner, in one of four styles. It fades away when the music pauses or stops. It listens to Windows only while the card is on screen, and only when told something changed. `nowplaying.get` answers `{"playing", "title", "artist", "album", "app", "length", "position"}` (seconds; 0 when the app doesn't say), and `nowplaying.changed` (same fields) comes when the song changes, pauses or jumps while the card is on screen.

**Audio visualizer** draws bars, a wave, a circle or a line that move with a sound SprigCast already mixes (everything viewers hear, or one sound: a mic, desktop, music, an app). It listens only while it's on air. `visualizer.set` answers with the names it changed and the style and colors now. Adding one (+ → Plugins → Audio visualizer) makes a sprig of its own along the bottom of the bloom.

**Live count** adds up how many watch across YouTube, Twitch and Kick (SprigCast reads those itself, at most once a minute, from `viewers.counts`) plus any platform an app sends with `livecount.set`. Its eye blinks now and then while you're live and stays shut with nobody watching.

**Hydration** shows a "Time for a sip" card every Every minutes (45) while you're live, for Show for seconds (10), and counts the sips this stream. **Break & End Guard** counts from going live: every Every minutes (60) a break (with Start by itself, after a note Warning minutes before; otherwise a note asks), your Break bloom for Break minutes, then what was on before comes back. A note comes End warning minutes before your Stream limit (240) with One more hour; at the limit, with Switch to ending, your Ending bloom goes on air. It never stops the stream, and going off air ends everything. Apps hear `break.started`, `break.ended` and `stream.limit`. The notes are only in SprigCast; on stream its card says "Back in 4:32".

**Video Requests** keeps the list of YouTube videos viewers asked for. `vr.list` answers {now, list, paused} (each request {id, video, title, channel, seconds, length, by, platform}; now also has position, duration, paused and backup, true for one from your Backup Playlist). `vr.add` {link, user?} checks and adds one (answers `not_allowed` with why when it can't go in); `vr.skip`, `vr.pause`, `vr.resume`, `vr.clear`; `vr.remove` {entry}, `vr.move` {entry, index} (0 = next) and `vr.playNow` {entry} take a request's id. They answer `not_found` without Video Requests added.

**Ignore List** is the one list of accounts that plugins and chat on stream leave out (known chat bots, your Chat Bot accounts, your own account if you turn that on, and names you add). `ignore.get` answers {knownBots, ownAccount, names, yourBots}; `ignore.set` {knownBots?, ownAccount?, names?} changes what's given (names replaces the whole list: each {name, place}, place twitch, youtube, kick or "" for every place); `ignore.add` / `ignore.remove` {name, place?} change one name.

**Alerts** shows a card (and that kind's sound, through its own Sound line) for each follow, sub, resub, gift, cheer, raid and channel point redemption, one at a time; gifts from one viewer while they wait add up to one card. Events that come while no Alerts leaf is on air aren't saved up. `alerts.test` {kind} shows a made-up one (even for a kind turned off), `alerts.play` {name, viewer?, text?} plays one of My Alerts by its name (`alerts.get` lists them), `alerts.skip` ends the one showing, `alerts.pause` holds the queue and `alerts.resume` lets it go on. They answer `not_found` without Alerts added, and `alerts.test` and `alerts.play` answer `not_allowed` while it isn't on air.

**Fan Crown** makes its own "Fan Crown" channel point reward (`channel:manage:redemptions`) once Twitch is connected; each claim that follows its rules takes the crown (the redemption is fulfilled, the reward renamed and repriced, chat told), and one that doesn't is refunded with the reason in chat. `fancrown.get` answers `holder`, `cost`, `next`, `month`, `leaders` (name, points, captures, longestMinutes) and `reward` (made yet); `fancrown.reset` takes the crown back and starts the price again; `fancrown.resetMonth` clears this month's scores too.

**Roll Call** makes its own "Roll Call" reward: each viewer checks in once a day (your PC's calendar); a second claim that day is refunded. `rollcall.get` answers `month`, `reward` and `leaders` (name, count; ties go to the first to check in), `rollcall.resetMonth` starts the month's counts again.

**First Five** makes five rewards ("First Five: Claim 1st Place" to 5th). Going live opens only 1st; each claim renames that reward, closes it and opens the next; a claim out of turn or from a viewer with a place already is refunded. Going offline closes all five. `firstfive.get` answers `places` (place, name), `month`, `leaders` (name, points, firsts) and `rewards` (made yet); `firstfive.reset` clears this stream's places.

**Streamer Punishments** makes one reward for each line of its Screen effects (`Name | effect | leaf or sprig | seconds | cost`; effect is blackout or pixelate from Hide it, roll, freeze or flip) and Exercises (`Name | reps | cost`). An effect runs the matching plugin action one at a time and is refunded when it can't; an exercise joins the owed list, counts down its grace, switches to the exercise bloom and waits for `!done` from you or a moderator. `punish.get` answers `now`, `owed`, `month` (reps per exercise), `used` and `effectsWaiting`; `punish.done`, `punish.next`, `punish.off` and `punish.clear` do what the chat commands do; `punish.resetMonth` starts this month's totals again.

**Critter Catch** sends a Village Critter (151 of them, about 1 in 200 a shiny Glimmer) every few minutes while you're live. Viewers throw a Jar with `!catch` in any chat the Chat panel reads, or with the Throw a Jar / Honey Jar / Moon Jar rewards it makes (open only while a critter is on screen; a throw that can't happen is refunded). `crittercatch.get` answers `critter` (`name`, `number`, `rarity`, `glimmer`, `secondsLeft`, `caughtBy`, or null), `paused`, `nextInSeconds`, `top` (this month's top three Keepers) and `keepers`; `crittercatch.spawn` takes an optional `critter` (name or number); `crittercatch.end`, `crittercatch.pause` and `crittercatch.resume` do what the moderators' chat commands do; `crittercatch.resetMonth` starts this month's catches again (Field Journals stay). `crittercatch.get` also says the critter's `types` and `health` (0 to 1), whether visits are on (`live`) and this stream's `visits`, `caught` and `glimmers`.

For an app with a Critter Catch page of its own (the companion phone app has one):

| Action | What it does | Fields |
|---|---|---|
| `crittercatch.keepers` | Everyone with a catch or a partner critter: `keepers` (`{keeperId, keeper, place, caught, glimmers, month, title, partner}`; `partner` is `{number, glimmer, level}` or null) and `total`. | `search`, `offset`, `limit` (1 to 50), `sort`: `caught`, `month` (only who caught one this month) or `name` |
| `crittercatch.keeper` | One Keeper: the same, with the `numbers` and `glimmerNumbers` in their Field Journal, the `levels` they caught them at, their partner's `xp`, `xpNeeded`, `growsAt`, `health` (0 to 1 of `fullHealth`) and `effect` (empty: none), and the `items` they carry (`{id, name, kind, count}`). | `keeperId` |
| `crittercatch.critter` | How many Keepers have a critter (`count`) and the first six (`keepers`, with `caughtLevel`). | `num` |
| `crittercatch.guide` | The critter guide: all 151 with their facts. Ask once and keep it. | none |
| `crittercatch.shop` | What viewers can buy with Chat Bot Points, to look at: `open` and `items` (`{id, name, kind, does, points}`; `kind` is `basket`, `healing`, `energy` or `cure`). Read it again when `crittercatch.changed` says `keepers`: that comes when the shop opens or closes too. | none |
| `crittercatch.picture` | A critter's picture in base64 (`webp`, 256 x 256). Keep it until the guide's `pictures` changes. | `num`, `glimmer` |

`crittercatch.changed` (event group `plugin`) says `what` to read again, at most once a second: `game`, `keepers` or both.

**Chat Walkers** turns each chatter (Twitch, YouTube and Kick) into a Village Critter walking along the bottom of the stream while you're live; chat commands `!jump`, `!wave`, `!dance`, `!sleep`, `!cheer`, `!run`, `!guard`, `!dodge`, `!punch`, `!walker <critter>` (one caught in Critter Catch, unless Only caught critters is off), `!duel @name` (Duels, off), `!royale` (Battle Royale, off; a viewer's costs Cost to Start with Viewers Start One on), `!teams` (Team Battles, off), `!tourney` (Tournaments, off), `!wins` and `!champions`. `walkers.get` answers `walkers` (name, critter, glimmer); `walkers.test` {count} brings made-up walkers (even off air), `walkers.clear` sends them all off; `walkers.royale`, `walkers.teams` and `walkers.tourney` {entry} open one now.

**Text to Speech** reads chat (everyone or subs, VIPs or mods; every message or only `!tts`), one channel point reward's text and cheer/resub messages out loud, one line at a time, in your computer's own voices (free), Piper (free, offline) or a service with your own key (ElevenLabs, Amazon Polly, Azure, Google Cloud, IBM Watson, Gemini, Acapela, CereProc, TTS Monster; keys kept encrypted, never in the garden file); a service that fails falls back to a free voice. `punish.add` puts one of Streamer Punishments' exercises on its owed list (`name`, optional `viewer`). `tts.say` takes `text`; `tts.skip`, `tts.clear`, `tts.pause` and `tts.resume` take nothing.

**Ad break countdown** reads Twitch's ad schedule (`channel:read:ads`) about every 30 seconds while you're live (every 10 close to an ad) and shows "Ads in 0:45" before and "Back in 0:30" while ads play. **Random Clip Player** plays your own Twitch clips (Get Clips, then Get Clips Download with `channel:manage:clips`), fetched one ahead on a worker and played by SprigCast itself; **Clip title** shows each one's title and who clipped it. Both permissions are asked for when you connect Twitch; a sign-in from before asks you to connect Twitch once more (the plugin's status says so).

**Socials** shows your handles one at a time (one line each, `Twitch: @yourname`) with each platform's icon. **Next stream** shows your next stream's day and time ("Friday 7 PM", "in 2 days") and moves on a week once it's passed. **Chat word counter** counts a word or emote in the Chat panel's chat across platforms ("GG × 42"), starting over each stream. **Playing now** shows your Twitch (or Kick) category, read once a minute. **Pinned message** shows a chat line you pick (right-click it in the Chat panel, Pin on stream). **Name tag** is a lower third that slides in when its bloom comes on.

**News ticker** is a thin bar right along the bottom of the bloom that scrolls your own messages (one a line in Messages) round and round, like a TV news crawl, with a Label tag on the left. Every `ticker.*` action answers like `ticker.get`. A message is named by its `number` (1 is the first line) or its `text`: the whole message, or words only one message has. Messages turned off stay in Messages and are saved with your blooms; with every message off, the bar hides. Its words are drawn once per change, and each frame only slides them along.

**Snap** has no actions of its own: it turns every saved screenshot (`screenshot.take`, the button or its hotkey) into a polaroid animation on stream. A camera pops up, flashes and prints the screenshot. The polaroid shows the whole screenshot. The saved file is the plain screenshot, and a screenshot taken while a polaroid is up leaves it out; turn on **Save a polaroid copy** in the Snap's settings (off by default) to also save the framed polaroid next to it. Adding a Snap (+ → Plugins → Snap) makes a sprig of its own that fills the canvas, on top of the bloom in every shape, so it overlays the stream without any placing. With **Freeze the screen while it prints** on (the default), the bloom on air holds still from the snapped frame until the polaroid slides away, so viewers see exactly the moment that was snapped; the Snap itself keeps moving.

Using Streamer.bot? See [Streamer.bot](streamerbot.md). Building an integration? See [Building on SprigCast](integrating.md). Making a plugin? See [Build your own plugin](plugins.md). Stream Deck: see [the SprigCast plugin](../integrations/streamdeck/README.md).

## Web links

For buttons and scripts that can only open a link. Turn on **Allow web links** in Settings → Connections (an Expert settings row: tick Expert settings at the bottom of Settings first). A password is always needed.

```
http://127.0.0.1:4455/api                                  every action
http://127.0.0.1:4455/api/bloom.show?bloom=BRB&password=…   run one, fields in the address
curl -H "Authorization: Bearer …" -X POST http://127.0.0.1:4455/api/filter.set \
     -d '{"source": "Facecam", "filter": "Blur", "on": true}'
```

Values in the address are read the way they look: `true`, `false`, `null` and numbers become those, and anything else is text. The answer is the same JSON as on the WebSocket, without `id`. The HTTP status matches the error: 400 bad request, 401 password, 403 off, 404 not found, 409 not allowed or busy.

Requests made by web pages on other sites are refused, so a page you visit can't drive SprigCast.

## The OBS-compatible door

Apps that can only talk to OBS can connect to `ws://127.0.0.1:4455` (no `/sprigcast`), using the obs-websocket 5 protocol. Blooms appear as scenes and sprigs as nested scenes. Gardens are scene collections and paths are profiles (GetSceneCollectionList, SetCurrentSceneCollection, CreateSceneCollection, GetProfileList, SetCurrentProfile, CreateProfile, RemoveProfile, and their events). It also takes the requests TikFinity, Streamer.bot and Stream Deck's OBS actions send most: SetInputSettings (change a text, a browser page's url, an image or video file; OBS setting names like `file` and `local_file` are understood), GetInputDefaultSettings, SetInputName, PressInputPropertiesButton (`refreshnocache` reloads a browser page), GetSourceFilterList, GetSourceFilter, SetSourceFilterEnabled, SetSourceFilterSettings, SetSourceFilterName (with the SourceFilterEnableStateChanged event), GetMediaInputStatus, TriggerMediaInputAction, SetMediaInputCursor, OffsetMediaInputCursor, and GetSourceScreenshot / SaveSourceScreenshot (png, of a bloom that's on air; a picture up to a second old is reused), and the virtual camera (GetVirtualCamStatus, StartVirtualCam, StopVirtualCam, ToggleVirtualCam, VirtualcamStateChanged). Apps that build overlays can make them: CreateScene (a bloom in every shape that's on, with its own sprig), RemoveScene, CreateInput (answers `inputUuid` and a numeric `sceneItemId`), CreateSceneItem and RemoveSceneItem (a plugin starts readable in a free corner, as from the + menu); things added to a bloom go in its sprig and answer to the bloom's name. StartStream and StartRecord never wait on a SprigCast pop-up: when the Stream doctor (or low space) would ask first, they fail with the reasons in the comment, and a `force: true` field goes ahead. A browser source's OBS `shutdown` setting is SprigCast's `keep_running` turned around, both ways. A text's OBS `read_from_file` is SprigCast's `read_file` (a Text leaf follows its `file` live). Each place you stream to is an output called by its name (`Twitch (horizontal)`; GetOutputList also gives `outputId` and `outputAlias`) with GetOutputStatus, StartOutput and StopOutput while live (`simple_stream` is the whole stream); requests take the name, the id, or the older `sprigcast:<id>`. When one place drops, tries again, comes back, starts or stops, a VendorEvent `PlaceStateChanged` (vendorName `sprigcast`) says so with `outputName`, `outputId`, `service`, `canvas`, `state`, `was`, `reconnects` and `dropped`; StreamStateChanged also says `OBS_WEBSOCKET_OUTPUT_RECONNECTING` and `OBS_WEBSOCKET_OUTPUT_RECONNECTED` for the stream as a whole. Beyond these, new features come to the SprigCast API only. It can be switched off with **OBS-style connection (for Streamer.bot)** in Settings → Connections.

## Adding actions from a plugin

A plugin in the plugins folder can add its own actions:

```python
from sprigcast.control.native import register_action

def burst(api, data):
    return {"amount": data.get("amount", 1)}

register_action("confetti.burst", "Throw confetti.", {"amount": "?how much"}, burst)
```

Apps then call `{"do": "confetti.burst", "amount": 3}`, and the action shows up in `app.actions`.

A plugin can tell apps something happened. They get it in the `plugin` event group:

```python
from sprigcast.control.native import send_event

send_event(api, "confetti.thrown", {"amount": 3})   # → {"event": "confetti.thrown", "amount": 3}
```
