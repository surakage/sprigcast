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
- the level must have that many letters (5 at first, up to 8);
- a round needs **3 players or more** who found something, and can't have more finds than a real level
  (16 different words at most, a word shared by 3 viewers at most, 24 viewers who found something at most);
- one round per channel every 20 seconds, and 10 rounds or hides a minute per address.

## Cost and leaks

The account is on Cloudflare's **free plan**, which never bills: past a daily limit, calls just fail until the next
day. The limits that matter are shared with the other Workers (the website included): 100,000 Worker calls a day,
and D1's 100,000 writes a day. So the Worker keeps both small, also against someone calling it on purpose:

- a body over 64 KB is refused before it's read;
- the top list is one D1 read a minute per data center, whatever `n` is asked;
- a round writes one row for the channel and only the viewers who beat their own best;
- a made-up round is refused before any write (see above), and one address can send 10 a minute.

Nothing grows in memory: the word list is read once per Worker start and nothing else is kept between calls.

It keeps only a viewer's platform id, shown name, best score and when, plus each channel's last round time. No chat,
no IPs (the IP is read only for the rate limit). Cost: free (Workers free plan; D1 free tier is 5 million reads
and 100,000 writes a day, a round is one write per viewer).

## Deploy (once)

Needs the Cloudflare account that has slothbloom.com, Node, and the word list on main (Word Bloom, PR 2109).

The database `sprigcast-wordbloom` was made on 2026-12-19 (its id is in `wrangler.toml`). Then:

```
cd integrations\wordbloom-board
npx wrangler d1 execute sprigcast-wordbloom --remote --file schema.sql
npx wrangler deploy
```

Check it: https://wordbloom.slothbloom.com/v1/health shows `{"ok":true}`.

## Tests

`npm test` (Node only, no Cloudflare): the round checks in `board.js`.
