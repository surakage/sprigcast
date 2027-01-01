// Away Mode on the phone (Petal's link board 2): one tap on Away, the amber bar on Home, Chat and the Deck with
// Back, and the list of what Away changed. Only on a PC that lists "away.mode".
//
// To also save pictures:  SHOTS=/some/folder flutter test test/away_mode_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup, goSetup;
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() => GoSetup.testAndroid = true);
  tearDown(() => GoSetup.testAndroid = null);

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 8; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 80));
    }
  }

  Future<(CompanionModel, FakeSprigCast)> open(
    WidgetTester tester, {
    required Size size,
    required String lang,
    required bool dark,
    List<String> features = const ['away.mode'],
  }) async {
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    for (final call in ['toggle', 'isEnabled']) {
      tester.binding.defaultBinaryMessenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    look.value = dark ? 'dark' : 'light';
    Canopy.use(dark);
    addTearDown(() => Canopy.use(true));
    appLang.value = lang;
    addTearDown(() => appLang.value = 'en');
    tester.view.physicalSize = size * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    goSetup.setMode('pc');
    var away = false;
    final since = DateTime(2027, 1, 1, 22, 42).millisecondsSinceEpoch ~/ 1000;
    Map<String, dynamic> status() => {
      'away': away,
      'since': away ? since : null,
      'did': {'hidden': away ? 2 : 0, 'muted': away ? 1 : 0, 'guard': away, 'bloom': false},
    };
    final pc = FakeSprigCast()
      ..answers['app.info'] = {'features': features}
      ..answers['stream.status'] = {
        'on': true,
        'seconds': 3725,
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
          {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
          {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
        ],
      }
      ..answers['sounds.list'] = {
        'sounds': [
          {'id': 's1', 'name': 'Mic', 'kind': 'audio_input', 'muted': false},
          {'id': 's2', 'name': 'Desktop', 'muted': false},
          {'id': 's3', 'name': 'Music', 'muted': true},
        ],
      }
      ..replies['away.status'] = ((_) => status());
    pc.replies['away.start'] = (_) {
      away = true;
      return status();
    };
    pc.replies['away.back'] = (_) {
      away = false;
      return status();
    };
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
          home: Home(model: model, onForget: () {}),
        ),
      ),
    );
    await tester.runAsync(() async => model.client.connect());
    await settle(tester);
    return (model, pc);
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/away-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }

  testWidgets('a PC without Away Mode shows no Away button', (tester) async {
    final (model, _) = await open(tester, size: const Size(412, 892), lang: 'en', dark: true, features: const []);
    expect(find.byKey(const Key('homeAway')), findsNothing);
    await close(tester, model);
  });

  testWidgets('the PC going away by itself (a hotkey) shows the bar; its Back shows it gone', (tester) async {
    final (model, pc) = await open(tester, size: const Size(412, 892), lang: 'en', dark: true);
    expect(find.byKey(const Key('awayBar')), findsNothing);
    pc.replies['away.start']!(const {});
    pc.event('away.changed', {'away': true, 'since': 1});
    await settle(tester);
    expect(find.byKey(const Key('awayBar')), findsOneWidget);
    pc.replies['away.back']!(const {});
    pc.event('away.changed', {'away': false});
    await settle(tester);
    expect(find.byKey(const Key('awayBar')), findsNothing);
    await close(tester, model);
  });

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('tablet-dark-en', const Size(800, 1280), 'en', true),
  ]) {
    testWidgets('Away on screen ($name)', (tester) async {
      final (model, pc) = await open(tester, size: size, lang: lang, dark: dark);
      final awayKey = find.byKey(const Key('homeAway'));
      await tester.ensureVisible(awayKey);
      await settle(tester);
      expect(awayKey, findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'home-$name');

      await tester.tap(awayKey);
      await settle(tester);
      expect(pc.got.where((m) => m['do'] == 'away.start'), hasLength(1));
      expect(model.awayMode, isTrue);
      expect(find.byKey(const Key('awayBar')), findsWidgets);
      expect(find.byKey(const Key('homeAway')), findsNothing);
      expect(tester.takeException(), isNull);
      await shot(tester, 'bar-home-$name');

      // the bar stays on Chat and the Deck
      for (final (tab, shotName) in [(t('Chat'), 'chat'), (t('Deck'), 'deck')]) {
        final tabs = find.text(tab);
        if (tabs.evaluate().isEmpty) continue; // a tablet shows Chat beside Home
        await tester.tap(tabs.last);
        await settle(tester);
        expect(find.byKey(const Key('awayBar')), findsWidgets);
        await shot(tester, 'bar-$shotName-$name');
      }
      await tester.tap(find.text(t('Home')).last);
      await settle(tester);

      // a tap on the bar: what Away changed
      await tester.tap(find.byKey(const Key('awayBar')).first);
      await settle(tester);
      expect(find.byKey(const Key('awaySheet')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'sheet-$name');
      await tester.tap(find.byKey(const Key('awaySheetBack')));
      await settle(tester);
      expect(pc.got.where((m) => m['do'] == 'away.back'), hasLength(1));
      expect(model.awayMode, isFalse);
      expect(find.byKey(const Key('awayBar')), findsNothing);
      await close(tester, model);
    });
  }
}
