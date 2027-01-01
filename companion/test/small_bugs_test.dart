// Small things found going over the new design (2026-12-23): a pairing code the camera sees twice, the dimmed screen
// waking, and the category search's spinner.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:sprigcast_companion/golive/stream_tab.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/place_sheets.dart';
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/golive/setup.dart' show ReadAloudSwitch;
import 'package:sprigcast_companion/ui/pair_screen.dart';

void main() {
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    // no camera in tests: it just never starts
    m.setMockMethodCallHandler(
      const MethodChannel('dev.steenbakker.mobile_scanner/scanner/method'),
      (_) => Completer<Object?>().future,
    );
    for (final e in ['event', 'deviceOrientation']) {
      m.setMockMethodCallHandler(MethodChannel('dev.steenbakker.mobile_scanner/scanner/$e'), (_) async => null);
    }
  });

  testWidgets('a pairing code is used once, however often the camera sees it', (tester) async {
    final used = <String>[];
    await tester.pumpWidget(MaterialApp(home: PairScreen(onPair: (host, port, code) => used.add(code))));
    final scan = tester.widget<MobileScanner>(find.byType(MobileScanner)).onDetect!;
    const seen = BarcodeCapture(barcodes: [Barcode(rawValue: 'http://192.168.1.20:4455/phone#pair=123456')]);
    scan(seen);
    scan(seen);
    expect(used, ['123456']);
    await tester.pumpWidget(const SizedBox());
  });

  test('only Battery Saver dims: never a PC stream, a share or another mode (user 2027-01-01)', () {
    KeepAwake.reset();
    addTearDown(KeepAwake.reset);
    KeepAwake.want(KeepAwake.live, true);
    KeepAwake.want(KeepAwake.camera, true);
    expect(KeepAwake.dims.value, isFalse, reason: 'the PC live, the camera shared');
    KeepAwake.want(KeepAwake.phoneLive, true);
    expect(KeepAwake.dims.value, isFalse, reason: 'this phone live, Optimized');
    KeepAwake.want(KeepAwake.phoneLive, true, saver: true);
    expect(KeepAwake.dims.value, isTrue, reason: 'this phone live in Battery Saver');
    KeepAwake.want(KeepAwake.phoneLive, true, saver: true, screen: true);
    expect(KeepAwake.dims.value, isFalse, reason: "the phone's own screen is what viewers see");
    KeepAwake.want(KeepAwake.phoneLive, false);
    expect(KeepAwake.dims.value, isFalse);
  });

  testWidgets('dimmed: any touch wakes the screen, without waiting for something else to draw', (tester) async {
    var pressed = 0;
    feel.set(dim: true);
    addTearDown(() => feel.set(dim: false));
    await tester.pumpWidget(
      MaterialApp(
        home: DimWhenIdle(
          live: true,
          child: GestureDetector(
            onTap: () => pressed++,
            child: const ColoredBox(color: Colors.white),
          ),
        ),
      ),
    );
    await tester.pump(const Duration(seconds: 61));
    expect(find.byKey(const Key('dimmed')), findsOneWidget);
    expect(tester.binding.hasScheduledFrame, isFalse);
    final touch = await tester.startGesture(const Offset(200, 200));
    expect(tester.binding.hasScheduledFrame, isTrue, reason: 'it asks for the frame itself');
    await touch.moveBy(const Offset(0, 120)); // a swipe, not a tap
    await touch.up();
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('dimmed')), findsNothing);
    expect(pressed, 0, reason: 'the first touch only wakes it');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('category search: clearing the words while it looks stops the spinner', (tester) async {
    final answer = Completer<Map<String, dynamic>>();
    final titles = Titles((action, [data = const {}]) => answer.future);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: TitleSheet(titles: titles, places: const ['twitch']),
        ),
      ),
    );
    await tester.enterText(find.byKey(const Key('categoryField')), 'mine');
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    await tester.enterText(find.byKey(const Key('categoryField')), '');
    answer.complete({'categories': []});
    await tester.pump();
    await tester.pump();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    await tester.pumpWidget(const SizedBox());
    titles.dispose();
  });

  testWidgets("iPhone, Screen: Go Live says to turn on the broadcast sheet's Microphone", (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    addTearDown(() {
      GoSetup.testAndroid = null;
      goSetup.setSource('camera');
    });
    for (final (android, source, shown) in [
      (false, 'screen', true),
      (false, 'camera', false),
      (true, 'screen', false),
    ]) {
      GoSetup.testAndroid = android;
      goSetup.setSource(source);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: StreamTab(guided: false, status: const PhoneStatus(battery: 90, heatC: 30))),
        ),
      );
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.byKey(const Key('goMic')), shown ? findsOneWidget : findsNothing, reason: '$android $source');
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets("Read Chat Aloud can be switched on before going live (Chat's gear)", (tester) async {
    GoSetup.testAndroid = true;
    addTearDown(() => GoSetup.testAndroid = null);
    tester.view.physicalSize = const Size(390, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: ReadAloudSwitch())));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Read Chat Aloud'), findsOneWidget);
    expect(find.byType(LookPage), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
