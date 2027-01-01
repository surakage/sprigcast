// One connection to SprigCast's Control API (ws://<PC>:<port>/sprigcast) speaking API 1: pair once with a code, then
// sign in with the phone's own key on every connect. Reconnects by itself (SprigCast restarts, Wi-Fi drops).
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'anywhere.dart';
import 'pairing.dart';
import '../i18n.dart';

/// [needsWifi]: the phone is on mobile data or no network, so the home PC can't be reached; the link waits for Wi-Fi
/// with a cheap network look every 20 s (no socket) instead of retrying (user 2026-12-17: on the road the "Can't reach
/// SprigCast" warning made no sense).
/// [noAnswer]: linking a new PC got no answer from it; [SprigCastClient.why] says what was found.
enum Link { connecting, connected, reconnecting, unpaired, codeExpired, needsWifi, noAnswer }

/// Why SprigCast can't be reached, as far as the phone can tell. [closed]: the PC is on this network but SprigCast
/// doesn't answer there. [elsewhere]: this phone is on another network than the PC. [offWifi]: on mobile data or no
/// network. [blocked]: the iPhone's Local Network switch is off for this app. Through the away room (Control From
/// Anywhere): [pcOffline] the room is there but the PC isn't in it; [anywhereOff] the PC has no room for this phone
/// (the switch is off on the PC).
enum Why { unknown, closed, refused, elsewhere, offWifi, blocked, pcOffline, anywhereOff }

class ApiError implements Exception {
  ApiError(this.code, this.message, [this.extra = const {}]);
  final String code;
  final String message;
  final Map<String, dynamic> extra;
  @override
  String toString() => message;
}

class ApiEvent {
  ApiEvent(this.name, this.data);
  final String name;
  final Map<String, dynamic> data;
}

/// What the app keeps between runs (in the phone's secure storage).
class Pairing {
  const Pairing({required this.host, required this.port, required this.key, this.pcId = ''});
  final String host;
  final int port;
  final String key;

  /// The PC's own id (phone.cameras' pcId, also in its mDNS advert): finds it again after its address changes.
  final String pcId;
}

/// A phone that lost its Wi-Fi (or a PC that went to sleep) says no goodbye: the socket looks open for minutes. Pings
/// notice within half a minute.
const pingEvery = Duration(seconds: 15);

WebSocketChannel _awayDial(Uri uri, Map<String, String> headers) =>
    IOWebSocketChannel.connect(uri, headers: headers, pingInterval: pingEvery);

WebSocketChannel _dial(Uri uri) =>
    kIsWeb ? WebSocketChannel.connect(uri) : IOWebSocketChannel.connect(uri, pingInterval: pingEvery);

typedef SocketMaker = WebSocketChannel Function(Uri uri);

class SprigCastClient {
  SprigCastClient({
    required this.host,
    required this.port,
    this.key,
    this.code,
    required this.events,
    this.onKey,
    SocketMaker? socket,
  }) : _socket = socket ?? _dial;

  String host;
  int port;
  String? key;
  String? code;

  /// Looks for the PC on the home network when its saved address keeps failing (PcFinder); null: don't look.
  Future<({String host, int port, int? phonePort})?> Function()? refind;

  /// The PC was found at a new address (kept for next time; phone leaves move with it).
  void Function(String host, int port, int? phonePort)? onMoved;
  bool _finding = false;

  /// Android: try the USB cable first (SprigCast runs `adb reverse` for its ports, Root PR 1617, so the PC answers on
  /// the phone's own 127.0.0.1 at the same port). A loopback try with no cable is refused at once, so it costs
  /// nothing; the home address comes right after.
  bool usbFirst = false;

  /// Connected over the USB cable now; phone leaves go the same way.
  bool viaUsb = false;
  bool _usbNow = true; // this round still starts with the cable
  bool _tryingUsb = false;
  bool _up = false;
  DateTime _usbAsked = DateTime(2000); // one move-over a minute at most: no loop when the cable is another phone's

  static const usbHost = '127.0.0.1';

  /// The app is out of sight (Android cuts a background app's network a few seconds after it leaves the screen, so
  /// trying again then only fails) ...
  bool Function() outOfSight = () => false;

  /// ... unless something still needs the link while away (a screen or camera share runs in a foreground service,
  /// which keeps the network).
  bool Function() keepTrying = () => false;

  /// A lost link waits for the app to come back instead of trying again in the background.
  bool held = false;

  /// Whether the phone is on a network the PC can be on (not mobile data, not none). Null: always try. A home PC
  /// can't be reached over mobile data, so trying there only fails (S26 log 2026-12-11: 236 tries while live outside).
  Future<bool> Function()? homeNetwork;

  /// Whether the phone's own address is on the PC's home network (near.dart). True counts as home whatever
  /// [homeNetwork] says: a VPN, or a Wi-Fi without internet, reads as mobile data or nothing there.
  Future<bool> Function(String host)? nearPc;

  /// iPhone: whether iOS keeps the app off the home network (PcFinder.blocked).
  Future<bool> Function(String host, int port)? blocked;

  /// What the last failed try found.
  Why why = Why.unknown;

  /// Control From Anywhere (the PC's switch for this phone, secret from phone.anywhere): off the home network the link
  /// goes through the away room instead of waiting for Wi-Fi. Null: not on for this phone.
  AwayNames? away;
  String awayServer = 'https://away.slothbloom.com';
  WebSocketChannel Function(Uri, Map<String, String>) awayOpen = _awayDial;

  /// The link runs through the away room now (the app shows "Anywhere"; some Deck keys work only at home).
  bool viaAnywhere = false;
  bool _anywhereNow = false; // this try goes through the room

  /// Trying the PC through the room now (off the home network with Control From Anywhere on).
  bool get tryingAnywhere => _anywhereNow && away != null;
  bool? pcInRoom; // what the room last said about the PC

  /// The room said whether the PC is in it (PC Offline while it isn't).
  void Function(bool here)? onPcHere;

  /// The PC has no room for this phone any more: the app forgets the secret and shows Switched Off.
  void Function()? onAnywhereOff;

  /// Failed tries in a row since the link was last up.
  int get misses => _retry;
  bool _refused = false;

  /// A line for the phone's log (no secrets: only what the link is doing).
  void Function(String line)? note;
  bool _offHome = false;

  /// Event groups and single events to get (API 1 names).
  final List<String> events;

  /// Called once pairing gives the phone its key, so it can be kept.
  final void Function(String key)? onKey;

  final SocketMaker _socket;
  final _events = StreamController<ApiEvent>.broadcast();
  final _link = StreamController<Link>.broadcast();
  final Map<String, Completer<Map<String, dynamic>>> _waiting = {};
  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  Timer? _again;
  int _asked = 0;
  int _retry = 0;
  bool _closed = false;
  bool get closed => _closed;
  Link state = Link.connecting;

  Stream<ApiEvent> get stream => _events.stream;
  Stream<Link> get links => _link.stream;

  void _set(Link next) {
    state = next;
    _link.add(next);
  }

  void connect() {
    if (_closed) return;
    held = false;
    _again?.cancel();
    if ((key == null || key!.isEmpty) && code == null) {
      _set(Link.unpaired);
      return;
    }
    final awayNames = away;
    final viaRoom = _anywhereNow && awayNames != null && code == null;
    _tryingUsb = !viaRoom && usbFirst && _usbNow && code == null;
    _up = false;
    // (the cable's own try says nothing about the home address: with no cable it is always refused)
    final cable = _tryingUsb;
    if (!cable) _refused = false;
    final WebSocketChannel channel;
    if (viaRoom) {
      final base = Uri.parse(awayServer);
      final room = base.replace(
        scheme: base.scheme == 'http' ? 'ws' : 'wss',
        path: '/v1/rooms/${awayNames.room}/phone',
      );
      channel = AwayChannel(awayNames, room, open: awayOpen, pcHere: _pcHere);
    } else {
      channel = _socket(Uri(scheme: 'ws', host: _tryingUsb ? usbHost : host, port: port, path: '/sprigcast'));
    }
    _channel = channel;
    // a failed connect also fails `ready`; nobody else listens to it, so without this every miss is an uncaught error
    channel.ready.then<void>(
      (_) {},
      onError: (Object e) {
        if (viaRoom) {
          // 404: the PC has no room for this phone (Control From Anywhere off); 403: not this phone's room any more
          if ('$e'.contains('404') || '$e'.contains('403')) why = Why.anywhereOff;
          return;
        }
        if (!cable) _refused = '$e'.contains('refused');
      },
    );
    // a connect that hangs (phone just woke, Wi-Fi changing) would never call onDone: give up after 10 s and retry
    // (2 s for the cable: over USB the PC answers at once or not at all)
    _again = Timer(Duration(seconds: _tryingUsb ? 2 : 10), () {
      // through the room with the PC away: keep the room's socket and wait there for the PC (it says when it's back)
      if (viaRoom && pcInRoom == false) return;
      if (_channel == channel && state != Link.connected) {
        _sub?.cancel();
        channel.sink.close();
        _lost(null);
      }
    });
    _sub = channel.stream.listen(
      (raw) {
        try {
          _receive(jsonDecode(raw as String) as Map<String, dynamic>);
        } catch (e) {
          note?.call(
            'link: a message from SprigCast could not be read (${e.runtimeType})',
          ); // one odd line, not the link
        }
      },
      onDone: () {
        if (_channel == channel) _lost(channel.closeCode);
      },
      onError: (_) {},
      cancelOnError: false,
    );
  }

  /// SprigCast says a phone is on the cable (phone.cameras "usb": true) but this link runs over Wi-Fi: move over,
  /// at most once a minute (the cable may be another phone's, or adb reverse not set up yet).
  void preferUsb() {
    if (!usbFirst || viaUsb || state != Link.connected || _closed) return;
    if (DateTime.now().difference(_usbAsked) < const Duration(minutes: 1)) return;
    _usbAsked = DateTime.now();
    final channel = _channel;
    _usbNow = true;
    _sub?.cancel();
    for (final waiting in _waiting.values) {
      waiting.completeError(ApiError('failed', t('Lost the connection to SprigCast.')));
    }
    _waiting.clear();
    channel?.sink.close();
    _channel = null;
    _retry = 0;
    _set(Link.reconnecting);
    connect();
  }

  /// The app opened with a PC linked: a cheap look at the network first, so a phone on mobile data says so at once
  /// instead of after a try that can't work.
  void start() => _tryAgain();

  void _send(Map<String, dynamic> message) => _channel?.sink.add(jsonEncode(message));

  /// Events only one open sheet needs (sound levels, about 15 a second): asked for while it's open, then dropped.
  final Set<String> _also = {};
  void also(String event, bool on) {
    if (!(on ? _also.add(event) : _also.remove(event))) return;
    if (state == Link.connected) {
      _send({
        'events': [...events, ..._also],
      });
    }
  }

  /// Through the room the socket's pings reach only the relay, so a PC that left the room without a word looked
  /// connected (Dew's run C, 2027-01-01: the PC dropped the link about 100 s in, the phone kept showing it live).
  /// While connected from anywhere and nothing has come from the PC for [quietFor], it's asked something small; no
  /// answer in [answerIn] = the link is dropped and made again.
  static Duration quietFor = const Duration(seconds: 20), answerIn = const Duration(seconds: 8);
  DateTime _heard = DateTime.now();
  Timer? _awake;
  bool _checking = false;

  void _watchAway() {
    _awake?.cancel();
    if (!viaAnywhere) return;
    _awake = Timer.periodic(const Duration(seconds: 5), (_) => _checkAway());
  }

  Future<void> _checkAway() async {
    if (_closed || !viaAnywhere || state != Link.connected || _checking) return;
    if (DateTime.now().difference(_heard) < quietFor) return;
    _checking = true;
    final channel = _channel;
    try {
      await ask('app.info').timeout(answerIn);
    } catch (_) {
      if (_channel == channel && state == Link.connected && channel != null) {
        note?.call('link: no answer from the PC through the room in ${answerIn.inSeconds} s, linking again');
        _sub?.cancel();
        channel.sink.close(4000, 'no answer');
        _lost(4000);
      }
    } finally {
      _checking = false;
    }
  }

  void _receive(Map<String, dynamic> message) {
    _heard = DateTime.now();
    if (message['hello'] is Map) {
      final hello = message['hello'] as Map<String, dynamic>;
      final apis = (hello['apis'] as List?) ?? const [0];
      final first = <String, dynamic>{
        'name': 'SprigCast Companion',
        'events': [...events, ..._also],
      };
      if (apis.contains(1)) first['api'] = 1;
      final auth = hello['auth'];
      if (code != null) {
        first['pair'] = code;
      } else if (auth is Map && key != null) {
        first['auth'] = authAnswer(key!, auth['salt'] as String, auth['challenge'] as String);
      }
      _send(first);
    } else if (message['paired'] is Map) {
      key = (message['paired'] as Map)['key'] as String;
      code = null; // used up
      onKey?.call(key!);
    } else if (message['welcome'] is Map) {
      _again?.cancel();
      _retry = 0;
      _up = true;
      viaUsb = _tryingUsb;
      final wasAway = viaAnywhere;
      viaAnywhere = _anywhereNow && _channel is AwayChannel;
      _awayTries = 0;
      if (viaAnywhere != wasAway) note?.call(viaAnywhere ? 'link: connected from anywhere' : 'link: connected at home');
      why = Why.unknown;
      _set(Link.connected);
      _watchAway();
    } else if (message.containsKey('event')) {
      final data = message['data'];
      // API 1 puts fields under data; API 0 keeps them beside "event".
      final fields = data is Map<String, dynamic> ? data : (Map<String, dynamic>.of(message)..remove('event'));
      _events.add(ApiEvent(message['event'] as String, fields));
    } else if (message['id'] != null) {
      final waiting = _waiting.remove(message['id'].toString());
      if (waiting == null) return;
      if (message['ok'] == true) {
        waiting.complete((message['result'] as Map?)?.cast<String, dynamic>() ?? {});
      } else {
        final error = (message['error'] as Map?)?.cast<String, dynamic>() ?? {};
        waiting.completeError(
          ApiError(
            error['code'] as String? ?? 'failed',
            error['message'] as String? ?? t('Something went wrong.'),
            error,
          ),
        );
      }
    }
  }

  void _lost(int? closeCode) {
    _awake?.cancel();
    _sub?.cancel();
    _channel = null;
    for (final waiting in _waiting.values) {
      waiting.completeError(ApiError('failed', t('Lost the connection to SprigCast.')));
    }
    _waiting.clear();
    if (_closed) return;
    // (4009 over the cable: it goes to another PC, which doesn't know this phone. The home address decides)
    final usbMissed = _tryingUsb && !_up && closeCode != 4011;
    viaUsb = false;
    viaAnywhere = false;
    if (_anywhereNow && (closeCode == 4004 || why == Why.anywhereOff)) {
      // the room is gone: Control From Anywhere was turned off on the PC (or this phone removed there)
      note?.call('link: Control From Anywhere is off on the PC');
      away = null;
      _anywhereNow = false;
      why = Why.anywhereOff;
      onAnywhereOff?.call();
    }
    if (usbMissed) {
      // no cable (or no adb on the PC): straight on to the home address, no wait
      _usbNow = false;
      _again?.cancel();
      connect();
      return;
    }
    _usbNow = true; // the next round tries the cable first again
    if (closeCode == 4009) {
      final look = refind;
      if (_up || look == null) return _unpair();
      // refused at sign-in: removed in SprigCast, or the router gave this address to another PC that runs SprigCast.
      // Look for the PC by its id before forgetting it.
      state = Link.reconnecting;
      _again?.cancel();
      look().then(
        (found) {
          if (_closed || _channel != null) return;
          if (found == null || found.host == host && found.port == port) return _unpair();
          note?.call('link: another PC has the saved address now');
          _moveTo(found);
        },
        onError: (_) {
          if (!_closed) _unpair();
        },
      );
      return;
    }
    if (closeCode == 4011) {
      code = null;
      _set(Link.codeExpired);
      return;
    }
    held = outOfSight() && !keepTrying(); // back in sight tries at once (backInSight)
    if (held || homeNetwork == null && nearPc == null) {
      why = Why.unknown;
      _set(Link.reconnecting);
      if (!held) _backOff();
      return;
    }
    // look at the network first, so a phone on mobile data says "needs Wi-Fi" at once instead of "can't reach";
    // the state changes quietly meanwhile (no flash of the warning), and is told once the look answers
    if (state == Link.connected) state = Link.reconnecting;
    _home().then(
      (home) {
        if (_closed || held || _channel != null) return;
        if (home && away != null && code == null && why != Why.closed && (_anywhereNow || _retry >= 1)) {
          return _goAway(); // a Wi-Fi without the PC on it (a café, a friend's): the room too
        }
        if (home) {
          _anywhereNow = false;
          _offHome = false;
          if (code != null && _retry >= 1) {
            code = null; // linking a new PC: two tries, then say what's wrong instead of trying for ever
            _set(Link.noAnswer);
            return;
          }
          _set(Link.reconnecting);
          _backOff();
        } else if (code != null) {
          code = null;
          _set(Link.noAnswer);
        } else {
          _waitForWifi();
        }
      },
      onError: (_) {
        if (_closed || held || _channel != null) return;
        _set(Link.reconnecting);
        _backOff();
      },
    );
  }

  void _unpair() {
    key = null; // removed in SprigCast's Settings
    _set(Link.unpaired);
  }

  void _moveTo(({String host, int port, int? phonePort}) found) {
    host = found.host;
    port = found.port;
    onMoved?.call(host, port, found.phonePort);
    _again?.cancel();
    connect();
  }

  /// Whether the phone is on a network the PC can be on, and [why] it didn't answer.
  Future<bool> _home() async {
    final was = why == Why.blocked && _retry > 0;
    final near = await nearPc?.call(host) ?? false;
    final home = near || (await homeNetwork?.call() ?? true);
    why = !home
        ? Why.offWifi
        : _refused
        ? Why.refused
        : near
        ? Why.closed
        : nearPc == null
        ? Why.unknown
        : Why.elsewhere;
    // asked now and then only (it opens a connection of its own), and the answer stands until the next time
    if (home && !_refused) {
      final now = _retry == 1 || _retry % 10 == 9 ? await blocked?.call(host, port) ?? false : was;
      if (now) why = Why.blocked;
      if (now != was) note?.call('link: Local Network is ${now ? 'off' : 'on again'} for this app');
    }
    return home;
  }

  /// Off the home network with Control From Anywhere on: through the room, with a growing pause between tries.
  void _goAway() {
    if (!_anywhereNow) note?.call('link: away from home, going through Control From Anywhere');
    _anywhereNow = true;
    _offHome = true;
    if (state == Link.needsWifi || state == Link.connected) _set(Link.reconnecting);
    _again?.cancel();
    final wait = [0, 2, 5, 10, 20, 30][_awayTries.clamp(0, 5)];
    _awayTries++;
    _again = Timer(Duration(seconds: wait), () {
      if (!_closed && _channel == null && state != Link.connected) connect();
    });
  }

  int _awayTries = 0;

  void _pcHere(bool here) {
    if (pcInRoom != here) note?.call(here ? 'link: the PC is in the room' : 'link: the PC is not in the room');
    pcInRoom = here;
    onPcHere?.call(here);
    if (!here && state != Link.connected) {
      why = Why.pcOffline;
      _set(Link.reconnecting);
    }
  }

  /// Through the room now, and the home PC answers on this network again: the home link takes over.
  Future<void> tryHome() async {
    if (!viaAnywhere || _closed) return;
    final near = await nearPc?.call(host) ?? false;
    if (!near || !viaAnywhere) return;
    note?.call('link: home again, leaving the room for the home link');
    _anywhereNow = false;
    _channel?.sink.close(1000, 'home');
  }

  /// The saved Control From Anywhere secret is still being read (at app start): off Wi-Fi, the link waits for it
  /// quietly instead of saying Needs Wi-Fi for that moment (Dew, trial 2679: needsWifi then the room, same ms).
  bool awayReading = false;
  bool _wifiHeld = false;

  /// The saved secret was read (or there was none): off Wi-Fi, go through the room, or now wait for Wi-Fi.
  void awayRead() {
    awayReading = false;
    final held = _wifiHeld;
    _wifiHeld = false;
    if (_closed || code != null) return;
    if (held && away != null) {
      note?.call('link: not on Wi-Fi, going through Control From Anywhere with the saved secret');
      return _goAway();
    }
    if (held) return _waitForWifi();
    if (state != Link.needsWifi || away == null) return;
    note?.call('link: Control From Anywhere read back while off Wi-Fi, going through the room now');
    _again?.cancel();
    _goAway();
  }

  void _waitForWifi() {
    if (away != null && code == null) return _goAway();
    if (awayReading && code == null) {
      _wifiHeld = true;
      return;
    }
    if (!_offHome) note?.call('link: not on Wi-Fi, waiting for it before trying SprigCast again');
    _offHome = true;
    if (state != Link.needsWifi) _set(Link.needsWifi);
    _again?.cancel();
    _again = Timer(const Duration(seconds: 20), _tryAgain);
  }

  void _backOff() {
    final wait = Duration(seconds: [1, 2, 4, 8, 15][_retry.clamp(0, 4)]);
    _retry++;
    _again = Timer(wait, _tryAgain);
    // the saved address failed twice: maybe the router gave the PC a new one; look for it by its id
    final look = refind;
    if (_retry >= 2 && look != null && !_finding) {
      _finding = true;
      look().then(
        (found) {
          _finding = false;
          if (found == null || _closed || state == Link.connected) return;
          if (found.host == host && found.port == port) return;
          _sub?.cancel();
          _channel?.sink.close(); // (a try at the old address still waiting)
          _moveTo(found);
        },
        onError: (_) {
          _finding = false;
        },
      );
    }
  }

  /// A line for this phone's away room itself ({"t": "push"}, integrations/away-link): through the away link when it
  /// runs there, else a short visit to the room (the room takes a phone whether its PC is in or not). False when
  /// Control From Anywhere isn't on for this phone or the room wasn't reached.
  Future<bool> tellRoom(Map<String, Object?> message) async {
    final names = away;
    if (names == null) return false;
    final text = jsonEncode(message);
    final now = _channel;
    if (now is AwayChannel && now.toRoom(text)) return true;
    final base = Uri.parse(awayServer);
    final room = base.replace(scheme: base.scheme == 'http' ? 'ws' : 'wss', path: '/v1/rooms/${names.room}/phone');
    WebSocketChannel? visit;
    try {
      visit = awayOpen(room, {'Authorization': 'Bearer ${names.phoneToken}'});
      await visit.ready.timeout(const Duration(seconds: 10));
      visit.sink.add(text);
      await Future<void>.delayed(const Duration(milliseconds: 500)); // the room reads it before the socket goes
      return true;
    } catch (_) {
      return false;
    } finally {
      unawaited(visit?.sink.close(1000).catchError((_) {}));
    }
  }

  /// Ask SprigCast to do something; answers its result or throws [ApiError].
  /// [held]: the streamer held the button (the hold sheet), which an away phone needs for Go Live, End and the like.
  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}, bool held = false]) {
    if (_channel == null || state != Link.connected) {
      return Future.error(ApiError('failed', t('Not connected to SprigCast.')));
    }
    final id = '${++_asked}';
    final waiting = Completer<Map<String, dynamic>>();
    _waiting[id] = waiting;
    _send({'id': id, 'do': action, 'data': data, if (held) 'held': true});
    return waiting.future.timeout(
      const Duration(seconds: 15),
      onTimeout: () {
        _waiting.remove(id);
        throw ApiError('failed', t('SprigCast took too long to answer.'));
      },
    );
  }

  /// A retry: first a cheap look at the network (no socket); off the home network it looks again every 20 s.
  void _tryAgain() {
    // out of sight, Android can cut a background app off the network (activeNetwork reads null), so a look now says
    // "needs Wi-Fi" on Wi-Fi (tester log 2026-12-19); hold like a drop while away, and back in sight tries at once
    if (outOfSight() && !keepTrying()) {
      held = true;
      if (state != Link.needsWifi) _set(Link.reconnecting);
      return;
    }
    if (homeNetwork == null && nearPc == null) return connect();
    _home().then(
      (home) {
        if (_closed || held || _channel != null || state == Link.connected) return;
        if (home && away != null && why != Why.closed && _anywhereNow) return _goAway();
        if (home) {
          if (_offHome) note?.call('link: back on a home network, trying now');
          _anywhereNow = false;
          _offHome = false;
          if (state == Link.needsWifi) _set(Link.reconnecting);
          connect();
          return;
        }
        _waitForWifi();
      },
      onError: (_) {
        if (!_closed && !held && _channel == null && state != Link.connected) connect();
      },
    );
  }

  /// The app is on screen again: a link that's down tries at once, cable first, instead of waiting out its pause;
  /// one that looks up is asked, since the phone may have lost it while the app was asleep (iOS stops the app).
  void backInSight() {
    if (_closed || state == Link.unpaired || state == Link.codeExpired || state == Link.noAnswer) return;
    if (state == Link.connected) {
      _stillThere();
      return;
    }
    if (_channel != null) return; // trying now
    final wasHeld = held;
    held = false;
    _retry = 0;
    _usbNow = true;
    _again?.cancel();
    wasHeld ? connect() : _tryAgain();
  }

  /// Long out of sight with nothing running: lets the link go, so its checks and SprigCast's news don't keep waking
  /// the phone. [backInSight] connects again at once.
  void rest() {
    final channel = _channel;
    if (_closed || channel == null || state != Link.connected || !outOfSight() || keepTrying()) return;
    note?.call('link: resting until the app is back on screen');
    channel.sink.close();
    _retry = 0;
    _lost(null);
  }

  void _stillThere() {
    final channel = _channel;
    ask('app.info')
        .timeout(const Duration(seconds: 3))
        .then(
          (_) {},
          onError: (Object e) {
            if (e is! TimeoutException || _closed || channel == null || _channel != channel) return;
            note?.call('link: no answer after coming back, connecting again');
            channel.sink.close();
            _retry = 0;
            _lost(null);
          },
        );
  }

  void close() {
    _closed = true;
    _again?.cancel();
    _awake?.cancel();
    _channel?.sink.close();
    _events.close();
    _link.close();
  }
}
