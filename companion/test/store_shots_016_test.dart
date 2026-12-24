// App Store pictures of the new design, with made-up names. Not a check:
// SHOTS=/some/folder flutter test test/store_shots_015_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/net_check.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/go_sheet.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;
import 'new_look_test.dart' show closeHome, gardenPc, openHome, phoneSetup, settle;

final deck = jsonEncode([
  {
    'name': 'Main',
    'slots': [
      {'kind': 'live'},
      {'kind': 'record'},
      {'kind': 'clip'},
      for (final (i, n) in ['Starting Soon', 'Just Chatting', 'Gameplay', 'Be Right Back', 'Ending Soon'].indexed)
        {'kind': 'bloom', 'id': 'b$i', 'label': n},
      {'kind': 'mark'},
      {'kind': 'sound', 'id': 'mic', 'label': 'Mic'},
      {'kind': 'sound', 'id': 'desk', 'label': 'Desktop'},
      {'kind': 'sound', 'id': 'music', 'label': 'Music'},
      {'kind': 'sound', 'id': 'game', 'label': 'Game'},
    ],
  },
  {'name': 'Sounds', 'slots': []},
]);

FakeSprigCast nicePc({bool live = true, String first = 'Starting Soon'}) {
  final pc = gardenPc(live: live);
  pc.answers['screenshot.take'] = {
    'shots': [
      {'shape': 'horizontal', 'png': base64Encode(File('test/data/store_scene.png').readAsBytesSync())},
    ],
  };
  if (live) pc.answers['stream.status'] = {
    'on': true,
    'seconds': 3725,
    'frames': 1000,
    'skipped': 0,
    'places': [
      {'place': 'o1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
      {'place': 'o2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
      {'place': 'o3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
    ],
  };
  pc.answers['places.list'] = {
    'places': [
      for (final (i, (s, n)) in [('twitch', 'Twitch'), ('youtube', 'YouTube'), ('kick', 'Kick')].indexed)
        {'id': 'o${i + 1}', 'service': s, 'name': n, 'shape': 'horizontal', 'on': true, 'ready': true},
    ],
  };
  if (live) pc.answers['viewers.counts'] = {
    'platforms': {
      'twitch': {'live': true, 'viewers': 142},
      'youtube': {'live': true, 'viewers': 87},
      'kick': {'live': true, 'viewers': 31},
    },
  };
  pc.answers['blooms.list'] = {
    'blooms': [
      for (final (i, n) in [first, 'Just Chatting', 'Gameplay', 'Be Right Back', 'Ending Soon'].indexed)
        {
          'id': 'b$i',
          'name': n,
          'shapes': {'horizontal': 'b$i', 'vertical': 'b${i}v'},
          'onAir': i == 2 ? ['horizontal', 'vertical'] : [],
        },
    ],
  };
  pc.answers['chat.recent'] = {
    'lines': [
      for (final (i, (who, text)) in [
        ('PineCone', 'hello hello!'),
        ('TinyTurtle', 'notification squad'),
        ('HazelNook', 'love this game so much'),
        ('OtterPop', 'is this your first playthrough?'),
        ('BrambleBee', 'the music in this level is great'),
        ('LilyPad', 'you missed a coin back there'),
        ('SunnySprout', 'three hearts left, you got this'),
        ('DapperNewt', 'hi chat!'),
        ('QuietOwl', 'lurking while I draw'),
        ('ToastyBean', 'that background is beautiful'),
        ('CedarWolf', 'watching from my lunch break'),
        ('AcornAndy', 'good evening everyone'),
        ('RiverReed', 'made it just in time'),
        ('MossyMoth', 'just got here, what are we playing tonight?'),
        ('FernAndFrog', 'that jump was clean'),
        ('LittleAcorn', 'hi from Ohio!'),
        ('SlowAndSteady', 'the new overlay looks so good'),
        ('PebbleFox', 'GG!'),
        ('DewDrop', 'can you do the boss again on hard mode?'),
        ('CloverKnight', 'first time catching a stream, love the vibe'),
        ('MapleLeaf', 'lol the sloth wave'),
        ('WillowWisp', 'one more level?'),
        ('BirchBark', 'clip that!'),
      ].indexed)
        {
          'platform': ['twitch', 'youtube', 'kick'][i % 3],
          'id': '$i',
          'user': who,
          'userId': 'u$i',
          'text': text,
          'color': ['#B48CFF', '#4FC3F7', '#81C784', '#FFB74D', '#F06292'][i % 5],
        },
    ],
    'reading': {'twitch': 'live', 'youtube': 'live', 'kick': 'live'},
  };
  return pc;
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({
      'whatsNewSeen': whatsNew.first.id,
      'firstRunSeen': 'yes',
      'firstRunSeenPhone': 'yes',
      'buttonsMoved': 'yes',
      'deck': deck,
    });
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('sprigcast/phoneLive'),
      (call) async => call.method == 'status' ? {'battery': 86, 'charging': true, 'heat': 34.0} : null,
    );
    await loadFonts();
  });

  for (final (kind, size, scale, top, bottom) in [
    ('iphone-6.3', const Size(402, 874), 3.0, 62.0, 34.0),
    ('iphone-6.9', const Size(440, 956), 3.0, 62.0, 34.0),
    ('duo-outer', const Size(466, 678), 3.0, 30.0, 24.0),
    ('duo-inner', const Size(669, 951), 3.0, 30.0, 24.0),
    ('ipad-13-side', const Size(1366, 1024), 2.0, 24.0, 20.0),
    ('ipad-13-up', const Size(1024, 1366), 2.0, 24.0, 20.0),
  ]) {
    for (final (name, tab) in [('home', 0), ('chat', 1), ('deck', 4), ('share', 2), ('privacy', 6), ('phone', 0), ('golive', 0)]) {
      if (kind.startsWith('ipad') && name == 'chat') continue;
      testWidgets('$kind $name', (tester) async {
        await phoneSetup(phone: name == 'phone');
        netCheck.show(network: 'wifi', mbps: 12);
        goSetup.keys['kick'] = 'k3';
        goSetup.on.add('kick');
        GoSetup.testAndroid = false;
        debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
        final model = await openHome(tester, nicePc(live: name != 'phone' && name != 'golive', first: kind == 'duo-inner' ? 'Intro' : 'Starting Soon'), size: size, tab: tab, folds: kind == 'duo-inner');
        tester.view.padding = FakeViewPadding(top: top * 2, bottom: bottom * 2);
        tester.view.viewPadding = tester.view.padding;
        await settle(tester);
        if (name == 'golive') {
          showGoLive(tester.element(find.byType(Home)), model);
          await settle(tester);
        }
        if (name == 'privacy') {
          await tester.tap(find.byKey(const Key('meCards')));
          await settle(tester);
          await tester.tap(find.byKey(const Key('card-privacy')));
          await settle(tester);
          for (var i = 0; i < 40; i++) {
            await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 5)));
            await tester.pump();
          }
        }
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
        });
        await settle(tester);
        if (shots != null) {
          final b = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('fit-shot')));
          await tester.runAsync(() async {
            final png = await (await b.toImage(pixelRatio: scale)).toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/$kind-$name.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }
        expect(tester.takeException(), isNull);
        await closeHome(tester, model);
        debugDefaultTargetPlatformOverride = null;
      });
    }
  }
}
