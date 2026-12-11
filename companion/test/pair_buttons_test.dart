// The pair screen's other ways in are real buttons (user 2026-12-11: "so people know it can be clicked").
// To also save pictures: SHOTS=/some/folder flutter test test/pair_buttons_test.dart
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/pair_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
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
      final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
      final image = await box.toImage(pixelRatio: 3);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      File('$shots/$name.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(png!.buffer.asUint8List());
    });
  }

  for (final (dark, width) in [(true, 390.0), (false, 390.0), (true, 320.0)]) {
    testWidgets('Type, Guest and Phone Only are buttons that work (${dark ? 'dark' : 'light'} $width)', (tester) async {
      await tester.binding.setSurfaceSize(Size(width, 844));
      Canopy.use(dark);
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
      // no camera in tests: let the scanner try (and show its own error) before it goes away, and load the logo
      await tester.runAsync(() async {
        await precacheImage(AssetImage(Canopy.logo), tester.element(find.byType(PairScreen)));
        await Future<void>.delayed(const Duration(milliseconds: 300));
      });
      await tester.pump(const Duration(milliseconds: 300));
      tester.takeException();
      for (final k in ['typeInstead', 'joinAsGuest', 'goLiveOnPhone']) {
        expect(
          find.descendant(of: find.byKey(Key(k)), matching: find.byType(InkWell)),
          findsOneWidget,
          reason: k,
        );
      }
      await shot(tester, shots, 'pair-buttons-scan-${dark ? 'dark' : 'light'}-${width.round()}');
      await tester.tap(find.byKey(const Key('typeInstead')));
      await tester.pump(const Duration(milliseconds: 300));
      expect(find.text('Scan The Code Instead'), findsOneWidget);
      await tester.ensureVisible(find.byKey(const Key('goLiveOnPhone')));
      await tester.tap(find.byKey(const Key('joinAsGuest')));
      await tester.tap(find.byKey(const Key('goLiveOnPhone')));
      expect((guest, live), (1, 1));
      for (final label in ["Join Someone's Stream As A Guest", 'Go Live From This Phone Only']) {
        final text = find.text(label);
        expect(tester.renderObject<RenderParagraph>(text).didExceedMaxLines, isFalse, reason: '$label fits at $width');
      }
      await shot(tester, shots, 'pair-buttons-type-${dark ? 'dark' : 'light'}-${width.round()}');
      await tester.binding.setSurfaceSize(null);
    });
  }
}
