// The phone's Alerts page (Petal's link board 3): six switches kept on the PC (alerts.settings), the amber
// Notifications Are Off row with Turn On, and the Stream Ends sheet a tap on that alert opens.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/alerts_page_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/phone_alerts.dart';
import 'package:sprigcast_companion/ui/alerts_page.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  const channel = MethodChannel('test/alerts-page');

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 8; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 80));
    }
  }

  Future<(CompanionModel, FakeSprigCast, List<MethodCall>)> open(
    WidgetTester tester, {
    required Size size,
    required String lang,
    required bool dark,
    String allowed = 'yes',
    bool sheet = false,
  }) async {
    FlutterSecureStorage.setMockInitialValues({});
    final calls = <MethodCall>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return call.method == 'status' ? {'allowed': allowed} : null;
    });
    look.value = dark ? 'dark' : 'light';
    Canopy.use(dark);
    addTearDown(() => Canopy.use(true));
    appLang.value = lang;
    addTearDown(() => appLang.value = 'en');
    tester.view.physicalSize = size * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final kinds = <String, bool>{for (final r in alertRows()) r.$1: true, 'needs': true}..['mic_away'] = false;
    final pc = FakeSprigCast()
      ..answers['app.info'] = {'features': const []}
      ..answers['break.get'] = {'endIn': 272, 'paused': false};
    pc.replies['alerts.settings'] = (d) {
      final set = d['set'];
      if (set is Map && set['kinds'] is Map) {
        (set['kinds'] as Map).forEach((k, v) => kinds['$k'] = v == true);
      }
      return {'on': true, 'kinds': kinds, 'again_minutes': 5};
    };
    pc.replies['break.pause'] = (_) => {'paused': true};
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.pumpWidget(
      RepaintBoundary(
        key: const ValueKey('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          locale: Locale(lang),
          supportedLocales: const [Locale('en'), Locale('es'), Locale('fr')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          home: sheet
              ? Builder(
                  builder: (context) => Scaffold(
                    body: Center(
                      child: TextButton(
                        key: const Key('go'),
                        onPressed: () => openAlert(context, model, 'ends_soon'),
                        child: const Text('go'),
                      ),
                    ),
                  ),
                )
              : AlertsPage(
                  model: model,
                  alerts: PhoneAlerts(channel: channel),
                ),
        ),
      ),
    );
    await tester.runAsync(() async => model.client.connect());
    await settle(tester);
    return (model, pc, calls);
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/alerts-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }

  testWidgets('the switches are the PC\'s, and a change goes to it', (tester) async {
    final (model, pc, _) = await open(tester, size: const Size(412, 892), lang: 'en', dark: true);
    expect(find.byKey(const Key('alertsOff')), findsNothing);
    for (final r in alertRows()) {
      expect(find.byKey(Key('alert-${r.$1}')), findsOneWidget);
    }
    await tester.tap(find.byKey(const Key('alert-frames')));
    await settle(tester);
    final sent = pc.got.lastWhere((m) => m['do'] == 'alerts.settings');
    expect(sent['data'], {
      'set': {
        'kinds': {'frames': false},
      },
    });
    await close(tester, model);
  });

  testWidgets('notifications off: the amber row, the list dimmed, Turn On opens the settings', (tester) async {
    final (model, pc, calls) = await open(tester, size: const Size(412, 892), lang: 'en', dark: true, allowed: 'no');
    expect(find.byKey(const Key('alertsOff')), findsOneWidget);
    await tester.tap(find.byKey(const Key('alert-frames')));
    await settle(tester);
    expect(
      pc.got.where((m) => m['do'] == 'alerts.settings' && m['data'] is Map && (m['data'] as Map).isNotEmpty),
      isEmpty,
    );
    await tester.tap(find.byKey(const Key('alertsTurnOn')));
    await settle(tester);
    expect(calls.map((c) => c.method), contains('settings'));
    await close(tester, model);
  });

  testWidgets('Stream Ends: Pause Timer pauses Break & End Guard', (tester) async {
    final (model, pc, _) = await open(tester, size: const Size(412, 892), lang: 'en', dark: true, sheet: true);
    await tester.tap(find.byKey(const Key('go')));
    await settle(tester);
    expect(find.text('Stream Ends in 4:32'), findsOneWidget);
    await tester.tap(find.byKey(const Key('pauseTimer')));
    await settle(tester);
    expect(pc.got.any((m) => m['do'] == 'break.pause' && (m['data'] as Map)['on'] == true), isTrue);
    await close(tester, model);
  });

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('tablet-dark-en', const Size(800, 1280), 'en', true),
  ]) {
    for (final allowed in ['yes', 'no']) {
      testWidgets('the page, notifications $allowed ($name)', (tester) async {
        final (model, _, _) = await open(tester, size: size, lang: lang, dark: dark, allowed: allowed);
        expect(tester.takeException(), isNull);
        await shot(tester, '${allowed == 'yes' ? 'page' : 'off'}-$name');
        await close(tester, model);
      });
    }
    testWidgets('the Stream Ends sheet ($name)', (tester) async {
      final (model, _, _) = await open(tester, size: size, lang: lang, dark: dark, sheet: true);
      await tester.tap(find.byKey(const Key('go')));
      await settle(tester);
      expect(tester.takeException(), isNull);
      await shot(tester, 'ends-soon-$name');
      await close(tester, model);
    });
  }
}
