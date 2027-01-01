// The PC's alerts on both phones: what goes to the phone, what comes back, what the room is told, and every alert's
// words in each language (the same English in Dart, the iPhone's Swift and Android's Kotlin).
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/api/anywhere.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/phone_alerts.dart';
import 'package:web_socket_channel/io.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('test/alerts');
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  final calls = <MethodCall>[];
  final alerts = PhoneAlerts(channel: channel);

  setUp(() {
    calls.clear();
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return switch (call.method) {
        'status' => {'allowed': 'ask'},
        'register' => {'allowed': 'yes', 'token': 'ab12', 'sandbox': true},
        'keep' => true,
        _ => null,
      };
    });
  });
  tearDown(() => appLang.value = 'en');

  test('the address and its push service come back', () async {
    expect(await alerts.allowed(), 'ask');
    final got = await alerts.register();
    expect((got.allowed, got.token, got.sandbox), (true, 'ab12', true));
  });

  test('a phone without the channel says no, and nothing throws', () async {
    messenger.setMockMethodCallHandler(channel, null);
    expect(await alerts.allowed(), 'no');
    expect((await alerts.register()).token, isNull);
    expect(await alerts.keep('abc'), isFalse);
    await alerts.forget();
  });

  test('keep sends the words of the language in use', () async {
    appLang.value = 'es';
    expect(await alerts.keep('abc'), isTrue);
    final sent = calls.single.arguments as Map;
    expect(sent['secret'], 'abc');
    expect((sent['words'] as Map)['platform.named'], ['{0} se desconectó', 'Sigues en directo en {0}.']);
  });

  test('a press and a new address reach the app, after it says it listens', () async {
    final got = <String>[];
    await alerts.listen(
      onPress: (kind, action, id) => got.add('$kind $action $id'),
      onAddress: (a) => got.add('${a.token} ${a.sandbox}'),
    );
    expect(calls.single.method, 'ready');
    Future<void> tell(String name, Map args) => messenger.handlePlatformMessage(
      channel.name,
      const StandardMethodCodec().encodeMethodCall(MethodCall(name, args)),
      (_) {},
    );
    await tell('press', {'kind': 'needs', 'action': 'allow', 'id': '7'});
    await tell('press', {'kind': 'frames', 'action': 'open', 'id': ''});
    await tell('token', {'token': 'cd34', 'sandbox': false});
    expect(got, ['needs allow 7', 'frames open ', 'cd34 false']);
  });

  test('every alert has its words in each language, and the phone has the same ones in English to fall back on', () {
    final english = alertWords();
    for (final code in ['es', 'fr']) {
      appLang.value = code;
      alertWords().forEach((name, lines) {
        expect(lines.length, english[name]!.length);
        for (var i = 0; i < lines.length; i++) {
          if (!['needs.meme', 'needs.snap', 'needs.bingo'].contains(name)) {
            expect(lines[i], isNot(english[name]![i]), reason: '$code $name');
          }
          expect(lines[i].contains('{0}'), english[name]![i].contains('{0}'), reason: '$code $name');
        }
      });
    }
    final swift = File('ios/Alerts/AlertNote.swift').readAsStringSync();
    final kotlin = File('android/app/src/main/kotlin/com/slothbloom/sprigcast_companion/Alerts.kt').readAsStringSync();
    english.forEach((name, lines) {
      expect(swift, contains('"$name": [${lines.map((l) => '"$l"').join(', ')}]'));
      expect(kotlin, contains('"$name" to listOf(${lines.map((l) => '"$l"').join(', ')})'));
    });
  });

  test("Android's address is Firebase's, and the room is told which", () {
    const android = PushAddress(allowed: true, token: 'f1', fcm: true);
    const iphone = PushAddress(allowed: true, token: 'ab', sandbox: true);
    expect(android.forRoom, {'t': 'push', 'fcm': 'f1', 'ios': false});
    expect(iphone.forRoom, {'t': 'push', 'apns': 'ab', 'sandbox': true});
  });

  group('the room hears the address', () {
    late HttpServer server;
    final texts = <String>[];
    final auths = <String?>[];
    setUp(() async {
      texts.clear();
      auths.clear();
      server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      server.listen((req) async {
        auths.add(req.headers.value('authorization'));
        final ws = await WebSocketTransformer.upgrade(req);
        ws.listen((m) {
          if (m is String) texts.add(m);
        });
      });
    });
    tearDown(() => server.close(force: true));

    test('at home: a short visit to the room, the token in a header', () async {
      final names = AwayNames(List.filled(32, 7));
      final client = SprigCastClient(host: '127.0.0.1', port: 1, key: 'k', events: const [])
        ..away = names
        ..awayServer = 'http://127.0.0.1:${server.port}'
        ..awayOpen = (u, h) => IOWebSocketChannel.connect(u, headers: h);
      expect(await client.tellRoom(const PushAddress(allowed: true, token: 'f1', fcm: true).forRoom), isTrue);
      expect(texts, ['{"t":"push","fcm":"f1","ios":false}']);
      expect(auths, ['Bearer ${names.phoneToken}']);
    });

    test('without Control From Anywhere nothing is sent', () async {
      final client = SprigCastClient(host: '127.0.0.1', port: 1, key: 'k', events: const []);
      expect(await client.tellRoom({'t': 'push'}), isFalse);
      expect(auths, isEmpty);
    });

    test('a room that is not there: false, nothing throws', () async {
      final client = SprigCastClient(host: '127.0.0.1', port: 1, key: 'k', events: const [])
        ..away = AwayNames(List.filled(32, 7))
        ..awayServer = 'http://127.0.0.1:1';
      expect(await client.tellRoom({'t': 'push'}), isFalse);
    });
  });
}
