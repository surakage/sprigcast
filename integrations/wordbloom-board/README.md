# SprigCast Word Bloom global board

A small Cloudflare Worker at **https://wordbloom.slothbloom.com** that keeps Word Bloom's global board: one board
across every streamer's channel, never reset, one row per viewer holding only their **single best round score**
(not summed). SprigCast sends each finished round; the Worker checks it and keeps each viewer's best.

| Call | Body / query | Answer |
| --- | --- | --- |
| `POST /wordbloom/round` | `{"channel": "twitch:<login>", "level": 7, "letters": "tnalpse", "players": [{"key": "twitch:<user id>", "name": "Shown name", "words": ["plant", "ants"]}]}` | `{"ok": true, "counted": 3}`; `{"ok": false, "error": ...}` (200 for a round that simply doesn't count, 400 for a bad one, 429 for a round sooner than 20 s after the last from that channel) |
| `GET /wordbloom/top?n=50` | `n` 1 to 100 | `[{"name", "place", "score", "at"}]`, best first (ties: who got there first). Kept 60 s at the edge |
| `POST /wordbloom/hide` | `{"key": "twitch:<user id>"}`, or with `"hidden": false` to show again | `{"ok": true, "hidden": true}` |
| `GET /v1/health` | | `{"ok": true}` |

Keys are `twitch:<user id>`, `youtube:<channel id>` or `kick:<user id>`; `place` in the answer is that platform.
`letters` are the round's letters in any order; `words` are the words that viewer found (any score sent is ignored).

## How it stays fair

SprigCast is open source, so it can't hold a secret, and anyone could call the Worker. So nothing sent is believed:

- every word must be spelled from the round's letters and be in the game's own word list
  (`src/sprigcast/store/assets/word_bloom/words.txt.gz`, bundled into the Worker as it is);
- the score is worked out again with the game's rule: a Leaf per letter, the bloom word (all the letters) double;
- the level must have that many letters (5 at first, up to 8), at most 40 words a viewer;
- a round needs **3 players or more** who found something;
- one round per channel every 20 seconds, and 20 calls a minute per address.

It keeps only a viewer's platform id, shown name, best score and when, plus each channel's last round time. No chat,
no IPs (the IP is read only for the rate limit). Cost: free (Workers free plan; D1 free tier is 5 million reads
and 100,000 writes a day, a round is one write per viewer).

## Deploy (once)

Needs the Cloudflare account that has slothbloom.com, Node, and the word list on main (Word Bloom, PR 2109).

```
cd integrations\wordbloom-board
npx wrangler d1 create sprigcast-wordbloom
```

Paste the `database_id` it prints into `wrangler.toml` (replacing `PASTE-DATABASE-ID-HERE`), then:

```
npx wrangler d1 execute sprigcast-wordbloom --remote --file schema.sql
npx wrangler deploy
```

Check it: https://wordbloom.slothbloom.com/v1/health shows `{"ok":true}`.

## Tests

`npm test` (Node only, no Cloudflare): the round checks in `board.js`.
