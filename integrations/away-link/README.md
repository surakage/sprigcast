# SprigCast away link (away.slothbloom.com)

The paired phone reaches its PC from anywhere (mobile data, any Wi-Fi), user 2027-01-01, phase 1 of
"Link your phone and PC from anywhere". Both sides connect out to one sleeping room per paired phone, so nothing on
the router changes. At home the phone keeps using the direct link.

The room only forwards. Every relayed frame is sealed end to end (SCA2: ChaCha20-Poly1305, per-connection keys, with a key only the phone and PC hold,
numbered against replay), so the room can't read it and never keeps it. No account is needed: a paired phone is
enough.

## Room ids and tokens

The PC and the phone derive everything from their pairing secret (HKDF-SHA256, salt `sprigcast-away-v1`):

| info | length | use |
|---|---|---|
| `room` | 32 bytes, lowercase hex (64 letters) | the room's name in the URL |
| `pc` | 32 bytes, base64url | the PC's room token |
| `phone` | 32 bytes, base64url | the phone's room token |
| `seal` | 32 bytes | the SCA2 sealing key for relayed frames and alert notes (never sent); SCA2 is specified in `src/sprigcast/control/anywhere.py` |

Tokens go only in `Authorization: Bearer <token>`, never in a URL. The room keeps only their SHA-256. Pairing again
makes a new secret, so a new room. The old one ends by itself after 14 days (or the PC drops it).

## Calls

| Call | Who | Answer |
|---|---|---|
| `GET /v1/health` | anyone | `{"ok": true, "push": {"fcm", "apns", "apns_sandbox"}}` (which notification keys are set) |
| `PUT /v1/rooms/<room>` `{"pc_hash", "phone_hash"}` (hex SHA-256 of each token), Bearer pc token | PC, when the Control From Anywhere switch goes on, and at each start | `201` made, `200` renewed; `409 taken` (another PC's room), `400` |
| `DELETE /v1/rooms/<room>`, Bearer pc token | PC, when the phone is removed or signed out | `200`; everything in the room goes at once |
| `GET /v1/rooms/<room>/pc` (WebSocket), Bearer pc token | PC, while the switch is on | `101`; `403` wrong token, `404 no_room` (make it again) |
| `GET /v1/rooms/<room>/phone` (WebSocket), Bearer phone token | phone, only while the app is open | `101`; `403`, `404` |

At most 30 of these a minute from one address (`429 slow_down`).

## Over the socket

- **Binary frames** are relayed frames: PC → every phone socket, phone → the PC. At most 128 KB each (bigger closes
  with 1009). The room never reads them.
- **Text `ping`** gets `pong` without waking the room. **The PC must ping every 30 s**: 150 s without one counts as
  gone.
- **Text JSON** is for the room itself (at most 4 KB):

| From | Message | What happens |
|---|---|---|
| room → PC | `{"t":"hello","phones":n}` on connect, then `{"t":"phones","n":n}` when it changes | send nothing while `n` is 0 |
| room → phone | `{"t":"hello","pc":bool}` on connect, then `{"t":"pc","on":bool}` | the link bar: Anywhere / PC Offline |
| PC → room | `{"t":"live","on":bool}` when going live and ending | kept (written only on a change); PC Offline alerts only go out while live |
| PC → room | `{"t":"alerts","pc_offline":bool,"again_s":60..3600}` each time the link is ready and when Phone Alerts settings change | kept (written only on a change). `pc_offline: false` turns PC Offline off; `again_s` replaces the 5 minutes between two of the same kind (clamped to 60..3600) |
| PC → room | `{"t":"alert","kind","note"}` | a notification, if no phone is open and none of that kind went out in `again_s` (default 5 minutes). `kind`: `frames`, `platform`, `mic_away`, `ends_soon`, `recording`, `needs` (Needs You: each item goes out, with only a 5 s floor; `again_s` doesn't apply). `note`: base64url, at most 2,048 letters, the alert's words sealed with the `seal` key |
| phone → room | `{"t":"push","fcm":"<token>","ios":bool}` or `{"t":"push","apns":"<hex token>","sandbox":bool}` | the phone's notification token (written only on a change); `{"t":"push"}` removes it |

Anything else is ignored. The room closes a socket with `4001` when the same side connects again (at most 2 phone
sockets, 1 PC socket), `4002` when the PC stopped pinging, `4004` when the room is gone, and `4008` after 300 frames
in a row over the speed cap.

Speed caps per socket: the PC 30 frames and 256 KB a second, the phone 10 frames and 64 KB a second, each with a
burst of twice that. Frames past the cap are dropped, so the PC should pace Peek pictures by the phone's own
acknowledgements inside the sealed stream.

## Notifications

Data sent: `{"k": kind, "n": note}`. Android gets a high-priority FCM data message (the app opens the note and
shows the words). iPhone gets the plain text "SprigCast alert" with `mutable-content: 1`, and its notification
service extension replaces it with the opened note. Each expires after 5 minutes.

**PC offline** (`{"k":"pc_offline"}`, no note: the phone writes the words) goes out when the PC's socket closed,
or stopped pinging, while live, and it didn't come back within 60 s. So it arrives 1 to 4 minutes after the PC is
gone. One per stream, and none when the PC's Phone Alerts turned it off. While the PC is connected, one alarm checks its pings every 90 s. When it's gone, the only
alarm left is the room's end.

## Kept

In the room's own storage, a few writes per stream, never per message: the two token hashes, when the room ends
(renewed at most once an hour), whether the PC is live, when the PC left (for the 60 s grace), the phone's
notification token, the PC's Phone Alerts settings, and when each alert kind last went out. No Workers Logs, and the Worker logs nothing.

## Free plan

Incoming WebSocket messages count 1 per 20 requests, and pings answered by the auto-response cost nothing. The limit
that matters is the time the room is awake (about 13,000 GB-s a day, shared by every Durable Object): the PC sends
only while a phone is open, so the room sleeps most of a stream.

## Deploy (Cypress, on the user's own "deploy")

    cd integrations/away-link
    node --test test/*.test.js
    npx wrangler deploy

Notifications need the user's OK for new secrets, each optional:

- `FCM_SERVICE_ACCOUNT`: the Firebase service account JSON (Android, and iPhone if its app uses Firebase).
- `APNS_KEY` (the `.p8` text), `APNS_KEY_ID`, `APNS_TEAM_ID`: for iPhones sent straight to Apple. Make the key
  "Sandbox & Production". If Apple's page offers only one environment, also set `APNS_KEY_SANDBOX` and
  `APNS_KEY_ID_SANDBOX` for Xcode builds. `APNS_TOPIC` in wrangler.toml is the iPhone app's bundle id.

A phone's notification token is forgotten only when Apple or Google says it is no longer good (`Unregistered`,
`BadDeviceToken`, `DeviceTokenNotForTopic`, `UNREGISTERED`). Faults of our own key (`BadEnvironmentKeyInToken`,
`ExpiredProviderToken`, ...) keep it.

Without them the link works, and only notifications are off (`/v1/health` says which are on).
