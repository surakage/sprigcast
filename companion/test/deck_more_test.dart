// The Deck's newer keys (user 2026-12-27: "update the stream deck, api and mobile deck options"): the Stream Deck's
// jobs (pause recording, deaths, timers, breaks...), the games, gardens, paths, one place, and Louder / Quieter on a
// sound. A plugin's or game's keys show only when the PC has its action (app.actions).
//
// To also save pictures:  SHOTS=/some/folder flutter test test/deck_more_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/deck/deck.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/deck_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  test('new keys keep what they press', () {
    for (final k in const [
      DeckKey(KeyKind.job, id: 'deaths-add'),
      DeckKey(KeyKind.garden, id: 'Gaming', label: 'Gaming'),
      DeckKey(KeyKind.path, id: 'Live', label: 'Live'),
      DeckKey(KeyKind.place, id: 'out-4', label: 'Twitch', op: 'stop'),
      DeckKey(KeyKind.sound, id: 's1', label: 'Mic', op: 'louder'),
    ]) {
      final back = DeckKey.fromJson(k.toJson())!;
      expect((back.kind, back.id, back.label, back.op), (k.kind, k.id, k.label, k.op));
    }
    expect(DeckKey.fromJson({'kind': 'sound', 'id': 's1', 'op': 'brighter'})!.op, 'toggle');
    expect(const DeckKey(KeyKind.job, id: 'deaths-add').title, 'Death +1');
    expect(const DeckKey(KeyKind.job, id: 'nope').title, 'nope'); // from a newer phone: still shows something
    // every job has its own id and a Spanish and French name (its words aren't t('...') in the code, so the
    // i18n check can't see them)
    expect(deckJobs.map((j) => j.id).toSet().length, deckJobs.length);
    for (final lang in ['es', 'fr']) {
      final words = (jsonDecode(File('lang/$lang.json').readAsStringSync()) as Map).keys.toSet();
      for (final w in [...deckJobs.map((j) => j.label), jobRecording, jobCounters, jobChat, jobGames, jobPlugins]) {
        expect(words, contains(w), reason: '$lang: $w');
      }
    }
  });

  Future<(CompanionModel, FakeSprigCast)> connect(WidgetTester tester) async {
    final pc = FakeSprigCast()
      ..answers['gardens.list'] = {
        'garden': 'Main',
        'gardens': ['Main', 'Gaming'],
      }
      ..answers['paths.list'] = {
        'path': 'Live',
        'paths': ['Live', 'Test Path'],
      }
      ..answers['places.list'] = {
        'places': [
          {'id': 'out-4', 'service': 'twitch', 'name': 'Twitch', 'on': true},
          {'id': 'out-9', 'service': 'kick', 'name': 'Kick', 'on': false},
        ],
      }
      ..answers['app.actions'] = {
        'actions': [
          for (final a in ['garden.switch', 'path.switch', 'deaths.add', 'deaths.reset', 'record.toggle_pause'])
            {'do': a, 'about': '', 'fields': {}},
        ],
      }
      ..answers['sounds.list'] = {
        'sounds': [
          {'id': 's1', 'name': 'Mic', 'muted': false},
        ],
      }
      ..answers['deaths.add'] = {'count': 1};
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.runAsync(() async => model.client.connect());
    for (var i = 0; i < 20 && model.blooms.isEmpty; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 20));
    }
    return (model, pc);
  }

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 5; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final image = await boundary.toImage(pixelRatio: 2);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  for (final lang in ['en', 'es', 'fr']) {
    for (final (name, size) in [('915', const Size(915, 412)), ('568', const Size(568, 320))]) {
      testWidgets('new keys: add, press, only what the PC has, $lang $name', (tester) async {
        FlutterSecureStorage.setMockInitialValues({});
        appLang.value = lang;
        addTearDown(() => appLang.value = 'en');
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(true);
        final (model, pc) = await connect(tester);
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: Scaffold(body: DeckTab(model: model, turn: false)),
            ),
          ),
        );
        await settle(tester);
        await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
        await settle(tester);
        // only what the PC has: its deaths and recording keys, not a plugin it hasn't added
        await shot(tester, 'deck-more-add-$lang-$name');
        for (final (word, there) in [
          (t('Death +1'), true),
          (t('Reset Deaths'), true),
          (t('Show Deaths'), false),
          (t('Pause Recording'), true),
          (t('Pause Throws'), false),
          (t('Start Break'), false),
        ]) {
          await tester.enterText(find.byType(TextField), word);
          await settle(tester);
          expect(find.bySemanticsLabel(word), there ? findsWidgets : findsNothing, reason: word);
        }
        await tester.enterText(find.byType(TextField), t('Death +1').toLowerCase());
        await settle(tester);
        await shot(tester, 'deck-more-find-$lang-$name');
        expect(tester.takeException(), isNull);

        await tester.tap(find.text(t('Death +1')));
        await settle(tester);
        pc.got.clear();
        await tester.tap(find.text(t('Death +1')));
        await settle(tester);
        expect(pc.got.any((m) => m['do'] == 'deaths.add'), isTrue);
        // its message floats above the buttons now (Petal's review 7): out of the way before the next key is added
        ScaffoldMessenger.of(tester.element(find.text(t('Death +1')).first)).removeCurrentSnackBar();
        await settle(tester);

        // a garden key
        await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
        await settle(tester);
        await tester.enterText(find.byType(TextField), 'gaming');
        await settle(tester);
        expect(find.text(t('Gardens').toUpperCase()), findsOneWidget);
        await tester.tap(find.text('Gaming'));
        await settle(tester);
        pc.got.clear();
        await tester.tap(find.text('Gaming'));
        await settle(tester);
        expect(pc.got.any((m) => m['do'] == 'garden.switch' && (m['data'] as Map)['garden'] == 'Gaming'), isTrue);

        // a place key: only the switched-on Twitch is offered; off air it says to go live first
        await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
        await settle(tester);
        await tester.enterText(find.byType(TextField), 'Kick');
        await settle(tester);
        expect(find.bySemanticsLabel('Kick'), findsNothing); // switched off on the PC
        await tester.enterText(find.byType(TextField), 'twitch');
        await settle(tester);
        expect(find.text(t('Places').toUpperCase()), findsOneWidget);
        await tester.tap(find.text('Twitch'));
        await settle(tester);
        await shot(tester, 'deck-more-keys-$lang-$name');
        pc.got.clear();
        ScaffoldMessenger.of(tester.element(find.byType(DeckTab))).clearSnackBars(); // the earlier presses' notes
        await tester.pump(const Duration(seconds: 1));
        await tester.tap(find.text('Twitch'));
        await settle(tester);
        expect(pc.got.where((m) => '${m['do']}'.startsWith('place.')), isEmpty);
        await tester.pump(const Duration(seconds: 1));
        expect(find.text(t('Go live first. Then this starts or stops {0} on its own.', ['Twitch'])), findsOneWidget);

        // its settings: Start / Stop, Start, Stop
        await tester.longPress(find.text('Twitch'));
        await settle(tester);
        expect(find.byKey(const Key('placeOp-stop')), findsOneWidget);
        await shot(tester, 'deck-more-place-settings-$lang-$name');
        expect(tester.takeException(), isNull);

        model.client.close();
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 40));
      });
    }
  }

  testWidgets('a Louder sound key asks sound.volume up 3 dB', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    tester.view.physicalSize = const Size(915, 412) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final (model, pc) = await connect(tester);
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(body: DeckTab(model: model, turn: false)),
      ),
    );
    await settle(tester);
    final sound = model.sounds.first;
    await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
    await settle(tester);
    await tester.enterText(find.byType(TextField), sound.name);
    await settle(tester);
    await tester.tap(find.text(sound.name).last);
    await settle(tester);
    await tester.longPress(find.text(sound.name).first);
    await settle(tester);
    await tester.tap(find.byKey(const Key('soundOp-louder')));
    await tester.pump();
    await tester.scrollUntilVisible(
      find.widgetWithText(CanopyButton, t('Save')),
      80,
      scrollable: find.ancestor(of: find.byKey(const Key('soundOp-louder')), matching: find.byType(Scrollable)).first,
    );
    await tester.tap(find.widgetWithText(CanopyButton, t('Save')));
    await settle(tester);
    pc.got.clear();
    await tester.tap(find.text(sound.name).first);
    await settle(tester);
    final asked = pc.got.where((m) => m['do'] == 'sound.volume').toList();
    expect(asked, hasLength(1));
    expect((asked.single['data'] as Map)['change'], soundStepDb);
    expect(find.byIcon(Icons.volume_up_rounded), findsWidgets);
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 40));
  });

  // for Petal: the whole Add a Button list on a PC that has every plugin, upright, each language
  for (final lang in ['en', 'es', 'fr']) {
    testWidgets('the whole Add a Button list, $lang', (tester) async {
      FlutterSecureStorage.setMockInitialValues({});
      appLang.value = lang;
      addTearDown(() => appLang.value = 'en');
      tester.view.physicalSize = const Size(412, 3400) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(true);
      final (model, pc) = await connect(tester);
      pc.answers['app.actions'] = {
        'actions': [
          for (final a in [...deckJobs.map((j) => j.does), 'garden.switch']) {'do': a, 'about': '', 'fields': {}},
        ],
      };
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: Scaffold(body: DeckTab(model: model, turn: false)),
          ),
        ),
      );
      await settle(tester);
      await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
      await settle(tester);
      for (final j in deckJobs) {
        expect(find.text(t(j.label)), findsWidgets, reason: j.label);
      }
      await shot(tester, 'deck-more-all-$lang');
      expect(tester.takeException(), isNull);
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }
}
