// Go Live On Phone's Stand By card (camera pause): Bramble's styles drawn on the phone, the setup's picker, and
// the card handed to the stream ahead of the pause. To also save pictures: SHOTS=/some/folder flutter test test/stand_by_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/log.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/golive/stand_by.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    GoSetup.testAndroid = true;
  });
  tearDown(() => GoSetup.testAndroid = null);

  test('every style paints wide and tall, with and without a line', () async {
    for (final style in standByStyles) {
      for (final (w, h) in [(1280, 720), (720, 1280)]) {
        final card = await standByRgba(style, style == 'bars' ? '' : standByJokes[3], w, h);
        expect((card.width, card.height), (w, h));
        expect(card.rgba.length, w * h * 4);
        // not one flat colour: the drawing is there
        final first = card.rgba.sublist(0, 4);
        var differs = false;
        for (var i = 0; i < card.rgba.length && !differs; i += 4 * 997) {
          differs = card.rgba[i] != first[0] || card.rgba[i + 1] != first[1] || card.rgba[i + 2] != first[2];
        }
        expect(differs, isTrue, reason: '$style $w x $h');
        if (shots != null) {
          final image = await paintStandBy(style, standByJokes[style.length % standByJokes.length], w, h);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          File('$shots/stand-by-$style-${w > h ? 'wide' : 'tall'}.png')
            ..createSync(recursive: true)
            ..writeAsBytesSync(png!.buffer.asUint8List());
        }
      }
    }
  });

  test('Surprise Me and jokes never repeat back to back', () {
    var style = '', joke = '';
    for (var i = 0; i < 200; i++) {
      final s = pickStandByStyle(surprise, last: style);
      final j = nextStandByJoke(last: joke);
      expect(s, isNot(style));
      expect(j, isNot(joke));
      expect(standByStyles, contains(s));
      style = s;
      joke = j;
    }
    expect(pickStandByStyle('coffee', last: 'coffee'), 'coffee'); // a chosen style stays
  });

  test('the picks are kept on the phone', () async {
    final s = GoSetup();
    await s.load();
    expect((s.standBy.style, s.standBy.line), (surprise, 'joke'));
    s.standBy.set(style: 'paused', line: 'own', own: '  ${'x' * 80}  ');
    expect(s.standBy.own.length, standByLineMost);
    final again = GoSetup();
    await again.load();
    expect((again.standBy.style, again.standBy.line, again.standBy.own), ('paused', 'own', 'x' * standByLineMost));
  });

  test('Go Live hands the stream a card before the first pause, and a new one after each', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
    final s = GoSetup();
    await s.load();
    s.standBy.set(style: surprise, line: 'own', own: 'Brb');
    final calls = <MethodCall>[];
    final ch = const MethodChannel('sprigcast/phoneLive');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      calls.add(call);
      return call.method == 'start' ? {'textureId': 7} : null;
    });
    final live = PhoneLive();
    await live.start(s, upright: false);
    await live.readyStandBy(); // waits for the one start drew
    final cards = calls.where((c) => c.method == 'standBy').toList();
    expect(cards, hasLength(greaterThanOrEqualTo(1)));
    final a = cards.first.arguments as Map;
    expect((a['width'], a['height']), (1280, 720)); // 720p60's wide box
    expect((a['rgba'] as Uint8List).length, 1280 * 720 * 4);
    final firstStyle = live.cardStyle;
    expect(live.cardLine, 'Brb');
    calls.clear();
    await live.pause(true);
    expect(calls.map((c) => c.method), ['pause']); // the card was ready: pausing is one call
    await live.pause(false);
    await live.readyStandBy();
    expect(calls.map((c) => c.method), containsAllInOrder(['pause', 'standBy']));
    expect(live.cardStyle, isNot(firstStyle)); // Surprise Me: a different one next time
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, null);
  });

  // user 2026-12-12: "when you leave pause it and show the technical difficulty" (a delivery app's receipt scan)
  test('leaving the app shows the Technical Difficulties card; coming back resumes', () async {
    final binding = TestWidgetsFlutterBinding.ensureInitialized();
    FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
    final s = GoSetup();
    await s.load();
    s.standBy.set(style: 'coffee', line: 'none');
    final calls = <MethodCall>[];
    final ch = const MethodChannel('sprigcast/phoneLive');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      calls.add(call);
      return call.method == 'start' ? {'textureId': 7} : null;
    });
    final live = PhoneLive();
    await live.start(s, upright: false);
    await live.readyStandBy();
    expect(live.cardStyle, 'coffee');
    calls.clear();

    // the notification shade: only "inactive", nothing happens
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await Future<void>.delayed(Duration.zero);
    expect(live.paused, isFalse);

    // left the app: the Privacy Break card first, then the pause
    binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    for (var i = 0; i < 50 && !live.paused; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(live.paused, isTrue);
    expect(live.awayPaused, isTrue);
    // user 2026-12-15: a Privacy Break card ("Stream Is Fine"), not a broken-looking one
    expect(
      PhoneLog.recent.any((l) => l.contains('privacy break card shown')),
      isTrue,
      reason: PhoneLog.recent.where((l) => l.contains('go live')).join('\n'),
    );
    expect(calls.map((c) => c.method), containsAllInOrder(['standBy', 'pause']));
    expect((calls.lastWhere((c) => c.method == 'pause').arguments as Map)['on'], isTrue);

    // back: a short countdown (time to move a receipt out of view), then the camera
    PhoneLive.backInSeconds = const Duration(seconds: 1);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await Future<void>.delayed(const Duration(milliseconds: 100));
    expect((live.paused, live.backIn), (true, 1));
    for (var i = 0; i < 100 && live.paused; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect((live.paused, live.backIn), (false, 0));

    // Stay Paused during the countdown keeps the card on
    await live.appAway(true);
    final back = live.appAway(false);
    await Future<void>.delayed(const Duration(milliseconds: 100));
    live.stayPaused();
    await back;
    await Future<void>.delayed(const Duration(milliseconds: 1100));
    expect((live.paused, live.awayPaused), (true, false));
    await live.pause(false);

    // a Stand By the streamer tapped stays on when they come back
    await live.pause(true);
    await live.appAway(true);
    await live.appAway(false);
    expect(live.paused, isTrue);
    await live.pause(false);

    // iPhone: the away card goes to the phone at start too
    GoSetup.testAndroid = false;
    calls.clear();
    await live.stop();
    await live.start(s, upright: false);
    for (var i = 0; i < 50 && !calls.any((c) => c.method == 'standByAway'); i++) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    expect(calls.any((c) => c.method == 'standByAway'), isTrue);
    GoSetup.testAndroid = null;

    // Screen streams show other apps on purpose: never paused
    live.source = 'screen';
    await live.appAway(true);
    expect(live.paused, isFalse);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, null);
  });

  testWidgets('the setup shows the picker for Camera only', (tester) async {
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
      final s = GoSetup();
      await s.load();
      return s;
    });
    await tester.binding.setSurfaceSize(const Size(412, 1900));
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(
          backgroundColor: Canopy.bg,
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: RepaintBoundary(
              key: const Key('shot'),
              child: Container(
                color: Canopy.bg,
                child: GoLiveSetup(setup: s!, onNext: () {}),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    // the place logos load before the picture
    await tester.runAsync(() async {
      final at = tester.element(find.byType(Scaffold).first);
      for (final p in goPlaces) {
        await precacheImage(AssetImage('assets/brand/${p.id}.png'), at);
      }
    });
    await tester.pump();
    // the Stand By card sits in the Quality sheet (user 2026-12-12 overhaul: one-page setup)
    await tester.tap(find.byKey(const Key('goQuality')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('standByStyles')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('standBy-bars')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('standBy-bars')));
    await tester.ensureVisible(find.byKey(const Key('standByLine-own')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('standByLine-own')));
    await tester.pumpAndSettle();
    expect((s.standBy.style, s.standBy.line), ('bars', 'own'));
    await tester.enterText(find.byKey(const Key('standByOwn')), 'Hiding the laundry');
    await tester.pumpAndSettle();
    expect(s.standBy.own, 'Hiding the laundry');
    if (shots != null) {
      await tester.runAsync(() async {
        final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
        final image = await box.toImage(pixelRatio: 2);
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        File('$shots/stand-by-setup.png')
          ..createSync(recursive: true)
          ..writeAsBytesSync(png!.buffer.asUint8List());
      });
    }
    s.setSource('screen');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('standBy-bars')), findsNothing); // (Privacy and Dead Zone cards still show there)
    await tester.binding.setSurfaceSize(null);
  });
}
