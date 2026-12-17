// The line under the header when the PC link is down (user 2026-12-17: on mobile data, or away from home, "Can't
// reach SprigCast… same Wi-Fi?" made no sense). Off Wi-Fi it is a calm "needs Wi-Fi" note; in This Phone mode Home
// and Chat show no PC line at all, while Deck, Bot and Share (which need the PC) keep it.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup, goSetup;
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() => GoSetup.testAndroid = true);
  tearDown(() => GoSetup.testAndroid = null);

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 30)));
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<CompanionModel> open(WidgetTester tester, {required bool wifi, bool dark = true}) async {
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    for (final call in ['toggle', 'isEnabled']) {
      tester.binding.defaultBinaryMessenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    look.value = dark ? 'dark' : 'light';
    Canopy.use(dark);
    addTearDown(() => Canopy.use(true));
    tester.view.physicalSize = const Size(412, 892) * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    goSetup.setMode('pc');
    final pc = FakeSprigCast();
    var home = true;
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect)
        ..homeNetwork = (() async => home),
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
    home = wifi;
    pc.last!.hangUp(1001);
    await settle(tester);
    return model;
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/link-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  for (final dark in [true, false]) {
    final look = dark ? 'dark' : 'light';
    testWidgets('off Wi-Fi in My PC mode the line is a calm needs-Wi-Fi note ($look)', (tester) async {
      final model = await open(tester, wifi: false, dark: dark);
      expect(model.link, Link.needsWifi);
      expect(find.textContaining('PC link needs Wi-Fi'), findsOneWidget);
      expect(find.textContaining("Can't reach"), findsNothing);
      await shot(tester, 'off-wifi-my-pc-$look');
      await close(tester, model);
    });
  }

  testWidgets('on Wi-Fi with the PC gone the line still says it can\'t reach SprigCast', (tester) async {
    final model = await open(tester, wifi: true);
    expect(model.link, Link.reconnecting);
    expect(find.textContaining("Can't reach SprigCast"), findsOneWidget);
    await shot(tester, 'on-wifi-pc-gone');
    await close(tester, model);
  });

  testWidgets('This Phone mode: no PC line on Home or Chat, but Deck keeps it', (tester) async {
    final model = await open(tester, wifi: false);
    goSetup.setMode('phone');
    await settle(tester);
    expect(find.byKey(const Key('linkBar')), findsNothing);
    await shot(tester, 'off-wifi-this-phone');
    await tester.tap(find.text('Chat').last);
    await settle(tester);
    expect(find.byKey(const Key('linkBar')), findsNothing);
    await tester.tap(find.text('Deck').last);
    await settle(tester);
    expect(find.byKey(const Key('linkBar')), findsOneWidget);
    goSetup.setMode('pc');
    await close(tester, model);
  });
}
