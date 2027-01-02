# What the log says for each fix

The day log (`Documents\SprigCast\Logs\sprigcast YYYY-MM-DD.log`) should show every fault we have fixed, so that if it
comes back, or something like it shows up, the log already says so. This page lists the faults from the 0.7 test
builds, the line that shows each one, and what was added where the log said nothing.

## The rule for every fix

The user asked for this on 2026-12-31: "for every fix we done make sure the log is updated to track it and similar
issues in the future so that it can be as accurate as possible".

1. Before you fix a fault, find the line that showed it. If nothing in the log showed it, the fix adds one.
2. The line should catch the kind of fault, not only this one case. For example, a key that names a sprig the garden
   no longer has is logged whatever removed the sprig.
3. Say what is so, in plain words, with numbers where they help: what happened, how many, how long. A warning means
   something is wrong. A normal event is `info`. Nothing guesses.
4. Keep it light. Log a line once, or when what it says changes, never every frame or every tick. Don't put a check
   in a hot path just to log it.
5. Nothing personal goes in: ids such as `part-43` are fine, but no sprig or bloom names, chat, channel names or
   keys. `core/privacy.py` scrubs the rest, but don't lean on it.
6. Add a test that reads the line (`caplog`), and add the fault to the list below.

Stream summary words (2027-01-02, user: "dont need misleading information"): Stream health's "Mostly smooth" line
spread one place's dropped frames over every place (TikTok's 354 of 211,472, 0.17%, read "under 0.1%"); it names
the place and its own share now. The stream report's `stream summary: N frames drawn late (X%): ...` no longer says
"this PC couldn't draw them on time" (said with the graphics card 26% used) and gives small shares as 0.02%, not
0.0%. The cause of each stretch of late frames is already in `status word: Busy (N frames drawn late ... (the
graphics card only N% used, the CPU N% busy))`.

## Faults from builds 15 and 16

| PR | The fault | The line that shows it |
|---|---|---|
| 3091 | Alerts showed a Points card for a redeem its plugin refunded (a second Roll Call in one day) | **New:** `rewards: a redeem of <reward id> was given back by its plugin; Alerts leaves out its card` |
| 3092 | A first Control API request held the window 354 ms | `the window didn't answer for N ms; it was at ...` (stall watch) |
| 3093 | Account links said nothing when they worked | `account: linked <service>`, `account: <place>'s picture didn't come (...)` |
| 3094 | Settings froze 2.4 s; stray windows while it opened | stall watch; `blink: a stray window shows: ...` |
| 3095 | A linked vertical sprig's own keys went from Hotkeys | **New:** `link: <id> lends N key(s) on itself to <id> while linked`, `unlink: <id> takes back N key(s) it lent to <id>` |
| 3096 | Tier Vote handed a late painting to the wrong side | the `TypeError` / `AttributeError` traceback and `native engine: <why>; starting it again` |
| 3097 | Critter Bingo's Test went blank | `pop-up preview: <kind>'s <event> could not be played` with its traceback |
| 3099 | Settings search and Hotkeys held the window | `settings: laying out N cards took X ms (slow K times on this page)` |
| 3320 | Memory rose 24 MB every 10 minutes with one busy bloom on air and nothing pressed (the user's PC, build 18, 2027-01-01). One thing found that adds to it: each new drawing plan for the engine, and each look through the garden, stayed when a tidy came right after it | **New:** `drawing plan: N new ones for the engine in 10 min, for <filters / the blooms on air / ...> N` when it's more than one every 10 s; `python cleanup: ... N kept; more than last time: <kinds>` names what is really still in use |
| 3101 | Clips leaving a stream started a third set of encoders (1,909 frames lost) | `clips of <canvas> moving to ...` / `now from ...`; the count of encodes counts every one now |
| 3102 | A removed sprig's keys stayed saved and kept their combos | **New:** `remove: N hotkey(s) on <id> went with it`; **new**, for keys left behind by any other way: `hotkeys: N saved key(s) name a sprig or thing the garden no longer has: ...` (once, when that list changes) |
| 3103 | A stuck Sapwood was never freed | `engine: the frame thread didn't stop in 5 s; ...`, `engine: the one left behind ended its frame; ...`, `native engine: N stuck ones are left behind; ...` |
| 3104 | A recording's first 3 s said Struggling | `status word: ...` |
| 3107, 3108 | Random Clip Player's pop-up opened as "Steps" over nothing | **New:** `settings: <kind>'s pop-up has no step to show (nothing in it can be set)` (once per kind, for any plugin) |
| 3111 | A recording's first second said the PC is behind | `<file>: written by the engine (..., opened in N ms ...)` |
| 3112 | Picture sprig settings didn't open (`NameError`) | the traceback (`sys.excepthook` writes it to the log) |
| 3114 | A lent key fired the old action ("That hotkey's plugin isn't added any more") until Settings was applied | **New:** `hotkeys: the listener follows the garden's keys (N new, N gone, N changed)`; **new:** `plugin hotkey <id>: no added plugin has it (...)`; **new**, for one combo on two keys: `hotkeys: <combo> is set for N keys; only <key> fires, not <keys>` (once, when that changes) |
| 3115 | Going live lost a recording's first frames | `NVENC: a graphics device of their own for the stream's encoders, ...` (or the warning when there is none) |
| 3116 | Ending a stream with Clips on slowed drawing | `clips of <canvas>: the stream's encoder rests, ...` |
| 3125 | The News ticker stood still, then jumped, at each late frame (63 in half an hour on the 24/7 Mac, too few a minute for the late-frames line) | **New:** `engine: words that slide (such as the News ticker's) stood still for each late frame: N of M frames ran late in the last 1800 s (...); most of it <step> X ms` (at most once every half hour while words slide) |
| 3131 | A captured screen that stood still was drawn again and again on Linux (60% of a core in the Ubuntu VM) | `capture: <id>: the last N min, X new pictures a second (...), read from X11 (or how else); ...` now for screens Python reads too; **new** at its end: `M more were the same as the one before and weren't drawn again` |
| 3136 | The stream history called long 24/7 streams with a few short auto-pilot dips network trouble, and the Stream doctor then said the upload carried 3.3 Mbps and stopped going live (24/7 Mac, build 16) | **New**, at each stream's end: `upload: the stream history keeps this stream as clean|network trouble at N kbps (place 1: X% dropped, N reconnects, X% of the time lowered; ...)`; **new**, as Optimize runs: `optimize: <what the stream history says and any limit it puts on the plan>` |
| (this PR) | Garden Check said "Encoder 59% busy · no room for more" with nothing live and only Clips running, though going live moves Clips onto the stream's encoder ("Same as stream") | **New:** `garden check: encoder N% busy with N encode(s), N of them Clips' own (they move onto the stream's when it goes live): room|no room` (once each time the verdict changes) |
| (this PR) | A cancelled Optimize still kept the upload it measured (36 to 30 Mbps) and logged "the PC carries up to 0p0 ... 0 of 0 change(s) set"; Optimize's one-click run streamed its hidden test to Twitch without asking (Dew, build 18) | **New:** `optimize: canceled during the checks (N of M done); nothing was changed or kept`; **new:** `optimize: the measured upload N kbps (<source>) is kept for the Stream doctor` (on Apply only); **new:** `asked: optimize: Twitch test stream` and `optimize: the hidden Twitch test stream is allowed from now on|was declined: ...` |
| 3138 | The first third of a second of a clip or recording had no sound | **New:** `writer: a recording's or clip's sound starts N s after its picture` (once a file, only from 0.1 s up) |
| 3151 | Critters jerked in fights: a sprig was drawn every 2nd frame though the frame had plenty of room | `source <id> (<kind>) takes N ms a frame: drawing it every 2 frames to keep the canvas on time (frames take A of B ms)`: **new** in it, how full a frame was. **New:** `source <id> takes N ms a frame: drawn every frame all the same, frames have room (A of B ms used)` (once in 30 min for each sprig) |
| 3141 | A switch to Main held the window 840 ms: Clips restarted for the new path's shapes, the window waited for the old encoder, and the clips encoder's memory map held every thread | **New:** `clips restarted for new settings or a new path: held the window N ms` (from 100 ms); **new:** `memory map: <encoder> starts N s after a garden or path switch; no map now` |
| 3148 | The first load of Main read every alert's sound back to back, and every thread waited 865 ms | **New:** `alert sounds: N read ahead in X s, one at a time, from 2 s after the garden loaded (M asked for by an alert first)` (once per load) |
| 3168 | A capture card in Custom device mode was asked for 60 a second, which it doesn't have (59.9999), at every opening | `media: the camera refused <mode>: <why>` (right after `media: a camera opened with <mode>`): already there, now gone for such a card. Many a day for one card = a mode asked first that its list doesn't have |
| 3160 | A Control API refusal (Kick rewards off) logged an ERROR with a whole traceback (24/7 Mac, build 16) | **Now:** `background job <name>: refused (<kind> [code])`, one INFO line without the refusal's words; a real fault still logs `background job <name> failed` with its traceback |
| 3165 | Plugin settings sent again on every garden send were applied again each time (Picture Peek, Critter Bingo on the 24/7 Mac), held the main loop | The engine keeps what it was last given and skips the same settings; an update still logs as before |
| 3165 | A python tidy held the window 427 ms at rest on the PC while it counted what it kept, one object at a time | `python tidy took N ms (...)` as before; counting is done in C now |
| 3165 | `after the garden switch: looked through everything` came 16 min after the switch and read as if the switch had just happened | **Changed:** `at rest N min after a garden switch: looked through everything in N ms (private N MB before)` |
| 3165 | A capture card's silence (the console off) was a WARNING 13 times a day, after every bloom switch | **Changed:** `sound <id>: only silence from ... Is the console sending sound over HDMI` is INFO for a capture card and said once a run per input |
| 3165 | `community: a plugin reward picked` 114 times named nothing | **Changed:** `community: <plugin key>'s reward picked` (the key, never the reward's title or id) |
| 3165 | `housekeeping: tidy took N ms` 918 times a day at 16 ms | **Changed:** said only from 50 ms (three frames), once a minute at most |
| 3185 | Switching to a big garden made everything wait 470 to 750 ms, and no line could name what held it | `everything waited N ms` now goes on: **new** `only Python waited: in its last M ms <thread> used X ms of CPU (Y in the system itself), now at ...`, or `... no Python thread worked ...: one held Python's lock while it waited for something else`, or `the whole of SprigCast was kept from running for N ms of it` (the PC, not Python) |
| 3188 | A screen that looked still was still drawn again 3 to 9 times a second on Linux: a text cursor blinked, unasked, in the bloom's name on Build and the capture filmed it | `capture: <id>: the last N min, X new pictures a second ...`; **new** at its end: `N of M new ones looked at changed in one small spot only (the last WxH at X,Y)` (screens Python reads; one picture looked at every 10 s) |
| 3201 | The pause told at each switch to Main (471 to 748 ms) was mostly the stall watch's own work: it read every thread's stack while many threads shared Python, and counted that as a wait of everything's. Python really was short: the whole garden was walked again for every frame (`SPRIGCAST_WALK_ALWAYS=1`: as before) | `everything waited N ms` counts only the time the watch slept too long; **new** `Python was shared by many: this watch's own N ms of work took M ms; in its last K ms <thread> used X ms of CPU ...` (from 250 ms, at most every 10 s) |
| 3201 | A stream link's sum said "in the last 5 minutes" about 14 | `stream link to <place> in the last M minutes: N pictures ...` and `enhanced stream quality N in the last M minutes ...` name the real time since the last one |
| 3177 | An app's source.set over the Control API in a switch to Main packed the whole garden for Undo at once and held the window 396 ms, and the log couldn't say which app it was | **New:** `control: <app> asked <requests> and held the window N ms` (from 150 ms, once a minute per app; the app's paired name or its own word, never its key). A change from inside SprigCast through the API (a plugin) is said as `control: plugin <name> (<function>) changed <what> through the API and held the window N ms`. The Undo step of either now waits for the switch to settle, and `undo: a step for a change from ...` still names who made it |
| 3177 | `nothing shows or sends the horizontal canvas; its sources rest after 10 s` read as if they had already rested | **Changed:** `nothing shows or sends the <canvas> canvas now; its sources rest in 10 s if that lasts` |
| 3186 | Twitch alone 1 to 4 s behind on a shared encoder: the auto-pilot stepped the bitrate back up following Kick's empty buffer, and Twitch dropped 356 frames (24/7 Mac, build 16) | **New:** `shared stream <canvas>: <place> alone is N s behind; the bitrate stays at K kbps (no step up) while it skips frames` (once each time) |
| (this PR) | The status word said `Busy (the stream to TikTok dropped N frames ... (the encoder or this PC couldn't keep up))` at 22 to 39% CPU, as TikTok's connection skipped frames to catch up (New Year live, build 17) | **Changed:** `... (the connection: it fell behind and skips frames to catch up)` when the place losing frames was skipping them |
| (this PR) | Kick took the horizontal bitrate to 1750 kbps and the log named only one place, so it couldn't say whether Twitch was behind too or the home upload was full; "and 4 more like it held back" hid four bitrate steps (New Year live) | **Changed:** `shared stream <canvas>: auto-pilot bitrate N kbps (...); each place: Twitch 0.1 s behind, sending 4,980 kbps; Kick 3.1 s behind, sending 1,210 kbps (6,190 in all)`, and every step is written |
| 3271 | The window stood still for 0.3 to 1 s while setting up, not live (the user's PC, build 18): the sound thread looked at every silent web page on each block, and each picture for the face filters' gallery started a thread of its own | `the window didn't answer for ...` names it: sprigcast-audio at `native_mixer.py ... _settings` or `source_tracks`, or the window at `threading start < engine.py grab_source`; `Python was shared by many` gives sprigcast-audio's share |
| 3213 | An app's item.remove left a sprig's placement behind each time (six in the user's build 17 garden), which source.remove couldn't reach | **New:** `control: item.remove took a sprig out; its placement went too` and, at a garden's load, `garden: N placed-sprig entries nothing used were removed` (kept when anything else in the garden names it) |
| 3207 | Approve from the phone: a viewer's request, meme or drawing allowed or skipped from the phone left no line, so "it showed by itself" couldn't be told from a phone's Allow | **New:** `needs you: a <kind> allowed from an app` / `... skipped from an app` (`needs: answered from a phone (anywhere): a <kind> allowed / skipped` when a phone away from home answered) (the kind only, never the viewer's name or what they asked); an old list's second answer is refused `not_found` |
| 3207 | Hand-off to the phone: nothing said why the PC's stream ended, or how long the hand-off took | **New:** `hand-off: the stream ends in 5 s (Be Right Back on air / not set, details of N places asked)` (or `dry run, the stream stays live; ...`), `hand-off: details of N places ready M ms after the start`, then `hand-off: ended the stream on the PC M ms after the start` or `hand-off: dry run done after M ms, the stream stays live (bloom back / left)`, `hand-off: canceled, the stream stays live on the PC`, `hand-off: the stream had already ended`, `hand-off: <platform>'s details didn't come (<error>)`, `hand-off: Be Right Back didn't go on air (<code>)` |
| 3222 | Canceling a hand-off to the phone kept the stream live but left Be Right Back on screen (Dew, PC trial of 2292d8f4) | **Changed:** `hand-off: canceled, the stream stays live on the PC (bloom back / left / not back)`; **new:** `hand-off: the bloom before Be Right Back couldn't come back (<code>)` |
| (this PR) | After a hand-off Cancel (or dry run) the vertical canvas got the horizontal canvas's bloom, not its own (Dew, PC trial of 407b7c6c) | **Changed:** `hand-off: the <canvas> bloom before Be Right Back couldn't come back (<code>)` names the canvas; each canvas is put back on its own |
| 3277 | The whole preview moved about 14 times a second with a webcam in a dark room (Dew's recording of build 18, 2027-01-01), and the log held no pictures a second for either | **New:** `preview <canvas>: N pictures a second shown for 5 s, M wanted: the engine draws ... and made ... (the card was too busy for one K times a second), the render thread fetched ...`, `preview <canvas>: no longer short of pictures ...`, `<id>: the camera gives N pictures a second, M were asked for`, `... again, after N s`. A still bloom says nothing. Off: `SPRIGCAST_NO_FEW_PICTURES_LINE=1` |
| (this PR) | Kick's tags couldn't be set through the API, and a title-only save while Kick answered nothing (offline, before each 24/7 go-live) sent an empty tag list that would clear tags set on Kick's site | **New:** `details: Kick kept N of the M tags sent` after an API tag change and `stream details: Kick kept N of the M tags sent` after any Kick save that read fewer back (the pop-up says which), when Kick's read-back differs (Kick's tag rules aren't in its API docs); the existing `stream details: kick saved` line now never hides a tag wipe: without tags sent, none are sent to Kick |
| (this PR) | A YouTube hand-off made a new broadcast on the phone, so viewers stayed on the PC's Be Right Back (Dew 01-01) | **New:** `hand-off: the phone joins the PC's YouTube stream` / `hand-off: YouTube shows no live stream on the PC's key, the phone starts its own` / `hand-off: YouTube's live stream couldn't be looked up (<error kind>)` |
| (this PR) | Live on YouTube with nothing waiting on the key: 2 minutes sent, nobody could watch, SprigCast said live (Dew 01-01) | **New:** `youtube shown: YouTube shows no live stream on this key N s after the start (nothing was waiting on it?)`, `youtube shown: YouTube shows the stream (looked N s after the start)`, and the status word `Struggling (YouTube isn't showing this stream)` |
| (this PR) | details.get said waiting 45 s in while Studio showed Live; a waiting stream was gone minutes later (Dew 01-01) | **New:** `stream details: youtube's stream is <live / ready / complete / none ...>` |
| (this PR) | viewers.counts had no YouTube broadcast 45 s into a live (the next read was a minute away) | **New:** `youtube viewers: YouTube shows the stream now` |
| 3278 | Build 18's memory climbed at rest (406 to 495 MB in 25 minutes on Linux, the same on an Apple chip Mac): each round of Pond Cast left its old card's pictures with the engine, and Doodle Patch kept a made card, or half a MB, for every drawing in line. The memory map said only what the engine held in all | **Changed:** the `memory map` line's engine part ends with `parts of N drawn cards X MB (most: <id> Y MB in K, ...)`. A card whose Y or K grows with each round leaves pictures behind. Off: `SPRIGCAST_OLD_ART_STAYS=1` |
| (this PR) | A YouTube-only live turned Twitch's Shield Mode off (Offline Lock "live again", Dew 01-01) | **New:** `bot defense: live, but not on Twitch, so Offline Lock keeps Twitch chat as it is` |
| (this PR) | The phone couldn't get the TikTok key saved in SprigCast (hard to type on a phone; user 2027-01-01) | **New:** `phone keys: N TikTok places handed over, M left out (no server URL saved)` |
| 3316 | Each recording, stream or clips start kept about 0.4 MB until SprigCast was minimized: its finished encoders point at each other, and the tidy had set them aside (long run, 2027-01-02) | `at rest N min after a recording, the stream or clips stopped: looked through everything in N ms (private N MB before)`, at most once after each. `python cleanup: N objects were left in cycles and are freed` beside it says how much there was |
| 3245 | A mic and a capture card both went quiet for 1.6 s while live, and the log said only "its sound system paused", whoever held it up (a tester's E2-7110, build 17); a late look by Python could even say it of sound that was all there | **Changed:** `sound <id>: <device> gave nothing for N s, then went on (...)` now says which: `Windows passed on no sound; SprigCast looked all the while, at most N ms apart`, with `N s it recorded meanwhile never came` or `the device itself recorded nothing meanwhile`; or `this computer was too busy: SprigCast's reader got no turn for N s`; or `its device was gone, then came back`. Nothing is said when nothing was missing |
| 3302 | After + Add > Picture or Web Page the preview was an empty checkerboard until a row was clicked (Dew, build 18): it showed the new sprig alone, with nothing picked yet | **New:** `add: <id> is in; its bloom shows whole again`, or `add: <id> was canceled; its bloom is as it was`, after its settings close |
| (this PR) | Hand-off looked up the horizontal YouTube key while only the vertical place was live, so the phone made a new broadcast (Briar 01-02) | **Changed:** `hand-off: the phone joins the PC's YouTube stream (the <canvas> place)`, with `; the <canvas> one ends with the PC` when both are live |
| 3297 | Ready-Made Commands, Replies and Add a Sap kept 4 to 6 MB each time they were opened, and Sound Types, Rewards, Chat and Phone Screen 0.2 to 0.5 MB, with nothing in the log (2027-01-02) | **New:** `pop-ups: N closed <window> still held in memory`, 3 s after a pop-up closes, from the third one of a kind, again only when it has doubled. No such line is the right answer (tests/test_memory_each_window.py) |
| 3297 | A Settings page closed right after it opened stayed in memory whole, about 1 MB each time: PySide keeps a `QTimer.singleShot(0, owner, call)` for good when its owner goes first (found by GitHub's check, 2027-01-02) | **New:** `later calls: N let go so far, their window closed before they ran`, at the 1st, then each time it has doubled. It says how often it would have happened; it is no fault (tests/test_later_calls.py) |
| 3257 | Interact for a game page opened from its settings card closed with the card when the user clicked outside it; a sprig holding only a page had no Interact on right-click | **New:** `interact: <id> opened`, `interact: <id> closed`, `interact: <id> kept open after its settings card closed` |
| (this PR) | Once a sprig in no bloom lets its name go (PR 3260), two sources can share a name, and an API name lookup could pick the leftover (Bramble 01-02) | **New:** `control: N sources share a name; the one a bloom shows was taken` (or `listed first (no bloom shows any)`) |
| (this PR) | item.remove left a sprig taken out of its last bloom in the garden, while the window's Remove deletes it (user 2027-01-02, "Delete it, with Undo") | **New:** `control: item.remove took N sprig(s) out of their last bloom; they went too`; item.remove answers sprigsRemoved |
| 3290 | A Web Page sprig whose link was plain text ("not a link at all") was tried again every 3 s for ever (40 warnings in 2 min), then said "Reloaded itself" | **New:** `browser source <id>: its address isn't a link, so nothing loads` (once, when it becomes so); its status says "That isn't a link: check the page's address" |
| 3258 | A window capture gave 51 to 55 new pictures a second on a 60 fps canvas (the user's PC, 2027-01-01): a picture looked at a moment late made the next one "too soon", and it was let go | `capture: <id>: the last N min, X new pictures a second ...` showed it; **new** in `capture: closed in N ms (...)`: `N shown, M let go as sooner than wanted` (many let go on a 60 Hz screen = this fault) |
| 3266 | Stream Details said "Kick didn't send your details" while Kick had sent the title (Dew, build 18) | **New:** `stream details: kick left out the <title / category> (filled from your last save: ...)`; the note names only what came from the last save |
| 3269 | A filter slid off a quickly moving head (user, 2027-01-02): it was placed from a look older than the picture on screen | **New:** `engine: a camera's pictures wait N ms for their faces` as the wait starts and `engine: a camera's pictures no longer wait for their faces (N shown, M ms after they came, W wanted)` as it ends (M far over W: the camera or the card is behind). No start line with a filter on: nothing waits |
| (this PR) | A Custom RTMP place switched on but with no key ("Needs a stream key") still added its bitrate to the Destinations upload, 10.3 to 16.5 of 30 Mbps (Dew, build 18) | **New:** `going live: the upload leaves out N place(s) switched on but not ready (no key or server URL)`, said when that count changes |
| (this PR) | After a recording converted to MP4, the Recording Saved note named the deleted .mkv, and the toast said "Repotted" (Dew, build 18) | **New:** `recording: the saved note names N file(s), M of them converted to MP4`; the note now waits for the MP4 and the toast says "Converted to MP4" |
| (this PR) | Save Replay left an .mkv while recordings became .mp4 (Dew, build 18) | **New:** `clips: N of M clip file(s) converted to MP4`; with "save as MP4" on, clips are converted too before Clip Saved shows |
| (this PR) | YouTube Privacy stayed on Private after a test, with nothing saying the next real stream goes out private (Dew, build 18) | **New:** `stream details: youtube privacy is <private / unlisted>, so the warning shows`; Stream Details shows "Only you can watch" / "Only people with the link can watch" under Privacy |
| (this PR) | A changed scam list held the window 440 ms while live as it was sorted (Maple, build 17, 24/7 Mac) | **Changed:** `scam sites: N domains loaded (fetched and sorted in N ms, N pieces)` |
| (this PR) | Removing a bloom through the Control API took its sprigs (Test Garden's Acorn Toss and Word Bloom) with their settings, said nothing, and skipped the keep rules (Dew, overnight 01-02, G24) | **New:** `control: bloom.remove took N sprig(s) no other bloom held with it`; remove_bloom follows drop_unused_part (folder, Live states, named elsewhere stay) and bloom.remove answers sprigsRemoved |
| (this PR) | A garden switch left no line, and a quick Ctrl+1 to Live left none either (Dew, overnight 01-02, G25) | **New:** `gardens: switched to garden <id> (N blooms, N sprigs, N sources) in N ms`, `mode: already on <Live/Build>, nothing to switch`; `mode: the switch to ...` is said for every switch, with "(slow)" past 120 ms |
| 3314 | With the Settings search's words kept (3288), a search list that had dropped down crashed SprigCast as the closed Settings window was deleted (3314's CI, twice; 5 runs in 6 here) | **New:** `settings: the search list was open as Settings closed; closed with it`; Settings lets go of its search list first as it closes |

Looks only, nothing for the log to say: 3098 and 3113 (Tier Board), 3105 (status pill), 3106 (Garden Check
words), 3120 and 3121 (plugin settings, open).

From the build 14 logs, already logged: 3076 (`writer: N% of its sound ... was encoded once ...`), 3086 (`... was
dark for a moment as it started; it stays open`), 3088 (`blink: a stray window shows: ...`), 3089 (`start: the window
was made in N ms (...)`).

Build 17 check (Dew, the switch to Main): `video requests: the player has this run's page address (<id>), with no Undo
step` once a run; seeing it at every switch means the page's port changes again. Alert sounds are read from 2 s after a
garden loads, so `alert-sounds` in an `everything waited` line in the first 2 s would be an alert's own sound.

Build 17 (the user: Settings on Video Requests opened nothing): `settings: <id> is a group of things, so it opens in
place, with no pop-up` when Settings is pressed on a sprig that holds several things. For a plugin's own sprig it should
never show: the plugin's pop-up opens, also from a sprig that holds just that sprig.

Build 18, the New Year live (Thyme, 2027-01-01): `break guard: a break started (its time came|by hand), N s, the
Break bloom goes on air|no Break bloom found, with a Twitch ad|no ad` says why Be Right Back came on;
`break guard: the break is over; what was on before goes back on air|the Back To bloom goes on air|no bloom to go back to`
and `break guard: the Ending bloom goes on air` come just before the guard's other switches;
`break guard: the stream limit is in N s (then the stream ends by itself|a note asks); a note offers One More Hour`;
`break guard: One More Hour|Not Now|End the Break pressed on the note`. `plugin <kind> <id>: on (chat only: it plays in
chat, with no picture and no sound)` replaces "asleep: not on screen" for a game set to Hide, Chat Only.
`rewards: reading the Twitch sign-in from the settings took N ms` (only above 100 ms; read every 5 s at most).

Build 18, chat-only redeems (Thyme, 2027-01-01): `redemption in chat only: <plugin>, no turn on screen` (info)
where a plugin in Hide, Chat Only used to write `redemption on screen: <plugin> for 20 s` and hold the line.

Build 18, fonts (Thyme, 2027-01-01): Qt's own `Populating font family aliases took N ms. Replace uses of missing font
family "X"` names a font some drawing asked for that this computer lacks: use `["Nunito", *system_fonts.sans()]` there.

Plugin settings, 2027-01-02: text boxes, drop-downs and colors take their setting's name too, and `pop-up …: N
controls have no name for screen readers` now counts them (it only looked at buttons and number boxes, so nine
plugins' unnamed boxes never showed).

Plugin settings tried before Save (Dew, build 18): `plugin <kind> <id>: settings tried on the canvas, not saved (keys)`
while its pop-up is open, and `settings put back as saved (keys)` after Cancel. Both used to read `settings changed`, also
when nothing was touched. `settings changed` now means the garden's own settings did.

Plugin cards that say where they are (overnight check of build 18, E3 and E23). "On" on a card in Tools > Plugins said
nothing about whether viewers see it. Now: `plugins: <id>'s sprig was in no bloom, put in the one you're on`,
`plugins: a card's link opened its sprig in Build`, and `plugins: <id>'s settings opened from another plugin's row`.
Critter Faces switched off says `critter faces: switched off, no camera wears it`, so a missing filter isn't taken for a
face that wasn't found.

Still open when this was written: 3117 adds a pop-up's title to `pop-up <name> took N ms to come up` and timing lines
for Sound strips. 3119's hold showed in the stall watch.

Build 17 trial 2 (Dew, switch to Main): `sound: N new strips took N ms (making N, placing N of which N into the row), N
still to make, hidden|on screen` now says whether the row was on screen and how much of the placing was the row itself;
hidden strips wait 120 ms from the first one on, not only between turns.
Build 17 trial 2 (Dew, window list): `hotkeys: the search 'words' took N ms (cards moved into the one list | cards moved
back | the same layout, N cards shown, N rows)` when a Hotkeys search holds 100 ms or more. The Voices mic box no longer
shows before it has a parent, so `blink: a stray window shows: QComboBox ... voices_window._fill_mics` should not come back.

Build 17 trial 2 (Dew, window list part 2): `larger preview: the expand mark was pressed (kind, enabled …)` and
`larger preview: a click on the mark came to the picture under it` show whether a press on the mark arrives;
`menu: moved to fit the screen, N rows N px tall, from y N to N (pointer at N, room N-N)` when a menu is moved;
`plugin steps: the pop-up would scroll N px while still N tall of N: its middle keeps N` when the middle is not shrunk
because the pop-up is still growing; `build: fitting the lists to their rows took N ms`; `plugins: N of N cards made at
once in N ms (…)`.

Build 17 trial 3 (Dew, first garden switch after start, 376 ms in `_refresh_properties` on Live): Build's inspector
refreshes once it shows; `inspector: the refresh put off until it showed took N ms` (INFO at 50 ms or more).

From the PC's log on 2026-12-31 (Dew): a plugin whose settings differ in the garden just switched to says `plugin <kind>
<id>: settings loaded with another garden (...)`; `settings changed (...)` is only for a change in the same garden. A
local page that is only listening (Video Requests' player) is no longer named in `everything waited N ms; busy then: ...`.

Phone Go Live fruit (Briar, 12-31: the four fruit drew nothing because `assets/face/fruit/` wasn't one of the folders
pubspec.yaml packs): the phone's log says `face: fruit <id> has none of its pictures in the app, so it isn't drawn`
(warning) after a `face: picture not read (...)` for each file. A test checks every picture faces.json names is in a
listed folder.

Letter Race on the 24/7 Mac (Maple, build 16: the window waited 0.4 to 0.9 s while the whole board was painted 10 times
a second): `letter race: drawing the board took N ms (answering, N of N parts painted, and N more since the last line)`
(INFO at 50 ms or more, at most once a minute). While only the time runs down, 1 or 2 parts should be painted; a high
number there means the board is painted whole again. The time includes waiting for Python's lock, so a slow line with
few parts painted points at another thread.

Phone Go Live reconnects (Briar, 12-31 live: after each drop Twitch and Kick refused 6 to 11 new tries with EOF for about
30 s, still holding the dropped stream): a place the phone drops itself now closes with a reset so the server lets go at
once. `<place>: the server still holds the dropped stream N ms after the drop; it refuses new ones until it lets go`
(warning, once a drop) and `<place>: live again N ms after the drop (N refused)` (info). The streamer sees "<place> is
letting go of the last connection. Back in about 30 s." instead of "Lost <place>. Trying again". Network rungs under
1 Mbps are named in kbps, so a step up and a step down no longer read the same.
Phone Go Live critters (Briar, 12-31: Sloth Face, Bunny, Bear Cub, Fox, Kitty and Lion had no ears on the phone):
`face: critter <id> (N ears[, a mane])` (info) once when one is put on; `face: critter <id> not read: ...` (warning)
when its faces.json entry can't be read, after `face: picture not read (...)` for a missing file.
Build 17 last trial (Dew, Clip Player reopened from the inspector, middle 836 -> 568 -> 385 before it showed): the
pop-up's scroll is read once, a turn later and only once it is on screen; `plugin steps: the pop-up would scroll …`
lines then come at most once per change, never in a cascade.
Build 17 last trial (Dew): a Hotkeys search on screen waits SEARCH_PAUSE_MS (220 ms) after the last letter; the
`hotkeys: the search …` line now names the layout change correctly (the words are already new when it reads them).
Phone accounts (Petal ACCOUNT-SPEC part 3, user 2027-01-01): each Sign In a Phone step has one line and never the
code or its link: `account: a phone sign-in code was made (works once, N s)`, `… the phone code is hidden (live or
recording) until Show Code`, `… a phone asks to sign in (android)`, `… the phone was allowed in`, `… the phone
sign-in was denied|canceled (the code ended)`, `… the phone sign-in code ran out`; `account: a device was signed
out (one session)`. The code's state is asked every 2 s for 30 s, then every 4 s, only while it is on screen.
Account waiting to be deleted (part 3b): `account: this account is waiting to be deleted (at …, this PC's time)`
once when first seen; `account: Keep My Account worked|didn't work …`; `account: the sign-in here is over 15
minutes old: Delete waits 24 hours`; `account: delete starts in 24 hours|done at once`.
Build 18, Dew's build 17 PC list: `settings: Enter stayed in <box> (Save not pressed)` (Enter in a search box, which
used to press Save and close Settings; Hotkeys' search runs at once on Enter); `plugins: <id>'s card made again
after it was added (N ms)` (only that card, not all of them); `undo: a step of N KB took N ms to pack (on a worker)`
(an Undo step is packed off the window's thread); plugin number boxes take their setting's name, so `pop-up …: N
controls have no name for screen readers` no longer lists CountBox.
Build 18 first openings (Dew, build 17 last trial): `settings: putting the <page> page in its place took N ms` (50 ms
or more) shows a page moved into Settings slowly (its own page now, no holder: one move, not two); the Plugins
window reads the store on a worker after a save (`background job plugin store failed` if that read fails).

Phone account (Briar, 2027-01-01, new): `account: code claimed, waiting for the PC` (never the code), `account: code
refused (<status> <error>)`, `account: waiting for the PC got <status> <error>` for an answer it doesn't know,
`account: signed in on this phone`, `account: signed out (the sign-in ran out | from another device | the account was
deleted)`, `account: a session from before the app was put back, dropped`, `account: phone backed up (N bytes[, by
itself])`, `account: phone backup refused (<status> <error>)`, `account: phone backup didn't reach the service`,
`account: phone setup brought back (N settings)`, `account: not read (...)` when the Keystore/Keychain can't be read.
Each says only what happened, once; no names, codes or sessions.
Phone Go Live effects kept (Briar, 2027-01-01): `go live: last effects back (voice <id|off>, face <id|off>)` (info) once
when the kept picks come back at the live screen; `go live: last effects not read (...)` (warning).
Discord plugin (Bluebell, 2027-01-01, new): `discord: settings saved (going live on|off|on, no channel, chat …, clips …,
screenshots …)` (info, never the webhook); `discord: <what> sent` (info) per post; `discord: <what> refused (401|403|404):
the webhook was deleted or its address is wrong` and `discord: <what> not sent (Discord answered N: …)` (warnings);
`discord: <what> too big for the channel (name (N MB)); sending its name instead` (info); `discord: live for N min
already: no going-live post` (info); `discord: the <step> webhook isn't a Discord webhook address` (warning);
`discord: Connect came back without a webhook (the sign-in helper needs its update)` (warning).
Discord plugin, round 2 (2027-01-01): `discord: the going-live post's new title sent` (info) when Update the Post
edits it; `discord: the stream's title couldn't be read (<error kind>)` (info, the post goes without it);
`discord: a Twitch clip sent` / `discord: a Twitch clip by a bot left out` (info); `discord: Twitch's clips couldn't
be read (<error kind>)` (info, tried again a minute later).
- `discord: the alerts or mod log check failed` (warning, with the error): the Discord plugin's Alerts or Mod Log batch broke; its posts stop until the next check.
- `discord: no moderation log to follow` (debug): an older SprigCast without `mod_log.listen`; the Discord Mod Log step posts nothing.
- `moderation log: a listener failed` (warning, with the error): a plugin that follows the moderation log (the Discord Mod Log) broke on one row; the row is still kept in the app's own log.
- `discord: a test post sent` / `discord: a test post refused (404)…` (info / warning): a Discord step's Test button; a refusal means the webhook was deleted or mistyped.
- `discord: the going-live post's picture sent` (info): Twitch's stream preview added to the going-live post five minutes in.
- `discord: no VOD for the recap (…)` (info): the recap went without a VOD link (VODs off, or Twitch not signed in).
Build 18, the New Year live (2026-12-31, build 17): TikFinity was closed for the whole TikTok LIVE, so 18 lines waited
120 s each and were dropped, the log called them sent, and nobody was told. Now such a line is refused at once (`chat
bot: a tiktok line didn't go out (TikFinity isn't open, ...)`), `tiktok send: the streamer is told lines aren't getting
out (<why>)` shows when the window said so (once an hour at most while it lasts, also at going live on TikTok), and a
line TikFinity still has to take is `chat bot: line queued for tiktok (<who>)`, never "line sent". The same night
plugins wrote to Kick after Kick had ended: `chat: <what> not said on <place> (not live there)`.
After build 18's trial, a partner critter's "grew" line was never said while the AI took over the Chat Bot's messages
(`chat bot: partner critter XP not given` with `KeyError: 'partners'`; the XP itself was saved, the grow alert was
missed). Now it goes out as it is, and a partner line that fails for any reason says `partners: the <what> line wasn't
said` with the cause, and the grow alert still plays.
Build 18, the third Main switch pause (Dew, build 17 PC, 340 ms with 156-299 ms between strips' turns): while strips
are made a turn at a time the row's layout rests and is laid out once with the last; `sound: N strips shown together
in N ms (the row rested N ms while they were made)` shows it, and `sound: N ms between two strips' turns` should
now stay under 100 ms.
Build 18, Lichen's Linux build 17 notes on Random Clip Player: added from Tools > Plugins into a bloom,
`plugin sprig: clip_player put its own sprig in '<bloom>', filed in Plugins (N made)` (it wasn't filed, so Add a
Sprig didn't list it and its search didn't find it; a loose one is filed at the next start). Its sprig (the player
and its frame, which has no settings of its own) is one row with a gear and "Plugin Sprig" on its card, never
"Group · 2 sprigs".
Phone + PC link on the PC (Petal pc-08/link, Honeysuckle's link): `phone link: Control From Anywhere switched on|off
from Your Phones|Let This Phone In?` (or `couldn't be switched … (the link isn't running)`), `phone link: N phone(s)
linked from anywhere` (the top bar's phone mark, logged when the count changes), `phone link: Control From Anywhere
switched on from Let This Phone In?` for the phone the service names at Allow, or `phone link: the phone was let in,
but the service didn't name it: Control From Anywhere left off` (the code and the phone are never logged), `away
mode: Now / Away's words are wider than their half (N px)` (a language too long for the preview's pick), and `away mode:
settings saved (N cameras to hide, N mics to mute, guard paused|left, bloom shown|none, hotkey set|none)` (no names).
Away started or ended from the top bar, Your Phones or a hotkey says where.
Build 18, Dew's build 17 live pauses (New Year's stream): `preview: sprig sizes waited for a menu (open N s), read as it closed`
(while a right-click menu or other pop-up is up, the once-a-second sprig sizes wait; they held menus 355 and 686 ms);
`stream: a quick pick's look took N ms to set (N choices)` (a pick no longer sets the same look again: 1,148 ms
while the Stream window loaded); `inspector: its rows settled in N ms` (only the inspector's own layouts, not the
whole window's, on a canvas tab change: 306 ms). A sprig's shapes are looked up rather than searched for.
Phone and PC live try (Briar, 2027-01-01, before build 18: the phone's own link code against a real SprigCast): after a
garden switch the phone reloaded only its blooms, so its sounds, media, Phone leaves and commands were the old
garden's. It now listens for garden.changed: `link: the PC switched gardens, loading its lists again` (phone log). A chat
line from the phone with no chat connected on the PC answered sent on all three, cleared the box and went nowhere:
chat.send now sends only where a chat is connected and says `control: a chat line wasn't sent: no chat connected for
kick` (PC, never the words) when none is, and the phone keeps the line and shows "Not sent: SprigCast isn't connected to
that chat."
Phone chat away from home (Briar, 2027-01-01, user: chat on mobile data while the PC is live): `chat: channels for
away from home kept (twitch, kick)` (info) once when chat.status names new channels (places only, never names);
`chat: away from the PC, reading twitch, kick here` and `chat: away reading stopped (the PC answers again | chat
closed)`. YouTube on the phone (Cedar 2027-01-01, YouTube policy III.D.7/III.E.6): the youtubei reader is gone;
`own chat: YouTube left to the PC (official API only)` says a phone stream or away reading skipped it.

Control From Anywhere on the phone (Briar, 2027-01-01, Honeysuckle's link, phase 1): `link: Control From Anywhere
is on for this phone` once when the home link hands over a new secret (never the secret, tokens or room); `link: away
from home, going through Control From Anywhere` when the phone tries the room instead of waiting for Wi-Fi; `link:
the PC is in the room | is not in the room` (PC Offline); `link: connected from anywhere | connected at home`; `link:
home again, leaving the room for the home link`; `link: Control From Anywhere is off on the PC` (the room is gone, or
the home link said so: the secret is forgotten). A sealed frame that doesn't open is dropped without a line (a bad
frame is someone else's, or an old one played again).

Move To This Phone (Briar, 2027-01-01, the hand-off test before build 18; PC half = Root's phone_actions.py):
`hand-off: asked the PC (test run), N places on this phone`, `hand-off: Be Right Back on air, N places' details, M
kept for this phone, T ms`, `hand-off: the PC ended its stream T ms after the ask, starting here`, `hand-off: this
phone's stream starting T ms after the ask` (the gap viewers see is the PC's "ended the stream on the PC" line to this
one), `hand-off: test run done after T ms, the PC stays live`, `hand-off: the PC didn't end its stream in time,
nothing started here`, `hand-off: cancelled on the phone, the stream stays on the PC`, `hand-off: the PC said no
(why)`, `hand-off: this phone didn't start (why)`. Never a title, a key or a viewer's name.

Away Mode on the phone (Briar, 2027-01-01, link board 2; PC half = away_mode.py): `away: on (from the PC's answer)`
and `away: back` each time the phone sees Away change (from its own tap, the PC's Start, a hotkey or a Deck key).
What Away hid or muted stays on the PC's own line, counts only.
A switch in the phone's Away sheet writes `away: guard off for this time (phone switch)` (part names only). When the
phone shows Mic On While Away it writes `away: mic on while away (PC says)`, or `(guessed from sounds)` when an older PC
gives no micOn, so a wrong warning can be traced to its source. The Deck's Away key shows nothing on success (the bar
says it); a failure still shows the PC's refusal.

Build 18, Dew's build 17 live test (a sprig's box changed size and the log never said): `preview: a <kind> leaf's
box changed size by itself, WxH -> WxH` (a window resized, a camera's new mode, a card that grew), at most once every
10 s for the same leaf, with its kind and never its name.
iPhone alerts with the app closed (Hawthorn, 2027-01-01; iPhone's phone log, kinds only, never names or text):
`alerts: Apple gave this phone an address (sandbox|production)` or `alerts: Apple gave no address (<domain> <code>)`;
`alerts: notifications are off for SprigCast`; `alerts: key and words kept` or `alerts: key not kept (<status>)`;
`alerts: this phone's key and address are gone`; then for each alert `alert: <kind> came (opened | kind only: no key on
this phone (<status>) | kind only: the note didn't open)` and `alert: <kind> pressed (open|allow|skip)`. An alert the PC
says it sent with no `came` line on the phone was lost at the relay or at Apple.
Android alerts with the app closed (Briar, 2027-01-01; Alerts.kt through Firebase, kinds only, never names, text or
the address): `alerts: Firebase gave this phone an address` or `alerts: Firebase gave no address (<error>)`,
`alerts: Firebase didn't start (<error>)`; `alerts: notifications are off for SprigCast`; `alerts: key kept`, `alerts:
key not kept` or `alerts: no key to keep`; `alerts: this phone's key and address are gone`; then for each alert
`alert: <kind> came (shown)` or `alert: <kind> came, but this phone has no key | its note didn't open | a kind this app
doesn't know (not shown)` or `... but notifications are off`, and `alert: <kind> pressed (open|allow|skip)`. Both phones
(lib/phone_alerts.dart): `alerts: on|off on this phone[, no address yet]`, `alerts: the room knows where to reach this
phone` (once per address) or `alerts: the room wasn't reached; tried again at the next start`; after Allow or Skip
`alert: needs allow|skip answered`, `alert: needs was already answered` or `alert: needs <action> not answered (<error>)`.
YouTube chat on a phone-only stream again (Briar, 2027-01-01, user "Yes get it started"; Cedar: same sign-in and
verified scope, no new review): official API only, with the phone's Go Live YouTube sign-in. `own chat: youtube
reading its live chat (official API)` once live; `own chat: youtube used about N units of the daily limit` when the
stream ends (liveBroadcasts 1, each streamList 5, viewers 1); `own chat: youtube daily limit used up, paused until its
next day`; `own chat: youtube chat ended or not found (404), looking again`; `own chat: youtube turned the sign-in down
(401)` and `own chat: youtube has no sign-in now`. Away chat (from the PC's names) still leaves YouTube to the PC: `own
chat: YouTube left to the PC (no YouTube sign-in on the phone)`. Never a token, a chat id or words.
Build 18, the user's build 17 note ("Remove 'Window Capture'?" had a green Remove, and held the window 357 ms): every
pop-up whose main button removes or deletes (Remove, Delete, Clear, Forget, Uninstall) makes it red with Enter on
Cancel, `pop-up: ChoiceDialog's Remove is red, and Enter keeps`; a green Yes for one still warns `asked … with a green
Yes`. The open bloom's rows wait while a pop-up asks: `blooms list: a bloom's rows waited for a pop-up (open N s), made as
it closed` (at 500 ms or more); core.pacing's hold line should no longer point at ask_choice -> _refresh_kids.
Build 18, Dew's trial 3 (a Settings button had no name for screen readers): the clear × and the magnifier in search
boxes are named (a11y.name_field on every box that has them, test_button_names guards it). Each Settings page logs
`screen reader: N button(s) on Settings' <page> page have no name (first: a <type> in a <parent>)` when it's made with
a button that has no words, name or tooltip.


Move to This Phone goes live only where the PC really was (Briar, 2027-01-01, Dew's hand-off run B: the PC was on
hidden Twitch only and the phone went live on Twitch, YouTube and Kick, because stream.status lists every place, off
ones too, and the phone took them all). Now only places with "on": true, read again at the hold, and only those
handoff.start's "live" names (none named, as on an older PC: nothing starts, handoff.cancel is sent). The phone logs
`hand-off: asked the PC, moving twitch, twitch test on|off`, `hand-off: the PC says it is live on twitch`, and
`hand-off: the PC ended its stream N ms after the ask, starting here on twitch, twitch test on`; a `go live: … places`
line naming more than that is this fault again. Refusals: `hand-off: the PC isn't live on a place this phone has a
key for, nothing asked`, `hand-off: none of those is on this phone, nothing will start here`.

Phone keys from the PC, made easier (Briar, 2027-01-01, the hand-off test on the S26: the user had to switch Stream
From to This Phone Only for Get Keys From My PC, and then couldn't switch back while the PC was live). Stream From's
My PC is held only by a live phone now; Get Keys From My PC shows in My PC mode, on Move to This Phone and on Get Ready,
which opens once after pairing: `link: Get Ready shown after pairing`. Keys themselves are never logged; the PC logs
the ask and the answer. A PC place turned on from the phone now asks first (Go Live On …?), so the PC's
`place.set … on` lines should only follow a yes. Stream From's This Phone Only, while the PC is live, opens Move to
This Phone instead of being locked. Get Ready's Turn On: `link: asked the PC to turn on Control From Anywhere`.

The phone app review, all 16 (Briar, 2027-01-01, Petal's review, user "All 16" and "looks good"). New lines: a title
saved from the one editor logs `titles: saved from the all places tab` or `titles: saved from the <place> tab`, after
its `titles: saved on <place> (…)` lines, so a title that changed on more places than the tab names is a fault. A ban
from the phone logs `chat: banned on <platform>, undo offered` (only when the PC lists chat.unban) and `chat: ban undone
on <platform>`; never the chatter's name or id. Home with the PC not answering still logs only the link's own lines;
Go Live there is dim, so a `go live:` line while the link is down means the phone streamed by itself.
Face filters turned the phone's camera black (user, S26 trial 2666, 2027-01-01: "it goes black", also after flipping
the camera). The face drawing left its vertex buffer bound, and LiveGl's vertices come from the app's memory, so every
later picture was drawn from the wrong place, even with the filter off. Both sides now put the buffer back. If drawing
the face leaves a GL error, the phone logs `face: drawing left GL error 0x… (WxH)`, at most every 3 s. A Stream From
change logs `stream from: this phone only` or `stream from: my pc` (Dew).
Move to This Phone on mobile data (Dew's run C, 2027-01-01: the PC ended, the phone never heard it and said Nothing
Moved, then kept showing the PC live; the app first said it needed Wi-Fi for 20 s). From anywhere, a quiet link is
checked end to end: `link: no answer from the PC through the room in 8 s, linking again`. Waiting for the PC to end,
the phone asks it every 2 s: `hand-off: no answer from the PC while waiting for it to end`, and at the give-up
`hand-off: the PC couldn't be reached in time, nothing started here; its stream may be off` (the screen says so, never
"still live"). At start, `link: Control From Anywhere read back while off Wi-Fi, going through the room now` replaces
the 20 s Needs Wi-Fi. The phone's own log file is written within a second and when the app goes out of sight, so
closing the app no longer loses its last minutes.
Move a private or unlisted YouTube stream (Dew, 2027-01-01: a bare key goes live on the channel's default stream, which
may be public). Without the phone's YouTube sign-in nothing moves: `hand-off: the PC's YouTube is private and this phone
has no YouTube sign-in, nothing moved`. Signed in, a failed set-up leaves YouTube off rather than go live blind:
`go live: youtube left off, it is private and couldn't be set up`. The countdown names it "YouTube (private)".
Pip's phone tour (Briar, 2027-01-01: Me's rows moved in the easier setup). A stop whose part isn't on screen a second
after it opens shows its card with nothing lit and logs `tour: stop N "<part>" has nothing on screen to point at`, once
per stop.
Build 18, the 24/7's Kick tags (Root's PR 3231): Stream Details' Kick page has the tag box (10 tags; a tag too long for its
chip is shortened, whole in its tooltip: `tags: a N-letter tag is shown shortened`). When Kick read
nothing back and the box was left empty and untouched, the save keeps Kick's own tags:
`details: Kick's tags left as they are (none read back, the box untouched)`.
Phone log and link start, trial 2679 (Dew, 2027-01-01): the log file took a line while it was flushing
("StreamSink is bound to a stream", lines lost); lines written during a flush are now held and written after it. At app
start off Wi-Fi the link said `link: not on Wi-Fi, waiting for it` and Needs Wi-Fi in the same millisecond it went
through the room; it now waits quietly for the saved secret, then logs `link: not on Wi-Fi, going through Control From
Anywhere with the saved secret` (or the Wi-Fi wait, when there is none). A Needs Wi-Fi line right before a room link
at start is this fault again. Home's PC-off panel hides the link strip on tablets too.
Face filter ears and head pieces floated off the head (user 2027-01-01, S26 trial 2679). The head's turn for ears and
props was steadied by half each look and waited for the next look, so a turning head left them behind; it now follows
the led mesh's roll between looks and is steadied less, and the ears' swing is halved. A pose fault shows as the
existing `face:` lines; none is logged per frame (too many).
Home kept counting LIVE 1:02:08, On Air and Mic Muted with the PC unreachable (Petal, 2027-01-01: the phone can't know
that). After 10 s without the PC the LIVE pill, On Air and On/Muted go; shorter gaps change nothing. It logs
`link: no answer for 10 s, live and sound states no longer shown` (only when it was live or recording).
Chat's ban message now sits on its own row above the quick replies with a raised Undo (Petal D, Hawthorn: the floating
message covered the quick replies, and Home's sound words on a tablet); the Chat Bot's Mod tabs are one row that scrolls
on small phones. The ban and undo keep their `chat: banned on …` / `chat: ban undone on …` lines.
Critter Faces 86 (the user on 01-01: ears and hats "still float off"; nothing in the log said how well a filter follows):
`critter faces: on a moving head the filter was led to N% of its width off, N% at worst (N looks, N a second)` (info,
after 150 looks at a moving head, once in 5 minutes for each face). A few looks a second with a large N = the face
finder is too slow for the move; many looks with a large N = the following itself is off.
Critter Faces 87 (the user on 01-02: a filter on a webcam "not showing on my face" in a bloom that wasn't on air, where no
face was looked for, and the log could only say no face was in the picture): `faces: <camera> not on air, so faces are
looked for where it's drawn in the window` (info, when that begins). Right after it, `critter faces: … no face in the
picture` means it did look. In a dim room the found line ends `drawn N% bright for a dim room`. That the webcam waits for
its faces is the engine's own `faces:` line (50 ms wanted).
iPhone's Local Network switch (Hawthorn, 2027-01-01): with it off, Home said "Open SprigCast On Your PC" and hid the line
that opens Settings (now Home says Turn On Local Network, with Open Settings), and that line's words also changed back between checks. The phone log says it once each way:
`link: Local Network is off for this app`, `link: Local Network is on again for this app`.
YouTube moved into a NEW broadcast (Dew, trial 2679, private test: viewers stayed on the PC's one, on Be Right Back).
The PC's broadcast has auto-stop on, so the PC's end closed it before the phone looked. Now, during the countdown
(PC still live), the phone finds it and turns its auto-stop off: `hand-off: youtube broadcast found while the PC is live
(live, private, auto-stop on)`, `hand-off: youtube auto-stop off for the move` (or `no live broadcast on the key…`).
Going live, `go live: youtube carries on in the PC's broadcast (live, private)`, or `go live: youtube the PC's broadcast
is complete, making a new one` then `go live: youtube made a new broadcast (private)`. 30 s later `go live: youtube
auto-stop back on (200)`; a move that doesn't happen puts it back too. A `made a new broadcast` after a move is this
fault again.
The PC on another YouTube key than the phone (Dew, trial 2689: the PC's YouTube place was the vertical one, with its own
key, so the phone found nothing on its key and made a new broadcast). The phone now takes the stream the PC names in
handoff.start and sends to that one's key for this one live, never kept: `hand-off: youtube the PC uses another key than
this phone, this move goes to the PC's`, then at the start `go live: youtube sends to the PC's key for this move`. `the
PC's key isn't on the signed-in channel (another channel?)` = the phone is signed in to another YouTube channel than
the PC. Keys are never logged.
The phone's screen darkened by itself while live (user 2027-01-01, S26 trial 2679). That was the app's own Dim After 1
Minute (Look), on to start. It is now off to start and only on when the streamer turns it on; the screen keeps their own
brightness. The phone's own screen timeout never applies while live (Keep Screen On). Nothing is logged per dim.
Build 18, the user's ask (a red dot on the taskbar icon while live, and while recording): app/task_dot.py draws it on
the app icon (Windows taskbar, Mac Dock, Linux docks that show a window's icon), changed only when it comes or goes:
`taskbar: the red dot is on (live and recording)` / `taskbar: the red dot is off`.
Layout 1 on the phone (user 2027-01-01 "lets try layout 1", "yes organize it"): the Stream tab takes the Share tab,
the Go Live sheet and the On Air sheet. A hold there logs `go live: held on the Stream tab (my PC | this phone, camera)`
and `go live: Hold To End on the Stream tab`, so a report shows which button started or ended a stream. Stream Mode
(Performance, Optimized, Battery Saver) logs `stream mode: saver (480p30, long stream)` once per change; only Battery
Saver dims the screen (KeepAwake saver), so a screen that darkens with any other mode is a fault. TikTok's own place
logs `tiktok: keys from the PC (tiktok saved | no tiktok on the PC)` or `tiktok: link and key pasted`; keys are never
logged. A refused TikTok key logs `go live: tiktok refused its key, a new one is needed`, and `key trouble over` once
another is saved or it goes live. An old saved Dim After 1 Minute is dropped at start.
The window paused for about half a second some 100 times in 82 minutes (Mikedog151's E2-7110, build 17, SC-TTFPXD; the PC
was at 90 to 100% CPU). While live the render thread asked every sound and every placed sprig for a picture, and the
same lookups ran thousands of times a minute. What shows it again: `CPU by thread: ...` (every 6 minutes live;
`sprigcast-render` was 25% of a core there, 17% a day earlier) next to `the window didn't answer for ...`. The busy PC's
line read as if SprigCast weren't in its number; it is: `PC CPU N% for 5 s or more; heaviest beside SprigCast: ...`.
Its own checks were in some of those pauses too: each asked Windows once for every thread on the PC (`_windows_thread_count`,
`_windows_thread_times` in the "meanwhile" and "busy then" parts). They ask once now, so those names should be gone from
them. `critter-strips at critter_models.py ... _read` there = a critter's film being read.
Build 18, the user's "paste route" for TikTok (2027-01-02): a TikTok place has Paste beside its key; each press reads
the clipboard once and puts an rtmp(s):// address in Server and a key in Stream Key (both when copied together). The
log never holds what was copied: `place <id>: Paste put in the server` / `key` / `server and key`, or
`place <id>: Paste found no server or key to put in`.
The phone's Stream tab on tablets (Hawthorn's iPad pictures, 2027-01-02): gaps bigger than the parts, and the My PC / This
Phone switch jumping when tapped. Layout only, so nothing is logged; companion/test/new_look_test.dart checks the switch
stays put on six sizes and that a tablet with no PC shows one tab alone. A refused TikTok key shows an amber key on its
place, with the line `go live: tiktok refused its key, a new one is needed` as before.
Then the user's "Get Key, then fill on copy" (2027-01-02): Get Key beside Paste opens TikTok LIVE Producer in the
browser, `place <id>: Get Key opened TikTok's page; copies fill the boxes for 5 minutes` (with "the browser didn't say
it opened" when it didn't). For those 5 minutes each copy of a server or key fills its box, `place <id>: a copy put in
the server` / `key`, until `place <id>: copies stopped filling the boxes (<why>)`: both are in, 5 minutes went by,
the place closed, another place was picked. Nothing else copied is read after that, and nothing copied is logged.
TikTok seems to give a new key each live (not confirmed; the card says "if TikTok doesn't connect"): a live's start and end mark its key used (`Output.key_used_at`), and a Go Live more
than 30 minutes after that end (sooner is the same live going on; an app's or hand-off's Go Live never asks) logs `going live: <n> place(s) on a stream key a live already used (a fresh one is needed)` and asks first in the
Stream doctor card; when that is its only line, its middle button is Get Key for that place (`going live: held for
Get Key on place <id>`, or `going live: on the used stream key anyway`). During the 5 minutes a copy fills Stream Key
by itself only when it is shaped like TikTok's key (`stream-…`), so a copied password never lands there. Another one-word
copy while the key is still wanted only changes the help line to "Press Paste to use what you copied." (nothing logged). A new key
saved logs `place <id>: a new stream key, not used for a live yet`.

Phone Go Live face filters held to a moving head (Marigold, 2027-01-02: "make sure the face filters are tightened up",
"and use less resource when triggered"). A filter was drawn on the newest picture from looks that were older, so it had
to guess ahead and slid off a quick move. Now the picture shown is the one a moment before, whose face is known:
`face: shown N pictures back (… ms; a picture each … ms, look took … ms)` (info, when a look goes on and when N changes:
2 is usual at 30 pictures a second, 3 at 60 or on a phone whose looks are slow). Its own time goes to the encoder, so the
sound stays in step. `face: on the face after N ms (look took … ms)` (info) is written with the first picture a face is
drawn on, N the real wait since the filter went on or the face was lost; before, it waited out a limit of a line in 3 s, so
every filter read as 3 s late. `face: no face seen` at most every 3 s. `face: off, its pictures let go` (info) once when
the last look goes off: with no such line after it, something still holds the pictures.
Ears on the phone hung off the head (the user's recording, 2027-01-02: "the ears on mobile is not close"): they were set on
the face's outline; now on the skull itself, which turns and tilts with the face. In a dim room the `on the face` line says
`drawn N% bright for a dim room` (58 to 99), so a filter that looks too bright or too dark can be told from its room.

The user's 8-core PC paused up to 1.1 s as pop-ups opened live (SC-CCX7DN, 2027-01-01). Two causes. Waiting threads
asked for Python's lock without a pause while a window was made (a wait under 1 ms is none on Windows): it shows as
`Python was shared by many: ... used N ms of CPU (most of N in the system itself)` right after `the window didn't answer
for ...`, with the window's own thread among them. And each second the window walked the whole garden
(`fit_boxes`, `fit_tickers`, `shown_all` in the hold's line).

Phone Go Live use (Briar, 2027-01-02: nothing said what a face filter costs the phone): each `live: minute N` line now
ends with `app used N% of one core, battery draw N mA | charging | battery draw not given, memory N MB, face filter on N of N s`.
Compare minutes of one stream with the filter off and on, unplugged, at the same fps and network rung. The draw is the
whole phone's, screen and signal included; the processor figure is the app's own and leaves out the graphics chip.

The iPhone's 10 s `go live: N kbps each ...` line (Hawthorn, 2027-01-02) ends the same way: `app used N% of one core, face
filter on N of N pictures`. Apple gives apps no battery draw in mA, so its battery figure is the percentage in that line.
The iPhone writes the same `face:` lines as Android (shown N pictures back, on the face after N ms, no face seen, off).

Phone restarts (Briar, 2027-01-02, from the S26's log: trial 2666 started again at 12:50:47 and nothing said why): after
each start the phone logs `LastExit: the app closed at MM-DD HH:MM:SS: crash | freeze | Android needed the memory | closed
by hand | closed itself | a permission changed | Android said it used too much | Android's reason N (<Android's words>), on screen |
streaming or sharing out of sight | partly in use | in the background, using N MB`,
one line for each closing since the last start, then `last exit: telling the user (<kind>)` if a note is shown.
Android 11 and up.

Phone Stand By, lock and dead zone card (Briar, 2027-01-02: coming back, a repeat could send a picture taken during the
pause, or a dark one while the camera opened again). The card now stays until the camera's first new picture:
`live: the camera's first new picture after the card, N ms after the pause ended`, after `live: camera back`. No such line
means the card is still up because the camera sent nothing. A shared screen comes back at once.

After build 18, Dew's PC window checks (2027-01-02): the taskbar's red dot never showed on Windows, though the log
said "on": SprigCast's own app id makes a pinned button show its shortcut's icon, never the window's. Windows now
gets the taskbar's own overlay on the main window's button (ITaskbarList3.SetOverlayIcon), and its answer is logged:
`taskbar: Windows took the red dot's overlay` / `removal`, or `taskbar: Windows said no to the red dot (<step and
HRESULT>)`. The waits for a pop-up say they are by design: `preview: sprig sizes waited for a menu (open <s> s), read
as it closed`, `blooms list: a bloom's rows waited for a pop-up (open <s> s), made as it closed`. The TikTok place's
Stream Key and Bitrate boxes and the Web Page card's link, globe, width, height and FPS boxes have names for screen readers; a control in a leaf card's row (the webcam's Mirror switch) takes the row's name unless it has its own.

Dew's overnight list C, build 18 (2027-01-02): a Camera added from + Add showed the room while its panel said "no
camera picked", and + Add opened no settings though the Add window says "Opens its settings next" (the new thing's
one-thing sprig came first in the list of what was added, and it has no "blank"). A camera with neither name nor
path now opens nothing and lists nothing: `<id>: no camera picked, so none is opened`, then `<id>: a camera was
picked, so it opens now` once one is picked. + Add logs `add: <id> is in; its settings open`, or `add: <id> is in,
but it isn't the one picked now, so its settings don't open` when something else took the selection. The panel's
Device row says "Choose a Camera" (or "Choose a Device" for a capture card) while none is picked.
The Add window opens with nothing picked (Dew G3: Camera came picked, so Enter added one and opened a camera); it
says "Pick what to add." until a tile is picked, and a search still picks its first match. What's added still logs
`add: <id> is in; its settings open`.
A sprig's settings one click away (user 2027-01-02 "an easier way to access the settings other than right
clicking"; Petal B1): the picked row's gear in the Blooms list (at 1024 too), Settings first on the canvas toolbar,
a raised orange Settings button at the top of the right side (the gear alone at 1024; the "Text Settings >" row
went), and Settings… first in the right-click menu. Each says where it was opened from: `settings: opened from the
gear on <id>'s row`, `settings: opened from the canvas toolbar for <id>`, `settings: opened from the side's
Settings button for <id>`, so a report of "Settings didn't open" shows which way was tried.
Order's moves (Dew, build 18, C9: Send to Back did nothing from the preview after + Add): the one thing of a
one-thing sprig, picked in its own editor, has nothing to move past there, so its sprig moves in the bloom it came
from: `order: <id> went to the back of <bloom> (its one-thing sprig, picked in its own editor)`, or `moved up` /
`moved down`.
- **Pip's tour button in the top bar** (user 2027-01-02: "pip tour should have a button at the top for easier access
  instead of just going to help to find it"): left of Search, hidden while live or recording, the first to give way
  on a narrow window. `tour: started from the top bar's button` on each press; `tour button: hidden while live or
  recording` / `back in the top bar` when going out starts and ends, so a button missing after a stream shows as no
  "back" line.
Names after 18, the user's "rogue capture" (2027-01-02, PC trial 6): a sprig no bloom holds any more (and what is in
it) can't be found in Build, so it no longer keeps its name from a new one (`SceneCollection.parts_in_use`,
`sources_left_out`), and it has no Sound strip: `sound: <n> sound(s) of things in no bloom left out of the strips`
when that count changes. Renaming a sprig that holds one thing renames that thing too, whatever it was called (user 01-02: "if the sprig
name changes the sound name should change as well"), and its own sound with it (window, game and capture card sound,
media and web page strips): `rename: the one thing in sprig <id> follows its new name (<kind>, and its sound)`. Then the user's "Delete it, with Undo" (03:41Z): Remove taking a sprig out of its last
bloom deletes it, its shapes and what only it used, in the same Undo step (`SceneCollection.drop_unused_part`):
`remove: <n> sprig(s) in no bloom any more went with it`. Kept: a sprig in a folder, one with Live states, the
Overlay, and one the garden names anywhere else. Old leftovers stay in Add a Sprig's "Not in a Bloom" (Delete there).
A sound left in a sprig no bloom shows (Dew, build 18, G1: a Video sprig's "Video File", greyed "It's in Video File:
remove it there" with that sprig gone from every bloom; likely the user's "rogue" capture): Remove now takes it
out of those sprigs too, and they go if nothing else keeps them: `sound: <id> was left in <sprigs>, which no bloom
shows; removed from there too (<names> went)`. A new Remove of a sprig already takes its sounds with it (above).
- **Plugins from the thing they link to** (user 2027-01-02: "need a way when i set it to a sprig that i can access
  easily", "plugins that does not show up as a sprig like face critter make a simple way to access it from the sprig it
  links to"): app/plugin_links.py. A Tool plugin's `linked_to(collection)` (or its `camera_keys`: picked cameras,
  none = every camera) names the leaves it links to. Each gets a row named after the plugin under its card's Settings
  row (Critter Faces on a camera) and a right-click line (Voice Changer on a mic, in Sound), whether the plugin is on
  or off. Each opening logs `plugin links: <kind> opened from the <card|menu|sound menu> of the thing it links to`;
  a plugin that can't say what it links to logs at debug only and shows no row.
- **Dew's overnight check, area A** (user 2027-01-02: "whatever is found fix it and merge over night"):
  Settings search's list was empty while typing (its model had no parent, so Python dropped it) and a search that
  finds nothing now says so beside the box: `settings: a search found nothing (<n> letters)`. Ctrl+K puts a whole
  word ("snap" → Snapping) before loose letters. A typed number past its largest becomes the largest and says so:
  `settings: <name> took <typed> as its largest, <n>`. The doctor's muted mic has Unmute. The dB box is as wide as
  "-60.0" in its own font. Shortcuts sits in the middle of the screen. A real camera is offered before a virtual
  one in Get Started. A test run reads "Horizontal, bandwidth test" in Last streams. The first sizes after a garden
  switch aren't compared with the other garden's (no false "box changed size by itself" line).
Dew's overnight list B, build 18 (2027-01-02). B3, Custom RTMP: the place has a Name box first (Output.name; the
card shows it), and it starts off until it has a stream key, instead of starting Active and being turned off by Save
without a word: `place <id>: Custom RTMP starts off until it has a stream key`, then `place <id>: has a stream key
now, so it's Active`. B8: Stream Setup opened from Settings > Going Live brings Settings back on Destinations when it
closes: `stream setup: back to Settings, Destinations`. B1, the Ready check: "Camera On" counted any camera
sending, even with Be Right Back on air and the lens shut. Now it's the cameras the blooms on air show, by name
("Facecam On", "No Picture From Facecam", "No Camera in the Bloom on Air"). "Signed In to" counts TikTok's
sign-in, and Mic Quiet has a Sound button: `stream setup: Mic Quiet opened Sound`.
**Lights past their own range; Filters' empty page (overnight 01-02, Dew F7 + Petal B4 16).** A light that reports a
temperature outside its own warm-cool range (one said 8300 K) now shows the slider's number, inside the range, and
says so once: `lights: <light> reported <K> K, outside its <warm>-<cool> K; shown as <K> K`. The Filters window's
"No filters yet" has a green + Add under it that opens the same picker as the small + in its head.
The Filters window's two head bands are one height (44 px with no picture), and "Changes show here first." is gone;
the foot's "Nothing changes on stream until you press Save." says it once. "Copied 3 sprigs." goes through tr (was
"Copied 3 leaves.", English only).
Dew's overnight sound and rest lists (2027-01-02, D6, D7, F1, F4, F6 to F8): `add sound: Plays In starts on Only <bloom>`
only while the sound strip looks at that bloom (it started there from any page). `sprouts: <id> is on but has no When |
Do | When or Do yet` with the amber "Does nothing yet" line. `brand kit: Pick Colors From My Logo is on | off (a logo is
in | no logo yet)`. `chat: Chat Settings opened from the chat panel's menu` (now first there). `lights: opened from
Tools > Lights`. `moderation: <mode> turned on | off from Quick Modes` and `moderation: Undo put <mode> back on | off`.
`sound pop: Ducking Settings pressed, so the Sound window opens on Ducking`. The mic filter that lowers a sound while
another plays is named "Lower This Sound" (kind `ducking` is unchanged, so saved gardens keep theirs).
Quick Modes say "<mode> On" only once Twitch answers; a refusal logs `moderation: Twitch didn't change <mode> (<why>);
its button is put back` and says "Twitch Didn't Change It". The sprout line names only what's missing (When, Do, or both).
Tools gets its own Seeds line under Sprouts (`seeds: opened from Tools › Seeds`); Brand Kit is one line. Voices' green
button says "Use on My Mic". The example seeds ask for a "Text Sprig".
A pop-up that fills in as it opens (Dew, build 18, G2: the Video sprig's settings, 130 px tall when Qt centered it and
362 px a moment later, sat low over the Sound panel with its More row cut) keeps its middle while it opens:
`pop-up: <name> grew from WxH to WxH as it opened; kept in the middle`. A pop-up that still opens low with no such line
grew later than its first second.
Dew's second pass (G4 to G7): a bloom's Set a Key… opens Hotkeys searched to that bloom (`hotkeys: opened on '<name>'`).
On Live, a bloom keeps its light while its right-click menu is up (`live: <id>'s menu is open (its tile stays lit)`).
The Starter Kit lists real cameras first and turns a Desktop Sound type off until an output is picked (`starter: <type>
has no output picked, so it starts off`, then `starter: <type>'s output picked, so it's on`). Web Panels' Remove goes
quiet when there is nothing to remove (`web panels: none yet, so Remove is off`).
Petal's window check B2 and B4 (2027-01-02): My Setup and the top pill said Ready from a guess that the stream key was
saved (keys.probably_has_key) while Live and Garden Check read "Needs a Stream Key" from the store. Both now say
Checking… until the store answers (`my setup: asking the store about N stream key(s) before saying Ready`, `header:
asking the store about N stream key(s) before saying Ready`); a store that can't answer is asked once, then the guess
stands (`keys: couldn't ask the store about <place> (<error type>)`). The pill reads "Ready to Go Live". Go Live sheet:
`go live sheet: Sign In pressed, so Settings opens on Destinations`, `go live sheet: Fix pressed for place <id>, so it
opens`; one place says "Go Live". `critter window: Get Critter Catch pressed, so the Plugin Store opens on it`;
`video requests: + Add pressed, so its sprig is made in Plugins`.
Empty Commands and Timed Messages get a green + Add where the rows go; Rewards signed out of Twitch gets a Sign In
button (`rewards: Sign In pressed, so Settings opens on Destinations`).
**Lights past their own range; Filters' empty page (overnight 01-02, Dew F7 + Petal B4 16).** A light that reports a
temperature outside its own warm-cool range (one said 8300 K) now shows the slider's number, inside the range, and
says so once: `lights: <light> reported <K> K, outside its <warm>-<cool> K; shown as <K> K`. The Filters window's
"No filters yet" has a green + Add under it that opens the same picker as the small + in its head.
The Filters window's two head bands are one height (44 px with no picture), and "Changes show here first." is gone;
the foot's "Nothing changes on stream until you press Save." says it once. "Copied 3 sprigs." goes through tr (was
"Copied 3 leaves.", English only).
Critter Catch says why a typed `!catch` stays quiet, once a stream for each site: `critter catch: a typed catch on <site> gets no Basket:
its switch is off, rewards throw them there|no reward and no points there`.

**Late overnight rows (01-02: Dew G8, G9, G14; Petal row 41).** The chat panel's ⋯ is 32 px and "Hide From Chat…"
says it opens a window. My Reports with none says "No Reports Yet" once; the list takes the page:
`feedback: my reports is empty; the list takes the page`. A plugin pop-up's pick pill wider than its row (French
Blocked Words at 1024) goes on in a second line instead of picks lying over each other: `pick: <n> picks in <lines>
lines to fit <px> px`. An empty Sound card gives its extra height to the empty words, so "Sound" and its + sit in
the head band at 1024: `sound: no sounds yet, head at <px> px, the empty words fill <px> px under it` (head at 5 px
is right; a larger number is the old fault).
Memory numbers (Dew, build 18 overnight): Garden Check, All the Numbers, the status line and a stream's peak are one
number: SprigCast with its helpers, as Task Manager's Memory column counts it (in use now). The log's `memory now` says
the main program's own, its `private` is memory set aside, always more. The full Python cleanup after a garden switch
held a menu 288 ms: it waits until nobody is at the window (`at rest N min after a garden switch: looked through
everything in N ms`; a `late tick ... python cleanup` over 100 ms with a menu or pop-up open is this fault again).

**Lights past their own range; Filters' empty page (overnight 01-02, Dew F7 + Petal B4 16).** A light that reports a
temperature outside its own warm-cool range (one said 8300 K) now shows the slider's number, inside the range, and
says so once: `lights: <light> reported <K> K, outside its <warm>-<cool> K; shown as <K> K`. The Filters window's
"No filters yet" has a green + Add under it that opens the same picker as the small + in its head.
The Filters window's two head bands are one height (44 px with no picture), and "Changes show here first." is gone;
the foot's "Nothing changes on stream until you press Save." says it once. "Copied 3 sprigs." goes through tr (was
"Copied 3 leaves.", English only).
Dew's overnight sound and rest lists (2027-01-02, D6, D7, F1, F4, F6 to F8): `add sound: Plays In starts on Only <bloom>`
only while the sound strip looks at that bloom (it started there from any page). `sprouts: <id> is on but has no When |
Do | When or Do yet` with the amber "Does nothing yet" line. `brand kit: Pick Colors From My Logo is on | off (a logo is
in | no logo yet)`. `chat: Chat Settings opened from the chat panel's menu` (now first there). `lights: opened from
Tools › Lights`. `moderation: <mode> turned on | off from Quick Modes` and `moderation: Undo put <mode> back on | off`.
`sound pop: Ducking Settings pressed, so the Sound window opens on Ducking`. The mic filter that lowers a sound while
another plays is named "Lower This Sound" (kind `ducking` is unchanged, so saved gardens keep theirs).
Quick Modes say "<mode> On" only once Twitch answers; a refusal logs `moderation: Twitch didn't change <mode> (<why>);
its button is put back` and says "Twitch Didn't Change It". The sprout line names only what's missing (When, Do, or both).
Tools gets its own Seeds line under Sprouts (`seeds: opened from Tools › Seeds`); Brand Kit is one line. Voices' green
button says "Use on My Mic". The example seeds ask for a "Text Sprig".

**Late overnight rows (01-02: Dew G8, G9, G14; Petal row 41).** The chat panel's ⋯ is 32 px and "Hide From Chat…"
says it opens a window. My Reports with none says "No Reports Yet" once; the list takes the page:
`feedback: my reports is empty; the list takes the page`. A plugin pop-up's pick pill wider than its row (French
Blocked Words at 1024) goes on in a second line instead of picks lying over each other: `pick: <n> picks in <lines>
lines to fit <px> px`. An empty Sound card gives its extra height to the empty words, so "Sound" and its + sit in
the head band at 1024: `sound: no sounds yet, head at <px> px, the empty words fill <px> px under it` (head at 5 px
is right; a larger number is the old fault).
Petal's window check B2 and B4 (2027-01-02): My Setup and the top pill said Ready from a guess that the stream key was
saved (keys.probably_has_key) while Live and Garden Check read "Needs a Stream Key" from the store. Both now say
Checking… until the store answers (`my setup: asking the store about N stream key(s) before saying Ready`, `header:
asking the store about N stream key(s) before saying Ready`); a store that can't answer is asked once, then the guess
stands (`keys: couldn't ask the store about <place> (<error type>)`). The pill reads "Ready to Go Live". Go Live sheet:
`go live sheet: Sign In pressed, so Settings opens on Destinations`, `go live sheet: Fix pressed for place <id>, so it
opens`; one place says "Go Live". `critter window: Get Critter Catch pressed, so the Plugin Store opens on it`;
`video requests: + Add pressed, so its sprig is made in Plugins`.
Empty Commands and Timed Messages get a green + Add where the rows go; Rewards signed out of Twitch gets a Sign In
button (`rewards: Sign In pressed, so Settings opens on Destinations`).

**Petal's B5 rows and Dew's C11/C14/C15 (overnight 01-02).** Words only, no log line: "Click" for "Tap" on the PC
(Sap, Face Filters, the tour, the wizard); window heads say Camera, Microphone and Desktop Sound as + Add does;
Destinations everywhere for where a stream goes (Stream Setup's first step, the Go Live sheet, Garden Check); units
beside their boxes ("ms", "s", "kbps", a seed's own unit), never inside; a pop-up head's mark is its plain line icon;
new gardens' starter blooms are "Starting Soon" and "Be Right Back"; Add to Blooms has a switch per bloom; a picture
effect's tip says effects run in a set order. Chat Bot fills its screen and scrolls once: `pop-up: ChatBotWindow
wants <px> px, its screen has <px>; its parts fill what there is`; its pages' stack is as tall as the page showing
(Quotes no longer scrolls for Games' height). Not seen off the PC, so logged for next time: `blooms list: Group
starts with <n> ticked, from <n> picked rows (<n> sprigs, <n> groups)` (C15: only one stays ticked) and, after Undo
or Redo, `undo|redo: the open bloom is a <kind> with <n> sprigs (<n> groups); text sprigs at <x>,<y> x<scale> bounds
<b>` (C14: the bloom became a group; C6/G19: a Text box at the centre, full canvas).
Rows 10, 11, 38, 39: a camera's settings with none plugged in say "No Camera Found" (or "No Capture Card Found") in
the list and log `camera settings: no camera found to list`; More's summary shows whole names, then "…", never
"Pause When Hid…"; new sprigs are named as + Add's tiles say (Game, Picture, Video, Web Page); Stream Details with one
place has no bar holding only its logo.

G24 (Dew, overnight 01-02): Remove Bloom follows Remove Sprig's rule (user 01-02 "Delete it, with Undo"): sprigs the
bloom held that no other bloom holds go with it, the question names them first ("No other bloom has these, so
they're deleted too: …. Undo brings them back.", from `SceneCollection.sprigs_going`, tried on a copy), Remove
Sprig and Remove several say the same, and one Undo brings all of it back. Logged: `remove: the question names <n>
sprig(s) that go with it: <names>` and, after, `remove: <n> sprig(s) in no bloom any more went with it`. (The Control
API's bloom.remove is Root's.)
G22: Add a Sprig's Not in a Bloom chips are picked first (ringed; Add says the sprig's name, cut at 22 letters with the whole name in its tip, Enter or Add puts it in;
a kind tile picked after lets it go), no longer added on one click: `add a sprig: <name> picked from Not in a Bloom;
Add puts it in`.

**One Sign In colour (user 01-02 "Yes to all", Petal pick 2).** YouTube, Kick and TikTok's Sign In in a destination's
window was red (the 12-02 pick) while Twitch's was green; now all four are Twitch's green pill, as are the Plugin
Store's Sign In (was sky) and Your AI's Sign In With Discord (was sky). Signed in still shows a check and the name in
words. Red stays for Sign Out, Remove and close. Logged once a window: `place: <service>'s Sign In is green, as Twitch's`.

**One Add a Destination window (user 01-02 "Yes to all", Petal pick 1).** Live's + Add, Settings' and Stream Setup's
all open one window (app/add_destination.py) in place of the drop-down menus: Twitch, YouTube, Kick and TikTok with
where each stands, then More Places with the whole list inside it. `add a destination: opened (twitch signed in,
youtube not set up, kick stream key, tiktok not set up)`; `add a destination: Sign In pressed for <service>, waiting
for the browser`, then `... <service> signed in; the window stays open for the next one` or `... sign-in ended without
an account`; `add a destination: TikTok Get Key pressed, so ...`; `add a destination: <key> picked from More Places`;
`add a destination: the new <service> was closed without Save, so it's gone`. Entry lines: `live: + Add opens Add a
Destination`, `settings: + Add opens Add a Destination`, `stream setup: + Add opens Add a Destination`. A destination's
own window folds Server and Stream Key under "Use a Stream Key Instead" when a sign-in fills them (Twitch, YouTube,
Kick): `place: <service>'s Server and Stream Key open|folded (<why>)`, why being no sign-in, a typed key, opened on
the key, signed in, or sign in first; Fix and Get Key open them (`... open (Fix)`), and by hand `... opened|folded by
hand`. Folding only hides: no key is cleared. Go Live's Fix says `go live sheet: Fix pressed for place <id>, so it opens
on its key` when the fault is the key or server.
