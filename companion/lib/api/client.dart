// One connection to SprigCast's Control API (ws://<PC>:<port>/sprigcast) speaking API 1: pair once with a code, then
// sign in with the phone's own key on every connect. Reconnects by itself (SprigCast restarts, Wi-Fi drops).
import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'pairing.dart';
import '../i18n.dart';

/// [needsWifi]: the phone is on mobile data or no network, so the home PC can't be reached; the link waits for Wi-Fi
/// with a cheap network look every 20 s (no socket) instead of retrying (user 2026-12-17: on the road the "Can't reach
/// SprigCast" warning made no sense).
enum Link { connecting, connected, reconnecting, unpaired, codeExpired, needsWifi }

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
  }) : _socket = socket ?? WebSocketChannel.connect;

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
    _tryingUsb = usbFirst && _usbNow && code == null;
    _up = false;
    final channel = _socket(Uri(scheme: 'ws', host: _tryingUsb ? usbHost : host, port: port, path: '/sprigcast'));
    _channel = channel;
    // a failed connect also fails `ready`; nobody else listens to it, so without this every miss is an uncaught error
    channel.ready.then((_) {}, onError: (_) {});
    // a connect that hangs (phone just woke, Wi-Fi changing) would never call onDone: give up after 10 s and retry
    // (2 s for the cable: over USB the PC answers at once or not at all)
    _again = Timer(Duration(seconds: _tryingUsb ? 2 : 10), () {
      if (_channel == channel && state != Link.connected) {
        _sub?.cancel();
        channel.sink.close();
        _lost(null);
      }
    });
    _sub = channel.stream.listen(
      (raw) => _receive(jsonDecode(raw as String) as Map<String, dynamic>),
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

  void _send(Map<String, dynamic> message) => _channel?.sink.add(jsonEncode(message));

  void _receive(Map<String, dynamic> message) {
    if (message['hello'] is Map) {
      final hello = message['hello'] as Map<String, dynamic>;
      final apis = (hello['apis'] as List?) ?? const [0];
      final first = <String, dynamic>{'name': 'SprigCast Companion', 'events': events};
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
      _set(Link.connected);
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
    _sub?.cancel();
    _channel = null;
    for (final waiting in _waiting.values) {
      waiting.completeError(ApiError('failed', t('Lost the connection to SprigCast.')));
    }
    _waiting.clear();
    if (_closed) return;
    final usbMissed = _tryingUsb && !_up && closeCode != 4009 && closeCode != 4011;
    viaUsb = false;
    if (usbMissed) {
      // no cable (or no adb on the PC): straight on to the home address, no wait
      _usbNow = false;
      _again?.cancel();
      connect();
      return;
    }
    _usbNow = true; // the next round tries the cable first again
    if (closeCode == 4009) {
      key = null; // removed in SprigCast's Settings
      _set(Link.unpaired);
      return;
    }
    if (closeCode == 4011) {
      code = null;
      _set(Link.codeExpired);
      return;
    }
    held = outOfSight() && !keepTrying(); // back in sight tries at once (backInSight)
    final check = homeNetwork;
    if (held || check == null) {
      _set(Link.reconnecting);
      if (!held) _backOff();
      return;
    }
    // look at the network first, so a phone on mobile data says "needs Wi-Fi" at once instead of "can't reach";
    // the state changes quietly meanwhile (no flash of the warning), and is told once the look answers
    if (state == Link.connected) state = Link.reconnecting;
    check().then(
      (home) {
        if (_closed || held || _channel != null) return;
        if (home) {
          _offHome = false;
          _set(Link.reconnecting);
          _backOff();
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

  void _waitForWifi() {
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
          host = found.host;
          port = found.port;
          onMoved?.call(host, port, found.phonePort);
          _again?.cancel();
          connect();
        },
        onError: (_) {
          _finding = false;
        },
      );
    }
  }

  /// Ask SprigCast to do something; answers its result or throws [ApiError].
  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}]) {
    if (_channel == null || state != Link.connected) {
      return Future.error(ApiError('failed', t('Not connected to SprigCast.')));
    }
    final id = '${++_asked}';
    final waiting = Completer<Map<String, dynamic>>();
    _waiting[id] = waiting;
    _send({'id': id, 'do': action, 'data': data});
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
    final check = homeNetwork;
    if (check == null) return connect();
    check().then(
      (home) {
        if (_closed || held || state == Link.connected) return;
        if (home) {
          if (_offHome) note?.call('link: back on a home network, trying now');
          _offHome = false;
          if (state == Link.needsWifi) _set(Link.reconnecting);
          connect();
          return;
        }
        _waitForWifi();
      },
      onError: (_) {
        if (!_closed && !held && state != Link.connected) connect();
      },
    );
  }

  /// The app is on screen again: a link held while away tries at once, cable first.
  void backInSight() {
    if (!held || _closed) return;
    held = false;
    _retry = 0;
    _usbNow = true;
    connect();
  }

  void close() {
    _closed = true;
    _again?.cancel();
    _channel?.sink.close();
    _events.close();
    _link.close();
  }
}
