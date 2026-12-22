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
import 'package:sprigcast_companion/ui/chat_tab.dart' show PlatformMark;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

FakeSprigCast botPc({bool many = true}) => FakeSprigCast()
  ..answers['app.info'] = {
    'features': [
      'chatbot.phone',
      'chat.modes',
      'automod.bans',
      'chat.moderate',
      'chatbot.unfollows',
      'chat.send.tiktok',
    ],
  }
  ..answers['stream.status'] = {
    'on': true,
    'seconds': 3725,
    'frames': 3000,
    'skipped': 0,
    'places': [
      {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
      {'place': 'out-2', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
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
    ],
  }
  ..answers['chat.recent'] = {
    'lines': [
      for (final (i, (p, u, t)) in const [
        ('twitch', 'MossyMoth', 'that boss fight was wild'),
        ('kick', 'acornpal', 'gg everyone'),
        ('twitch', 'pip_fan', 'the new overlay looks so clean'),
        ('twitch', 'night_owl', 'can you show the map again?'),
        ('kick', 'canopy_cat', 'lets gooo'),
        ('tiktok', 'fernleaf.tt', 'hi from TikTok!'),
      ].indexed)
        {'platform': p, 'id': '$i', 'user': u, 'userId': 'u$i', 'text': t},
    ],
    'reading': {'twitch': 'live', 'kick': 'live', 'tiktok': 'live'},
  }
  ..answers['chatbot.list'] = {
    'commands': [
      {
        'name': '!discord',
        'group': 'Links',
        'on': true,
        'places': ['twitch', 'kick', 'tiktok'],
      },
      {'name': '!socials', 'group': 'Links', 'on': true},
      {'name': '!schedule', 'group': 'Links', 'on': true},
      {'name': '!lurk', 'group': 'Fun', 'on': true},
      {
        'name': '!hydrate',
        'group': 'Fun',
        'alsoDoes': ['sound'],
        'on': true,
      },
      {
        'name': '!clip',
        'level': 'subs',
        'group': 'Stream',
        'alsoDoes': 'Saves a clip, Adds a stream marker', // (the PC sends these as words)
        'on': true,
        'places': ['twitch'],
      },
      {'name': '!so', 'level': 'mods', 'group': 'Mods', 'asks': 'user', 'on': true},
      {
        'name': '!brb',
        'level': 'mods',
        'group': 'Stream',
        'alsoDoes': ['bloom'],
        'on': true,
      },
      if (many) ...[
        {'name': '!deaths', 'group': 'Fun', 'on': true},
        {'name': '!quote', 'group': 'Fun', 'on': true},
        {'name': '!raffle', 'level': 'mods', 'group': 'Mods', 'on': true},
        {'name': '!specs', 'group': 'Links', 'on': true},
        {'name': '!uptime', 'group': 'Stream', 'on': true},
      ],
      {'name': '!old', 'on': false},
    ],
    'timers': [
      {
        'id': 't1',
        'name': 'Follow me everywhere: links below!',
        'everyMin': 15,
        'on': true,
        'places': ['twitch', 'youtube', 'kick', 'tiktok'],
      },
      {
        'id': 't2',
        'name': 'Join the Discord for stream pings',
        'everyMin': 15,
        'on': true,
        'places': ['twitch', 'kick'],
      },
      {
        'id': 't3',
        'name': 'Stay hydrated, chat!',
        'everyMin': 15,
        'on': true,
        'places': ['tiktok'],
      },
      {
        'id': 't4',
        'name': 'Old giveaway',
        'everyMin': 15,
        'on': false,
        'places': ['twitch'],
      },
    ],
    'timersPaused': false,
    'automod': {'on': true},
  }
  ..answers['chatbot.run'] = {'sent': true}
  ..answers['chatbot.timers'] = {'paused': true}
  ..answers['chat.modes.get'] = {
    'places': {
      'twitch': {'slow': 0, 'followersOnly': -1, 'subsOnly': true, 'emoteOnly': false, 'shield': false},
      'kick': {'slow': 0, 'followersOnly': -1, 'subsOnly': false, 'emoteOnly': false},
    },
  }
  ..answers['chatbot.unfollows'] = {
    'on': true,
    'login': 'slothbloom',
    'checked': DateTime.now().millisecondsSinceEpoch ~/ 1000 - 300,
    'followers': 1284,
    'problem': '',
    'unfollows': [
      {'id': '11', 'name': 'quick_follow22', 'left': DateTime.now().millisecondsSinceEpoch ~/ 1000 - 1500, 'back': 0},
      {
        'id': '12',
        'name': 'MapleMoth',
        'left': DateTime.now().millisecondsSinceEpoch ~/ 1000 - 90000,
        'back': DateTime.now().millisecondsSinceEpoch ~/ 1000 - 7300,
      },
      {'id': '13', 'name': 'lurkerling', 'left': DateTime.now().millisecondsSinceEpoch ~/ 1000 - 200000, 'back': 0},
    ],
  }
  ..answers['chat.send'] = {
    'sent': ['tiktok'],
  }
  ..answers['automod.bans'] = {
    'bans': [
      {'id': 'x1', 'when': 1765860000, 'platform': 'twitch', 'user': 'cheap_viewers_4u', 'rule': 'Bot sales'},
      {'id': 'x2', 'when': 1765859000, 'platform': 'kick', 'user': 'buyfollows99', 'rule': 'Links'},
    ],
  };

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  Future<(CompanionModel, FakeSprigCast)> open(
    WidgetTester tester,
    Size size,
    TargetPlatform platform, {
    String? layout,
    bool dark = true,
  }) async {
    debugDefaultTargetPlatformOverride = platform;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    FlutterSecureStorage.setMockInitialValues({
      'whatsNewSeen': whatsNew.first.id,
      'firstRunSeen': 'yes',
      'bot.layout': ?layout,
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
      await File('$shots/bot-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  /// To the Chat tab (closing the Chat Bot's page first); wide screens show Chat beside the page already.
  Future<void> toChat(WidgetTester tester) async {
    if (find.byKey(const Key('pageBack')).evaluate().isNotEmpty) {
      await tester.tap(find.byKey(const Key('pageBack')).last);
      await settle(tester);
    }
    await tester.tap(find.byIcon(Icons.chat_bubble_rounded).last);
    await settle(tester);
  }

  Future<void> toBot(WidgetTester tester) async {
    // the Chat Bot's page opens from Chat's header, and from Me where Chat has no tab of its own
    await toChat(tester);
    if (find.byKey(const Key('chatBotButton')).evaluate().isEmpty) {
      await tester.tap(find.byIcon(Icons.person_rounded).last);
      await settle(tester);
      await tester.ensureVisible(find.byKey(const Key('meBot')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('meBot')));
    } else {
      await tester.tap(find.byKey(const Key('chatBotButton')));
    }
    await settle(tester);
  }

  const fiveStarred = '{"quick":["!discord","!so","!clip","!hydrate","!brb"]}';

  const sizes = [
    (name: 'iphone-se', size: Size(320, 568), platform: TargetPlatform.iOS),
    (name: 'iphone-14', size: Size(390, 844), platform: TargetPlatform.iOS),
    (name: 'galaxy-s25', size: Size(412, 892), platform: TargetPlatform.android),
    (name: 'tablet-sideways', size: Size(1280, 800), platform: TargetPlatform.android),
    (name: 'ipad-sideways', size: Size(1366, 1024), platform: TargetPlatform.iOS),
  ];
  for (final d in sizes) {
    testWidgets('the Chat Bot page fits: ${d.name}', (tester) async {
      final (model, _) = await open(tester, d.size, d.platform, layout: fiveStarred);
      await toBot(tester);
      expect(find.text('3 running'), findsOneWidget);
      expect(find.text('!discord'), findsWidgets);
      expect(find.text('!old'), findsNothing);
      expect(tester.takeException(), isNull);
      await shot(tester, d.name);
      await tester.tap(find.text('Mod'));
      await settle(tester);
      expect(tester.takeException(), isNull);
      await shot(tester, '${d.name}-mod');
      // the last mode (Shield) scrolls fully into view even on an iPhone SE
      await tester.scrollUntilVisible(find.text('Shield Mode'), 120, scrollable: find.byType(Scrollable).last);
      await tester.pump();
      expect(tester.getRect(find.text('Shield Mode')).bottom, lessThan(d.size.height));
      await close(tester, model);
    });
  }

  testWidgets('send, ask who first, pause timers, organize, star for Chat', (tester) async {
    final (model, pc) = await open(tester, const Size(412, 892), TargetPlatform.android);
    await toBot(tester);
    await tester.tap(find.text('!discord').last);
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.run' && '${g['data']}'.contains('!discord')), isTrue);
    expect(find.text('Sent !discord'), findsOneWidget);

    // !so needs a name: asked first, sent with it
    await tester.tap(find.text('!so'));
    await settle(tester);
    expect(find.text('!so: Who?'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('botArgs')), 'MossyMoth');
    await tester.tap(find.text('Send'));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.run' && '${g['data']}'.contains('MossyMoth')), isTrue);

    await tester.tap(find.byKey(const Key('botTimers')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.timers' && '${g['data']}'.contains('true')), isTrue);
    expect(find.text('Paused'), findsOneWidget);

    // groups narrow the keys
    await tester.tap(find.widgetWithText(Chip2, 'Mods'));
    await settle(tester);
    expect(find.text('!discord'), findsNothing);
    expect(find.text('!raffle'), findsOneWidget);
    await tester.tap(find.widgetWithText(Chip2, 'All'));
    await settle(tester);

    // organize: tap a key for its sheet, star it for the Chat page
    tester.state<ScaffoldMessengerState>(find.byType(ScaffoldMessenger)).clearSnackBars();
    await tester.tap(find.byKey(const Key('botOrganize')));
    await settle(tester);
    await shot(tester, 'organize');
    await tester.tap(find.text('!lurk'));
    await settle(tester);
    await tester.tap(find.byKey(const Key('botStar')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('botHide')));
    await settle(tester);
    expect(model.botLayout.quick, ['!lurk']);
    expect(model.botLayout.hidden, {'!lurk'});
    await tester.tap(find.text('Done').last);
    await settle(tester);
    await tester.tap(find.byKey(const Key('botDone')));
    await settle(tester);
    expect(find.text('!lurk'), findsNothing); // hidden from the tab, still on the Chat page

    await toChat(tester);
    expect(find.text('!lurk'), findsOneWidget);
    await tester.tap(find.text('!lurk'));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.run' && '${g['data']}'.contains('!lurk')), isTrue);
    expect(tester.takeException(), isNull);
    await close(tester, model);
  });

  testWidgets('Mod: chat modes, Auto Mod with Undo, a chatter timed out', (tester) async {
    final (model, pc) = await open(tester, const Size(412, 892), TargetPlatform.android);
    await toBot(tester);
    await tester.tap(find.text('Mod'));
    await settle(tester);
    await shot(tester, 'mod-modes');
    expect(find.text('Only subscribers can chat'), findsOneWidget);
    await tester.tap(find.byKey(const Key('mode-emoteOnly')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chat.modes.set' && '${g['data']}'.contains('emoteOnly: true')), isTrue);

    await tester.tap(find.text('Auto Mod').first);
    await settle(tester);
    await shot(tester, 'mod-automod');
    expect(find.text('cheap_viewers_4u'), findsOneWidget);
    await tester.tap(find.text('Undo').first);
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'automod.unban' && '${g['data']}'.contains('x1')), isTrue);
    await tester.tap(find.byKey(const Key('botAutoMod')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'automod.set' && '${g['data']}'.contains('on: false')), isTrue);

    await tester.tap(find.text('Chatters'));
    await settle(tester);
    await shot(tester, 'mod-chatters');
    await tester.tap(find.text('Act').at(1)); // (the newest chatter is on TikTok: nothing to do there)
    await settle(tester);
    await tester.tap(find.text('Timeout 10 Minutes'));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chat.timeout' && '${g['data']}'.contains('600')), isTrue);
    expect(tester.takeException(), isNull);
    await close(tester, model);
  });

  testWidgets('the Chat page: 5 starred, then quick replies, and the modes that are on', (tester) async {
    final (model, _) = await open(tester, const Size(412, 892), TargetPlatform.android, layout: fiveStarred);
    await tester.runAsync(model.loadChatModes);
    await tester.tap(find.byIcon(Icons.chat_bubble_rounded).last);
    await settle(tester);
    expect(find.byKey(const Key('modesOn')), findsOneWidget);
    expect(find.text('Subs Only on Twitch'), findsOneWidget);
    expect(find.text('!so'), findsOneWidget);
    expect(find.text('!discord'), findsOneWidget); // the quick reply !discord shows once
    expect(tester.takeException(), isNull);
    await shot(tester, 'chat-page');
    await close(tester, model);
  });

  testWidgets('Light look: Bot, Mod and the Chat page keep their job colours', (tester) async {
    final (model, _) = await open(
      tester,
      const Size(412, 892),
      TargetPlatform.android,
      layout: fiveStarred,
      dark: false,
    );
    await toBot(tester);
    expect(tester.takeException(), isNull);
    await shot(tester, 'light');
    await tester.tap(find.text('Mod'));
    await settle(tester);
    await shot(tester, 'light-mod');
    await toChat(tester);
    expect(tester.takeException(), isNull);
    await shot(tester, 'light-chat-page');
    await close(tester, model);
  });

  testWidgets('keeps up with the PC: place tiles, timed messages, Unfollows, TikTok chat', (tester) async {
    final (model, pc) = await open(tester, const Size(412, 892), TargetPlatform.android);
    // the PC sends Also Does as words: still read, and the clip key is a Clip key
    final clip = model.chatBot!.commands.firstWhere((c) => c.name == '!clip');
    expect(clip.alsoDoes, ['Saves a clip', 'Adds a stream marker']);
    expect(clip.clips, isTrue);
    expect(model.chatBot!.commands.firstWhere((c) => c.name == '!discord').places, ['twitch', 'kick', 'tiktok']);
    await toBot(tester);
    expect(find.byWidgetPredicate((w) => w is PlatformMark && w.platform == 'tiktok'), findsWidgets);
    await tester.tap(find.byKey(const Key('botTimerList')));
    await settle(tester);
    expect(find.text('Timed Messages'), findsOneWidget);
    expect(find.text('Old giveaway'), findsOneWidget);
    expect(find.text('Every 15 min · Off'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await shot(tester, 'timers');
    await tester.tapAt(const Offset(200, 40));
    await settle(tester);

    await tester.tap(find.text('Mod'));
    await settle(tester);
    await tester.tap(find.text('Unfollows'));
    await settle(tester);
    expect(find.text('quick_follow22'), findsOneWidget);
    expect(find.text('Came Back'), findsOneWidget);
    expect(find.textContaining('1284 followers'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await shot(tester, 'unfollows');
    await tester.tap(find.byKey(const Key('unfollowCheck')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.unfollows' && '${g['data']}'.contains('checkNow: true')), isTrue);
    await tester.tap(find.text('Forget').first);
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.unfollows' && '${g['data']}'.contains('forget: 11')), isTrue);
    await tester.tap(find.byKey(const Key('unfollowTrack')));
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chatbot.unfollows' && '${g['data']}'.contains('track: false')), isTrue);
    // the PC says the list changed: read again
    final asked = pc.got.where((g) => g['do'] == 'chatbot.unfollows').length;
    pc.event('chatbot.unfollows.changed', {});
    await settle(tester);
    expect(pc.got.where((g) => g['do'] == 'chatbot.unfollows').length, asked + 1);

    // TikTok chat: its tile on the line, Send To offers it, and 150 letters at most there
    await toChat(tester);
    expect(find.textContaining('hi from TikTok!', findRichText: true), findsWidgets);
    tester.state<ScaffoldMessengerState>(find.byType(ScaffoldMessenger)).clearSnackBars();
    await settle(tester);
    await tester.tap(find.byKey(const Key('sendTo')));
    await settle(tester);
    expect(find.text('TikTok'), findsWidgets);
    await shot(tester, 'send-to');
    await tester.tap(find.text('TikTok').last);
    await settle(tester);
    final box = tester.widget<TextField>(find.byType(TextField).last);
    expect(box.maxLength, 150);
    await tester.enterText(find.byType(TextField).last, 'hello TikTok');
    await tester.testTextInput.receiveAction(TextInputAction.send);
    await settle(tester);
    expect(pc.got.any((g) => g['do'] == 'chat.send' && '${g['data']}'.contains('platform: tiktok')), isTrue);
    expect(tester.takeException(), isNull);
    await close(tester, model);
  });

  testWidgets('no TikTok in Send To for a PC that cannot send there', (tester) async {
    final (model, _) = await open(tester, const Size(412, 892), TargetPlatform.android);
    model.features = {...model.features}..remove('chat.send.tiktok');
    expect(model.sendPlatforms, isNot(contains('tiktok')));
    expect(model.chatPlatforms, contains('tiktok'));
    await close(tester, model);
  });

  testWidgets('no Chat Bot page for a PC without chatbot.phone', (tester) async {
    final (model, _) = await open(tester, const Size(412, 892), TargetPlatform.android);
    await toChat(tester);
    expect(find.byKey(const Key('chatBotButton')), findsOneWidget);
    model.features = {};
    await tester.runAsync(model.loadChatBot);
    model.notifyListeners();
    await tester.pump();
    expect(find.byKey(const Key('chatBotButton')), findsNothing);
    await close(tester, model);
  });
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 50));
  }
}
