# SprigCast code map

Every code file in the repository with one line on what it does, taken from the comment at the top of the file.
Read [CODEBASE-GUIDE.md](CODEBASE-GUIDE.md) first for the big picture; use this page to find the file to open.
Numbers in brackets are the file's length in lines, so you can tell a small file from a big one.

## Contents

- [Top-level modules](#top-level-modules)
- [app/ — the window (screens, pop-ups, menus, Settings)](#app--the-window-screens-pop-ups-menus-settings)
- [core/ — the data model and shared helpers (no Qt)](#core--the-data-model-and-shared-helpers-no-qt)
- [render/ — drawing the canvases](#render--drawing-the-canvases)
- [sources/ — built-in leaf kinds](#sources--built-in-leaf-kinds)
- [audio/ — mixing and monitoring sound](#audio--mixing-and-monitoring-sound)
- [output/ — recordings, streams, clips, virtual camera, sign-ins](#output--recordings-streams-clips-virtual-camera-sign-ins)
- [chat/ — reading chat from Twitch, YouTube and Kick](#chat--reading-chat-from-twitch-youtube-and-kick)
- [control/ — the Control API (Stream Deck, Streamer.bot and other apps)](#control--the-control-api-stream-deck-streamerbot-and-other-apps)
- [scripting/ — Seeds (small scripts)](#scripting--seeds-small-scripts)
- [store/ — Plugin store plugins](#store--plugin-store-plugins)
- [tools/ — command-line helpers](#tools--command-line-helpers)
- [data/ — files that ship with the app](#data--files-that-ship-with-the-app)
- [native/core/ — the C++ engine (sprigcore)](#nativecore--the-c-engine-sprigcore)
- [native/captions/ — the captions helper (whisper.cpp)](#nativecaptions--the-captions-helper-whispercpp)
- [native/camera/ — SprigCast Camera for Windows (virtual webcam DLL)](#nativecamera--sprigcast-camera-for-windows-virtual-webcam-dll)
- [native/vsthost/ — the VST plugin helper](#nativevsthost--the-vst-plugin-helper)
- [native/launcher/ — SprigCast.exe, the small program that starts the app](#nativelauncher--sprigcastexe-the-small-program-that-starts-the-app)
- [packaging/ — making the installers (Windows, Mac, Linux)](#packaging--making-the-installers-windows-mac-linux)
- [.github/workflows/ — the automatic builds and checks on GitHub](#githubworkflows--the-automatic-builds-and-checks-on-github)

Other folders, in a line each: `tests/` holds the automatic checks (one `test_<topic>.py` per topic); `integrations/` holds the Stream Deck plugin, the Twitch extension and small web helpers (Kick chat relay, sign-in helper, report inbox); `docs/` holds the guides; `brand/` the logos; `android/` the phone sound helper; `tools/critter_art/` the Village Critter art tools.

## Top-level modules

Shared pieces used by both the window and the engine: plugins, the plugin store, updates, stream events, rewards.

| File | What it does |
| --- | --- |
| [`__init__.py`](../src/sprigcast/__init__.py) [67] | SprigCast: a lightweight streaming app with horizontal and vertical canvases. |
| [`community.py`](../src/sprigcast/community.py) [360] | What community plugins (Fan Crown, Roll Call, First Five, Viewer Spotlight...) share: a channel point reward SprigCast made itself, a chat line, Twitch calls off the UI thread, a monthly leaderboard kept in a small file, and the few-seconds look that finds … |
| [`events.py`](../src/sprigcast/events.py) [223] | Stream events (follows, subs, gifts, cheers, raids, channel point redemptions, going live and offline), shared by every plugin that reacts to them: alerts, the Emote wall's showers, redemption cards. |
| [`extension_link.py`](../src/sprigcast/extension_link.py) [280] | The link between SprigCast and the SprigCast Twitch extension (integrations/twitch-extension). |
| [`plugin_hooks.py`](../src/sprigcast/plugin_hooks.py) [489] | What a plugin can add to SprigCast besides sources and filters: hotkeys and right-click entries. |
| [`plugin_store.py`](../src/sprigcast/plugin_store.py) [328] | The plugin store: optional plugins you can add to SprigCast from Tools → Plugins → Plugin store. |
| [`plugins.py`](../src/sprigcast/plugins.py) [176] | Plugins: Python files that add new source kinds. |
| [`quick_looks.py`](../src/sprigcast/quick_looks.py) [254] | Quick looks: a flash, shake, blur or color on one leaf or sprig for a few seconds, off by itself (Control API look.*). |
| [`rewards.py`](../src/sprigcast/rewards.py) [314] | Rewards: your channel point rewards on Twitch and Kick, in one list (Tools → Chat → Rewards; user 2026-12-06). |
| [`sprigcore.py`](../src/sprigcast/sprigcore.py) [2896] | SprigCast's native engine (native/core, sprigcore.dll), reached from Python. |
| [`update.py`](../src/sprigcast/update.py) [504] | Updates: find a newer SprigCast on GitHub Releases, download its installer, check it and run it. |
| [`update_unix.py`](../src/sprigcast/update_unix.py) [189] | Updates for the Mac app and the Linux download, as Setup does them on Windows. |
| [`winver.py`](../src/sprigcast/winver.py) [21] | The real Windows build number, whatever the running exe's manifest says. |

## app/ — the window (screens, pop-ups, menus, Settings)

Everything you see and click. Built with Qt (PySide6). Change text, colours, layouts and pop-ups here.

| File | What it does |
| --- | --- |
| [`app/__init__.py`](../src/sprigcast/app/__init__.py) [7] | The window side of SprigCast: every screen, pop-up, menu and panel, built with Qt (PySide6). |
| [`app/about.py`](../src/sprigcast/app/about.py) [125] | Help → About SprigCast: the sloth, the S logo, the version, the code, the licenses and a tip link. |
| [`app/accounts_page.py`](../src/sprigcast/app/accounts_page.py) [85] | Accounts: who is signed in to Twitch, YouTube and Kick, and signing out. |
| [`app/activity_panel.py`](../src/sprigcast/app/activity_panel.py) [272] | Activity: the built-in tab beside Chat (Version 1). Follows, subs, gift subs, raids, cheers, Super Chats and memberships from the chats you read, newest first, each on a small card: the platform's logo, what it was, who and how much, and how long ago. Filter … |
| [`app/add_effect_key.py`](../src/sprigcast/app/add_effect_key.py) [175] | Hotkeys' Add an Effect Key pop-up: a sprig, where, one of the effects it can do there, and its key. |
| [`app/add_sound.py`](../src/sprigcast/app/add_sound.py) [586] | Add a Sound, the sheet behind the + beside Build's Sound: mics, desktop sound, app sounds and audio files, with live meters. |
| [`app/android_screen_dialog.py`](../src/sprigcast/app/android_screen_dialog.py) [263] | The Phone Screen leaf's pop-up: which phone, how big, and how to switch on USB debugging. |
| [`app/audio_page.py`](../src/sprigcast/app/audio_page.py) [1673] | The pages of Tools → Sound that set your sounds up: Devices, All Sounds, Ducking and Tracks. |
| [`app/app_split_page.py`](../src/sprigcast/app/app_split_page.py) [677] | Tools → Sound → App Split: your sound split into channels the way Wave Link does it, with no virtual driver. |
| [`app/effect_keys.py`](../src/sprigcast/app/effect_keys.py) [111] | The effects a hotkey can play, read from their action ids: which effect, on which sprig, in which bloom. |
| [`app/rail_window.py`](../src/sprigcast/app/rail_window.py) [244] | One window with its pages in a rail on the left (0.7): Sound, and the windows after it. Pages are made when first picked. |
| [`app/sound_menu.py`](../src/sprigcast/app/sound_menu.py) [109] | The mute and Monitor row and the Keep On Live switch in a sound's right-click menu. |
| [`app/sound_window.py`](../src/sprigcast/app/sound_window.py) [219] | Tools → Sound (0.7): devices, App Split, loudness, all sounds, ducking and tracks in one window that saves by itself. |
| [`app/autostart.py`](../src/sprigcast/app/autostart.py) [159] | Start SprigCast when Windows starts, and start it minimised. |
| [`app/badged.py`](../src/sprigcast/app/badged.py) [47] | A section card with a small badge at the right of its title: "Expert" on Video's Sent out at, the server's state on Connections' Remote control. |
| [`app/between_blooms.py`](../src/sprigcast/app/between_blooms.py) [535] | Between Blooms (Version 1 mockups 20 and 21): transitions for particular switches, like a stinger into BRB. |
| [`app/browser_audio.py`](../src/sprigcast/app/browser_audio.py) [201] | Browser source sound into SprigCast's mixer, instead of straight to your speakers. |
| [`app/browser_helper.py`](../src/sprigcast/app/browser_helper.py) [805] | Browser sources in their own process, so a page can never freeze SprigCast. |
| [`app/browser_host.py`](../src/sprigcast/app/browser_host.py) [967] | Draws browser sources (sources/browser.py) with Qt WebEngine, Chromium, on the UI thread. |
| [`app/browser_quick.py`](../src/sprigcast/app/browser_quick.py) [645] | Browser pages drawn straight onto the graphics card (native engine, Windows): the page is a Qt Quick WebEngineView drawn by a QQuickRenderControl on a Direct3D 11 device on the engine's own card, into a texture the engine opens by name and copies on the card … |
| [`app/build_stage.py`](../src/sprigcast/app/build_stage.py) [851] | Build mode's own screen: every bloom and sprig on the left, the canvas in the middle, and what's inside the picked one on the right with the inspector under it. |
| [`app/busy_pc.py`](../src/sprigcast/app/busy_pc.py) [318] | Say so when the PC itself is busy, and name the other apps keeping it busy. |
| [`app/by_bloom.py`](../src/sprigcast/app/by_bloom.py) [391] | Change by bloom: a video or image that shows another file in some blooms (a color's is in color_leaf.py). |
| [`app/camera_dialog.py`](../src/sprigcast/app/camera_dialog.py) [432] | Pick a camera, the size and frame rate SprigCast takes from it, and how light it should run. |
| [`app/camera_popup.py`](../src/sprigcast/app/camera_popup.py) [119] | The Live screen's Virtual camera pop-up: what SprigCast Camera shows, in two drop-downs. |
| [`app/canvas_card.py`](../src/sprigcast/app/canvas_card.py) [215] | Right-click a canvas on Live: one small card with everything for that canvas (user's pick, 2026-11-27, "B"). |
| [`app/canvas_window.py`](../src/sprigcast/app/canvas_window.py) [75] | Build's canvas in a window of its own (user, 2026-11-20: "allow the build canvas to pop out as well"). |
| [`app/capture_dialog.py`](../src/sprigcast/app/capture_dialog.py) [277] | Screen capture's and window capture's settings cards, laid out like game capture's. |
| [`app/capture_helper.py`](../src/sprigcast/app/capture_helper.py) [308] | The capture helper: display, window and game captures run in a small program of their own. |
| [`app/card.py`](../src/sprigcast/app/card.py) [779] | A rounded card pop-up, the shape every small SprigCast dialog shares (no square window frame). |
| [`app/card_style.py`](../src/sprigcast/app/card_style.py) [653] | A card plugin's Style tab extras (user 2026-12-04, Lily's plugin-style SPEC) and Tools → Brand Kit. |
| [`app/chat_panel.py`](../src/sprigcast/app/chat_panel.py) [2216] | The Chat panel: one place for chat, whatever it comes from. |
| [`app/chat_user_card.py`](../src/sprigcast/app/chat_user_card.py) [156] | A chatter's card: click a name in the Chat panel. |
| [`app/clear_data.py`](../src/sprigcast/app/clear_data.py) [152] | Clear all my data: everything SprigCast keeps on this PC goes, then SprigCast closes (the user's rule, 2026-11-17: no data left behind). |
| [`app/click_menu.py`](../src/sprigcast/app/click_menu.py) [22] | A menu whose submenus open on a click as well as on hover. |
| [`app/color_leaf.py`](../src/sprigcast/app/color_leaf.py) [356] | The Color sprig's settings: one color, or a gradient. |
| [`app/color_picker.py`](../src/sprigcast/app/color_picker.py) [434] | SprigCast's own color picker (user 2026-11-28: "a better color picker"), in place of the system's. |
| [`app/connections_page.py`](../src/sprigcast/app/connections_page.py) [667] | Settings → Connections: let Streamer.bot, Stream Deck and other apps control SprigCast. |
| [`app/control_server.py`](../src/sprigcast/app/control_server.py) [1409] | The remote control server: one WebSocket on the UI thread with two doors. |
| [`app/crash_dump.py`](../src/sprigcast/app/crash_dump.py) [135] | A small crash dump in the Logs folder when native code crashes SprigCast (Windows). |
| [`app/crash_report.py`](../src/sprigcast/app/crash_report.py) [186] | Finding out why SprigCast closed unexpectedly, and saying so on the next launch. |
| [`app/custom_docks.py`](../src/sprigcast/app/custom_docks.py) [430] | Web panels: your own web pages (an activity feed, alerts, Streamer.bot) as panels (app/panels.py). |
| [`app/destinations.py`](../src/sprigcast/app/destinations.py) [82] | Words about places you stream to: what goes there, what's missing, and how it's doing while live. |
| [`app/doctor.py`](../src/sprigcast/app/doctor.py) [775] | Stream doctor: checks keys, upload, GPU, audio and sources before you go live, and says what to fix. |
| [`app/drag.py`](../src/sprigcast/app/drag.py) [43] | Dragging rows out of a list without holding up the picture. |
| [`app/ducking_dialog.py`](../src/sprigcast/app/ducking_dialog.py) [284] | The Ducking window: when you talk, the other sounds glide down so your voice stays clear. |
| [`app/dump_summary.py`](../src/sprigcast/app/dump_summary.py) [125] | What a crash dump says, in plain text that can go in a report (app/tester_report.py). |
| [`app/empty.py`](../src/sprigcast/app/empty.py) [487] | Friendly empty states: a little sloth napping on a vine branch (art/sloth-napping.png), with a line saying what goes here. |
| [`app/engine_warning.py`](../src/sprigcast/app/engine_warning.py) [55] | The window's warning that the old (Python) engine is drawing on a PC whose graphics card could run the new one (user, 2026-11-19): in safe mode, with SPRIGCAST_ENGINE=python, when sprigcore.dll is missing, or after the engine stopped during this run. The old … |
| [`app/features.py`](../src/sprigcast/app/features.py) [27] | Settings → General → Features: switch off what you never use (Clips, Virtual camera). |
| [`app/feedback_card.py`](../src/sprigcast/app/feedback_card.py) [828] | Help → Send feedback (V1, user 2026-12-04 "make it unique to us"): "Help SprigCast Grow". |
| [`app/filters_dialog.py`](../src/sprigcast/app/filters_dialog.py) [1985] | The Filters window for one source: add, remove, reorder, switch on/off and tune its filters. |
| [`app/fit.py`](../src/sprigcast/app/fit.py) [106] | Widgets that fit narrow docks: text that shortens with "…" and rows that stack when squeezed. |
| [`app/game_dialog.py`](../src/sprigcast/app/game_dialog.py) [165] | Game capture's settings: one drop-down for what to show, then the game's sound and pointer. |
| [`app/garden_check.py`](../src/sprigcast/app/garden_check.py) [689] | The Garden check pop-up: how SprigCast and your streams are doing, at a glance. |
| [`app/gardens_menu.py`](../src/sprigcast/app/gardens_menu.py) [1042] | The Gardens and Paths menus, and switching between them (see core/gardens.py for what they are). |
| [`app/getting_started.py`](../src/sprigcast/app/getting_started.py) [1236] | Get started: a few taps on first start set up a garden, a path and the blooms to go with them. |
| [`app/gpu_usage.py`](../src/sprigcast/app/gpu_usage.py) [284] | How busy the graphics card is, from Windows' own "GPU Engine" counters. |
| [`app/health.py`](../src/sprigcast/app/health.py) [253] | Stream health: how the last stream went, kept so it can be read back without opening the logs. |
| [`app/health_page.py`](../src/sprigcast/app/health_page.py) [180] | The Stream health pop-up: how a recent stream went, at a glance (app/health.py keeps the numbers). |
| [`app/health_word.py`](../src/sprigcast/app/health_word.py) [163] | The one word in the status bar (Smooth / Busy / Struggling), judged the way a viewer would notice. |
| [`app/hotkeys.py`](../src/sprigcast/app/hotkeys.py) [359] | Hotkeys that work even while a game or another app has focus. |
| [`app/hotkeys_dialog.py`](../src/sprigcast/app/hotkeys_dialog.py) [644] | Hotkeys page: a key for going live, clips, blooms, sounds and videos, on cards; the effects that have a key on one card, and a card for each plugin. |
| [`app/hotkeys_mac.py`](../src/sprigcast/app/hotkeys_mac.py) [139] | Global hotkeys on a Mac: Carbon's RegisterEventHotKey, the way Mac apps have long had keys that work while another app is in front. Unlike watching every key press (pynput, an event tap), it needs no Input Monitoring or Accessibility permission, and macOS … |
| [`app/hotkeys_x11.py`](../src/sprigcast/app/hotkeys_x11.py) [168] | Global hotkeys on Linux (X11): each combo is grabbed on the root window, so it reaches SprigCast while a game or another app has focus, as RegisterHotKey does on Windows. |
| [`app/icon_pack.py`](../src/sprigcast/app/icon_pack.py) [225] | The Version 1 icon pack (Petal's set, mockups/icons.html, approved 2026-12-02 as icon style B). |
| [`app/icons.py`](../src/sprigcast/app/icons.py) [863] | SprigCast's own little line icons, drawn instead of emoji or font symbols. |
| [`app/inline_rename.py`](../src/sprigcast/app/inline_rename.py) [58] | (user 2026-12-03) Renaming right where the name is: a bloom, sprig or folder in Build's library, or a leaf in Inside, a bloom tile on Live, or a sound's name at the top of its pop-up turns into a text box right there, like a sound's strip. Enter or clicking … |
| [`app/inspector_fields.py`](../src/sprigcast/app/inspector_fields.py) [322] | Build inspector pieces: number pills with their label inside, titled rounded cards, and the sprig's "Also in" pill. |
| [`app/labels.py`](../src/sprigcast/app/labels.py) [6] | Text for Qt buttons, tick boxes and menu items, which read a single & as "underline the next letter". |
| [`app/leaf_pops.py`](../src/sprigcast/app/leaf_pops.py) [694] | V1 pop-up for the Chat Box leaf (Petal's mockups 49 and 50), and the pieces other pop-ups share. |
| [`app/leftovers.py`](../src/sprigcast/app/leftovers.py) [121] | Tidy up after features taken out of SprigCast (docs/REVISIT.md), once per PC. |
| [`app/library.py`](../src/sprigcast/app/library.py) [507] | Build's left rail: every bloom and sprig, grouped in folders you can fold away. |
| [`app/linux_desktop.py`](../src/sprigcast/app/linux_desktop.py) [118] | SprigCast's name, icon and launcher entry on a Linux desktop. |
| [`app/live_panel.py`](../src/sprigcast/app/live_panel.py) [997] | The bloom tiles on Live mode's screen: one card per bloom (with its last on-air picture), per canvas. |
| [`app/live_stage.py`](../src/sprigcast/app/live_stage.py) [2252] | Live mode's own screen: the stage with Chat beside it, and a row of cards under both. |
| [`app/logbook.py`](../src/sprigcast/app/logbook.py) [680] | The logbook: everything worth checking later, in one folder (Documents\SprigCast\Logs). |
| [`app/look_preview.py`](../src/sprigcast/app/look_preview.py) [245] | Settings → Appearance: what a theme looks like before you pick it. |
| [`app/look_tiles.py`](../src/sprigcast/app/look_tiles.py) [188] | Look tiles: a plugin's ready-made looks as picture tiles on its Style page, each drawn by the plugin's own painter (user 2026-12-05, Live Captions mockup: "yes and give the button the new v1 update"). |
| [`app/lowend.py`](../src/sprigcast/app/lowend.py) [534] | Light settings for a slower PC, and noticing when this is one. |
| [`app/mac_crash.py`](../src/sprigcast/app/mac_crash.py) [100] | What macOS's own crash report says, in plain text that can go in a report (app/tester_report.py). |
| [`app/mac_move.py`](../src/sprigcast/app/mac_move.py) [93] | A Mac copy opened from Downloads or the disk image offers to move itself to Applications and start again from there (user 2026-11-30: "find a better solution" than a note saying to move it). Run from Downloads, macOS starts a downloaded app from a read-only … |
| [`app/main.py`](../src/sprigcast/app/main.py) [738] | Entry point: `uv run sprigcast` (and the installed app) starts here, in run(). |
| [`app/main_window.py`](../src/sprigcast/app/main_window.py) [11666] | Main window: the Live and Build screens, their panels (app/panels.py), menus and the stats strip. |
| [`app/media_dialog.py`](../src/sprigcast/app/media_dialog.py) [297] | A video or sound file's settings, as one rounded card. Same keys as sources/media.py MediaSource.defaults, plus the sound keys its strip uses (volume_db, muted, monitor). |
| [`app/menu_look.py`](../src/sprigcast/app/menu_look.py) [322] | The menu button's menus as the Version 1 mockup draws them (mockups 22-25, v1.html "menuScreen"). |
| [`app/menu_refresh.py`](../src/sprigcast/app/menu_refresh.py) [37] | Rebuild a menu only when what it lists has changed, and tell screen readers when it does. |
| [`app/message.py`](../src/sprigcast/app/message.py) [231] | Messages and yes/no questions as rounded cards, in place of Windows' square message boxes. |
| [`app/modal.py`](../src/sprigcast/app/modal.py) [277] | Pop-ups that let go once they're closed. |
| [`app/names.py`](../src/sprigcast/app/names.py) [275] | Short, readable names and status lines. |
| [`app/notes.py`](../src/sprigcast/app/notes.py) [118] | The window's notes (Version 1): the bottom status bar is gone, and what it said shows in a small card that floats at the bottom middle of the window while there is something to say, then gets out of the way. |
| [`app/open_folder.py`](../src/sprigcast/app/open_folder.py) [44] | Open a folder in Explorer without holding up the window. |
| [`app/optimize.py`](../src/sprigcast/app/optimize.py) [1249] | Optimize for this PC: check the PC, then suggest stream and recording settings that fit it. |
| [`app/output_page.py`](../src/sprigcast/app/output_page.py) [1421] | Encoding in Settings: the stream's quality (Stream → Quality), recordings and clips (Recording), and the virtual camera (Video → Virtual camera). |
| [`app/page_requests.py`](../src/sprigcast/app/page_requests.py) [104] | Writes down what a page's sign-in requests to Google send, for pages that work elsewhere but say "auth/requests-from-referer-<empty>-are-blocked" in SprigCast (Sound Alerts, 2026-11-22). |
| [`app/page_rest.py`](../src/sprigcast/app/page_rest.py) [109] | Pages that grow, and pages that rest. |
| [`app/page_video.py`](../src/sprigcast/app/page_video.py) [629] | Page videos the page engine can't play (H.264/AAC MP4), turned into WebM it can. |
| [`app/palette.py`](../src/sprigcast/app/palette.py) [313] | Command palette: Ctrl+K, type a few letters, Enter. Every action, scene, setting and dock in one list. |
| [`app/panels.py`](../src/sprigcast/app/panels.py) [463] | Panels: SprigCast's calmer take on docks. |
| [`app/part_dialog.py`](../src/sprigcast/app/part_dialog.py) [134] | The New sprig pop-up: a name, a shape and whether to drop it into the bloom you're on, in one card. |
| [`app/phone_camera.py`](../src/sprigcast/app/phone_camera.py) [404] | The Phone Camera leaf: a web page leaf (kind "browser", settings["phone"] = its code) that shows a phone's camera sent over Wi-Fi (app/phone_server.py), and its pop-up with the QR code to scan. |
| [`app/phone_server.py`](../src/sprigcast/app/phone_server.py) [884] | The Phone Camera: a phone on the same Wi-Fi sends its camera (and mic) to SprigCast, with nothing to install. |
| [`app/pick_rows.py`](../src/sprigcast/app/pick_rows.py) [320] | (V1 mockups 46-47) A drop-down's choices laid out as rows (or tiles) on the card, the picked one lit with a ✓. |
| [`app/pin_grid.py`](../src/sprigcast/app/pin_grid.py) [89] | A 3 x 3 grid of dots for picking a pin point (top left, centre, bottom right...). |
| [`app/place_dialog.py`](../src/sprigcast/app/place_dialog.py) [275] | A place's own pop-up over Live (Version 1 mockup "placePop"): the gear on a Destinations row opens it. |
| [`app/place_picker.py`](../src/sprigcast/app/place_picker.py) [111] | Show all: every place to stream to, A to Z, with a search box. |
| [`app/platform_logos.py`](../src/sprigcast/app/platform_logos.py) [130] | Each platform's official logo on a tile of its own colour, wherever a place shows (Destinations, Get started, + Add, Show all, Settings → Stream, the Chat panel). |
| [`app/plugin_helper.py`](../src/sprigcast/app/plugin_helper.py) [646] | Your own plugins' sources in a helper process, so a broken or slow one can never freeze or crash SprigCast. |
| [`app/plugin_store_page.py`](../src/sprigcast/app/plugin_store_page.py) [454] | Tools → Plugins → Plugin store: the plugin store, and the plugins you added yourself. |
| [`app/pngtuber_dialog.py`](../src/sprigcast/app/pngtuber_dialog.py) [880] | The PNGtuber's settings, as one rounded card with three parts (user 2026-11-25): |
| [`app/pop_look.py`](../src/sprigcast/app/pop_look.py) [90] | One look for the Tools and Help windows (Stream doctor, Hotkeys, Plugin store, Seeds, Keyboard shortcuts, Report a problem, About, Support): the same title, text sizes, cards and buttons as the Version 1 pop-ups. |
| [`app/preview.py`](../src/sprigcast/app/preview.py) [1127] | A widget that shows one canvas and lets you edit the active scene's items with the mouse. |
| [`app/priority.py`](../src/sprigcast/app/priority.py) [177] | Keep SprigCast smooth next to games and other apps (Streamer.bot, TikTok LIVE Studio, ...). |
| [`app/privacy.py`](../src/sprigcast/app/privacy.py) [73] | Settings → General → Privacy: keep SprigCast's own windows out of screen captures. |
| [`app/problem_report.py`](../src/sprigcast/app/problem_report.py) [773] | Sending a problem report: the card after a crash, and Help → Report a problem. |
| [`app/projector.py`](../src/sprigcast/app/projector.py) [234] | Projectors: a canvas, a bloom, a sprig or one source, full screen on a monitor you choose (or in a window you can move). |
| [`app/recording_dialog.py`](../src/sprigcast/app/recording_dialog.py) [206] | Recording settings page: folder, quality, file type and which canvases to record. |
| [`app/resources.py`](../src/sprigcast/app/resources.py) [238] | What SprigCast costs the PC right now: its CPU share, its memory, and how busy the GPU is. |
| [`app/restart.py`](../src/sprigcast/app/restart.py) [97] | Settings' Restart now: start SprigCast again the way the app starts, once this copy has closed. |
| [`app/restyle.py`](../src/sprigcast/app/restyle.py) [285] | A new theme or colors on Apply, with no restart (user 2026-12-04: "theme/text size/colors apply live on Apply"). |
| [`app/reward_folders.py`](../src/sprigcast/app/reward_folders.py) [102] | (user 2026-12-06) Folders for the Rewards window: SprigCast's own grouping (Twitch and Kick have none). Your own folders hold your rewards; rewards another app made sit in their own "Other Apps" folder by themselves. A folder can be shut, and everything lists … |
| [`app/rewards_window.py`](../src/sprigcast/app/rewards_window.py) [1126] | Tools → Chat → Rewards (user 2026-12-06): your channel point rewards on Twitch and Kick in one V1 window. |
| [`app/safe_mode.py`](../src/sprigcast/app/safe_mode.py) [126] | Safe mode: one start with plugins and web panels off and the old (Python) engine, after SprigCast didn't close properly. |
| [`app/safe_zones.py`](../src/sprigcast/app/safe_zones.py) [86] | Safe zones for vertical video: where TikTok, Twitch, YouTube Shorts and Instagram Reels draw their own buttons, captions, chat and tabs over your stream. Keep faces, text and alerts out of them. |
| [`app/screenshot.py`](../src/sprigcast/app/screenshot.py) [339] | Screenshots: one PNG of what's on air in each shape, saved next to recordings (Screenshots folder). |
| [`app/seeds_window.py`](../src/sprigcast/app/seeds_window.py) [390] | Tools → Brand Kit → Seeds: small scripts that tend your stream (scripting/host.py runs them in a helper of their own). |
| [`app/segmented.py`](../src/sprigcast/app/segmented.py) [93] | A row of quick picks in one rounded box (Faster \| Balanced \| Sharper): one is lit, a click picks another. |
| [`app/settings_dialog.py`](../src/sprigcast/app/settings_dialog.py) [2101] | A settings form built from a source's `defaults`, used by the text source and by plugins. |
| [`app/settings_file.py`](../src/sprigcast/app/settings_file.py) [82] | File → Export settings / Import settings: one small file to move a setup to another PC, or to share it. |
| [`app/settings_keeper.py`](../src/sprigcast/app/settings_keeper.py) [252] | A copy of SprigCast's settings next to its gardens, so they survive settings going missing from the registry. |
| [`app/settings_window.py`](../src/sprigcast/app/settings_window.py) [2364] | The Settings window: one place for every option, a page for each topic picked from the side. |
| [`app/share_reports.py`](../src/sprigcast/app/share_reports.py) [250] | Help improve SprigCast ("Share logs automatically"): off unless the person turns it on. When on, SprigCast sends its scrubbed log after each stream, after a crash (instead of asking with the crash card) and after an import where something didn't carry over … |
| [`app/shortcuts_window.py`](../src/sprigcast/app/shortcuts_window.py) [85] | Help → Keyboard shortcuts: every key in a V1 card pop-up, grouped, each key drawn as a small keycap. |
| [`app/signin_dialog.py`](../src/sprigcast/app/signin_dialog.py) [142] | The small "finish signing in in your browser" window for YouTube and Kick (output/service_signin.py). |
| [`app/single_instance.py`](../src/sprigcast/app/single_instance.py) [203] | One SprigCast at a time: a second launch brings the open window forward and quits. |
| [`app/socials_editor.py`](../src/sprigcast/app/socials_editor.py) [189] | (user 2026-12-03 "easier to set up instead of one box to type everything in") the Socials leaf's list as rows: each a platform picked from a drop-down (its official icon in its brand colour) and the handle to show, with a red trash to take it out and the … |
| [`app/sound_card.py`](../src/sprigcast/app/sound_card.py) [1245] | Live's Sound card: sounds in groups, showing only what's playing, with a Tune page per sound. |
| [`app/sound_pickers.py`](../src/sprigcast/app/sound_pickers.py) [340] | The sound pickers as Version 1 draws them (mockup 44): Audio Input, Audio Output and an app sound's apps. |
| [`app/sound_pop.py`](../src/sprigcast/app/sound_pop.py) [900] | A sound's settings as a pop-up (0.7): Hear It or a file's Preview, the main settings first, the rest under More. |
| [`app/sound_strips.py`](../src/sprigcast/app/sound_strips.py) [809] | Build's sound strips: every sound as a small upright strip under the canvas. |
| [`app/sound_type_dialog.py`](../src/sprigcast/app/sound_type_dialog.py) [557] | Types (V1, Petal's sound-types v1 / add v2 / rename v1, user OK 2026-12-02): one pop-up for every sound type. |
| [`app/preview_menu.py`](../src/sprigcast/app/preview_menu.py) [48] | Right-click > Preview: a plugin's own moments, played on the canvas. |
| [`app/source_preview.py`](../src/sprigcast/app/source_preview.py) [512] | A live picture inside a leaf's pop-up, drawn from the pop-up's unsaved choices (user 2026-11-28: "the pop up should have preview so you can see what it happening before saving and applying it"). |
| [`app/starter.py`](../src/sprigcast/app/starter.py) [665] | Starter kit: a ready set of blooms from a few choices, so a first stream needs no building. |
| [`app/starter_templates.py`](../src/sprigcast/app/starter_templates.py) [351] | Show templates: the blooms Get started makes come laid out for the show, so nobody builds from scratch. |
| [`app/starting.py`](../src/sprigcast/app/starting.py) [113] | A small "Starting" card shown the moment the app exists, until the main window is up, and the notice a second launch shows (SprigCast already open, or still starting). |
| [`app/states_dialog.py`](../src/sprigcast/app/states_dialog.py) [149] | The Live states window for a sprig: named looks, like "Alert showing", each showing some of its items. |
| [`app/stats_panel.py`](../src/sprigcast/app/stats_panel.py) [144] | Stats: how the app, the PC and every output are doing, refreshed once a second. |
| [`app/stream_details_dialog.py`](../src/sprigcast/app/stream_details_dialog.py) [649] | Stream details: your title, category, tags, description, privacy and thumbnail, saved straight to the platform. |
| [`app/stream_dialog.py`](../src/sprigcast/app/stream_dialog.py) [1404] | Stream settings page: one entry per place you go live (Twitch, YouTube, TikTok, ...). |
| [`app/style_calls.py`](../src/sprigcast/app/style_calls.py) [56] | What theme.py's helpers were asked for and gave back this run (restyle.py reads it to paint a new theme in place). |
| [`app/support.py`](../src/sprigcast/app/support.py) [131] | Help → Support SprigCast: a thank-you from the maker, then three ways to give, each its own choice. |
| [`app/table_editor.py`](../src/sprigcast/app/table_editor.py) [273] | A plugin's "one a line, parts split by \|" list as a table (Dew 2026-12-06 on build 48: Streamer Punishments' effects and exercises were one-line boxes, "Name \| effect \| leaf \| seconds \| cost", that wrapped). Named columns, a box or a drop-down per part, … |
| [`app/tag_field.py`](../src/sprigcast/app/tag_field.py) [350] | Tags as chips in one rounded field (Version 1, Stream details): each tag a small chip with ×, then "Add…". |
| [`app/terms.py`](../src/sprigcast/app/terms.py) [22] | The words the app uses for its two kinds of scene, kept in one place so they can change in one line. |
| [`app/tester_report.py`](../src/sprigcast/app/tester_report.py) [464] | File → Export report: one .zip a tester can send back when something goes wrong. |
| [`app/text_leaf_dialog.py`](../src/sprigcast/app/text_leaf_dialog.py) [708] | The text leaf's own settings window: a live preview on top, then three pages of titled cards. |
| [`app/theme.py`](../src/sprigcast/app/theme.py) [2110] | The Slothbloom look, "Night Canopy": calm near-neutral greens, one green accent, pink only for Live. |
| [`app/tour.py`](../src/sprigcast/app/tour.py) [639] | The tour with Pip: a short walk through SprigCast that dims the window, lights up one spot at a time and says what it's for, in Live, Build, Settings, then the Gardens, Paths, Tools and Help menus. Three stops ask the person to do it themselves (make a bloom, … |
| [`app/transitions_panel.py`](../src/sprigcast/app/transitions_panel.py) [1678] | The Transitions panel: how blooms change on air. |
| [`app/tray.py`](../src/sprigcast/app/tray.py) [160] | Settings → General → System tray: SprigCast's icon beside the clock, and the window out of the way there. |
| [`app/twitch_connect.py`](../src/sprigcast/app/twitch_connect.py) [147] | The "Connect Twitch" window: shows the sign-in code and waits while you approve it on twitch.tv. |
| [`app/unix_signals.py`](../src/sprigcast/app/unix_signals.py) [66] | Linux and macOS: a polite "please close" from the system is a clean close. |
| [`app/updates.py`](../src/sprigcast/app/updates.py) [572] | Check for updates: the window side of sprigcast/update.py. |
| [`app/warm_files.py`](../src/sprigcast/app/warm_files.py) [80] | Read SprigCast's own code files once in the background, just after the window shows. |
| [`app/waveform.py`](../src/sprigcast/app/waveform.py) [165] | A sound file drawn as its loudness over time, in a sound's settings: a click jumps there. |
| [`app/web_page_dialog.py`](../src/sprigcast/app/web_page_dialog.py) [344] | A web page's settings, as one rounded card: where the page comes from, its size, its sound, how it rests when it's not on screen, and its look. Same keys as sources/browser.py DEFAULTS. |
| [`app/wheel_guard.py`](../src/sprigcast/app/wheel_guard.py) [154] | The mouse wheel scrolls the page, not the drop-down or number box that happens to be under the pointer. |
| [`app/window_list.py`](../src/sprigcast/app/window_list.py) [216] | The open-windows drop-down for Window capture and Game capture: each window by its app's name, icon and title. |
| [`app/wizard.py`](../src/sprigcast/app/wizard.py) [1097] | The Optimize for this PC wizard: what you use SprigCast for, a quick check of the PC, then suggestions. |
| [`app/wrap_row.py`](../src/sprigcast/app/wrap_row.py) [49] | WrapRow: a row that stacks its parts when there isn't room for them side by side. |
| [`app/zoom_control.py`](../src/sprigcast/app/zoom_control.py) [133] | Build's zoom, in the top bar: − 100% + Fit and a lock. The % opens the scaling menu (Fit, lock, real size...). Locked (user, 2026-11-20), the canvas fits and stays put: the wheel, these buttons and dragging leave it alone. |

## core/ — the data model and shared helpers (no Qt)

What a garden is made of (blooms, sprigs, leaves, filters, outputs) and how it is saved; helpers every part uses.

| File | What it does |
| --- | --- |
| [`core/__init__.py`](../src/sprigcast/core/__init__.py) [7] | Engine-side data model. Nothing in this package imports Qt. |
| [`core/awake.py`](../src/sprigcast/core/awake.py) [131] | Keep the monitors and the PC awake while SprigCast streams or records. |
| [`core/backups.py`](../src/sprigcast/core/backups.py) [75] | Copies of a garden file, so one that can't be read never costs you your setup. |
| [`core/capture_sound.py`](../src/sprigcast/core/capture_sound.py) [119] | A game or window capture's own sound, the way OBS's "Capture audio" works. |
| [`core/cards.py`](../src/sprigcast/core/cards.py) [887] | SprigCast's clock card: the on-brand card that Countdown, Stream timer and Local time draw on stream. |
| [`core/convert.py`](../src/sprigcast/core/convert.py) [1955] | Turn scene collections from OBS Studio, Streamlabs Desktop and Meld Studio into SprigCast gardens. |
| [`core/crash_test.py`](../src/sprigcast/core/crash_test.py) [60] | SPRIGCAST_CRASH_TEST: crash SprigCast on purpose, for testing the crash guard on a real PC (never in normal use). |
| [`core/device_makers.py`](../src/sprigcast/core/device_makers.py) [71] | Cameras and sound devices that other apps make (NVIDIA Broadcast, Streamfog, Voicemod, Camera Hub, Wave Link...). Their effects run in those apps, so picking one costs SprigCast nothing extra. |
| [`core/drawn.py`](../src/sprigcast/core/drawn.py) [292] | A store plugin's animation as a list of pictures to draw, not a painted picture (docs/native-engine.md, phase 6). |
| [`core/edit.py`](../src/sprigcast/core/edit.py) [286] | Geometry for editing scene items with the mouse: hit-testing, moving, scaling, cropping. |
| [`core/events.py`](../src/sprigcast/core/events.py) [68] | Messages between the UI and the engine. Both directions travel over queue.Queue. |
| [`core/file_watch.py`](../src/sprigcast/core/file_watch.py) [177] | Text files followed live: a death counter a Streamer.bot command bumps shows on the canvas within half a second. |
| [`core/filters.py`](../src/sprigcast/core/filters.py) [1314] | Filters: effects added to a source, like OBS filters. |
| [`core/frames.py`](../src/sprigcast/core/frames.py) [41] | Picture conversion (FFmpeg's swscale) without a thread pool per picture. |
| [`core/gardens.py`](../src/sprigcast/core/gardens.py) [635] | Gardens and paths: whole sets of blooms, and whole sets of output settings, to switch between. |
| [`core/graphics_card.py`](../src/sprigcast/core/graphics_card.py) [266] | Which graphics card SprigCast draws on, when the PC has more than one (user 2026-12-01: "the ability to choose the gpu over the integrated gpu if both are available"). |
| [`core/hdr_follow.py`](../src/sprigcast/core/hdr_follow.py) [85] | HDR capture cards: the "HDR game to SDR" look follows the picture by itself (user 2026-12-01). |
| [`core/lang.py`](../src/sprigcast/core/lang.py) [148] | SprigCast in other languages (user 2026-11-28: Spanish and French first). |
| [`core/lazy_cv2.py`](../src/sprigcast/core/lazy_cv2.py) [50] | Let libraries `import cv2` without loading OpenCV until they actually use it. |
| [`core/looks.py`](../src/sprigcast/core/looks.py) [237] | Colour looks (LUTs) and the shapes a source can be cut to. |
| [`core/mailbox.py`](../src/sprigcast/core/mailbox.py) [81] | Single-slot hand-offs between threads: the reader only ever wants the newest item. |
| [`core/memory_map.py`](../src/sprigcast/core/memory_map.py) [369] | Where SprigCast's committed memory is, beyond what Python itself can see: for the 10-minute memory line. |
| [`core/pacing.py`](../src/sprigcast/core/pacing.py) [1526] | Keep the render thread on time: Python's garbage collector and Windows' thread scheduling. |
| [`core/pack.py`](../src/sprigcast/core/pack.py) [303] | Garden packs: a garden together with the files it uses, so it moves to another PC complete. |
| [`core/moments.py`](../src/sprigcast/core/moments.py) [110] | A plugin's own set of previews (Ads Coming Soon, On Break...), shown on its leaf for a few seconds. |
| [`core/painted.py`](../src/sprigcast/core/painted.py) [251] | Helpers for sources that draw their frames with QPainter (store plugins like Snap and Death count). |
| [`core/password_store.py`](../src/sprigcast/core/password_store.py) [101] | Asking the system's password store (Secret Service, the Mac's Keychain) without ever waiting on it. |
| [`core/privacy.py`](../src/sprigcast/core/privacy.py) [397] | Nothing personal in a log: one scrubber for every line SprigCast writes about itself. |
| [`core/processes.py`](../src/sprigcast/core/processes.py) [67] | Every running process from one call to Windows: id, parent, name and CPU time used. |
| [`core/qr.py`](../src/sprigcast/core/qr.py) [228] | A QR code for a short text (the Phone Camera's address), drawn by SprigCast itself: no library to ship. |
| [`core/quiet.py`](../src/sprigcast/core/quiet.py) [41] | Keep the log readable: things that happen over and over are written now and then, not every time. |
| [`core/retire.py`](../src/sprigcast/core/retire.py) [118] | Closing sources off the render thread. |
| [`core/scene.py`](../src/sprigcast/core/scene.py) [2195] | Scene collection: canvases, sources, scenes, outputs. Saved as JSON. |
| [`core/selfsigned.py`](../src/sprigcast/core/selfsigned.py) [147] | A self-signed certificate for SprigCast's own page on your home network (the Phone Camera), made here. |
| [`core/shader_files.py`](../src/sprigcast/core/shader_files.py) [510] | Shader files: read a pixel shader written for streaming apps' shader filters and make it ours to draw. |
| [`core/source.py`](../src/sprigcast/core/source.py) [161] | Base class for everything that produces frames, and the registry of source kinds. |
| [`core/style.py`](../src/sprigcast/core/style.py) [1193] | One look system for the cards plugins draw (Now playing, Chat, Local time, Countdown, Stream timer...). |
| [`core/system_fonts.py`](../src/sprigcast/core/system_fonts.py) [49] | Each system's own fonts, close to one another in look (user 2026-12-02: Windows, Mac and Linux each use fonts of their own that are similar). Only names a stock install has: asking a Mac for a Windows font made Qt search every font it has and log "Populating … |
| [`core/systems.py`](../src/sprigcast/core/systems.py) [410] | What SprigCast needs to know about itself on Linux and macOS. |
| [`core/thread_names.py`](../src/sprigcast/core/thread_names.py) [67] | Windows: every Python thread carries its name, so a crash dump says which thread it was. |
| [`core/vst.py`](../src/sprigcast/core/vst.py) [495] | VST plugins as a sound filter, each in a program of its own (native/vsthost, SprigCastVst). |
| [`core/warm.py`](../src/sprigcast/core/warm.py) [211] | Load, in the background, the code that going live, recording, clips and the virtual camera need. |
| [`core/workers.py`](../src/sprigcast/core/workers.py) [122] | One small pool of worker threads for short jobs the UI shouldn't wait on. |

## render/ — drawing the canvases

The render thread, the Python compositor, and the bridge to the native C++ engine.

| File | What it does |
| --- | --- |
| [`render/__init__.py`](../src/sprigcast/render/__init__.py) [6] | Drawing the canvases: the render thread (engine.py), the Python compositor (compositor.py) and the bridge to the native C++ engine (native_bridge.py, native_snapshot.py). |
| [`render/compositor.py`](../src/sprigcast/render/compositor.py) [2221] | Draws scenes onto canvases on the GPU with moderngl, and reads the result back. |
| [`render/engine.py`](../src/sprigcast/render/engine.py) [3326] | The render thread: paces ticks, applies UI commands, draws every enabled canvas. |
| [`render/gl_unlocked.py`](../src/sprigcast/render/gl_unlocked.py) [309] | The OpenGL calls that can wait on the graphics card, made without holding Python's lock. |
| [`render/gpu_share.py`](../src/sprigcast/render/gpu_share.py) [568] | Finished frames handed to SprigCast's own NVENC encoder on the graphics card, without reading them back. |
| [`render/gpu_wait.py`](../src/sprigcast/render/gpu_wait.py) [124] | Waiting for the graphics card without holding up the rest of SprigCast. |
| [`render/move.py`](../src/sprigcast/render/move.py) [324] | The Move transition: what is in both blooms glides from where it was to where it goes. |
| [`render/native_bridge.py`](../src/sprigcast/render/native_bridge.py) [1124] | The native engine drawing SprigCast's canvases for the screens (docs/native-engine.md, phase 2). |
| [`render/native_snapshot.py`](../src/sprigcast/render/native_snapshot.py) [291] | A frozen snapshot of what to draw, for the native engine (docs/native-engine.md, phase 2). |
| [`render/software_gl.py`](../src/sprigcast/render/software_gl.py) [58] | CPU drawing for a Windows PC whose graphics can't give OpenGL 3.3: no graphics driver, or graphics from before 2012 (Intel HD 2000/3000 offer 3.1). Instead of "SprigCast can't run here", the picture is drawn on the CPU by Mesa's llvmpipe, which already ships … |
| [`render/stinger.py`](../src/sprigcast/render/stinger.py) [347] | Plays a stinger video (a short clip, usually with see-through parts) for a transition. |

## sources/ — built-in leaf kinds

Each kind of leaf you can add from + Add: cameras, captures, images, text, media, sound devices.

| File | What it does |
| --- | --- |
| [`sources/__init__.py`](../src/sprigcast/sources/__init__.py) [16] | Built-in source kinds. Importing this package registers them. |
| [`sources/android_screen.py`](../src/sprigcast/sources/android_screen.py) [1413] | Android Screen: an Android phone's screen over its USB cable, for mobile gaming streams. |
| [`sources/app_audio.py`](../src/sprigcast/sources/app_audio.py) [876] | App sound: one kind of sound (games, music, voice chat, ...) captured from just those apps. |
| [`sources/audio.py`](../src/sprigcast/sources/audio.py) [708] | Microphone and desktop-audio sources through WASAPI (the PyAudioWPatch package). |
| [`sources/avfoundation.py`](../src/sprigcast/sources/avfoundation.py) [249] | Cameras and microphones on a Mac, through FFmpeg's AVFoundation input (in the PyAV SprigCast already ships). |
| [`sources/browser.py`](../src/sprigcast/sources/browser.py) [286] | A web page as a source: alerts, chat overlays, goal bars, TikFinity widgets, any URL or local HTML file. |
| [`sources/camera.py`](../src/sprigcast/sources/camera.py) [1465] | Webcam and capture-card source through DirectShow. |
| [`sources/camera_control.py`](../src/sprigcast/sources/camera_control.py) [380] | A webcam's own pan, tilt and zoom, for the Move plugin's camera moves (Windows, Linux and macOS). |
| [`sources/capture.py`](../src/sprigcast/sources/capture.py) [956] | Display and window capture through Windows Graphics Capture. |
| [`sources/chat.py`](../src/sprigcast/sources/chat.py) [541] | Chat on your stream: the same mixed chat as the Chat panel, drawn straight onto the canvas. |
| [`sources/color.py`](../src/sprigcast/sources/color.py) [158] | A color: solid, or fading into another (straight at any angle, or round). |
| [`sources/fonts.py`](../src/sprigcast/sources/fonts.py) [143] | The fonts on this PC as families with their bold and italic files, for the text leaf. |
| [`sources/image.py`](../src/sprigcast/sources/image.py) [245] | A still image from disk (PNG, JPEG, WebP, ...). Settings: path. |
| [`sources/mac_desktop_sound.py`](../src/sprigcast/sources/mac_desktop_sound.py) [249] | A Mac's desktop sound: everything the Mac plays except SprigCast's own sound, as on Windows. |
| [`sources/mac_screen.py`](../src/sprigcast/sources/mac_screen.py) [278] | Screens and windows on a Mac, for Display Capture and Window Capture, through ScreenCaptureKit. |
| [`sources/media.py`](../src/sprigcast/sources/media.py) [1004] | Media: plays a video or sound file (MP4, MOV, MKV, WebM, MP3, WAV, OGG, FLAC...). |
| [`sources/part.py`](../src/sprigcast/sources/part.py) [20] | A part placed inside another scene. The compositor draws the part itself; this source only reports its size. |
| [`sources/pulse.py`](../src/sprigcast/sources/pulse.py) [401] | Sound on Linux: microphones, desktop sound and one app's sound through PulseAudio or PipeWire. |
| [`sources/text.py`](../src/sprigcast/sources/text.py) [473] | Text: titles, labels, a live clock, or the words in a text file that change live (a death counter, "now playing"). |
| [`sources/wayland_screen.py`](../src/sprigcast/sources/wayland_screen.py) [435] | Screen and window capture on Wayland, through the desktop's screen-sharing portal. |
| [`sources/win32_enum.py`](../src/sprigcast/sources/win32_enum.py) [236] | List monitors and top-level windows on Windows with ctypes (no extra dependencies). |
| [`sources/x11_enum.py`](../src/sprigcast/sources/x11_enum.py) [162] | Screens and windows on Linux (X11), for Display Capture and Window Capture, as win32_enum does on Windows. |

## audio/ — mixing and monitoring sound

| File | What it does |
| --- | --- |
| [`audio/__init__.py`](../src/sprigcast/audio/__init__.py) [5] | Sound: mixing every sound source into one track, its levels, monitoring on headphones, and App Split. |
| [`audio/default_device.py`](../src/sprigcast/audio/default_device.py) [111] | Which speakers and microphone Windows uses as the default right now. |
| [`audio/listen.py`](../src/sprigcast/audio/listen.py) [73] | Let a plugin hear a sound SprigCast is already mixing, without opening the device again. |
| [`audio/mixer.py`](../src/sprigcast/audio/mixer.py) [493] | Mixes every audio source into one 48 kHz stereo track and measures levels. |
| [`audio/monitor.py`](../src/sprigcast/audio/monitor.py) [293] | Audio monitoring: play the sources you choose on your speakers or headphones. |
| [`audio/native_mixer.py`](../src/sprigcast/audio/native_mixer.py) [1172] | The engine's sound mixer driven like audio/mixer.py's Mixer (docs/native-engine.md "Sound"). |
| [`audio/peek.py`](../src/sprigcast/audio/peek.py) [55] | Let the Filters window hear a sound as it comes in, before its filters, while the window is open. |
| [`audio/preview.py`](../src/sprigcast/audio/preview.py) [173] | The Filters window's sound preview: a sound as it comes in, run through a draft of its filters. |
| [`audio/split.py`](../src/sprigcast/audio/split.py) [289] | App Split (Tools > App Split, 0.6): sound split into channels the way Elgato Wave Link does it, with no virtual driver. |

## output/ — recordings, streams, clips, virtual camera, sign-ins

| File | What it does |
| --- | --- |
| [`output/__init__.py`](../src/sprigcast/output/__init__.py) [7] | Outputs: recordings, streams (RTMP), clips (replay buffer), the virtual camera, and sign-ins to the places you stream to. |
| [`output/autopilot.py`](../src/sprigcast/output/autopilot.py) [105] | Auto-pilot bitrate: lower a stream's bitrate when the upload can't keep up, climb back when it can. |
| [`output/cc608.py`](../src/sprigcast/output/cc608.py) [244] | Closed captions inside the stream: CEA-608 roll-up captions, the kind the YouTube and Facebook players show under their CC button (Twitch to be checked on a hidden test stream). |
| [`output/clip_page.py`](../src/sprigcast/output/clip_page.py) [75] | A tiny local web page that shows one Twitch clip with Twitch's own clip player, for a browser leaf. |
| [`output/delay.py`](../src/sprigcast/output/delay.py) [80] | Stream delay: hold a stream's packets for N seconds before they go to the network. |
| [`output/eflv.py`](../src/sprigcast/output/eflv.py) [135] | The Enhanced RTMP form Twitch Enhanced Broadcasting asks for, on top of FFmpeg's FLV muxer. |
| [`output/encoder_load.py`](../src/sprigcast/output/encoder_load.py) [144] | Is the encoder keeping up? And the one tap that makes encoding lighter when it isn't. |
| [`output/enhanced.py`](../src/sprigcast/output/enhanced.py) [605] | Twitch Enhanced Broadcasting (multitrack video). |
| [`output/enhanced_stream.py`](../src/sprigcast/output/enhanced_stream.py) [746] | Sends several qualities of the stream over one connection (Twitch Enhanced Broadcasting). |
| [`output/keys.py`](../src/sprigcast/output/keys.py) [169] | Stream keys live in the operating system's credential store (Windows Credential Manager), never in scenes.json. Outputs only keep the name of the entry (`key_ref`). |
| [`output/link_watch.py`](../src/sprigcast/output/link_watch.py) [154] | Notices a server that has stopped answering while a stream to it is quiet. |
| [`output/linux_camera.py`](../src/sprigcast/output/linux_camera.py) [201] | SprigCast Camera on Linux: a v4l2loopback device named "SprigCast Camera" that apps list as a webcam. |
| [`output/live_clock.py`](../src/sprigcast/output/live_clock.py) [61] | How long a stream output was really live, for the summary's count of frames that never went out. |
| [`output/mac_camera.py`](../src/sprigcast/output/mac_camera.py) [324] | SprigCast Camera on a Mac: a camera extension that apps list as a webcam (FaceTime, Zoom, browsers). |
| [`output/naming.py`](../src/sprigcast/output/naming.py) [164] | File names for recordings and clips, and turning finished MKV recordings into MP4. |
| [`output/nvenc_d3d11.py`](../src/sprigcast/output/nvenc_d3d11.py) [659] | NVENC through Direct3D 11, talking to the driver directly (Windows + NVIDIA only). |
| [`output/oauth_loopback.py`](../src/sprigcast/output/oauth_loopback.py) [316] | Browser sign-in for a desktop app: OAuth 2 authorization code with PKCE and a loopback redirect. |
| [`output/preflight.py`](../src/sprigcast/output/preflight.py) [103] | Before going live: can each place's server be reached at all? |
| [`output/recorder.py`](../src/sprigcast/output/recorder.py) [2037] | Records one canvas plus the mixed audio to a video file. |
| [`output/replay.py`](../src/sprigcast/output/replay.py) [624] | Replay buffer: keep the last N seconds of each canvas encoded, and save it as a clip on demand. |
| [`output/service_signin.py`](../src/sprigcast/output/service_signin.py) [563] | Sign in to YouTube or Kick once to fetch the stream key (and Kick's server), so nothing is pasted. |
| [`output/shared.py`](../src/sprigcast/output/shared.py) [788] | One encoder per canvas, shared by the recording and the replay buffer. |
| [`output/shared_stream.py`](../src/sprigcast/output/shared_stream.py) [829] | One encoder for several destinations that want the same picture. |
| [`output/source_record.py`](../src/sprigcast/output/source_record.py) [130] | Source record: alongside the recording, a second file per canvas with only what you picked. |
| [`output/storage.py`](../src/sprigcast/output/storage.py) [157] | Disk space and tidy saves: warn before the recordings drive fills up, and keep screenshots and clips in a folder per day, optionally only the newest N of them. |
| [`output/stream.py`](../src/sprigcast/output/stream.py) [1232] | Live streaming over RTMP: one Streamer per output, each with its own encoder. |
| [`output/stream_details.py`](../src/sprigcast/output/stream_details.py) [849] | Stream details: read and change your title, category and so on, straight on Twitch, YouTube and Kick. |
| [`output/twitch_auth.py`](../src/sprigcast/output/twitch_auth.py) [821] | Connect a Twitch account so SprigCast fetches the stream key itself (no copy-pasting). |
| [`output/upload_test.py`](../src/sprigcast/output/upload_test.py) [119] | Measure the upload the way a stream uses it: a short stream to Twitch's bandwidth test. |
| [`output/viewer_counts.py`](../src/sprigcast/output/viewer_counts.py) [131] | How many watch on each platform SprigCast is live on, for the Control API's viewers.counts. |
| [`output/virtualcam.py`](../src/sprigcast/output/virtualcam.py) [753] | SprigCast Camera: shows a canvas as a webcam in TikTok LIVE Studio, Zoom, Discord, browsers... |
| [`output/youtube_subscribers.py`](../src/sprigcast/output/youtube_subscribers.py) [114] | New YouTube subscribers as stream events (a "follow" from YouTube), for Alerts and the other event plugins. |
| [`output/youtube_viewers.py`](../src/sprigcast/output/youtube_viewers.py) [118] | How many are watching on YouTube while SprigCast is live there, for the Control API's youtube.viewers. |

## chat/ — reading chat from Twitch, YouTube and Kick

| File | What it does |
| --- | --- |
| [`chat/__init__.py`](../src/sprigcast/chat/__init__.py) [104] | Chat from the places you stream to, as one list of plain messages. |
| [`chat/extra_emotes.py`](../src/sprigcast/chat/extra_emotes.py) [238] | Emotes the platforms don't send: 7TV, BetterTTV and FrankerFaceZ (user 2026-11-27). |
| [`chat/feed.py`](../src/sprigcast/chat/feed.py) [65] | The latest chat lines, shared between the UI thread (where the readers run) and the render thread (where chat sources draw them). Plain Python with a lock: no Qt, no copying of big things. |
| [`chat/follows.py`](../src/sprigcast/chat/follows.py) [153] | New followers for the Activity tab. |
| [`chat/hidden.py`](../src/sprigcast/chat/hidden.py) [55] | Accounts you don't want to see in chat: bots, and anyone you hide. |
| [`chat/hub.py`](../src/sprigcast/chat/hub.py) [170] | One set of chat readers for the whole app. |
| [`chat/kick.py`](../src/sprigcast/chat/kick.py) [292] | Read a Kick channel's chat from just its name, through Kick's official developer API. |
| [`chat/moderation.py`](../src/sprigcast/chat/moderation.py) [308] | Chat back and moderate from the Chat panel: timeout, ban, delete a message, block. |
| [`chat/twitch.py`](../src/sprigcast/chat/twitch.py) [241] | Read a Twitch channel's chat, live, without signing in. |
| [`chat/twitch_events.py`](../src/sprigcast/chat/twitch_events.py) [233] | Your Twitch channel's events (follows, subs, gifts, cheers, raids, channel point redemptions, live/offline), live, over Twitch EventSub's WebSocket, into the shared stream events (sprigcast.events.EVENTS). |
| [`chat/word_filter.py`](../src/sprigcast/chat/word_filter.py) [72] | Words and links you don't want in chat: lines with them are left out of the Chat panel and the chat on your stream. Lines from the channel's owner, its moderators and VIPs always show. |
| [`chat/youtube.py`](../src/sprigcast/chat/youtube.py) [446] | Read a YouTube live stream's chat from just a channel @handle: no Google sign-in, no API key. |

## control/ — the Control API (Stream Deck, Streamer.bot and other apps)

| File | What it does |
| --- | --- |
| [`control/__init__.py`](../src/sprigcast/control/__init__.py) [8] | Remote control: lets Streamer.bot, Stream Deck, Speaker.bot, SAMMI, Touch Portal and other apps drive SprigCast over a WebSocket that speaks the obs-websocket 5 protocol, so they work with no changes. |
| [`control/api.py`](../src/sprigcast/control/api.py) [1614] | What each obs-websocket request does in SprigCast, and which events to send when things change. |
| [`control/layout.py`](../src/sprigcast/control/layout.py) [143] | Where everything in a bloom or sprig sits, worked out from the garden alone (no drawing): layout.get. |
| [`control/native.py`](../src/sprigcast/control/native.py) [2809] | The SprigCast API: SprigCast's own control language, in its own words. |
| [`control/pairing.py`](../src/sprigcast/control/pairing.py) [177] | Pair a device: a short code instead of copying the long password. |
| [`control/places.py`](../src/sprigcast/control/places.py) [46] | What apps call each place you stream to: a name a person can read ("Twitch (horizontal)"), the same on both doors. Ids (out-5) keep working everywhere a name does. |
| [`control/protocol.py`](../src/sprigcast/control/protocol.py) [346] | The obs-websocket 5 wire format, so apps written for OBS can drive SprigCast. |
| [`control/secret_store.py`](../src/sprigcast/control/secret_store.py) [124] | Keep secrets (the API password, paired devices' keys) encrypted for this Windows user. |
| [`control/spec.py`](../src/sprigcast/control/spec.py) [609] | The SprigCast API described for programs: protocol.json, and the reference page made from it. |
| [`control/web.py`](../src/sprigcast/control/web.py) [186] | The web-link door: SprigCast API actions as plain web addresses, for buttons and scripts that can only open a link (a Stream Deck "Website" button, a phone shortcut, curl). |
| [`control/who.py`](../src/sprigcast/control/who.py) [43] | Which app is asking, so a sound change it makes is logged by name (PC, 2026-11-20: 38 web pages went silent during the afternoon and the log couldn't say which connected app did it). The control server sets it around each message; changes made in SprigCast's … |

## scripting/ — Seeds (small scripts)

| File | What it does |
| --- | --- |
| [`scripting/__init__.py`](../src/sprigcast/scripting/__init__.py) [6] | Small scripts that tend a stream: switch blooms on a timer, count down into a text, react to an event. |
| [`scripting/examples/bloom_rotator.py`](../src/sprigcast/scripting/examples/bloom_rotator.py) [46] | Bloom Rotator: switches between blooms on a timer. |
| [`scripting/examples/countdown.py`](../src/sprigcast/scripting/examples/countdown.py) [31] | Countdown: counts down into a text leaf. |
| [`scripting/examples/live_sign.py`](../src/sprigcast/scripting/examples/live_sign.py) [20] | Live Sign: changes a text when you go live and when you stop. |
| [`scripting/host.py`](../src/sprigcast/scripting/host.py) [348] | The scripts seen from SprigCast: which are in the folder, which are on, and the helper process they run in. |
| [`scripting/runner.py`](../src/sprigcast/scripting/runner.py) [429] | The helper process scripts run in, and what a script sees of SprigCast (the `seed` module it imports). |

## store/ — Plugin store plugins

Each file is one plugin from Tools → Plugins → Plugin store. They ship switched off; installing one copies it into the plugins folder.

| File | What it does |
| --- | --- |
| [`store/ad_break.py`](../src/sprigcast/store/ad_break.py) [282] | Ad break countdown: when a Twitch ad break is coming, and how long it has left, in a small card on stream. |
| [`store/alerts.py`](../src/sprigcast/store/alerts.py) [779] | Alerts: a card on stream (and a sound) for each follow, sub, gift, cheer, raid and channel point redemption. |
| [`store/audio_visualizer.py`](../src/sprigcast/store/audio_visualizer.py) [667] | Audio visualizer: bars, a wave, a circle or a line that move with a sound. |
| [`store/barrel_roll.py`](../src/sprigcast/store/barrel_roll.py) [144] | Barrel Roll: spin a sprig (or anything in a bloom) round and round, then land exactly where it was. |
| [`store/break_guard.py`](../src/sprigcast/store/break_guard.py) [1176] | Break & End Guard: breaks while you're live, and a heads-up before your stream limit. |
| [`store/chat_walkers.py`](../src/sprigcast/store/chat_walkers.py) [798] | Chat Walkers: everyone who chats walks along the bottom of your stream as a Village Critter. |
| [`store/clip_player.py`](../src/sprigcast/store/clip_player.py) [896] | Random Clip Player: your own Twitch clips, played one after another by SprigCast itself (no browser window, no black box), with a small title card. |
| [`store/countdown.py`](../src/sprigcast/store/countdown.py) [645] | Countdown: a countdown on stream, for a "Starting soon" bloom or a break, on SprigCast's clock card. |
| [`store/cover_art.py`](../src/sprigcast/store/cover_art.py) [302] | Cover art: the box art of the category (game) you're streaming in, kept up to date by itself. |
| [`store/critter_catch.py`](../src/sprigcast/store/critter_catch.py) [1119] | Critter Catch: wild Village Critters wander onto the stream now and then, and viewers throw Jars to catch them. |
| [`store/death_count.py`](../src/sprigcast/store/death_count.py) [692] | Death count: a gravestone rises out of the ground, the number ticks over, and it sinks back down. |
| [`store/emote_wall.py`](../src/sprigcast/store/emote_wall.py) [521] | Emote wall: every emote your chat posts floats across your stream, drawn by SprigCast itself (no web page). |
| [`store/fan_crown.py`](../src/sprigcast/store/fan_crown.py) [467] | Fan Crown: a "king of the hill" crown your viewers take from each other with a channel point reward. |
| [`store/first_five.py`](../src/sprigcast/store/first_five.py) [426] | First Five: the first viewers each stream claim 1st to 5th place with channel points (1 to 5 places, you pick). |
| [`store/freeze.py`](../src/sprigcast/store/freeze.py) [224] | Freeze: hold a sprig (or anything in a bloom) still on one frame for a while, then it moves on its own again. |
| [`store/goal_tracker.py`](../src/sprigcast/store/goal_tracker.py) [395] | Goal tracker: up to three goals in one small card, each a line with its count and a bar. |
| [`store/hang.py`](../src/sprigcast/store/hang.py) [214] | Hang: flip a game (or anything) sideways or hang it upside down, for a while or until let go. |
| [`store/hide_it.py`](../src/sprigcast/store/hide_it.py) [175] | Hide it: pixelate a source or black it out for a while, then it comes back on its own. |
| [`store/hydration.py`](../src/sprigcast/store/hydration.py) [266] | Hydration: a small "Time for a sip" card that shows up every so often while you're live, then hides. |
| [`store/instant_replay.py`](../src/sprigcast/store/instant_replay.py) [1342] | Instant replay: play the last few seconds back on stream, with a leafy wipe in and out. |
| [`store/live_captions.py`](../src/sprigcast/store/live_captions.py) [1114] | Live captions: what you say, written on stream as you say it. Free, private and offline. |
| [`store/live_count.py`](../src/sprigcast/store/live_count.py) [303] | Live count: how many are watching right now, added up across the platforms you're live on, in a small card. |
| [`store/local_time.py`](../src/sprigcast/store/local_time.py) [147] | Local time: your own time (and date) on stream, so viewers know what time it is where you are. |
| [`store/move.py`](../src/sprigcast/store/move.py) [896] | Move: send something in a bloom somewhere else, smoothly, when you press a key, a Stream Deck button, an app asks, or something happens (its bloom shows, you go live, its video ends...). Not the Move transition (that moves things between two blooms): this … |
| [`store/name_tag.py`](../src/sprigcast/store/name_tag.py) [182] | Name tag: a lower third with your name and a short line, that slides in when its bloom comes on screen. |
| [`store/next_stream.py`](../src/sprigcast/store/next_stream.py) [147] | Next stream: when you're on next, in a small card for your Starting and Ending blooms. |
| [`store/now_playing.py`](../src/sprigcast/store/now_playing.py) [1387] | Now playing: the song you're listening to, on stream, with its cover, how far in it is, and bars that move with the music. |
| [`store/pinned.py`](../src/sprigcast/store/pinned.py) [192] | Pinned message: a chat message you pick, on stream until you take it down. |
| [`store/playing_now.py`](../src/sprigcast/store/playing_now.py) [211] | Playing now: the category (game) you're streaming in, in a small card, kept up to date by itself. |
| [`store/pngtuber.py`](../src/sprigcast/store/pngtuber.py) [1469] | PNGtuber: your avatar pictures, talking when you talk. |
| [`store/prism.py`](../src/sprigcast/store/prism.py) [76] | Prism: run a source's picture through a shader. Six ready-made looks, or any shader file you already have. |
| [`store/punishments.py`](../src/sprigcast/store/punishments.py) [646] | Streamer Punishments: viewers spend channel points on short screen effects or on-camera exercises. |
| [`store/roll_call.py`](../src/sprigcast/store/roll_call.py) [324] | Roll Call: a daily check-in for your viewers with a channel point reward, and a monthly leaderboard. |
| [`store/slide_show.py`](../src/sprigcast/store/slide_show.py) [235] | Slide show: the pictures in a folder, one after another. |
| [`store/snap.py`](../src/sprigcast/store/snap.py) [760] | Snap: screenshots as a polaroid. A camera pops up, flashes and prints the screenshot. |
| [`store/socials.py`](../src/sprigcast/store/socials.py) [169] | Socials: your handles one at a time, each with its platform's icon, in a small card on stream. |
| [`store/sponsors.py`](../src/sprigcast/store/sponsors.py) [274] | Sponsors: your sponsor banners in a corner, one after another, every one the same size. |
| [`store/stream_timer.py`](../src/sprigcast/store/stream_timer.py) [560] | Stream timer: how long you've been live, a countdown, or a stopwatch, in a small card on stream. |
| [`store/text_to_speech.py`](../src/sprigcast/store/text_to_speech.py) [1043] | Text to Speech: SprigCast reads chat, channel point redemptions and alert messages out loud, in a voice you pick. |
| [`store/ticker.py`](../src/sprigcast/store/ticker.py) [612] | News ticker: a thin bar along the bottom of your bloom that scrolls your own news, like a TV news crawl. |
| [`store/tilt.py`](../src/sprigcast/store/tilt.py) [26] | Tilt: lean a picture back, turn it sideways or roll it, in real depth. |
| [`store/word_count.py`](../src/sprigcast/store/word_count.py) [280] | Chat word counter: how many times chat said a word or emote this stream ("GG × 42"), like Death count. |

## tools/ — command-line helpers

| File | What it does |
| --- | --- |
| [`tools/__init__.py`](../src/sprigcast/tools/__init__.py) [3] | Small command-line helpers for checking a PC or SprigCast itself (`uv run sprigcast-check`, `uv run sprigcast-teststream`, `uv run sprigcast-memcheck`), and the translations tool (lang.py). |
| [`tools/check.py`](../src/sprigcast/tools/check.py) [132] | M0 check: `uv run sprigcast-check`. Confirms Python, PyAV, FFmpeg and a video encoder are ready. |
| [`tools/cpuwhere.py`](../src/sprigcast/tools/cpuwhere.py) [241] | Which threads of this process use the CPU. |
| [`tools/forget_keys.py`](../src/sprigcast/tools/forget_keys.py) [131] | Delete every secret SprigCast keeps, so none outlives an uninstall (the user's rule, 2026-11-17). |
| [`tools/lang.py`](../src/sprigcast/tools/lang.py) [252] | The translations' tool (core/lang.py). |
| [`tools/memcheck.py`](../src/sprigcast/tools/memcheck.py) [1027] | Memory check: `uv run sprigcast-memcheck`. Shows what each part of SprigCast adds to its memory. |
| [`tools/memwhere.py`](../src/sprigcast/tools/memwhere.py) [172] | Where a Windows process's "Memory" (Task Manager: private working set) actually sits. |
| [`tools/teststream.py`](../src/sprigcast/tools/teststream.py) [60] | M0 test stream: `uv run sprigcast-teststream`. Sends a test pattern and tone to your ingest URL. |

## data/ — files that ship with the app

| File | What it does |
| --- | --- |
| [`data/__init__.py`](../src/sprigcast/data/__init__.py) [3] | Files SprigCast ships with: the first garden (default_scenes.json), fonts, logos, translations (lang/) and the noise-removal model (rnnoise/). A package only so the files can be found with importlib.resources. |

## native/core/ — the C++ engine (sprigcore)

| File | What it does |
| --- | --- |
| [`native/core/include/sprigcore.h`](../native/core/include/sprigcore.h) [1200] | SprigCast's native engine (sprigcore.dll): a plain C interface. |
| [`native/core/src/base.cpp`](../native/core/src/base.cpp) [122] | The engine's log queue, last error and version: the parts of the C interface that need no graphics card. |
| [`native/core/src/base.h`](../native/core/src/base.h) [48] | What every source file of the engine shares, on any system: errors, the log and the crash gate. (The parts that draw add Direct3D on top in internal.h; the media player builds without it, so its checks also run on Linux.) |
| [`native/core/src/camera_reader.cpp`](../native/core/src/camera_reader.cpp) [1160] | SprigCast's own camera reader for Windows (camera_reader.h): a DirectShow graph of the camera and a small sink of our own that copies each picture into one of three buffers kept for as long as the camera is open. Written from the DirectShow documentation … |
| [`native/core/src/camera_reader.h`](../native/core/src/camera_reader.h) [88] | SprigCast's own camera reader for Windows (DirectShow): what media.cpp's camera player reads raw pictures through instead of FFmpeg's dshow input, which made a new packet for every picture. At 1440p60 from a capture card that is ~440 MB a second of fresh … |
| [`native/core/src/capture.cpp`](../native/core/src/capture.cpp) [632] | Sound capture (sc_capture_*, docs/native-engine.md "Sound"): a microphone or desktop sound read with WASAPI on a thread of the engine's own and pushed straight into the mixer, so a sound card's samples never pass through Python. Converted to 48 kHz stereo … |
| [`native/core/src/capture_drift.h`](../native/core/src/capture_drift.h) [64] | How fast a sound device really delivers, against the clock the mix runs on (capture.cpp).  A capture card's sound follows its HDMI source's clock, which can run slow: the Elgato HD60 X gave about 47,450 samples a second of 48,000 on the PC (2026-11-22) with … |
| [`native/core/src/capture_feed.cpp`](../native/core/src/capture_feed.cpp) [280] | A capture run for another process (sc_capture_feed_*, docs/native-engine.md "Capture helper"): the capture helper program captures a window or display on a device of its own, on the engine's graphics card, and shares each picture with the engine the way the … |
| [`native/core/src/capture_wgc.cpp`](../native/core/src/capture_wgc.cpp) [561] | Screen, window and game capture inside the engine (wgc.h, docs/native-engine.md "Capture"). Windows Graphics Capture draws each picture into a frame pool made on the engine's own device; the frame thread takes the newest one each frame (TryGetNextFrame, so no … |
| [`native/core/src/compose_math.h`](../native/core/src/compose_math.h) [233] | The compositor's arithmetic, shared by the Direct3D 11 compositor (compositor.cpp) and the OpenGL one (gl_compositor.cpp): where an item's corners go, its filters' defaults, eases and leans. Plain numbers only, so both draw a bloom from exactly the same quads … |
| [`native/core/src/compositor.cpp`](../native/core/src/compositor.cpp) [1282] | The compositor: sources' pictures, colour looks, shape pictures and a frozen snapshot of the blooms, drawn the way render/compositor.py draws them (same shader, same order, same maths). See docs/native-engine.md. |
| [`native/core/src/engine.cpp`](../native/core/src/engine.cpp) [3050] | The engine's own frame loop (phase 2, docs/native-engine.md): a frame thread paced by a high-resolution timer draws every canvas and shows it in preview windows, and a watchdog thread keeps an eye on it. Python hands work over through the sc_engine_* calls, … |
| [`native/core/src/ffmpeg.cpp`](../native/core/src/ffmpeg.cpp) [50] | The small helpers behind ffmpeg.h: the one copy of the FFmpeg function table, opening a library and finding a function in it (Windows and Mac/Linux), and FFmpeg's error codes as text. media.cpp's sc_media_ffmpeg_load fills the table from the FFmpeg libraries … |
| [`native/core/src/ffmpeg.h`](../native/core/src/ffmpeg.h) [94] | FFmpeg as the engine reaches it: SprigCast's own copy (PyAV's libraries), loaded at run time by sc_media_ffmpeg_load and called through this table (media.cpp plays files, writer.cpp records and streams). |
| [`native/core/src/gl.cpp`](../native/core/src/gl.cpp) [399] | OpenGL loaded at run time, and the engine's own context with no window (gl.h). |
| [`native/core/src/gl.h`](../native/core/src/gl.h) [140] | OpenGL for the engine on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): the system's own OpenGL loaded at run time, and a context of the engine's own with no window (it draws into its own textures, as the Direct3D 11 engine does on Windows). … |
| [`native/core/src/gl_compositor.cpp`](../native/core/src/gl_compositor.cpp) [1040] | The compositor in OpenGL, for macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): sources' pictures, colour looks, shape pictures and a frozen snapshot of the blooms, drawn with the Python engine's own shaders (render/compositor.py, copied into … |
| [`native/core/src/gl_engine.cpp`](../native/core/src/gl_engine.cpp) [2308] | The engine's own frame loop on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2c), drawing with the OpenGL compositor (gl_compositor.cpp, gl_transition.cpp). The same sc_engine_* calls and the same rules as engine.cpp's Direct3D 11 loop on … |
| [`native/core/src/gl_internal.h`](../native/core/src/gl_internal.h) [187] | The engine's OpenGL side on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): its device and canvases, as internal.h has them for Direct3D 11 on Windows. Built only off Windows. |
| [`native/core/src/gl_transition.cpp`](../native/core/src/gl_transition.cpp) [255] | The engine's OpenGL side (macOS and Linux), step 2b: transitions and the NV12 pictures for encoders, as transition.cpp and nv12.cpp do them with Direct3D 11. The shaders are render/compositor.py's own (TRANSITION_FRAGMENT, NV12_FRAGMENT, both drawn by … |
| [`native/core/src/internal.h`](../native/core/src/internal.h) [311] | What the engine's source files share: errors, the log, the crash gate, and the device and canvas. |
| [`native/core/src/media.cpp`](../native/core/src/media.cpp) [2433] | Video, GIF and sound files (phase 3, docs/native-engine.md): sources/media.py's player, moved here method for method so a file plays the same on either engine. A thread of the engine's own reads and decodes a little ahead; the render and mixer threads take … |
| [`native/core/src/media.h`](../native/core/src/media.h) [34] | The media player as the engine's compositor reaches it (media.cpp): pictures go from the decoder thread to the frame thread without passing Python. |
| [`native/core/src/mixer.cpp`](../native/core/src/mixer.cpp) [1124] | The sound mixer (sc_mixer_*, docs/native-engine.md "Sound"): one 48 kHz stereo mix of every sound, a block of SC_MIXER_BLOCK samples (about 21 ms) at a time, on a thread of its own paced by the clock. It never waits on Python: sounds Python still makes are … |
| [`native/core/src/move.cpp`](../native/core/src/move.cpp) [313] | The Move transition's arithmetic: render/move.py frame() and the helpers it uses, in the same order, so the engine and Python's compositor draw the same picture at the same progress. See move.h. |
| [`native/core/src/move.h`](../native/core/src/move.h) [43] | The Move transition's arithmetic (render/move.py, line for line): what is in both blooms glides from where it was to where it goes. Python lays both blooms out as flat lists of pieces and pairs them once, when the change starts; every frame the engine works … |
| [`native/core/src/nv12.cpp`](../native/core/src/nv12.cpp) [176] | NV12 for encoders (phase 2): a canvas scaled to an output's size and turned into BT.709 limited-range Y and CbCr planes, line for line as render/compositor.py's NV12_FRAGMENT does (top-left uv origin in both, so no flips). |
| [`native/core/src/nv12_source.cpp`](../native/core/src/nv12_source.cpp) [285] | NV12 pictures into a source on the card (phase 3): a video decoded by the graphics card reaches the compositor without passing through memory. The picture is copied into a texture of the source's own (a decoder's array slice can't be read in place), then … |
| [`native/core/src/packet_times.h`](../native/core/src/packet_times.h) [80] | Packet time checks for the writer (writer.cpp), kept apart so core_tests can check them. |
| [`native/core/src/page_texture.cpp`](../native/core/src/page_texture.cpp) [304] | Browser pages drawn straight onto the card (docs/native-engine.md): the browser helper process draws a page with Qt Quick on a Direct3D 11 device of ours, into a texture shared by name with the engine; the engine copies each new picture into the page's source … |
| [`native/core/src/playback.cpp`](../native/core/src/playback.cpp) [404] | Sound playback (sc_playback_*, docs/native-engine.md "Sound"): one of the mixer's mixes, usually the monitor mix, played on a playback device with WASAPI on a thread of the engine's own, so monitoring never passes through Python. Played as 48 kHz stereo float … |
| [`native/core/src/segmenter.cpp`](../native/core/src/segmenter.cpp) [482] | The person finder (segmenter.h). The model is tools/make_segmenter.py's program (models/selfie-wide.scseg, built into the DLL as segmenter_model.h): a list of layers over one buffer of tensors. |
| [`native/core/src/segmenter.h`](../native/core/src/segmenter.h) [37] | The person finder behind the Background filter (remove, blur or replace the room behind a camera): MediaPipe's selfie segmentation model run as compute shaders on the engine's own device (shader_segmenter.h). No AI library, nothing on the processor: the … |
| [`native/core/src/shader_compositor.h`](../native/core/src/shader_compositor.h) [500] | The compositor's shaders: render/compositor.py's VERTEX_SHADER and FRAGMENT_SHADER, ported line for line to HLSL so a bloom looks the same on either engine. Change one, change the other (tests/test_native_compositor.py compares them pixel by pixel). |
| [`native/core/src/shader_draw.h`](../native/core/src/shader_draw.h) [22] | The shaders the pixel checks and the first canvas draw with (sprigcore.cpp). Baked into bytecode when the engine is built (tools/shader_bake.cpp): nothing is compiled at run time. |
| [`native/core/src/shader_gl.h`](../native/core/src/shader_gl.h) [639] | Made by native/core/tools/make_gl_shaders.py from render/compositor.py. Don't edit: change the Python engine's shader and run the tool again (tests/test_native_gl.py checks this is up to date). |
| [`native/core/src/shader_hash.h`](../native/core/src/shader_hash.h) [28] | Which shader source a piece of baked bytecode was made from (tools/shader_bake.cpp, sprigcore.cpp compile()): FNV-1a over the source text, so a shader changed since the bake is compiled, never drawn from old bytecode. |
| [`native/core/src/shader_nv12.h`](../native/core/src/shader_nv12.h) [80] | Canvas to NV12 for the encoders (nv12.cpp). Baked into bytecode when the engine is built (tools/shader_bake.cpp): nothing is compiled at run time. |
| [`native/core/src/shader_repack.h`](../native/core/src/shader_repack.h) [28] | A planar picture repacked on the card (nv12_source.cpp). Baked into bytecode when the engine is built (tools/shader_bake.cpp): nothing is compiled at run time. |
| [`native/core/src/shader_segmenter.h`](../native/core/src/shader_segmenter.h) [213] | The person finder's compute shaders (segmenter.cpp): MediaPipe's selfie segmentation model run layer by layer on the graphics card, plus the blurred room behind the person. Every tensor lives in one float buffer (channels, rows, columns), as … |
| [`native/core/src/shader_transition.h`](../native/core/src/shader_transition.h) [114] | Transitions (transition.cpp): render/compositor.py's, line for line. Baked into bytecode when the engine is built (tools/shader_bake.cpp): nothing is compiled at run time. |
| [`native/core/src/sound_devices.h`](../native/core/src/sound_devices.h) [57] | What capture.cpp and playback.cpp share about Windows sound devices. |
| [`native/core/src/sprigcore.cpp`](../native/core/src/sprigcore.cpp) [577] | SprigCast's native engine: the C interface in include/sprigcore.h. Phase 1 (docs/native-engine.md): the build, the link to Python, the log queue, graphics cards and devices, and a first canvas that pictures can be drawn on and read back, which the pixel tests … |
| [`native/core/src/transition.cpp`](../native/core/src/transition.cpp) [169] | Transitions (phase 2): the outgoing and incoming scenes are drawn to pictures of their own (colours already multiplied by alpha), then one pass mixes them into the canvas, line for line as render/compositor.py's TRANSITION_FRAGMENT does. Both use a top-left … |
| [`native/core/src/visual.cpp`](../native/core/src/visual.cpp) [782] | Audio visualizer (sc_visual_*, docs/native-engine.md "Plugins drawn in the engine"): store/audio_visualizer.py's Analyser and Painter in C++, number for number, so the bars, wave, circle and line look the same as Python drew them. Python drew them on a worker … |
| [`native/core/src/visual.h`](../native/core/src/visual.h) [16] | The audio visualizer as the engine's compositor reaches it (visual.cpp): its drawings go from its own thread to the frame thread without passing Python. |
| [`native/core/src/wgc.h`](../native/core/src/wgc.h) [88] | Screen, window and game capture inside the engine (capture_wgc.cpp, docs/native-engine.md "Capture"): Windows Graphics Capture hands each picture over on the engine's own device, and the frame thread copies the newest one into the source's texture. No picture … |
| [`native/core/src/writer.cpp`](../native/core/src/writer.cpp) [3030] | Recording and streaming output (phase 4, docs/native-engine.md): a file or stream written by a thread of the engine's own. Pictures (NV12) and sound (stereo floats) are handed over and queued; the writer thread encodes them with FFmpeg (SprigCast's own copy, … |
| [`native/core/src/writer.h`](../native/core/src/writer.h) [32] | What the engine's frame thread needs of a writer (writer.cpp) to hand it frames itself (an output linked to it, sc_engine_output_link): a share of the writer's insides that outlives sc_writer_destroy, so a link left behind is never a dangling pointer (a … |
| [`native/core/tests/core_tests.cpp`](../native/core/tests/core_tests.cpp) [927] | Engine checks that run without Python, on Windows' software renderer (WARP), so CI and every PC can run them. Exit code 0 = all passed. Pixel checks against Python's reference drawing live in tests/test_sprigcore.py. |
| [`native/core/tools/capture_helper.cpp`](../native/core/tools/capture_helper.cpp) [143] | SprigCastCapture.exe: the capture helper (docs/native-engine.md "Capture helper"). SprigCast starts it when a bloom on screen has a display, window or game capture, tells it over its standard input what to capture, and ends it when nothing is captured any … |
| [`native/core/tools/shader_bake.cpp`](../native/core/tools/shader_bake.cpp) [95] | Compiles the engine's shaders once, when the engine is built, into a header of bytecode (baked_shaders.h) that sprigcore.dll carries. Compiling them at run time took up to 3.4 s a shader on the software renderer and on slow PCs, and a frame that needed one … |

## native/captions/ — the captions helper (whisper.cpp)

| File | What it does |
| --- | --- |
| [`native/captions/src/captions.cpp`](../native/captions/src/captions.cpp) [244] | SprigCastCaptions: turns speech into words with whisper.cpp, in a program of its own (store/live_captions.py).  SprigCastCaptions --model <ggml model file> [--language en] [--threads 2] [--flash 1] [--prompt "Names."]  Talks over its standard input and … |

## native/camera/ — SprigCast Camera for Windows (virtual webcam DLL)

| File | What it does |
| --- | --- |
| [`native/camera/sprigcast_camera.cpp`](../native/camera/sprigcast_camera.cpp) [994] | SprigCast Camera: a Windows 11 virtual camera (MFCreateVirtualCamera) that shows SprigCast's canvas.  How it fits together * Windows' Frame Server loads this DLL (registered under HKLM by "Set up the camera" in Settings) when an app such as Zoom, Teams, … |
| [`native/camera/sprigcast_dshow.cpp`](../native/camera/sprigcast_dshow.cpp) [837] | SprigCast Camera as a DirectShow video capture source, the way OBS's virtual camera works.  Why: Windows 11's own virtual cameras (MFCreateVirtualCamera, sprigcast_camera.cpp) are refused on some PCs before our code ever runs. A DirectShow capture filter is … |
| [`native/camera/version.h`](../native/camera/version.h) [5] | SprigCast Camera's own version. Bump it (one number) whenever anything under native/camera changes what the DLL does. SprigCast and Setup compare it with the installed camera's, and only a higher number asks Windows' permission to update. The bytes differ on … |

## native/vsthost/ — the VST plugin helper

| File | What it does |
| --- | --- |
| [`native/vsthost/src/vsthost.cpp`](../native/vsthost/src/vsthost.cpp) [1022] | SprigCastVst: one VST3 plugin as a sound filter, in a program of its own (src/sprigcast/core/vst.py).  SprigCast starts one for each VST filter on a sound. The sound comes and goes through shared memory, one block at a time: SprigCast writes block N and takes … |
| [`native/vsthost/src/vsthost_mac.h`](../native/vsthost/src/vsthost_mac.h) [21] | The plugin's own window on a Mac (vsthost_mac.mm): an NSWindow whose content view the plugin's NSView goes in. Everything here runs on the main thread, except wake(). |
| [`native/vsthost/src/vsthost_mac.mm`](../native/vsthost/src/vsthost_mac.mm) [121] | SprigCastVst's plugin window on a Mac: see vsthost_mac.h. A plain NSWindow; the helper stays out of the Dock (an accessory app) and comes to the front only when the window is opened. |

## native/launcher/ — SprigCast.exe, the small program that starts the app

| File | What it does |
| --- | --- |
| [`native/launcher/launcher.c`](../native/launcher/launcher.c) [133] | SprigCast.exe: runs the bundled Python in this process, so the app shows up as SprigCast.exe. |

## packaging/ — making the installers (Windows, Mac, Linux)

These run on GitHub when a build is made. You rarely need to touch them.

| File | What it does |
| --- | --- |
| [`packaging/build_unix.sh`](../packaging/build_unix.sh) [361] | Builds the SprigCast test download for Linux or macOS, the way build_windows.ps1 does for Windows: a private copy of Python with SprigCast installed into it. No freezing step, so plugins and lazy imports work as they do from source. SprigCast draws with the … |
| [`packaging/build_windows.ps1`](../packaging/build_windows.ps1) [206] | Builds the SprigCast installer on Windows: a private copy of Python with SprigCast installed into it, wrapped by Inno Setup. No freezing (PyInstaller) step, so plugins, lazy imports and "Start with Windows" (which runs pythonw.exe -m sprigcast.app.main) work … |
| [`packaging/discord_post.py`](../packaging/discord_post.py) [192] | Post a release to the SprigCast Discord: a card with the version, what's new, the download and its size. |
| [`packaging/macos_sign.sh`](../packaging/macos_sign.sh) [191] | Signs SprigCast.app with the Developer ID Application certificate and has Apple notarize it, so macOS opens it without the "can't be opened" warning. build_unix.sh runs this when MACOS_SIGN_IDENTITY is set; the workflow (desktop-builds.yml) puts the … |
| [`packaging/make_dmg_background.py`](../packaging/make_dmg_background.py) [129] | Draw the Mac disk image's window: Night Canopy, "Drag SprigCast into Applications", an arrow from the app to the Applications folder, and the sloth on its vine below the arrow. |
| [`packaging/make_icon.py`](../packaging/make_icon.py) [66] | Render data/logo.svg into the app icon: a Windows .ico for the installer and shortcuts, and a Mac .icns for SprigCast.app (Contents/Resources/SprigCast.icns, named by CFBundleIconFile in packaging/unix/Info.plist). |
| [`packaging/make_wizard_images.py`](../packaging/make_wizard_images.py) [168] | Draw the installer's brand art as BMPs, at each size Inno Setup picks from for the screen's scaling. |
| [`packaging/manifest.py`](../packaging/manifest.py) [33] | Write the list of every file this version installs, so the next update can delete what it no longer ships. |
| [`packaging/notices.py`](../packaging/notices.py) [177] | Writes SprigCast's license and the licenses of everything the installer bundles. |
| [`packaging/prune.py`](../packaging/prune.py) [185] | Leave out what SprigCast never loads, so the install is smaller. |
| [`packaging/prune_linux.py`](../packaging/prune_linux.py) [210] | Leave out what SprigCast never loads on Linux, so the download is smaller (the Linux prune.py). |
| [`packaging/prune_mac.py`](../packaging/prune_mac.py) [283] | Leave out what SprigCast never loads on a Mac, so the download is smaller (the Mac's prune.py). |
| [`packaging/pyav_vaapi.py`](../packaging/pyav_vaapi.py) [103] | PyAV with VA-API for the Linux download (.github/workflows/pyav-vaapi.yml). |
| [`packaging/qt_check.py`](../packaging/qt_check.py) [52] | Do the built copy's web pages open? Both kinds SprigCast makes: a widget page (app/browser_host.py) and a Qt Quick page (app/browser_quick.py, its QML imports). For the Mac download after prune_mac.py, which leaves out every Qt part SprigCast doesn't use: a … |
| [`packaging/qt_sdk.py`](../packaging/qt_sdk.py) [237] | Download the official Qt SDK (MSVC, 64-bit) for one version straight from Qt's online repository: what aqt does, for the few packages the page engine build needs (webengine-codecs.yml). aqt 3.3 couldn't read Qt 6.12's repository (run 44657659498), so this … |
| [`packaging/qt_words.py`](../packaging/qt_words.py) [11] | Print the Qt translation files the Windows build keeps (prune.py QT_WORDS), for build_unix.sh. |
| [`packaging/read_dump.py`](../packaging/read_dump.py) [142] | Say where a crash dump (crash *.dmp in the Logs folder, app/crash_dump.py) faulted, without symbols: the faulting address and the stack's return addresses as module + nearest exported name, the registers, and what the registers and the top of the stack point … |
| [`packaging/release_notes.py`](../packaging/release_notes.py) [57] | Print one version's section of CHANGELOG.md, for its GitHub release (and the in-app update pop-up). |
| [`packaging/smoke.py`](../packaging/smoke.py) [255] | Start the built SprigCast for 30 seconds, with a video playing, and fail on any start-up error. |
| [`packaging/sprigcast.iss`](../packaging/sprigcast.iss) [716] | SprigCast installer (Inno Setup 6.7 or newer, for its dark wizard). Built by build_windows.ps1, which passes AppVersion and BuildDir. Installs for the current user only, so it needs no administrator rights. |
| [`packaging/unix/dmg_settings.py`](../packaging/unix/dmg_settings.py) [27] | dmgbuild settings for the Mac disk image (packaging/build_unix.sh): SprigCast.app beside an Applications shortcut on the window make_dmg_background.py draws. Run as dmgbuild -s dmg_settings.py -D app=<SprigCast.app> -D background=<background.tiff> "SprigCast" … |
| [`packaging/webengine_codecs.py`](../packaging/webengine_codecs.py) [167] | Qt WebEngine with H.264 and AAC, for web page sources. |
| [`packaging/webengine_probe.py`](../packaging/webengine_probe.py) [90] | Can this Qt WebEngine play H.264/AAC? Opens a page with a small H.264+AAC MP4 (made with PyAV) and asks. |

## .github/workflows/ — the automatic builds and checks on GitHub

Each file is one job GitHub runs (tests on each pull request, the installers for a build).

| File | What it does |
| --- | --- |
| [`.github/workflows/camera.yml`](../.github/workflows/camera.yml) | Camera DLL |
| [`.github/workflows/captions.yml`](../.github/workflows/captions.yml) | Captions helper |
| [`.github/workflows/core.yml`](../.github/workflows/core.yml) | Native engine |
| [`.github/workflows/desktop-builds.yml`](../.github/workflows/desktop-builds.yml) | Linux and macOS builds |
| [`.github/workflows/linux.yml`](../.github/workflows/linux.yml) | Linux |
| [`.github/workflows/phone-sound.yml`](../.github/workflows/phone-sound.yml) | Phone sound helper |
| [`.github/workflows/pyav-vaapi.yml`](../.github/workflows/pyav-vaapi.yml) | PyAV with VA-API (Linux) |
| [`.github/workflows/v1-pictures.yml`](../.github/workflows/v1-pictures.yml) | V1 pictures (real Windows, macOS and Linux) |
| [`.github/workflows/vst.yml`](../.github/workflows/vst.yml) | VST helper |
| [`.github/workflows/webengine-codecs.yml`](../.github/workflows/webengine-codecs.yml) | Page engine with H.264/AAC |
| [`.github/workflows/windows-installer.yml`](../.github/workflows/windows-installer.yml) | Windows installer |
| [`.github/workflows/windows-sanity.yml`](../.github/workflows/windows-sanity.yml) | Windows sanity (2-core pinned) |
