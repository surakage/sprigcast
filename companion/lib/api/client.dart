// One connection to SprigCast's Control API (ws://<PC>:<port>/sprigcast) speaking API 1: pair once with a code, then
// sign in with the phone's own key on every connect. Reconnects by itself (SprigCast restarts, Wi-Fi drops).
import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import 'pairing.dart';

enum Link { connecting, connected, reconnecting, unpaired, codeExpired }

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
    _again?.cancel();
    if ((key == null || key!.isEmpty) && code == null) {
      _set(Link.unpaired);
      return;
    }
    final channel = _socket(Uri(scheme: 'ws', host: host, port: port, path: '/sprigcast'));
    _channel = channel;
    // a connect that hangs (phone just woke, Wi-Fi changing) would never call onDone: give up after 10 s and retry
    _again = Timer(const Duration(seconds: 10), () {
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
          ApiError(error['code'] as String? ?? 'failed', error['message'] as String? ?? 'Something went wrong.', error),
        );
      }
    }
  }

  void _lost(int? closeCode) {
    _sub?.cancel();
    _channel = null;
    for (final waiting in _waiting.values) {
      waiting.completeError(ApiError('failed', 'Lost the connection to SprigCast.'));
    }
    _waiting.clear();
    if (_closed) return;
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
    _set(Link.reconnecting);
    final wait = Duration(seconds: [1, 2, 4, 8, 15][_retry.clamp(0, 4)]);
    _retry++;
    _again = Timer(wait, connect);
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
      return Future.error(ApiError('failed', 'Not connected to SprigCast.'));
    }
    final id = '${++_asked}';
    final waiting = Completer<Map<String, dynamic>>();
    _waiting[id] = waiting;
    _send({'id': id, 'do': action, 'data': data});
    return waiting.future.timeout(
      const Duration(seconds: 15),
      onTimeout: () {
        _waiting.remove(id);
        throw ApiError('failed', 'SprigCast took too long to answer.');
      },
    );
  }

  void close() {
    _closed = true;
    _again?.cancel();
    _channel?.sink.close();
    _events.close();
    _link.close();
  }
}
