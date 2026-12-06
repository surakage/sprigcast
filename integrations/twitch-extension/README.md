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
- **Dex**: their own Critter Catch Field Journal (after they press Share My Twitch ID).
- **Boards**: this month's Critter Catch, Fan Crown, Roll Call and First Five leaderboards, one sub-tab each.

It wears SprigCast V1's look (Night Canopy colours, titled cards, raised pills, a pearl pick, Nunito, gold for
channel points). Only the tabs for plugins the streamer has added show. Nothing is sent while the streamer is off air.

```
frontend/   the pages Twitch hosts (zipped by tools/pack.py with the critter art)
worker/     the small helper at https://extension.slothbloom.com (Cloudflare Worker, free plan)
tools/      pack.py: makes dist/sprigcast-extension.zip to upload to Twitch
```

## How the pieces talk

1. The streamer installs the extension on Twitch. Its setup page shows a 6-letter code (it lasts 10 minutes).
2. In SprigCast: Chat Walkers settings → Twitch Extension → type the code → Connect. SprigCast gets a key for
   that channel, kept like the streamer's other keys.
3. While live, SprigCast sends what changed every 5 s (which plugins are on and the boards, at most 4 KB, plus
   the Twitch viewers' Field Journals), and collects walker picks every 10 s.
4. The helper keeps the latest of each per channel and passes the boards on to viewers through Twitch (at most
   once a second). A channel that sends nothing for 30 days is deleted. No IP addresses are stored.

## Setting it up (once, by the SlothBloom account)

### 1. Make the extension on Twitch

At https://dev.twitch.tv/console/extensions → Create Extension, named **SprigCast**:

- Types: **Panel** and **Video - Fullscreen**. Panel height 500.
- Asset hosting: Panel `panel.html`, Video overlay `video_overlay.html`, Config `config.html`, Live config empty.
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

### 3. Upload the pages

```
python integrations/twitch-extension/tools/pack.py
```

Upload `dist/sprigcast-extension.zip` under Files → Upload Version, then Move to Hosted Test and try it on your
own channel. When it works, fill in the listing (icons, screenshots, terms and privacy links on slothbloom.com) and
Submit for Review. Twitch's review takes about 8 to 14 days, and a channel must be live with it during review.

## Tests

```
cd integrations/twitch-extension/worker && node --test
PYTHONPATH=src python -m pytest tests/test_extension_link.py tests/test_chat_walkers.py
```
