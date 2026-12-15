import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/read_aloud.dart';
import 'package:sprigcast_companion/golive/setup.dart' show ReadAloudSwitch;
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

ChatLine line(String id, String text, {String user = 'viewer', List<ChatPart> parts = const []}) =>
    ChatLine(platform: 'twitch', id: id, user: user, userId: user, text: text, parts: parts);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  FlutterSecureStorage.setMockInitialValues({'chat.readAloud': 'on'});
  const ch = MethodChannel('sprigcast/readAloud');
  final said = <String>[];
  final logFlags = <bool>[];
  final routes = <String>[];
  var phones = true;
  int? volume = 60;

  setUp(() {
    said.clear();
    logFlags.clear();
    routes.clear();
    volume = 60;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      if (call.method == 'headphones') return phones;
      if (call.method == 'volume') return volume;
      if (call.method == 'route') routes.add((call.arguments as Map)['mode'] as String);
      if (call.method == 'say') {
        said.add((call.arguments as Map)['text'] as String);
        logFlags.add((call.arguments as Map)['log'] == true);
      }
      return null;
    });
  });

  test('skips commands, links and emote-only lines; says who', () {
    expect(ReadAloud.spoken(line('1', '!discord')), isNull);
    expect(ReadAloud.spoken(line('2', 'https://x.y/z')), isNull);
    expect(ReadAloud.spoken(line('3', 'Kappa', parts: [const ChatPart.emote('Kappa', 'u', 28, 28)])), isNull);
    expect(ReadAloud.spoken(line('4', 'hello there', user: 'Bo')), 'Bo: hello there');
  });

  test('reads only new lines, only with headphones, one at a time', () async {
    phones = true;
    final r = ReadAloud(channel: ch);
    await r.load();
    expect(r.on, isTrue);
    r.start([line('a', 'old line')]);
    r.feed([line('a', 'old line'), line('b', 'new one'), line('c', 'and another')]);
    expect(said, ['viewer: new one']); // the next waits for done
    expect(r.waiting, ['viewer: and another']);

    phones = false;
    final r2 = ReadAloud(channel: ch);
    await r2.load();
    r2.start(const []);
    said.clear();
    r2.feed([line('x', 'hi')]);
    expect(said, isEmpty);
  });

  test('a line the phone never finishes does not stop reading for good', () async {
    phones = true;
    ReadAloud.stuckAfter = const Duration(milliseconds: 50);
    final r = ReadAloud(channel: ch);
    await r.load();
    r.start(const []);
    r.feed([line('s1', 'first'), line('s2', 'second')]);
    expect(said, ['viewer: first']);
    await Future<void>.delayed(const Duration(milliseconds: 120)); // no "done" came back
    expect(said, ['viewer: first', 'viewer: second']);
    ReadAloud.stuckAfter = const Duration(seconds: 20);
  });

  test('the first line of a stream asks the phone to log how it went; later ones do not', () async {
    phones = true;
    final r = ReadAloud(channel: ch);
    await r.load();
    r.start(const []);
    r.feed([line('f1', 'first')]);
    await TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.handlePlatformMessage(
      'sprigcast/readAloud',
      const StandardMethodCodec().encodeMethodCall(const MethodCall('done')),
      (_) {},
    );
    r.feed([line('f1', 'first'), line('f2', 'second')]);
    expect(said, ['viewer: first', 'viewer: second']);
    expect(logFlags, [true, false]);
  });

  test('S26 2026-12-13: a phone volume of 0 is said, and Test Voice speaks one line', () async {
    phones = true;
    volume = 0;
    final r = ReadAloud(channel: ch);
    await r.load();
    expect(r.silent, isTrue);
    expect(await r.test(), 'Phone Volume Is At 0. Turn It Up');
    expect(said, isEmpty);

    volume = 40;
    expect(await r.test(), 'Playing A Test Line');
    expect(r.silent, isFalse);
    expect(said, ['Read Chat Aloud is on. Chat sounds like this.']);
    expect(logFlags, [true]);

    phones = false;
    final r2 = ReadAloud(channel: ch);
    await r2.load();
    expect(await r2.test(), 'Connect Headphones First');
  });

  test('user 2026-12-15: "Did You Hear It?" No tries the other way, says the test again and keeps the pick', () async {
    phones = true;
    final r = ReadAloud(channel: ch);
    await r.load();
    expect(r.route, 'direct');
    expect(routes, ['direct']); // the phone is told the kept pick at start
    expect(await r.test(), 'Playing A Test Line');
    expect(await r.heard(false), 'Trying Another Way. Listen Again');
    expect(r.route, 'engine');
    expect(routes.last, 'engine');
    expect(said.length, 2);
    expect(await r.heard(true), 'Good. Chat Will Sound Like That');
    final again = ReadAloud(channel: ch);
    await again.load();
    expect(again.route, 'engine'); // kept
    expect(await again.heard(false), 'Trying Another Way. Listen Again');
    expect(again.route, 'direct');
  });

  test('a phone without the volume call (older iPhone build) shows no volume', () async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      if (call.method == 'headphones') return true;
      if (call.method == 'volume') throw MissingPluginException();
      return null;
    });
    final r = ReadAloud(channel: ch);
    await r.load();
    expect(r.volume, isNull);
    expect(r.silent, isFalse);
  });

  for (final dark in [true, false]) {
    testWidgets('Test Voice on the switch, ${dark ? 'dark' : 'light'}', (tester) async {
      await tester.runAsync(loadFonts);
      tester.view.physicalSize = const Size(390, 220) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      phones = true;
      await tester.runAsync(readAloud.load);
      if (!readAloud.on) await tester.runAsync(readAloud.toggle);
      Future<void> shot(String what) async {
        final shots = Platform.environment['SHOTS'];
        if (shots == null) return;
        final b = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final png = await (await b.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/$what-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            home: const Scaffold(
              body: Padding(
                padding: EdgeInsets.all(16),
                child: ReadAloudSwitch(key: Key('readAloudSwitch')),
              ),
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.byKey(const Key('readAloudTest')), findsOneWidget);
      expect(find.text('On · Headphones Connected'), findsOneWidget);
      await tester.tap(find.byKey(const Key('readAloudTest')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump();
      expect(find.text('Playing A Test Line'), findsOneWidget);
      expect(said.last, 'Read Chat Aloud is on. Chat sounds like this.');
      expect(find.text('Did You Hear It?'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot('readaloud-test');
      await tester.tap(find.byKey(const Key('readAloudHeardYes')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump();
      expect(find.text('Did You Hear It?'), findsNothing);
      expect(find.text('Good. Chat Will Sound Like That'), findsOneWidget);

      // volume 0: warned in words, and the test says why it stays quiet
      volume = 0;
      await tester.runAsync(readAloud.checkVolume);
      await tester.pump();
      expect(find.text('On · Phone Volume Is At 0'), findsOneWidget);
      await tester.tap(find.byKey(const Key('readAloudTest')));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump();
      expect(find.byKey(const Key('readAloudSaid')), findsNothing); // the warning line already says it
      await shot('readaloud-volume0');
      volume = 60;
      await tester.runAsync(readAloud.checkVolume);
      await tester.pump(const Duration(seconds: 21)); // the test line's stuck guard
    });
  }
}
