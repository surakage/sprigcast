---
title: Chat bot commands and timed messages
group: Using SprigCast
order: 6
summary: Make chat commands and timed messages that fill in names, your title, game, viewers and more, on Twitch, YouTube and Kick.
keywords: chat bot, command, commands, timed, timer, variables, fill-in, shoutout, so, uptime, followage, character limit, points, games, gamble, roulette, slots, coin flip, duel, pot, word game, word bloom, leaderboard, tier list, tier vote, picture peek, guess the picture, letter race, scattergories, fishing, pond cast, seed race, marble race
opens: tool:chat-bot
---

**Tools → Chat Bot** answers chat commands like `!discord` and sends timed messages while you're live, on Twitch, YouTube and Kick.

## Groups and ready-made commands

Commands are listed in groups, A to Z inside each group, with your own (no group) first. Click a group's name to fold it shut or open it again; SprigCast remembers which are shut. Pick or type a **Group** for a command in the editor. Timed messages have groups too: set one in a message's **Edit** pop-up.

**Ready-Made** shows commands any streamer can use as they are, like !8ball, !hug, !love, !bonk, !roll, !lurk, !uptime, !so, !timeout and !ban. Tick the ones you want and press **Add**. They join your list, where you can change them like your own.

## Also Does

A command can do something besides its reply:

- **Shout-Out**: Twitch's own shout-out for the name after the command.
- **Save a Clip** and **Stream Marker**: the same as SprigCast's clip and marker.
- **Timeout Everywhere** and **Ban Everywhere**: the name after the command, on every place that name chatted. `!timeout @name 300` times out for 300 seconds (600 if no number is given).

Keep these commands to **Moderators** with **Who**.

## Places and replies

Each command and timed message has the Twitch, Kick and YouTube logos. Turn a logo on to use it there. A command answers on the place it was asked on.

Press **Write Replies** (or **Edit** on a timed message) to open the replies pop-up. It has one box for each place that's on, each with that place's character limit and a preview of what viewers there will see. Write each place's message on its own, or press **Copy to Others** to use the same words everywhere. A box left empty sends the first place's words.

## Fill-ins

In the replies pop-up, press **Add a Fill-in** to put one in. When the bot sends the line, each fill-in becomes its value:

- `{user}`: who used the command. `{target}`: the name after the command, else who used it. `{channel} hugged {target}` becomes "suraruisuh hugged Moss".
- `{args}`: everything typed after the command. `{1}` to `{9}`: one word of it.
- `{commands}`: the commands viewers can use on that place.
- `{randomuser}`: someone who chatted in the last 10 minutes.
- `{random:1-100}`: a random number. `{pick:yes|no|maybe}`: one of the choices, good for an 8-ball.
- `{count}`: how many times the command was used. `{points}`: the viewer's points.
- `{uptime}`: how long you've been live. `{time}`: your local time.
- `{title}`, `{game}`, `{viewers}`: your title, category and viewer count on the place the command came from. YouTube has no category of its own, so it uses your Twitch one, else Kick's.
- `{targetgame}`: what the name after the command last streamed, on Twitch and Kick. For shout-outs: `Go see {target}, last seen playing {targetgame}!`
- `{followage}`: how long the viewer has followed you (Twitch only).
- `{channel}` and `{place}`: your channel name, and Twitch, YouTube or Kick.

The preview under each box shows the reply as if a viewer typed it.

## Answering plain chat

These three are off until you turn them on.

- **Says:** a command can also answer a plain line, with no "!". For example, give !free the phrases "is it free" and "how much". When someone types "wait, is it free?", the bot answers with !free's reply. Phrases match whole words, ignoring capitals and punctuation. Each command's Says has its own cooldown (60 seconds unless you change it). The bot never answers bots, accounts on the Ignore List or your own lines this way.
- **First-time hello:** a viewer's very first line in your chat gets one hello, such as "Welcome to the stream, {user}!". Each viewer gets it once ever for each account you're signed in with, and only while you're live.
- **Thank-yous:** follows, subs, resubs, gifts, raids and cheers each get a thank-you line with words you choose. Leave a kind empty to skip it. You can use {user}, {amount} (gifts, months, raiders) and {what} (a cheer's bits, Kicks or Super Chat). During a burst of follows, it thanks once every few seconds instead of for every one.

## Points games

With **Points** on, the **Games** tab lets viewers play with their points in chat. Turn on **Games On**, then each game you want:

- `!roulette 100`: a chance (Roulette Win Chance, 45% at first) to double the bet, else it's lost.
- `!slots 100`: three reels. A pair pays back 1.5x, three alike 5x, three sloths 15x.
- `!coinflip heads 100`: heads or tails, a win doubles it.
- `!duel @name 100`: they type `!accept` within 30 seconds, and the winner takes the bet. With Chat Walkers' duels on, its own `!duel` answers instead and the walkers fight on screen.
- `!pot 100`: opens a pot, or puts more in one that's open. When it closes, one winner takes it all. A bigger share is a bigger chance, and the others lose only what they put in.

A bet can be a number, `all`, `half` or a percent like `25%`, between your Smallest and Biggest Bet. Each viewer can play once per Wait Between Plays, and with Only While Live on the games open only while you stream. Points move only when a game ends, so nobody loses more than they still have.

Plugins can give Chat Bot points too: First Five claims, Roll Call check-ins, Fan Crown captures and Critter Catch catches each have a **Chat Bot Points** box, and Chat Walkers' duel and Battle Royale winners get its **Win Bonus**.

## Word Bloom

**Word Bloom** (+ Add → Plugins → Word Bloom) is a word game your whole chat plays together, on Twitch, YouTube and Kick at once. Letters sit on the petals of a flower, and each word they spell has a row of empty boxes. Viewers just type a word in chat. The first one to find a word fills its row with their name and gets a Leaf (a Chat Bot point, while Points are on) for each letter. The bloom word, the one that uses every letter, gives double. One petal starts hidden and opens halfway through. In the last quarter of a level, each word still hidden shows its first letter (**Show First Letters Near the End**).

Reach the goal (the star on the bar) to pass the level with 1 star. Finding more gives 2 stars and finding every word gives 3, and with **Stars Skip Levels** on, the stars jump that many levels ahead. Levels start with 5 letters and grow to 8. After a find, a viewer waits a few seconds (**Wait After a Find**) so one fast typist can't take the whole board. Chat reaches SprigCast a little later from some places, so two viewers who type the same word within a second and a half both get it.

- **Restart On Its Own** (on): the next level starts after **Pause Between Levels**. A level that runs out of **Level Time** starts again with new letters. Turn it off to start each level yourself.
- **Controls:** right-click the leaf, or use Tools → Hotkeys → Plugins, the Stream Deck's Run action or the phone's deck: Next Level, Restart Level, Start Over at Level 1, Shuffle the Petals, Pause and Carry On (`wordbloom.next`, `wordbloom.restart`, `wordbloom.startOver`, `wordbloom.shuffle`, `wordbloom.pause`, `wordbloom.resume`).
- **Chat:** `!bloom` says the letters, `!bloom mix` shuffles the petals, `!bloom best` says your best round and this month's rank. Moderators can also use `!bloom next`, `!bloom again`, `!bloom start` and `!bloom stop`.
- **Boards:** this month's board counts the letters each viewer found and starts again on the 1st (chat hears the winner). Each viewer's best round is kept too: their single highest score in one level, never added up and never reset. Twitch viewers see this month's board in the SprigCast Twitch extension.
- **Global board:** with **Send Best Rounds to the Global Board** on, each level where at least 3 viewers found a word is sent to SprigCast's global Word Bloom board (viewer names, their platform id and the words they found). It keeps each viewer's single best round across every stream, never reset. A viewer types `!bloom hide` to leave it, `!bloom show` to come back.

No bloom word comes back until every one of its size has been played (about 5,200 in all). Your own blocked chat words (Chat → Blocked Words) never come up in the game.

## More chat games

Each one is a plugin (+ Add → Plugins) with its own sprig and card. All of them play on Twitch, YouTube and Kick at once, give Leaves (Chat Bot points) while Points are on, keep a monthly board that starts again on the 1st plus each viewer's best, and have **Restart On Its Own** and **Only While Live**. You can run them from the right-click menu, Tools → Hotkeys → Plugins, the Stream Deck's Run action or the phone's deck.

- **Tier Vote:** chat ranks a list into S to F tiers, one item at a time, by typing a tier letter. The item goes where most of chat put it, and everyone who matched chat gets Leaves. Make your own lists (a topic and its items). Moderators: `!tier start`, `!tier next`, `!tier stop`.
- **Picture Peek:** a blurred picture comes clear bit by bit, and the first viewer to type its name wins (more Leaves the sooner). A hint shows halfway. It uses the Village Critters, or pick a folder of your own pictures where each file's name is its answer ("Mario Kart (MK8).png" takes either name). Moderators: `!peek next`, `!peek stop`.
- **Letter Race:** a letter and a category ("An animal" with B). Each viewer's first answer counts. After the round, moderators can throw one out with `!nope <answer>`. An answer nobody else gave wins Unique Leaves, a shared one wins less. Moderators: `!letters next`, `!letters stop`.
- **Pond Cast:** viewers type `!cast` and wait their turn on the pond. The catch is one of 16 fish (common to legendary) or an old boot, worth Leaves by how rare and big it is. `!pond book` says how many fish a viewer has found, `!pond best` their best catch. Moderators: `!cast for @name`.
- **Seed Race:** joining opens and viewers type `!join` (an Entry Cost is optional). Then the seeds roll down a garden track and the winner takes the Prize plus the entries, with a little for 2nd and 3rd. Moderators: `!seeds open`, `!seeds go`, `!seeds stop`. There are ten courses (**Map**: each in turn, a random one, or one you pick) with jumps, lifts, pin boards, spinning bars and pits that drop a seed back up the track. **Kind of Race** is a plain race or a knockout, **Race Length** stretches or shortens it, and **Camera** follows the seeds from behind, cuts between fixed cameras (the lightest) or shows the whole map. If the follow camera is too much for the computer, that race goes back to the fixed cameras by itself.

## Character limits

Each place has its own limit: Twitch and Kick 500 characters, YouTube 200. A longer line goes out as up to 4 messages, split between words, a moment apart. Each box's count turns orange past its limit and says how many messages it will be.

## Light

Your title, category and viewers are only read while you're live and only when a reply uses them, at most once a minute. `{targetgame}` and `{followage}` are read only when someone uses that command.
