# SprigCast guest link

A small Cloudflare Worker at **https://guest.slothbloom.com** that brings one guest's camera and mic into a
stream from a plain link, **free**: the picture and sound go straight between the guest's browser and the
streamer's SprigCast (WebRTC, peer to peer). The Worker only passes the few short messages the two need to
find each other.

1. SprigCast asks for a room: `POST /v1/rooms` gives `{room, key, guest_url, host_url}`
   (`src/sprigcast/app/guest.py`).
2. The streamer sends the guest `https://guest.slothbloom.com/g/<room>`. The guest opens it, types a name and
   allows camera and mic.
3. SprigCast adds a web page leaf showing `https://guest.slothbloom.com/h#<room>.<key>` (the key stays in the
   fragment, so it's never sent in a request line). That page proves the key over its WebSocket.
4. When both are there the room says `ready`; the guest makes the offer, the host page answers, and ICE
   candidates pass through until they connect directly. Only `offer`, `answer` and `ice` are passed on.
5. SprigCast reads the call's state with `GET /v1/rooms/<room>` (header `x-host-key`) and shows it in its own
   window, so nothing but the guest's picture is ever on stream. `DELETE /v1/rooms/<room>` ends the link;
   SprigCast removes the leaf at the same time. A link ends by itself after 12 hours.

**Asked to join** (SprigCast Beta 0.6 on, rooms made with `POST /v1/rooms?ask=1`): a guest who opens the link only
knocks. SprigCast's Guest Link card (Tools → Guest Link) shows "<name> wants to join" with **Let In** and
**Turn Away** (`POST /v1/rooms/<room>/admit` or `/refuse`, header `x-host-key`). Until then nothing of the call
is passed on. The guest let in gets a pass for that link (kept in the tab), so a reload or a dropped connection
comes straight back in; anyone else still knocks. Rooms made without `ask=1` (older SprigCast) let the guest in
at once, as before.

**Turns off when idle**: an asking room with nobody on it for 60 seconds (`IDLE_MS`, from when it's made or since
the guest left) ends itself, so a link the streamer forgot doesn't stay open. A guest on the link (or knocking)
keeps it on. For ten minutes after, `GET /v1/rooms/<room>` answers `404 {"error": "ended", "why": "idle"}` and
the guest page says the link turned off because nobody joined.

**For SprigCast's log** (2026-12-15): `GET /v1/rooms/<room>` also says `host` (SprigCast's guest leaf has its page
on the link; a call can't start without it), `device` (the guest's kind of device and browser, e.g. "Android,
Chrome") and `detail` (from the host page: how the call connected, e.g. "connected: host/srflx udp, 40 ms; pc host 2
srflx 1; guest host 1 srflx 1", or what each side could offer when it failed). Candidate kinds and protocol only,
never addresses; both are cut short and stripped to plain letters. SprigCast logs each once, when it changes.

**Phone rooms** (2026-12-20, the paired SprigCast phone app's camera from anywhere, not only home Wi-Fi):
SprigCast makes the room itself from ids it derives from the phone's pairing secret:
`POST /v1/phone-rooms {id, hostKey, passHash}`. `id` is 16 base64url letters, `hostKey` 32-128 base64url letters,
`passHash` the lowercase hex SHA-256 of the phone's pass (as text). It answers `{room, stun, life_s, renewed}`.
Asking again with the same `hostKey` renews it (and takes a new `passHash`); another key gets `409`.
- While SprigCast's switch is on it keeps one **watch** socket: `wss /v1/room/<id>?role=watch`, then
  `{"type":"key","key":<hostKey>}` as its first message (the key is never in the URL). A new watch replaces the old
  one. It hears only `hello` and `{"type":"knock","name"}` when the phone is in (or already waiting when it
  connects); it can't send anything on.
- The phone joins with `role=guest` and sends `{"type":"name","name","pass","device"}`. The right pass is in at
  once (`admitted`, no Let In); a wrong one is told to pair again and closed (4403).
- SprigCast's host page then joins as `role=host` with the key, as for any guest link, and the call runs.
- No idle-off. The room ends 14 days (`PHONE_LIFE_MS`) after SprigCast was last on it (renewed at most once an
  hour), or on `DELETE /v1/rooms/<id>`. Only the pass's hash is kept. `GET /v1/rooms/<id>` adds `kind: "phone"`
  and `watch`.

**No TURN relay, on purpose** (it costs money): on a network that blocks direct calls (some work, school and
phone networks) the call can't connect. After 20 seconds, or as soon as the browser gives up, the guest sees
"Couldn't connect: this network blocks direct calls." with tips (another network, VPN off, phone hotspot), and
SprigCast says the same to the streamer. The only outside help is Cloudflare's free public STUN server
(`stun:stun.cloudflare.com:3478`).

Light: one small object per link that sleeps between messages (hibernation), keep-alive `ping` answered without
waking it. It keeps no pictures, sound or call content. The IP is read only for the rate limit (20 new links or
guest joins a minute per address). Cost: Workers' free plan (Durable Objects with SQLite storage are included).

## Deploy (once)

Needs the Cloudflare account that has slothbloom.com and Node.

```
cd integrations\guest-link
npx wrangler login
npx wrangler deploy
```

No secrets to add. Check it: https://guest.slothbloom.com/v1/health shows `{"ok":true}`.

## Test

```
node --test test/*.test.js
```
