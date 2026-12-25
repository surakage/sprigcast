// The pair screen's other ways in are real buttons (user 2026-12-11: "so people know it can be clicked").
// To also save pictures: SHOTS=/some/folder flutter test test/pair_buttons_test.dart
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/net_check.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/pair_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(() {
    FlutterSecureStorage.setMockInitialValues({});
    return loadFonts();
  });
  // no camera in tests: the scanner's channels answer nothing (the camera just never starts)
  setUp(() {
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    m.setMockMethodCallHandler(
      const MethodChannel('dev.steenbakker.mobile_scanner/scanner/method'),
      (_) => Completer<Object?>().future,
    );
    for (final e in ['event', 'deviceOrientation']) {
      m.setMockMethodCallHandler(MethodChannel('dev.steenbakker.mobile_scanner/scanner/$e'), (_) async => null);
    }
  });

  Future<void> shot(WidgetTester tester, String? shots, String name) async {
    if (shots == null) return;
    await tester.runAsync(() async {
      for (final e in find.byType(Image).evaluate()) {
        await precacheImage((e.widget as Image).image, e);
      }
    });
    await tester.pump(const Duration(milliseconds: 50));
    await tester.runAsync(() async {
      final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
      final image = await box.toImage(pixelRatio: 3);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      File('$shots/$name.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(png!.buffer.asUint8List());
    });
  }

  for (final (dark, size, lang) in const [
    (true, Size(412, 892), 'en'),
    (false, Size(412, 892), 'en'),
    (true, Size(320, 568), 'en'),
    (false, Size(320, 568), 'es'),
    (true, Size(320, 568), 'fr'),
    // an iPhone SE: every way in is in sight without scrolling
    (true, Size(375, 667), 'en'),
    (false, Size(375, 667), 'es'),
    (true, Size(375, 667), 'fr'),
    (true, Size(800, 1280), 'en'),
  ]) {
    final name = '${dark ? 'dark' : 'light'}-${size.width.round()}-$lang';
    testWidgets('setup asks one thing per screen, $name', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      if (size.width == 375) tester.view.padding = const FakeViewPadding(top: 20);
      appLang.value = lang;
      GoSetup.testAndroid = true;
      addTearDown(() {
        appLang.value = 'en';
        GoSetup.testAndroid = null;
        tester.view.reset();
      });
      await goSetup.load();
      goSetup.keys.clear();
      goSetup.on.clear();
      Canopy.use(dark);
      netCheck.show(network: 'wifi', mbps: 12);
      var guest = 0, live = 0;
      await tester.pumpWidget(
        RepaintBoundary(
          key: const Key('shot'),
          child: MaterialApp(
            theme: Canopy.theme(),
            debugShowCheckedModeBanner: false,
            builder: fitTextToScreen,
            home: PairScreen(onPair: (_, _, _) {}, onGuest: () => guest++, onGoLive: () => live++),
          ),
        ),
      );
      Future<void> look(String step) async {
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
          // no camera in tests: let the scanner try and show its own words
          await Future<void>.delayed(const Duration(milliseconds: 100));
        });
        await tester.pump(const Duration(milliseconds: 300));
        await shot(tester, shots, 'setup-$step-$name');
        expect(tester.takeException(), isNull, reason: step);
      }

      await look('1how');
      expect(tester.getRect(find.byKey(const Key('joinAsGuest'))).bottom, lessThanOrEqualTo(size.height));
      await tester.tap(find.byKey(const Key('joinAsGuest')));
      expect(guest, 1);

      // the PC way: its code, scanned or typed
      await tester.ensureVisible(find.byKey(const Key('withPc')));
      await tester.tap(find.byKey(const Key('withPc')));
      await look('pc');
      expect(find.byType(ScanFrame), findsOneWidget);
      await tester.tap(find.byKey(const Key('setupBack')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('withPcType'))); // straight to typing
      await look('pctype');
      expect(find.byType(TextField), findsNWidgets(2));
      await tester.tap(find.byKey(const Key('typeInstead')));
      await tester.pump();
      expect(find.byType(ScanFrame), findsOneWidget);
      await tester.tap(find.byKey(const Key('setupBack')));
      await tester.pump();

      // the phone alone: places, what viewers see, ready
      await tester.tap(find.byKey(const Key('goLiveOnPhone')));
      await look('2places-none');
      await tester.tap(find.byKey(const Key('setupNext')));
      await tester.pump();
      expect(find.text(t('Where Do You Stream?')), findsOneWidget, reason: 'needs a place first');
      goSetup.keys.addAll({'twitch': 'k', 'kick': 'k'});
      goSetup.on.add('twitch');
      goSetup.setOn('kick', true);
      await look('2places');
      await tester.tap(find.byKey(const Key('setupNext')));
      await look('3shows');
      await tester.tap(find.byKey(const Key('show-screen')));
      expect(goSetup.source, 'screen');
      await tester.runAsync(() => tester.tap(find.byKey(const Key('setupNext'))));
      netCheck.show(network: 'wifi', mbps: 12);
      await look('4ready');
      expect(live, 0);
      await tester.tap(find.byKey(const Key('setupDone')));
      expect(live, 1);
      goSetup.setSource('camera');
    });
  }
}
