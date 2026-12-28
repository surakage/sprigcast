# SprigCast Twitch extension

One extension for every SprigCast streamer. Viewers open it on the stream (a corner button) or under it (a panel) and see:

Tabs, most wanted first (each shows only while its plugin is added):

- **Home**: a snippet of every other tab (the next break, the punishment counting down, their walker, their Dex
  count, the top three of each leaderboard); a tap opens that tab.
- **Stream**: Break & End Guard's "Break in" / "Back in" and "Ending in" countdowns (they tick in the viewer's page),
  the raid ("Next stop: Name") and tonight's raid suggestions with how to add one.
- **Punish**: Streamer Punishments' screen effects and exercises with their costs, the one counting down now, what's
  owed and this month's totals.
- **Walker**: pick which caught critter walks for them in Chat Walkers.
- **Play**: the Catch button (a free Basket at the critter out now, as !catch), Acorn Toss (pick a throwable, tap
  where it lands in the aim box, or on the video itself behind the video button; the Acorn Storm bar), Words (play
  Word Bloom: the petals, the words found, a guess box) and Critter Bingo (the viewer's own free card, marked as
  SprigCast calls critters, and a BINGO! button) and Wheel (Lucky Leaf Wheel: the puzzle board, a letter to tap
  while letters are open, an answer box, and in Contestants mode Join, Spin and Buy a Vowel for game points; all
  free, no points or Bits). Each sub-tab only while its plugin is on.
- **Spend**: Requests (the streamer's list, for Chat Bot points, with a note; the streamer says yes or no in Tools →
  Twitch Extension, and a no gives the points back) and Critter Memes (pick a critter, write a top and bottom line,
  see it as it'll show).
- **Quotes**: the Chat Bot's 40 latest quotes.
- Next Stream's times (the soonest, then the rest of the week) in each viewer's own time, on Home, live or not.
- **Commands**: the streamer's Chat Bot commands viewers can use on Twitch, each with what it says (short) and who
  may use it or what it costs. Off, moderators-only and Kick/YouTube-only commands, and any that read like something
  private (a password, a key), are left out.
- **Dex**: their own Critter Catch Field Journal (after they press Share My Twitch ID).
- **Boards**: this month's Critter Catch, Fan Crown, Roll Call and First Five leaderboards, and the Chat Bot's
  points board (the top 25, named as the streamer names their points, "Leaves"), one sub-tab each. After Share My
  Twitch ID a viewer sees their own place on the points board, even below the top 25, and what they have to spend. While the
  Chat Bot's levels are on for Twitch: a Levels board with every title and its level, and the viewer's own level, XP
  and next title (also at the top of Home).

It wears SprigCast V1's look (Night Canopy colours, titled cards, raised pills, a pearl pick, Nunito, gold for
channel points). Only the tabs for plugins the streamer has added show (Commands and the points board: while the
Chat Bot has them). Nothing viewers see is sent while the streamer is off air. It needs no plugin: Chat Walkers is only needed
for the Walker tab.

```
frontend/   the pages Twitch hosts (zipped by tools/pack.py with the critter art)
worker/     the small helper at https://extension.slothbloom.com (Cloudflare Worker, free plan)
tools/      pack.py: makes dist/sprigcast-extension.zip to upload to Twitch (run it with SprigCast's own Python: each
            critter also gets a small moving picture, shown when it's pointed at)
```

## How the pieces talk

1. The streamer installs the extension on Twitch. Its setup page (Configure) shows a 6-letter code (it lasts 10 minutes), and
   says Connected by itself once SprigCast has used it. Connected, it has a switch for each thing viewers can see; what's
   off never leaves the helper.
2. In SprigCast: Tools → Twitch Extension → type the code → Connect (Settings → Connections and
   Chat Walkers' settings have the same card). SprigCast gets a key for that channel, kept like the streamer's other keys.
3. While live and paired, SprigCast sends what changed every 5 s (which plugins are on and the boards with the Chat
   Bot's points board, at most 4 KB; the Twitch viewers' Field Journals; the Chat Bot commands, at most 4 KB; and
   the Twitch viewers' points as numbers by Twitch id, no names), and collects walker picks every 10 s while a Chat
   Walkers leaf is in a bloom.
4. The helper keeps the latest of each per channel and passes the boards on to viewers through Twitch (at most
   once a second). The commands, and a viewer's own points (only to that viewer, after they share their Twitch ID),
   come when the extension opens. A channel that sends nothing for 30 days is deleted. No IP addresses are stored.
5. What viewers do in the extension (a Catch, a throw, a meme, a request, a guess, a Bingo) goes to the helper
   (POST /v1/act, with their Twitch id: Share My Twitch ID first), which queues it. While one of those plugins is on,
   SprigCast collects the queue every 3 s, looks up each viewer's name itself (so nobody can pass as someone else),
   plays it as the plugin's chat command would (cooldowns, points) and sends each viewer their own answer, which
   their page asks for a few times (GET /v1/told). Critter Bingo keeps no cards: each card is made from the game and
   the viewer's Twitch id, the same way in the page and in SprigCast. Lucky Leaf Wheel's acts (kind "wheel") carry
   the puzzle's id, what was done and one short value (a letter, or an answer of 60 characters at most); an answer
   is only compared with the puzzle in SprigCast and is never shown, said in chat or kept.

## Setting it up (once, by the SlothBloom account)

### 1. Make the extension on Twitch

At https://dev.twitch.tv/console/extensions → Create Extension, named **SprigCast**:

- Types: **Panel**, **Video - Component** and **Mobile**. Panel height 500. A streamer puts the extension in one
  spot (a panel below the video, or a component that opens from the video's side bar); the Mobile view comes with
  either, in the Twitch app. Component sizing: aspect ratio 3 wide by 4 tall, target height as tall as Twitch allows,
  autoscale off (the pages are fluid from 280 px wide).
- Asset hosting: Panel `panel.html`, Video - Component `component.html`, Mobile `mobile.html`, Config `config.html`,
  Live config empty. `video_overlay.html` (Video - Fullscreen) still ships in the zip but is no longer set: a channel
  can run only one overlay, and everything it did (tap to aim on the Throw page too) works in the other three.
- Capabilities: **Request Identity Link** on. Allowlist for URL Fetching Domains: `https://extension.slothbloom.com`.
- Configuration Service: none (the helper holds everything).

Copy the extension's **Client ID**, its **Extension Secret** (Settings → Extension Secrets) and the owner's Twitch
user id.

### 2. Put the helper live

From `worker/` on a computer signed in to Cloudflare (`npx wrangler login` once):

```
npx wrangler secret put EXT_SECRET && npx wrangler secret put EXT_CLIENT_ID && npx wrangler secret put EXT_OWNER_ID && npx wrangler deploy
```

Each `secret put` asks for its value: the Extension Secret, the Client ID and the owner's user id. The deploy also
makes https://extension.slothbloom.com (slothbloom.com's DNS is on Cloudflare). Check it with
https://extension.slothbloom.com/v1/health.

The companion app's viewer side (phones catching, the shop) also needs `VIEWER_PASS_SECRET`, the same long random
text the sign-in helper has (`npx wrangler secret put VIEWER_PASS_SECRET` here and in `integrations/signin-helper`).
The helper imports `../../signin-helper/pass.js`, so that folder has to be next to this one when it deploys.

### 3. Upload the pages

When both changed, put the helper live first: the pages work with an older helper, but only hand out a code.

```
python integrations/twitch-extension/tools/pack.py
```

Upload `dist/sprigcast-extension.zip` under Files → Upload Version, then Move to Hosted Test and try it on your
own channel. When it works, fill in the listing (icons, screenshots, terms and privacy links on slothbloom.com) and
Submit for Review. Twitch's review takes about 8 to 14 days, and a channel must be live with it during review.

## Bits (Catch and Acorn Toss)

On Twitch, catching is paid: channel points (the streamer's Critter Catch rewards, listed under the
Catch button) or Bits. Leaves (Chat Bot points) still pay for chat commands on every platform and,
if the streamer leaves "Pay with Leaves" on, for Acorn Toss throws. Requests and memes stay
Leaves only, because a streamer can say no to them and Bits can't be handed back.

The helper checks every purchase receipt with the extension secret (topic `bits_transaction_receipt`,
the viewer's own id, a known product), plays it once (the transaction id is kept so a receipt can't be
reused) and drops any `bits` number a viewer's page sends by itself. Nothing bought with Bits is lost: a Bits
Basket with no critter out, and any Bits purchase that can't play (Acorn Toss isn't on, SprigCast isn't live),
waits in the viewer's Pouch (src/sprigcast/acorn_extras.py, kept on the streamer's PC) and is thrown from there.
Each viewer's Pouch, medals and Stamp Card reach their own extension through /v1/points ("acorn", one storage key
a viewer).

Turn it on in the developer console (once):

1. Monetization tab: finish Bits onboarding (not needed when the channel is Affiliate or Partner).
2. Version settings > Monetization: turn on "Bits enabled".
3. Add these products (SKU, Bits), "In Development" on until Twitch reviews the version:
   `catch-25` 25, `catch-50` 50, `catch-100` 100, `catch-250` 250, `catch-500` 500,
   `throw-10` 10, `throw-25` 25, `throw-50` 50, `throw-100` 100, `throw-250` 250, `throw-500` 500,
   `throw-1000` 1000. The throw products also pay for Acorn Toss's specials and a missed stamp on the Stamp Card.
   `snap-25` 25, `snap-50` 50, `snap-100` 100, `snap-250` 250, `snap-500` 500 pay for Critter Memes' Snap the
   Streamer (its Snap Price On Twitch setting picks one). A snap that isn't shown is saved for the viewer.

   For games' boosts (below): `boost-25` 25, `boost-50` 50, `boost-100` 100, `boost-250` 250, `boost-500` 500.

A purchase in a test version is a real one (the user's test, 2026-12-26: Twitch asked them to buy Bits), so
test the whole path once with the smallest product, `throw-10`.

### Boosts (Bits in games)

A game can offer named boosts for Bits (a hint in Word Bloom, a cast in Pond Cast). Twitch's rules for Bits in
extensions decide what a boost may be: a known, named thing that happens now. Never a bet, a prize draw, better
odds, or something the streamer or a viewer wrote. Buttons say "Use Bits", never buy, pay or spend.

A game's part: list its boosts in its extension view, `"boosts": [[id, label, Bits]]` (Bits one of 25, 50, 100, 250,
500), and play them in `extension_boost(key, name, id) -> (played, what to tell the viewer)`. The panel sends
`{"kind": "boost", "part": "<the game's kind>", "id"}`; the game's kind must be in `BOOST_PARTS` (worker.js and
`sprigcast.extension_perks`). A boost that can't be played (returns `False`, the game isn't on, SprigCast isn't
live) is saved in the viewer's Pouch as `boost:<kind>:<id>` and used later from the same row with no more Bits.

## Fish Dex (Pond Cast)

You > Fish shows the viewer's own Fishing Book: which of Pond Cast's fish they caught and their longest catch.
`tools/pack.py` puts the list (`fish.json`), the real fish's facts (`fish-facts.json`) and a 96 px picture of each
(`fish/<number>.webp`) in the zip; SprigCast sends each Twitch viewer's own Dex to the helper (about 110 bytes: the
caught numbers as hex, how many, their longest), which shows it to that viewer only. Other viewers' books are by
chat command (`!dex @name`).

## Subscribers

Subscribers get part of the Chat Bot points they use in the extension back: 10%, 20% or 30% by tier (Tools >
Twitch Extension > Subscriber Perks). SprigCast asks Twitch who is subscribed with the streamer's own sign-in
(`channel:read:subscriptions`), once per viewer every ten minutes and only for viewers who just did something; the
panel is never trusted with it. For the panel to word its line for a subscriber, turn on "Subscriber support
enabled" under Version settings > Monetization (optional: without it every viewer reads the general line).

## Tests

```
cd integrations/twitch-extension/worker && node --test
PYTHONPATH=src python -m pytest tests/test_extension_link.py tests/test_chat_walkers.py tests/test_chat_bot.py
```
