// Me with a PC: Look (language, theme), My PC (forget) and Help (send logs). SHOTS=dir saves pictures.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/report_upload.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({});
    await loadFonts();
  });
  // the report inbox can't be reached here: Send Logs falls back to the PC or Share as before
  setUp(() => reportPosterForTests = (_, _) async => throw const HttpException('offline'));
  tearDown(() => reportPosterForTests = null);

  // Language (user 2026-12-18): the phone's own by default; a pick changes the words at once and is kept
  testWidgets('Language picks Español and the menu speaks it at once', (tester) async {
    tester.view.physicalSize = const Size(320, 568) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    addTearDown(() {
      langPick = 'system';
      appLang.value = 'en';
    });
    Canopy.use(true);
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: FakeSprigCast().connect),
    );
    final shots = Platform.environment['SHOTS'];
    Future<void> shot(String what) async {
      if (shots == null) return;
      final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
      await tester.runAsync(() async {
        final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
        await File('$shots/$what.png').writeAsBytes(png!.buffer.asUint8List());
      });
    }

    await tester.pumpWidget(
      RepaintBoundary(
        key: const ValueKey('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          builder: fitTextToScreen,
          home: Scaffold(
            body: Builder(
              builder: (context) => Center(
                child: TextButton(onPressed: () => openMe(context, model), child: const Text('open')),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('meApp')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('meLook')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('menuLanguage')));
    await tester.pumpAndSettle();
    expect(find.text("Phone's Language"), findsOneWidget);
    await shot('menu-language-en');
    await tester.tap(find.byKey(const Key('menuLanguage')));
    await tester.pumpAndSettle();
    for (final k in ['system', 'en', 'es', 'fr']) {
      expect(find.byKey(Key('lang_$k')), findsOneWidget);
    }
    await shot('menu-language-sheet');
    await tester.tap(find.byKey(const Key('lang_es')));
    await tester.pumpAndSettle();
    expect(appLang.value, 'es');
    expect(langPick, 'es');
    expect(find.text('Idioma'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await shot('menu-language-es');
    await tester.tap(find.byKey(const Key('menuLanguage')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('lang_fr')));
    await tester.pumpAndSettle();
    expect(find.text('Langue'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await shot('menu-language-fr');
  });

  for (final (name, size) in [('iphone-se', const Size(320, 568)), ('s25', const Size(412, 892))]) {
    for (final dark in [true, false]) {
      testWidgets('menu sheet fits and toggles: $name ${dark ? 'dark' : 'light'}', (tester) async {
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        look.value = dark ? 'dark' : 'light';
        Canopy.use(dark);
        final model = CompanionModel(
          SprigCastClient(
            host: 'pc',
            port: 4455,
            key: 'k',
            events: CompanionModel.wanted,
            socket: FakeSprigCast().connect,
          ),
        );
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: Scaffold(
                body: Builder(
                  builder: (context) => Center(
                    child: TextButton(onPressed: () => openMe(context, model), child: const Text('open')),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.tap(find.text('open'));
        await tester.pumpAndSettle();
        for (final k in ['meMyPc', 'meFriend', 'meApp']) {
          expect(find.byKey(Key(k)), findsOneWidget);
        }
        await tester.tap(find.byKey(const Key('meMyPc')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(find.byKey(const Key('menuForget')), findsOneWidget);
        await tester.tap(find.byKey(const Key('pageBack')).last);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        await tester.ensureVisible(find.byKey(const Key('meApp')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('meApp')));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byKey(const Key('meHelp')));
        await tester.pump(const Duration(milliseconds: 400));
        await tester.tap(find.byKey(const Key('meHelp')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(tester.takeException(), isNull);
        final shots = Platform.environment['SHOTS'];
        if (shots != null) {
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/menu-$name-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }
        // Send Logs Now answers in the sheet itself (a SnackBar would hide behind it)
        await tester.ensureVisible(find.byKey(const Key('menuSendLogs')));
        await tester.pumpAndSettle();
        // not connected to the PC (user 2026-12-12: away from home): the logs go through the phone's Share sheet
        var shared = 0;
        final m = tester.binding.defaultBinaryMessenger;
        m.setMockMethodCallHandler(
          const MethodChannel('plugins.flutter.io/path_provider'),
          (c) async => Directory.systemTemp.path,
        );
        m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/share'), (c) async {
          shared++;
          return 'com.google.android.gm';
        });
        addTearDown(() {
          m.setMockMethodCallHandler(const MethodChannel('plugins.flutter.io/path_provider'), null);
          m.setMockMethodCallHandler(const MethodChannel('dev.fluttercommunity.plus/share'), null);
        });
        await tester.tap(find.byKey(const Key('menuSendLogs')));
        for (var i = 0; i < 20 && find.byKey(const Key('logSendResult')).evaluate().isEmpty; i++) {
          await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
          await tester.pump();
        }
        expect(shared, 1);
        expect(find.byKey(const Key('logSendResult')), findsOneWidget);
        expect(find.textContaining('Logs Went Through Share'), findsOneWidget);
        if (shots != null) {
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/menu-logs-$name-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }
        await tester.tap(find.byKey(const Key('pageBack')).last);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byKey(const Key('meLook')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('meLook')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(Key('look-${dark ? 'light' : 'dark'}')));
        await tester.pump();
        expect(look.value, dark ? 'light' : 'dark');
      });
    }
  }
}
