// Away Mode on the phone (Petal's link board 2): one tap on Away, the amber bar on Home, Chat and the Deck with
// Back, and the list of what Away changed. Only on a PC that lists "away.mode".
//
// To also save pictures:  SHOTS=/some/folder flutter test test/away_mode_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/anywhere.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/deck/deck.dart';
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
    bool micBackOn = false,
    bool longNames = false,
  }) async {
    FlutterSecureStorage.setMockInitialValues({
      'whatsNewSeen': whatsNew.first.id,
      'firstRunSeen': 'yes',
      'deck': jsonEncode([
        DeckPage('Main', const [
          DeckKey(KeyKind.live),
          DeckKey(KeyKind.record),
          DeckKey(KeyKind.job, id: 'away'),
          DeckKey(KeyKind.mark),
        ]).toJson(),
      ]),
    });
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
    final off = <String>{};
    final since = DateTime(2027, 1, 1, 22, 42).millisecondsSinceEpoch ~/ 1000;
    Map<String, dynamic> status() => {
      'away': away,
      'since': away ? since : null,
      'did': {'hidden': away ? 2 : 0, 'muted': away ? 1 : 0, 'guard': away, 'bloom': false},
      'off': [...off],
      'names': {
        'hide': ['Webcam', 'Webcam Tall'],
        'mute': ['Mic'],
        'guard': true,
        'bloom': 'Be Right Back',
      },
      'micOn': away && micBackOn,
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
    if (longNames) {
      pc.answers['blooms.list'] = {
        'blooms': [
          for (final (i, n) in const [
            'Starting Soon',
            'Gaming With Friends Tonight',
            'Just Chatting With Chat',
          ].indexed)
            {
              'id': 'b$i',
              'name': n,
              'shapes': {'horizontal': 'b$i'},
              'onAir': i == 1 ? ['horizontal'] : [],
            },
        ],
      };
    }
    pc.replies['away.start'] = (_) {
      away = true;
      // a true picture: the mic Away mutes is muted (unless the test turns it back on)
      if (!micBackOn) (pc.answers['sounds.list']!['sounds'] as List<Map<String, dynamic>>).first['muted'] = true;
      return status();
    };
    pc.replies['away.back'] = (_) {
      away = false;
      off.clear();
      return status();
    };
    pc.replies['away.toggle'] = (d) => away ? pc.replies['away.back']!(d) : pc.replies['away.start']!(d);
    pc.replies['away.set'] = (d) {
      if (d['on'] == true) {
        off.remove('${d['part']}');
      } else {
        off.add('${d['part']}');
      }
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
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('375-dark-fr', const Size(375, 667), 'fr', true),
  ]) {
    for (final away in [false, true]) {
      testWidgets('long bloom names are never cut, away $away ($name)', (tester) async {
        final (model, _) = await open(tester, size: size, lang: lang, dark: dark, longNames: true);
        if (away) {
          await tester.tap(find.byKey(const Key('homeAway')));
          await settle(tester);
        }
        expect(tester.takeException(), isNull);
        for (final w in tester.widgetList<Text>(find.byType(Text))) {
          if (!'${w.data}'.contains('With')) continue;
          expect(w.overflow, isNot(TextOverflow.ellipsis), reason: w.data);
          expect(w.softWrap, isNot(false), reason: w.data);
        }
        expect(find.textContaining('With'), findsWidgets);
        // pictures level in a row, whichever names wrap (Petal)
        final pics = [
          for (var i = 0; i < 3; i++)
            tester.getRect(find.descendant(of: find.byKey(Key('tile-b$i')), matching: find.byType(Stack)).first),
        ];
        for (final r in pics) {
          expect(r.height, moreOrLessEquals(pics.first.height, epsilon: 0.5));
          expect(r.top, moreOrLessEquals(pics.first.top, epsilon: 0.5));
        }
        // Clip, Mark and Away: one text size (Petal)
        if (!away) {
          final tall = [
            for (final k in const ['homeClip', 'homeMark', 'homeAway'])
              tester.getRect(find.descendant(of: find.byKey(Key(k)), matching: find.byType(RichText)).first).height,
          ];
          for (final h in tall) {
            expect(h, moreOrLessEquals(tall.first, epsilon: 0.5), reason: '$tall');
          }
        }
        await shot(tester, 'long-names-${away ? 'away-' : ''}$name');
        await close(tester, model);
      });
    }
  }

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('tablet-dark-en', const Size(800, 1280), 'en', true),
  ]) {
    testWidgets('a mic Away muted, on again: the bar says so ($name)', (tester) async {
      final (model, _) = await open(tester, size: size, lang: lang, dark: dark, micBackOn: true);
      await tester.tap(find.byKey(const Key('homeAway')));
      await settle(tester);
      expect(find.byKey(const Key('awayMicOn')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'bar-mic-on-$name');
      expect(tester.getRect(find.byKey(const Key('awayBack')).first).right, lessThanOrEqualTo(size.width));
      await tester.tap(find.text(t('Chat')).last);
      await settle(tester);
      expect(find.byKey(const Key('awayMicOn')), findsOneWidget);
      await shot(tester, 'bar-mic-on-chat-$name');
      await tester.tap(find.text(t('Deck')).last);
      await settle(tester);
      expect(find.byKey(const Key('awayMicOn')), findsOneWidget);
      await shot(tester, 'bar-mic-on-deck-$name');
      await close(tester, model);
    });
  }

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
      pc.event('sound.changed', {'id': 's1', 'muted': true});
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
      expect(find.text('Webcam, Webcam Tall'), findsOneWidget);
      await shot(tester, 'sheet-$name');
      await tester.tap(find.byKey(const Key('awayGuard')));
      await settle(tester);
      expect(pc.got.where((m) => m['do'] == 'away.set'), hasLength(1));
      expect(model.awayOff, {'guard'});
      await tester.tap(find.byKey(const Key('awaySheetBack')));
      await settle(tester);
      expect(model.awayMode, isFalse);
      // the Away key off, then Away from anywhere: the globe line and the bar together, Clip gone
      await tester.tap(find.text(t('Deck')).last);
      await settle(tester);
      await shot(tester, 'deck-key-off-$name');
      await tester.tap(find.text(t('Away|mode')).first);
      expect(find.text(t('Away and Back')), findsNothing);
      await settle(tester);
      pc.event('away.changed', {'away': true}); // as the PC tells every app
      await settle(tester);
      expect(model.awayMode, isTrue);
      model.client.away = AwayNames(List.filled(32, 7));
      model.client.viaAnywhere = true;
      // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      model.notifyListeners();
      await settle(tester);
      await shot(tester, 'deck-key-on-anywhere-$name');
      await tester.tap(find.text(t('Home')).last);
      await settle(tester);
      expect(find.byKey(const Key('homeClip')), findsNothing);
      await shot(tester, 'home-anywhere-$name');
      await tester.tap(find.byKey(const Key('awayBack')).first);
      await settle(tester);
      expect(pc.got.where((m) => m['do'] == 'away.back'), hasLength(2));
      expect(model.awayMode, isFalse);
      expect(find.byKey(const Key('awayBar')), findsNothing);
      await close(tester, model);
    });
  }
}
