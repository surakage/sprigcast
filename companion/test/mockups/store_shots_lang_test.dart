// Google Play pictures in Spanish and French (user 2026-12-18), 1200x2400 (Play allows up to 2:1). Not a check:
//   SHOTS=/some/folder flutter test --dart-define=APP_LANG=es test/mockups/store_shots_lang_test.dart
// Tidy sample data (no test strings), Dark look like the earlier store set.
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/i18n.dart';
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
    'places': [
      {'place': 'twitch', 'viewers': 31},
      {'place': 'youtube', 'viewers': 12},
      {'place': 'kick', 'viewers': 4},
    ],
  }
  ..answers['record.status'] = {'on': false}
  ..answers['blooms.list'] = {
    'blooms': [
      for (final (i, n) in ['Starting Soon', 'Gaming With Friends', 'Just Chatting', 'Be Right Back'].indexed)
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
    ],
  }
  ..answers['hotkey.list'] = {
    'hotkeys': [
      {'id': 'break.start', 'about': 'Start Break'},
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

  testWidgets('store pictures', (tester) async {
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
        {'kind': 'hotkey', 'id': 'break.start', 'label': 'Start Break'},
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
    tester.view.physicalSize = const Size(400, 800) * 3;
    tester.view.devicePixelRatio = 3;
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
        final png = await (await boundary.toImage(pixelRatio: 3)).toByteData(format: ui.ImageByteFormat.png);
        await File('$shots/${appLang.value}-$what.png').writeAsBytes(png!.buffer.asUint8List());
      });
    }

    await settle();
    await shot('home');
    await tester.tap(find.byIcon(Icons.chat_bubble_rounded).last);
    await settle();
    await shot('chat');
    await tester.tap(find.byIcon(Icons.grid_view_rounded).last);
    await settle();
    await shot('deck');
    await tester.tap(find.byIcon(Icons.cast_rounded).last);
    await settle();
    await shot('share');
    // sending to SprigCast (the store pictures show a share that's on; the camera picture is added after)
    void sending(bool screen) {
      final s = model.cameraSlot(screen: screen).sender!;
      s.state = Sending.live;
      s.note = t('Live in SprigCast');
      s.liveSince = DateTime.now().subtract(const Duration(minutes: 12, seconds: 48));
      (s as dynamic).notifyListeners();
    }

    sending(false);
    await settle();
    await shot('share-camera-live');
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
