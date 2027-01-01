// The sealed link through a stand-in room, with a stand-in PC that acts as the PC's AnywhereLink does
// (src/sprigcast/app/anywhere_link.py): it sends its hello when the phone count goes up, and makes its session on the
// phone's hello. The PC joining late, leaving and coming back.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/anywhere.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class _Room {
  late HttpServer server;
  WebSocket? phone;
  String? auth;
  Future<void> start() async {
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      auth = req.headers.value('authorization');
      final ws = await WebSocketTransformer.upgrade(req);
      if (req.uri.path.endsWith('/phone')) {
        phone = ws;
        ws.add(jsonEncode({'t': 'hello', 'pc': _pcFake != null}));
        _pcFake?.phones(1);
        ws.listen((m) {
          if (m is List<int>) _pcFake?.frame(Uint8List.fromList(m));
        }, onDone: () => phone = null);
      }
    });
  }

  _Pc? _pcFake;
  void pcJoins(_Pc p) {
    _pcFake = p;
    phone?.add(jsonEncode({'t': 'pc', 'on': true}));
    p.phones(phone == null ? 0 : 1);
  }

  void pcLeaves() {
    _pcFake = null;
    phone?.add(jsonEncode({'t': 'pc', 'on': false}));
  }

  Uri get url => Uri.parse('ws://127.0.0.1:${server.port}/v1/rooms/r/phone');
}

class _Pc {
  _Pc(this.names, this.room);
  final AwayNames names;
  final _Room room;
  int _n = 0;
  List<int> _mine = const [];
  Uint8List? session;
  FrameOpener? opener;
  int sent = 0;
  final got = <String>[];
  Future<void> _order = Future.value();

  void phones(int n) {
    final up = n > _n;
    _n = n;
    if (up) {
      session = null;
      _mine = randomBytes(16);
      _order = _order.then((_) async => room.phone?.add(await helloFrame(names.sealKey, fromPc, _mine)));
    }
  }

  void frame(Uint8List f) => _order = _order.then((_) async {
    if (f[4] == 0x48) {
      final theirs = await openHello(names.sealKey, fromPhone, f);
      if (theirs == null) return;
      session = sessionKey(names.sealKey, _mine, theirs);
      opener = FrameOpener(session!, fromPhone);
      sent = 0;
      return;
    }
    final t = await opener?.open(f);
    if (t == null) return;
    got.add(t);
    sent++;
    room.phone?.add(await sealFrame(session!, fromPc, sent, 'echo $t'));
  });
}

Future<void> _until(bool Function() ok) async {
  for (var i = 0; i < 200 && !ok(); i++) {
    await Future<void>.delayed(const Duration(milliseconds: 10));
  }
  expect(ok(), isTrue);
}

void main() {
  final names = AwayNames(List<int>.generate(32, (i) => 3 * i));
  WebSocketChannel open(Uri u, Map<String, String> h) => IOWebSocketChannel.connect(u, headers: h);

  test('the PC is in the room: sealed both ways, the token in a header', () async {
    final room = _Room();
    await room.start();
    final pc = _Pc(names, room);
    room.pcJoins(pc);
    final here = <bool>[];
    final c = AwayChannel(names, room.url, open: open, pcHere: here.add);
    final got = <dynamic>[];
    c.stream.listen(got.add);
    c.sink.add('{"hello":1}'); // before the hellos crossed: waits
    await _until(() => got.isNotEmpty);
    expect(got, ['echo {"hello":1}']);
    expect(pc.got, ['{"hello":1}']);
    expect(room.auth, 'Bearer ${names.phoneToken}');
    expect(here, [true]);
    expect(c.sealed, isTrue);
    await c.sink.close();
    await room.server.close(force: true);
  });

  test('the PC joins late, then leaves: the channel ends so the client starts fresh', () async {
    final room = _Room();
    await room.start();
    final here = <bool>[];
    final c = AwayChannel(names, room.url, open: open, pcHere: here.add);
    final got = <dynamic>[];
    var done = false;
    c.stream.listen(got.add, onDone: () => done = true);
    c.sink.add('one');
    await _until(() => here.isNotEmpty);
    expect(here, [false]);
    final pc = _Pc(names, room);
    room.pcJoins(pc);
    await _until(() => got.isNotEmpty);
    expect(got, ['echo one']);
    room.pcLeaves();
    await _until(() => done);
    expect(c.closeCode, 4405);
    await room.server.close(force: true);
  });

  test('a PC hello sealed with another secret is ignored', () async {
    final room = _Room();
    await room.start();
    final wrong = _Pc(AwayNames(List.filled(32, 1)), room);
    room.pcJoins(wrong);
    final c = AwayChannel(names, room.url, open: open);
    c.sink.add('x');
    await Future<void>.delayed(const Duration(milliseconds: 300));
    expect(c.sealed, isFalse);
    expect(wrong.got, isEmpty);
    await c.sink.close();
    await room.server.close(force: true);
  });
}
