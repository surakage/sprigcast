# SprigCast 24/7 (promo stream): setup

Tested on SprigCast 0.6 test build 21 (Linux, no screen): every part drew on both canvases. Pictures: preview-horizontal.png, preview-vertical.png.

## What's in the garden
One bloom, **SprigCast Showcase**, on both canvases: horizontal 1280x720 and vertical 720x1280, both 30 fps, with no mic and no desktop sound:
- The background (night rainforest, napping sloth, title)
- **Slide show**: 14 SprigCast feature cards (words from sprigcast.slothbloom.com), 12 s each, looping
- **Audio visualizer** under the slides, moving with the music
- **News ticker** with the walker commands, the points games and the SprigCast download line
- **Local time** clock, top right
- **Emote wall**: chat emotes float across
- **Chat Walkers**: chatters walk on the hill, with Duels on
- **Music playlist**: the 20 Mureka tracks (WAV, 48 kHz, about 61 minutes), Shuffle and Loop list, Music Mode on, sound type Music, plays while the bloom is on air

## Vertical (Twitch Enhanced Broadcasting, dual format)
The vertical twin of the bloom (720x1280) uses the same leaves (Also in Vertical): its own tall background (title and URL at the top, sloth on the hill), the same slide show under the title, the same music leaf (heard once), the visualizer left of the sloth, Chat Walkers on the hill, the ticker along the foot of the hill, the clock top centre, the emote wall, and the reward clips (rain, fireflies and confetti cover the tall canvas; the sloth's "Good morning, garden!" drops over the slides). The bottom 130 px are left clear for the phone player. Pictures: preview-vertical.png, preview-vertical-rewards.png, preview-horizontal.png (build 21, Linux).

To send it: Twitch place > Enhanced Broadcasting on > Extra canvas: Vertical. SprigCast's own note there says Enhanced needs an NVIDIA or Intel Arc GPU; the 2018 MacBook Pro has Intel UHD 630 and AMD Radeon Pro, so Twitch may refuse it. If it does, SprigCast says why, and the stream can go horizontal only (Enhanced off) with the same garden.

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
6. Path: Twitch only (the SlothBloom account), Enhanced Broadcasting with the vertical canvas if Twitch accepts the Mac (see Vertical above), else 1280x720 at 30 fps, about 2,500 kbps, x264 or VideoToolbox. Title and category: Maple is offering them to the user (SprigCast-first, e.g. "SprigCast 24/7 | free streaming app live demo + chat games").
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

## Running with nobody watching (keeper)
Files: `SlothBloom 24-7/keeper/` (keeper_247.py, keeper-247.json, com.slothbloom.sprigcast247.plist).
The keeper runs with SprigCast's own Python and checks every 30 s. It:
- opens SprigCast if it isn't running, and closes and reopens it if it stops answering for 5 minutes;
- goes live 45 s after SprigCast opens (Stream doctor warnings are sent to Discord, then it goes live anyway);
- restarts the stream at 05:00 Mac time if it has been live 20 h or more, and at 46 h anyway (Twitch's limit is 48 h);
- sends Discord messages when the stream drops, reconnects for over 2 minutes, skips over 5% of frames, holds over 90% CPU, or Auto Mod acts, plus a daily summary at 09:00;
- sets Auto Mod for an unattended stream each time SprigCast opens: on and acting, spam bots banned, other matches deleted with a 5-minute timeout, and first-time chatter links, too many links, repeats and stretched letters turned on (caps and long lines off). Set "automod" to "" in keeper-247.json to leave Auto Mod alone.
Tested on build 21 (Linux, to a local RTMP server). It opened SprigCast and went live, did the daily restart, reopened after a crash and after a freeze and went live again, and sent every message.

Mac steps (Maple, after the user's OK):
1. SprigCast > Settings > Connections: Control on, "Ask for a password" on, "Allow web links" on.
2. Discord: in a private channel of the user's server, Edit channel > Integrations > Webhooks > New webhook > Copy URL. Store it in the Keychain, never in a file that's shared: `security add-generic-password -a sprigcast -s sprigcast-247-discord -w '<url>'`. Test it: `/Applications/SprigCast.app/Contents/MacOS/SprigCast --python keeper_247.py --test-alert`.
3. Copy com.slothbloom.sprigcast247.plist to ~/Library/LaunchAgents/, then `launchctl load ~/Library/LaunchAgents/com.slothbloom.sprigcast247.plist`. It starts at login and launchd restarts the keeper if it stops. To stop it: `launchctl unload` the same file.
4. After a power cut or update the Mac must log in by itself: System Settings > Users & Groups > Automatically log in as (this isn't offered while FileVault is on).
The keeper log is keeper/keeper-247.log.

## Chat Bot: plain questions, hello and thank-yous
chat_bot_247.py now also adds !free and !platforms (!mac !linux !windows), "Says" words, so the bot answers plain lines like "what app is this", "is it free", "does it work on mac" or "what song" with no ! (whole words, 90 s cooldown, never bots), a first-time chatter hello, and chat thank-yous for follows, subs, resubs, gifts, raids and cheers. Says, hello and thank-yous need the Chat Bot update from the Chat Bot office (PR pending). On build 21 the script says so and leaves them out; run it again on the build that has them. AI replies are a separate SprigCast feature and are not used on the 24/7.
