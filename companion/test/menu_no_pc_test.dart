// The menu with no PC linked (user 2026-12-19: phone-only streamers were locked out of Updates and Send Logs).
// It opens from the pair screen and from Go Live On Phone, leaves out the PC-only rows, and sends logs through Share.
// To also save pictures: SHOTS=/some/folder flutter test test/menu_no_pc_test.dart
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/report_upload.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/ui/pair_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({'firstRunSeenPhone': 'yes'});
    await loadFonts();
  });
  var shared = 0;
  setUp(() {
    shared = 0;
    // the report inbox can't be reached: Send Logs falls back to Share
    reportPosterForTests = (_, _) async => throw const HttpException('offline');
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    // no camera in tests: the scanner's channels answer nothing (the camera just never starts)
    m.setMockMethodCallHandler(
      const MethodChannel('dev.steenbakker.mobile_scanner/scanner/method'),
      (_) => Completer<Object?>().future,
    );
    for (final e in ['event', 'deviceOrientation']) {
      m.setMockMethodCallHandler(MethodChannel('dev.steenbakker.mobile_scanner/scanner/$e'), (_) async => null);
    }
    m.setMockMethodCallHandler(
      const MethodChannel('plugins.flutter.io/path_provider'),
      (c) async => Directory.systemTemp.path,
    );
    m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/share'), (c) async {
      shared++;
      return 'com.google.android.gm';
    });
  });
  tearDown(() {
    appLang.value = 'en';
    reportPosterForTests = null;
  });

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    await tester.runAsync(() async {
      final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
      final png = await (await box.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      File('$shots/$name.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(png!.buffer.asUint8List());
    });
  }

  Widget app(Widget home) => RepaintBoundary(
    key: const Key('shot'),
    child: MaterialApp(theme: Canopy.theme(), debugShowCheckedModeBanner: false, builder: fitTextToScreen, home: home),
  );

  void noPcRows() {
    for (final k in ['meFriend', 'meApp']) {
      expect(find.byKey(Key(k)), findsOneWidget, reason: k);
    }
    expect(find.byKey(const Key('meBot')), findsNothing);
    expect(find.text(t('No PC Paired')), findsOneWidget);
  }

  Future<void> openHelp(WidgetTester tester) async {
    await tester.ensureVisible(find.byKey(const Key('meApp')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('meApp')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('meHelp')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('meHelp')));
    await tester.pumpAndSettle();
  }

  for (final lang in ['en', 'es', 'fr']) {
    for (final (name, size) in [('320', const Size(320, 568)), ('412', const Size(412, 892))]) {
      testWidgets('pair screen menu works with no PC ($lang $name)', (tester) async {
        appLang.value = lang;
        Canopy.use(true);
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(app(PairScreen(onPair: (_, _, _) {}, onGuest: () {}, onGoLive: () {})));
        await tester.runAsync(() async {
          await precacheImage(AssetImage(Canopy.logo), tester.element(find.byType(PairScreen)));
          await Future<void>.delayed(const Duration(milliseconds: 300));
        });
        await tester.pump(const Duration(milliseconds: 300));
        tester.takeException();
        final menu = find.byKey(const Key('pairMenu'));
        expect(menu, findsOneWidget);
        expect(tester.getSize(menu).width, greaterThanOrEqualTo(44));
        await shot(tester, 'pair-menu-button-$lang-$name');
        await tester.tap(menu);
        await tester.pumpAndSettle();
        noPcRows();
        expect(tester.takeException(), isNull);
        await shot(tester, 'menu-no-pc-$lang-$name');
        await openHelp(tester);
        await tester.tap(find.byKey(const Key('menuSendLogs')));
        for (var i = 0; i < 20 && find.byKey(const Key('logSendResult')).evaluate().isEmpty; i++) {
          await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
          await tester.pump();
        }
        expect(shared, 1);
        expect(find.text(t('Logs Shared.')), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'menu-no-pc-logs-$lang-$name');
      });
    }
  }

  for (final lang in ['en', 'es', 'fr']) {
    testWidgets('Send Logs goes to the report inbox and shows the number to copy ($lang 320)', (tester) async {
      appLang.value = lang;
      Canopy.use(true);
      tester.view.physicalSize = const Size(320, 568) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Uint8List? zip;
      Map<String, String>? headers;
      reportPosterForTests = (z, h) async {
        zip = z;
        headers = h;
        return 'SC-7F3K2M';
      };
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
        if (c.method == 'Clipboard.setData') copied = (c.arguments as Map)['text'] as String?;
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      await tester.pumpWidget(
        app(
          Scaffold(
            body: Builder(
              builder: (context) => Center(
                child: TextButton(onPressed: () => openMe(context, null), child: const Text('open')),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();
      await openHelp(tester);
      await tester.tap(find.byKey(const Key('menuSendLogs')));
      for (var i = 0; i < 20 && find.byKey(const Key('copyReportId')).evaluate().isEmpty; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
        await tester.pump();
      }
      expect(shared, 0); // no Share sheet when the inbox took it
      expect(zip!.sublist(0, 4), [0x50, 0x4b, 0x03, 0x04]);
      expect(headers!['X-SprigCast-Kind'], 'problem');
      expect(headers!['X-SprigCast-Version'], startsWith('Companion '));
      expect(headers!['Content-Type'], 'application/zip');
      expect(find.text(t('Logs Sent. Your Report Number Is {0}.', ['SC-7F3K2M'])), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'menu-report-number-$lang-320');
      await tester.tap(find.byKey(const Key('copyReportId')));
      await tester.pump();
      expect(copied, 'SC-7F3K2M');
      expect(find.text(t('Copied {0}.', ['SC-7F3K2M'])), findsOneWidget);
    });
  }

  testWidgets('Go Live On Phone with no PC has a Me tab with every row', (tester) async {
    Canopy.use(true);
    tester.view.physicalSize = const Size(320, 568) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(app(const GoLivePage()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('goMenu')), findsNothing);
    await tester.tap(find.text(t('Me')));
    await tester.pumpAndSettle();
    noPcRows();
    expect(tester.takeException(), isNull);
    await shot(tester, 'golive-menu-no-pc-320');
  });
}
