# Changelog

What changed in each SprigCast beta and release. Full releases are whole numbers (Version 1); betas are the last
full release plus decimals (Beta 0.4). Each new section is grouped as Added, Changed, Fixed and Removed. Numbers like (#184) are the pull requests on GitHub.

"Tested" means tried on a real Windows PC. Everything else passed the automated tests but still needs a try.

## Beta 0.7 (not released yet)

Everything merged after Beta 0.6.1. Goes to testers as 0.7 test builds (0.7 test build 1 has #2144 to #2170; build 2 adds #2171 and #2177 to #2183; build 3 adds #2184 to #2280; build 4 adds #2281 to #2540; build 5 adds #2541 to #2654; build 6 adds #2655 to #2789; build 7 adds #2790 to #2831; build 8 adds #2832 to #2872; build 9 adds #2873 to #2878; build 10 adds #2879 and #2880; build 11 adds #2881; build 12 adds #2882 to #2992; build 13 adds #2993 to #3021; build 14 adds #3022 to #3056; build 15 adds #3057 to #3090; build 16 adds #3091 to #3110; build 17 adds #3111 to #3157; build 18 adds #3158 to #3257).

In 0.7 test build 12, connect Twitch again once if you want Chat Walkers' "Everyone in Chat", which needs a new
Twitch permission (#2968). Five games now fetch their pictures when you add them, so the downloads are smaller (#2896).

Connect Twitch again once in 0.7 test build 3, so SprigCast can reach Hype Train and ad controls (#2223, #2261).

In 0.7 test build 4, Critter Catch and Chat Walkers start fresh once: Field Journals, partners and walker picks
begin empty, and the old files are kept beside them as "<name>.before-season-2" (#2525).

In 0.7 test build 6, the seven filter plugins become built-in filters (old copies are removed, gardens keep their
filters), Critter Faces moves onto the camera and Acorn Toss becomes a sprig placed once where it showed; copies of
the gardens are kept (#2739, #2767, #2714, #2725, #2741, #2664).

In 0.7 test build 7, connect Twitch again once for the moderation permissions (#2791), and old bloom folders
become one Blooms list, with a ".before-one-list" copy kept (#2809).

### Added

- Phone and PC link: control SprigCast from your phone from anywhere through a sealed relay (Control From Anywhere,
  with an allow-list of phones), get alerts with the app closed on Android and iPhone, use Away mode, and approve
  from the phone. The phone's new Stream tab can move your stream to the phone and goes live only where the PC is
  live. A Cancel or a dry run puts back each canvas's own bloom (#3199, #3202, #3203, #3207, #3208, #3209, #3216,
  #3222, #3223, #3224, #3225, #3226, #3228, #3229, #3235, #3241, #3247, #3250, #3251).
- Alert effects: celebrations over the screen for any alert or version, shown in the Preview and Test too
  (#3154, #3172).
- Discord plugin: a going-live post, chat, clips and screenshots through Discord webhooks (#3184).
- Accounts on the phone: sign in a phone with Allow on the PC, see your devices, back up the phone, and deleting an
  account waits a day (#3171, #3174, #3175, #3205).
- A red dot on SprigCast's taskbar icon while live or recording (#3240).
- Kick tags in Stream Details, and TikTok places get Paste and Get Key to fill the Server URL and Stream Key
  (#3231, #3232, #3249, #3252).

- An optional SprigCast account (Settings > Account, or the picture in the top bar). Sign in with Twitch,
  YouTube, Kick, TikTok or Discord to get a profile picture and a safety net that backs up your blooms, plugin
  settings and Look, and brings them back on another PC (Restore From My Account in Get Started). Everything is
  encrypted, and stream keys and sign-ins never leave your PC. Optional two-step sign-in with any authenticator
  app, plus recovery codes. Accounts are for 13 and up (#3042, #3047, #3051, #3053, #3055, #3056).

- Holiday Effects: small pieces drift through the top bar, a different mix for each of 14 holidays and seasons
  (snowflakes, candy canes, clovers, butterflies, fireworks, pumpkins...), by the calendar or one you pick. They rest
  while live or recording. Fireworks wish you a Happy New Year the first time SprigCast opens in the year. Set your
  birthday for a small surprise that day (Settings > Look).
- Tools > Lights: control Wi-Fi lights (Elgato, Hue, LIFX, Govee, Nanoleaf, WiZ, Yeelight) from SprigCast, with
  viewer colours through !light and rewards, Control API lights.set/lights.color/lights.list, a Stream Deck Light
  key and phone Deck light keys (#2149).
- Tools > AI: free AI replies in chat, a chat summary and chat memory (#2102, #2103). It can also use your own AI
  account (OpenAI, Anthropic, Gemini, Groq, OpenRouter or Mistral), with the key kept in the system's credential
  store (#2168, #2170).
- Chat Bot: levels and titles (XP, Twitch VIP at a set level, settings per place), walk-on sounds, and commands
  only named viewers can use, with a Levels tab and a five-tab command editor (#2165, #2167).
- Auto Mod: follow floods. Bursts of follows are held back from alerts, goals and thank-yous, with optional Twitch
  Shield Mode and removal of new accounts, set on a Follow Floods card (#2169, #2171).
- Camera From Anywhere: a paired phone's camera reaches its own leaf through the guest link when the phone is off
  home Wi-Fi (#2161, #2162, #2163, #2164).
- YouTube chat reads every live stream on the channel (up to 4), and replies go to the video the line came
  from (#2157).
- YouTube: a Latency pick (Normal, Low, Ultra Low) on the stream SprigCast makes or edits (#2146).
- Playlists: a Crossfade setting, so the next track fades in over the last one (#2148).
- Alerts v16: media layouts for GIFs and videos, moving scenes, text styles, Outline Size, text shadow and Exact
  Bits (#2154).
- Chat Walkers v24: house walkers, and a Battle Royale that opens on its own while live (#2155).
- Pip tour: new stops for audio files, Chat Bot and other 0.6 features, and hands-on steps for sprigs, nested
  blooms, rewards, commands, timed messages and Audio Split (#2158, #2160).
- Control API: media.set, chat rooms for chat.send, and every plugin action in the guide (#2159).
- Chat Bot: a quote book behind !quote, !quote #, !addquote and !subquote #, with a Quotes tab and the Control API
  action chatbot.quotes (#2180, #2181). A ready-made !editquote joins them (#2188).
- New setup windows: New Bloom, New Sprig, Add a Leaf (the + beside Leaves), Add a Sound and the Sound window, with
  Start From cards and Plays In rows (#2234, #2235, #2236, #2240, #2241, #2248, #2250, #2251, #2256).
- Live menus, Tools groups, a path bar, the Build screen and its menus, simpler Settings (My Setup first), menu
  headings and icons, Gardens and Paths in one drop-down, and header search (#2214, #2217, #2218, #2228, #2233,
  #2239, #2243, #2244, #2260, #2265, #2272).
- Projector: a hover bar and a full right-click menu (#2262). A Record My Screen bar (#2266, #2267), the All the
  Numbers panel (#2268), and a Trim window (#2264).
- Ad Break Snooze, and Pause in Break & End Guard (#2261).
- Lights: a Turn Lights On rule for blooms, Going Live and Stream Ends (#2184).
- Chat Walkers v26 to v70: all 151 critters as animated characters, finishing moves, dust for the defeated, a
  four-tab settings page with a Preview on each, and Pair for the Twitch extension (#2215, #2226, #2259). About
  21 MB more download.
- Plugin revamp begins: Ad Break Countdown, Audio Visualizer, and every font in the Font list (#2245).
- Tools > AI: the free setup works end to end, one message per chat event (the Chat Bot or AI, never both), Join
  In, and recaps that see chat (#2185, #2186, #2196, #2213).
- Phone app: a new, simpler design, a tablet layout with Chat beside the page, and Clip and Mark kept in sight on
  short phones (#2225, #2242, #2247, #2255).
- Critter partners: viewers pick a starter with !starter (Moplet, Cinderpup or Puddlepip), partners level up
  with types, stats and moves, help catch in Critter Catch, fish in Pond Cast and cheer in the Leaves games; Chat
  Walkers fights go turn by turn with 1-4 or !moves, plus Team Battles, Tournaments and a wins board (#2328, #2370,
  #2502, #2504, #2506, #2507, #2508, #2510, #2522, #2523, #2525).
- New store plugins: Critter Faces (face filters and beauty looks on your webcam), Critter Memes, Critter Bingo,
  Pond Cast, Tier Vote, Picture Peek, Letter Race and the Points Games Card (#2322, #2327, #2329, #2335, #2348,
  #2350, #2378, #2379, #2380, #2381).
- Word Bloom gets Daily Bloom, a Practice Round, a tall card for vertical canvases and a new look (#2325, #2337,
  #2344, #2355, #2382). Acorn Toss gets prices in Leaves or Bits, Screen Shows and remodelled throwables (#2343,
  #2357). Critter Catch gets levels, Migrations, seasonal critters, a Stream Recap card and its own window (#2323,
  #2368, #2527).
- Tools > Voices: a voice changer with 67 voices and a chat command action (#2396, #2401).
- One-window rails for Tools > Plugins, Brand Kit, Phone & Guests and Twitch Extension, a rewritten Get Started,
  Settings with 11 pages, and the flat redesign across the app (#2307, #2310, #2315, #2317, #2319, #2321, #2399,
  #2405, #2410, #2411, #2413, #2414, #2416, #2536).
- The Plugin Store shows each plugin's System Requirements (#2363, #2364, #2373).
- Phone app: a Critter Catch page under Me (#2529).
- Critter Catch battles: a plain !catch battles first and the wild critter hits back, a Basket bag (10 to start,
  5 free a day), a !baskets shop, !heal and Zestroot, Frost, Ember and Star Baskets, status effects with remedies,
  move animations on the stage, paid gifts that give Baskets, and commands from Kick and TikTok (through TikFinity,
  off by default) (#2590, #2602, #2613, #2630, #2640).
- Critter Battles, a new store plugin: viewer against viewer, three critters a side, with !battle @name, !accept
  and !team (#2632, #2638, #2644). Chat Walkers fights share health and moves with Critter Catch (#2622).
- Viewers can play from the SprigCast phone app (switch in Tools > Twitch Extension > Connect, off by default),
  buy from the shop there, and delete their data (#2595, #2606, #2612).
- Pond Cast: bait viewers own and a bait shop, and Bits in the Twitch extension that change the pond for everyone
  (#2611, #2620, #2643). Acorn Toss: Sound Pranks, Screen Trouble, Sticky Messes, Barrage and modeled props (#2597,
  #2633, #2637).
- Settings > Building > New Leaves > Keep Original Size (#2573). Pip's tour covers the new parts on the PC and the
  phone, in English, Spanish and French (#2652, #2654).
- "Leaf" becomes "sprig" on screen, and a sprig holding several things is a group. Build's left column is one list
  with groups, Not in a Bloom and Show Sample (#2751, #2768, #2767, #2769, #2771, #2745).
- Voice Changer gets its own page in Tools > Plugins, with a mic to link and one switch (#2710).
- Canopy Quiz question packs with CSV import and export, themes and a chat category vote (#2782). Word Bloom's trick
  petal, Difficulty, level streak, rare letters and Spanish and French words (#2763). Tier Vote's I Drag mode, Tier
  Board and tiers you can rename and recolor (#2766, #2785, #2788). Lucky Leaf Wheel's month board and ready-made
  setups (#2730, #2783). Critter Catch 101 items in four sizes and a remedy for each status effect (#2688).
- Leaderboards with a monthly reset, and Back Up, Restore and Clear for plugin data (#2713). Stream Deck 0.6 and
  Phone Deck reach every plugin action and game (#2683, #2686).
- Moderation: Twitch Warn, held lines and unban requests; Auto Mod levels with a warning-first ladder, Emotes,
  Symbols, Language and Scam Links rules; hate raid guard, Offline Lock, Mod Notes and a moderation log; !permit,
  !nuke, !warn and !lock for moderators (#2791, #2792, #2797). All off until turned on.
- Chat Bot: counters, a viewer queue, ticket giveaways and bets, Emote Combo and Pyramid, timed messages, and Stream
  Helpers for raids, ads (!nextad), !timer, !soall and !fact (#2797, #2801). One poll everywhere, Twitch predictions,
  pins and announcements (#2793). A Points Shop grown from Viewer Requests (#2796).
- The official YouTube chat reader, and Video Requests on YouTube's own API with requests by link (#2813, #2815).
- One sprig can sit in many places: join sprigs with the same name, and link a vertical sprig or group with a
  horizontal one from the inspector; a rename reaches every bloom (#2875, #2876, #2882, #2890).
- New Live and Build screens as cards, ten Settings pages as cards, a shorter Hotkeys page, My Setup, Stream Setup
  (channels, title, picture and checks in one window), one Sign In pop-up for every platform, a new chat panel and a
  new Alerts page with a card per alert and its versions as tiles (#2894, #2897, #2900, #2904, #2911, #2927, #2931,
  #2944).
- Pages and plugins show only the platforms you're signed in to (Twitch, YouTube, Kick, and TikTok with TikFinity
  connected); sign-in pages still list them all (#2972, #2978). Plugins that take a Twitch reward take a Kick one too
  (#2970, #2972).
- TikTok gifts through TikFinity can play a Streamer Punishment, set a Critter Faces filter, an Acorn Toss or a Chat
  Walkers action, and Goal Tracker has a TikTok Coins goal (#2956, #2958, #2967, #2977).
- Chat Walkers: Who Walks picks the test critters with viewers, only viewers active in chat, or everyone in chat
  until they leave (Twitch) (#2968). Critter Catch: one !catch attacks and then throws the Basket, Overlay can be
  "Hide, Chat Only", and with no reward picked chat says to type !catch (#2963). Plugins can run chat only, with
  nothing drawn (#2966).
- Go Live on the phone has Effects: a voice changer and a sound board (#2899, #2903, #2954, #2955).
- When x264 on its lightest setting still can't keep up, SprigCast offers 480p (#2980).
- Buttons look raised and pressable (#2914). The update pop-up shows what changed since your build (#2881).

### Changed

- Build 18: Settings and Plugins open the first time without a pause, pop-ups open quicker on a busy PC, a switch
  to a big garden and to Main holds less, and slower PCs do less repeated work while live (#3176, #3178, #3182,
  #3200, #3201, #3246). Remove pop-ups have a red Remove and Enter keeps (#3219). Random Clip Player's and Video
  Requests' sprigs open their settings (#3187, #3189). A shared bitrate holds while one place alone is behind
  (#3186). Pond Cast and other drawn plugins reuse their pictures (#3220). Critter Faces stay on a moving head
  (#3239). Dates and Last Seen follow the chosen language (#3206, #3196, #3173, #3183, #3244).

- Plugin settings are simpler: one layout in every plugin, one Preview size, a unit on every number, and only the
  reward lists wait for sign-in (#3127, #3120, #3121, #3123, #3124, #3134, #3132). Tier Vote's Preview can be read
  close up (#3129, #3113), Letter Race's answers are bigger when few (#3128), Pond Cast says how each site casts
  (#3143).
- Accounts: backups hold the garden you have open, and restoring one leaves your other gardens as they are (#3149).
- Garden switches, the switch to Main and the switch to Live hold less (#3137, #3140, #3141, #3148), and Alerts
  settings open quicker (#3133). The log names each build 15 and 16 fault and ones like them (#3122).

- Settings opens without making every page first, and without stray windows (#3094). Store plugin actions are read
  from the code pack, so start no longer holds for them (#3092). Garden Check's All Good says only what is so:
  "CPU Encoding" where there is no graphics card encoder (#3106).

- Streams and recordings encode each sound once and share it between outputs, so long streams with a recording
  or Clips use less CPU (#3076). Linux without a graphics driver draws plain pictures about 15 times quicker
  (#3081). SprigCast loads less at once as it opens, so it opens in one steadier step (#3088, #3089).
- Garden switches reuse Sound strips of the same type (#3061) and space out alert sounds and camera maps (#3072).
  Lucky Leaf Wheel 86 (#3067), Chat Walkers' Battle Royales (#3078) and Tier Vote 87 (#3080) draw lighter.
- Tester notes and the update pop-up show a plain-words list per build (#3074, #3090).

- Warnings and Optimize follow what really happened: no Busy at start-up, no "PC is behind" note for a frame or
  two, no "encoder overloaded" or "can't keep up" during a network hang, and Optimize remembers real stream
  outcomes (#3045, #3033, #3039, #3036).
- Plugin settings open about a quarter faster (#3050). Plugin games tell viewers in chat if they were right or
  wrong (#3048). Critter Battles work with one or two critters (#3054). Lucky Leaf Wheel: the engine turns the
  wheel (#3046) and a Bible category of 109 puzzles (#3052).
- Linked sprigs: only a changed filter carries over, and unlink keeps placements and the old name (#3027).

- The older engine is gone: Sapwood draws and mixes everything on every system, also on Windows PCs with no
  working graphics card, in safe mode and on software-drawn Macs (#2998, #2999, #3003, #3004, #3006). After
  Sapwood starts again, encoders go back on the graphics card and sound keeps its time (#3005).
- Sprigs that are off screen aren't read for sound until they're back (#3015).
- One Twitch page, one Ducking page and one way to close a window; look, order and wording fixes from the
  build 12 window check (#3011, #3017). Tier Vote gets a right-click Preview (#3009); Preview menus in
  Spanish and French (#3010).

- Sign in with TikTok is back in Settings → Stream and Accounts: TikTok approved the app (as "SlothBloom"), so
  SprigCast now uses its production key. If you signed in with TikTok during testing, sign in again.

- Break & End Guard v22 and v23: the card stays up for the last 30 seconds before a break, the Goodbye bloom and
  the end; the raid is timed inside the end ad, and the raid card shows the whole name and game (#2151, #2153).
- Word Bloom v14 writes a logbook line as each level starts and ends (#2144).
- Chat Walkers v25: house walkers mostly rest, and a still hill isn't drawn again, which is lighter on older Mac
  graphics (#2179).
- Alerts settings open without a ~0.45 s hold: sub-tab pages are made one at a time after opening (#2178).
- Find Lights asks on every network adapter and falls back to checking Elgato's port on the local network (#2182).
- Critter Catch v72: the same critters, larger, with moves of their own (they walk in, look about, call, spot the
  Basket, kick in its light, burst free and run), and three Baskets in 3D that fall, open, wobble, bloom on a catch
  and break apart on an escape. Chat, alerts, plugin previews and the Twitch extension show the new critters, and in
  the extension a critter moves when it's pointed at (#2292).
- Twitch extension: its Configure page on Twitch says Connected by itself once SprigCast has the code (and stops when
  you press Disconnect), and has a switch for each thing viewers can see. Something that's off in SprigCast is greyed there with the step that
  turns it on: a plugin that isn't installed or in use, the Chat Bot, Points or Levels, or its rewards. Viewers get a Levels board with every title,
  and their own level, XP and next title (#2304).
- New leaves come in at their real size (or the Width and Height you set), centred, and shrink only when bigger
  than the canvas (#2246). Leaf borders sit right beside the leaf's pixels (#2227).
- Alerts: the box fits each picture, GIF or video, and the sub message has its own words and look; Preview is on
  right-click for every overlay plugin; GIFs keep to a memory budget (#2187, #2198, #2219, #2224).
- Engine: the right graphics card on computers with two or more, recording on a laptop's built-in chip, big
  cameras shrunk on the graphics card, one copy less to the encoder on Mac and Linux, and undo history about 18
  times smaller (#2205, #2207, #2208, #2209, #2210, #2211, #2231, #2232).
- Late-frame lines say where a picture's time went and which source it was for (#2197, #2203).
- Chat Bot opens quicker (#2195). Rewards and Video Requests are tidied (#2270, #2271).
- The engine redraws only the parts of the picture that changed (off on Apple chip Macs), and SprigCast starts
  faster with many plugins (#2497, #2498, #2533).
- Lighter: critter films kept at the size they are drawn and let go when unused, Chat Walkers and Critter Catch
  ease off on weak PCs, Pond Cast pictures 95 to 36 MB, SprigCast's own pictures as WebP, and Chat and Voices
  open about 40% faster (#2290, #2306, #2324, #2365, #2495, #2512, #2524, #2532, #2538).
- On Windows the memory number counts helpers the way Task Manager does; Live Captions rests after 5 minutes when
  nothing needs it (#2313).
- Viewer cards and Alerts show each viewer's partner critter, then their profile picture (#2390, #2391).
- Much less memory: plugins off screen, bloom switches and sprigs give their pictures back, windows clean up when
  they close, and the engine redraws only what moved inside a plugin (#2552, #2558, #2561, #2564, #2566, #2569,
  #2577, #2579, #2582, #2587).
- New cameras, captures and screens come in as big as fits the canvas, and enlarged leaves keep sharper edges
  (#2571, #2572). Overlays start bigger on the vertical canvas (#2574). Critter Faces works on the vertical canvas
  (#2549, #2551).
- Extension acts reach SprigCast at once, and the Twitch Extension window matches the new extension (#2593, #2621,
  #2653).
- One layout for every plugin: Tools > Plugins as cards, and a settings pop-up with steps on the left, settings in
  short steps of cards and the preview on the right (#2707, #2717, #2722, #2759, #2720, #2735, #2755, and the games'
  own PRs #2726 to #2779). Numbers are typed unless a slider helps (#2754). Plugins only pick a reward (#2711).
- Critter Faces is worn on the camera and stays on fast-moving faces on both canvases (#2701, #2702, #2704, #2714,
  #2716). Acorn Toss is a sprig you place yourself (#2725).
- Streaming to YouTube takes much less of your PC's processor, so streaming to several places at once is lighter
  (#2750, #2670). Previews copy only what changed (#2669), Windows gives back picture memory (#2671), web pages
  turn less (#2673), and a weak PC's window checks less often while no preview shows (#2761, working from build 7
  with #2810).
- Final Sound look, Live Sound in rows, line icons everywhere and pop-ups with a smallest and largest size (#2660,
  #2685, #2692, #2696, #2699).
- One Blooms list with no bloom folders: Add a Sprig and Group under the open bloom, groups made by ticking, and Show
  on Live for each bloom (#2809, #2818, #2824). YouTube chat and new subscribers are read only while sending to
  YouTube (#2811, #2827). Raids & Ads and Garden Check tiles (#2802, #2823).
- SprigCast lets go of memory it no longer needs: the Build list's old rows, gardens no one uses, closed app
  connections, a long chat with emotes, and pictures that cards and games keep after 3 minutes unused, also while
  live (#2833, #2840, #2845, #2846, #2857). Twitch Enhanced stays within your bandwidth limit (#2837, #2856).
- Critter Faces can be worn on several cameras and gives a filter its own reward (#2859). Pond Cast's Test plays a
  catch, a fish fight or a Bits event with sound (#2863). YouTube viewers' names are read again within 30 days or
  deleted (#2855). The update pop-up opens by itself only when SprigCast starts (#2858).
- Faster: opening reads SprigCast's code from one file (#2922); the window rests on a weak PC when nobody is at it
  (#2985); the update pop-up waits until start-up is done (#2975); a mic's sound filters run once (#2979); sound
  settings are read only when they change (#2923); quiet plugins cost the sound engine nothing (#2983); Chat Walkers
  draws its first frame lighter (#2984).
- More moves to the engine: Critter Catch's critters, Pond Cast's pond, chat's moving emotes, on-screen critters,
  pictures and screenshots, and web page sound are drawn or played by the engine, and the engine restarts itself if
  it stops (#2981, #2982, #2986, #2987, #2988, #2990, #2991).
- Clips come from Twitch Enhanced Broadcasting's own picture while live (#2951).
- Nothing downloads or installs while you're live or recording (#2881). Spanish and French cover the new pages
  (#2873, #2877, #2895, #2905, #2912, #2919, #2942, #2948, #2950, #2959, #2969).

### Fixed

- Build 18: right-click Interact on a web page sprig, and Interact stays open (#3257). First Seen works on Windows
  (#3206). A capture card in Custom mode no longer refuses a mode (#3168). Letter Race stays quick (#3169). Linux
  Build uses about half the processor with a capture showing (#3188). Chat-only redeems take no turn in the
  on-screen line, and games stay quiet once the stream has ended (#3193, #3195, #3197, #3210, #3211). A sprig's
  unused placement is removed with it (#3213). Saving a title no longer wipes Kick tags (#3231). TikTok's gift is
  "Hand Heart", and TikFinity tries less while closed (#3162, #3170). Log lines name what really waited, sound gaps
  and size changes (#3160, #3163, #3165, #3177, #3179, #3185, #3194, #3212, #3214, #3245).

- Accounts: a backup asked for within 10 minutes of the last one now waits quietly and says when the next can be
  made, instead of showing Backup Didn't Work (#3149).
- Recording and going live: no lost first frames or second (#3115), no "PC is behind" for the first second (#3111),
  the first moments' sound is kept (#3138), and ending a stream with Clips on no longer slows drawing (#3116). A long
  stream with a few short dips is clean, and the stream history no longer blocks going live (#3136).
- Smooth motion: the ticker and sliding words move evenly (#3125), Chat Walkers move in even steps and fights draw
  every frame (#3151, #3152). Linux: a captured screen that stands still isn't redrawn (#3131).
- Spanish and French decimals are saved right in number boxes (#3127), and wording matches the rest of the app
  (#3139, #3147). Random Clip Player and Picture settings open again (#3107, #3112, #3130, #3157). Hotkeys follow
  the garden's keys after any change (#3114), and their search waits for a pause in typing (#3157). Garden Check's
  encoder line says only what is so (#3150). Fixes from Dew's build 16 check (#3117, #3119).

- Build 15 checks: Tier Vote 88 and 89 never restart the engine when a vote starts or ends while its card paints,
  and the Tier Board says why it is off (#3096, #3098). A recording that runs into a second stream no longer loses
  frames when that stream ends with Clips on (#3101). Going live with a recording no longer says Struggling for
  frames missed as it started (#3104). A stuck Sapwood is freed once its frame ends and starts again by itself
  (#3103).
- Accounts: Discord's profile picture now shows after linking (#3093). A redeem its plugin refunds no longer shows
  a Points alert (#3091). Test in Doodle Patch, Death Count and Critter Bingo shows the event you pick (#3097).
- Removing a sprig frees its hotkeys (#3102), and a linked sprig keeps the hotkeys set on the vertical sprig
  (#3095). Random Clip Player: Add makes the player, and its settings open from its frame and sprig (#3107,
  #3108). The status pill's bars stay still where the CPU draws (#3105). Brand Kit Lights, Settings search,
  Hotkeys keys and Loudness words from the build 15 window check (#3099). Pip's tour matches (#3109).

- Build 14 checks: plugin Previews and made-up test events never post in the real chat (#3060, #3062). Settings
  search Enter goes to the result, "Español" shows whole, Lights words, Phone & Guests opens faster (#3070).
  Spanish and French: Alerts and about 60 other words that stayed English (#3071).
- Accounts: after turning on two-step sign-in, the page shows it on with your recovery codes count, instead of off
  and "None Yet" with an error. Link signs you in to that platform first (Discord too), then asks for your
  two-step code. Backups now include your Main garden, your garden list and your output settings; old backups
  that missed Main are never restored, and a new whole one is made soon after updating. Your picture and account
  show as soon as SprigCast opens (#3087).
- Sound stays with the picture after the computer stood still for minutes (#3079), and a recording doesn't count
  a machine freeze as missing frames (#3077). A finished recording is let go from memory (#3082).
- First garden switch after a restart no longer holds on hotkeys (#3069). Twitch sign-in is read from the
  password store once a minute (#3068), the scam list once a day (#3073), and the page helper skips Chrome's
  extension list (#3075). A capture card no longer blinks a few seconds after start (#3086).
- Linking a vertical sprig keeps its cards, Sprouts and hotkeys (#3084). Flip, Freeze and Spin punishments play
  only where the sprig has that filter (#3085). Acorn Toss stays under -4 dB at 100% (#3059, #3066). Holiday
  Effects stay still where the CPU draws everything (#3057, #3083). Recording start line shows the real bitrate
  (#3063). Folded Sound gives Build's canvas the room (#3065).

- Build 13 window check: plugin pop-ups' top edge, Brand Kit's menu on Lights, Ducking search, Optimize while
  Clips is on (#3041); holds from the hotkey listener and memory maps (#3040) and Picture Peek at go-live (#3049).
- Sound: a file's sound is back on its clock after a gap (#3025), a leaving sound isn't handed back first (#3026),
  no jolt in desktop sound about every 6 minutes (#3028), App Sound taken from an output is read by the engine
  (#3029), and a muted, off-air or sleeping copy of Pond Cast, Acorn Toss, Critter Memes or Doodle Patch no
  longer takes the sounds from the one you hear (#3031, #3032).
- Chat Walkers: house walkers don't pile up, wide critters stay on screen, no flat critter after the picture
  download (#3044). Tier Vote's Test plays and ends (#3038). Offline Lock keeps Shield Mode across a restart
  (#3043). Holiday Effects: more stars in quiet months, pieces stay off the SprigCast name (#3037).
- Mac and Linux: a freeze writes where every thread was to crash.log (#3035). A tidy no longer breaks another
  thread's work (#3034). API: item.add, sound settings, plugins.simulate (#3024). Spanish and French (#3023).

- Holiday Effects stay still on a computer without a graphics driver, where moving them took over half a CPU core.
- Holiday Effects: more stars for Black History Month and Veterans Day, and nothing drifts over the SprigCast name.
- Build 12: once a plugin had used a redemption queue, Critter Catch catches, Baskets, critter health and Acorn
  Toss extras stopped being saved and were lost at close; a redeem right after a restart could be missed (#3000).
- Phone & Guests > Guest Link no longer starts a guest link by itself; a plugin's Settings button opens the right
  window; Brand Kit > Lights no longer holds; Optimize, Sap, Bot Account, Garden Check and plugin pop-ups no longer
  cut off or jump (#3017).
- No hold just after start or when switching gardens (#2995, #3001). Tier Vote's closed settings and Tier Board are
  let go (#2993); Acorn Toss settings open in about a quarter of the time (#2994).
- Linking a vertical sprig keeps both placements' filters (#3018).
- API: plugins.simulate says when busy, record.stop lists its files with a record.saved event, a plugin's own
  sound counts on the native door, a media sprig takes "file" as its path (#2997, #3002, #3008). A recording's
  start line says the stream's bitrate when it shares the stream's encoder (#3007).

- Chat Bot: the raffle's !join only works while a raffle is open, and situational commands are left out of the
  command lists (#2156).
- Update notes leave out plain "Mac:", "Windows:" and "Linux:" lines on the other systems (#2152).
- Chat Bot: Ready-Made samples change nothing (no saved quotes, no raffle), Levels shows the right XP totals, and
  the raffle presets say to type !raffle open first (#2177).
- The Lights window no longer cuts off on the right (#2182).
- Linux: the Alerts Text tab shows whole, the free part of Tools > AI fades when Test is off, the TikTok tab shows
  only on Windows, the Lights window uses Linux words, and Pip is off the Sprigs list (#2183).
- Critter Catch: Simulate's catch no longer brings the critter back; a critter sent by hand waits for the last one's move
  and shows from its first moment; a rush of throws no longer drops the Basket playing; one that only some caught runs
  off when time's up; "Broke free!" and "It ran off!" show at their moment and aren't cut short; a throw while the last
  Basket plays is told the critter is in a Basket; the running sound plays as it runs, not while it looks about; a
  !catch just after it left is told it was too late; taking Critter Catch off the garden hides its rewards; big paws,
  antlers and ears are never cut off or behind the name (#2292).
- The Twitch extension's upload file can be made again after the font was split into weights (#2292).
- Lights: a bloom's rule belongs to its garden, a light that doesn't answer no longer stops the others, and the
  "..." menu is no longer see-through (#2184, #2189, #2193, #2204).
- Twitch: a 429 or server error while renewing no longer counts as an expired sign-in; Twitch and Kick chat retry a
  stuck connect after 30 s; a stale EventSub answer is ignored (#2278).
- A dropped stream is noticed sooner, and Twitch Enhanced shows the right status while it reconnects (#2276).
- Music Mode recordings carry its sound at 320 kbps again (#2277).
- A cleared YouTube or Kick chat name stays off after signing in again (#2229).
- Shuffled playlists with Crossfade no longer repeat or skip songs (#2216).
- Plugins: a crash when a preview and its on-screen card drew at once, and input fixes in Live Captions, PNGtuber,
  Hide It, Video Requests and Word Count (#2279).
- A freeze from a picture read on a worker while a button was measured (#2230); Hemlock's light fixes (#2253).
- Phone: sixteen bugs in sharing, streaming and chat, Camera From Anywhere from the first switch-on, a steadier
  link, and iPhone Go Live fixes (#2191, #2192, #2199, #2200, #2201, #2202, #2206, #2212, #2237, #2275, #2280).
- Twitch sign-in no longer goes back to an old key after an update (#2286).
- Test Only streams no longer count as live for plugins (#2293).
- The Tools menu keeps its icons, the Lights window follows changes made elsewhere, and Add a Leaf's find field
  works (#2287, #2288, #2291).
- A crash when the Seeds helper restarts (#2386); a Chat Bot action that's refused gives the points back (#2402).
- Camera From Anywhere reconnects after its connection drops (#2537).
- A shared encoder sends at the live place's bitrate while another place hasn't connected (#2544); no false error
  note when SprigCast closes on Windows (#2546).
- A rare Camera From Anywhere crash (#2559); a window hidden by another app comes back (#2576); a playlist's next
  track always starts (#2598); a bot line goes once to a YouTube live chat that two broadcasts share (#2592).
- Word Bloom no longer freezes at the start of a level, and its Practice Round plays by itself (#2548, #2589,
  #2617); Picture Peek's Close-Up round draws to the end (#2596).
- Mike's stream fixes: a closed YouTube chat and place pop-up freezes (#2747). Live says when this PC can't keep up
  with several places (#2748). Fixes from build 5 testing on Windows and Linux (#2678, #2663).
- Sprigs can be renamed, removed and edited again in a bloom that isn't on air (#2818). The Plugins window no longer
  blinks, picked names in settings cards wrap, Save always shows, and the Bottom Ticker no longer freezes in big
  gardens (#2814, #2816, #2822, #2828, #2831, #2805). Fixes from build 6 testing (#2803, #2807, #2817, #2820, #2821,
  #2825, #2826, #2830).
- Build 7's Blooms list: + Add a Sprig under a bloom, Group, Ungroup, dragging, the lock and bin on a row, and Show
  on Live for a linked bloom all work (#2838, #2843, #2860, #2871). Plugins and plugin settings open without freezing
  the window, also on a slow PC (#2871, #2872). Plugin sprigs, Text, Color, pictures and groups get the right size
  (#2864, #2870). Acorn Toss opens its settings and draws again (#2842), and Sprout steps on The Bloom on Air work
  (#2848).
- Twitch sign-in can be saved on Windows again, and chat Sign In works with the box empty (#2878). Ungrouped blooms
  stay ungrouped after a restart (#2880). An event sound's Play works on Windows (#2879).
- Enhanced Broadcasting: no more late frames with Clips on both canvases or a recording beside the stream, clip
  sound is in time, and a recording keeps all its frames after the stream ends (#2951, #2952, #2953, #2962,
  #2965).
- No window freezes: opening the Voice Store, switching gardens, viewer chat saves, End Stream, Go Live, opening a
  sprig in Build, the critter film, and four from a low-end PC's log (#2887, #2932, #2939, #2957, #2971, #2973,
  #2976). The Mac no longer stutters after opening (#2935). A sprig near the engine's time limit keeps an even pace
  (#2974).
- Build 11 test fixes: no false crash note on a normal close (#2933), safety copies don't show up as gardens
  (#2934), Acorn Toss prices and Test (#2936, #2938), removing several sprigs also asks about the vertical ones,
  unused plugin sprigs can be deleted (#2940), clips.set answers the new state (#2947), Critter Battles test
  (#2949), a swapped stinger plays at once (#2989), the volume fader works on plugin sounds (#2901).

## Beta 0.6.1 (2026-12-20)

A small fix on top of Beta 0.6, which went to testers first.

### Fixed

- Mac: ending a stream to YouTube, Kick or Facebook sends the last of the stream before closing, instead of
  cutting it off (#2142).
- Chat: a custom place on a youtube.com, twitch.tv or kick.com server counts as that place for chat (#2142).

## Beta 0.6 (2026-12-20)

The Version 1 look on every window, your phone as a full companion (camera, screen, chat, a Stream Deck and its
own Go Live), a native engine on Mac and Linux, web pages on a newer Chromium, a Chat Bot with Auto Mod, and a long
list of fixes from testers' streams. Everything here was merged after Beta 0.5 and went to testers as 0.6 test
builds 1 to 22 from 2026-12-06 on.

### Added

- The Version 1 look everywhere: a new top bar, Live and Build screens, Settings with a side panel, pop-ups in
  titled cards, the Nunito font, switches instead of tick boxes, one colour per button job, and Dark and Light
  themes that apply at once with no restart (#1342 and the V1 patches before it, #1124 to #1135).
- Companion app for Android and iPhone (App Store): pair by QR code, then use the phone as a camera, share its
  screen with sound, read and answer chat, use it as a Stream Deck (Deck tab), mark moments, run a Chat Bot tab,
  and see Live, a tally and leaf pictures (#1416, #1419, #1421, #1437, #1439, #1636, #1640, #1655, #1913).
- Go Live On Phone: stream straight from the phone to Twitch, YouTube and Kick with Stream Details, a network test,
  camera, screen or both with a face bubble, Two Cams, the phone's own chat, Read Chat Aloud, Privacy Lock and a
  Stand By card, no PC needed (#1691, #1693, #1696, #1703 to #1716, #1731, #1748, #1782, #1784, #1865).
- Phones reach SprigCast's engine directly (H.264 or HEVC), over Wi-Fi or a USB cable, find the PC again by
  themselves, show their battery and a health line, and say when Windows Firewall keeps them out, with one-click
  Allow (#1459, #1466, #1590, #1597, #1601, #1605, #1617, #1632, #1648).
- Guest Link: a free direct guest camera and mic, a QR code, guests who ask to join, guest PNGtubers, and a guest on
  the same Wi-Fi as the PC (#1537, #1838, #1842, #1937).
- Co-Stream: a two-person bloom with two cameras, two mics and two screens (#1738, #1739).
- Stand By: a "Please Stand By" card in place of a camera, from a hotkey, the right-click menu or the phone, with
  privacy cover pictures and Surprise Me (#1735, #1736, #1740, #1933).
- Chat Bot (Tools → Chat Bot): commands, timed messages, a bot account on Twitch, Kick and YouTube, points and
  leaderboards, ready-made commands, Also Does actions (shoutout, clip, marker, timeout or ban everywhere), Works
  In, Test Chat, raffles, streaks, typo help and Sap live data (#1365, #1377, #1827, #1830, #1831, #1914, #1915, #1918, #1929).
- Auto Mod: spam bots banned from default lists, blocked words and sites, caps, repeats and first-link checks on
  Twitch, YouTube and Kick, with Recent Bans and Undo (#1821, #1822, #1853, #1854).
- Unfollows (Twitch only): a private list of who stopped following and who came back (#1981, #1982).
- TikTok chat and events through TikFinity, off by default, and chat sent back through it (#1966, #1968, #1980).
- Plugin Store as a real store: search, categories, featured plugins, a card grid and plugin pages (#1550).
- New store plugins: Text to Speech, Emote Wall, Sponsors, Goal Tracker, Video Requests, News ticker drawn by the
  engine, Critter Catch moves, Chat Walkers duels and Battle Royale, and seasonal card looks (#1350, #1352, #1373,
  #1385, #1438, #1600, #1721).
- Plugins added like sprigs, each in the Plugins folder, with Preview samples, Simulate, Looks with a glass card,
  a Brand Kit, Show/Hide transitions and an Ignore List shared by every plugin (#1348, #1351, #1381, #1542, #1564).
- Rewards (Tools → Rewards): your Twitch and Kick channel point rewards in one window, picked by plugins, with
  queues, Wait for Other Redeems and Show In blooms (#1360, #1364, #1367, #1383, #1387, #1790).
- Instant Replay: Save This Replay, vertical replays, more angles, a chat command and a Glass Drop intro (#1575, #1576).
- Trim and Export (File → Trim and Export): copy part of a recording or replay to MP4, or crop it to vertical with
  a round or square facecam (#1525, #1672, #1673).
- Sound: Audio Split (Tools → Audio Split) for headphone mixes per app, Music Mode, Low Delay for instruments,
  sound-only recordings (WAV, FLAC, MP3), each mic as its own WAV, a Loudness Meter in LUFS, sound files with Play,
  Pause and fades, and tracks you pick for clips and recordings (#1520, #1521, #1523, #1522, #1548, #1670, #1840,
  #1848, #1962, #1965).
- Leaf Record: a file of its own for each leaf you pick (#1877, #1878).
- Record My Screen in the File menu and the tray (#1554, #1557).
- Build: rename in place, pick several items and remove them together, snapping to even spacing and thirds, a leaf
  quick bar, Quick Layouts (Cam in the Corner, Game and Cam, Just Chatting) and Split Vertical Into Its Own Sprig
  (#1567, #1910, #1911, #1916, #1917, #1919, #1922, #1976).
- Search Help (F1) finds help pages offline, and Go There opens the place (#1687).
- Safer updates: staged releases reach testers first, Stable or Test builds in Settings → Updates, and Go Back a
  version or Go Back to Stable (#1515, #1517, #1519, #1668).
- Gardens: list and restore an earlier version of the open garden (#1508, #1534).
- You're Muted: a muted mic that hears you talking on air says so (#1502).
- Linux as one AppImage file too, and global hotkeys on Wayland (#1513, #1533).
- Break & End Guard: Goodbyes, a Just Chatting bloom a few minutes before the ending (#2003).
- Word Bloom: a word game chat plays together on Twitch, YouTube and Kick, with a global board, start and end,
  sounds and optional lofi music, looks, golden words, boss levels, an idle mode, Leaves by difficulty, a points hint and
  chat word duels (#2109, #2112, #2113, #2114, #2123, #2130, #2135, #2138).
- Chat Bot points games: roulette, slots, coin flip, duels and pots, and plugins that give points (#2027, #2064).
- Chat Bot Says phrases, First-Time Hello and Thank-Yous, Also Does actions that go back after N seconds, and a
  Turn On a Filter action (#2091, #2092, #2098, #2099).
- Sound files: playlists with Shuffle, Next and Previous, auto-play on picked blooms, Back On Air, one settings
  window in Sound, Play and Pause hotkeys, and play and pause from the phone's Deck (#2066, #2067, #2076, #2077,
  #2083, #2084).
- Twitch Enhanced Broadcasting on Apple-chip Macs (#2090).
- Phone app in Spanish and French, your own pictures on the Stand By card, and Send Logs straight to the report
  inbox (#2039, #2040, #2074, #2075, #2116).
- Chat panel slash commands run through each site's own API (#2072).
- Control API: chat, rewards, stream details, phone, Audio Split, Leaf Record, Chat Bot and Build calls (#1407,
  #1654, #1705, #1892, #1930, #1935).

### Changed

- Native engine on Mac and Linux too: cameras, screens, sound devices, Move and Prism are read and drawn by the
  engine, with a frame budget, resting off-screen sources, previews that slow down on battery, and a software
  renderer fallback (#1391, #1393, #1394, #1401, #1404, #1587, #1593, #1607, #1637).
- Web pages run on CEF (SprigCastPages, a newer Chromium) instead of Qt WebEngine, with page settings for sound,
  size and zoom, smart links and a live preview (#1861, #1896, #1900, #1912).
- Smaller downloads: no OpenCV on Mac, headless OpenCV on Linux, and trims to Chromium and Qt parts (#1389, #1903,
  #1925).
- Faster cold starts: one file read per module and no source reads at start-up (#1492, #1749).
- Optimize uses the engine's own drawing speed test, keeps 30 fps when the graphics card is already busy, and a
  weak PC at 60 fps is asked about it before going live (#1633, #1664, #1826, #2131).
- Clearer words: Stream doctor, Garden check, the last-stream rating and the status word say only what really
  happened (#1516, #1759, #1799, #2008, #2043, #2044, #2047, #2058, #2069, #2082, #2095, #2097, #2119).
- Spanish and French are complete again (#1398, #2038).
- Each system in its own words: Mac, Linux and Windows names, ⌘ and ⌥ marks on a Mac, and bloom, not scene
  (#2030, #2031, #2033, #2034, #2085, #2086, #2089, #2105, #2137, #2139).
- Chat Bot lines go out as the bot while it's signed in and as your own account otherwise, never as an error,
  typo help knows every plugin's chat words, and YouTube lines stay inside YouTube's daily quota (#2059,
  #2062, #2100, #2134, #2136).
- Lighter on a weak PC: shorter holds opening pop-ups, Settings, Chat Bot, menus and Go Live (#2023, #2042, #2052,
  #2071, #2078, #2079, #2096, #2117, #2125).

### Fixed

- Garden and bloom switches: no freeze, memory given back afterwards, hotkeys handed over, cameras reuse their
  mode list (#1496, #1558, #1585, #1887).
- Drag crashes in the Build list and Leaves list (#1353, #1560, #1563).
- Phone screens turn once, cleanly, and keep their last picture until the leaf turns too (#1473, #1530, #1598,
  #1679, #1697).
- Mac: menu says SprigCast, desktop sound leaves SprigCast out (no echo), no helper restart loop, a page helper
  crash at quit, and a software renderer that falls back to the Python engine (#1423, #1485, #1745, #1803, #2011).
- Linux: Wayland screen shares that stay picked or canceled, no keyring question at the first page, and a short
  window keeps a full Vertical canvas (#1433, #1447, #1743, #1907, #2012).
- Windows: a sign-out or shutdown is not a crash, and keys are saved for this computer only (#1541, #1860, #1939).
- Mikedog151's and Zoosie's reports: memory map crash, soft capture card picture, frozen-PC bitrate, mic hints
  (#1777, #1970, #1972, #1974, #1978).
- Raid clips play on https pages, and a page closed while it opens no longer crashes the helper (#1997, #2001, #2010).
- Twitch sign-ins that can't be renewed say why, and an expired one waits instead of reconnecting all night
  (#1998, #2061).
- One camera, one reader: two sources of the same camera share it, and its picture stays with its sound (#2046,
  #2049, #2080, #2094).
- Streams: sound no longer drifts ahead of the picture, a link that caught up asks for a keyframe, and
  one-connection streams get a bigger send buffer (#2022, #2050, #2053).
- Mac: streams to YouTube, Kick and Facebook no longer stall after a few frames (#2140), no freeze when macOS
  asks for iCloud Drive access, and auto-pilot really changes the VideoToolbox
  bitrate, and a busy bloom's Live preview costs far less on Retina screens (#2087, #2120,
  #2124, #2126, #2127).
- Linux: no cut-off text in Paste a Link and short windows, with Sound beside the Vertical canvas (#2025, #2108,
  #2111).
- Auto Mod stops the Kick AI bot wave, and Kick timed messages go out without links (#2041, #2045).
- Critter Catch and Punishments: no idle memory pile-up, no window freeze from stage sounds, a last-second
  Jar plays out, and chat says caught only after the Basket plays (#2118, #2121, #2129, #2132).
- Go Live On Phone: dead zones, weak uploads, a steady frame rate and louder Read Chat Aloud (#2016 to #2021,
  #2024, #2026, #2035, #2037, #2115).
- Installer: a fresh uninstall log each install (#2060).
- Short windows keep their bottom panels, a closed sound-file pop-up leaves nothing running, and a long
  playlist opens without a freeze (#2122, #2128, #2141).

### Removed

- Qt WebEngine (web pages run on CEF) (#1900).
- The TikTok tab in Break & End Guard (#1719).

## Beta 0.5 (2026-12-06)

SprigCast on a Mac and Linux, your phone as a camera or a screen, a Control API that other apps can build on,
and a long list of fixes from real streams and a tester's low-end PC. Everything here was merged after Beta 0.4 and went to testers as test
builds from 2026-11-25 on.

### Added

- News ticker (store plugin): a thin bar along the bottom that scrolls your own messages, like a TV news crawl,
  with a label, speed, bar height, colours and three looks. Apps and the Stream Deck can show, hide, add or swap
  messages (`ticker.*`).
- Phone Camera: any phone's camera over Wi-Fi, with a QR code and a pairing code, nothing to install. It has a
  live view and a full-screen view on the phone, follows the phone's shape as it turns, sends the phone's mic
  (on by default), goes blank 2 s after the phone stops and reconnects by itself after a restart (#952, #955,
  #958, #959, #961, #962, #963, #966, #968).
- Android Screen: an Android phone's screen over USB, with its sound. It turns with the phone, trims black edges
  and can fill the canvas. Google's adb is downloaded only when you ask (#952, #953, #957, #958, #959, #961, #964,
  #965).
- Get started has a Connect your places step, and place tiles show the official Twitch, YouTube, Kick, TikTok, X
  and Facebook logos. The logos also show in the + Add menu, Show all, Settings → Stream and the mixed chat list
  (#975, #977).
- Chat mod tools: Delete, Timeout and Ban buttons when you hover a chat line, a chatter's card when you click their
  name, and moderation for YouTube chat. A Mod bar for your Twitch chat (slow, followers-only, subs-only,
  emote-only, Shield, clear), a First tag for first-time chatters, a word and link filter, and a mod log (#978,
  #979).
- Chat looks: pick Classic, Bubbles, Compact or Big text in the Chat panel's ⋯ menu, and turn times, platform logos,
  badges and name colors on or off (#980).
- Chat emotes: animated emotes move in the Chat panel and in the Chat source on your stream, and 7TV, BetterTTV
  and FrankerFaceZ emotes show as pictures (all three for Twitch; 7TV for Kick and YouTube). Wide emotes keep
  their shape. Turn either off in the Chat panel's ⋯ menu → Look, or with Animated emotes in the Chat source's
  properties (#1000).
- Echo Reducer filter, and a Listen card with meters in Filters (#962, #963, #966).
- Video delay for cameras (#951).
- Copy and paste filters, and leaves between sprigs; Duplicate (Ctrl+D); F2 renames blooms, sprigs and filters
  (#939, #942, #946, #947, #948).
- Twelve store plugins: Live count, breaks, hydration, ads, clips, socials and more (#968, #969).
- Stream Deck: ready for the Elgato Marketplace, with a Teleprompter key, Show or hide on both canvases, and leaves
  inside sprigs. It speaks Control API 1 when SprigCast offers it (#933, #941, #974).
- Tools → Check for updates… (#931).
- Control API: viewer counts for apps like StreamBridge, a published protocol.json, events by name, errors that
  name their field, step ids, camelCase spellings and toggle actions. Apps that ask for API 1 get camelCase
  answers and events with their data in one place; apps that don't see no change (#968, #970, #971, #973).
- Test builds update themselves. Each test build is numbered (Beta 0.5 test build 1, 2, 3...), checks for a newer
  one every few hours and installs it in place, the same way published versions do. A published version beats
  every test build of it. From Version 1 on, Settings → Updates lets you pick stable versions, test builds or
  both. A tester who skipped builds sees what changed in every build since theirs (#984).
- Move store plugin: something in a bloom slides, grows or turns when you press a hotkey or a Stream Deck button,
  an app asks, its bloom shows or goes off air, it's switched on or off, its video starts or ends, you go live or
  stop, recording starts, or another move ends. Seven easings, stay or go back, trade places with another item,
  and one more thing on the way (show it, hide it at the end, bring it to the front, play or pause its video,
  mute or unmute it). Both engines draw the trip frame by frame. Move value slides a setting (a filter's
  strength, a text's size, a color); Sound move bounces, grows or wobbles while a mic is loud; Camera move turns
  a webcam's own pan, tilt and zoom on cameras that can. OBS Move filters come over as these (#984).
- On-stream chat looks: Garden card, Clean outline, Minimal and Big text (#984).
- Numbered test builds ("0.5 test build N") that update in place: test builds check for updates every time they
  start, the Update window says why a check or download failed and where to get it by hand, and Setup's own log
  is kept (#982, #985, #987, #990, #997, #1003).
- Share logs (opt-in, off by default): crash and import reports join stream summaries (#983).
- Preview on/off on a canvas's right-click and a Preview while live switch in Settings, with tour stops (#986).
- Live's canvas card on a canvas's right-click (#989).
- Animated chat emotes, plus 7TV, BetterTTV and FrankerFaceZ emotes (#1000).
- Linux and macOS downloads, with an app entry and icon on Linux and the SprigCast icon on a Mac (#1005, #1007,
  #1010, #1037, #1075). The Mac download is a disk image: open it and drag SprigCast onto Applications. It's
  signed with SprigCast's Developer ID and notarized by Apple, for Intel and Apple Silicon Macs on macOS 14 or
  newer, and offers to move itself to Applications when opened from elsewhere (#1049, #1057, #1078, #1090).
- A Steady bitrate switch in Settings → Stream → Quality → Fine tuning, on by default (#1005).
- Light / Dark switch in Settings → Appearance, with five light themes (#1021).
- Seeds: small scripts that tend your stream, in Tools → Seeds, with a memory cap (#1025, #1028, #1029).
- Prism: a shader filter with ready-made looks that also reads OBS shader files (#1030, #1036).
- Tilt: lean, turn and roll a source in depth (#1031).
- Gradient source, a live preview and looks in source pop-ups, and our own color picker (#1018, #1032).
- Mist: Blur, Frosted, Motion and Pixelate, over the whole source or an area (#1033).
- Overlay: one sprig on top of every bloom (#1035).
- VST plugins as a sound filter, each in a helper program of its own (#1038).
- Hang: flip a game sideways or hang it upside down, then it flips back (#1039).
- Spanish and French, picked in Settings → Appearance → Language (#1040).
- On a Mac: cameras and microphones, desktop sound and one app's sound, Display Capture and Window Capture,
  Phone Screen for iPhones and Android phones, global hotkeys and push to talk, and start at sign-in (#1062,
  #1064, #1068, #1069, #1072, #1097).
- On Linux: sound and cameras, desktop sound with PulseAudio or only PipeWire, screen and window capture on X11
  and on Wayland, SprigCast Camera through v4l2loopback, global hotkeys and start at sign-in (#1068, #1069, #1072,
  #1081, #1093, #1096, #1098, #1099).
- Check for updates and in-app updates on a Mac and Linux, and Restart now there (#1073, #1076).
- Listen through and monitoring on a Mac and Linux (#1084).
- Encoders on a Mac and Linux: Apple's own chip (VideoToolbox H.264 and HEVC), Intel and AMD graphics on Linux
  (VA-API), SVT-AV1 recordings everywhere and Apple ProRes 422 recordings on a Mac (#1047, #1051, #1055, #1056).
- VST plugin windows on a Mac and Linux (#1101).
- Setup asks who SprigCast is for, just you or everyone on this PC, on a page of its own. Delete everything in
  the uninstaller also removes the install folder. The Windows installer is signed (#1053, #1054, #1094).

- Stream plugins in the store, each in its own sprig: Alerts (a card and sound for each Twitch event, with your
  own GIF, picture or video and the words at the top, middle or bottom), Text to Speech (chat, rewards and cheers
  read out loud in a free voice or your own service's), Emote Wall, Chat Walkers (chatters walk the bottom of the
  stream as Village Critters), Critter Catch (viewers catch critters with Jars), First Five, Fan Crown, Roll Call,
  Streamer Punishments, a Random clip player that plays a raider's clip, and Cover art (#1203, #1239, #1240,
  #1243, #1244, #1245, #1246, #1247, #1248, #1251, #1252, #1256, #1278).
- Break & End Guard: ads on breaks, an ending ad, a raid search with a Next stop card and viewer picks, a raid clip
  on the Ending bloom, then every place goes offline; end.in and Stop Recording Too (#1213, #1214, #1215, #1216,
  #1255).
- Stream events for plugins from Twitch (follows, subs, cheers, raids, redemptions), YouTube (members, milestones,
  gifts, Super Chats, new subscribers) and Kick (follows, subs, gifts, Kicks) (#1241, #1286).
- Rewards: one list of your Twitch and Kick channel point rewards, with SprigCast's own ones changeable there and a
  spam gate on all of them (#1280, #1292, #1307, #1317, #1323).
- Preview samples for every plugin that draws on screen, and Simulate, which sends made-up Twitch, YouTube and
  Kick events to event plugins (#1275, #1277, #1281).
- Live captions: speech to text on the processor (whisper.cpp in a helper of its own), only while your mic is
  unmuted. Captions show on screen with styles, word highlight, outline and shadow, and go out as closed captions
  in the stream where the site shows them. Words To Know helps with names, and a Sharper speech model is a choice
  (#1265, #1269, #1270, #1272, #1273, #1300).
- The SprigCast Twitch extension for viewers: Critter Dex, My Walker, leaderboards, Punish and Stream tabs (#1257,
  #1261).
- Instagram Live in the places list (#1129).
- Settings lets you choose the graphics card SprigCast draws on (#1106).
- Camera move with a webcam's own pan, tilt and zoom on Linux, and for USB webcams on a Mac (#1107, #1108).
- SprigCast Camera on a Mac (#1102, #1103), and MOV recordings on a Mac (#1122).
- Easing on Fade, Slide and every timed transition (#1142, #1154).
- Move: one key for there and back, with an optional sideways flip; the Stream Deck plugin 0.5 has SprigCast's
  icons, Countdown keys, Monitor, Ducking and Destination (#1152, #1188, #1189).
- Countdown can go to a bloom at zero, after a wait and only while live (#1249).
- A Stinger's vertical video is filled in when you choose its clip (#1199).
- The Control API reference reads like obs-websocket's, with store plugins and typed events (#1151, #1217).

### Changed

- Importing from OBS, Streamlabs or Meld brings over more: extra OBS filters, sound details (mono, balance, sync,
  tracks), camera flips, slide shows, and your OBS profile's frame rate, recording and encoder settings (never
  stream keys). The import report groups what to check, with Open buttons, and offers the store plugins the
  import needs (#981). OBS's camera Video Delay and Image Mask come over too (#984).
- Links in the app, the installer and the notices send people to sprigcast.slothbloom.com, not GitHub (#930).
- Android Screen: the engine decodes the phone's video itself, so no picture goes through the slower part of the
  app. Lighter on low-end PCs; the old way stays as a fallback. Not yet tried with a real phone (#999).
- Twitch asks for more permissions for the new plugins and mod tools, so reconnect Twitch once in Settings → Stream
  (#969, #979).
- YouTube streams over RTMPS and reconnects a stalled connection after 5 s (#937).
- PNGtuber upgrade, and every flat pop-up now has titled section cards; Filters has sections and label colors
  (#939, #940).
- Transitions: the card fits the Live screen, Between blooms is grouped by bloom, and Move glides one sprig placed
  twice (#943, #944).
- Light PCs: lighter background work on PCs with little memory, PCs under 6 GB keep their memory pages, and the
  transition preview is mixed small (#934, #935, #949, #950).
- Sound uses Windows audio scheduling with more capture room (#936).
- Mic priority and memory breakdown in the logs (#936, #937).
- YouTube streams are Public by default and remember your choice (#995).
- A canvas is drawn only as often as its places take frames, so a 60 fps canvas feeding a 30 fps place is drawn
  at 30 (#996).
- Hybrid laptops draw on the high-performance graphics card, with lighter previews when that card has no screen
  (#992, #994).
- New capture cards start at a size that fits the canvas, not always 1080p60, with a bigger capture buffer
  (#1002, #1004).
- Clearer Live banner states: waiting for internet, the site may have ended the stream, and Back live (#1002).
- Optimize sets small PCs that encode on the processor to 720p30, and its lighter processor preset takes effect
  (#1010, #1014, #1017).
- The main window fits 1024x768 screens and short scaled laptop screens, top to bottom (#1013, #1015, #1017,
  #1023, #1024, #1026).
- First-run pop-ups folded from four to two (#1027).
- Sprig icons follow the number of leaves, and showing a leaf reloads its web page (#1018).
- Every main-window card has an edge (#1021).
- Automatic update checks wait while you're live or recording; the check at start and Check for updates always
  work (#1020).
- Reports list capture devices, who switched a place off, and what the processor and disks did during long waits
  (#1001, #1002, #1013).
- Each system shows only what works well there; anything else is hidden or has that system's own way (#1069).
- PCs without OpenGL 3.3 draw on the processor, and below 480p30 the processor encoder uses its fastest preset
  (#1059).
- Intel Macs show the real processor name and never get the heaviest settings; Optimize keeps an Intel Mac at
  720p and App Nap no longer slows SprigCast (#1058, #1061).
- Filters no longer hands the picture to Python, so previews stay smooth with it open (#1095).
- TikTok's sign-in is hidden until TikTok approves the app; streaming with a TikTok key still works (#1082).
- A stretched picture's look (a color or a gradient) runs at its drawn size in both engines (#1052).

- The new engine draws on a Mac and Linux too: its player, mixer and writers, and an OpenGL compositor with
  transitions, on by default on a real graphics card. Projectors, source pictures, plugin pictures, screenshots and
  clips are drawn by the engine as well (#1104, #1236, #1258, #1259, #1268, #1285, #1288, #1299).
- Optimize in one click (also from the Paths menu), with Adjust for the choices. It measures how busy the PC is
  first, steps down on a busy PC, never raises a place and keeps every gauge in the green (#1111, #1114, #1115,
  #1139, #1143, #1163, #1294).
- The status word is judged like a viewer would: late or slow drawing alone is Busy, it says Struggling only when
  the stream or recording really loses frames, and it holds steady instead of flapping (#1159, #1160, #1167,
  #1174, #1209, #1210, #1229, #1232).
- Stream doctor says when something makes SprigCast work harder and names an app that keeps the graphics card busy
  in bursts. On Windows, SprigCast's graphics work goes ahead of other apps' (#1109, #1250, #1264).
- Updates are checked when SprigCast opens and when you ask, with no timer (#1137).
- Smaller downloads: the Mac one has one architecture and only the Qt SprigCast uses, and the Linux one about
  100 MB less (#1173, #1290).
- Places with one server for everyone fill it in, so you paste only the stream key, and Connect Twitch comes with
  its code filled in (#1180, #1231).
- Cameras on Windows use SprigCast's own reader, which reuses its memory, and a camera at the canvas rate skips no
  pictures (#1141, #1146).
- Intel Macs stream on Apple's encoder, and HDR capture cards get the HDR look by themselves (#1110, #1113).
- Web pages kept running load at start, not on their bloom's first switch (#1235).
- Countdown keeps one Time in seconds (#1150).
- Clearer reports and logs: the crashed thread is named (with macOS's own crash stack on a Mac), every hotkey press
  and where a start or stop came from, and checks on each picture sent to a place (#1123, #1176, #1177, #1262,
  #1267).

### Fixed

- The previews stay smooth with the Filters window open. Its Before and After pictures were handed over 60
  times a second, which kept the whole app working on every frame; they are now taken as often as the window
  shows them (15 a second). Not tried on a real PC.
- A web page's sound keeps a little more queued ahead (about 107 ms), so switching to a bloom full of pages no
  longer makes its sound drop out for moments. A clips page did that each time its bloom went on air.
- A new capture card starts at the smallest size that covers your canvas and at the canvas frame rate. Every
  card used to start at 1920x1080 at 60, so a low PC with a 480p canvas took in and shrank several times the
  picture it could show. A size you already chose is left alone.
- The log says when a sound goes over 0 dB (it distorts on the stream) and when an open microphone or capture
  card has given only silence for 3 minutes, including when Windows' microphone privacy is what blocks it.
- The "Your PC is busy" note no longer names parts of Windows nobody can close (dwm, audiodg, svchost).
- When a capture card opens in no mode, the log says how many modes were tried. It read as if only one size had
  been.
- After your internet drops and comes back, places reconnect sooner. A site turns the old stream key away for a
  short while after a drop, and SprigCast used to read that as "the stream has ended" and slow to one try every
  30 s. For 90 s after a place was live it now keeps asking at least every 10 s. Not tried on a real stream.
- The Live banner is clearer in an outage. When every place drops at once it says "Your internet seems down"
  in place of one "Reconnecting to…" per place, a place that keeps refusing reads "may have ended this stream.
  Start a new one there, or check its stream key", and a green "Back live" shows for 8 s once places return.
- A crash ("Access violation in mmdevapi.DLL") when an app's sound was let go while the PC was stalled: its
  reading thread could still be using what was freed. It ended a tester's update download half way. Not
  reproduced; found by reading the code after his crash.
- Test builds check for a newer build at every start, not at most once in 3 hours: a tester who restarted
  twice within an evening never heard that two fixed builds were out. The log now says when a check is not
  due, when a build was skipped and when the offer waits for the stream to end.
- Twitch Enhanced's numbers survive a reconnect: its frame count no longer starts again while its drops carry
  on (a stream read 6.0% dropped where it was about 1.5%, and 1,382 ms to encode a frame), and the stream
  report's header counts the encoders its places share.
- The log no longer says "dropped N frames that Python took too late" while a stream's places are all
  reconnecting. Those frames had nowhere to go, and the count started from hours earlier.
- A place switched off while live is named in the log with who did it (the places list or the app that asked
  over the Control API), and the end-of-stream summary keeps that place's numbers.
- A capture card is no longer paired with a microphone of the same make (a fifine card with a fifine mic). When
  no sound is found for a card, SprigCast says where to pick it, and the log lists the inputs it saw.
- Capture cards at large modes get a bigger buffer, so "real-time buffer too full" drops are less likely.
- Streamer.bot and other apps can connect as soon as SprigCast starts: the Control API opens first and answers
  their requests once the window is ready, so they no longer fail and wait 30 s to try again (#984).
- A freeze in Filters, a freeze after stopping a stream, x264 log spam, the bitrate-step warning and the stream
  report's numbers on low-end PCs (#949, #954).
- Break & End Guard no longer stops stream start and end events from reaching other apps (#970).
- Web pages never show an error page and reconnect on their own; they no longer open a video capture service
  (#937, #963).
- The canvas keeps its look while you edit a sprig (#965).
- Pop-ups: long drop-down items, framed windows on small screens, and scrolling only on small screens (#938,
  #955).
- Command search opens on the window's screen, and the search button takes every click (#945, #947, #949).
- Hide reaches a vertical bloom's own sprig and works on every shape (#947, #948).
- The PNGtuber card opens without a stall, and Filters opens without a hitch (#942, #943).
- About buttons keep their rounded shape in the installed app, and the Build inspector fits beside its scroll bar
  (#932, #967).
- A graphics chip that can't keep up no longer freezes the window or the stream. SprigCast used to hand it every
  frame's work anyway, so the work piled up: a tester's stream sent no picture for 64 s and the window froze for up
  to 50 s with a capture card on a low-end PC. Now the picture is drawn as often as the chip can draw it, and
  previews drop to 5 a second while the chip stays pinned. Not yet tried on that PC (#1001).
- Reports list each camera and capture card: what was asked for, what it gave and what it offers (#1001).
- Start-up crashes: keyring now goes straight to Windows Credential Manager, and only the window's thread tidies
  Python's memory (#989, #1041).
- SprigCast Camera offers its update when it turns on, and updates only when it changed (#988, #990, #991).
- A graphics card that falls behind isn't handed more work than it can finish (#1001, #1013).
- Places come back within seconds after an internet drop, and an outage no longer counts as the server refusing
  (#1002, #1006, #1009).
- A dead connection on a very quiet stream is noticed in about 15 to 27 s (#1005).
- No more false "Python took too late" warnings (#1002).
- Capture card sound pairs with its picture (#1002).
- Android Screen on a slow PC: steadier sound, lighter pictures, adb found once (#998).
- Web page sound no longer gaps after a bloom switch, and previews stay smooth with Filters open; the Filters
  Before/After pictures show again (#1004, #1013).
- Recordings: MKV and FLV write to disk within a second, honest counts of missing frames, and clear words when a
  recording gets no picture (#1005, #1010, #1011, #1014, #1017).
- Huge pictures are loaded at a size the PC can hold, and ones past 100 million pixels are refused (#1012).
- Stress-test fixes: very long bloom names, wrong filter values over the Control API, going live again right
  after a stop, and a source with a bad size (#1005, #1006, #1007).
- The no-picture message stays on screen and isn't hidden by Get started (#1008, #1016).
- Projector keeps drawing with previews off, and Last streams tiles aren't squashed (#1019).
- A stream's report keeps every place and counts real reconnects (#1020).
- No freeze at the first start after an update (#1022).
- The Build canvas tabs and an open sprig show the same canvas (#1034).
- Settings → Audio device lists keep their bottom edge (#1042).
- Fixes from tester reports on 27 Nov (#993).
- Pop-ups no longer hold the main window still on Windows (#1074).
- A recording stopped before its first frame reached the disk leaves no file, a full disk no longer leaves an
  empty one, and recordings cut by a crash or a hard kill are found and tidied at the next start (#1070, #1079,
  #1085).
- An app's stream start never waits on the share card (#1070).
- Desktop sound keeps up on a busy PC, and cancelling a sign-in no longer joins the place (#1086).
- A camera that comes back on a new path is found again, and a garden says which store plugins it waits on
  (#1088).
- Mac cameras and mics: a pause between frames is no longer taken as unplugged (#1080).
- Mac: settings are kept between runs, text draws faster and the wording fits a Mac (#1071).
- A Browser source with an empty page no longer errors in the preview (#1083).
- Chat's mod bar wraps in a narrow panel instead of cutting its names (#1089).
- Hang flips back after a hand switch, and note buttons follow the chosen language (#1048, #1077).
- Prism's looks on a color source in the OpenGL engine; Android Screen is listed once in + Add (#1045).
- Linux fits 1024x768 beside GNOME's dock, shows no keyring box at a fresh start, uses SprigCast's name in GNOME,
  starts under X11 (bundled libxcb-cursor) and has no Windows words (#1043, #1044, #1078, #1096, #1100).
- Qt's own buttons and menus show in Spanish and French on a Mac and Linux too (#1078).
- Logs say whether a phone camera's sound reaches the mixer, and name each camera's colors (#1087, #1091).
- Weak and busy PCs: no once-a-minute hitch, no freezes at start-up, sound capture never waits for the mix, a
  memory floor while live, lighter desktop sound and pop-ups, and a pop-up opened while live no longer stalls the
  app (#1138, #1162, #1171, #1192, #1230, #1297, #1298).
- A recording that can't keep up says so and steps down (#1118, #1121).
- Mac: faster capture cards, no extra Dock icons, lower idle CPU, a steady camera on a faster canvas, one drawing
  for the virtual camera and preview, a quiet mic isn't taken as lost, and a copy already in Applications isn't
  offered a move (#1117, #1122, #1127, #1145, #1184, #1187, #1208, #1211, #1234, #1311).
- Linux: XWayland on Wayland desktops, held screen shares, helper windows under SprigCast's icon, file pickers in
  your own folders, and only sound from the desktop sound reader (#1126, #1144, #1279, #1282, #1293, #1316).
- A long frame right after the PC wakes from sleep isn't called stuck (#1309).
- Plugins: news never stops Go Live, Be Right Back and clips work on the new engine, store plugins update, plugin
  cards crop to the card, and no freeze at stream start (#1274, #1276, #1295, #1299, #1301, #1303, #1305, #1308,
  #1313, #1315, #1322, #1324).
- Crisp icons at in-between scaling, number boxes with no cursor jump, the header doesn't refit on the same words,
  Reset panels puts Chat back on Live, and a settings copy only fills what it was made from (#1116, #1125, #1182,
  #1194, #1196, #1266).
- A second copy of SprigCast leaves the first one's Control API files alone (#1200).
- Plugins added in an open sprig go on both canvases, Chat Walkers show on a vertical canvas with their Connect
  card back, menus show "&" in names like Break & End Guard, and removing a vertical-only plugin leaves no hidden
  source (#1327).
- Low-end PCs: no NVIDIA, AMD or Intel encoder check on a PC without that maker's graphics card (it froze stream
  settings for 4.8 s), and "End the stream?" opens at once on a PC low on memory (#1330).

## Beta 0.4 (2026-11-24)

Lighter on older PCs, steadier with the HD60 X, and a first-start tour with Pip. Everything here was merged after
the Beta 0.3 test build; most of it went to testers as test builds from 2026-11-22 on.

### Added

- The tour with Pip: offered on first start, 24 stops with three try-it stops, and Help to replay it (#917).
- Video capture has a Custom device mode that sets the device's size, rate and format (#921).
- Mood filter: an "HDR game to SDR" look for consoles that send HDR (#922).
- Filters per canvas: one source can show on both canvases with its own picture filters on each (#904).
- A file or color per bloom (#899).
- Window capture lists window titles and Store app names, has search, and can show SprigCast's own pop-ups (#889).
- The web page card has an Interact button (#891).
- Help → Get help on Discord opens the SprigCast server (#911).
- Garden check shares identical copies of a source as one (#905).
- `app.stats` has engine ticks, canvases drawn and `redrawsBy`, which names the source that keeps a still bloom
  redrawn (#900, #902, #903).

### Changed

- Light PCs: still blooms aren't redrawn, a Light live preview, x264 on older AMD graphics, videos decoded on the
  graphics card, and video uploads that never wait on the card. Optimize reminds a light PC to pick its settings
  (#896, #898, #899).
- Memory: idle memory is given back after bloom switches and at rest, web pages get a 512 MB graphics budget on
  PCs with more than 8 GB, and the Stats panel and stream report show memory the way Task Manager does (#883, #900,
  #907, #923).
- Twitch Enhanced uses HEVC for the qualities Twitch asks HEVC for, sends vertical at the place's size, and is back
  on for vertical (#895, #897, #909).
- Pop-ups fit any screen: tall ones scroll and every one stays on its screen, the Optimize window included (#914,
  #915).
- Inspector: titled cards, one "Also in" pill, and values beside their labels (#893).
- Garden check is sized and on brand, with a round × everywhere (#884).
- The Live banner keeps one size at any width, and places lowered together share one line (#885).
- Web pages' Sort A–Z skips a leading emoji (#892).
- Logs: every place on/off change, page console errors and reloads, what page sign-in requests send, memory free
  and page faults during long waits, and the memory map around each camera's first opening (#890, #892, #894,
  #908, #910, #912, #916, #918).

### Fixed

- HD60 X: dark game scenes no longer reopen the card, it isn't reopened every 6 s while the console sleeps, a card
  given a signal opens again with its list read afresh, a refused size is remembered, a one-size card points at
  Elgato's Input EDID mode, and its sound's slow clock is evened out (#884, #918, #919, #920, #923, #925).
- Streams on older AMD graphics stay connected, and a second click waits for SprigCast still starting (#886).
- A stream that gets no frames from the engine twice running takes them through Python instead (#901).
- A place that keeps turning tries away says so plainly (#906).
- Light PCs stop a stream cleanly (#898).
- Drags no longer hold up the picture (#907).
- Audio settings no longer freeze while sound devices are found (#913).
- The engine keeps idle staging for 60 s instead of 3 s, which stopped a 2-second frame stall (#924).
- Web panels close cleanly (#895).

## Beta 0.3 (test builds only)

The C++ engine now sends streams, writes recordings and keeps clips. Many of the Build and web page fixes were found
with a big garden brought over from OBS (88 scenes, 61 web pages, about 78 nested sprigs).

### Added

- Help → Get help on Discord opens the SprigCast Discord server, where #help, #bug-reports and #feature-ideas
  live.
- The license files are also at the top of SprigCast's folder (Programs\SprigCast), where people look for them, not
  only in its python folder. `app.info`, the hello and connection.json have `build`: the version as SprigCast
  shows it, naming a test build.
- Backdrop has new settings for fine tuning. Background Brightness (blur and picture), Person Brightness and
  Person Gamma light the room and the person separately. Edge Size grows or shrinks the cut around the person (a
  lower value drops chair backs and boxes the model keeps), and Steadiness sets how much each mask keeps of the
  last one against flicker. Engine interface 44. Not tried on a PC yet.
- Sign in with TikTok (Settings → Stream → a TikTok place): shows which TikTok account is connected, as
  "Name (@username)". It reads no stream key, because TikTok doesn't share one with apps; paste the key from LIVE
  Producer as before. Sign out deletes the sign-in and asks TikTok to cancel it. Uses TikTok's sandbox for now,
  so only test accounts can sign in until TikTok approves the app.
- Test builds for testers: pushing a `test-*` tag (for example `test-2026-11-21`) builds the installer and publishes it
  as a GitHub pre-release with docs/tester-guide.md as its text, so testers get a download link that lasts. The
  in-app updater skips pre-releases.
- Help improve SprigCast: after each stream of a minute or more, SprigCast can send that stream's report and
  today's log to the developer, with stream keys, passwords, names and addresses removed first. Off unless
  you turn it on: asked once after your first stream, and in Settings → General → Logs. Summaries go to the
  same report inbox as problem reports (kind "stream") and are kept 30 days.
- Help → About SprigCast has a Licenses link (every bundled part and its license), and a test build shows its
  build number and commit there.
- A plain user guide, docs/user-guide.md: install, first start, places, going live, and sending reports.
- The installer now puts SprigCast's license (`LICENSE.txt`) and `THIRD-PARTY-NOTICES.txt` in SprigCast's
  folder: every library it includes (Qt, Chromium, FFmpeg, Python and the rest) with its license.
- A test build says so wherever SprigCast shows or logs its version, with the build's number and commit (for
  example "0.2.0 test build 44932007527 (eafa358)"), so logs and problem reports name the build they came from.
- Going live first checks that every place's server can be reached (2 seconds at most, nothing is sent and the
  stream key isn't used). A place that would not connect is named in the Stream doctor's card before you are
  live, and in the warnings an app gets. Not tried on a PC yet.
- Two places that use the same stream key are named before you go live, since a stream key takes one stream at
  a time. A place that can't connect also says when another place uses its key.
- Backdrop filter for cameras and capture cards: blur the room behind you, swap it for a picture, or take it
  out. A small person-finding model (MediaPipe Selfie Segmentation, Apache 2.0) runs inside the engine as
  graphics card programs: no AI library, nothing on the processor, about 0.2 MB added to the engine. It makes a
  mask up to 30 times a second (15 on a slow card) only while the picture shows; a card older than Direct3D 11,
  or one that takes over 40 ms a mask, leaves the picture as it is and the Filters window says so. The blurred
  room leaves the person out, so their colors don't glow around them. Native engine only. Not tried on a PC yet.
- Web pages play MP4 videos: a page's H.264 MP4 (StreamBridge's Random Clip Player plays Twitch clips like that)
  is turned into WebM the first time it's asked for, on the graphics card when it can (AV1), else VP8, and the
  copy is kept for next time (1.5 GB at most). The page engine can't play H.264 itself, so these clips showed an
  empty player. Streaming players (MSE) asking for H.264 still can't play and say so in the source's status.
  Tried in the automated tests with a real page; not tried on a PC yet.
- Freeze works on one item: a Freeze filter put on an item (not on its source) holds that item's picture where
  it's placed, while the same source keeps moving everywhere else it shows. Engine side only for now (both
  engines); the plugin, hotkeys and Control API follow. Not tried on a PC yet.

### Changed

- Twitch Enhanced Broadcasting uses less memory. Its two NVIDIA encoders (and any NVENC stream or recording
  with B-frames or look-ahead) now open on the graphics device SprigCast already draws with, instead of each
  making a CUDA context of its own (about 490 MB together when going live on the test PC). If an encoder
  can't start that way it starts as before. `SPRIGCAST_NO_CARD_UPLOAD=1` turns it off. Not tried on a PC yet.
- The README says what SprigCast needs now (any graphics card with OpenGL 3.3; the CPU encodes when there's no
  graphics-card encoder) and how to get past Windows' "protected your PC" warning while the installer isn't
  signed.
- The log's "page helper memory" line says how much the page helper itself grew or shrank since its last
  line. It used to repeat SprigCast's own "(grew N MB in 60 s)", which read as the helper's growth.
- The log's "pages:" line (what each web page holds) is first written a minute after pages start, then every
  15 minutes. It used to come first after 15 minutes, so a short run never showed it.
- The memory line's count of Python objects is named "python objects since the last tidy", which is what it
  counts.
- The frame rate SprigCast shows (status bar, Stream doctor, stream report, apps) is the C++ engine's own
  while it draws every picture and hands every stream its frames itself. It used to count the Python drawing
  thread's ticks, which can come late without costing the stream a frame: the Stream doctor said "The preview
  runs at 42 of 60 fps" and stopped an app's go-live, and the report showed 54 fps at every bloom switch.
  Such a tick is logged as "late tick, no frame lost". Not tried on a PC yet.
- FFmpeg's log lines are written when they are said. Camera lines like "Could not set video options" no longer
  show up as errors minutes later when a place stops.
- The log line about frames the engine had ready but that were taken too late now names the picture (canvas
  and size) and says they were dropped.
- YouTube: a place signed in to YouTube checks its stream key when you go live and sends to the key your
  stream is waiting on. It used to keep the channel's first key, which could be an old one that YouTube
  refuses. Not tried on a PC yet.
- A place that can't connect says why in plain words (for example "the server ended the connection as it was
  starting") in front of the network's own "I/O error".
- A place switched off and back on while live sends the same encoded video as before (Twitch's quality or a
  shared encoder) instead of getting an encoder and a sender of its own, which overloaded the PC and made that
  place drop frames.
- Twitch Enhanced Broadcasting's connection is packed and sent by the C++ engine, like every other place
  already was, instead of by a busy Python thread beside the window. `SPRIGCAST_NO_NATIVE_ESEND=1` turns it
  off. Not tried on a PC yet.
- A chat box on the canvas draws new messages on a background worker instead of on the drawing thread.
- Source record's picture (the bloom without the sources you leave out) is drawn by the C++ engine and goes
  straight to its file, instead of Python drawing the whole bloom a second time every frame.
  `SPRIGCAST_NO_NATIVE_CLEAN=1` turns it off. Not tried on a PC yet.
- While the C++ engine draws and hands every frame to the encoders by itself, Python's drawing thread now rests
  between previews instead of working every frame (about half the work at 60 fps, less with the window hidden).
  A bloom switch, a setting or anything else asked wakes it at once. `SPRIGCAST_NO_REST=1` turns it off. Not
  tried on a PC yet.
- Sound goes from the C++ engine's mixer straight into its encoders for recordings, streams and clips, with no
  step through Python, so a busy window can't delay or drop sound in them. `SPRIGCAST_NO_NATIVE_SOUND=1` turns
  it off. Not tried on a PC yet.
- Instant replay and clips are kept and saved by the C++ engine: the last seconds wait inside the engine and a
  clip is written there, so saving one never slows the window or the stream. With streams, recordings and clips
  all handled by the engine, no encoded video passes through Python any more while live.
  `SPRIGCAST_NO_NATIVE_CLIPS=1` turns it off. Not tried on a PC yet.
- Recordings are written by the C++ engine: the file is packed and written on a thread of the engine's own, so
  the window being busy can't hold it up, and a slow disk can't hold up anything else. Pause, split into parts,
  chapter marks and "Same as stream" recordings work as before. `SPRIGCAST_NO_NATIVE_FILE=1` turns it off. Not
  tried on a PC yet.
- Streams are sent by the C++ engine: each place's connection is made, packed and sent on a thread of the
  engine's own, so a busy moment in the window can no longer hold up what goes out to Twitch, YouTube, Kick and
  the others. Reconnecting, stream delay, skipping when the upload can't keep up, auto bitrate and the numbers
  in Stats work as before. Twitch Enhanced Broadcasting's own connection is still sent the old way for now.
  `SPRIGCAST_NO_NATIVE_LINK=1` turns it off. Not tried on a PC yet.
- Nothing personal in the logs: every line of the day log, each stream report, crash.log and the console now
  goes through one scrubber that hides stream keys, sign-in tokens, the API password and device keys (the values
  this run has read and anything shaped like one), everything after the server in a stream or web address, the
  Windows user and PC name, e-mail addresses, public IP addresses, device serial numbers and chat channel names.
  Twitch Enhanced Broadcasting's stream sign-in got past the old check (it holds a "?" of its own) and was written
  in full to the log and the stream report when a stream dropped (2026-11-20). Logs already on the PC are cleaned
  at the next start. Not tried on a PC yet.
- The start-up check's crash dump on GitHub also holds what the crash pointed at, which is how this one was found.
- The start-up check on GitHub says where a crashed start was (module, nearest name, registers and stack) without
  anyone downloading the dump.
- The engine no longer draws a whole-canvas picture for a sprig that only wraps one page or picture of its own
  size, or one laid untouched over the whole canvas: it draws what the sprig holds, in the sprig's place. A bloom
  from OBS has about 27 of these per canvas, which kept the graphics card at 71% doing nothing.
- Build's sprig list and "used in" counts walk the garden once, not once per sprig (0.8 to 1.1 s freezes with that
  garden).
- The engine draws a canvas only when something takes its picture: a canvas with no preview, recording or stream
  on it isn't drawn at all, and one only a preview shows is drawn 30 times a second (15 with Preview while live:
  Light), not 60. Recordings and streams still get every frame.
- Build shows the engine's picture of the bloom being edited and of the sprig that is open. SprigCast's older
  drawing code used to make them, which meant every sprig in use was drawn a second time and every page was copied
  through memory while Build was open.
- In Build, a canvas showing the bloom being edited no longer also copies back its on-air picture that nobody sees.
- A stinger waiting for its clip to open stays with the engine, which shows the old bloom until the clip is there.
  The wait used to hand the canvas and its stream frames to the older drawing code and back at every switch (frames
  of 55 to 114 ms and a jump of the picture with the imported garden).
- Pages brought over from OBS sleep while not on screen, like any SprigCast page. OBS keeps every page running
  unless told otherwise, and that was carried over. One note after the import says so.
- A web page whose video can't play now says so in the source's status ("Video can't play: page uses H.264 (MP4)")
  and once in the log, with the file. SprigCast's page engine has no H.264 or AAC yet, so a clip player that plays
  MP4s (StreamBridge's Random Clip Player, alert boxes with video) showed nothing and said nothing. Also caught in
  iframes and in streaming players (MSE). Playing those videos needs a page engine built with the codecs: next.

### Fixed

- Switching gardens and paths from apps and hotkeys works while the "Help improve SprigCast?" card is up, and
  a garden switch is faster (the garden is written once instead of four times). The card now waits until
  SprigCast has settled after a stream. Not tried on a PC yet.
- The log's "pages:" line no longer repeats "script memory 150 MB for 1 page" for pages that share one page
  process.
- The Stream doctor no longer writes an error to the log when its window is closed while it still listens.
- Switching clips off no longer writes an "sc_mixer_tap_pause: no such tap" warning to the log.
- The window no longer stops answering for 2 to 3 seconds when the settings copy is made (30 seconds after
  start and after every Settings Save): the copying program is now started from a side thread. Seen in a PC log
  on three starts. Not tried on a PC yet.
- Fixed a rare crash about 15 seconds after start ("access violation", seen about one start in 40 in the start-up
  check on GitHub, never caught on a PC). When SprigCast noted where its window was busy, it could end up freeing
  that moment's objects on the wrong thread; a 2-second timer of one of them (the card shadow's) then ticked on
  nothing. The notes are now taken without holding on to anything, and the shadow keeps no timer. This could also
  have hit any pop-up opened while the window was busy.
- A Color is drawn by the new engine at its full size again. Its picture is a few pixels stretched over its size, and
  the engine was never told the size, so it drew a dot: a Color inside a sprig showed only the checkerboard in Build
  and nothing in Live. Not tried on a PC yet.
- Live no longer shows the "Empty bloom" card of a bloom picked in Build over the on-air picture.
- A web page read from memory (Build with a sprig open, the old engine, a projector) no longer jumps sideways on
  every other picture. SprigCast and its page helper disagreed by 2016 bytes about where the second of a page's two
  pictures starts, so it came out 504 pixels to the side and wrapped around (a 1920x1080 page).
- Build's list: a click on a row at the moment the list is made again no longer raises an error.
- A web page that was opened, closed and opened again in quick succession (switching blooms back and forth) could
  stay empty for good, with "the engine stopped taking its pictures, a new texture" in the log once a second. The
  page helper let go of the page's picture memory when the close was asked for, not when the page closed, so a
  leftover could be used by the next opening without SprigCast being told where it was.

### Removed

- Twitch Enhanced Broadcasting no longer sends the vertical canvas: Twitch closed that connection within a
  second every time on the PC test. The "Additional canvas" setting is hidden and a saved choice is kept for
  when it works. `SPRIGCAST_TWITCH_VERTICAL=1` brings it back to try.

## Beta 0.2.0 (2026-11-19)

The first named release since the build guide. SprigCast now looks and works like its own app instead of an OBS copy:
a Live screen for running the show, a Build screen for making blooms, chat, a control API, and a lot of speed work.

### Tested on Windows

- One-hour Twitch stream: no dropped frames, memory flat, CPU 3 to 5 %, about 2 ms to draw a frame.
- Chat from Twitch, YouTube and Kick together.
- The Windows installer.

### Taken out

Not steady enough to ship yet; each is listed in docs/REVISIT.md with what it needs to come back.

- TikTok chat (#431). Kick chat (since rebuilt on the official API, see Chat), VST3 sound filters and the Background remover store plugin (#430). The Live captions
  store plugin, and with it the onnxruntime library (about 25 MB of the download, 70 MB installed). Elgato Wave Link
  sync (Wave Link's channels still work as sound devices). The Auto clip store plugin, which wasn't reliable enough
  (a looping video's sound kept suggesting clips). A Background remover, Live captions or Auto clip someone had added
  is deleted at start. Once, at start, SprigCast deletes what those
  features left on the PC: downloaded models, their settings (including a captions Google key), their filters in gardens,
  and Auto clip's unkept suggested clips. Clips and the replay buffer are unchanged.

### Live screen

- Live gets its own screen: a big stage, then Blooms, Sound and Transitions as cards along the bottom (#119, #160, #196).
- Chat sits on the right beside the stage, with one Go live card under it for Record, Clips and Destinations (#174, #177).
- Destinations have on/off switches and short names; editing one no longer adds a new one (#124, #125, #126).
- Bloom buttons show their hotkey and a small picture (#183).
- A "You're live!" card with the sloth when a stream starts (#163, #187-#195).
- Right-click menus on the stage, bloom buttons and destination cards (#99), and Full screen on another monitor (#131).
- New Live layout: Go live, Record, one clock and a Garden check pill (CPU, memory, dropped frames; click for every
  number and the last streams' health) in the header; Both / Horizontal / Vertical, Clip, Screenshot and Virtual Cam
  under the canvases; Blooms as a list per canvas; Destinations with platform tiles under Chat; a shorter
  Transitions card (type, Duration, Between blooms "N active", the rest behind its gear).
- Live fits small windows (down to 1280 × 720): the header drops extra words before any button, long names end in "…"
  with the full name on hover, Transitions and Sound wrap instead of cutting off, recording warnings move into the
  Garden check, and the pills under the canvases have round ends.
- No Studio mode: clicking a bloom puts it on air. Bloom right-click: Comes in with, Save screenshot, Pop out, Rename, Set a key. Canvas right-click: Pop out, Safe zones (tall canvases), Canvas settings. OBS clients see Studio mode as off.
- A round screenshot button in the top bar, beside search and settings. Virtual Cam and its gear share one small card. Record, Clips and Virtual Cam keep their names and show on or off by colour.

### Build screen

- Build gets its own screen: a library of blooms and sprigs on the left, what's inside on the right, and a folding inspector (#120, #173, #186).
- Edit a bloom without putting it on air, drag to reorder, nest sprigs inside sprigs (#121).
- Side handles, Alt to crop, zoom and pan, free shape (#122, #123).
- Horizontal and Vertical tabs, one shared Sound list, undo and redo, a smart + Add button (#186).
- Starter kit: pick what you want and SprigCast builds the first blooms for you (#186, #188, #191, #194).
- Bloom pictures, drag a sprig in, source icons, and "used in" links (#175).
- Fill the canvas (Ctrl+Alt+F) crops a camera evenly so no empty strips show; smoother webcam dragging (#220, #221).
- Starter kit always offers Vertical versions, and Just Chatting's camera fills the canvas (#220, #221).

### Settings

- A new look: a pill menu, titled pages and soft cards (#165, #170, #171).
- Output page: every encoder your PC has (NVENC, AMD, Intel Quick Sync, H.264, HEVC and AV1, x264), replay and clip settings (#184).
- Video page: base size and output size are separate, with a choice of downscale filter (#184).
- Stream page with padded cards for each place you go live (#126, #127).
- Menu bar: File, Edit, View, Panels, Tools, Help (#137). Docks are replaced by Panels (#140, #156).
- Audio page in tabs: Devices, Tracks, Sounds and Bitrate, with one switch for global devices (#203, #209, #212).
- Hotkeys page: grouped cards, search, and keys for sounds, clips and Build/Live (#204).
- Advanced page: process priority, recording file names, MP4 copies, colour, and a stream delay (#202, #206).
  While the delay runs, the Go live card says "Going out in N s" instead of Connecting (#215).
  Stopping a delayed stream sends its last seconds instead of dropping them (#216).
- Number fields have room inside so numbers don't touch the edge (#224).
- Names with & (like "SFX & alerts") show as typed in tick boxes and menus (#231).
- Settings reorganised into six pages: General, Stream (Places, Quality), Recording (Recording, Clips), Audio,
  Video (Canvases, Virtual camera) and Connections. Hotkeys and the plugin store have their own windows (Tools menu),
  snapping moved to Build's right-click menu, and the read-only Colour box is gone.
- Each encoder leads with one Quality choice (Lightest to Best). The rest (rate control, presets, B-frames, audio
  bitrate, output scaling, ports...) show with **Expert settings** at the bottom of Settings, a tick that's remembered.
- General → This PC: the tier Optimize picked (Light, Balanced or Best) with Optimize again, process priority, what
  sources off screen do, and Preview while live (Smooth, Light at 15 fps, or Off).
- A search box finds any setting, and canvas changes that wait for a restart get a Restart now button.
- File → Export settings / Import settings: one file with your choices, never your keys, sign-ins or passwords.
- Hotkeys Windows or every app already uses (Alt+Tab, Ctrl+C, Windows-key combos) are refused with the reason.
- Recording "Same as stream" is on for new setups: one encoder while live instead of two.
- The first time the encoder can't keep up, a note offers Make it lighter right away.
- The mouse wheel no longer changes a drop-down you didn't click (it set a place's Resolution to 480p).
- Settings no longer waits for the sound-device scan to list the virtual camera's speakers (a 300 ms freeze).
- Browser sources and web docks share at most two Chromium page processes.
- From the heavy run (2026-11-17), the way OBS does it:
  - Browser sources are drawn in a helper process. Copying a page waited for the graphics card for 0.3 s at a
    time, which froze the window and held up the renderer. The helper ends 90 s after the last page closes, and
    starts again with the same pages if it stops.
  - A picture sent to the graphics card goes into fresh memory, so it never waits for the card to finish the
    last frame (up to 355 ms before).
  - Videos and cameras shown at half their size or less are decoded that small, with a quarter or a sixteenth
    of the pixels to send.
  - A looping GIF or silent clip that fits in 48 MB is decoded once, then plays from memory with its file closed.
  - When the canvas runs late, the stream and recordings repeat the last picture instead of leaving a gap, so
    they keep a steady 60 fps. Gaps over half a second, or with the encoder busy, stay as gaps.
  - A source drawn every 2nd frame to stay on time goes back to every frame only once it's well under budget,
    instead of switching back and forth.
- Settings → General → Features: switch off Clips or the virtual camera. Off, they leave Live and load nothing.

### Sound

- Sound card groups sounds into Voice, Game, Alerts, Music and Other, and folds the quiet ones away (#130, #135, #155, #172).
- Tune page for each sound, with a filters pop-up and five new audio filters (#130, #135, #158).
- "Mic first" ducking: other sounds dip while you talk (#135).
- Named tracks: Stream, Recording, Voice and Clips, chosen per sound (#154).
- Tracks 1 to 5, including a VOD-safe track, and each recording picks its tracks (#203).
- Source record: a second recording without the sources you pick, like alerts (#209).
- Capture sound: right-click a game or window capture → Sound to bring the app's own sound, or any output, as its own row (#225).
- Elgato Wave Link channels and mixes are offered first for desktop sound, named like "Game · Elgato Wave Link" (#223, #225).
- Starter kit By type: every row offers the full output list, and a Show desktop audio switch brings back the old app choices (#230).
- Cheaper app sound: one process snapshot shared by every row (#228).
- Browser sources can play sound (#147).
- Cheaper level meters (#199).

### Streaming, recording and encoding

- SprigCast's own NVENC encoder, with no B-frames by default (#107, #108, #109).
- The graphics card's encoder on AMD and Intel PCs too (#95).
- Streams that want the same picture share one encoder (#116), and recording keeps its own encoder beside a stream (#114).
- Built-in clips: 15, 30, 45 or 60 seconds, horizontal, vertical or both (#152).
- The stream summary shows the bitrate actually sent (#118, #136).
- Logbook: daily logs, a report for each stream, and crash reports in Documents\SprigCast\Logs (#129, #134, #138).
- A recording stops itself, files saved, when the drive has about a minute of room left, instead of filling it.
  Finishing a recording as a plain MP4 waits when there's no room for the second copy (the file plays as it is).
- The Stream doctor adds up every place you go live to and checks the total against your upload (Optimize's test,
  or what your last clean stream carried). Far over asks before going live.
- AMD's encoder keeps a steady bitrate on still scenes in constant bitrate mode, as NVENC already did (like OBS).
- NVIDIA: SprigCast's own NVENC now takes each frame straight from the graphics card (OpenGL shares it with
  Direct3D, as OBS's encoder reads its frames on the card), instead of copying it into memory and back: about
  187 MB a second less per 1080p60 output, and no frames waiting in memory. Anything the driver refuses turns it
  off for the rest of the run and frames go through memory as before; SPRIGCAST_NO_GPU_SHARE=1 turns it off.
  The stream report says which way frames went. First PC run: drawing went from ~5.8 to ~10.4 ms a frame
  (handing over waits on the render thread), so it's now OFF unless SPRIGCAST_GPU_SHARE=1, with a log line
  each minute saying where its time goes.
- Frames read back from the graphics card (previews, other encoders) are copied once instead of twice.
- A Stream timer or Death count hotkey no longer freezes the window: only that source's settings go to the
  renderer, not a whole copy of the garden (544 ms and ~440 skipped stream frames on the PC), and it isn't an undo step.
- Switching back to a bloom of many sources spreads their first pictures over a few frames (24 MB a frame at most)
  and the switch waits for them, so nothing pops in late; a "waking frame" log line names each slow source.
- Bloom switches got lighter again: texts, clock cards, pictures and Now playing are drawn one at a time on a
  pictures lane instead of four at once (they crowded out the render thread); Stream timer and Local time paint
  there too; the new bloom's sprigs are drawn once it shows, not while the old one is held; a Slide show keeps
  its slide while hidden; Now playing keeps listening 2 minutes off screen; Death count sends a tiny clear picture.
- Opening Settings or any pop-up no longer pauses the canvases: the app style is plain Qt (it called Python for
  each of ~3,600 widgets, each waiting its turn while streaming); drop-downs, number boxes and menus get the
  wheel guard, room and rounded corners as they're made. Folders (Logs, Recordings) open without holding the window.
- Settings (a destination, the Sound card's gear) and Hotkeys show their window at once and fill it in just after;
  the Stream, Audio, Recording and Video pages are made in parts a tick apart; a warm-up a little after start (not while live) makes
  the first open about half as long. Instant replay sends a tiny clear picture on wake (was a full frame, 47-68 ms).
- Fixed a crash while live when UI Automation (a screen reader, the PC's menu sweep) asked the window something
  during a menu: Windows handles that error and carries on, but the crash note then read every running
  thread's stack and died reading the render thread's. Crash notes on Windows now hold the crashing thread's stack
  only, and the stall watch's every-thread dump is off unless SPRIGCAST_STALL_DUMPS=1.
- Fixed a crash about a second after a stream or recording started, seen twice on the old engine (and once
  while live on 2026-11-18): the stall watch's every-thread dump (SPRIGCAST_STALL_DUMPS=1, a test switch) read
  the stacks of running threads. The dump is gone for good; the switch does nothing now and the log says so.
- x264 (encoding on the CPU) on a PC with four CPU threads or fewer: the slower presets look at most 10 frames
  ahead, which is where their memory goes (720p medium: 184 MB down to 84 MB). The thread count is x264's own again:
  setting it left one canvas's recording 15 frames short next to the replay buffer.
- Fixed a 1.7 s freeze 30 s after start (and on Save in Settings): the copy of the settings is written by a short
  program of its own, so the window and the show no longer wait for the file.
- Now playing (v6) with the new engine: the card is handed over as a list of pictures (cover card, words,
  sliding words in thin slices for the fade, bars), so no whole card is painted and copied to the graphics card 30
  times a second; only the small time strip is painted when it changes. Lists of pictures are several times cheaper to
  make too.
- New engine: graphics memory grew about 10 MB a minute with bloom switches (PC soak 2026-11-18). A switch that
  waits for a camera gave its outputs back to Python and made them again after, with new textures each time, and
  the recording's encoder on the graphics card keeps every texture it was handed. The engine now keeps drawing the
  bloom being held, so recordings, streams and the replay buffer keep their outputs through a switch.
  Transitions drawn by Python keep them too: the recording takes Python's frames for the
  transition, then goes back to the engine's same textures.
- New engine: closing a captured window just as its capture started could leave the engine's frame stuck for good
  (a call into Windows' capture service that never came back), and nothing was drawn after that (PC test
  2026-11-18). Captures now start and close on a thread of their own, so a stuck call holds up only other
  captures, and a capture Windows hasn't started in 5 s is captured the old way. If a frame is ever stuck anyway,
  Python draws everything again after 3 s instead of freezing, and its calls into the engine wait half a second at
  most. A capture waking up no longer fills the log with "no room for the picture".
- New engine: a bloom switch on one canvas no longer makes the other canvas's frames late (PC soak 2026-11-19:
  about 24 late frames a minute, in bursts on each vertical-only switch). While a switch waited for a picture,
  Python drew every sprig and copied every source of every canvas again; now only the sources it waits for are
  copied. Sources waking are spread over ticks (about 4 ms of waking a tick), and the window measures its
  previews four times a second, not on every poll.
- New engine capture: a display, window or game capture whose bloom leaves the screen is parked, not closed: it
  takes one picture a second and goes on at once when the bloom comes back, for as long as SprigCast is open
  (no time limit: a capture started again after a long break would lose the memory again). Every capture
  Windows starts left about one picture of graphics memory behind for good (PC 2026-11-19: +8.4 MB per wake at
  1080p, the same on the old engine with windows-capture, so not something closing it better could fix; 5.5 MB a
  minute over the 80-minute soak). Coming back is also instant now, with no wait for Windows to start. Not
  confirmed on the PC yet.
- New engine capture: graphics memory grew about 16 MB each time a display capture woke (PC soak 2026-11-19,
  5.5 MB a minute over 80 minutes; 16 MB is one capture's pool of 2 pictures). A capture going to sleep now hands
  every picture Windows drew back before it closes its pool, and the log says each capture's start and close with
  how many are still open, so a capture left open shows at once. Not confirmed on the PC yet.
- New engine: switching to a bloom with a display, window or game capture no longer reads the capture back from
  the card and copies it to Python's compositor while the switch waits for its first picture (PC soak 2026-11-19:
  display capture 22 to 130 ms on the switch frame, a 191 ms frame). The engine says when it has shown a picture.
- New engine: on a PC with no graphics driver (only Windows' software renderer, the Microsoft Basic Render
  Driver) the old engine draws, as the new one fell 5-47 s behind per frame there; `SPRIGCAST_ENGINE=native` still
  asks for it. Copies back from the card (previews, outputs) wait for an event query, never in Map, and a stuck
  frame's log line names the step it was on. (#625)
- Your own plugins' sources (a .py you wrote in the plugins folder) are drawn in a helper process: a plugin that
  raises, hangs or crashes can't freeze or close SprigCast any more. Its pictures go to the engine through shared
  memory, like a browser page's; a crashed helper starts again by itself with the same sources. Hotkeys, menus
  and Settings of the plugin work as before. Store plugins stay in SprigCast. SPRIGCAST_PLUGINS_IN_PROCESS=1 runs
  them all in SprigCast as before.
- New engine: its shaders are compiled when SprigCast is built and ship inside the engine, so nothing is compiled
  while it runs. Compiling one still held a frame 3.4 s on the CI start-up check, even ahead of time on a
  thread of its own (the frame needing it waited).
- New engine: shaders are compiled on a thread of their own as the engine starts, instead of on the frame
  thread the first time each is needed. On the software renderer one held a frame 2.3 s (CI start-up check),
  and slow PCs are not much quicker. A shader that is slow to compile says so in the log.
- New engine capture: a call into Windows that hangs no longer holds up every later capture. After 3 s the
  captures go on on a new thread, so one slow start only moves that one source to the old capture, and it tries
  the engine again a minute later. A window or game that closes and opens again is found within a quarter of a
  second instead of waiting 2 s (PC test 2026-11-19).
- Cameras read by the engine now say in the log when one is unplugged and when it comes back (PC test
  2026-11-19). The memory map behind the 10-minute memory line loads in the warm-up, not on the window's
  thread (its first load held the window 268 ms).
- New engine on by default: SprigCast now starts with the C++ engine on Windows. The old Python engine still
  starts when the engine's file is missing or doesn't match, in safe mode (offered after SprigCast didn't close
  properly), or with SPRIGCAST_ENGINE=python; a faulted or stuck engine still hands drawing back to Python by itself.
- New engine: stinger transitions are drawn by the engine. The clip's player hands its pictures straight to the
  engine, which draws them over the change and swaps blooms at the cut point (track matte clips too), so a
  stinger no longer hands the canvas and its recordings back to Python. SPRIGCAST_NO_NATIVE_STINGER=1 draws them
  in Python as before.
- New engine: Move transitions are drawn by the engine. Python lays both blooms out once when the Move starts,
  and the engine works out every frame itself on its own clock (the same arithmetic, checked against Python on
  thousands of frames), so a Move no longer hands the canvas and its recordings back to Python, and a busy
  Python can't make it stutter. SPRIGCAST_NO_NATIVE_MOVE=1 draws them in Python as before.
- New engine: cameras are read by the engine's own player on a thread of its own: decoding, shrinking and
  mirroring happen there and the picture goes straight to the engine, never through Python. An unplugged camera
  comes back by itself as before; SPRIGCAST_NO_NATIVE_CAMERA=1 reads cameras the old way.
- A late frame of about 100 ms every few minutes with Move transitions (PC soak 2026-11-18): Python's minute
  cleanup freed 55-68 thousand objects each time, 65-72 ms holding everything else. It now runs every 10 seconds,
  each a sixth as long and inside a frame's idle time. SPRIGCAST_GC_TYPES=1 logs what each slow one freed.
- New engine: display, window and game capture happen inside the engine. Windows hands each picture over on
  the engine's own graphics device and it's copied there, so no screen picture is copied into memory, through
  Python, and back (about 500 MB a second for a 1080p60 game). If the engine can't capture on a PC, the old
  capture takes over by itself; SPRIGCAST_NO_NATIVE_CAPTURE_VIDEO=1 always uses the old one.
- Now playing (v7): Cover glow's sound dots didn't move (PC test 2026-11-18). Its wide row had dots half the row
  tall, and a bar stayed a dot until the music passed that height. Bars are now at most 0.3 of the row wide and
  grow up from their dot with the level, so every style moves with quiet music too.
- Death count (v8) and Snap (v7): a death while a Snap polaroid was up waited, frozen with the rest of the screen,
  until the polaroid left, then jumped to its last number with no rise (PC test 2026-11-18). Snap's freeze now
  leaves Death count moving, so each death rises and flips in turn.
- PNGtuber: an app setting Mic (listen_to) to a sound's id or name without "sound:" was kept but quietly heard as
  Auto. It's now matched to that sound, and anything unknown is refused, saying which sounds there are.
- PNGtuber (v4) with the new engine: each of its pictures goes to the graphics card once, then a bounce or a held
  mouth only says where it goes; a mouth or blink fade sends just the part that changes.
- A crash in native code can no longer hang SprigCast: SprigCast.exe writes the crash dump itself, in plain C on a
  thread made at start, and ends the run if it isn't written within 15 s (a Python callback writing it from the
  crashing thread left the window Not Responding for 25 minutes). A fault Windows survives (one in a window's
  paint) is dumped once and the run goes on. The crash report names the last fault, not COM's own handled
  "0x8001010d" notes before it, and the Slide show's Qt fallback keeps its picture alive while Qt reads it.
- Crash dumps name each thread (Windows): every thread SprigCast starts tells Windows its name, and adds "(ending)"
  once its work is done. The 12:21 crash on 2026-11-18 was in a thread Python was tearing down, and the dump
  couldn't say which one.
- `SPRIGCAST_CRASH_TEST=<seconds>[,main]` crashes SprigCast on purpose, to test the crash guard on a PC.
- The safe-mode question after a crash no longer adds a "0x8001010d" note to crash.log while it waits.
- The small ask-a-name and pick-one cards (Gardens > New, Rename, Remove) draw their shadow from a picture made
  once, as the other pop-ups do, instead of blurring it again on every repaint (61 ms on the PC); the Garden
  check's page is made inside its pop-up from the start (62 ms putting it in afterwards), and Settings' Audio
  page inside its page (51 ms). Message cards (Keyboard shortcuts, 111 ms) get the same shadow.
- Garden check's tiles, rows, chips and buttons are made as parts of the pop-up from the start. Made on their own and put in after, each got the pop-up's look handed to it on the spot (53-67 ms of standing still on every open while live; locally the page takes less than half the time to make).
- Garden check fills its tiles, its rows and its chips a tick apart as it opens (all in one go was 94 ms of the window standing still on the old engine while live).
- The shadow pop-ups share is made just after start, not by the first pop-up as it opens (69 ms and a late frame on the first Garden check while live).
- The 10-second and once-a-minute housekeeping waits at most 20 ms for the frame in progress, not 50: the wait is
  on the window's thread, and a missed frame end held the window 71 ms on the PC as Settings opened.
- Painting a pop-up's shadow is one call into Qt again (its nine pieces are put together once per size, with no
  blurring): painted piece by piece it was a dozen calls per paint, each waiting for Python's lock while live
  (Garden check 52-61 ms on the PC). The Sounds table makes all its rows a tick apart (Sound gear, 61 ms), and
  Stream details makes its form inside its card (61 ms).
- A pop-up card's shadow is one small picture whose edges stretch to any size, instead of a blurred picture per card
  size (a card that fits its contents changed size as it filled: Garden check and Stream details, about 55 ms
  each on the PC). Settings' Audio tabs make their cards a tick apart (Sound gear's first open, 63-184 ms), and
  the minute's thread count is taken off the window's thread (about 50 ms with the old engine).
- Pop-ups open lighter (sweep 13): the Live screen's place rows, the number fields and the previews no longer run
  Python for every event they get (the window losing focus to a pop-up reached each of them), and the Garden
  check shows its rows in one layout pass.
- The Garden check, Last stream and the command palette hand Python's lock back quickly while they open, as the
  other pop-ups do (57-76 ms), and the Plugin store makes its cards two a tick, handing it back quickly too
  (147 ms over its fill).
- A media source copies each new picture before taking the lock the canvas reads it under, and one long frame
  (a stall elsewhere) no longer has a source drawn every 4th frame for most of a second afterwards (237 ms on the
  PC). SPRIGCAST_STALL_DUMP_MS (from 200 ms) prints every thread's stack for shorter stalls when chasing one.
- Chat's ⋯ menu is kept and made ready ahead instead of made in the click (151 ms). Drop-downs and number boxes
  keep the wheel rule in their own wheel handling instead of an event filter each, and the Live lists fit their
  height from their layout instead of a filter, so opening a pop-up no longer sends every one of them through
  Python (51-63 ms). Panels → Web panels checks Qt WebEngine is there without importing it (51 ms).
- Death count (v7) makes its stone, numbers and mound ahead, off the render thread, and starts a trip's clock with
  its first picture: the first death's stone came 3.5 s late on the PC, rise and flip unseen. Quick deaths each
  flip in turn (0, 1, 2 instead of 0 then 2); a flood waits for at most three flips.
- A browser page in a bloom Snap freezes no longer remakes its texture every 3 s: with the new engine, a frozen
  page's pictures are still taken (the page never waits) but its frozen picture stays on screen.
- Pop-up cards (Garden check, Last stream, Get started, Starter kit and the rest) draw their soft shadow once per
  size instead of blurring the whole card on every repaint, and the Stream doctor lost its two blurred shadows
  (96 ms). The encoder overload check runs on a worker instead of the window's thread every meter tick (62 ms),
  Last stream fills its tiles a tick after it shows (81-90 ms), and the main window no longer watches every event
  of the stage splitter and an empty tiles area (69 ms).
- Last streams no longer opens its drop-down as a window of its own for a moment (90-133 ms). The Garden check
  fills its rows a tick after it opens (75-101 ms), a Settings page is put in its place a tick after it's made and
  General's lower cards come a tick later still (62-131 ms), the + Add menu is made ready ahead (67 ms), and labels
  that already fit skip measuring when a window resizes (Hotkeys, 52 ms).
- Settings → General remembers the process priority instead of reading it again each time (93 ms), the Last streams
  drop-down shares its page's style (95 ms), and a plugin hotkey no longer imports anything when pressed.
- Bloom tiles draw themselves once per look and then only copy that picture: a pop-up opening, or the screen
  waking, repainted every tile (496 ms during a monitor wake). While a pop-up is being made the preview waits
  for the next frame and the Live places list for the next second. The Sound gear's rows come half a row a tick,
  the Plugin store's cards a few a tick, and one-line labels fit their text only when it or their width changes.
- The Plugin store reads its list and what's installed on a worker before making its cards (113-167 ms). Last streams
  shares one style sheet and, opened on its own, doesn't fill the Garden check's "now" view too (150-253 ms).
  One-line labels no longer run Python on every style or font change, the Garden check's chips are lighter, and
  the sound meters skip a few beats while a pop-up is being made.
- Pop-ups over Build mode no longer repaint the Library and Inside lists (101-156 ms each time). The Sound gear's
  drop-downs and number boxes are set up with almost no work as they're made, the rest a moment later (243 ms),
  and its sound rows come one a tick. Settings → General no longer reads the registry for "Start SprigCast when
  Windows starts", the Garden check's one-line labels measure themselves once, and the Stream page's last few
  style sheets joined its page style.
- The first half-minute after start has fewer hitches: the Stream settings page shares one style sheet instead
  of 30-odd (245 ms of its warm-up), its Quality tab is made and put in place a tick apart, handing unused memory
  back to Windows runs off the window's thread (60-66 ms), and start-up's objects are set aside without a full
  look through all of them (44-63 ms).
- Opening or closing a pop-up no longer repaints the whole window behind it: its colours stay the same when it
  loses the focus (Windows' own palette changed them, and every bloom tile and panel painted again: 76-214 ms of
  opening Settings, the Plugin store, Web panels or Paths > New while live). The Plugin store's rows share one style
  sheet instead of six each (333 ms), Hotkeys' action names are one line each (a wrapped name was measured again on
  every step of rows) and number boxes draw their chevrons once.
- Pop-ups no longer pause while an app is connected to the Control API: it works out which blooms belong
  together in one pass instead of once per bloom (409 ms on the PC while live). The Sound gear's rows set up
  their drop-downs and track ticks without asking Qt back for each one (300 ms). Garden check and Last streams
  change their rows in place while live instead of making them again every second (110-160 ms). A PNGtuber's
  picture keeps its spot on the graphics card while it sleeps, so its bloom comes back without a 187 ms hitch.
- Bloom tiles measure their name and key once, not on every paint: a pop-up opening over the window repaints them all
  (309 ms under the Settings gear while live). Hotkeys are made four rows at a time (a card was 60-80 ms), and the
  Garden check's rows and chips share one style sheet (140 ms).
- Control API screenshots (Streamer.bot, Stream Deck) and a bloom tile's Save screenshot wait for the frame and make
  the PNG on a worker; the window keeps drawing and answering meanwhile.
- More from the second live sweep: the Audio page's sound rows are made a few per tick (263 ms); the control pictures
  are written once per run, not checked on disk at every open (137 ms on Last streams); one-line labels work out
  their size once per text (Garden check); the Plugin store shows first and fills after (94 ms); Missing files (and
  the check after a garden switch) look for the files on a worker (110 ms); the Settings warm-up after start is
  made in parts too (111 ms).
- Pop-ups from the PC's sweep while live open without holding the window: the modules they load are loaded by the
  warm-up (the Audio page was 256 ms, the plugin store 138 ms); device-name patterns are made at start (186 ms);
  Hotkeys uses one style sheet and makes its cards a tick apart (427 ms); the Transitions pop-up makes each tab when
  it's first shown (190 ms) and the Garden check makes Last streams only when shown (148 ms); sloth pictures are read
  once at 640 px on a worker and shrunk once for every pop-up (About); the Sound card asks Qt about its rows only
  when they change.
- The card after a crash (and Help → Report a problem) no longer holds the window: it opened with .exec() and froze
  it 404 and 660 ms. The report is built and sent on a thread of its own, and "See what's sent" builds it on a worker.
- Help → Export report makes the report on a worker and saves it straight to the desktop, shown in its folder
  (the save box and the build on the window's thread froze it 310 ms). For the pop-up sweep, SPRIGCAST_UI_STALL_MS=50
  logs every window stall from 50 ms with where the window's thread was (the usual watch starts at 250 ms).
- Spare sprig targets and textures past their minute (and an ended recording's copies) are freed a little each
  frame, not all at once: that held the graphics card 300+ ms about a minute after a Stop or a bloom switch.
- The PNGtuber folder is read again on a worker (the window answers from the last read), with one disk read per
  folder; Freeze hotkeys on big sprigs no longer hold the window (each sprig walked once, one commit).
- Texts, Local time and the stream timer keep their picture while their bloom is off screen, and draw again only
  if what they show changed: each was drawn again on every bloom switch (10-14 ms each on the PC).
- Switching back to a bloom full of sources: their textures wait a minute after the bloom leaves the screen and
  are reused when it comes back, instead of being made again in the switch frame (140-225 ms on the PC).
- Switching to a heavy bloom no longer costs a 100-220 ms frame: sprig targets that were let go are kept a minute
  and reused, pictures shown again are decoded on a worker (the switch waits for them, as for a camera), and a
  sprig's Live look is a light copy instead of a deep one.
- Heavy scenes draw faster: the sprigs pass works out each sprig's Live look once per change instead of copying
  every sprig every frame (7.7 to 0.7 ms a frame with 17 sprigs on two canvases in a test). SprigCast Camera
  showing the bloom on air shares that canvas's picture instead of drawing the whole bloom again. A text that
  changes (a clock, Now playing) is drawn again on a worker, not on the render thread.
- Fewer late frames while live: the once-a-minute tidy, thread count and memory line now wait for a frame to end
  and run 20 s apart (together they made a 17-20 ms late frame on the same second of the minute). A full-size
  preview keeps its read-back buffers for 3 minutes, so closing Settings no longer costs a 27 ms frame. A late
  frame's log line now names what the window was doing when a step waited for Python's lock.
- Fixed: after the Settings freeze fix, any restyled label on the Live screen kept Python's quick lock hand-over
  on for good, which doubled SprigCast's CPU and dropped the heavy run to 14-41 fps. Only a window or pop-up
  being shown starts it now, for 3 seconds at most.
- Twitch sign-in no longer signs you out when going live and sending a chat message refresh it at the same moment.

### Get started

- A two-step Get started card on a new install (and any time from Tools → Get started): what you make, go live or record,
  which shape, where you go live (Twitch, YouTube, Kick, TikTok, X), then your camera, capture card and mic (PC sound is split by type for everyone).
  It names a garden after the show and a path after where it goes, adds a place per pick, and makes the blooms that fit.
  A capture card fills the Gaming bloom and brings its own sound.
- X is a streaming service choice.
- Sign in to YouTube or Kick (in Get started, or Sign in beside the stream key) and SprigCast fills in the key, and
  Kick's server, for you. YouTube makes a reusable key if there's none. The client secrets stay out of the app:
  a small sign-in helper at signin.slothbloom.com finishes each sign-in (integrations/signin-helper).

### Optimize wizard

- First-run wizard that checks your PC and upload and suggests settings (#110, #112, #113, #141).
- Upload check with a hidden Twitch bandwidth test (#115), and it remembers the heaviest stream that ran clean (#189).
- Light settings for a slower PC, offered once (#96, #101).

### Lighter on your PC

- Frames come off the graphics card without the CPU waiting, which halved the time to draw a frame (#167).
- Less memory: a smaller GPU-usage reader (#91), tiny textures for solid colors (#93), no full-size previews at start (#94),
  a lighter font engine (#100), and no hidden browser for empty browser sources (#193, #197).
- `sprigcast-memcheck` shows where memory and CPU go, and runs an hour-long soak test (#90, #92, #97, #98, #102, #111).
- Death count and Snap draw their art once and reuse it, skip frames while they stand still, and hand frames to the GPU
  without a copy (about 4x less work while they move, none while held). In the 60-minute soak they made the canvas miss
  frames and starved the recording's encoder, so recordings and clips dropped to about 50 fps. Slide show decodes the
  next picture in the background. Store plugins you added update themselves when SprigCast does.
- Death count engraves its stone once per number instead of redrawing the text every frame, and painted plugin frames
  go to the GPU premultiplied, as QPainter leaves them, with no conversion (about half the work per moving frame).
  A full-screen popout draws its frame straight, without scaling or a copy, when it already matches the screen.
- Slide show leaves out SprigCast's own screenshots and Snap polaroids. Pointed at the Screenshots folder in the soak,
  it played pictures of the canvas back onto the canvas, which looked like trails of old frames.
- The clips buffer no longer keeps sound forever while no picture keyframe comes (a stalled video encoder): it holds
  the clip length plus 10 s. When a recording or the stream stops, the log now says what Task Manager shows, what is
  committed, how many Python objects there are (and which kinds) and how many threads, so long shows can be compared.
- Once nothing is recorded, streamed or kept for clips, SprigCast lets go of cached plugin art and hands the pages it
  no longer touches back to Windows (after a 2-hour soak it sat at ~415 MB at rest, against ~200 MB fresh). One late
  frame in a second no longer flips the status word to Busy.
- Shorter Python cleanups: a small tidy every 5 minutes freezes what survives, so the full collection that took ~70 ms
  every 10 minutes in the 2-hour soak (and made a late frame, often on a bloom change) walks only what is new. When the
  show ends, everything is looked at once so nothing from it is kept. Start-up's one-time pages go back to Windows
  20 s after SprigCast opens.
- After a show: the at-rest clean-up runs once when several outputs stop together (it ran three times), and the full
  look through Python's objects (191 ms, 22 late preview frames after the soak) waits until SprigCast is minimized.
  Two walks that ran every frame no longer leave reference cycles behind, so Python's cleanups have less to find.
- Death count's number flip moves pictures of the numbers instead of cutting text every frame (15-24 ms a frame on a
  busy PC in the soak).
- Turning the virtual camera on sets it up the first time (one Windows prompt, no trip to Repair), checks Windows'
  camera privacy first and, when it blocks desktop apps, says so and offers to open the right Settings page.
- A sprig nothing has shown for a few seconds lets go of its full-canvas texture (they stayed until SprigCast closed),
  and removing a plugin stops its sources straight away instead of at the next restart. Stopping a recording or
  stream logs the app's memory, so long sessions can be compared.
- The first frame is drawn before the frame clock starts, so start-up no longer has a one-second hitch.
- App sound's once-a-second app check no longer leaves objects behind. Over a night they piled up into millions, so
  Python's clean-up pauses grew from 36 ms to 289 ms (16 missed frames each) and memory crept up.
- Display, window and game capture run in their own helper, SprigCastCapture.exe, so the memory Windows keeps
  for each capture can be given back (#645, #647, #657). Tested.
- x264 uses a short look-ahead on PCs with four CPU threads or fewer (#685, #690).

### Sources and effects

- A Style tab for plugins: colours, font, text size, corners (round, leaf or square), parts to show or hide, and a
  Custom look box that takes CSS-like lines (`text: pink`, `corners: leaf`, `border: 2 white`, `hide: dot`). It only
  changes the look, is never run, and a line it doesn't understand is named under the box and left at the plugin's
  own look. Local time, Countdown, Stream timer, Now playing and the Chat box have it (the clock cards keep their
  leaf cut by default and can hide the badge or the vine); plugin makers get it from `sprigcast.core.style`.
- Transitions: slide, swipe, wipe, leaf, bloom and stinger clips (#145), a transition for particular bloom switches (#151),
  and a Transitions card with a pop-up for the details (#149, #162, #164, #166).
- Move transition: what both blooms show (matched by source, then by name, even inside sprigs) glides to its new
  spot, size, turn and crop; the rest fades, scales or slides. Five easings, both canvases, and usable in Between
  blooms rules. It draws straight onto the canvas, so it costs less than a fade. OBS Move transitions import as it.
- Browser source on Chromium 140 (#139), and right-click Interact to click around in the page (#153).
- Color looks (LUTs) and shapes for any source (#168).
- Media source: video and sound files, with play and pause from menus, hotkeys and the API (#198).
- SprigCast Camera: a Windows 11 virtual camera, set up in Output → Virtual camera (#208).
- Virtual camera Shows list: match the app, a whole canvas, one bloom or one source; fixed the camera not starting in TikTok LIVE Studio (#224).
- When an older camera fails to start, SprigCast points you to Update (#227).
- Media files no longer loop with Loop off, and .webm files end cleanly (#220, #222).
- Slide show fills the canvas when added; + → Plugins entries work on the first click; Death count and Snap no longer
  show "problem" in Leaves after they run.
- Virtual camera opened at two sizes at once (TikTok LIVE Studio, or two apps) keeps feeding the first size instead of
  flipping every few seconds.
- Snap shows the whole screenshot in the polaroid (the card takes the screenshot's shape instead of cutting its edges
  off) and the polaroid stays inside the canvas the whole time. The saved file is the
  plain screenshot and a screenshot taken while a polaroid is up leaves it out. "Save a polaroid copy" also saves the
  framed polaroid; it's off by default, also for Snaps that had it on before.
- Live captions store plugin: what you say, as captions in a band along the bottom of the bloom. Runs on your PC with a
  small Whisper model (free and offline; it downloads the first time captions go on air, 75 to 480 MB), or with your
  own Google Speech-to-Text key for slower PCs (kept encrypted, never in the garden file). Pick the mic, language,
  Light / Balanced / Sharper, 1 to 3 lines and colours. It listens only while it's on air and lets the model go a
  minute after.
  How captions look on stream: Card, Outline, Shadow or Plain; any font on the PC; Small / Medium / Large; Bold;
  All caps; left, centre or right; text, card and outline colours.
  Captions run on the graphics card (NVIDIA, AMD or Intel Arc, through DirectML: nothing extra to download)
  and fall back to the processor; Run on picks. Whisper now runs through ONNX Runtime, so faster-whisper
  and its CUDA needs are gone from the installer, and the old model downloads are deleted.
  The Stream doctor no longer stops go-live because captions are Listening (waiting for you to talk), and
  blooms going on and off air reuse one listening thread instead of adding one each time.
  The speech model runs in its own low-priority helper process, so loading it (1.4 s on the PC test) never
  freezes the picture or the stream, and its memory all goes when captions leave the air. The model downloads
  when captions are added or SprigCast starts, not when they go on air.
- Instant replay store plugin: plays the last few seconds back on stream. Pick one sprig or source to replay (your game
  or Elgato capture), and optionally a second one in a corner (your camera). Its hotkey, right-click, Stream Deck or
  an app (`replay.play`) starts it: canopy bands sweep in, REPLAY shows, the replay plays with a badge and a progress
  line (normal speed or slow motion, sound slowed with it), then the bands sweep back and it hides. Apps hear
  `replay.started` and `replay.ended`. It keeps nothing while its bloom is off air, encodes only what you picked (720p,
  or 1080p with Sharp) and deletes each replay file when it ends.
- Background remover store plugin: a camera filter that removes the room behind you, blurs it, or puts a picture
  there, no green screen needed. A small model (Google's MediaPipe selfie segmentation, Apache 2.0) runs on the
  graphics card through DirectML, any brand, or the processor when it can't; "Better edges" uses a bigger one for
  hair and fingers. It downloads the first time it's used (0.5 MB, or 16 MB for Better edges), runs only while the
  camera shows and lets go a minute after. A shadow or stroke on the camera follows you, not the frame.
- PNGtuber store plugin: your own avatar pictures (PNG, GIF, WebP) talk when you talk, the mouth opening and
  shutting with each syllable, with a little bounce as each sentence starts, random blinks, a quick fade between pictures, a yell picture for loud moments, and expressions you switch with hotkeys,
  a right-click, the Stream Deck PNGtuber key or `pngtuber.*` API actions (for some seconds, or until changed). It
  follows a sound you already have in SprigCast (Auto: your mic, so muting quiets it too) or a mic straight from
  Windows, sends nothing while nothing moves, keeps pictures only at the size they show (big animated emotes keep
  fewer frames), and off air stops listening and lets the pictures go. A
  sample sloth (your own Picsart frames) comes with it.
- Stream timer store plugin: how long you've been live (or recording), a countdown (minutes, or to a time of day such
  as 8:30 PM) or a stopwatch, in a small card like Local time's. Start, pause, reset and add time with hotkeys,
  right-click, the Stream Deck (Run action) or `timer.*` API actions; apps hear `timer.done` when a countdown ends. A
  countdown can start over each time it comes on screen (for a "Starting soon" bloom), and a stopwatch carries on
  after a restart. Off screen it does nothing; on screen it's drawn once a second.
- Now playing store plugin: the song Windows says is playing (Spotify, YouTube Music, browsers and most players) with
  its cover, in a small card that fades away when the music stops. No keys or sign-in. It listens only while the card
  is on screen and only when Windows says the song changed; Only from limits it to some apps.
- Now playing has four styles (Style: Canopy card, Cover glow, Slim band, Sprig ring), a time bar with how far in the
  song is and how long it is (when the app tells Windows; Show time), and sound bars that move with the music (Sound
  bars, and the Sound they hear). A title too long for the card slides by so all of it shows (Slide speed, 1 to 5,
  default 2), instead of being cut off with "...". The card is drawn once per song and each frame adds only what
  moves, on a worker, never on the render thread; standing still, nothing is drawn. Adding it no longer freezes the
  window for 0.66 s, and the log notes each new song. nowplaying.get also answers `length` and `position`.
- A plugin, text or slide show added to a sprig that shows small in its bloom (say at 40% in a corner) starts sized
  for how big the sprig shows, inside the part of the canvas the sprig covers and clear of the others there, instead
  of at 40% of its size. Bands shrink to fit a crowded sprig; a tall sprig stacks the cards down its sides.
- Plugins put in a bloom through the Control API (item.add) or the OBS-style connection (CreateInput,
  CreateSceneItem) start at the same readable size and free corner as from the + menu, on both canvases; text starts
  the same share of the canvas at 720p, 1080p or 4K. They used to start at the size of their box in the top left corner.
- Re-adding a store plugin in the same session no longer doubles its right-click entries.
- Freeze store plugin: freeze a sprig, game or camera on the frame showing now for a set time (a redeem that
  freezes your game for 10 seconds), then it's live again by itself. Right-click, hotkeys, and `freeze.start`,
  `freeze.stop` and `freeze.toggle` for Streamer.bot and other apps, with an `effect.ended` event when it ends.
  Things that only redraw when they change (text, Death count) show their newest picture as it ends.
- Snap freezes the screen on the snapped moment while the polaroid prints, so viewers see exactly the frame in the
  polaroid; the Snap keeps moving and the screen goes live again as the polaroid slides away. On by default
  ("Freeze the screen while it prints" in the Snap's settings).
- A store plugin added again or updated no longer runs its old hooks too (Snap would have printed twice).
- Audio visualizer store plugin: bars, a wave, a circle or a line spectrum that move with a sound, in your colours
  (Night Canopy greens by default), with bar count, smoothing, mirror and sensitivity. It hears what SprigCast
  already mixes (everything viewers hear, or one mic, desktop, music or app sound), so no device is opened again,
  draws with NumPy in about a millisecond, at most 30 times a second, and only while it's on air; during silence
  nothing is drawn. `visualizer.set` changes the look from Streamer.bot.
- Death count store plugin: a mossy gravestone grows out of the ground, flips to the new count and sinks back. Hotkeys, right-click and `deaths.*` API actions for Streamer.bot; the count survives a restart.

### Chat

- One Chat panel that mixes Twitch, YouTube and Kick from just channel names (#144, #148, #150).
- Show chat on your stream, and reply on Twitch (#181).
- Fixed YouTube live lookup and Kick's chat key (#185).
- Kick chat is back, rebuilt on Kick's official API: SprigCast's small relay (integrations/kick-chat) takes Kick's
  signed chat webhooks and passes them to the app. Nobody signs in, and the app never talks to kick.com itself.
  It needs the relay deployed once (see its README).
- Hidden accounts: right-click a chat line to hide its sender, or edit the list under ⋯ → Hidden accounts… (common
  bots one click away). Hidden accounts never show in the Chat panel or in chat on your stream. Right-click also
  offers Reply (starts your message with @name, Twitch) and Copy.
- Moderate from the Chat panel: right-click a chat line to Timeout (1 minute to 1 day), Ban, Delete message or Block
  on Twitch, and to Timeout or Ban on Kick, as the account you signed in with (your own chat, or one you moderate).
  The lines leave the panel and chat on your stream at once. You can write in Kick chat too: a chip beside the
  message box picks Twitch or Kick, and Reply picks the line's own chat. Sign-ins made before this need one more
  sign-in to allow it; Kick is asked for chat and moderation only after you choose to use them. YouTube waits for
  Google's review.
- Fixed: showing a chat link or a web panel for the first time made the whole window vanish and come back, stopped
  it for 1.3 s and hitched the stream. The page's browser is now a small window of its own inside the panel, so
  SprigCast's window is never rebuilt, and PCs that show no web page pay nothing. With a chat link or web panels
  saved, the browser engine also starts while SprigCast starts, so opening one live is instant.
  (`SPRIGCAST_WEB_IN_WINDOW=1` goes back to the old way.)

### Gardens and paths

- Gardens: whole sets of blooms, sprigs and sources for different shows (OBS's scene collections). Paths: where and how you go out, with places, encoder and recording settings (OBS's profiles), e.g. Twitch only, Multistream, Recording only. Each has its own menu: New, Duplicate, Rename, Remove, Import, Export, and Gardens has Missing files. Your setup becomes the "Main" garden and the "Main" path. The window title shows which are in use. Works through the control API and the OBS door, so Streamer.bot can switch them.
- Import scene collections from OBS, Streamlabs and Meld into gardens: Gardens → Import… takes their files, and Import from OBS / Import from Streamlabs lists the ones on this PC. Scenes nothing else uses become blooms, nested scenes and groups become sprigs, divider scenes become folders (anything not under one is sorted by what it holds: Main, Browser, Media, Audio, Capture or Nested Scenes), a vertical canvas (OBS 31 / Aitum Vertical, Streamlabs dual output) comes along with "Name (Vertical)" linked to "Name", and positions, crops, bounds, volumes, filters and stingers carry over. A short list says what to check afterwards. Tested on a real 200-source OBS collection and a real Meld Studio Session.json (Spark Elements become browser pages at their Meld size, Text and Groups come along, the vertical canvas links to the main one, Mic/Game/Music tracks become sounds with Voice Clarity as noise suppression and a sidechain compressor as Ducking). Streamlabs: checked against 33 real scene collections (themes and a hand-built one); newer collections' vertical canvas lands right (Streamlabs keeps it as if 1080x1920), a scene shown on the vertical canvas uses its vertical items, Import from Streamlabs lists them by name A-Z and skips deleted ones, and Streamlabs .overlay files (File → Export Overlay) import with their videos, pictures and stinger, unpacked to Documents\SprigCast\Media; widgets come over as pages to paste your dashboard address into, and the notes group what to check.
- Imports don't double your sound: OBS's mic or desktop sound on the default device (or its only mic) becomes your Mic or Desktop audio with OBS's volume, mute and filters; a sound whose device isn't on this PC starts muted. Sounds play only in the blooms that held them in OBS (Plays in). OBS scene and mute hotkeys come along, and text is measured so centred titles land in place.
- A chip in the header shows the garden and path in use and switches them; switching garden while live asks first. Hotkeys can switch gardens and paths, and they work from every garden. Missing files has Look in a folder… to find everything that moved at once. A broken or missing garden file at start no longer resets your path.
- Gardens → Export with files… packs a garden with every picture, video, page (with its folder), look, stinger and slide show folder it uses into one .sprigpack file, so it moves to another PC complete. Import… takes packs: the files unpack to Documents\SprigCast\Media\<garden> and the garden points at them. Unpacking never writes outside that folder, checks free space and refuses damaged or oversized packs.
- OBS Composite Blur filters (e.g. THSV Pixelate) come over as SprigCast's Blur, in Pixelate or Blur mode, and an OBS compressor with a sidechain comes over as Ducking.
- Gardens are safer to use while live: packs pack and unpack (and Look in a folder searches) in the background, so the stream and window stay smooth; importing while live asks before switching; hotkeys and the API wait while Settings or another window is open (it would save into the wrong garden) and while a pack is working; a garden that can't be read at start says so and where its old file is kept, and that kept copy no longer shows up as a garden.
- Exports go to Documents\SprigCast\Exports with safe file names, never into SprigCast's own settings folder, and carry no stream keys (those stay in Windows Credential Manager). Imports read files with a BOM, refuse files that aren't gardens, and fit gardens from other canvas sizes. A lost gardens list is rebuilt from the files.

### Control API

- SprigCast's own control language at ws://127.0.0.1:4455/sprigcast (#176). See [docs/control-api.md](docs/control-api.md).
- Web links (/api/action) on the same port (#179), step lists with waits, item.place and item.order (#180), screenshots (#182).
- Compatibility mode for tools that speak obs-websocket 5, such as Streamer.bot and Stream Deck (#169).

### Look and brand

- Night Canopy theme: calm greens, pink only for Live and Recording (#106).
- New logo (the sprig S) and sloth mascot (#178), sloth art for empty spots and the wizard (#157, #161, #163).
- Leaf tick boxes, seed radio buttons and seed knobs (#142, #143).
- Drawn line icons instead of emoji, a rounded About box and a README banner (#205, #207).
- The new sloths in the starter blooms, Stream doctor and a Nice stream card (#211).
- Live screen spacing evened out (#213).
- Four more themes made from Night Canopy: Moonlit Pond, Dusk Orchid, Autumn Leaf and River Stone, picked from
  tiles in Settings > Appearance with a live preview.

### Installer

- Windows installer built on GitHub (#103, #104), which asks to close SprigCast first (#105).
- Each installer build is scanned by Microsoft Defender and comes with SHA256 fingerprints (#229).
- An update deletes every file the last version installed and this one doesn't (a dropped library or plugin),
  from a list of files each installer carries, as OBS's updater does.
- About 24 MB smaller installed and 13 MB smaller to download: libraries' test folders, type hints, Chromium's
  developer tools and Python's developer-only parts are left out (#693).
- Uninstalling removes SprigCast's whole program folder, so a reinstall no longer asks "Folder exists" (#694).

### Tests

- The test suite passes on Windows 11 too (#210, #214).
- Recordings no longer skip their second frame, which also fixed a flaky test (#216, #218).

## Beta 0.1.0

The build guide, milestones M0 to M11: GPU canvases for horizontal and vertical at once, blooms and sprigs, display,
window and camera capture, image, color and text sources, audio mixer, recording, streaming to several places,
transitions, hotkeys, stats, filters, plugins and a dark theme.
