# SprigCast sign-in helper

A small Cloudflare Worker at **https://signin.slothbloom.com** that finishes YouTube and Kick sign-ins for
SprigCast, so the client secrets live only here and never inside the app or this repo.

What it does: SprigCast signs you in through your browser with PKCE. The browser comes back to SprigCast
on your PC with a one-time code. SprigCast sends that code (plus its PKCE verifier) here, and the Worker
adds the secret, asks Google or Kick for a token, and hands back only the access token. SprigCast reads
your stream key with it and throws it away.

Stream details (title, category, thumbnail) stays signed in: its sign-in sends `keep=1`, so the refresh token
comes back too, and later it posts `grant_type=refresh_token` with that token to get a new access token. The
Worker still keeps nothing; the tokens live in Windows Credential Manager on the streamer's PC.

It refuses anything that isn't SprigCast's own sign-in: only `youtube` or `kick`, and only with the
redirect back to the PC (`http://127.0.0.1:<port>/callback` for YouTube, exactly
`http://localhost:51587/callback` for Kick). It stores nothing and logs no codes or tokens. It reads the IP
only to allow at most 10 sign-ins a minute from one address.

It also serves SprigCast's public pages, which Google's verification needs on our own domain (`pages.js`):

- https://signin.slothbloom.com/ : the home page (what SprigCast is and what it does with YouTube)
- https://signin.slothbloom.com/privacy : the privacy policy
- https://signin.slothbloom.com/terms : the terms

Keep them true to the app: if SprigCast starts using YouTube (or Kick or Twitch) for something new, update
`pages.js` and its date, deploy, and tell Google about the change in the console.

It's separate from the website and the report inbox, so deploying one never touches the others.
Cost: free (Workers' free plan).

## Deploy (once)

Needs the Cloudflare account that has slothbloom.com, and Node (already on the PC).

```
cd integrations\signin-helper
npx wrangler login
npx wrangler deploy
npx wrangler secret put YOUTUBE_CLIENT_SECRET
npx wrangler secret put KICK_CLIENT_SECRET
npx wrangler secret put TIKTOK_CLIENT_SECRET
```

Each `secret put` asks for the value: paste it (the Google one starts with `GOCSPX-`, Kick's is the long
one from kick.com/settings/developer). Secrets are kept encrypted by Cloudflare and never show again.

Check it: https://signin.slothbloom.com/v1/health shows `{"ok":true}`.

## Changing it

`npm test` runs the tests (Node 20+). `npx wrangler deploy` again after a change. To swap a secret
(after rotating it in Google Cloud or Kick), run its `secret put` again. The Client IDs are public and sit in
`wrangler.toml` and in `src/sprigcast/output/service_signin.py`. SprigCast sends to `HELPER_URL` there
(`SPRIGCAST_SIGNIN_URL` overrides it for testing).

## SlothBloom membership (paid extras)

SprigCast stays free. The extras that cost SlothBloom money to run (SlothBloom AI, Harvest) are monthly Ko-fi
tiers. Each tier gives a role in the SprigCast Discord (Ko-fi's own bot adds it, and takes it back when the
membership ends or a payment fails). SprigCast signs in with Discord, then asks this Worker what the roles unlock:

- `POST /v1/token` with `service=discord` swaps the Discord sign-in code like the others (only
  `http://127.0.0.1:51588/callback`, the address registered in the Discord app). `keep=1` keeps the refresh token.
- `POST /v1/membership` with `access_token=<Discord token>` reads the member's roles in the SprigCast Discord
  (`DISCORD_GUILD_ID`), maps them with `MEMBER_ROLES` to features (`ai`, `harvest`, `harvest_plus`; Plus includes
  Harvest) and answers `{member, features, pass, expires_in}`. Not in the server: `{member: false, join: <invite>}`.
- The `pass` (see `pass.js`) is signed with `PASS_SECRET` and lasts a day, so a lapsed tier stops within a day. The
  SlothBloom AI and Harvest Workers check it with `readPass` and the same secret; they never call Discord.

Nothing is stored: Ko-fi and Discord stay the only record of who pays.

Set up (once, after the "SprigCast" Discord app exists with redirect `http://127.0.0.1:51588/callback` and scopes
`identify guilds.members.read`):

```
npx wrangler secret put DISCORD_CLIENT_SECRET
npx wrangler secret put PASS_SECRET
```

Then put the app's Client ID in `DISCORD_CLIENT_ID` and the tier role ids in `MEMBER_ROLES` in `wrangler.toml`, for
example `MEMBER_ROLES = '{"1234": ["ai"], "5678": ["harvest"], "9012": ["harvest_plus"]}'`, and deploy. Until then
both endpoints answer `not_set_up`.
