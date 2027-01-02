// Control From Anywhere on screen (Petal's link board 1): the globe "Anywhere" mark on Home and the Deck, home-only
// keys leaving their place empty, "Sending…" on a key until the PC answers, PC Offline and Switched Off.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/anywhere_screens_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/anywhere.dart';
import 'package:sprigcast_companion/api/anywhere_rules.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup, goSetup;
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/me_tab.dart' show FromAnywherePage, MyPcPage;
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

  FakeSprigCast fake() => FakeSprigCast()
    ..answers['stream.status'] = {
      'on': true,
      'seconds': 3725,
      'places': [
        {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
        {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
        {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
      ],
    }
    ..answers['record.status'] = {'on': true, 'seconds': 3725}
    ..answers['blooms.list'] = {
      'blooms': [
        for (final (i, n) in const ['Starting Soon', 'Gaming', 'Be Right Back'].indexed)
          {
            'id': 'b$i',
            'name': n,
            'shapes': {'horizontal': 'b$i'},
            'onAir': i == 1 ? ['horizontal'] : [],
          },
      ],
    }
    ..answers['sounds.list'] = {
      'sounds': [
        {'id': 's1', 'name': 'Mic', 'kind': 'audio_input', 'muted': false},
        {'id': 's2', 'name': 'Music', 'muted': true},
      ],
    };

  Future<(CompanionModel, FakeSprigCast)> open(
    WidgetTester tester, {
    required Size size,
    required String lang,
    required bool dark,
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
    final pc = fake();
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
    // linked through the room now
    model.client.away = AwayNames(List.filled(32, 7));
    model.client.viaAnywhere = true;
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    model.notifyListeners();
    await settle(tester);
    return (model, pc);
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/anywhere-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }

  test('the deck knows which keys an away phone may press', () {
    expect(awayRule('stream.stop'), AwayRule.hold);
    expect(awayRule('bloom.show'), AwayRule.allowed);
    expect(awayRule('clip.save'), AwayRule.homeOnly);
  });

  for (final (name, size, lang) in [
    ('412-dark-en', const Size(412, 892), 'en'),
    ('320-dark-fr', const Size(320, 640), 'fr'),
  ]) {
    testWidgets('My PC shows the switch, and Go Live from anywhere holds ($name)', (tester) async {
      final (model, pc) = await open(tester, size: size, lang: lang, dark: true);
      final nav = tester.state<NavigatorState>(find.byType(Navigator).first);
      for (final on in [true, false]) {
        if (!on) {
          model.client.away = null; // switched off: this phone is linked at home
          model.client.viaAnywhere = false;
        }
        nav.push(MaterialPageRoute<void>(builder: (_) => MyPcPage(model: model)));
        await settle(tester);
        // From Anywhere is Me's row now, not a repeat on My PC (Petal, 3247 round 1)
        expect(find.byKey(const Key('pcAnywhere')), findsNothing);
        expect(tester.takeException(), isNull);
        await shot(tester, 'my-pc-${on ? 'on' : 'off'}-$name');
        nav.push(
          MaterialPageRoute<void>(
            builder: (_) => FromAnywherePage(model: model, code: 'cam'),
          ),
        );
        await settle(tester);
        expect(find.byKey(const Key('anywhereControl')), findsOneWidget);
        expect(find.text(on ? t('On') : t('Off')), findsWidgets);
        expect(tester.takeException(), isNull);
        await shot(tester, 'from-anywhere-${on ? 'on' : 'off'}-$name');
        nav.pop();
        await settle(tester);
        nav.pop();
        await settle(tester);
      }
      // not live: Go Live's hold card
      model.client.away = AwayNames(List.filled(32, 7));
      model.client.viaAnywhere = true;
      model.liveSince = null;
      // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      model.notifyListeners();
      await tester.tap(find.text(t('Deck')).last);
      await settle(tester);
      await tester.tap(find.text(t('Go Live')).first);
      await settle(tester);
      expect(find.text(t('Go Live?')), findsOneWidget);
      await shot(tester, 'hold-go-live-$name');
      await tester.tap(find.text(t('Cancel')).last);
      await settle(tester);
      await close(tester, model);
    });
  }

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('tablet-dark-en', const Size(800, 1200), 'en', true),
  ]) {
    testWidgets('from anywhere: the mark, the Deck, PC Offline and Switched Off ($name)', (tester) async {
      final (model, pc) = await open(tester, size: size, lang: lang, dark: dark);
      expect(model.viaAnywhere, isTrue);
      expect(find.text(t('Anywhere|phone link')), findsWidgets);
      expect(tester.takeException(), isNull);
      await shot(tester, 'home-$name');

      await tester.tap(find.text(t('Deck')).last);
      await settle(tester);
      expect(find.text(t('Clip')), findsNothing, reason: 'Clip is home only: its place stays empty');
      expect(find.text(t('Anywhere|phone link')), findsWidgets);
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-$name');

      // the hold cards: End Stream, Stop Recording (from anywhere Record needs the hold too)
      await tester.tap(find.text(t('End Stream')).first);
      await settle(tester);
      expect(find.text(t('End Stream?')), findsOneWidget);
      await shot(tester, 'hold-end-$name');
      await tester.tap(find.text(t('Cancel')).last);
      await settle(tester);
      await tester.tap(find.text(t('Recording|deck key')).first);
      await settle(tester);
      expect(find.text(t('Stop Recording?')), findsOneWidget);
      await shot(tester, 'hold-record-$name');
      await tester.tap(find.text(t('Cancel')).last);
      await settle(tester);

      // a key pressed from anywhere says Sending… until the PC answers
      pc.quiet = true;
      await tester.tap(find.text('Be Right Back').first);
      await settle(tester);
      expect(find.text(t('Sending…')), findsOneWidget);
      await shot(tester, 'sending-$name');
      pc.quiet = false;
      await tester.pump(const Duration(seconds: 16)); // the ask times out
      // its note ("took too long") isn't part of the next pictures
      tester.state<ScaffoldMessengerState>(find.byType(ScaffoldMessenger).first).clearSnackBars();
      await settle(tester);

      // the PC went while live
      model.client.viaAnywhere = false;
      model.client.pcInRoom = false;
      model.client.why = Why.pcOffline;
      model.lastLiveAt = DateTime(2027, 1, 1, 22, 58);
      model.link = Link.reconnecting;
      await tester.tap(find.text(t('Home')).last);
      // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      model.notifyListeners();
      await settle(tester);
      expect(find.byKey(const Key('pcOffline')), findsOneWidget);
      expect(
        find.textContaining(t('It was live at {0}. Your stream may have ended.', ['']).split(' ').first),
        findsWidgets,
      );
      expect(tester.takeException(), isNull);
      await shot(tester, 'pc-offline-$name');
      await tester.tap(find.text(t('Deck')).last);
      await settle(tester);
      await shot(tester, 'deck-pc-offline-$name');
      await tester.tap(find.text(t('Home')).last);
      await settle(tester);

      // switched off on the PC
      model.client.pcInRoom = null;
      model.client.away = null;
      model.anywhereSwitchedOff = true;
      model.link = Link.needsWifi;
      // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      model.notifyListeners();
      await settle(tester);
      expect(find.byKey(const Key('anywhereOff')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'switched-off-$name');
      await close(tester, model);
    });
  }
}
