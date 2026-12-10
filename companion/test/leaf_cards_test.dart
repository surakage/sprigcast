// Leaf cards (Petal companion-ui-2): each phone leaf shows its picture from the PC (phone.thumb), the bloom it's in,
// and a pink On Air tally that follows phone.tally (Root PR 1636).
//
// To also save pictures:  SHOTS=/some/folder flutter test test/leaf_cards_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show busyPc, loadFonts;

Future<String> _png(Color top, Color bottom) async {
  final recorder = ui.PictureRecorder();
  final canvas = Canvas(recorder);
  canvas.drawRect(const Rect.fromLTWH(0, 0, 160, 90), Paint()..color = top);
  canvas.drawRect(const Rect.fromLTWH(0, 55, 160, 35), Paint()..color = bottom);
  canvas.drawCircle(const Offset(80, 40), 18, Paint()..color = const Color(0xFFF2C9A0));
  final image = await recorder.endRecording().toImage(160, 90);
  final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
  return base64Encode(bytes!.buffer.asUint8List());
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  for (final dark in [true, false]) {
    testWidgets('leaf cards with pictures and the On Air tally, ${dark ? 'Dark' : 'Light'}', (tester) async {
      FlutterSecureStorage.setMockInitialValues({});
      tester.view.physicalSize = const Size(412, 915) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      final pic = await tester.runAsync(() => _png(const Color(0xFF7A5A3A), const Color(0xFF3B2A1C)));
      final pc = busyPc()
        ..answers['app.info'] = {
          'features': ['phone.cameras', 'phone.tally', 'phone.thumb'],
        }
        ..answers['phone.cameras'] = {
          'cameras': [
            {
              'name': 'Phone Camera',
              'sourceId': 's1',
              'kind': 'camera',
              'code': 'c1',
              'onAir': true,
              'bloom': 'Gaming',
            },
            {'name': 'Overhead Cam', 'sourceId': 's2', 'kind': 'camera', 'code': 'c2', 'onAir': false, 'bloom': 'Art'},
            {'name': 'Spare Cam', 'sourceId': 's3', 'kind': 'camera', 'code': 'c3', 'onAir': false},
          ],
        }
        ..answers['phone.thumb'] = {'jpeg': pic, 'width': 160, 'height': 90};
      final model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: ListenableBuilder(
              listenable: model,
              builder: (_, _) => Scaffold(
                backgroundColor: Canopy.bg,
                body: SafeArea(child: CameraTab(model: model)),
              ),
            ),
          ),
        ),
      );
      model.client.connect();
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(model.onAir['c1'], isTrue);
      expect(find.text('On Air'), findsOneWidget);
      expect(find.text('In Gaming'), findsOneWidget);
      expect(pc.got.any((m) => m['do'] == 'phone.thumb' || m['action'] == 'phone.thumb'), isTrue);
      expect(tester.takeException(), isNull);
      if (shots != null) {
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/leaf-cards-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      // the bloom with Overhead Cam goes live: its tally lights, Phone Camera's goes out
      pc.event('phone.tally', {'code': 'c2', 'onAir': true});
      pc.event('phone.tally', {'code': 'c1', 'onAir': false});
      for (var i = 0; i < 4; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(model.onAir['c2'], isTrue);
      expect(model.onAir['c1'], isFalse);
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 10));
    });
  }
}
