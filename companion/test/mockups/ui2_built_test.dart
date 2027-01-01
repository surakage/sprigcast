// Pictures of the built overhaul (user 2026-12-12), the same size as the mockups, for the side-by-side check. Not a
// check: SHOTS=/some/folder flutter test test/mockups/ui2_built_test.dart
import 'dart:io';
import 'dart:ui' as ui;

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
    testWidgets('built overhaul ${dark ? 'dark' : 'light'}', (tester) async {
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
      tester.view.physicalSize = const Size(412, 892) * 2;
      tester.view.devicePixelRatio = 2;
      addTearDown(tester.view.reset);
      final pc = busyPc();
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
          await File('$shots/built-${dark ? 'dark' : 'light'}-$what.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await settle();
      await shot('1-home');
      await tester.tap(find.byIcon(Icons.sensors_rounded).last);
      await settle();
      await shot('2-stream');
      await tester.tap(find.byIcon(Icons.home_rounded).last);
      await settle();
      await tester.tap(find.byIcon(Icons.person_rounded).last);
      await settle();
      await tester.pumpAndSettle();
      await shot('3-me');
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 6));
    });
  }
}
