# SprigCast codebase guide

This guide is for anyone who wants to read or change SprigCast's code without knowing it already. It explains
how the pieces fit, where to look for each thing, and how to make the most common changes safely, step by
step. You don't need to be an expert programmer to follow it.

Two companion pages:

- [CODE-MAP.md](CODE-MAP.md) lists every code file with one line on what it does. Use it to find the file.
- [native-engine.md](native-engine.md) goes deep on the C++ engine. You only need it for engine work.

Every code file starts with a comment saying what it is for, so the quickest way to learn a file is to read its
first few lines.

---

## 1. The words SprigCast uses

The app uses its own words for things other streaming apps name differently. The code mostly uses the older,
plainer names, so it helps to know both.

| In the app | In the code | What it is | OBS calls it |
| --- | --- | --- | --- |
| Bloom | `Scene` with `kind="show"` | A scene that goes on air (Starting Soon, Gaming, BRB) | Scene |
| Sprig | `Scene` with `kind="part"` | A reusable piece placed inside blooms or other sprigs (webcam frame, alerts box) | Nested scene / group |
| Leaf | `SourceConfig` + `SceneItem` | One thing inside a bloom or sprig: a camera, an image, text, a capture | Source |
| Garden | `SceneCollection` | A whole set of blooms, sprigs and leaves, saved as one file | Scene collection |
| Path | `PathSettings` | Where and how the show goes out: places, encoder, recording settings | Profile |
| Place | `Output` | One destination you stream to (Twitch horizontal, YouTube vertical) | Stream service |
| Canvas | `Canvas` | The horizontal (16:9) or vertical (9:16) picture | Canvas / Vertical plugin |
| Repot | `output/naming.py` remux | Turn an MKV recording into MP4 | Remux |
| Seeds | `scripting/` | Small scripts that tend the stream | Scripts |
| Flip | `effects/hang.py` | Flip or hang a picture upside down | Flip filter |

`src/sprigcast/app/terms.py` is where the words "bloom", "sprig", "garden" and "path" are set for the screens.
Saved files keep "show" and "part" so old gardens always open.

---

## 2. The big picture

SprigCast is two programs working together:

1. **The window, in Python.** Everything you see and click: Live and Build screens, Settings, pop-ups, menus,
   chat, plugins, the Control API. It is built with **Qt** (the `PySide6` library). Python is easy to read and
   change, so almost every everyday edit happens here.
2. **The engine, in C++.** Everything that has to happen 60 times a second without a hiccup: drawing the
   canvases on the graphics card, mixing sound, encoding, recording and streaming. It lives in `native/core` and
   is built into `sprigcore.dll` (Windows), `libsprigcore.dylib` (Mac) or `libsprigcore.so` (Linux).

Python and C++ talk through **one door only**: `src/sprigcast/sprigcore.py` on the Python side and
`native/core/include/sprigcore.h` on the C++ side. The engine never waits for Python, so a slow pop-up or a
broken plugin can't drop stream frames.

There is also an **old Python engine** (`render/engine.py` and `render/compositor.py`). It still runs on PCs
where the C++ engine can't (very old graphics) and still does a few jobs the C++ engine doesn't do
yet. It is being removed (user, 2026-12-30), so don't build anything new on it.

```
                 YOU (mouse, keys, Stream Deck, Streamer.bot)
                                  │
     ┌────────────────────────────▼────────────────────────────┐
     │  THE WINDOW (Python + Qt)          src/sprigcast/app/     │
     │  main_window.py, live_stage.py, build_stage.py,           │
     │  settings_window.py, pop-ups, theme.py                    │
     └──────────────┬───────────────────────────▲───────────────┘
        changes to  │ the garden                │ stats, sound levels,
        (core/events.py: ReplaceCollection,     │ errors (Stats, AudioLevels,
         SwitchBlooms, UpdateSourceSettings)    │ SourceInfo, EngineError)
     ┌──────────────▼───────────────────────────┴───────────────┐
     │  RENDER THREAD (Python)            src/sprigcast/render/  │
     │  engine.py: runs the leaves (sources/), hands pictures    │
     │  and a frozen snapshot to the C++ engine                  │
     └──────────────┬───────────────────────────────────────────┘
                    │ sprigcore.py  ⇄  sprigcore.h  (the only door)
     ┌──────────────▼───────────────────────────────────────────┐
     │  C++ ENGINE (sprigcore)            native/core/src/       │
     │  compositor (draws canvases), transitions, mixer (sound), │
     │  media player, capture, writer (encode → file / RTMP)     │
     └──────────────┬───────────────────────────────────────────┘
                    ▼
       Recordings (MKV/MP4) · Streams (Twitch, YouTube, Kick, TikTok…) · Clips · SprigCast Camera
```

### How a frame gets from your camera to Twitch

1. **A leaf makes a picture.** Each kind of leaf is a class in `src/sprigcast/sources/` (for example
   `sources/camera.py` for webcams and capture cards). Many now hand their pictures straight to the C++ engine.
2. **The engine draws the canvas.** The C++ compositor (`native/core/src/compositor.cpp` on Windows,
   `gl_compositor.cpp` on Mac and Linux) places every leaf of the bloom that's on air, with its position, crop,
   filters and looks, onto the horizontal and vertical canvases. It works from a frozen copy of the garden
   (`render/native_snapshot.py` builds it), so it never has to read Python's objects mid-frame.
3. **The picture is shrunk and converted for the encoder.** `nv12.cpp` turns each canvas into the format
   encoders want (NV12) at the output size (for example 1280×720).
4. **The encoder compresses it.** NVENC (NVIDIA), AMF (AMD), Quick Sync (Intel), VideoToolbox (Mac), VA-API
   (Linux) or x264 on the CPU. `native/core/src/writer.cpp` does this; `output/recorder.py` and
   `output/stream.py` start and stop it and choose the settings.
5. **It goes out.** To a file (recording), to an RTMP server (stream), into the replay buffer (clips), or to
   SprigCast Camera (virtual webcam).

### How sound flows

Microphones, desktop sound and app sound are leaves too (`sources/audio.py` on Windows, `sources/pulse.py` on
Linux, `sources/avfoundation.py` and `sources/mac_desktop_sound.py` on Mac, `sources/app_audio.py` for one app's
sound). The C++ mixer (`native/core/src/mixer.cpp`, driven from `audio/native_mixer.py`) applies each sound's
volume and filters, sends it to the right tracks (Stream, Recording, Voice, Clips) and to your headphones
(monitoring), and hands the mix to the writer.

### How a click in the window reaches the engine

Take "switch to the BRB bloom" as an example:

1. You click the BRB tile. `app/live_panel.py` draws the tile and tells the main window.
2. `app/main_window.py` changes the garden in memory (`self.collection`, a `SceneCollection`).
3. It calls `self._changed()`, which (a) sends the change to the render thread with `self.engine.send(...)`
   (`SwitchBlooms` for a plain switch, `ReplaceCollection` for anything bigger, `UpdateSourceSettings` for a
   leaf's settings), and (b) saves the garden two seconds later on a worker thread (`_save_soon`).
4. The render thread (`render/engine.py`) picks up the message at the start of its next tick, and
   `render/native_bridge.py` passes the new snapshot to the C++ engine.
5. Going the other way, `MainWindow._poll_engine` reads the engine's messages (frame rate, sound levels,
   errors) a few times a second and updates the screen.

The messages themselves are small classes in `src/sprigcast/core/events.py`.

---

## 3. A tour of the folders

```
sprigcast/
├── src/sprigcast/        All the Python code (the app)
│   ├── app/              The window: screens, pop-ups, menus, Settings, theme   ← most everyday edits
│   ├── core/             The garden's data model and shared helpers (no Qt here)
│   ├── render/           The render thread, Python compositor, bridge to the C++ engine
│   ├── sources/          Built-in leaf kinds (camera, capture, image, text, media, sound…)
│   ├── audio/            Sound mixing, monitoring, App Split
│   ├── output/           Recording, streaming, clips, virtual camera, sign-ins, stream keys
│   ├── chat/             Reading chat and events from Twitch, YouTube, Kick
│   ├── control/          The Control API for Stream Deck, Streamer.bot and other apps
│   ├── scripting/        Seeds (small scripts)
│   ├── store/            Plugin store plugins, one file each (+ their pictures in assets/)
│   ├── tools/            Command-line helpers (check, test stream, memory check, translations)
│   ├── data/             Shipped files: first garden, fonts, logos, translations (lang/)
│   └── sprigcore.py      The Python side of the door to the C++ engine
├── native/               All the C++ code
│   ├── core/             The engine (sprigcore). src/ = code, include/sprigcore.h = the door, tests/
│   ├── captions/         The captions helper program (whisper.cpp, speech to text)
│   ├── camera/           SprigCast Camera on Windows (virtual webcam)
│   ├── vsthost/          Runs VST sound plugins in their own program
│   ├── launcher/         SprigCast.exe, which starts the app on Windows
│   └── third_party/      Other people's headers (FFmpeg, Khronos). Don't edit.
├── tests/                Automatic checks, one test_<topic>.py per topic (434 files)
├── packaging/            Scripts that make the Windows installer, Mac .dmg and Linux download
├── .github/workflows/    Jobs GitHub runs: tests on pull requests, installers for builds
├── integrations/         Stream Deck plugin, Twitch extension, small web helpers
├── docs/                 Guides (this one, the user guide, plugin guide, Control API…)
├── brand/                Logos and art
└── pyproject.toml        The Python project: name, version, libraries it needs
```

### The files you'll open most

| File | What's in it |
| --- | --- |
| `app/main.py` | Start-up: logs, crash reports, safe mode, picks the engine, opens the main window. |
| `app/main_window.py` | The main window. Very big (over 11,000 lines, 600+ functions). Holds the menus, the links between screens, going live, recording, saving. Use your editor's search to jump to a function. |
| `app/live_stage.py` | The Live screen: stage, chat beside it, cards under it. |
| `app/live_panel.py` | The bloom tiles on Live. |
| `app/build_stage.py` | The Build screen: library on the left, canvas in the middle, Inside and inspector on the right. |
| `app/library.py` | Build's left list of blooms and sprigs. |
| `app/sound_card.py`, `app/sound_pop.py` | Live's Sound card and a sound's pop-up. |
| `app/settings_window.py` | The Settings window and its pages (General, Appearance, Stream, Recording, Audio, Video, Connections). |
| `app/theme.py` | Every colour, theme, button look and Light mode rule. |
| `app/icons.py`, `app/icon_pack.py` | The app's drawn icons. |
| `app/card.py`, `app/message.py` | The rounded pop-up card every small dialog uses, and yes/no messages. |
| `core/scene.py` | What a garden is made of, and saving/loading it as JSON. |
| `core/lang.py` | `tr()` and `tt()`, which every piece of on-screen text goes through. |
| `core/filters.py` | Every filter a leaf can have (colour, Background, sound filters…). |
| `render/engine.py` | The Python render thread. |
| `sprigcore.py` | Every Python call into the C++ engine. |

### Where SprigCast keeps things on a PC

- **Gardens** (your blooms and sprigs): `scenes.json` and `gardens/*.json` in SprigCast's settings folder
  (`core/gardens.py` explains the layout). Saved automatically two seconds after a change.
- **Settings** (theme, hotkeys, snapping…): Qt's settings store, under organisation "Slothbloom", app
  "SprigCast" (the Windows registry; a file on Mac and Linux). A safety copy is kept by
  `app/settings_keeper.py`.
- **Stream keys and passwords**: the system's password store, never in a garden file (`output/keys.py`,
  `control/secret_store.py`).
- **Logs**: `Documents\SprigCast\Logs` (`app/logbook.py`).

---

## 4. Common edits, step by step

Each recipe says where to look, what to change, and how to check it. A good habit for all of them: change one
thing, run the app, look at it, then move on.

### 4.1 Change some text the app shows

1. **Find it.** Search the whole `src/sprigcast` folder for the exact words you see on screen, in quotes, for
   example `"Go Live"`. In VS Code that is Edit → Find in Files (Ctrl+Shift+F).
2. You'll usually find it wrapped like `tr("Some text")` or `tt("Some Text")`.
   - `tr()` is for sentences and help text. It translates the text if another language is picked.
   - `tt()` is the same, but turns English into Title Case. It's for titles, tabs, labels, buttons and menu
     items (the Title Case rule).
3. **Change the words inside the quotes.** Keep any `{name}` placeholders, for example in
   `tr("Freeze for {seconds} s", seconds="5")` keep `{seconds}`.
4. **Translations.** Spanish and French live in `src/sprigcast/data/lang/es.json` and `fr.json`, as
   `"English": "translated"`. New English text simply shows in English until someone adds a translation, so
   nothing breaks. (Only English is switched on for now.)
5. **Check the tests.** Some tests look for exact text. Search `tests/` for the old words; if a test uses them,
   update it the same way. Then run that test (see 4.6).

### 4.2 Change a colour

All colours are in `src/sprigcast/app/theme.py`.

1. The top of the file lists the **dark** Night Canopy colours by job, each with a comment:
   `BG` (window background), `PANEL` (cards and docks), `TEXT`, `MUTED` (quiet text), `ACCENT` (green actions),
   `LIVE` (pink, only for Live and Recording), `WARN`, `BAD`, `BUTTON…` and so on.
2. **Light mode** colours are made from the dark ones automatically (`in_light`, `LIGHT_SURFACES`,
   `LIGHT_READS`), with checks that keep text readable. So change the dark colour and look at both modes.
3. **Other themes** (Moonlit Pond, Dusk Orchid…) are in `THEMES` and `palette()` further down.
4. Colours are written as `"#rrggbb"`. A colour picker website or VS Code's colour swatches help.
5. House rules to keep: pink only for Live/Recording; one colour per button job, never shared between jobs;
   strong contrast in both modes.
6. Prefer the named colour (`theme.ACCENT`) over a new `"#…"` in another file, so all themes follow it.
7. **Check:** run the app, look in Dark and Light (Settings → Look), then run the colour tests: `tests/test_button_contrast.py` and `tests/test_nature_theme.py`.

### 4.3 Add a simple on/off setting

The Snap setting is a good small example to copy. It touches three places:

1. **Show it** on a Settings page. In `app/settings_window.py`, search for `self.snap_on = Switch()`. That's
   where the switch is made, given a tooltip, set from the saved value, and added to the page with
   `sform.addRow(tt("Snap"), on_row)`. Add your own `Switch()` next to a similar one on the right page
   (`_general_page`, `_appearance_page`, `_video_page`…). Use a switch, not a tick box.
2. **Save it.** In the same file, the page's apply function writes the value, for example
   `_apply_general` does `settings.setValue("editing/snap_distance", ...)`. Add a line saving yours under a
   clear key, like `"general/my_feature"`.
3. **Use it** wherever it matters: `QSettings().value("general/my_feature", False, type=bool)` reads it
   (see `app/preview.py`, which reads the snap values this way).
4. **Search.** Settings' search box lists entries from `searchable()` in `settings_window.py`; add yours there
   so people can find it.
5. **Check:** open Settings, flip it, press Apply, close and reopen SprigCast, and make sure it stuck.

A setting that belongs to a garden (it should change when you switch garden) goes in `core/scene.py` as a
field on `SceneCollection` or one of its parts instead, with a default value so older gardens still load.

### 4.4 Change a pop-up or layout

1. Find the pop-up's file in [CODE-MAP.md](CODE-MAP.md) (search for its title). Most are named for what they
   show: `camera_dialog.py`, `place_dialog.py`, `sound_pop.py`, `text_leaf_dialog.py`…
2. Pop-ups are built from Qt **layouts**: `QVBoxLayout` stacks things top to bottom, `QHBoxLayout` side by
   side, `QFormLayout` makes label/field rows, `QGridLayout` makes a grid. Moving a line that says
   `layout.addWidget(something)` up or down moves that thing on screen.
3. Spacing: `setSpacing(…)` between items, `setContentsMargins(left, top, right, bottom)` around the edge.
4. Most pop-ups are rounded cards from `app/card.py`; keep using it so they all match.
5. **Check:** open the pop-up in Dark and Light, on a small window too (the UI must fit small screens).

### 4.5 Add a plugin (a new kind of leaf)

The full guide is [plugins.md](plugins.md). The short version:

1. Look at a small store plugin first, for example `store/local_time.py` or `store/name_tag.py`.
2. A plugin is one Python file with a `PLUGIN = {...}` dict at the top (name, version, what it adds) and a class
   that inherits `Source` and is marked `@register("my_kind")`. `defaults = {...}` lists its settings; the
   settings form is built from them.
3. Store plugins go in `src/sprigcast/store/`; your own test plugins can go in the plugins folder
   (Tools → Plugins → Plugin Store → Open plugins folder).
4. Keep it light: draw only when something changes, never do slow work on the window's thread.

### 4.6 Run the app and the tests from the source code

You need [uv](https://docs.astral.sh/uv/) installed once (the README says how). Then, in a terminal opened in
the `sprigcast` folder:

| What | Command |
| --- | --- |
| Install or update the libraries | `uv sync` |
| Run SprigCast from your copy of the code | `uv run sprigcast` |
| Run one topic's tests | `uv run pytest tests/test_button_contrast.py` |
| Run tests whose name mentions a word | `uv run pytest tests -k snap` |
| Check the PC can encode | `uv run sprigcast-check` |

Running from source uses the Python engine unless the C++ engine has been built on that PC; that's normal and
fine for checking screens and text. The full test suite is big, so run the tests for the area you changed;
GitHub runs everything again on every pull request.

### 4.7 Getting a change into a build

Builds (the installers testers download) are made on GitHub, not on your PC, by the workflows in
`.github/workflows/`. The usual path is:

1. Make your change on a **branch** (never straight on `main`), for example with GitHub Desktop, or with the
   pencil "edit" button on github.com and "Create a new branch" when you save.
2. Open a **pull request**. GitHub runs the tests on it automatically; a green tick means they passed.
3. **Merge** it when the tests are green.
4. Ask for a build. The release office (Pollen) makes test builds and releases from `main`.

### 4.8 If something breaks

- **The app won't start after an edit:** look at the last lines of today's log in `Documents\SprigCast\Logs`,
  or run `uv run sprigcast` in a terminal, which prints the error and the file and line it came from.
- **A Python error** names a file and line number at the bottom of the message. Open that line; the mistake is
  usually there or just above (a missing bracket, quote or comma, or wrong indentation).
- **Undo:** in GitHub Desktop, right-click the changed file → Discard changes puts it back as it was.
- **Safe mode** (`uv run sprigcast --safe-mode`) starts without plugins and web panels, which helps
  tell a plugin or engine problem from a window problem.

---

## 5. Things to know before changing code

These rules came from real problems on real PCs. Each one has a story in the code comments.

- **Never make the window wait.** Anything slow (files, network, scanning devices) goes on a worker thread
  (`core/workers.py`) or a helper program. A pause on the window's thread freezes the whole app.
- **Never make the engine wait for Python.** No Python runs per frame; the C++ engine works from its own copy.
- **Keep it light.** Every feature must stay cheap on old PCs (a 4 GB, 2-core laptop is a real tester).
- **Old gardens must still open.** When you add a field to `core/scene.py`, give it a default.
- **No personal data in logs.** Log lines go through `core/privacy.py`'s scrubber.
- **No OBS code.** SprigCast is GPL and open source, but nothing is copied from OBS; ideas only.
- **Three systems.** Windows, Mac and Linux all run this code. Files ending in `_mac`, `_x11`, `wayland`,
  `pulse` or `linux` are for one system; `core/systems.py` says which system you're on.
- **The old Python engine is on its way out** (user, 2026-12-30): don't build anything new on it.
- **Comments explain why.** Many comments name the date and the PC test that led to a choice. Leave those in
  when you change nearby code; they stop the same mistake happening twice.

---

## 6. The C++ engine in one page

Only needed if you want to change how frames or sound are processed. Read
[native-engine.md](native-engine.md) for everything.

| File (in `native/core/src/`) | Job |
| --- | --- |
| `sprigcore.cpp`, `base.cpp` | The front door: start-up, the log queue, errors, graphics devices. |
| `engine.cpp` / `gl_engine.cpp` | The frame loop (Windows / Mac and Linux): wakes every frame and draws. |
| `compositor.cpp` / `gl_compositor.cpp` | Draws each canvas from the snapshot. `compose_math.h` is the shared maths. |
| `transition.cpp` / `gl_transition.cpp`, `move.cpp` | Transitions between blooms. |
| `media.cpp`, `nv12_source.cpp` | Video, GIF and sound files. |
| `capture_wgc.cpp`, `camera_reader.cpp` | Screen, window and game capture, and cameras (Windows). |
| `mixer.cpp`, `capture.cpp`, `playback.cpp` | Sound: mixing, capture devices, headphones. |
| `voice_shift.h` | The voice changer: pitch and formants. |
| `nv12.cpp`, `writer.cpp` | Making encoder pictures, encoding, writing files and streams. |
| `segmenter.cpp`; `person_finder.cpp`, `gl_person.cpp` | The person finder behind the Background filter (remove, blur or replace the room): on the graphics card on Windows, on the processor on Macs and Linux. |
| `face_finder.cpp`; `face_draw.h`, `face_art.cpp` / `gl_face_draw.cpp` | Finding faces on a camera; drawing paint, live eyes and mouth, or the room over the person (Critter Faces). |
| `shader_*.h` | Small programs that run on the graphics card. |

The engine is built on GitHub (`.github/workflows/core.yml` and the build workflows); building it yourself needs
CMake and a C++ compiler, which `native-engine.md` explains.

---

## 7. Where to go next

- [CODE-MAP.md](CODE-MAP.md): every file, one line each.
- [plugins.md](plugins.md): writing plugins.
- [seeds.md](seeds.md): writing Seeds (scripts).
- [control-api.md](control-api.md): the Control API for Stream Deck, Streamer.bot and other apps.
- [native-engine.md](native-engine.md): the C++ engine.
- [user-guide.md](user-guide.md): how the app is used, from a streamer's side.
