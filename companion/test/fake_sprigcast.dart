// A pretend SprigCast on the other end of the socket: speaks just enough of the Control API (API 1) for tests.
import 'dart:async';
import 'dart:convert';

import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class FakeSocket with StreamChannelMixin<dynamic> implements WebSocketChannel {
  FakeSocket(this.server) {
    _out.stream.listen(
      (raw) => server.receive(this, jsonDecode(raw as String) as Map<String, dynamic>),
      onDone: () => _in.close(),
    );
    scheduleMicrotask(
      () => push({
        'hello': {
          'app': 'SprigCast',
          'api': 0,
          'apis': [0, 1],
          'auth': {'salt': 'abc', 'challenge': 'xyz'},
        },
      }),
    );
  }

  final FakeSprigCast server;
  final _in = StreamController<dynamic>();
  final _out = StreamController<dynamic>();
  int? _closeCode;

  void push(Map<String, dynamic> message) {
    if (!_in.isClosed) _in.add(jsonEncode(message));
  }

  void hangUp(int code) {
    _closeCode = code;
    _in.close();
  }

  @override
  Stream get stream => _in.stream;
  @override
  WebSocketSink get sink => _Sink(_out);
  @override
  int? get closeCode => _closeCode;
  @override
  String? get closeReason => null;
  @override
  String? get protocol => null;
  @override
  Future<void> get ready => Future.value();
}

class _Sink implements WebSocketSink {
  _Sink(this._c);
  final StreamController<dynamic> _c;
  @override
  void add(data) => _c.add(data);
  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future addStream(Stream stream) => _c.addStream(stream);
  @override
  Future close([int? closeCode, String? closeReason]) => _c.close();
  @override
  Future get done => _c.done;
}

class FakeSprigCast {
  final List<Map<String, dynamic>> got = [];
  final Map<String, Map<String, dynamic>> answers = {};
  final Map<String, Map<String, dynamic>> errors = {};

  /// Answers worked out from what was asked (before [answers]).
  final Map<String, Map<String, dynamic> Function(Map data)> replies = {};
  bool quiet = false; // asks get no answer (a dead link that still looks open)
  String goodCode = '123456';
  FakeSocket? last;

  WebSocketChannel connect(Uri uri) => last = FakeSocket(this);

  void receive(FakeSocket socket, Map<String, dynamic> message) {
    got.add(message);
    if (message.containsKey('pair')) {
      if (message['pair'] != goodCode) return socket.hangUp(4011);
      socket.push({
        'paired': {'key': 'sc_new', 'name': message['name']},
      });
      socket.push({
        'welcome': {'api': 1, 'events': message['events']},
      });
    } else if (message.containsKey('auth') || message.containsKey('events')) {
      socket.push({
        'welcome': {'api': 1, 'events': message['events']},
      });
    } else if (message['do'] != null) {
      if (quiet) return;
      final action = message['do'] as String;
      final error = errors[action];
      socket.push(
        error != null
            ? {'id': message['id'], 'ok': false, 'error': error}
            : {
                'id': message['id'],
                'ok': true,
                'result': replies[action]?.call((message['data'] as Map?) ?? const {}) ?? answers[action] ?? {},
              },
      );
    }
  }

  void event(String name, Map<String, dynamic> data) =>
      last!.push({'event': name, 'group': name.split('.').first, 'data': data, 'at': '2026-12-09T04:00:00Z'});
}
