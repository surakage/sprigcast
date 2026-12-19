# SlothBloom 24/7 Lofi Garden: setup

Tested on SprigCast 0.6 test build 21 (Linux, no screen): every part drew. Picture: preview-build21.png.

## What's in the garden
One bloom, **Lofi Garden**, 1280x720 at 30 fps, horizontal only, with no mic and no desktop sound:
- The background (night rainforest, napping sloth, title)
- **Slide show**: 9 SprigCast feature cards (words from sprigcast.slothbloom.com), 12 s each, looping
- **Audio visualizer** under the slides, moving with the music
- **News ticker** with the walker commands, the points games and the SprigCast download line
- **Local time** clock, top right
- **Emote wall**: chat emotes float across
- **Chat Walkers**: chatters walk on the hill, with Duels on
- **Lofi playlist**: a sound file playlist with Shuffle and Loop list, Music Mode on, playing from open (added once the Mureka tracks exist)

## On the Mac (Maple)
1. Copy the `SlothBloom 24-7` folder to `/Users/surakage/Documents/SprigCast/SlothBloom 24-7/`. Tracks go in its `music/` folder.
2. Plugin store: install Slide show, Audio visualizer, News ticker, Local time, Emote wall and Chat Walkers.
3. Gardens > Import the `SlothBloom 24-7 (Mac).json` garden.
4. Once the tracks are in, rebuild the garden with them (`build_garden.py ... <track names>`), or add a Video or sound file leaf with the playlist, Shuffle, Loop list, Plays: from open, and Music Mode.
5. Chat Bot: Points on, Points games on. Chat Walkers: Duels on (Battle Royale optional).
6. Path: Twitch only (the SlothBloom account), 1280x720 at 30 fps, about 2,500 kbps, x264 or VideoToolbox. Title "SlothBloom Lofi Garden 24/7 | chill beats + chat games", category Music.
7. The Mac stays plugged in with the lid open (or connected to a display). SprigCast keeps it awake while live.

## Watch for
- Twitch ends a broadcast at 48 hours. SprigCast's reconnect should start a new one; check the log at the first 48-hour mark.
- Chat Walkers only walk while live. Points are earned live.
