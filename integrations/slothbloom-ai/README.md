# SlothBloom AI

A small Cloudflare Worker at **https://ai.slothbloom.com**: Tools > AI's paid choice in SprigCast. It checks a member's
pass, counts the question against their month, asks Claude Haiku 5.5 with SlothBloom's own key and hands back the words.

| Call | What | Answer |
| --- | --- | --- |
| `POST /v1/ask` | `{"kind": "reply" or "summary" or "notes", "system", "text", "max_words"}` | `{"text", "declined", "left", "renews"}` |
| `GET /v1/usage` | | `{"left", "limits", "renews", "paused"}` |
| `GET /join` | | goes to `JOIN_URL`, the memberships page |
| `GET /v1/health` | | `{"ok": true}` |

`/v1/ask` and `/v1/usage` need `authorization: Bearer <pass>`. The sign-in helper makes the pass from the member's
Discord roles (`../signin-helper/pass.js`), it lasts a day, and it must hold the feature `ai`.

Errors: `no_pass` 401, `not_a_member` 403, `used_up` 429 (with `kind` and `renews`), `slow_down` 429, `paused` 503,
`not_set_up` 503, `busy` 502, `bad_request` 400.

## What keeps the bill small

- **Each member, each month:** 5,000 replies, 200 summaries, 400 memory notes (`limits.js`), and never more than $1.50
  whatever they send.
- **Everyone together:** `SPEND_CEILING_USD` (25) a month, worked out from the tokens Claude reports. Past it everyone is
  told it's paused until the 1st. A missing or broken value also means paused. Questions already on their way when it's
  reached still finish, so it can end a few cents over. Set the same limit in the Anthropic console too.
- **Each question:** at most 8,000 characters of chat, 4,000 of instructions, a short answer, thinking off.
- A question Claude couldn't answer is handed back to the member.
- 20 questions a minute for each member.

It's on Cloudflare's free plan, which never bills: 100,000 Worker calls and 100,000 D1 writes a day, shared with the
website and the other Workers. A question is one call and three writes. Waiting for Claude isn't processor time.

## What it keeps

One row per member and month (Discord user id, counts, cost) and one total per month. Chat words and viewers' names are
never stored or logged; the log has only the status Claude answered with.

It calls Claude's API with `fetch` and not the Anthropic SDK, like the other Workers here: no packages, so a deploy
needs no install.

## Deploy (once)

Needs the Cloudflare account that has slothbloom.com, Node, an Anthropic API key made for this Worker only, and the
`PASS_SECRET` the sign-in helper has. From this folder, with `../signin-helper` beside it (it uses its `pass.js`):

```
npx wrangler d1 create sprigcast-ai
```

Put the id it prints into `wrangler.toml` (`database_id`). Then:

```
npx wrangler d1 execute sprigcast-ai --remote --file schema.sql
npx wrangler deploy
npx wrangler secret put ANTHROPIC_API_KEY
npx wrangler secret put PASS_SECRET
```

Check it: https://ai.slothbloom.com/v1/health shows `{"ok":true}`. Until both secrets are in, the rest says
`not_set_up`.

## Tests

`npm test` (Node 22.13 or newer, no Cloudflare and no Claude): the SQL runs on a real SQLite in memory.
