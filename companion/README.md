# SprigCast Companion

The phone app for SprigCast (Android and iPhone, Flutter). It has two sides:

- **I Stream**, the streamer's side, links to SprigCast on your own computer. No SprigCast account is needed.
- **I Watch**, the viewer's side, signs in with Twitch or Kick and reads that viewer's critters, items and points through
  the channel helper ([integrations/twitch-extension](../integrations/twitch-extension/README.md)). Switch > This App >
  Delete My Data deletes them.

| Tab | What it does |
| --- | --- |
| Live | Go Live and Record, how each place is doing, which bloom is on air (tap to switch), Clip, Marker and My Buttons |
| Chat | Twitch, YouTube and Kick chat in one list, filter by place, reply to All or one place |
| Camera | the phone's camera and mic into a Phone Camera leaf |
| Screen | the phone's screen into a Phone Screen leaf over Wi-Fi |

## Pairing

In SprigCast open **Tools → Phone Companion** and scan the QR code (or type the PC address and the 6-digit code it shows).
The code is used once: the phone gets its own key, kept in the phone's secure storage (Android Keystore / iOS
Keychain), and signs in with it on every connect without ever sending it (the same challenge answer as the Control
API's password). **Remove** next to the phone in Settings → Connections cuts it off at once; the app then asks to pair
again.

## How it's built

- `lib/api/client.dart`: one WebSocket to the Control API (`ws://<PC>:<port>/sprigcast`), API 1, reconnects by itself.
- `lib/api/model.dart`: what the screens show, kept current from events (`chat`, `output`, `bloom`); the only timer is
  a 5-second health check while live.
- `lib/ui/`: Night Canopy look (`theme.dart`), Nunito, pink only for Live and Recording, grey for picks.
- Uses the API names in `docs/control-api.md` and the phone chat names (`chat.received`, `chat.deleted`,
  `chat.cleared`, `chat.recent`, `chat.send`).

## Working on it

```
cd companion
flutter pub get
flutter test
flutter run            # with a phone plugged in, or an emulator
```

Release builds read `android/key.properties` (storeFile, storePassword, keyAlias, keyPassword; never committed).
On GitHub the workflow writes it from the `COMPANION_KEYSTORE` (base64), `COMPANION_KEYSTORE_PASSWORD`,
`COMPANION_KEY_ALIAS` and `COMPANION_KEY_PASSWORD` secrets. Every update must be signed with the same key.
