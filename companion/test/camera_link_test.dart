import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';

void main() {
  test('reads a Phone Camera leaf QR code, home network only', () {
    final link = CameraLink.fromQr('https://192.168.1.20:47821/phone/Ab3dEf9h')!;
    expect(link.url.host, '192.168.1.20');
    expect(link.url.port, 47821);
    expect(link.url.path, '/phone/Ab3dEf9h');
    expect(CameraLink.fromQr('https://8.8.8.8:47821/phone/Ab3dEf9h'), isNull);
    expect(CameraLink.fromQr('https://192.168.1.20:47821/other/Ab3dEf9h'), isNull);
    expect(CameraLink.fromQr('http://192.168.1.20:4455/phone#pair=123456'), isNull);
  });

  test('home addresses', () {
    for (final h in ['10.0.0.2', '172.16.5.1', '172.31.255.1', '192.168.0.9', 'pc.local', '127.0.0.1', 'fd00::1']) {
      expect(isHomeAddress(h), isTrue, reason: h);
    }
    for (final h in ['172.32.0.1', '8.8.8.8', 'example.com', '2001:db8::1']) {
      expect(isHomeAddress(h), isFalse, reason: h);
    }
  });

  test('keeps its link through storage', () {
    final link = CameraLink(url: Uri.parse('https://192.168.1.20:1/phone/abcdefgh'), key: 'k', fingerprint: 'f');
    final back = CameraLink.fromMap(link.toMap())!;
    expect([back.url, back.key, back.fingerprint], [link.url, 'k', 'f']);
  });

  group('signalling like app/phone_server.py', () {
    late HttpServer server;
    late CameraLink link;
    final got = <String>[];
    setUp(() async {
      got.clear();
      server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      server.listen((r) async {
        final body = await utf8.decoder.bind(r).join();
        final key = r.headers.value('X-Key') ?? '';
        got.add('${r.method} ${r.uri.path}${r.uri.hasQuery ? '?${r.uri.query}' : ''} [$key] $body');
        final what = r.uri.pathSegments.last;
        if (r.uri.pathSegments[1] != 'abcdefgh') {
          r.response.statusCode = 404; // no leaf has this code (SprigCast reset, leaf deleted)
        } else if (what == 'pair') {
          r.response.statusCode = body == '123456' ? 200 : 403;
          r.response.write(body == '123456' ? '{"key": "phonekey"}' : '{}');
        } else if (key != 'phonekey') {
          r.response.statusCode = 401;
        } else if (what == 'offer') {
          r.response.write('{"id": 4}');
        } else if (what == 'answer') {
          r.response.write('{"sdp": "v=0 answer"}');
        } else {
          r.response.write('{}');
        }
        await r.response.close();
      });
      link = CameraLink(url: Uri.parse('http://127.0.0.1:${server.port}/phone/abcdefgh'));
    });
    tearDown(() => server.close(force: true));

    test('pairs, offers, gets the answer, says live', () async {
      final s = CameraSignal(link);
      await expectLater(s.pair('000000'), throwsA(isA<CameraError>().having((e) => e.kind, 'kind', 'wrongPin')));
      await s.pair('123456');
      expect(link.key, 'phonekey');
      expect(await s.offer('v=0 offer'), 4);
      expect(await s.answer(4), 'v=0 answer');
      await s.state('live');
      expect(got.last, 'POST /phone/abcdefgh/state [phonekey] live');
      expect(got[got.length - 2], 'GET /phone/abcdefgh/answer?id=4 [phonekey] ');
      s.close();
    });

    test('a forgotten phone hears unpaired', () async {
      link.key = 'old';
      final s = CameraSignal(link);
      await expectLater(s.offer('x'), throwsA(isA<CameraError>().having((e) => e.kind, 'kind', 'unpaired')));
      s.close();
    });

    test('a reset SprigCast (no leaf with this code) is gone, not "try again"', () async {
      final gone = CameraLink(url: Uri.parse('http://127.0.0.1:${server.port}/phone/oldcode1'), key: 'phonekey');
      final s = CameraSignal(gone);
      await expectLater(s.offer('x'), throwsA(isA<CameraError>().having((e) => e.kind, 'kind', 'gone')));
      expect(await s.caps(), isNull); // caps 404 still just means an older PC
      // checked before anything is captured
      await expectLater(s.check(), throwsA(isA<CameraError>().having((e) => e.kind, 'kind', 'gone')));
      await CameraSignal(link..key = 'phonekey').check(); // a known leaf answers
      s.close();
    });
  });

  group('the first try fails at once', () {
    /// A PC that drops the first [drops] connections, then answers.
    Future<(ServerSocket, CameraSignal, List<int>)> pc(int drops) async {
      final seen = <int>[];
      final server = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
      server.listen((s) {
        seen.add(seen.length);
        if (seen.length <= drops) return s.destroy();
        s.listen((_) {
          s.write('HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}');
          s.close();
        }, onError: (_) {});
      });
      final link = CameraLink(url: Uri.parse('http://127.0.0.1:${server.port}/phone/abcdefgh'), key: 'phonekey');
      return (server, CameraSignal(link), seen);
    }

    final unreachable = throwsA(
      isA<CameraError>()
          .having((e) => e.kind, 'kind', 'unreachable')
          .having((e) => e.message, 'message', "SprigCast didn't answer. Is it open, on the same Wi-Fi?"),
    );

    test('and the next one works: the share goes on', () async {
      final (server, s, seen) = await pc(1);
      await s.check();
      expect(seen, hasLength(2));
      s.close();
      await server.close();
    });

    test('and so do the others: three tries, then the same words', () async {
      final (server, s, seen) = await pc(99);
      await expectLater(s.check(), unreachable);
      expect(seen, hasLength(3));
      s.close();
      await server.close();
    });

    test('and the share was stopped meanwhile: no more tries', () async {
      final (server, s, seen) = await pc(99);
      await expectLater(s.check(wanted: () => false), unreachable);
      expect(seen, hasLength(1));
      s.close();
      await server.close();
    });
  });

  test('a PC that takes the call and never answers is asked once', () async {
    var asked = 0;
    final server = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((s) {
      asked++;
      s.listen((_) {}, onError: (_) {});
    });
    final link = CameraLink(url: Uri.parse('http://127.0.0.1:${server.port}/phone/abcdefgh'), key: 'phonekey');
    final s = CameraSignal(link);
    await expectLater(s.check(), throwsA(isA<CameraError>().having((e) => e.kind, 'kind', 'unreachable')));
    expect(asked, 1);
    s.close();
    await server.close();
  });

  test('a QR with the PC fingerprint pins it from the start', () {
    final fp = 'ab' * 32;
    final link = CameraLink.fromQr('https://192.168.1.20:47821/phone/Ab3dEf9h#fp=$fp')!;
    expect(link.fingerprint, fp);
    expect(link.url.fragment, isEmpty);
    expect(CameraLink.fromQr('https://192.168.1.20:47821/phone/Ab3dEf9h#fp=nothex')!.fingerprint, isNull);
    expect(CameraLink.fromQr('https://192.168.1.20:47821/phone/Ab3dEf9h')!.fingerprint, isNull);
  });
}
