# SprigCast 24/7 (promo stream): setup

Tested on SprigCast 0.6 test build 21 (Linux, no screen): every part drew. Picture: preview-build21.png.

## What's in the garden
One bloom, **SprigCast Showcase**, 1280x720 at 30 fps, horizontal only, with no mic and no desktop sound:
- The background (night rainforest, napping sloth, title)
- **Slide show**: 14 SprigCast feature cards (words from sprigcast.slothbloom.com), 12 s each, looping
- **Audio visualizer** under the slides, moving with the music
- **News ticker** with the walker commands, the points games and the SprigCast download line
- **Local time** clock, top right
- **Emote wall**: chat emotes float across
- **Chat Walkers**: chatters walk on the hill, with Duels on
- **Music playlist**: the 20 Mureka tracks (WAV, 48 kHz, about 61 minutes), Shuffle and Loop list, Music Mode on, sound type Music, plays while the bloom is on air

## On the Mac (Maple)
1. Copy the `SlothBloom 24-7` folder to `/Users/surakage/Documents/SprigCast/SlothBloom 24-7/`. Tracks go in its `music/` folder.
2. Plugin store: install Slide show, Audio visualizer, News ticker, Local time, Emote wall and Chat Walkers.
3. Gardens > Import the `SprigCast 24-7 (Mac).json` garden.
4. The tracks are already in the garden (`music/`, 20 WAVs, also on the PC at F:\SlothBloom\24-7 Music\WAV\).
5. Chat Bot: with SprigCast closed, run `chat_bot_247.py` with SprigCast's Python (dry run first, then `--apply`). It backs up chat-bot.json, then adds:
   - Commands: !sprigcast (!app), !download, !music (!song), !garden, !walk, !games, !website, plus the ready-made !lurk !unlurk !hug !highfive !bonk !love !8ball !roll !hydrate !uptime !commands !so !quote !addquote !raidwelcome
   - Points on ("Leaves"), points games on: !slots !roulette !coinflip !duel !pot (!points, !top)
   - 7 timed messages, every 20 minutes after 2 chat lines, shuffled
   - Chat Walkers Duels are on in the garden (Battle Royale optional).
6. Path: Twitch only (the SlothBloom account), 1280x720 at 30 fps, about 2,500 kbps, x264 or VideoToolbox. Title and category: Maple is offering them to the user (SprigCast-first, e.g. "SprigCast 24/7 | free streaming app live demo + chat games").
7. The Mac stays plugged in with the lid open (or connected to a display). SprigCast keeps it awake while live.

## Watch for
- Twitch ends a broadcast at 48 hours. SprigCast's reconnect should start a new one; check the log at the first 48-hour mark.
- Chat Walkers only walk while live. Points are earned live.

## Rewards (bought with Leaves, so no Twitch channel points or Affiliate needed)
The garden has 4 see-through reward clips (`rewards/*.webm`, VP9 with alpha). Each plays once as SprigCast opens, then shows nothing until a viewer buys it. `chat_bot_247.py` adds the commands that play them (Also Does: Plays the clip):
- !fireflies (!glow): 75 Leaves, 10 s of fireflies
- !rain (!rainy): 100 Leaves, 10 s of rain
- !confetti (!party): 150 Leaves, 8 s of leaf confetti
- !wakeup (!wake, !poke): 250 Leaves, the sloth drops in on its vine and says "Good morning, garden!"
Cooldowns: 45 s for the whole chat and 2 minutes per viewer. A timed message and the ticker list them. Picture: reward-wake-and-fireflies.png.
