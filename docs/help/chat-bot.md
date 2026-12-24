---
title: Chat bot commands and timed messages
group: Using SprigCast
order: 6
summary: Make chat commands and timed messages that fill in names, your title, game, viewers and more, on Twitch, YouTube and Kick.
keywords: chat bot, command, commands, timed, timer, variables, fill-in, shoutout, so, uptime, followage, character limit, points, games, gamble, roulette, slots, coin flip, duel, pot, word game, word bloom, leaderboard
opens: tool:chat-bot
---

**Tools → Chat → Chat Bot** answers chat commands like `!discord` and sends timed messages while you're live, on Twitch, YouTube and Kick.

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

## Raffles

Add the ready-made **!join** and **!raffle** commands. A moderator types `!raffle open`, and the bot announces "A raffle is open! Type !join to enter." Until then, `!join` does nothing. `!raffle` draws a winner from everyone who joined on any platform and closes the raffle again. Since `!join` only works during a raffle, it's left out of `!commands` and the Twitch extension's command list.

## Quotes

Add the ready-made **!quote**, **!addquote**, **!editquote** and **!subquote** commands. Quotes are kept in a quote book on your computer.

- `!quote` shows a random quote.
- `!quote 12` shows quote #12.
- `!quote cake` shows a random quote with "cake" in it.
- `!addquote` followed by the words saves a new quote (moderators). It keeps who added it, the game you were playing and the day.
- `!editquote 12` followed by the new words changes quote #12 (moderators).
- `!subquote 12` deletes quote #12 (moderators). The other quotes keep their numbers: #13 stays #13.

To read, search, change or delete any quote, open **Chat Bot > Quotes**. Back Up there saves a copy of the whole book. The book holds up to 50,000 quotes. Quotes saved before this update move into the book by themselves.

## Points games

With **Points** on, the **Games** tab lets viewers play with their points in chat. Turn on **Games On**, then each game you want:

- `!roulette 100`: a chance (Roulette Win Chance, 45% at first) to double the bet, else it's lost.
- `!slots 100`: three reels. A pair pays back 1.5x, three alike 5x, three sloths 15x.
- `!coinflip heads 100`: heads or tails, a win doubles it.
- `!duel @name 100`: they type `!accept` within 30 seconds, and the winner takes the bet. With Chat Walkers' duels on, its own `!duel` answers instead and the walkers fight on screen.
- `!pot 100`: opens a pot, or puts more in one that's open. When it closes, one winner takes it all. A bigger share is a bigger chance, and the others lose only what they put in.

- `!bigwins`: this month's biggest single wins, the longest win streak, and the asker's own best. The Twitch extension shows the same Biggest Wins board.

A bet can be a number, `all`, `half` or a percent like `25%`, between your Smallest and Biggest Bet. Each viewer can play once per Wait Between Plays, and with Only While Live on the games open only while you stream. Points move only when a game ends, so nobody loses more than they still have.

**Loss Limit Per Stream** (5,000 at first, 0 for none) stops a viewer from losing everything in a few minutes: once they're that far down in one stream, bets that could take them further are refused until the next stream. Their wins that stream give room back.

What viewers win at the games isn't counted as earned, so this month's points board shows what they earned by chatting, watching and plugins, not how much they bet. Typing a game wrong (like `!slots` with no bet) gets a short how-to once every 15 seconds at most, and gives no XP.

To turn the games on or off from your phone or a Stream Deck button, use the Control API action `chatbot.games` (with `on` true or false) in the Stream Deck's Run action or the phone's deck.

**Points Games Card** (+ Add → Plugins) shows the big moments on stream: a jackpot or three alike at the slots, any win of 500 or more, a duel's winner, and an open pot with a timer and then its winner. Each stays up for Card Seconds and then the card hides. Show Big Wins, Show Duels and Show Pots pick which. It draws nothing between moments.

Plugins can give Chat Bot points too: First Five claims, Roll Call check-ins, Fan Crown captures and Critter Catch catches each have a **Chat Bot Points** box, and Chat Walkers' duel and Battle Royale winners get its **Win Bonus**. Chat Walkers can also keep **House Walkers on the Hill**: the garden's own walkers, each marked "(house)", so a quiet stream still looks alive; a viewer's walker takes a house walker's place when the hill is full. With **Battle Royale on Its Own** on, a royale opens by itself at a random moment between the two times you set, while you're live. Viewers type `!join` as usual; when the join time is up the house walkers step in, and if nobody joined they battle it out alone. A house walker never gets or takes points; a viewer who wins gets the Win Bonus.

Chat Walkers has more fights too. **Team Battles** (`!teams`, from you or a mod) split everyone who types `!join` into Team Acorn and Team Dew (or they pick with `!join acorn` / `!join dew`); each round pairs one of each side, and every viewer on the last side standing shares the entries and gets the Win Bonus. **Tournaments** (`!tourney`) draw up to 16 walkers into a bracket and play one match at a time, with the bracket on screen between matches; the champion takes every entry. With **Viewers Can Start One** on, a viewer's own `!royale` opens a Battle Royale for **Cost to Start** points, and nobody can start another for **Wait Between** minutes. Every duel, royale, team and tournament win is counted: `!wins` says a viewer's own (this month and in all), `!champions` this month's top three. Chat moves: `!jump`, `!wave`, `!dance`, `!sleep`, `!cheer`, `!run`, `!guard`, `!dodge` and `!punch`.

## Sound commands, walk-ons and viewers' own commands

- **Sound commands:** give a command **Also Does → Play a Sound** and pick the sound. `!airhorn` then plays it, with the command's own cooldowns.
- **Only These Viewers:** list one or more names on a command, like `penny`, and only they can use it. When anyone else types `!penny`, nothing happens and there's no "Did you mean". Write `kick:penny` to allow that name on Kick only. Pair it with a sound for a viewer's own sound command.
- **Walk-on sounds:** set a sound for a viewer, and it plays the first time they chat in each stream. You can set one for any platform, or one per platform (a sound set for their platform wins). It only plays while you're live.

## Levels and titles

Turn on **Levels** and viewers earn XP beside their points, and level up in chat. XP comes from chatting (once a minute at most, so spamming doesn't help), from watching (each time Points pay out to the people who chatted lately), from playing points games and from plugin thank-yous like First Five and Roll Call. Each amount can be changed or set to 0.

- Twitch, YouTube and Kick each keep their own levels, under the account you're signed in with there, just like points.
- Bots, your own bot and your own account never earn XP.
- When someone levels up, the bot says so in their chat. At set levels they get a **title** (Seedling, Sprout, Bloom, Grove Keeper and Ancient Sloth to start; change them as you like), and the bot then puts it before their name wherever it names them: "Hello Sprout Fern!".
- `!level` shows their level and how far they are to the next one. `!level @name` shows someone else's. A command of your own called `!level` wins.
- **Each place has its own tab** (Twitch, YouTube, Kick): turn levels on or off there and write its own level-up message. The XP rates and titles are shared by all three.
- **VIP at a level (Twitch tab only, off until you pick a level):** reaching that level makes the viewer a VIP of your channel, once, so VIP is something they work for. Kick's API has no way to give VIP or OG, and YouTube has no VIP role, so there the title is the reward.

## Lucky Leaf Wheel

**Lucky Leaf Wheel** (+ Add → Plugins → Lucky Leaf Wheel) is a wheel-and-letters puzzle game your whole chat plays together, on Twitch, YouTube and Kick at once. A hidden phrase sits on the board as blank tiles, with its category under it. Start a game from the leaf's right-click menu, a hotkey, the Stream Deck or the phone's deck (`wheel.start`), or a moderator's `!wheel start`.

- **Everyone Plays** (the default): the wheel spins, then chat has a few seconds to type one letter. The letter most of chat typed is played, and everyone who typed it scores the wedge's value for each time it shows. Anyone can type `!solve` and the whole answer at any time: the first right one wins the **Solve Bonus** and the round. A wrong solve waits 20 seconds before trying again. With **Lock the Puzzle to the Solver** on (it is, unless you switch it off), a viewer can type just `!solve`: the puzzle is held for them, the letter clock stands still, and only their next message counts, as the whole answer. They get 15 seconds (**Time to Type the Answer**); a wrong answer opens the puzzle again, and a solver who never answers waits three times as long.
- **Contestants**: up to three viewers who typed `!join` take turns with `!spin`, a letter, `!buy` and a vowel, and `!solve`. Only the one who solves keeps that puzzle's points.
- **Toss-Up Race**: no wheel. Letters turn over one by one and the first right `!solve` wins.
- **Bonus Round for the Top Scorer** (on unless you switch it off): after the last puzzle, the game's top scorer plays one more puzzle alone. R, S, T, L, N and E are turned over for free. They type three more consonants and a vowel in one message, like `C D M A`, then have 15 seconds to type the answer, with as many tries as fit. A win pays 100 Leaves (**Leaves for a Bonus Round Win**); a miss costs nothing.
- **Platform Teams**: Twitch, YouTube and Kick play as rivals. A team's score is the average of its scoring players' points, so a small chat can beat a big one, and the card shows the three averages. Every scoring player on the winning team gets 10 more Leaves (**Leaves for Each Winning Teammate**).
- **Last Puzzle Is a Speed Round**: one spin sets a value for every consonant, and letters come fast.
- **The wedges:** values, **Wilt** (this puzzle's points wilt away; points from earlier puzzles are safe), **Nap** (no letter this spin), **Free Pick** and the **Golden Acorn** (Leaves for everyone who called a right letter). Change them under **Wedges**: 24 in order, numbers or `wilt`, `nap`, `free`, `acorn`.
- **Leaves:** when the game ends, points turn into Leaves (Chat Bot points, while Points are on): 1 Leaf for every 10 points and a bonus for the top 3. Nobody ever loses Leaves to the wheel.
- **Puzzles:** more than 700 real, published proverbs whose wording comes from Wiktionary (used under CC BY-SA 4.0 and credited on the card while one is up), each one read through so nothing unfit for a family stream is in, plus SprigCast's own pack of more than 1,100 everyday phrases, places, foods, animals and things. Both come with SprigCast, so a game never needs the internet, and a saying with one of your blocked chat words never comes up. **Sayings From Wiktionary** switches them off. Add your own under **Your Puzzles**, one a line as `Category | ANSWER`; **Only Mine** plays just those.
- **Sounds:** the wheel ticks as each peg passes the leaf pointer and slows with it, a bell rings for a letter on the board, and there are sounds for a letter that isn't there, Wilt, Nap, a solved puzzle and the end. SprigCast makes them all itself, so they are safe for streams and saved videos. The **Sound** tab has a level for all of them and one for each.
- **Fair Start** waits a few seconds after the wheel stops before letters count, so viewers further behind on the stream get a fair go.
- **Controls:** right-click the leaf, or use Settings → Hotkeys → Plugins, the Stream Deck's Run action or the phone's deck: Start Game, End Game, Spin the Wheel, Play Chat's Letter Now, Skip Puzzle, Pause and Carry On (`wheel.start`, `wheel.end`, `wheel.spin`, `wheel.call`, `wheel.skip`, `wheel.pause`, `wheel.resume`). Moderators can type `!wheel start`, `end`, `skip`, `pause`, `resume` and `spin`. Viewers: `!wheel` for how to play, `!wheel score` for their points.

## Word Bloom

**Word Bloom** (+ Add → Plugins → Word Bloom) is a word game your whole chat plays together, on Twitch, YouTube and Kick at once. Letters sit on the petals of a flower, and each word they spell has a row of empty boxes. Viewers just type a word in chat. The first one to find a word fills its row with their name and gets Leaves (Chat Bot points, while Points are on) by how hard the word is: 3 for a 3-letter word, 4, 6, 8, 11 and 14 for longer ones, and 2 more for a less common word. Each empty row shows what it's worth. The bloom word, the one that uses every letter, gives double. Chat hears who found each word and what it gave (**Say Each Find**). A guess counts only when the chat line is just that one word, so a word inside a sentence never fills a row by accident. Words on your blocked chat words list or Auto Mod's blocked words never come up, nor do words a platform's own filters tend to remove, and Auto Mod's "same message again" rule leaves guesses alone while a level is on. **Pause** keeps the level, what's found and the time left until you carry on. A level is passed when chat reaches its goal (or finds every word) before the time runs out, and the next level comes. When chat passes a level, every viewer who found words gets a **Pass Bonus**: 2 Leaves more for each word they found in it (one word, 2; three words, 6; set the amount on the Game card, 0 for none). If the time runs out short of the goal, the game is over: the card says so, and the next game starts from level 1 (after the pause, with **Restart On Its Own**; otherwise when you press Start). **When a Level Isn't Passed** can instead give more time on the same letters, or the same level again with new letters. **Start Game** and **End Game** are on the leaf's right-click menu, as hotkeys (Settings → Hotkeys), as Control API actions for the Stream Deck's Run action and the phone's deck (`wordbloom.start`, `wordbloom.end`), and in chat for you and moderators (`!bloom start`, `!bloom end`; also `!bloom pause` and `!bloom resume`). End Game ends it at once (its finds count) and nothing starts again until Start. The level on is also kept when the stream ends or SprigCast closes: the next time the game starts, the same letters, finds and time left carry on. One petal starts hidden as a closed bud. It opens when someone finds a word that uses its letter, or halfway through. Blooms of 7 and 8 petals hide two buds, and the second opens three quarters of the way in. One row each level is the **Golden Word** (it glows, and gives triple), and every find in the last 20 seconds of a timed level gives double (**Double Leaves in the Last 20 Seconds**). A viewer's third find in a level puts them **On a Roll** (3 Leaves more, and a gold tag beside their name). A real word the letters spell that has no row is a **Bonus Word**: 1 Leaf, once a level, counted at the bottom of the card. A real word that is one letter off makes the flower wobble, so they know they were close. Every 10th level is a **Boss Level**: one petal more, half as long again on the clock, and everyone's Leaves are doubled when chat passes it (stars never skip past one). Each of these has a switch on the Game card. The **Sound** card has **Sounds** (a soft sound for a find, the golden word, a bud opening, the last seconds and a passed level) and **Lofi Music**, a slow loop made by SprigCast itself, so it is safe for streams and saved videos. There are three tracks (Petal Rain, Night Garden, Slow Sunday): pick one under **Track**, or leave **Rotate All** and each plays a few times round before the next fades in. The music is off until you turn it on, and each has its own level. Word Bloom shows as its own strip in Sound. When chat goes quiet (no guess for two minutes; **Quiet For**), a timed level's clock waits and the flower sways until someone guesses (**Pause the Clock While Chat Is Quiet**). When someone who has never found a word chats during a level, the card shows them how to play for a few seconds (**Show New Viewers How to Play**). After a level, chat hears of milestones: a viewer reaching 25, 50, 100 words found and so on, or setting a new best round (**Say Milestones**). **Look** on the Card card picks a ready-made look (Cherry Blossom, Sunflower, Night Garden, Spring Meadow), or Your Own Colors. In the last quarter of a level, each word still hidden shows its first letter (**Show First Letters Near the End**).

Reach the goal (the star on the bar) to pass the level with 1 star. Finding more gives 2 stars and finding every word gives 3, and with **Stars Skip Levels** on, the stars jump that many levels ahead. Levels start with 5 letters and grow to 8. Every quick answer counts, one word a message. If one fast typist takes the whole board, set **Wait After a Find** to a few seconds: the words a viewer types during that wait are kept and take their turn, one after each wait, if nobody found them first. Chat reaches SprigCast a little later from some places, so two viewers who type the same word within a second and a half both get it.

- **Restart On Its Own** (on): the next level starts after **Pause Between Levels**. A level that runs out of **Level Time** starts again with new letters. Turn it off to start each level yourself.
- **Controls:** right-click the leaf, or use Settings → Hotkeys → Plugins, the Stream Deck's Run action or the phone's deck: Next Level, Restart Level, Start Over at Level 1, Shuffle the Petals, Pause, Carry On and Practice Round (`wordbloom.next`, `wordbloom.restart`, `wordbloom.startOver`, `wordbloom.shuffle`, `wordbloom.pause`, `wordbloom.resume`, `wordbloom.practice`). A Practice Round works only while you aren't live: it plays today's Daily Bloom letters, ignores Only While Live, and saves nothing (boards, Leaves, the global board), says nothing in chat and leaves today's Daily Bloom unplayed.
- **Chat:** `!bloom` says the letters, `!bloom mix` shuffles the petals, `!bloom best` says your best round and this month's rank. `!bloom hint` spends Chat Bot points (**Hint Cost**, 25 at first) to show one letter in a word still to find, and the word is locked to that viewer: chat is told they have 30 seconds (**Word Is Theirs For**) to guess it before it unlocks and anyone can. Asking again shows another of its letters. The bloom word never gets a hint. `!bloom duel @name 50` challenges another viewer in the same chat to a word duel for that many points each; they type `!bloom accept` (or `!bloom decline`) within a minute. Both get a jumble of their own in chat, and whoever finds more words from it in 60 seconds (**Duel Time**) takes all the points; a tie gives them back. A duel is chat only: it doesn't touch the level on the card, and the two sit the level out until their duel is over. Moderators can also use `!bloom next`, `!bloom again`, `!bloom start` and `!bloom stop`.
- **Boards:** this month's board counts the letters each viewer found and starts again on the 1st (chat hears the winner). Each viewer's best round is kept too: their single highest score in one level, never added up and never reset. Twitch viewers see this month's board in the SprigCast Twitch extension.
- **Global board:** with **Send Best Rounds to the Global Board** on, each level where at least 3 viewers found a word is sent to SprigCast's global Word Bloom board (viewer names, their platform id and the words they found). It keeps each viewer's single best round across every stream, never reset. A viewer types `!bloom hide` to leave it, `!bloom show` to come back.

No bloom word comes back until every one of its size has been played (about 5,200 in all). Your own blocked chat words (Chat → Blocked Words) never come up in the game.

## Character limits

Each place has its own limit: Twitch and Kick 500 characters, YouTube 200. A longer line goes out as up to 4 messages, split between words, a moment apart. Each box's count turns orange past its limit and says how many messages it will be.

## Light

Your title, category and viewers are only read while you're live and only when a reply uses them, at most once a minute. `{targetgame}` and `{followage}` are read only when someone uses that command.
