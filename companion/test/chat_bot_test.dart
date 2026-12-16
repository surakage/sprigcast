// The Chat Bot card (Chat Bot upgrade 10): fire a command, pause timers, flip Auto Mod, follow the PC's changes,
// and fit from an iPhone SE to an iPad sideways. Pictures: SHOTS=/some/folder flutter test test/chat_bot_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

FakeSprigCast botPc({bool many = true}) => FakeSprigCast()
  ..answers['app.info'] = {
    'features': ['chatbot.phone'],
  }
  ..answers['stream.status'] = {
    'on': true,
    'seconds': 3725,
    'frames': 3000,
    'skipped': 0,
    'places': [
      {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
    ],
  }
  ..answers['record.status'] = {'on': false}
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
        'name': 'Be Right Back',
        'shapes': {'horizontal': 'b2'},
        'onAir': [],
      },
    ],
  }
  ..answers['chatbot.list'] = {
    'commands': [
      {'name': '!discord', 'level': 'everyone', 'on': true},
      {'name': '!socials', 'level': 'everyone', 'on': true},
      {'name': '!lurk', 'level': 'everyone', 'on': true},
      {
        'name': '!clip',
        'level': 'subs',
        'alsoDoes': ['clip'],
        'on': true,
      },
      {'name': '!so', 'level': 'mods', 'on': true},
      {
        'name': '!brb',
        'level': 'mods',
        'alsoDoes': ['bloom'],
        'on': true,
      },
      {
        'name': '!hydrate',
        'level': 'everyone',
        'alsoDoes': ['sound'],
        'on': true,
      },
      {'name': '!schedule', 'level': 'everyone', 'on': true},
      if (many) ...[
        {'name': '!deaths', 'level': 'everyone', 'on': true},
        {'name': '!quote', 'level': 'everyone', 'on': true},
        {'name': '!raffle', 'level': 'mods', 'on': true},
      ],
      {'name': '!old', 'level': 'everyone', 'on': false},
    ],
    'timers': [
      {'id': 't1', 'name': 'Socials', 'everyMin': 15, 'on': true},
      {'id': 't2', 'name': 'Discord', 'everyMin': 20, 'on': true},
      {'id': 't3', 'name': 'Hydrate', 'everyMin': 30, 'on': true},
    ],
    'timersPaused': false,
    'automod': {'on': true},
  }
  ..answers['chatbot.run'] = {'sent': true}
  ..answers['chatbot.timers'] = {'paused': true};

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  Future<(CompanionModel, FakeSprigCast)> open(WidgetTester tester, Size size, TargetPlatform platform) async {
    debugDefaultTargetPlatformOverride = platform;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    for (final call in ['toggle', 'isEnabled']) {
      tester.binding.defaultBinaryMessenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    look.value = 'dark';
    Canopy.use(true);
    tester.view.physicalSize = size * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final pc = botPc();
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.pumpWidget(
      RepaintBoundary(
        key: const ValueKey('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          home: Home(model: model, onForget: () {}),
        ),
      ),
    );
    await tester.runAsync(() async => model.client.connect());
    await settle(tester);
    return (model, pc);
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 6));
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/chat-bot-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  const sizes = [
    (name: 'iphone-se', size: Size(320, 568), platform: TargetPlatform.iOS),
    (name: 'iphone-14', size: Size(390, 844), platform: TargetPlatform.iOS),
    (name: 'galaxy-s25', size: Size(412, 892), platform: TargetPlatform.android),
    (name: 'tablet-sideways', size: Size(1280, 800), platform: TargetPlatform.android),
    (name: 'ipad-sideways', size: Size(1366, 1024), platform: TargetPlatform.iOS),
  ];
  for (final d in sizes) {
    testWidgets('the Chat Bot card fits: ${d.name}', (tester) async {
      final (model, _) = await open(tester, d.size, d.platform);
      await tester.scrollUntilVisible(
        find.byKey(const Key('botAutoMod')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.pump();
      expect(find.text('Chat Bot'), findsOneWidget);
      expect(find.text('3 running'), findsOneWidget);
      expect(find.text('3 More'), findsOneWidget); // 11 on, 8 on the card
      expect(find.text('!old'), findsNothing);
      expect(tester.takeException(), isNull);
      await shot(tester, d.name);
      await close(tester, model);
    });
  }

  testWidgets('fire a command, pause the timers, flip Auto Mod, follow the PC', (tester) async {
    final (model, pc) = await open(tester, const Size(412, 892), TargetPlatform.android);
    await tester.scrollUntilVisible(
      find.byKey(const Key('botAutoMod')),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.tap(find.text('!discord'));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.run' && '${g['data']}'.contains('!discord')), isTrue);
    expect(find.text('Sent !discord'), findsOneWidget);

    await tester.tap(find.byKey(const Key('botTimers')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.timers' && '${g['data']}'.contains('true')), isTrue);
    expect(find.text('Paused'), findsOneWidget);

    await tester.tap(find.byKey(const Key('botAutoMod')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'automod.set' && '${g['data']}'.contains('false')), isTrue);
    expect(model.chatBot!.automodOn, isFalse);

    // the PC turns Auto Mod back on and resumes the timers
    pc.event('chatbot.changed', {
      'timersPaused': false,
      'automod': {'on': true},
    });
    await settle(tester);
    expect(find.text('3 running'), findsOneWidget);
    expect(model.chatBot!.automodOn, isTrue);

    // the rest are in All Commands
    await tester.tap(find.text('3 More'));
    await settle(tester);
    expect(find.text('All Commands'), findsWidgets);
    await tester.tap(find.text('!raffle'));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.run' && '${g['data']}'.contains('!raffle')), isTrue);
    expect(tester.takeException(), isNull);
    await close(tester, model);
  });

  testWidgets('no card for a PC without chatbot.phone', (tester) async {
    final (model, _) = await open(tester, const Size(412, 892), TargetPlatform.android);
    model.features = {};
    await tester.runAsync(model.loadChatBot);
    model.notifyListeners();
    await tester.pump();
    expect(find.text('Chat Bot'), findsNothing);
    await close(tester, model);
  });
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 50));
  }
}
