# SprigCast accounts (account.slothbloom.com)

Optional accounts for streamers (user 2026-12-30). SprigCast works the same without one. An account gives:

- a profile: display name and picture (from a linked sign-in, or uploaded; shown only to the streamer),
- several linked sign-ins: Twitch, YouTube, Kick, TikTok, Discord,
- the safety net: settings backups (newest 3, at most 256 KB each, gzip), restored by signing in,
- optional two-step sign-in with an authenticator app, and recovery codes,
- Download My Data, Delete Account, Sign Out Everywhere.

## What is kept, and how

Everything personal is encrypted (`seal.js`): each account has its own AES-256-GCM key, stored only wrapped with
`DATA_KEY` (a Worker secret, never in the database). The profile, every sign-in, the picture, every backup and the
2FA secret are sealed with it, each bound to its account and field. Sign-ins are found by an HMAC of `place:id`
(`LOOKUP_KEY`), and recovery codes are kept only as HMACs. Never kept: stream keys, platform tokens, AI keys, media,
chat logs, email, birthday. The Worker writes no logs, and Workers Logs are off. Kept in the clear: when the
account was made and last used (a day), backup times and sizes, link and refresh times, picture size. Accounts
unused for 2 years are deleted by the daily cron. Shown names and pictures not refreshed by a sign-in in 30 days
are wiped by the daily cron (YouTube API policy III.E.4, the same for every place).

Uploaded pictures: the app squares, shrinks (≤ 256 × 256) and re-encodes them first, which drops EXIF/GPS. The
Worker checks again (`picture.js`): PNG, JPEG or WebP only, ≤ 100 KB, no EXIF/XMP/text chunks, type read from the
bytes. Served only to the signed-in account.

## Signing in

1. The app signs in with a place as it does today. For an account it then asks the sign-in helper for an identity
   note: `POST https://signin.slothbloom.com/v1/identity {"service": "twitch"|"youtube"|"kick"|"discord",
   "access_token"}`, or adds `identity=1` to the `/v1/token` sign-in or refresh (TikTok can only do it this way).
   Answer: `{"identity", "identity_expires_in": 600, "place", "name"}`.
2. `POST /v1/session {"identity", "code"?, "create"?}` here.
   - linked: `200 {"session", "session_expires_in", "account"}`
   - not linked: `404 {"error": "no_account"}`: show the create step (with "You must be 13 or older to make an
     account"), then send again with `"create": true` → `201 {..., "created": true}`
   - two-step on: `401 {"error": "code_needed"}` → send again with `"code"` (6 digits, or a recovery code)
3. Keep `session` in the system keychain; send it as `Authorization: Bearer <session>`. It lasts 30 days; `GET
   /v1/me` hands back a new one in the last 7 days (`session` in the answer).

Careful actions (link, unlink, new recovery codes, two-step setup or off, Delete Account) need a two-step code when
two-step is on, or a sign-in in the last 15 minutes when it's off (`401 sign_in_again`: sign in, then repeat).
Sessions end 90 days after the real sign-in, however often they're renewed. Ten wrong codes lock two-step for an
hour (`429 locked`).

Lost a sign-in or the authenticator: `POST /v1/recover {"identity", "code": "<recovery code>"}` with any sign-in.
The code is spent and that sign-in is linked to the account.

## Calls (all JSON unless said; errors are `{"error": "<word>"}`)

| Call | Body | Answer |
| --- | --- | --- |
| `GET /v1/me` | | account (below) |
| `PATCH /v1/me` | `{"name"?, "picture"?: "none" \| "upload" \| <link id>}` | account |
| `DELETE /v1/me` | `{"code"?}` (needed when two-step is on) | `{"deleted": true}` |
| `GET /v1/me/picture` | | the uploaded picture's bytes |
| `PUT /v1/me/picture` | picture bytes (PNG/JPEG/WebP, ≤ 100 KB, ≤ 256 px) | account |
| `DELETE /v1/me/picture` | | account |
| `POST /v1/me/links` | `{"identity"}` | account (`409 linked_elsewhere` if another account has it) |
| `DELETE /v1/me/links/<link id>` | `{"code"?}` | account (`400 last_link` for the last one) |
| `PUT /v1/me/backups` | gzip bytes (≤ 256 KB); headers `x-backup-label` (computer name), `x-backup-blooms`, `x-backup-plugins` | `201 {"id", "made", "size", "label", "blooms", "plugins"}` |
| `GET /v1/me/backups/<id>` | | the gzip bytes |
| `DELETE /v1/me/backups/<id>` | | account |
| `POST /v1/me/two-step/setup` | | `{"secret", "otpauth"}` (show as QR + text) |
| `POST /v1/me/two-step/confirm` | `{"code"}` | `{"two_step": true, "recovery_codes": [10], "session"}` (other sessions end) |
| `POST /v1/me/two-step/off` | `{"code"}` | `{"two_step": false, "session"}` |
| `POST /v1/me/recovery-codes` | `{"code"?}` | `{"recovery_codes": [10]}` (old ones stop working) |
| `POST /v1/me/sign-out-everywhere` | | `{"ok": true}` (every session ends, this one too) |
| `GET /v1/me/export` | | Download My Data JSON (everything opened; picture and backups listed with their download address) |

The account: `{"id", "created", "name", "picture": {"kind": "none"} | {"kind": "upload", "ver"} | {"kind": "link",
"from", "url"}, "has_upload", "links": [{"id", "place", "name", "picture", "linked"}], "backups": [{"id", "made",
"size", "label", "blooms", "plugins"}] (newest first), "stored", "stored_max", "two_step", "recovery_codes_left"}`.

Limits: backups ≤ 256 KB each, one per 10 minutes (`429 too_soon`), three fixed slots (the oldest is replaced), so
an account holds at most 3 × 256 KB + a 100 KB picture; new data is refused (`503 storage_full`) once the database
passes 400 MB of D1's free 500 MB; 10 linked sign-ins; 60 calls a minute and 3 new accounts a minute per address; 5
code tries a minute per account and per address. The app backs up after a change, at most every 10 minutes, and never while live or recording.

## Deploy (Cypress, on the user's word)

From this folder, after the sign-in helper's ACCOUNT_PASS_SECRET is set:

    npx wrangler d1 create sprigcast-account          # put the id in wrangler.toml
    npx wrangler d1 execute sprigcast-account --remote --file schema.sql
    npx wrangler secret put ACCOUNT_PASS_SECRET       # same value as on sprigcast-signin
    npx wrangler secret put SESSION_KEY               # 48+ random characters
    npx wrangler secret put DATA_KEY                  # 32 random bytes, base64. Never change it
    npx wrangler secret put LOOKUP_KEY                # 48+ random characters; never change it
    npx wrangler deploy

Keep a copy of DATA_KEY and LOOKUP_KEY in the user's own password manager, never in the repo, project files or
chat. Then deploy the sign-in helper (`../signin-helper`) with its own `ACCOUNT_PASS_SECRET`. Losing `DATA_KEY` or
`LOOKUP_KEY` makes every account unreadable; changing `SESSION_KEY` only signs everyone out.

Tests: `npm test` (= `node --test test/*.test.js`; Node 22+, Node's built-in SQLite stands in for D1).
