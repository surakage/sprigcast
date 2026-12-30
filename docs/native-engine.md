# The native engine

SprigCast's engine is moving from Python to C++, one part at a time. Everything that touches frames or sound
moves into `sprigcore.dll` (`native/core`) and runs on the engine's own threads. Python keeps the screens,
settings, plugins, Gardens and Paths import and the Control API, and only sends the engine commands. It is the
same split as OBS: libobs in C and C++, the Qt screens on top.

Why: Python runs one piece of Python at a time (the GIL), so rendering, encoding, sound, the screens and plugins
all take turns on one lock. Most of the hard stalls (QPainter in plugins, the process scan at start, #459's
switch interval, the heavy-run read-backs) were that lock. In the engine, a slow screen or plugin can't drop a
frame.

## Rules

- **Our own code.** The engine is SprigCast's own Python converted to C++. OBS is studied for ideas only; no OBS
  code is copied, and SprigCast is not an OBS clone.
- **Frozen snapshots.** The engine draws from its own copy of what is shown (`render/native_snapshot.py` builds it
  on each change), never from Python's live objects, so no Python lock is held per frame.
- **Crash gates.** Every exported function catches C++ exceptions and, built with `/EHa`, Windows faults. A device
  that faulted is shut off (`SC_ERR_FAULTED`), a lost graphics card answers `SC_ERR_DEVICE_LOST`, and Python
  makes a new device; the app goes on. Each later phase adds its own gates (thread guards, watchdogs, helper
  processes, encoder fallback); see the plan.
- **The engine never waits on Python.** It never calls into Python. Its log lines wait in a queue that
  `sprigcore.drain_log()` moves into SprigCast's log.
- **No frames or sound cross into Python** on the frame path. Reading a canvas back is for tests and screenshots
  only.
- **One C interface**, `native/core/include/sprigcore.h`, reached only from `src/sprigcast/sprigcore.py` with
  ctypes (which lets go of the GIL for each call). Every function returns `SC_OK` or an error code, with
  `sc_last_error()` saying what went wrong. No C++ exception crosses it. Bump `SC_INTERFACE_VERSION` and
  `sprigcore.INTERFACE_VERSION` together when it changes.
- **The app always works.** Each part that moves has an old and a new path. The native engine is the default on
  Windows with a graphics driver (with only the software renderer too, on the CPU, since 2026-12-30: 720p at 30 fps took 2 to 3 of 4 cores on
  GitHub's machines, 1080p repeated a third of its pictures, and the Python engine could not keep up there at all;
  `SPRIGCAST_PYTHON_ON_SOFTWARE_GL=1` goes back); `SPRIGCAST_ENGINE=python`, safe mode (asked for after SprigCast didn't close properly, or
  `--safe-mode`), a missing DLL or an older one means the Python engine for that start. While it runs, a faulted
  or stuck engine hands drawing back to Python by itself. The Python path for a part is deleted only after the
  native one passes its PC tests.
- **The backup waits.** Beside a working engine, Python's compositor (`render/compositor.py` `LateCompositor`) opens
  OpenGL only when it first has something to draw: the engine failed, or a picture only Python can make was asked for.
  The log then says "Python's drawing started". `SPRIGCAST_BACKUP_ENGINE_AT_START=1` opens it at every start.
- **Spare copies are small.** The engine keeps every still picture for a lost graphics card, with runs of the same
  pixel kept as one (`still_pack.h`; `SPRIGCAST_STILLS_UNPACKED=1` keeps them whole). A plugin with nothing to show
  sends one see-through dot at its size, not a whole empty picture (`native_bridge.CLEAR_DOT`).
- **Off screen, pictures rest.** A plugin that comes back with the picture it had (`Source.keeps_picture`) gives up the
  engine's spare copy when it goes to sleep, and its picture on the card a minute later; a small packed copy brings it
  back (`sc_engine_source_rest`). `SPRIGCAST_KEEP_ASLEEP_PICTURES=1` keeps everything, as before.
- **Sprigs' pictures go with them.** A sprig is drawn to a picture as big as its canvas (8 MB at 1080p). One that no
  bloom has shown for 30 seconds gives it back, and is drawn afresh the next time (`sc::parts_rest`, both engines).
  `SPRIGCAST_SPRIGS_KEPT_S` sets the seconds; 999999 keeps them.
- **Windows: the driver gives its share back too.** The graphics driver keeps the memory of pictures let go. Once the
  engine holds 32 MB less than it did, and nothing is live or recording, it asks for it back (`card_tidy.h`,
  `IDXGIDevice3::Trim`). `SPRIGCAST_CARD_TIDY_MB` sets how much less; 999999 never asks.
- **The window's previews are plain copies.** Each preview picture is kept as Qt draws it (BGRA, `sc_preview_keep`), only
  the box that changed is painted, and a picture with nothing see-through has no checkerboard under it.
  `SPRIGCAST_OLD_PREVIEW_PAINT=1` hands Qt the RGBA picture whole, as before.
- **Old PCs first.** Direct3D 11 at feature level 10.0 or better, no runtime to install (static C runtime), and
  every part checked on the AMD E2-7110 and the 2013 all-in-one as well as the main PC.
- **Safety nets.** Warnings are errors, every check also runs under AddressSanitizer in CI, Release builds keep a
  `.pdb` (CI artifact) so crash dumps (`app/crash_dump.py`) name engine functions.

## Building and checking

```
cmake -S native/core -B build/core -A x64
cmake --build build/core --config Release
ctest --test-dir build/core -C Release --output-on-failure
set SPRIGCAST_CORE_DLL=%CD%\build\core\Release\sprigcore.dll
uv run pytest tests/test_sprigcore.py
```

`tests/test_native_compositor.py` draws the cases in `tests/native_cases.py` with the engine and compares them
with `tests/native_golden/`, today's compositor's drawing of the same cases. If a change to
`render/compositor.py` is meant, remake those pictures with `python tests/native_cases.py` and change the engine's
shader (`native/core/src/shader_compositor.h`) to match.

Every shader lives in its own `native/core/src/shader_*.h` and is compiled when the engine is built
(`native/core/tools/shader_bake.cpp` writes `baked_shaders.h`), so nothing is compiled while SprigCast runs: one
compiled at run time held a frame 3.4 s on the CI runner. A shader whose source no longer matches what was baked
is compiled at run time, off the frame thread where it can be (`warm_shaders`).
That thread runs calm (`thread_calm.h`: below normal, and EcoQoS so Windows can put it on an efficient core;
the utility QoS class on a Mac; a nicer thread on Linux). Only native threads whose work can wait are calmed: never
the frame, sound, writer or watchdog threads, and never a Python thread (it holds Python's lock, so a calm one
would hold up everything waiting for it). `SPRIGCAST_NO_CALM_THREADS=1` leaves them all as they are.
A look's own shader (the Prism plugin, `sc_shader_set` / `sc_engine_shader_set`) is compiled once and kept in the
app's `Shader cache` folder (`shader_cache.h`; sprigcore.py sets `SPRIGCAST_SHADER_CACHE`): later starts read it
back instead of compiling it again. Each file holds the text and compiler it was made from; at most 256 files.
`SPRIGCAST_NO_SHADER_CACHE=1` compiles every time. (OpenGL drivers keep their own shader caches.)

The checks draw with Windows' software renderer (WARP), so they give the same answer on every PC and in CI
(`.github/workflows/core.yml`). The installer build puts the DLL in `sprigcast\engine\`.

## The frame loop (`sc_engine_*`)

The engine draws on its own thread, paced by a high-resolution timer (Windows 10 1803+, else a 1 ms system
tick). Python's calls only copy work into a queue (pictures, looks, shapes, the snapshot, canvas sizes, previews);
the frame thread takes the whole queue at the start of a frame, so Python never waits on the graphics card and the
frame thread never waits on Python. A source uploaded twice before a frame only sends the newest picture. A frame
that runs long skips the frame times it missed (counted as `late`) instead of queueing them. With no canvases and
no previews the thread sleeps.

**Only what shows is drawn.** A canvas whose bloom has nothing that changed or moves by itself keeps its last
picture (drawn again once a second). In a bloom where something moves, the items under a picture that covers the
whole canvas with no see-through pixel aren't drawn: a camera, capture card or video (YUV, RGB, BGRX) placed over
everything, upright and uncut, with only colour filters (no fade, key, opacity, shape, blur or move). A full-screen
game over a background picture and its frames costs one picture's drawing, not three (both engines;
`compose_math.h` `covers_target`, `keeps_opaque`). The log says so once; `SPRIGCAST_NO_HIDDEN_SKIP=1` draws
everything. An item's look (its shader) that reads no time or random numbers is drawn again only when its picture
changes or something changes for every item (a new snapshot, look, shape or shader); otherwise the last frame's
shaded picture is used (`sc::shade_still`, both engines). `SPRIGCAST_NO_SHADE_REUSE=1` draws it every frame.
A picture drawn bigger than it is is read through a sharper curve (Catmull-Rom in five samples: `fine_at` in the
shaders, all engines; `sc::drawn_bigger` decides), so it doesn't turn soft; at its own size or smaller it is read as
always. `SPRIGCAST_SOFT_SCALING=1` turns that off.
A sprig's own picture is drawn once a frame whichever canvases show it, and kept from frame to frame while nothing
in it (its sprigs too) changed or moves by itself (`sc::part_still`). `SPRIGCAST_NO_PART_REUSE=1` draws it for each
canvas every frame.
A canvas on which only some items changed is drawn again only there (`redraw.h`, `sc::cuts_since`): the boxes around
them, joined so none lies over another, are cleared and every item is drawn cut to them, so the picture comes out pixel
for pixel as a whole drawing would. It is drawn whole when something can't be placed (a turn, a spin, a move), a
picture came, went or changed size, everything changed (a new snapshot), the boxes cover most of it, after a
transition, and once a second all the same. On Windows the graphics driver must have Direct3D 11.1's `ClearView`
(Windows 8 on). Apple chip Macs always draw all of it: a cut picture came out wrong on Apple's renderer
(`cuts_right_here`; `SPRIGCAST_WHOLE_REDRAWS=0` cuts there too, to measure it). `SPRIGCAST_WHOLE_REDRAWS=1` always
draws all of it.
A plugin's picture drawn from a list of pieces (`core/drawn.py`), often as big as the canvas (Chat Walkers), counts only
where its pieces changed: each list is compared with the one drawn before it (`compose_math.h` `sc::list_cuts`), its own
picture is drawn again only there, and so are the canvases that show it with no filters on it. A list that draws on
faces counts whole. `SPRIGCAST_WHOLE_LISTS=1` counts every new list whole.
Each frame a writer takes comes with where the canvas changed since its last one (`sc::canvas_moved`, boxes around
items with a new picture or that move by themselves, `sc::writer_regions`): x264, x265, NVENC and Quick Sync spend
their bits there. A switch, a transition, a new snapshot, a spin or tilt, or more than 32 boxes gives no hint.
`SPRIGCAST_NO_MOVING_REGIONS=1` never tells.

**This PC's speed** (`sc_speed_test_run`, Python `sprigcore.speed_test()`, `speed_test.cpp`): a typical bloom (a
background, a 720p camera, two see-through overlays) drawn on a device of its own, the same with a blurred camera, the
canvas made NV12 and read back, and the CPU packing a 1080p NV12 picture, each in ms, and a log line. Takes a second
or so: for Optimize, never on the window's thread or while live.
**Battery and heat** (`power.h`, `power.cpp`, `power_mac.mm`): looked at every 10 s. On battery (Windows' power
status, a Mac's power source, Linux's `/sys/class/power_supply`), previews show at most 30 pictures a second; while
a Mac says it is getting hot (thermal state serious or critical), at most 15. The stream and recording never change.
The log says each change. Stats: `preview_cap_fps` is the cap whatever the reason, `budget_step` only the frame
budget's own (so a cap with step 0 is power). `SPRIGCAST_NO_POWER_SAVE=1` turns it off.

**Small PCs** (`memory_cap.h`): on a PC with at most 6 GB of memory (Mike's E2-7110 has 4 GB, shared with its
graphics chip) the engine keeps less in hand: 8 spare picture buffers and 32 MB of them (not 16 and 96 MB), two
pictures decoded ahead of a video (not three), a held-back camera at most 64 MB, and at most 16 pictures kept through
a look. Nothing shown changes; the log says so once. `SPRIGCAST_SMALL_MEMORY=1` forces it, `SPRIGCAST_NO_MEMORY_CAP=1`
turns it off.

Previews are swap chains on the windows Python gives (flip model where Windows has it), drawn fitted with bars
and shown without waiting: a window that isn't ready skips that frame. `max_fps` lowers a preview's rate.

Crash gates in the loop: a C++ exception, an access violation or a lost graphics card in a frame drops that
device; the next frame builds a new one and hands it back everything kept (pictures uploaded with
`SC_UPLOAD_KEEP`, looks, shapes, the snapshot; video sends its next frame anyway). More than five rebuilds in a
minute, or no device after ten tries, and the engine stops and reports `faulted`, for Python to switch to its own
engine. A watchdog thread reports `hung` while one frame has taken more than 2 s. `sc_engine_debug_fault`
triggers each of these in the checks.

To try the gates on a real PC, start SprigCast with `SPRIGCAST_ENGINE_FAULT` set as well (never in normal use):
`kind@seconds` items separated by commas, each optionally `xN` to repeat. `3@60` loses the graphics card a minute
in (expect "rebuilding the device" then "the device is rebuilt" in the log, and the picture back within a
moment); `2@60` is an access violation; `4@60` a stuck frame (the log says so, then that it is going again);
`1@60x7` faults seven times running, so the engine stops and is started again.
Recordings and streams should carry on through all of them.

An engine that stopped is started again by itself (`render/native_again.py`): the old one is closed and a new one made
on a thread of their own, then the render thread takes it over (`Engine._engine_again`) with the newest picture of every
source. The canvas stands still meanwhile, about 0.2 s, and recordings and streams repeat the last frame; when it takes
longer than 1.5 s the Python compositor draws until it is there. Up to five times in ten minutes, each after a longer
wait, and at most twice after a frame that never ended (that engine can't be closed). After that Python draws until
SprigCast is restarted. `SPRIGCAST_NO_ENGINE_RESTART=1` never starts it again.

**A card that is behind.** Nothing in the frame waits on the graphics card, so the frame thread could hand a
slow card more work than it finishes. Each drawn frame ends with a mark (an event query); when work handed over
0.1 s ago still isn't done, the next frames draw nothing new (no canvas, copy, output frame or preview), only
collect finished copies, until the card has caught up. After 2 s one frame is drawn all the same. Held frames count
as late in the stats, and the log says "the graphics card is behind: N of the last M frames weren't drawn" every
10 s while it lasts. Before this a Radeon R2 at 100% got so far behind that a stream had no frame for 64 s
(2026-11-27).

To try SprigCast.exe's own crash guard, which catches what nothing else does, start it with
`SPRIGCAST_CRASH_TEST=30` (an unguarded access violation on a thread of its own, 30 s in) or
`SPRIGCAST_CRASH_TEST=30,main` (on the window's thread). Expect a crash.log entry, a .dmp in the Logs folder
(its thread named `crash-test` for the first), the run ending within 15 s, and "closed unexpectedly" on the next start.

## In the app (the native engine)

render/native_bridge.py: the render thread hands every new source picture to the native engine too, and a
snapshot of what is on air (blooms and every sprig layout, as their Live state shows them) whenever that or the
filters change. The native engine draws the canvases and copies preview-sized pictures back without waiting on
the card (`sc_engine_canvas_watch` / `_take`); the screens show those, so Python's compositor no longer draws a
canvas only to show it. Transitions (fade, slide, swipe, wipe, leaf, bloom) run in the native engine on its own
clock (`sc_engine_canvas_transition`; the outgoing bloom is in the snapshot while one runs), drawn by a port of
the Python transition shader and pixel-checked against it (tests/native_golden/t_*.png).

Recordings and streams take their frames from the native engine too (`sc_engine_output_set` / `_take`): each
frame it scales the canvas to every output size wanted (up to four a canvas) and turns it into NV12, BT.709
limited range, with a port of the Python NV12 shader and its four scaling filters (pixel-checked,
tests/native_golden/nv12_*.png), and copies it back without waiting on the card. Finished frames wait in a short
queue, each stamped with the performance counter when it was drawn (Python's `time.perf_counter()`, the clock
recorders time frames by), so a late Python tick doesn't lose a frame: it hands on every frame that queued up.
Past four waiting frames the oldest is dropped and counted.

SprigCast's own NVENC takes its frames on the card instead (`SC_OUTPUT_SHARE`): while the native engine draws,
a recorder opens its NVENC session on the engine's Direct3D device (`sc_engine_device`, render/gpu_share.py
`native_device`) and its output is drawn straight into one of five NV12 textures (R8 and R8G8 views of the
texture's two planes), which the encoder's thread registers once, maps and encodes
(output/nvenc_d3d11.py `encode_texture`, as for the OpenGL hand-off). Nothing is copied back and nothing
waits: the frame thread only draws, and a texture is the encoder's until its frame is let go
(`sc_engine_output_give_back`); with every texture out the frame is missed and counted, never overwritten.
Fallbacks: a card that can't draw into NV12 textures, an encoder that won't open on the device or a frame it
refuses (the engine rebuilt its device since) all send that output through memory as above. Other encoders
(x264, AMF, QSV, FFmpeg's NVENC) take the frames from memory. The encoder session itself is still Python's
ctypes one; it moves into the engine with recording and streaming (phase 4).

Views something records (the virtual camera, Instant replay keeping a camera) are the engine's too: a view of
the bloom on air rides on that canvas's outputs (the same picture, transitions included), any other view is
drawn in a free canvas slot of its own (`view:<name>`, after the canvases; when none is free, Python draws it).

Move transitions are the engine's too (`sc_engine_canvas_move`, `move.cpp`): when one starts, Python lays both
blooms out as pieces (`render/move.py` flatten) and pairs them, and the bridge hands them over once, each with its
sprig's drawing or its filters. The engine then works out every frame on its own clock with the same arithmetic as
`move.frame` (`tests/test_native_move.py` checks them against each other) and draws the quads straight onto the
canvas. `SPRIGCAST_NO_NATIVE_MOVE=1` leaves them to Python.

Stinger transitions are the engine's too (`SC_TRANSITION_STINGER`): the clip's player is attached to the engine
under the clip's id, so the frame thread takes each picture straight from it and draws it over the change, cover
fitted to the canvas and swapping blooms at the cut point. A track matte clip shows its picture half and swaps
through its matte half, as Python's compositor does. `SPRIGCAST_NO_NATIVE_STINGER=1` leaves them to Python.

Resting ticks (`Engine._rests`): once the engine draws every canvas, takes its sources' pictures itself and hands
every frame to the writers itself (all outputs linked), the render thread's tick has nothing to do each frame.
After half a second like that (`REST_CALM_S`) a tick works only when a preview copy is due (30 a second, 15 with
Preview while live: Light), or every 70 ms (`REST_MAX_S`) with no preview shown; the ticks between return at
once. Anything asked ends the rest on the next tick: a command (a bloom switch, new settings), a new or removed
output, a hold, a screenshot, a recording pausing or going on (`engine.stir()`). A picture made in Python (text
that changed, a plugin's drawing), a frame that passes through Python, a transition, a fade, a waking bloom or
anything Python's compositor draws keeps every tick working. `SPRIGCAST_NO_REST=1`: every tick works, as before.

Source record's copy of the bloom on air without the left-out sources is a view of the engine's too
(`CLEAN_VIEW`, `Engine._native_views` / `_render_clean`): drawn in a canvas slot of its own, with its frames
handed straight to its writer. The bloom without those sources is kept as one object until the bloom or the list
changes, so no new snapshot is made each frame. With no slot free, or with `SPRIGCAST_NO_NATIVE_CLEAN=1`, Python's
compositor draws it as before. Build's edited bloom and the sprig open in Build are views of the engine's as well
(`STAGED_VIEW`, `PART_VIEW`) while a slot is free.

A picture of one source (`grab_source`) is a view of its own, also without its looks, with looks not applied yet,
or of a placed sprig on air. A screenshot that leaves something out draws the sprigs that hold it a second time,
for that view only (`snapshot_draws`, `without`); mid-transition it is the bloom being switched to.
`SPRIGCAST_NO_NATIVE_SHOTS=1`: Python's compositor draws these pictures.

Python's compositor still draws pictures of a sprig that isn't on air, full-size RGBA taps (a projector showing a view) and a canvas's outputs while it draws one of those (a frame older than one already handed on is never sent). If the native engine stops
(faulted), Python's compositor draws the previews and outputs again by itself.

## Video, GIF and sound files (`sc_media_*`)

With the switch on, a "Video or sound file" source is played by the engine (`native/core/src/media.cpp`): it is
`sources/media.py`'s player moved to C++ method for method (the same clock, read-ahead, loop, seek, speed, sleep
and wake rules, and the same packed 4:2:0 pictures, checked byte for byte against the Python player's). A thread
of the engine's own reads and decodes; `MediaSource` only passes controls on and hands the renderer and the mixer
what is ready. None of the decoding, packing, shrinking or resampling runs under Python's lock any more.

- **One FFmpeg.** The engine links no FFmpeg. It loads the libraries PyAV already brings (`site-packages/av.libs`)
  at run time and checks their major versions against the headers it was built with
  (`native/third_party/ffmpeg`, FFmpeg 9.0.2 for PyAV 19). If they can't be found or don't match, Python plays
  files as before and the log says why. When PyAV is updated to another FFmpeg, update those headers with it.
- **Crash gate.** A fault while reading or decoding (FFmpeg or our code) ends that file: its status becomes
  "can't play: the decoder faulted", the log says so, and SprigCast goes on. The Python player has no such gate.
  A file whose sound has no decoder plays silent instead of not at all.
- **Straight to the compositor.** While the engine also draws the canvases, a video's source is attached to its
  player (`sc_engine_source_media`): each frame the frame thread takes the picture due from the player itself and
  sends it to the card, so pictures go from the decoder thread to the screen without touching Python or its lock,
  at the engine's own frame times. Python's render thread asks for a picture only on ticks where its own
  compositor still draws something (a screenshot, Build's edited bloom); each taker remembers the
  picture it took last, so whoever starts looking gets the one on screen at once. A sleeping or frozen source is
  detached and keeps the picture it has. The engine holds the player for as long as it is attached, so a source
  closing its player first is safe.
- **Stinger clips.** A stinger transition's clip is played by the same player (`render/stinger.py`
  `NativeStinger`): asked for RGBA pictures with straight alpha, shrunk to fit the canvas while decoding
  (`sc_media_set_picture`), which is what the transition draws. The engine takes those pictures from the player
  itself; Python only starts the clip's clock. It waits paused with its first pictures decoded
  and starts its clock with the transition's first frame, so picture and sound stay in step. A clip that can't be
  played, or faults the decoder, falls back to a fade as before.
- **Instant replay.** The replay itself plays through the same player (`store/instant_replay.py`
  `NativePlayer`): B, G, R, A pictures fitted to the replay's box, from where the kept seconds start, at the
  replay's speed with its sound slowed to match. The wipes, the badge and the progress line are still drawn in
  Python on the picture it hands over.
- **Decoding on the graphics card.** A source with `hw_decode` is played by the engine too (`sc_media_set_decode`):
  its decoder decodes on the card through one Direct3D 11 device shared by every such player, and each picture
  is copied to memory as NV12 and packed as usual. A see-through WebM (libvpx), a codec the card lacks, or a PC
  without it decodes on the CPU, and the log says so once. Turning it on or off reopens the file with the other
  decoder.
- **Pictures stay on the card (zero-copy step 2).** The engine gives its own Direct3D device to the players
  (`sc::media_card`, made with video support where the card has it), so a `hw_decode` video decodes on it and,
  while only the engine takes its pictures, each one stays in the decoder's texture: `media_due` hands the
  texture slice to `sc::source_nv12`, which copies it on the card. No picture crosses memory. The decoder keeps
  `AHEAD_FRAMES + 3` spare surfaces for pictures waiting to be shown. Memory again, picture by picture, when
  Python asks for the same video (a projector) within a second (the one on screen is copied for it once), after a device rebuild until the file reopens
  on the new device, for odd sizes, and for good if the engine can't take a picture on the card (logged once).
- **NV12 sources (`SC_FMT_NV12`, `native/core/src/nv12_source.cpp`).** The compositor takes NV12 pictures:
  copied onto the card as NV12 and repacked there by a small shader into its I420 layout, line for line what an
  I420 upload of the same picture gives. A card that can't read NV12 textures in shaders gets them repacked in
  memory instead (logged once). `sc::source_nv12` takes a texture already on the card (a slice of a decoder's
  texture array): how the card's decoder hands pictures over.
- **Browser pages (`sc_engine_source_shared`).** A page runs in the browser helper process and writes its
  pictures into a shared memory block (`app/browser_helper.py` `FrameSlot`: two slots and a counter). On the
  native engine the frame thread opens that block itself and copies each new picture straight onto the card, so
  a page's pictures never pass through Python (`BrowserSource.engine_player` gives the block's name, and
  `engine_tick` only notes the first paint and the sound status). A picture overwritten while it was copied is
  taken again the next frame; a device rebuild takes the newest again. Pages drawn in SprigCast's own process
  (`SPRIGCAST_BROWSER_IN_PROCESS`) go through Python as before.
  A frozen page (Snap's freeze) keeps its block, held (`sc_engine_source_shared_hold`, interface 29): the frame
  thread still takes each picture so the helper never waits on it, but the source keeps its frozen one. Letting
  the block go instead left a page on the card waiting, and it made its texture again every 3 s (PC, 2026-11-18).
- **Browser pages on the card (`native/core/src/page_texture.cpp`, `app/browser_quick.py`).** With the native
  engine, SprigCast starts the helper with the engine's card (`SPRIGCAST_BROWSER_CARD`, its LUID from
  `sc_d3d_device_luid`; `NativeCanvases` tells `sources/browser.use_card`, and a helper already running starts
  again with the same pages). The helper then draws each page with Qt Quick on Direct3D 11 (`QuickPage`: a
  `WebEngineView` in a `QQuickRenderControl`) into a texture it makes on that card (`sc_page_target_*`), shared
  by name as `<block>-tex<n>` with a keyed mutex: key 0 the helper draws, key 1 a picture waits for the engine.
  The block's header says slot 2 ("on the card") and n; the engine's `sc::source_page` copies the picture on the
  card into the page's source (premultiplied). Chromium's picture never leaves the card. A resized page gets a
  new texture on the same device. While SprigCast reads a page itself (its own compositor, a projector),
  `RemoteHost.take` asks for memory pictures (`memory`, every 0.5 s) and the page writes them to the block as
  before for 2 s at a time. A page the engine stops taking for 1 s gets a new texture. If the card can't be used
  (no Qt Quick WebEngine, the texture can't be made, Qt Quick doesn't start on the device) the page is a widget
  page in memory, as before.
- **Checks:** `tests/test_native_media.py` plays real files made with PyAV: a video with sound, a GIF looping
  from memory, a see-through WebM, a sound file, seeking, pausing, speed, shrink, sleep and wake, broken and
  missing files, the crash gate, and (with the DLL) a video shown on an engine canvas with no picture sent by Python. The player needs no graphics card, so on Linux the test builds it alone
  with g++ and runs the same checks there; in CI they run against `sprigcore.dll`.

## Phase 4: recording and streaming (`native/core/src/writer.cpp`)

- **The writer (`sc_writer_*`, step 1).** A file or stream written by a thread of the engine's own: NV12
  pictures and 48 kHz stereo sound are queued (a picture that finds the queue full is dropped and counted), and
  the writer thread encodes them with any FFmpeg encoder (x264, NVENC, AMF, QSV), adds up to six AAC tracks,
  muxes and writes, never holding Python's lock. Opening, a stream's connecting included, happens on that
  thread; giving up interrupts FFmpeg's waiting. A fault inside FFmpeg ends that output (state "failed", with
  why), never the app. FFmpeg's table is shared with the player (`src/ffmpeg.h`); like the player the writer
  builds on Linux, so `tests/test_native_writer.py` writes and reads back real files there and in CI.
- **Recordings through the writer (step 2, `output/recorder.py` `uses_writer`).** On the native engine a
  recording to a file whose video isn't SprigCast's own NVENC (x264, AMF, Quick Sync, NVENC with B-frames or
  lookahead) is written by the engine's writer: the recorder's thread only hands each picture (NV12, converted on
  the card or from RGBA) and the sound over. Muxer options (MP4 in fragments), track titles and B-frames come
  with it (interface 17). The writer's counts become the recorder's (frames, drops, bytes, time writing); a full
  writer queue makes the recorder's own queue wait, so easing off and drops work as before. If the writer can't
  start, the recording goes through PyAV as before. Streams and replay buffers still go through PyAV.
  `SPRIGCAST_NO_WRITER=1` turns it off.
- **Outputs linked to a writer (step 3, `sc_engine_output_link`, interface 18).** Once such a recording's writer
  is open and Python's own frames for it are written, the render thread links the canvas's output to the writer
  (`render/native_bridge.py` `link_taps`): from then on the engine's frame thread hands every finished frame to
  the writer itself, numbered by when it was drawn exactly as the recorder numbers them (a draw a little late
  still gets the next number, spare draws of a faster canvas are skipped, a hole up to 5 s is filled with the
  next picture as one queue entry, `sc_writer_video_span`). No frame passes through Python and the recorder's
  thread only hands sound over. The writer never goes back in time (`SC_WRITER_LATE`), so Python and the engine
  can take turns: a stinger or move transition, a pause, the end of the recording or a fault unlinks it, and
  Python's frames go on after the last frame number the writer took. The engine holds a share of the writer, so
  a writer closed while linked just refuses frames and the link ends by itself. Other outputs of the same size
  still take the frames (the link keeps them queued). `SPRIGCAST_NO_LINK=1` turns linking off.
- **Frames on the card into the writer (step 4, interface 19).** A recording on SprigCast's own NVENC goes
  through the writer too: it opens on the engine's Direct3D 11 device (`sc_writer_config.d3d11_device`) with
  FFmpeg's NVENC taking D3D11 textures, and the canvas's on-card output is linked to it. The frame thread then
  hands each finished texture to the writer (`writer_feed_texture`): no copy through memory and no Python per
  frame. The texture goes back to the engine's pool once the encoder is done with it; the writer holds a
  reference to every texture it has seen until the encoder is closed, because NVENC remembers registered
  textures by pointer (the #521 crash). Only a writer on the card takes an on-card output, and only alone: a
  stream of the same size on SprigCast's own NVENC sharing it, a refused link or a rebuilt engine device
  (`Recorder.card_lost`) send the recording memory frames instead, which the writer copies up to its card. If
  the writer can't open there (no NVENC, the device mid-rebuild) the recording goes through PyAV with
  SprigCast's own NVENC as before. `SPRIGCAST_NO_CARD_WRITER=1` keeps those recordings in Python. 
- **An encoder that fails once starts again (interface 20).** If the writer's video encoder fails mid-file (a
  graphics driver reset, a lost card), the old encoder is flushed and let go of entirely (its frames on the card,
  their textures, its FFmpeg contexts) and a new one carries on from memory into the same file; the engine's link
  to the card ends and the recording takes memory frames (`sc_writer_stats.on_card` 0, `Recorder.card_lost`).
  Once per writer: a second failure ends the file cleanly (`recoveries`). Writing errors (disk full) never
  restart anything. `SPRIGCAST_WRITER_FAULT=20` (or `10,30`) fails the encoder at those pictures for tests;
  `tests/test_native_writer.py` runs it, also under AddressSanitizer locally.
- **Shared encoders on the writer: packets mode (step 5, interface 21).** Recordings that share a canvas's
  encoder with clips, clips themselves, Instant replay's buffer and every stream (`output/shared.py`
  `CanvasEncoder`, `output/shared_stream.py` `SharedStreamEncoder`, `output/replay.py` `ReplayBuffer`) are encoded
  by a writer in packets mode (`sc_writer_config.packets`): it encodes on its own thread, writes only a small NUT
  file with the streams and their codec headers as the encoders made them (a placeholder byte a stream so a
  demuxer opens it; read once for the templates that clip files and stream muxers copy), and hands every packet
  back (`sc_writer_packet_take`). Python keeps them for clips, writes the recording file and sends the streams
  exactly as it did PyAV's packets, so reconnects, delay, backlog skipping and clips borrowing the stream's encoder
  are unchanged. A keyframe asked for (a link joining, a file starting) goes to the next picture
  (`sc_writer_keyframe`); a stream's auto-pilot steers the bitrate (`sc_writer_set_bitrate`). Linking works as for
  recordings (memory or the card), so a stream's frames don't pass through Python either. With the native engine
  a lone stream gets a shared encoder too (`output/stream.py` `engine_encodes_streams`). If the video encoder fails
  once, the new one puts its codec headers in its keyframes, so the streams' muxers go on. `SPRIGCAST_NO_PACKET_WRITER=1`
  keeps these encoders in PyAV (and a lone stream on its own `Streamer`). Tests: `tests/test_packet_writer.py`
  runs the shared-encoder and stream tests on the writer.
- **The virtual camera fed by the engine (step 6, interface 22).** While an app watches SprigCast Camera, the
  render thread links the camera's output to its shared block (`sc_engine_output_link_camera`,
  `render/native_bridge.py` `link_taps`, `output/virtualcam.py` `VirtualCamera.link_camera`): the frame thread
  writes every frame into the block itself, in the middle of the size the app asked for with black around it, with
  the block's count odd while writing. The engine maps the block by name itself and unmaps it when the link ends,
  so the camera closing or Python letting go of its own view can never leave the engine writing into freed memory.
  A recording or stream sharing that output keeps it, and the camera then takes Python's frames as before.
  `SPRIGCAST_NO_LINK=1` turns it off with the other links.
- **Enhanced Broadcasting's qualities on writers (step 7).** With the native engine each quality of a Twitch
  Enhanced Broadcasting stream is a packets-mode writer (`output/enhanced_stream.py` `_TrackEncoder`): the engine
  makes its frames at that quality's size and links them to it, so no picture is converted or encoded in Python.
  In packets mode a writer keys the first picture at or past every keyint of the frame numbers, so all qualities
  key at the same instants (Twitch needs that). Python tags each keyframe with the broadcast metrics, puts the
  packets on the connection's clock (a reconnect starts from the next keyframe), lets them go while the network
  can't keep up and sends them; the sound is encoded as before. `SPRIGCAST_NO_PACKET_WRITER=1` keeps the old way.
- **Streams sent by the engine (interface 39, `sc_link_*`, `writer.cpp` `Link`).** A place that shares a
  packets-mode writer (every ordinary stream: `output/shared_stream.py` `StreamLink`) is connected, packed (FLV)
  and sent by a thread of the engine's own, straight from the writer's packets: no packet is queued, packed or
  sent under Python's lock, so a busy window can't hold up what goes out. The engine keeps `StreamLink`'s rules:
  a connection starts at a keyframe it asks for, with times from that keyframe; more than 4 s waiting skips
  pictures until under 2 s and a keyframe (alone on its writer it asks for one); a stream delay holds packets
  in the engine and `sc_link_finish` still sends them at the end. Python's link thread only reads the numbers
  ten times a second (status, health, auto bitrate) and decides when to try again; the reason a connect failed
  is still FFmpeg's own words. The packets are still handed to Python as well, for clips and a recording from
  the same encoder. Needs no graphics card, so it works with the old drawing engine's fallback too whenever
  the writer encodes. `SPRIGCAST_NO_NATIVE_LINK=1` sends from Python as before. Tests: `tests/test_native_writer.py`
  (the link alone), `tests/test_packet_writer.py` (through `StreamLink`).
- **Twitch Enhanced Broadcasting sent by the engine (interface 43, `sc_esend_*`, `writer.cpp` `ESend`).** The
  one connection that carries every quality was still packed and sent by a Python thread above normal priority
  (`output/eflv.py`): about 230 packets a second under Python's lock, and on the PC the window stopped
  answering for 371 ms beside it (2026-11-21). Now a thread of the engine's own does what `EnhancedIngest`
  did: FFmpeg's FLV muxer writes into memory, each classic H.264 tag of the main quality is rewritten as its
  Enhanced RTMP form, and the bytes go out through FFmpeg's RTMP protocol (`rtmp_enhanced_codecs=avc1`). Python
  still chooses each packet (`EnhancedStreamer._from_track`: the connection's clock, keyframe start, letting go
  when the network is behind, the broadcast metrics on keyframes) and encodes the sound, then hands each over
  with `sc_esend_packet`, which copies it and returns at once. `EnhancedStreamer._engine_session` reads the
  numbers and reconnects as before; a stream delay still waits in Python's `DelayLine`. The codec headers are
  copied from the qualities' writers when it opens. Needs no graphics card. `SPRIGCAST_NO_NATIVE_ESEND=1` keeps
  Python's sender. Still to move: the choosing and tagging of packets and the sound's encoding (the qualities
  other places borrow make that a step of its own). Tests: `tests/test_packet_writer.py` (what goes out is
  tag for tag what `eflv.py` makes of the same packets; the off switch; a connection that can't be made).
- **Recordings written by the engine (interface 40, `sc_file_*`, `writer.cpp` `File`).** A recording from a
  shared encoder (`output/shared.py` `FileTap`: the canvas encoder recordings and clips share, and a "Same as
  stream" recording) is packed and written by a thread of the engine's own from the writer's packets, with
  `FileTap`'s rules: it starts at a keyframe it asks for, pause and resume leave no hole, it splits into
  "part 2", "part 3" by time or size at a keyframe, chapter marks go into each part as it closes (and are
  handed back for MP4s made plain), and it ends just before a keyframe. A file that can't be written fails
  alone; one whose writer ends is still finished properly. Python's encoder thread only reads its numbers and
  parts (`_engine_file_turn`). `SPRIGCAST_NO_NATIVE_FILE=1` writes from Python (`PacketFile`) as before. Tests:
  `tests/test_native_writer.py` (the file alone), `tests/test_packet_writer.py` (through `FileTap`).
- **Clips kept by the engine (interface 41, `sc_writer_keep`, `sc_clip_*`).** The shared encoders' clip
  seconds (`ReplayBuffer` in `CanvasEncoder` and the streams' encoders) are kept by the writer itself, with the
  same rules: the last seconds from a video keyframe, the bytes in a ring file (in memory when it can't be
  written), sound never piling up before a first keyframe. A clip is taken at once (`sc_clip_snapshot`: a list,
  no bytes) and written by the engine on the saving thread (`sc_clip_write`), with the clips' sound track. With
  the streams sent (`sc_link`) and the recording written (`sc_file`) there too, nothing in Python takes the
  packets any more, so the writer stops queueing them (`sc_writer_hand_out`, decided each turn by
  `_python_wants_packets`): the encoder thread in Python only passes sound along and reads numbers. Enhanced
  Broadcasting's tracks still take theirs. `SPRIGCAST_NO_NATIVE_CLIPS=1` keeps clips in Python as before.
- Phase 4 is code-complete; next is the PC test of phases 1-4 on a build.

## Phase 5: sound (`native/core/src/mixer.cpp`, `capture.cpp`)

- **Mixer** (`sc_mixer_*`): one 48 kHz stereo mix, a block of 1024 samples at a time, on a clocked thread of the
  engine's own. It does the same mix as `audio/mixer.py`: mono, balance, delay, the fade of a sound per bloom,
  volume, ducking, the eight tracks, the clean track and the monitor mix. `audio/native_mixer.py` (`NativeMixer`)
  takes the same calls as Python's `Mixer`; `make_mixer` picks it with the switch on and logs "sound: mixed by the
  engine". Video and sound files go straight from their engine player into the mix. `SPRIGCAST_NO_NATIVE_MIXER=1`
  keeps Python's mixer.
- **Push to talk** (`sc_mixer_push_set`, `sc_mixer_push_key`): Tools → Sound's push to talk or push to mute
  on the mic is worked per block in the mixer: the key listener (`app/hotkeys.PushKey`, pynput) only says down or
  up, and the mixer holds a let-go for "Let go after" (`audio.push_release_ms`) and glides each change over one
  block. Python's mixer does the same when it mixes.
- **Windows ducking** (`sc_audio_windows_ducking`, `audio.windows_ducking_off`, on by default): each mic the engine
  opens asks Windows not to turn other apps down for it (`SetDuckingPreference`). A mic Python captures can't ask.
- **Capture** (`sc_capture_*`): a microphone or desktop sound with no Python-only filters, and no plugin listening to it, is
  read with WASAPI on a thread of its own and pushed straight into the mix. Windows converts the sound to 48 kHz
  stereo itself; if a driver refuses, the engine converts it. The capture finds its device again every 2 s, and a
  "Default" sound follows the Windows default. The device is matched by the name PortAudio lists. If the engine
  can't find the device within 4 s, Python captures it instead. `SPRIGCAST_NO_NATIVE_CAPTURE=1` keeps Python's
  capture. The device name `sprigcast-test-tone` makes a tone without a sound card, for checks
  (`tests/test_native_capture.py`, `core_tests.cpp`).
- **Filters** (`sc_mixer_source_filters`): gain, noise gate, compressor, limiter, invert polarity and ducking run
  in the engine, before mono, balance and delay, with the same numbers as `core/filters.py`
  (`tests/test_native_filters.py` checks them block by block). FFmpeg's filters (3-band equalizer, expander,
  upward compressor, noise suppression, low cut, de-esser) run there too, through PyAV's libavfilter
  (`sc_mixer_source_filters_text`, #817). A sound a plugin listens to keeps its whole chain in Python. New settings keep each filter's state.
  `SPRIGCAST_NO_NATIVE_FILTERS=1` runs every chain in Python.
  A sound's filters rest while nobody can hear it (muted, its blooms off air and faded out, push to talk closed),
  and after about 2 s of exact silence going in: either way their output would be silence. Heard again, they run
  from the next block, eased in over it (what a chain held from before isn't heard as a blip); after silence the
  first sound comes whole. `SPRIGCAST_NO_FILTER_REST=1` runs them always.
- **Voice changer** (`SC_FILTER_VOICE`, `src/voice_shift.h`): a voice's pitch and formants moved apart from each other,
  then an FFmpeg chain, then some of the original mixed back in, held back as long. Our own pitch-synchronous
  overlap-add: 32 ms of delay, under 1% of a core. It is for one voice, not music. A spectrum method (Signalsmith
  Stretch) was measured on the same speech: at 32 ms it lost the pitch of a deep voice, at 50 ms it still blurred it.
  Changes glide over a block; with nothing set it passes the sound through with no delay, so an "off" keeps the filter
  in the list. `sc_mixer_source_filters_latency` says how late a sound's filters are. Checked by
  `tests/test_native_voice.py`.
- **Sound into the writers** (`sc_mixer_tap_writer`, interface 42): an output the engine's writer encodes
  (recordings, the shared stream and clips encoder, Source record) gets its sound straight from the mixer's
  thread, with no thread of Python's between. Python's mixer thread asks the output (`Recorder.sound_writer`) once
  its writer is open, switches the output's tap over and tells it (`sound_from_engine`); the tap's blocks wait
  until the writer's thread has written what Python took before (`sc_mixer_tap_go`), so no block changes places.
  A pause or a stop leaves blocks out (`sc_mixer_tap_pause`), as `push_audio` did. An output recorded through
  PyAV, and a stream with its own encoder, are fed from Python as before. `SPRIGCAST_NO_NATIVE_SOUND=1` keeps
  every output fed from Python.
- **Playback** (`sc_playback_*`, `playback.cpp`): monitoring, and "Sound out" (the stream mix on a device such as a
  virtual cable), are played by a WASAPI thread of the engine's straight from the mix (`EngineMonitor` in
  `audio/native_mixer.py`, made by `make_monitor`). At most 120 ms waits, so it never drifts behind; when it runs
  dry the device gets silence until 20 ms is waiting again. It finds its device again every 2 s and follows the
  Windows default. If the engine can't open it, Python's `Monitor` plays it. `sprigcast-test-sink` plays nowhere,
  for checks (`tests/test_native_playback.py`, `core_tests.cpp`). `SPRIGCAST_NO_NATIVE_MONITOR=1` plays from Python.

## Phase 6: plugins drawn in the engine (`native/core/src/visual.cpp`)

- **Audio visualizer** (`sc_visual_*`): the store plugin's Analyser and Painter (`store/audio_visualizer.py`) in
  C++. A thread of its own hears one of the mixer's sounds through a tap (the stream track for "Everything", or one
  sound after its volume), runs the 2048-sample FFT and draws the 1280 x 400 picture at most 30 times a second; once
  silence has been drawn it draws nothing until there is sound again. The engine's frame thread takes the newest
  drawing itself (`sc_engine_source_visual`, through `Engine.attach_media`), so neither the sound nor the pictures
  pass through Python, and a sound a visualizer hears keeps its filters in the engine. The numbers follow NumPy's
  float32 and float64 steps: bands and wave match Python's within 1e-5, and bars, wave and line match pixel for
  pixel (`tests/test_native_visualizer.py`). `NativeMixer.visual` makes one and points it at its sound on every
  block (again when the sound comes back); it closes before the mixer. If its thread faults, or the engine can't
  make one, Python hears and draws it again. `SPRIGCAST_NO_NATIVE_VISUALIZER=1` draws it in Python.
- **Animations as lists of pictures** (`sc_engine_source_draws`, `core/drawn.py`): Snap's polaroid and the Death
  count's gravestone were painted with a QPainter every frame they moved (Snap's on the render thread, holding
  Python's lock all the while). With the native engine their `paint` draws into a `Drawn` instead: the same
  QPainter calls (save, translate, rotate, scale, opacity, clip, pictures, boxes, discs), but nothing is painted.
  Each picture (the art) goes to the card once, kept so it comes back after a rebuild; then each frame only says
  where each one goes (`Drawn.items`: its box, turn about its middle, crop and opacity, as snapshot items). The
  engine draws the list into the source's own picture once per new list, before any canvas uses it. Python's
  compositor gets the list painted (`Drawn.picture`), the same pixels the plugin painted before
  (`tests/test_native_drawn.py`). A picture uploaded for the source (the show is over) replaces the list and lets
  its art go; a source keeps at most 16 spare pictures (48 MB) beyond those its newest list uses.
  `Drawn` keeps its transform as six numbers (crossing into Qt for every point cost more than painting).
- **Chat's moving emotes** (`sources/chat.ChatBox.listed`): the box without them goes to the card once a message;
  15 times a second only the emotes that moved on are sent, each at its own size (`tests/test_chat_source.py`).
- **Now playing** (`store/now_playing.frame_listed`): the card's still part and its words are pictures made once
  per song; a sliding line is cut into thin upright slices on whole pixels, each with the opacity of the fade at
  the room's edges (the painted card faded them with a composition mask); the sound bars are two pieces of one
  rounded-bar picture each; only the time bar and times are painted, into a picture of their own size, when they
  change (a second's clock, half a pixel of bar). While it fades in or out it's painted as before
  (`tests/test_native_now_playing.py`).
- **PNGtuber** (`store/pngtuber.PngtuberSource._listed`): each frame of its pictures is art sent once; the bounce
  is only where it's drawn. A fade between pictures of the same shape (mouth, eyes) sends just the box where they
  differ, blended, with the rest of the picture drawn as four crops of the art around it; a fade between
  different shapes sends the blended box they cover together (`tests/test_native_pngtuber.py`).
- **Pond Cast** (`store/pond_cast.listed`): its painting code runs on a `drawn.Layered` instead of a QPainter: its
  pictures go into the list, and the shapes and words between them are painted on small see-through pictures in the
  same order. What holds still is a `part`, painted again only when what it shows changes.

## Phase 7: capture inside the engine (`native/core/src/capture_wgc.cpp`)

- **Display, window and game capture** (`sc_engine_source_capture`): Windows Graphics Capture with its frame pool
  made on the engine's own device. Each frame the frame thread takes the newest picture (`TryGetNextFrame`, so no
  thread of Windows' calls into the engine; older ones go straight back) and copies it on the card into the
  source's B8G8R8A8 texture. No picture of the screen passes through memory or Python. The cursor, Windows'
  yellow border and a game's solid picture are flags; at most one picture per frame interval is copied (and
  Windows 11 24H2 is asked for no more). A window that changes size gets a pool of the new size.
- `sources/capture.py`'s supervisor still finds the target (the window by title and process, the full-screen
  game, the display by number) and hands the engine a `sprigcore.CaptureTarget`; the render thread attaches it like
  a player. `sc_engine_capture_state` says starting, running (with the picture's size), ended (the window closed:
  the supervisor finds it again, with a new serial) or refused (this PC can't: the `windows-capture` package
  captures it, as without the engine). A capture nothing takes up within 5 s (the engine isn't drawing) goes back
  to the package too.
- Starting and closing a capture call Windows' capture service in another process, and such a call can hang for
  good (a window closing just as its capture started: PC test 2026-11-18). Both run on a thread of their own
  (`start_capture`, `CaptureRetire` in `capture_wgc.cpp`); the frame thread only takes pictures. A capture not
  started within 5 s is refused, so the package captures it.
  A capture whose source goes to sleep is parked, not closed, for as long as the source exists: one picture a
  second, and the same capture goes on when the source wakes. Each capture Windows starts leaves about one
  picture of graphics memory behind for good (PC 2026-11-19), so starting one per bloom switch is avoided.
- **Capture helper** (`capture_feed.cpp`): every capture Windows starts keeps about one picture of
  graphics memory until the program that started it ends (PC 2026-11-19, the same in OBS), so captures run
  in a small helper program that can be ended while nothing is captured. First piece: `sc_capture_feed_*` runs a
  capture on a device of its own on the engine's card and shares each picture as a browser page is shared (a
  keyed-mutex texture `<block>-tex<n>` in B8G8R8A8, a 64-byte header in shared memory whose fifth number says
  `SHARED_STRAIGHT`/`SHARED_OPAQUE`); the engine takes it with `sc_engine_source_shared`. Second piece: the program,
  `SprigCastCapture.exe` (`tools/capture_helper.cpp`, shipped next to `sprigcore.dll`), takes `start`/`stop`/`quit`
  lines on its standard input and says each capture's state on its output; the end of its input ends it. Third
  piece: `app/capture_helper.py` starts it for `sources/capture.py`, whose `engine_player` is then the feed (the
  block's name: the bridge attaches it as a page's block and links it for read-backs). A source asleep stops its
  capture there; with none left the helper ends 2 s later (a bloom switch stops one capture and starts the next)
  and Windows frees what its captures kept. The helper dying ends its feeds: each source asks again, which starts
  a new helper, and keeps its picture meanwhile. When the helper can't (not there, didn't start, refused), the
  engine captures itself as before, parked while asleep. `SPRIGCAST_CAPTURE_IN_ENGINE=1` turns the helper off.
  Measured on the PC (2026-11-19, one 640x360 window): the helper holds about 50 MB of memory and 14 MB of
  graphics memory while it captures, SprigCast's graphics memory stays flat over ten switches, the picture shows
  about 0.3 s after a switch back, and a helper ended from outside is replaced in 1.2 s. The user chose to keep
  it.
- A frame stuck anyway: Python's calls that wait for the frame (`sc_engine_capture_read`, `sc_engine_canvas_read`)
  give up after 0.5 s, and once no frame has finished for 3 s after the watchdog's report, the bridge turns the
  engine off and Python's compositor draws everything again.
- A freeze keeps the capture running, held: Windows' pictures are still taken, the source keeps its own. A device
  rebuild starts each capture again on the new device.
- Frames Python draws itself (a screenshot, the Python engine) read the picture back (`sc_engine_capture_read`), as the package
  copied every picture before.
- `SPRIGCAST_NO_NATIVE_CAPTURE_VIDEO=1` captures in Python.
- **Cameras** (`sc_media_set_device`): the engine's media player opens the camera through FFmpeg's input devices
  (`dshow`, from PyAV's libavdevice, `sc_media_ffmpeg_load_devices`), trying the modes `sources/camera.py` chose
  from the camera's own list, best first. It always shows the newest picture (no clock, no backlog), skips the
  extra MJPEG pictures of a camera faster than asked before decoding, sends 4:2:2 as 4:2:0 planes, mirrors in the
  decoder thread, and opens an unplugged or busy camera again every 2 s. The camera source hands the player to
  the render thread like a video's; frames Python draws read it back. A player that can't be made, or faults,
  hands the camera back to Python's reader. `SPRIGCAST_NO_NATIVE_CAMERA=1` reads cameras in Python.
- **SprigCast's own camera reader** (Windows, interface 51, `native/core/src/camera_reader.cpp`): a mode asking raw
  pictures (NV12, YUY2, UYVY, I420, YV12, RGB) is opened with a small DirectShow graph of our own instead of
  FFmpeg's `dshow` input, which made new memory for every picture (a 1440p60 card: ~440 MB a second, zeroed page by
  page). The sink copies each picture into one of three buffers kept while the camera is open (the one being read,
  the newest, the next), skips one that comes faster than asked before copying it, and the player packs it as an
  AVFrame over that memory, exactly as before. Modes, names and log lines are FFmpeg's; the first mode asking
  MJPEG/H.264 (or a camera this reader can't open) goes to FFmpeg's input, which tries every mode as before.
  `sc_media_info.reader` says which reads it (1 FFmpeg, 2 own); a line a minute per camera says how many pictures
  came, were skipped and read, the reading thread's CPU and SprigCast's page faults a second.
  `SPRIGCAST_CAMERA_READER=ffmpeg` reads every camera through FFmpeg, to compare the two on one PC. CI reads
  SprigCast Camera (native/camera) through it (`tests/test_native_camera_reader.py`).
- **A phone's screen** (`sources/android_screen.py`, Android Screen): the same player decodes the H.264 adb
  sends. Python only passes adb's bytes on, over a socket on this PC the player opens as `tcp://127.0.0.1:port`
  (format `h264`), cut into whole pictures with an access unit delimiter after each so a still screen's one
  picture shows. Recordings in the same shape follow each other on one connection; a turned phone's next
  recording goes to the player opened afresh on a new port. The player looks at its pictures for black bars
  (`sc_media_set_look`, `sc_media_look_get`), leaves them off (`sc_media_set_crop`) and holds its pictures back
  while the phone turns (`sc_media_set_hold`); Python decides when from those looks. A player that doesn't
  connect, or faults, hands decoding back to Python. `SPRIGCAST_NO_NATIVE_PHONE=1` decodes in Python.
- **A big camera is shrunk by the graphics card** (Windows): an NV12 picture bigger than it shows (a 1440p capture
  card shown at 1080p) goes up whole and is averaged down as it is repacked (`shader_repack.h`), instead of on the
  camera's reading thread. Only while the engine alone takes the pictures, at most twice as big each way, not
  mirrored and not held back; the software renderer keeps the CPU's way. `SPRIGCAST_NO_CAMERA_SHRINK_ON_CARD=1`
  turns it off.
- A camera's or phone's health (`sc_media_live_get`, Python `MediaPlayer.live_health()`): whether pictures and
  sound came in the last 2 s, pictures each second, how many came and how many were shown, a phone's sound
  waiting and its cushion, times it ran dry, and the lip sync, smoothed. Counted as they come, read when asked;
  `SPRIGCAST_NO_PHONE_HEALTH=1` gives Python none.
- What each source costs (next-level item 15): `sc_engine_costs_take` gives the frame thread's own milliseconds on
  each source's pictures since the last call (asked for, taken, uploaded, copied, drawn into its list), most first;
  the graphics card's time isn't in it. `sc_media_cpu_seconds` gives a player's reading and decoding thread's CPU
  time. `SPRIGCAST_NO_SOURCE_COSTS=1` counts nothing.

## Mac and Linux (`libsprigcore.dylib` / `libsprigcore.so`)

User 2026-12-05: move Mac and Linux onto the new engine wherever it is better there. Step 1 (this section): the
parts that need no Direct3D are built off Windows too (`native/core/CMakeLists.txt`, `if(NOT WIN32)`):
the media player, the sound mixer and its FFmpeg filters, the sound visualizer, and the writers (recordings,
streams, clips, Twitch Enhanced's sender). `packaging/build_unix.sh` puts the library in `sprigcast/engine`, where
`sprigcore.parts_path()` finds it. `sprigcore.native_parts()` turns them on (Windows: with the native engine);
`SPRIGCAST_NO_NATIVE_PARTS=1`, `SPRIGCAST_ENGINE=python` and safe mode keep everything in Python.

Python's compositor still draws, sound devices are still read and played by Python (the engine's capture and
playback are WASAPI only: `audio/native_mixer.py` hands those back), and FFmpeg is PyAV's (on a Mac in
`av/.dylibs`). Next: an OpenGL drawing engine for Mac and Linux (step 2), then capture and cameras (step 3).

Step 2 is the compositor in OpenGL (`gl.cpp`, `gl_compositor.cpp`), in four parts, each behind a switch:

| Part | What | State |
| --- | --- | --- |
| 2a | Devices, canvases, sources, looks, masks, snapshots and the bloom drawing (every effect, sprigs, held copies) | Done: draws the golden pictures exactly (`tests/test_native_compositor.py`, Linux job in `core.yml` on Mesa's software OpenGL). Nothing in the app uses it yet |
| 2b | Transitions (fade, slide, swipe, wipe, leaf, bloom, stinger) and NV12 for the encoders (every scaling choice) | Done (`gl_transition.cpp`): every transition and NV12 golden picture exact. Still to come: the Move transition, Prism's shader files, previews' scaled copies |
| 2c | The frame loop, wired in but off by default | Done (`gl_engine.cpp`): the same `sc_engine_*` calls as Windows, so `render/native_bridge.py` drives both. Every OpenGL call runs on the engine's own frame thread (its context is never made current on Python's threads, where moderngl has its own). Previews and outputs are read back through pixel buffers with fences (held frames and `late` mean the same as on Windows). Off by default: `SPRIGCAST_ENGINE=native` turns it on. Still Python or Windows-only for now: the Move transition, Prism's shader files, the Backdrop filter, screen and window capture, cameras, browser page textures |
| 2d | On by default, after a test on the user's Mac | Done: the user's 2018 MacBook Pro (Radeon Pro 555X) idled at 31% CPU on the engine against 57% on the Python engine, pictures the same (2026-12-06). Off Windows the engine draws by default when its library is there and OpenGL's renderer is a real card (`sprigcore._opengl_card`, asked once on a thread of its own); Apple's software renderer keeps the Python engine; llvmpipe draws with the engine. `SPRIGCAST_ENGINE=python` and safe mode still choose the Python engine |

How it works: the system's OpenGL is loaded at run time (Linux: `libEGL.so.1` with no window: the EGL device
platform, then Mesa's surfaceless one, then the default display; macOS: CGL from the OpenGL framework, 4.1 core). It
needs OpenGL 3.3, the same as the Python engine, and draws with the Python engine's own GLSL, copied word for word
into `src/shader_gl.h` by `native/core/tools/make_gl_shaders.py` (`tests/test_native_gl.py` fails while the copy is
out of date). Khronos' `glcorearb.h` is in `native/third_party/khronos`. The geometry both compositors share is in
`src/compose_math.h`. `sprigcore.drawing_available()` says whether `Device` and `Canvas` work here.

**The Backdrop filter** (Mac and Linux): the model Windows runs as compute shaders (`segmenter.cpp`) runs on the
processor (`person_finder.cpp`, `net_rows.h`), because macOS's OpenGL has no compute shaders. The camera's picture is
drawn at 256 x 144 and read back without waiting (`gl_person.cpp`), one calm thread finds the person, and the mask goes
back up as a texture. 30 masks a second when one takes about 4 ms or less, else 15; over 40 ms the filter leaves the
picture as it is. Nothing runs, and nothing is kept, while no picture uses the filter.

**Drawing on faces** (every system; Critter Faces): a `Drawn` may also hold `face_paint` (a flat face map stretched
over the 468 points of the face finder's mesh, taking the real face's light), `face_parts` (the camera's own eyes, brows
and lips, wherever the points put them, the skin round them tinted) and `hide_person` (everyone on that camera leaf
covered with the room behind them). They go with the list (`sc_engine_source_draws_faces`), each before one of its
pictures; `drawn.FACES` says whether the engine has them, and without it they do nothing. `src/face_draw.h` makes the
triangles for both compositors, `src/shader_face.h` has the shaders, written twice (HLSL and GLSL): change one, change
the other. A list with parts or a hidden person is drawn again with each new picture of its camera. The room is learned
where nobody is, at 960 pixels a side at most, and guessed from round it where it was never seen; it goes 10 s after
the last use. Finding the person is the Backdrop filter's own finder. The camera is read before its leaf's filters.
`face_beauty` (while `drawn.BEAUTY`) draws the camera's own face over itself, touched up in one pass: an edge-keeping
blur of the skin with the finest grain put back, clearer eyes, less shadow under them and a little light on the high
points. How bright the cheeks are sets what counts as skin, so a beard stays and any skin keeps its own colour.
`face_warp` (while `drawn.WARP`; `face_beauty`'s `moved` does both in one pass) reshapes the face: the camera's own
picture with each of the 468 points moved to the plugin's new place. A ring of the picture round the face stretches to
join up and fades out 1.7 face sizes from its middle, stopping at the leaf's edge.
`src/face_map.h` is made by `native/core/tools/make_face_map.py` from MediaPipe's canonical face model (Apache 2.0).
Checked by `tests/test_native_face_draw.py`.

**Something worn on a camera** (`core/worn.py`; Critter Faces): a plugin with no leaf hands over a drawing for a camera,
and the camera is then drawn as a small sprig of its own at the camera's size, the drawing on top (`render/worn_feed.py`,
`native_snapshot.build`'s `worn`). The leaf shows that sprig in the camera's place, so its crop, place, shape and colour
filters work on both, what is over the camera stays over it, and one drawing serves every canvas. Background and the
keys stay on the camera underneath (`worn_split`). The face finder then looks at the whole camera picture, not the
leaf's crop. The engine has no calls of its own for it. Limits: Python's compositor draws the camera plain; faces are
looked for while the camera shows on a canvas; one camera item frozen on its own keeps the plain picture. Checked by
`tests/test_worn.py`.

**One copy less for each stream picture** (Mac and Linux): a linked writer copies a finished frame straight from the
pixel buffer it came back in; the engine makes a copy of its own only when Python takes the frame too.
`SPRIGCAST_COPY_STREAM_PICTURES_TWICE=1` brings the old way back.

**One trip for a Mac camera's picture** (next-level item 4): SprigCast's own Mac camera reader keeps the camera's
NV12 picture (its CVPixelBuffer) instead of copying it into a buffer of its own; the player reads it where it is
and lets it go when the next one is taken. At most two are held. `SPRIGCAST_NO_CAMERA_HOLD=1` copies as before.

## Phases

Ordered by how much heavy-run stalling each removes. The plan: https://claude.ai/artifact/3zTFrUsXtNhCzszAczL7r7

The move is complete (2026-11-19): the engine is the default on Windows (#619), and two 60-minute soaks on the
user's PC, streaming and recording with a bloom switch every 15 s, sent every frame (0 skipped of 213,857 and of
217,067). "Behind the switch" below means `SPRIGCAST_ENGINE`, which now defaults to the engine.

| Phase | What moves | State |
| --- | --- | --- |
| 1 | Groundwork: build, checks, Python link, engine switch, first canvas | Done |
| 2 | Frozen scene snapshot; Direct3D 11 compositor and previews, feeding NVENC, AMF and QSV on the graphics card | Done: compositor, snapshot, transitions and NV12 drawn like today's (pixel-checked); behind the switch the engine's own frame loop draws previews and makes recording and stream frames. NVENC takes the engine's frames on the card. Next: the PC test with the switch on |
| 3 | Media and GIF decode and reformatting, browser pages as shared textures | Done: the engine plays video, GIF and sound files itself behind the switch (`sc_media_*`, below). and its compositor takes their pictures straight from the player. Stinger clips and instant replays play through it too, and it decodes on the graphics card when asked. Pictures from the card's decoder stay on the card; browser pages go from the helper's memory straight to the engine |
| 4 | Recording, replay (with its sound writing), streaming, Enhanced Broadcasting, virtual camera | Done (writer, packets mode, links, virtual camera); PC-tested |
| 5 | Sound: devices, mixer, filters, sync | Done: the mixer, device capture, built-in filters and monitor/Sound out playback; PC-tested |
| 6 | Per-frame plugin painting (store plugins native, your Python plugins in a helper process) | Done: the audio visualizer is heard and drawn in the engine; Snap's, Death count's, Now playing's and PNGtuber's animations are drawn by the engine from lists of pictures; your own plugins' sources draw in the plugin helper process (`app/plugin_helper.py`) and reach the engine through shared memory |
| 7 | Capture and camera inside the engine | Done: cameras in the engine; display, window and game capture in the capture helper (the engine itself when the helper can't); PC-tested |
| 8 | Old Python engine removed | Decided by the user 2026-12-30, replacing 2026-11-19 (kept for PCs without a graphics card). First step done: those PCs draw with the engine. On a PC whose graphics card could run the new engine, the window warns when the old one draws (`app/engine_warning.py`: safe mode, `SPRIGCAST_ENGINE=python`, `sprigcore.dll` missing, or the engine stopped) |
| 9 | Only if needed: Control API into the engine, screens to Qt C++ | On hold |

### GPU priority (Windows)

Once the first device is made, the engine asks Windows for the "High" GPU scheduling class for SprigCast
(`D3DKMTSetProcessSchedulingPriorityClass`; "Realtime" would need admin). On the user's PC (2026-12-05) the card
was "behind" 5-6 times a minute at about 12% use once Streamer.bot and its WebView2 pages started: SprigCast's small
frames waited behind their work. The log says `device: GPU priority High` (or why not).
`SPRIGCAST_NO_GPU_PRIORITY=1` leaves it as Windows set it. Late frames on a card under 40% use now say so in the
status word's cause ("another app's work may be going first") instead of "drawn late" alone.
