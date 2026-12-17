// App Store screenshots: iPhone 6.9-inch (1320 x 2868), every tab, dark and light. Not a check:
// SHOTS=/some/folder flutter test test/mockups/store_shots_test.dart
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

import '../fit_test.dart' show busyPc, loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  for (final dark in [true, false]) {
   for (final wide in [true, false]) {
    testWidgets('ipad shots ${dark ? 'dark' : 'light'} ${wide ? 'wide' : 'tall'}', (tester) async {
      FlutterSecureStorage.setMockInitialValues({
        'whatsNewSeen': whatsNew.first.id,
        'firstRunSeen': 'yes',
        'camera.url': 'https://192.168.1.20:4456/phone/abc',
        'camera.key': 'k',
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
      look.value = dark ? 'dark' : 'light';
      Canopy.use(dark);
      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      addTearDown(() => debugDefaultTargetPlatformOverride = null);
      tester.view.physicalSize = (wide ? const Size(1366, 1024) : const Size(1024, 1366)) * 2;
      tester.view.devicePixelRatio = 2;
      tester.view.padding = const FakeViewPadding(top: 24 * 2, bottom: 20 * 2);
      tester.view.viewPadding = tester.view.padding;
      addTearDown(tester.view.reset);
      final pc = busyPc()
        ..answers['stream.status'] = {
          'on': true,
          'seconds': 3725,
          'frames': 1000,
          'skipped': 0,
          'places': [
            {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
            {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
            {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
          ],
        }
        ..answers['blooms.list'] = {
          'blooms': [
            for (final (i, n) in ['Starting Soon', 'Just Chatting', 'Gameplay', 'Be Right Back', 'Ending Soon'].indexed)
              {
                'id': 'b$i',
                'name': n,
                'shapes': {'horizontal': 'b$i', 'vertical': 'b${i}v'},
                'onAir': i == 2 ? ['horizontal', 'vertical'] : [],
              },
          ],
        }
        ..answers['chat.recent'] = {
          'lines': [
            for (final (i, (who, text)) in [
              ('MossyMoth', 'just got here, what are we playing tonight?'),
              ('FernAndFrog', 'that jump was clean'),
              ('LittleAcorn', 'hi from Ohio!'),
              ('SlowAndSteady', 'the new overlay looks so good'),
              ('PebbleFox', 'GG!'),
              ('DewDrop', 'can you do the boss again on hard mode?'),
              ('CloverKnight', 'first time catching a stream, love the vibe'),
              ('MapleLeaf', 'lol the sloth wave'),
              ('WillowWisp', 'how long have you been streaming today?'),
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
      model.client.connect();
      Future<void> settle() async {
        for (var i = 0; i < 8; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 10)));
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
          await File('$shots/ipad-${wide ? 'wide' : 'tall'}-${dark ? 'dark' : 'light'}-$what.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await settle();
      await shot('1-home');
      for (final (i, label) in ['Chat', 'Deck'].indexed) {
        final f = find.text(label);
        if (f.evaluate().isEmpty) continue;
        await tester.tap(f.last);
        await settle();
        await shot('${i + 2}-${label.toLowerCase()}');
      }
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 6));
    });
  }
  }
}
