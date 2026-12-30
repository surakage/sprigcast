# Elgato Marketplace submission

Everything for the Marketplace listing. The pictures live in the project files under `streamdeck/marketplace/`
(made from the real key images and the real settings panel). Checked against Elgato's maker guidelines
(docs.elgato.com/guidelines/stream-deck/plugins and /guidelines/products) on 2026-11-25.

## Rules this plugin meets

- Plugin ID `com.slothbloom.sprigcast`: maker name + plugin name. Every key's ID starts with it. It can't change after publishing.
- `Author` is the maker organization name, **SlothBloom**. It must match the name in the Maker Console.
- 30 keys since 0.5.0 (Elgato allows 2 to 30, the most: new jobs go onto existing keys as Press choices). Keys that fail show the alert; list icons are white lines on transparent.
- Icons: plugin 256/512, category 28/56, key list 20/40, keys 72/144, all PNG. App icon 288×288 for the store.
- Settings save as they change. Nothing is collected, so no privacy policy is needed.
- Free, no paywall. Links go to the website and Discord only (never GitHub).
- Elgato asks makers to say when AI helped. The description's last line does that.

## Listing

**Name:** SprigCast

**Category / tags:** Streaming, Productivity

**Price:** Free

**Description** (987 characters; Elgato wants 250 to 1,500, and the first 250 show in search):

Run SprigCast, the free and light streaming app for Windows, right from your Stream Deck. Switch blooms (scenes) and gardens, show or hide anything, mute sounds and turn them up or down (with dials on Stream Deck +), go live, record, save clips, start the virtual camera, play media, flip filters and pick transitions.

Keys light up to match SprigCast: the bloom on air, muted sounds, and pink while you're live or recording. SprigCast plugins work too: Death count, PNGtuber expressions, Stream timer, Instant replay and Freeze. Pick from three key styles: Canopy, Color and Graphite.

No setup: with SprigCast open on the same PC, keys connect by themselves. To run SprigCast on another PC, pair it with a 6-digit code from Settings > Connections > Pair a device.

Requirements: Windows 10 or newer, Stream Deck 7.1 or newer, and SprigCast (free at sprigcast.slothbloom.com). The plugin only talks to SprigCast and collects no data. Made by SlothBloom with help from AI coding tools.

**Release notes (0.4.0):**
First Marketplace release. 27 keys for SprigCast: blooms, gardens, paths, sounds (dials on Stream Deck +), go live,
places, record, clips, virtual camera, screenshots, media, filters, transitions, and SprigCast plugins. Three key
styles. Keys go dark while SprigCast is closed and come back when it opens.

**Additional links:**

| Label | Link |
| --- | --- |
| Website | https://sprigcast.slothbloom.com |
| Download SprigCast | https://sprigcast.slothbloom.com/download |
| Support (Discord) | https://discord.gg/fgMD33XrhM |
| Changelog | https://sprigcast.slothbloom.com/changelog |
| Source code | https://sprigcast.slothbloom.com/source |

## Pictures (project files, `streamdeck/marketplace/`)

| Slot | File | Size |
| --- | --- | --- |
| Thumbnail | `thumbnail.png` | 1920×960 PNG |
| Gallery 1 | `gallery-1-all-keys.png` | 1920×960 PNG |
| Gallery 2 | `gallery-2-keys-light-up.png` | 1920×960 PNG |
| Gallery 3 | `gallery-3-key-styles.png` | 1920×960 PNG |
| Gallery 4 | `gallery-4-no-setup.png` | 1920×960 PNG |
| App icon | `app-icon-288.png` (same as `imgs/plugin/store-icon-288.png`) | 288×288 PNG |

Elgato needs at least 3 gallery items (up to 10). A phone photo of a real Stream Deck running these keys, cropped
to 1920×960, makes a strong fifth one.

## Before submitting

- [ ] Install the packed plugin on a real Stream Deck. The ID changed, so remove the old SprigCast plugin first
      and drag the keys on again.
- [ ] Quick key test: Show bloom, Mute sound, Go live (to a hidden test place), Record, Save clip, Virtual camera,
      dial volume on Stream Deck +, close SprigCast (keys go dark), open it again (keys come back).

## Submitting (Maker Console, maker.elgato.com)

1. Home → **Create product** → **Stream Deck plugin** → upload `com.slothbloom.sprigcast.streamDeckPlugin`.
2. Details: paste the name, description, tags, price (Free) and the links above.
3. Media and release notes: thumbnail, the 4 gallery pictures, the 288 app icon, and the release notes.
4. Leave "Automatically publish after being approved" ticked, then **Submit**.
5. Elgato reviews in 4 to 10 working days and writes from maker@elgato.com if they want changes.

## Building the file

`npm ci && npm run build && npm test && npm run validate && npm run pack` → `dist/com.slothbloom.sprigcast.streamDeckPlugin`.
(`validate` needs internet to check the website link.)

## Release notes for 0.6.3 (next upload, as a new version in the Maker Console; at most 1500 characters; 0.6.2 was never uploaded)

New look: every key shares one base, a raised dark key with SprigCast's own line icons. A key that's on glows in its color; Live and Recording glow pink. Prefer the old look? Pick "SprigCast flat" (or Canopy, Color, Graphite) under Key style.

For SprigCast 0.7, and now on Mac too.
- Plugin action (was Run action): pick any SprigCast or plugin action from a list grouped by plugin, games, moderation and polls included. It fills in what the action needs.
- SprigCast key: your Wi-Fi lights, points games on or off, end the Critter Battle, pause or swipe Acorn Toss throws, End Poll, Lock Prediction and Cancel Prediction.
- Media: a playlist's next, previous or shuffle.
- SprigCast's new words: Show or hide lists Groups and the Sprigs in them; Sprig state is now Live state; Freeze, Flip or Hide (Mosaic and Curtain).

## Release notes for 0.6.1 (packed 2026-12-28, replaced by 0.6.2)

For SprigCast 0.7, and now on Mac too.

New:
- Plugin action (was Run action): pick any SprigCast or plugin action from a list grouped by plugin, games, moderation and polls included. It fills in what the action needs.
- SprigCast key: your Wi-Fi lights (on, off, brighter, warmer, a color; lit while on), points games on or off, end the Critter Battle, pause or resume Acorn Toss throws or swipe them off the screen, End Poll, Lock Prediction and Cancel Prediction.
- Media: a playlist's next, previous or shuffle.
- SprigCast's new words: Show or hide lists Groups and the Sprigs in them; Sprig state is now Live state.

## Release notes for 0.6.0 (packed 2026-12-27, replaced by 0.6.1)

Now on Mac too.

New:
- Plugin action (was Run action): pick any SprigCast or plugin action from a list grouped by plugin, games included (Acorn Toss, Critter Battles, Word Bloom, Canopy Quiz, Pond Cast and more). It fills in what the action needs.
- SprigCast key: your Wi-Fi lights (on, off, brighter, warmer, a color; lit while on), points games on or off, end the Critter Battle, pause or resume Acorn Toss throws, and swipe them off the screen.
- Media: a playlist's next, previous or shuffle.

## Release notes for 0.5.0 (submitted 2026-12-09)

New look: every key is redrawn in SprigCast's own icons, so your Stream Deck matches the app. The old Canopy, Color
and Graphite looks are still in Key style.

New keys:
- Countdown: start, pause, reset or add time, with the time left on the key.
- SprigCast: Optimize for this PC, Check for updates, or a plugin's job: start or end a break, stay live or end later, hold or skip alerts, skip or clear Text to Speech, hydration, next random clip, name tag, clear the emote wall, add to a goal, send a chat message, or pause or resume a channel point reward.
- Teleprompter: runs the THSV Teleprompter app (play or pause, next, faster, mirror and more), even with SprigCast closed.

Better keys:
- Sound (was Mute sound): also Monitor Off, On or Only for a sound, Ducking on or off, and keep a sound in or out of your VODs.
- Freeze is now Freeze, Hang or Hide: also flip a sprig or source (Hang), or pixelate or black it out (Hide it).
- Stream timer: start only or pause only, too. Instant replay: stop a replay, too.
- A key whose plugin isn't added in SprigCast says "Add plugin"; one that needs a newer SprigCast says "Update SprigCast".
- Show or hide and Screenshot: both canvases or only the horizontal or vertical one; leaves inside sprigs are listed.
- Show or hide can also "Go there or come back": one press moves a thing (like your camera box) to its Move spot, the next
  brings it home. It can flip your camera to match, set in SprigCast's Move filter.
- Filter: a sprig's filters on one canvas only.
- Transition: pick the easing too.
- Go live: says "Check SprigCast" when SprigCast's stream check warns first, or can go live anyway.
- Place is now called Destination, as in SprigCast.
