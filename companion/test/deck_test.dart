// Deck: a starter deck from the PC's blooms and sounds, keys with live state, a tap presses, "+" adds a button in
// that slot, a long press opens the key's settings. Sideways (915 x 412) and the smallest phone sideways (568 x 320).
//
// To also save pictures:  SHOTS=/some/folder flutter test test/deck_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/deck/deck.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/deck_chat.dart';
import 'package:sprigcast_companion/ui/deck_tab.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/whats_new.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  test('portrait deck is 3 across, landscape 5 across', () {
    expect(deckAcross(320, 500), 3);
    expect(deckAcross(440, 700), 3);
    expect(deckAcross(800, 360), 5);
    expect(deckAcross(400, 400), 5);
  });

  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  test('the starter deck: Main with the stream keys and blooms, Sounds with the mutes', () {
    final blooms = [
      for (var i = 0; i < 12; i++) Bloom('b$i', 'Bloom $i', {'horizontal'}, {}, false),
    ];
    final deck = starterDeck(blooms, [Sound('s1', 'Mic', false), Sound('s2', 'Music', true)]);
    expect(deck.map((p) => p.name), ['Main', 'Sounds']);
    expect(deck.first.slots.first!.kind, KeyKind.live);
    expect(deck.first.slots.last!.kind, KeyKind.mark); // Go Live, Record, Clip, 11 blooms, Mark = 15
    expect(deck.last.slots.whereType<DeckKey>().map((k) => k.title), ['Mic', 'Music']);
    expect(newPageName(deck), 'Page 3');
    final back = DeckPage.fromJson(deck.first.toJson())!;
    expect(back.slots.map((k) => k?.title), deck.first.slots.map((k) => k?.title));
    expect(back.name, 'Main');
  });

  Future<(CompanionModel, FakeSprigCast)> connect(WidgetTester tester, {int moreBlooms = 0}) async {
    final pc = FakeSprigCast()
      ..answers['stream.status'] = {
        'on': true,
        'seconds': 5051,
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
        ],
      }
      ..answers['record.status'] = {'on': true, 'seconds': 728}
      ..answers['blooms.list'] = {
        'blooms': [
          {
            'id': 'b1',
            'name': 'Gaming',
            'shapes': {'horizontal': 'b1'},
            'onAir': ['horizontal'],
          },
          {
            'id': 'b2',
            'name': 'Just Chatting',
            'shapes': {'horizontal': 'b2'},
            'onAir': [],
          },
          {
            'id': 'b3',
            'name': 'Be Right Back',
            'shapes': {'horizontal': 'b3'},
            'onAir': [],
          },
          for (final (i, name) in const [
            'Starting Soon',
            'Ending',
            'Intermission',
            'Camera Only',
            'Screen Only',
            'Map Zoom',
            'Boss Fight',
            'Lobby',
          ].take(moreBlooms).indexed)
            {
              'id': 'x$i',
              'name': name,
              'shapes': {'horizontal': 'x$i'},
              'onAir': [],
            },
        ],
      }
      ..answers['sounds.list'] = {
        'sounds': [
          {'id': 's1', 'name': 'Mic', 'muted': true},
          {'id': 's2', 'name': 'Music', 'muted': false},
        ],
      }
      ..answers['chat.recent'] = {
        'lines': [
          for (final (i, (p, u, t)) in const [
            ('twitch', 'MossyMoth', 'that boss fight was wild'),
            ('kick', 'acornpal', 'gg everyone'),
            ('twitch', 'pip_fan', 'the new overlay looks so clean'),
            ('tiktok', 'fernleaf.tt', 'hi from TikTok!'),
            ('twitch', 'night_owl', 'can you show the map again?'),
          ].indexed)
            {'platform': p, 'id': '$i', 'user': u, 'userId': 'u$i', 'text': t},
        ],
        'reading': {'twitch': 'live'},
      }
      ..answers['media.list'] = {
        'media': [
          {'media': 'Intro Music', 'id': 'm1', 'state': 'stopped'},
          {'media': 'Air Horn', 'id': 'm2', 'state': 'paused'},
        ],
      }
      ..answers['hotkey.list'] = {
        'hotkeys': [
          {'id': 'break.start', 'about': 'Start Break'},
        ],
      };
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

  // Hawthorn 2026-12-23: opened before the PC's blooms came, the first deck was saved without them for good
  testWidgets('a first Deck opened before the blooms are here gets them when they come', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    final (model, _) = await connect(tester);
    final blooms = [...model.blooms];
    expect(blooms, isNotEmpty);
    model.blooms.clear();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: DeckTab(model: model, turn: false)),
      ),
    );
    await settle(tester);
    expect(find.text('End Stream'), findsWidgets);
    expect(await const DeckKeeper().load(), isNull, reason: 'nothing is kept without the blooms');
    model.blooms.addAll(blooms);
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    model.notifyListeners();
    await settle(tester);
    final kept = (await const DeckKeeper().load())!;
    expect(
      [
        for (final k in kept.first.slots)
          if (k?.kind == KeyKind.bloom) k!.id,
      ],
      [for (final b in blooms) b.id],
    );
    expect(find.text(blooms.first.name), findsWidgets);
    await tester.pumpWidget(const SizedBox());
    model.dispose();
  });

  // 313 bug: turning sideways moves the Deck beside the tab rail, so a new Deck started before the old one went, and
  // the old one's "back upright" came last: the app flipped back and stayed upright.
  testWidgets('the Deck stays sideways when it moves beside the rail', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    // a phone (a tablet turns freely, so the Deck asks for nothing there)
    tester.view.physicalSize = const Size(892, 412) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final asked = <List>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'SystemChrome.setPreferredOrientations') asked.add(call.arguments as List);
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    final (model, _) = await connect(tester);
    Widget app(bool rail) => MaterialApp(
      home: Scaffold(
        body: rail
            ? Row(
                children: [
                  const SizedBox(width: 76),
                  Expanded(child: DeckTab(model: model)),
                ],
              )
            : DeckTab(model: model),
      ),
    );
    await tester.pumpWidget(app(false));
    await settle(tester);
    expect(asked.last, contains('DeviceOrientation.landscapeLeft'));
    await tester.pumpWidget(app(true)); // turned sideways: the Deck moves beside the rail
    await settle(tester);
    expect(asked.last, contains('DeviceOrientation.landscapeLeft'), reason: 'still sideways');
    await tester.pumpWidget(MaterialApp(home: const Scaffold())); // left the Deck: upright again
    await settle(tester);
    expect(asked.last, ['DeviceOrientation.portraitUp']);
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 40));
  });

  for (final (name, size) in [('915', const Size(915, 412)), ('568', const Size(568, 320))]) {
    for (final dark in [true, false]) {
      testWidgets('deck on $name, ${dark ? 'Dark' : 'Light'}', (tester) async {
        FlutterSecureStorage.setMockInitialValues({});
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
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
        expect(find.text('End Stream'), findsOneWidget);
        expect(find.text('On Air'), findsOneWidget); // Gaming
        expect(find.text('1:24:11'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'deck-${dark ? 'dark' : 'light'}-$name');

        // a tap presses
        await tester.tap(find.text('Just Chatting'));
        await settle(tester);
        expect(pc.got.any((m) => m['do'] == 'bloom.show' && (m['data'] as Map)['bloom'] == 'b2'), isTrue);

        // "+" picks a button for that slot
        await tester.tap(find.bySemanticsLabel('Add a button here').first);
        await settle(tester);
        expect(find.text('Add a Button'), findsOneWidget);
        await shot(tester, 'deck-add-${dark ? 'dark' : 'light'}-$name');
        await tester.enterText(find.byType(TextField), 'break');
        await settle(tester);
        await tester.tap(find.text('Start Break'));
        await settle(tester);
        expect(find.text('Start Break'), findsOneWidget);

        // a long press opens its settings
        await tester.longPress(find.text('Start Break'));
        await settle(tester);
        expect(find.text('Hold to Confirm'), findsOneWidget);
        await shot(tester, 'deck-settings-${dark ? 'dark' : 'light'}-$name');
        await tester.ensureVisible(find.text('Remove'));
        await tester.pump();
        await tester.tap(find.text('Remove'));
        await settle(tester);
        expect(find.text('Start Break'), findsNothing);
        expect(tester.takeException(), isNull);

        model.client.close();
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 40));
      });
    }
  }

  // user 2026-12-19: play and pause sound files from the Deck (Root: media.toggle / restart / stop, media.changed)
  test('a video or sound file key keeps what it presses', () {
    const k = DeckKey(KeyKind.media, id: 'm1', label: 'Intro Music', op: 'restart');
    final back = DeckKey.fromJson(k.toJson())!;
    expect((back.kind, back.id, back.op), (KeyKind.media, 'm1', 'restart'));
    expect(DeckKey.fromJson({'kind': 'media', 'id': 'm1'})!.op, 'toggle');
    expect(DeckKey.fromJson({'kind': 'media', 'id': 'm1', 'op': 'explode'})!.op, 'toggle');
    expect(const DeckKey(KeyKind.media, id: 'm1').toJson().containsKey('op'), isFalse);
  });

  // user 2026-12-19 "make sure nothing is clipped": a small phone sideways (568 x 320) and a big one
  for (final (name, size) in [('915', const Size(915, 412)), ('568', const Size(568, 320))]) {
    testWidgets('sound file keys: add, play/pause, light up while playing, From Start and Stop, $name', (tester) async {
      FlutterSecureStorage.setMockInitialValues({});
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
      expect(model.media.map((f) => f.name), ['Intro Music', 'Air Horn']);
      await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
      await settle(tester);
      await tester.enterText(find.byType(TextField), 'intro');
      await settle(tester);
      expect(find.text(t('Videos & Sound Files').toUpperCase()), findsOneWidget);
      await shot(tester, 'deck-media-add-$name');
      await tester.tap(find.text('Intro Music'));
      await settle(tester);
      pc.got.clear();
      await tester.tap(find.text('Intro Music'));
      await settle(tester);
      expect(pc.got.any((m) => m['do'] == 'media.toggle' && (m['data'] as Map)['media'] == 'm1'), isTrue);

      // the PC says it plays: the key shows Pause and Playing
      pc.event('media.changed', {'media': 'Intro Music', 'id': 'm1', 'state': 'playing'});
      await settle(tester);
      expect(model.mediaFile('m1')!.playing, isTrue);
      expect(find.text(t('Playing')), findsOneWidget);
      expect(find.byIcon(Icons.pause_rounded), findsOneWidget);
      await shot(tester, 'deck-media-playing-$name');

      // From Start
      await tester.longPress(find.text('Intro Music'));
      await settle(tester);
      expect(find.text(t('Play / Pause')), findsOneWidget);
      await shot(tester, 'deck-media-settings-$name');
      await tester.tap(find.byKey(const Key('mediaOp-restart')));
      await tester.pump();
      // the settings list builds as it scrolls: on a short phone Save is further down
      await tester.scrollUntilVisible(
        find.widgetWithText(CanopyButton, t('Save')),
        80,
        scrollable: find
            .ancestor(of: find.byKey(const Key('mediaOp-restart')), matching: find.byType(Scrollable))
            .first,
      );
      await tester.pump();
      await tester.tap(find.widgetWithText(CanopyButton, t('Save')));
      await settle(tester);
      pc.got.clear();
      await tester.tap(find.text('Intro Music'));
      await settle(tester);
      expect(pc.got.any((m) => m['do'] == 'media.restart'), isTrue);
      expect(find.byIcon(Icons.replay_rounded), findsOneWidget);
      expect(tester.takeException(), isNull);

      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }

  // user 2026-12-20: Wi-Fi lights from the Deck (PC Tools > Lights, SprigCast 0.7: lights.set / lights.color)
  test('a light key keeps what it presses and its color', () {
    const k = DeckKey(KeyKind.light, id: 'lifx:b', label: 'Strip', op: 'color', color: '#8000ff');
    final back = DeckKey.fromJson(k.toJson())!;
    expect((back.kind, back.id, back.op, back.color), (KeyKind.light, 'lifx:b', 'color', '#8000ff'));
    expect(DeckKey.fromJson({'kind': 'light', 'id': '*', 'op': 'restart'})!.op, 'toggle');
    expect(DeckKey.fromJson({'kind': 'media', 'id': 'm1', 'op': 'dimmer'})!.op, 'toggle');
    expect(lightShade('#ff0000'), const Color(0xFFFF0000));
    expect(lightShade('warm'), isNotNull);
    expect(lightShade('nope'), isNull);
  });

  for (final (name, size) in [('915', const Size(915, 412)), ('568', const Size(568, 320))]) {
    testWidgets('light keys: add, on and off, lit while on, a color, $name', (tester) async {
      FlutterSecureStorage.setMockInitialValues({});
      tester.view.physicalSize = size * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(true);
      final (model, pc) = await connect(tester);
      pc
        ..answers['lights.list'] = {
          'lights': [
            {'id': 'elgato:a', 'name': 'Key Light', 'on': false, 'color': '', 'colors': false},
            {'id': 'lifx:b', 'name': 'Strip', 'on': true, 'color': '#8000ff', 'colors': true},
          ],
        }
        ..answers['lights.set'] = {
          'states': [
            {'id': 'elgato:a', 'name': 'Key Light', 'on': true, 'color': '', 'colors': false},
          ],
        }
        ..answers['lights.color'] = {
          'states': [
            {'id': 'lifx:b', 'name': 'Strip', 'on': true, 'color': '#00ffff', 'colors': true},
          ],
        };
      await tester.runAsync(model.loadLights);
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
      expect(model.lights.map((l) => l.name), ['Key Light', 'Strip']);
      await tester.tap(find.bySemanticsLabel(t('Add a button here')).first);
      await settle(tester);
      await tester.enterText(find.byType(TextField), 'light'); // just the lights: many keys have an l now
      await settle(tester);
      expect(find.text(t('Lights').toUpperCase()), findsOneWidget);
      expect(find.text(t('All Lights')), findsOneWidget);
      await shot(tester, 'deck-lights-add-$name');
      await tester.tap(find.text('Key Light'));
      await settle(tester);
      expect(find.text(t('Off')), findsOneWidget);
      pc.got.clear();
      await tester.tap(find.text('Key Light'));
      await settle(tester);
      expect(
        pc.got.any(
          (m) =>
              m['do'] == 'lights.set' &&
              (m['data'] as Map)['light'] == 'elgato:a' &&
              (m['data'] as Map)['on'] == 'toggle',
        ),
        isTrue,
      );
      expect(model.light('elgato:a')!.on, isTrue);
      expect(find.text(t('On')), findsOneWidget);
      await shot(tester, 'deck-lights-on-$name');

      // a white-only light offers whites only for Color
      await tester.longPress(find.text('Key Light'));
      await settle(tester);
      await tester.tap(find.byKey(const Key('lightOp-color')));
      await tester.pump();
      await tester.scrollUntilVisible(
        find.byKey(const Key('swatch-cool')),
        80,
        scrollable: find.ancestor(of: find.byKey(const Key('lightOp-color')), matching: find.byType(Scrollable)).first,
      );
      await tester.pump();
      expect(find.byKey(const Key('swatch-warm')), findsOneWidget);
      expect(find.byKey(const Key('swatch-#ff0000')), findsNothing);
      await tester.tap(find.byKey(const Key('swatch-cool')));
      await tester.pump();
      await shot(tester, 'deck-lights-settings-$name');
      await tester.scrollUntilVisible(
        find.widgetWithText(CanopyButton, t('Save')),
        80,
        scrollable: find.ancestor(of: find.byKey(const Key('lightOp-color')), matching: find.byType(Scrollable)).first,
      );
      await tester.pump();
      await tester.tap(find.widgetWithText(CanopyButton, t('Save')));
      await settle(tester);
      pc.got.clear();
      await tester.tap(find.text('Key Light'));
      await settle(tester);
      expect(pc.got.any((m) => m['do'] == 'lights.color' && (m['data'] as Map)['color'] == 'cool'), isTrue);
      expect(tester.takeException(), isNull);

      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }

  for (final dark in [true, false]) {
    testWidgets('the whole app on the Deck, sideways, ${dark ? 'Dark' : 'Light'}', (tester) async {
      FlutterSecureStorage.setMockInitialValues({'firstRunSeen': 'yes', 'whatsNewSeen': whatsNew.first.id});
      tester.view.physicalSize = const Size(915, 412) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      final (model, _) = await connect(tester);
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: Home(model: model, onForget: () {}, startTab: 4),
          ),
        ),
      );
      await settle(tester);
      expect(find.text('End Stream'), findsOneWidget);
      expect(find.text('Deck'), findsNWidgets(2)); // the title and the rail
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-app-${dark ? 'dark' : 'light'}-915');
      expect(find.text('Main'), findsOneWidget);

      // swipe to Sounds, then past the last page to New Page, and make one
      await tester.fling(find.byType(PageView), const Offset(-600, 0), 1500);
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 300));
      }
      await settle(tester);
      expect(find.text('Sounds'), findsOneWidget);
      expect(find.text('Muted'), findsOneWidget); // Mic
      await shot(tester, 'deck-sounds-${dark ? 'dark' : 'light'}-915');
      await tester.fling(find.byType(PageView), const Offset(-600, 0), 1500);
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 300));
      }
      await settle(tester);
      expect(find.text('New Page'), findsWidgets);
      await tester.tap(find.byIcon(Icons.add_rounded).last);
      await settle(tester);
      expect(find.text('Page 3'), findsOneWidget);
      await shot(tester, 'deck-newpage-${dark ? 'dark' : 'light'}-915');
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }

  for (final (name, size, dark) in [
    ('915', const Size(915, 412), true),
    ('915', const Size(915, 412), false),
    ('568', const Size(568, 320), true),
  ]) {
    testWidgets('chat over the Deck: small, big, minimized, keys still work, $name ${dark ? 'Dark' : 'Light'}', (
      tester,
    ) async {
      FlutterSecureStorage.setMockInitialValues({'firstRunSeen': 'yes', 'whatsNewSeen': whatsNew.first.id});
      deckChat.reset();
      addTearDown(deckChat.reset);
      tester.view.physicalSize = size * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      addTearDown(() => Canopy.use(true));
      final (model, pc) = await connect(tester);
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: Home(model: model, onForget: () {}, startTab: 4),
          ),
        ),
      );
      await settle(tester);
      final look = '${dark ? 'dark' : 'light'}-$name';
      // off at first: the top bar button turns it on, small
      expect(find.byKey(const Key('deckChatSmall')), findsNothing);
      await tester.tap(find.byKey(const Key('deckChatButton')));
      await settle(tester);
      expect(find.byKey(const Key('deckChatSmall')), findsOneWidget);
      expect(find.textContaining('night_owl', findRichText: true), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-chat-small-$look');
      // the strip lets taps through: the key under it still presses
      final under = tester.getCenter(find.byKey(const Key('deckChatSmall')));
      await tester.tapAt(under);
      await settle(tester);
      expect(find.text('Add a Button'), findsOneWidget); // (an empty slot was under it)
      expect(find.byKey(const Key('deckChatSmall')), findsNothing); // steps aside for the panel
      await tester.tap(find.byTooltip('Close'));
      await settle(tester);
      expect(find.byKey(const Key('deckChatSmall')), findsOneWidget); // and comes back

      final goLiveSmall = tester.getRect(find.text('End Stream'));
      // bigger: a chat window floating over one side
      await tester.tap(find.byKey(const Key('deckChatBigger')));
      await settle(tester);
      expect(find.byKey(const Key('deckChatBig')), findsOneWidget);
      expect(find.textContaining('MossyMoth', findRichText: true), findsOneWidget);
      final chat = tester.getRect(find.byKey(const Key('deckChatBig')));
      final goLive = tester.getRect(find.text('End Stream'));
      expect(goLive.overlaps(chat), isFalse); // opens on the side away from Go Live
      // it floats: the keys keep their size (Go Live's place is the same as with chat small)
      expect(goLive.center.dx, closeTo(goLiveSmall.center.dx, 1));
      await tester.tap(find.text('Be Right Back')); // a key outside the chat still presses
      await settle(tester);
      expect(pc.got.any((m) => m['do'] == 'bloom.show' && (m['data'] as Map)['bloom'] == 'b3'), isTrue);
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-chat-big-$look');
      await tester.tap(find.byKey(const Key('deckChatSide')));
      await settle(tester);
      expect(
        tester.getRect(find.byKey(const Key('deckChatBig'))).left,
        lessThan(tester.getRect(find.text('End Stream')).left),
      );
      await shot(tester, 'deck-chat-big-left-$look');

      // smaller, then minimized: a round button counting new lines
      await tester.tap(find.byKey(const Key('deckChatSmaller')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('deckChatMinimize')));
      await settle(tester);
      expect(find.byKey(const Key('deckChatMini')), findsOneWidget);
      expect(find.byKey(const Key('deckChatSmall')), findsNothing);
      pc.event('chat.received', {'platform': 'twitch', 'id': '9', 'user': 'quiet_fox', 'userId': 'u9', 'text': 'hey!'});
      pc.event('chat.received', {'platform': 'kick', 'id': '10', 'user': 'lumen', 'userId': 'u10', 'text': 'yo'});
      await settle(tester);
      expect(find.text('2'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-chat-mini-$look');
      await tester.tap(find.byKey(const Key('deckChatMini')));
      await settle(tester);
      expect(find.textContaining('lumen', findRichText: true), findsOneWidget);
      // the top bar button hides it
      await tester.tap(find.byKey(const Key('deckChatButton')));
      await settle(tester);
      expect(find.byKey(const Key('deckChatSmall')), findsNothing);
      expect(deckChat.size, DeckChatSize.off);
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }

  for (final (name, size, dark) in [
    ('915', const Size(915, 412), true),
    ('915', const Size(915, 412), false),
    ('568', const Size(568, 320), true),
  ]) {
    testWidgets('a full Deck with chat small: every key still presses, $name ${dark ? 'Dark' : 'Light'}', (
      tester,
    ) async {
      FlutterSecureStorage.setMockInitialValues({
        'firstRunSeen': 'yes',
        'whatsNewSeen': whatsNew.first.id,
        'deck.chat': 'small',
      });
      deckChat.reset();
      addTearDown(deckChat.reset);
      tester.view.physicalSize = size * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      addTearDown(() => Canopy.use(true));
      final (model, pc) = await connect(tester, moreBlooms: 8); // 11 blooms: Go Live, Record, Clip, 11, Mark = 15
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: Home(model: model, onForget: () {}, startTab: 4),
          ),
        ),
      );
      await settle(tester);
      expect(find.byKey(const Key('deckChatSmall')), findsOneWidget);
      expect(find.bySemanticsLabel('Add a button here'), findsNothing); // all 15 filled
      expect(tester.takeException(), isNull);
      await shot(tester, 'deck-chat-full-${dark ? 'dark' : 'light'}-$name');
      // every bloom key presses from its upper part, even the ones the strip and its buttons sit on
      final blooms = [for (final b in model.blooms) (b.id, b.name)];
      for (final (id, name) in blooms) {
        final slot = find.ancestor(
          of: find.text(name).first,
          matching: find.byWidgetPredicate((w) => w is SizedBox && (w.width ?? 0) > 40 && (w.height ?? 0) > 40),
        );
        final key = tester.getRect(slot.first);
        await tester.tapAt(Offset(key.left + key.width * 0.15, key.top + key.height * 0.15));
        await settle(tester);
        expect(pc.got.any((m) => m['do'] == 'bloom.show' && (m['data'] as Map)['bloom'] == id), isTrue, reason: name);
      }
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }

  testWidgets('on a tablet the Deck never forces sideways or upright', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    tester.view.physicalSize = const Size(1280, 800) * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final asked = <List>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'SystemChrome.setPreferredOrientations') asked.add(call.arguments as List);
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    final (model, _) = await connect(tester);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: DeckTab(model: model)),
      ),
    );
    await settle(tester);
    expect(asked.where((a) => a.contains('DeviceOrientation.landscapeLeft')), isEmpty);
    await tester.pumpWidget(MaterialApp(home: const Scaffold()));
    await settle(tester);
    expect(asked.where((a) => a.contains('DeviceOrientation.portraitUp')), isEmpty); // every way round
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 40));
  });
}
