# SprigCast for Stream Deck

Run SprigCast from a Stream Deck. The keys light up to match SprigCast: a bloom key lights while that
bloom is on air, a sound key shows when it's muted, and Go live and Record turn pink while they're on.

| Key | Does | Lights | OBS plugin's |
| --- | --- | --- | --- |
| Show bloom | puts a bloom on air (both shapes, or one) | while it's on air | Scene |
| Show or hide | toggles, shows or hides an item in a bloom, or a sprig inside one of its groups (picked as "Group › Sprig"), on both canvases or only one (Shape); or "Go there or come back" plays its Move filter (Move plugin; any flip is in the filter) | while hidden (Move: lit while moved) | Source Visibility |
| Garden | switches garden | while in use | Scene Collection |
| Path | switches path | while in use | Profile |
| Sound | mutes or unmutes a sound; or who hears it (Monitor: next, Off, On or Only); or Ducking (others dip while your mic talks: on, off or toggle); or VOD-safe (keep a sound in or out of VODs) | muted: dims; Monitor, Ducking and VOD-safe: lit while on, Monitor says Off, On or Only | Audio Mixer, Audio Monitor |
| Sound volume | changes or sets a sound's volume; on a Stream Deck + dial, turn for volume and press to mute | dial shows the level | Audio Mixer |
| Go live | starts or stops the stream; if SprigCast's stream check warns, it flashes "Check SprigCast" (or, set to Go live anyway, goes past the warnings) | pink while live | Stream |
| Destination | while live: starts or stops sending to one destination (toggle, start or stop); the others carry on | pink while it's live, "Retrying" while it has lost its connection | |
| Record | starts or stops recording | pink while recording | Record |
| Pause recording | pauses or carries on (toggle, pause or resume) in the same file | while paused | Record Pause |
| Add chapter | adds a chapter mark to the recording (optional name) | ✓ on success | Record Chapter Marker |
| Clips | keeps clips ready, or stops | while ready | Replay Buffer |
| Save clip | saves a clip | ✓ on success | Replay Buffer Save |
| Virtual camera | SprigCast Camera on or off (set it up once in Settings) | while on | Virtual Camera |
| Screenshot | takes a screenshot of both canvases or only one (Shape); Snap prints it on stream | ✓ on success | Screenshot |
| Media | play/pause, play, pause, restart or stop a video or sound file; a playlist's next, previous or shuffle | while playing | Media Source Control |
| Filter | turns a filter on, off, or toggles it; for a sprig or group, on both canvases or only one (Canvas) | while on | Filter |
| Transition | picks the transition, its length and/or its easing (Smooth, Ease out, Ease in, Linear, Spring) | while it's in use | Transition |
| Live state | switches a sprig or group to one of its Live states | ✓ on success | |
| Death count | add, remove, reset or show (Death count plugin) | the count as its title | |
| Stream timer | starts or pauses the countdown or stopwatch, or only starts or only pauses (Stream timer plugin) | while going, the time as its title | |
| Reset timer | puts the Stream timer back to the start, stopped | ✓ on success | |
| Add time | adds a minute to the Stream timer (or the seconds you set; below 0 takes time off) | its amount as its title | |
| Instant replay | plays the last seconds back on stream, or stops a replay (Instant replay plugin) | ✓ on success | |
| Freeze, Flip or Hide | freezes a sprig or group (for its usual time or the seconds you set), toggles, or lets it go; flips it or back; hides a source behind a Mosaic or a Curtain, or shows it again (all built into SprigCast) | ✓ and Frozen, Moving, Flipped, Back, Hidden or Shown | |
| PNGtuber | shows an expression (for some seconds, or until changed), the next one, or default (PNGtuber plugin) | ✓ and the expression's name | |
| Countdown | start or pause, start, pause, reset, or add time (Countdown plugin) | while counting, the time as its title (H:MM:SS from an hour on) | |
| SprigCast | Optimize for this PC, or Check for updates (SprigCast shows its own pop-up); your lights (Tools > Lights: on or off, brighter, dimmer, warmer, cooler or a color, one light or all; lit while on); points games on or off (one game or all), end the Critter Battle, Acorn Toss pause or resume throws or swipe them off the screen; or a plugin's job: break start or end, stay live or end later (Break & End Guard), alerts hold, let through or skip, Text to Speech skip or clear, hydration show or snooze, next random clip, name tag, clear the emote wall, add to goal 1-3, send a chat message, pause or resume a reward | ✓ and "Up to date" or the new version | |
| Plugin action | any SprigCast or plugin action (every game too), picked from a list in sections by plugin; Fields fills in what the action needs | ✓ on success | |
| Teleprompter | the THSV Teleprompter app: play or pause, start, pause, reset, next, previous, faster, slower, bigger or smaller text, mirror, repeat section (GET `/control/<command>` on its port, 8765 unless changed) | ✓ on success; works without SprigCast | the command |

Not here on purpose: Studio Mode (SprigCast has none: a bloom goes straight on air).

## Light on the PC

The plugin runs inside the Stream Deck app. It opens one connection to SprigCast only while a SprigCast key is
on screen, and closes it when none is. SprigCast sends changes as they happen, so nothing polls. When SprigCast
isn't running, the plugin only checks every 2 seconds whether SprigCast's api.json is there (no connection tries),
and its keys go dark until SprigCast is back. A quiet connection is checked every 15 seconds, so a PC waking from sleep finds SprigCast again.
It speaks SprigCast's API 1 when SprigCast offers it (its greeting lists `apis` with 1), and API 0 with an older
SprigCast, so it works with either.

## Set up

1. Double-click `com.slothbloom.sprigcast.streamDeckPlugin` to install it (Stream Deck 7.1 or newer).
2. Drag any SprigCast key onto your Stream Deck. That's it: with SprigCast open, the keys connect by themselves.

While its API runs (on by default: Settings → Connections), SprigCast keeps its port and a key for this PC (not the password) in
`%LOCALAPPDATA%\Slothbloom\SprigCast\api.json`, and the plugin reads them there, the way Elgato's OBS plugin
reads obs-websocket's settings. If OBS holds port 4455, SprigCast takes the next free port and the file says so.
The plugin looks for the file every 2 seconds, so keys come alive as soon as SprigCast opens.

**Key style** in any key's settings switches every key's look: SprigCast (the default: one raised dark key for every
action with the app's white line icon, glowing in the key's color while on), SprigCast flat (the V1 icons on their colored
tiles, as in the app), Canopy (dark green with a mint glow), Color (each kind of key its own color) or
Graphite (dark and plain, mint when on). The keys that need a newer SprigCast (Monitor, Ducking state, Optimize,
Check for updates, a Filter's canvas) check SprigCast's `features` and say so on an older one.

Not connecting by itself? In SprigCast press **Settings → Connections → Pair a device** and type the 6-digit code
under **Pair code** in any key's settings: the plugin trades it for its own key and keeps it (every key shares it).
A port and password typed under **Connection** still work and win over the file. The line there says whether
SprigCast is found.

## Build

```
cd integrations/streamdeck
npm install
npm test            # client tests
npm run build       # bundles src/ into com.slothbloom.sprigcast.sdPlugin/bin/plugin.js
npm run validate
npm run pack        # dist/com.slothbloom.sprigcast.streamDeckPlugin
```

For development, `npx streamdeck link com.slothbloom.sprigcast.sdPlugin` installs the folder itself, and
`npx streamdeck restart com.slothbloom.sprigcast` reloads it after a build.

Images come from `tools/make_images.py` (run it with SprigCast's Python from the repo root); they're SVG glyphs
drawn to PNG, in the brand colors.

`test/live_check.mjs <port> <password>` connects to a running SprigCast and shows a bloom, as a quick check.

Publishing to the Elgato Marketplace: see [SUBMISSION.md](SUBMISSION.md).
