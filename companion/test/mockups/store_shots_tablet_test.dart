// Google Play tablet + foldable pictures (user 2026-12-16 "screenshots for tablets and foldables"). Not a check:
//   SHOTS=/some/folder flutter test test/mockups/store_shots_tablet_test.dart
// Tidy sample data (no test strings), Dark look like the earlier store set.
import 'dart:convert';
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
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import '../fake_sprigcast.dart';
import '../fit_test.dart' show loadFonts;

FakeSprigCast storePc() => FakeSprigCast()
  ..answers['app.info'] = {
    'features': ['phone.cameras', 'stream.marker', 'details.edit', 'viewers.counts'],
  }
  ..answers['stream.status'] = {
    'on': true,
    'seconds': 5051,
    'frames': 3000,
    'skipped': 0,
    'places': [
      {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
      {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
      {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
    ],
  }
  ..answers['viewers.counts'] = {
    'platforms': {
      'twitch': {'live': true, 'viewers': 31},
      'youtube': {'live': true, 'viewers': 12},
      'kick': {'live': true, 'viewers': 4},
    },
  }
  ..answers['record.status'] = {'on': false}
  ..answers['blooms.list'] = {
    'blooms': [
      for (final (i, n) in [
        'Starting Soon',
        'Gaming With Friends',
        'Just Chatting',
        'Be Right Back',
        'Cozy Corner',
        'Q And A',
        'Victory Lap',
        'Ending Soon',
      ].indexed)
        {
          'id': 'b$i',
          'name': n,
          'shapes': {'horizontal': 'b$i', 'vertical': 'b${i}v'},
          'onAir': i == 1 ? ['horizontal', 'vertical'] : [],
        },
    ],
  }
  ..answers['sounds.list'] = {
    'sounds': [
      {'id': 's1', 'name': 'Mic', 'muted': false},
      {'id': 's2', 'name': 'Game', 'muted': false},
      {'id': 's3', 'name': 'Music', 'muted': true},
      {'id': 's4', 'name': 'Alerts', 'muted': false},
      {'id': 's5', 'name': 'Discord', 'muted': false},
    ],
  }
  ..answers['hotkey.list'] = {
    'hotkeys': [
      {'id': 'break.start', 'about': 'Start Break'},
      {'id': 'replay.save', 'about': 'Save Replay'},
      {'id': 'camera.zoom', 'about': 'Zoom Camera'},
    ],
  }
  ..answers['chat.recent'] = {
    'lines': [
      for (final (i, (p, u, t, c)) in const [
        ('twitch', 'MossyMoth', 'that boss fight was wild', '#B48CFF'),
        ('youtube', 'Fern Leaf', 'hi from YouTube!', '#5FDD97'),
        ('kick', 'acornpal', 'gg everyone', '#53FC18'),
        ('twitch', 'pip_fan', 'the new overlay looks so clean', '#73BDEA'),
        ('youtube', 'SlowAndSteady', 'first time here, love the sloth', '#E6C55A'),
        ('twitch', 'night_owl', 'can you show the map again?', '#F0477F'),
        ('kick', 'canopy_cat', 'lets gooo', '#C2369B'),
        ('twitch', 'MossyMoth', 'hydrate check, everyone', '#B48CFF'),
        ('youtube', 'Pebble', 'what game is next?', '#73BDEA'),
        ('twitch', 'leafy_lou', 'that clip is going in the highlights', '#5FDD97'),
        ('kick', 'tree_frog', 'hello from Kick', '#E6C55A'),
        ('twitch', 'pip_fan', 'gg, that was close', '#73BDEA'),
        ('youtube', 'Fern Leaf', 'the chat side on a tablet is so nice', '#5FDD97'),
        ('twitch', 'night_owl', 'one more round!', '#F0477F'),
        ('kick', 'acornpal', 'raid incoming later?', '#53FC18'),
        ('twitch', 'MossyMoth', 'love the new look', '#B48CFF'),
        ('youtube', 'SlowAndSteady', 'staying for the whole stream', '#E6C55A'),
        ('twitch', 'canopy_cat', 'that music is a vibe', '#C2369B'),
        ('kick', 'tree_frog', 'clip it!', '#E6C55A'),
        ('twitch', 'leafy_lou', 'goodnight soon?', '#5FDD97'),
        ('youtube', 'Pebble', 'first time catching it live', '#73BDEA'),
        ('twitch', 'pip_fan', 'hi everyone', '#73BDEA'),
        ('kick', 'canopy_cat', 'big plays only', '#C2369B'),
        ('twitch', 'night_owl', 'chat is fast tonight', '#F0477F'),
      ].indexed)
        {'platform': p, 'id': '$i', 'user': u, 'userId': 'u$i', 'text': t, 'color': c},
    ],
    'reading': {'twitch': 'live', 'youtube': 'live', 'kick': 'live'},
  }
  ..answers['phone.cameras'] = {
    'cameras': [
      {'name': 'Phone Camera', 'sourceId': 's1', 'kind': 'camera', 'bloom': 'Just Chatting'},
      {'name': 'Phone Screen', 'sourceId': 's2', 'kind': 'screen'},
    ],
  };

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  // Play's tablet slots take 16:9 or 9:16 only; its Foldable slot wants unfolded 1:1 and 4:3 and the cover upright 10:16.
  const devices = [
    (name: 'tab10-sideways', size: Size(1280, 720), tabs: false),
    (name: 'tab10-upright', size: Size(720, 1280), tabs: true),
    (name: 'tab7-sideways', size: Size(1088, 612), tabs: false),
    (name: 'tab7-upright', size: Size(612, 1088), tabs: true),
    (name: 'fold-square', size: Size(840, 840), tabs: true),
    (name: 'fold-wide', size: Size(1120, 840), tabs: false),
    (name: 'fold-tall', size: Size(840, 1120), tabs: true),
    (name: 'fold-cover', size: Size(480, 768), tabs: true),
  ];
  for (final d in devices) {
    testWidgets('store pictures ${d.name}', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.android;
      addTearDown(() => debugDefaultTargetPlatformOverride = null);
      FlutterSecureStorage.setMockInitialValues({
        'whatsNewSeen': whatsNew.first.id,
        'firstRunSeen': 'yes',
        'camera.url': 'https://192.168.1.20:4456/phone/abc',
        'camera.key': 'k',
        'screen.url': 'https://192.168.1.20:4456/phone/scr',
        'screen.key': 'k',
        'buttons': jsonEncode([
          {'kind': 'sound', 'id': 's1', 'label': 'Mic'},
          {'kind': 'sound', 'id': 's2', 'label': 'Game'},
          {'kind': 'sound', 'id': 's3', 'label': 'Music'},
          {'kind': 'sound', 'id': 's4', 'label': 'Alerts'},
          {'kind': 'sound', 'id': 's5', 'label': 'Discord'},
          {'kind': 'hotkey', 'id': 'break.start', 'label': 'Start Break'},
          {'kind': 'hotkey', 'id': 'replay.save', 'label': 'Save Replay'},
          {'kind': 'hotkey', 'id': 'camera.zoom', 'label': 'Zoom Camera'},
        ]),
      });
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        const MethodChannel('FlutterWebRTC.Method'),
        (_) async => null,
      );
      for (final call in ['toggle', 'isEnabled']) {
        tester.binding.defaultBinaryMessenger.setMockMessageHandler(
          'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
          (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
        );
      }
      look.value = 'dark';
      Canopy.use(true);
      tester.view.physicalSize = d.size * 2;
      tester.view.devicePixelRatio = 2;
      addTearDown(tester.view.reset);
      final pc = storePc();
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
      Future<void> settle() async {
        for (var i = 0; i < 10; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
          await tester.pump(const Duration(milliseconds: 50));
        }
      }

      Future<void> shot(String what) async {
        await tester.runAsync(() async {
          for (final w in [...find.byType(Image).evaluate()]) {
            await precacheImage((w.widget as Image).image, w);
          }
        });
        await tester.pump();
        expect(tester.takeException(), isNull);
        if (shots == null) return;
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/${d.name}-$what.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await settle();
      await tester.runAsync(model.refreshViewers); // the app asks again within a minute; the picture shouldn't wait
      await settle();
      await shot('home');
      if (d.tabs) {
        await tester.tap(find.byIcon(Icons.chat_bubble_rounded).last);
        await settle();
        await shot('chat');
      }
      await tester.tap(find.byIcon(Icons.grid_view_rounded).last);
      await settle();
      await shot('deck');
      await tester.tap(find.byIcon(Icons.cast_rounded).last);
      await settle();
      // sending to SprigCast (the store pictures show a share that's on; the camera picture is added after)
      void sending(bool screen) {
        final s = model.cameraSlot(screen: screen).sender!;
        s.state = Sending.live;
        s.note = 'Live in SprigCast';
        s.liveSince = DateTime.now().subtract(const Duration(minutes: 12, seconds: 48));
        (s as dynamic).notifyListeners();
      }

      sending(false);
      await settle();
      await tester.tap(find.byIcon(Icons.stay_current_portrait_rounded).first);
      await settle();
      sending(true);
      await settle();
      await shot('share-screen-live');
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 6));
    });
  }
}
