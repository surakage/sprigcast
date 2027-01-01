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
import 'package:sprigcast_companion/ui/kit.dart' show BigButton;
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  var down = false; // SprigCast is closed: nothing answers any more
  setUpAll(loadFonts);
  setUp(() => GoSetup.testAndroid = true);
  tearDown(() => GoSetup.testAndroid = null);

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 30)));
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<CompanionModel> open(WidgetTester tester, {required bool wifi, bool dark = true, bool? near}) async {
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
    down = false;
    final pc = FakeSprigCast();
    var home = true;
    final model = CompanionModel(
      SprigCastClient(
          host: 'pc',
          port: 4455,
          key: 'k',
          events: CompanionModel.wanted,
          socket: (uri) => down ? (FakeSocket(pc)..hangUp(1006)) : pc.connect(uri),
        )
        ..homeNetwork = (() async => home)
        ..nearPc = near == null ? null : (_) async => near,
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

  // Home's picture area says it (Petal): the line shows on the other tabs
  Future<void> tab(WidgetTester tester, String name) async {
    await tester.tap(find.text(name).last);
    await settle(tester);
  }

  Future<void> onDeck(WidgetTester tester, Finder words) async {
    expect(find.byKey(const Key('linkBar')), findsNothing, reason: 'Home says it in the picture area');
    await tab(tester, 'Deck');
    expect(words, findsOneWidget);
    await tab(tester, 'Home');
  }

  for (final dark in [true, false]) {
    final look = dark ? 'dark' : 'light';
    testWidgets('off Wi-Fi in My PC mode the line is a calm needs-Wi-Fi note ($look)', (tester) async {
      final model = await open(tester, wifi: false, dark: dark);
      expect(model.link, Link.needsWifi);
      await onDeck(tester, find.textContaining('PC link needs Wi-Fi'));
      expect(find.textContaining("Can't reach"), findsNothing);
      // Petal's review 2: the picture says to join the PC's Wi-Fi, Go Live waits for the PC
      expect(find.text("Join Your PC's Wi-Fi"), findsOneWidget);
      expect(find.byKey(const Key('homeFromPhone')), findsOneWidget);
      await shot(tester, 'off-wifi-my-pc-$look');
      await close(tester, model);
    });
  }

  testWidgets('on Wi-Fi with the PC gone the line still says it can\'t reach SprigCast', (tester) async {
    final model = await open(tester, wifi: true);
    expect(model.link, Link.reconnecting);
    await onDeck(tester, find.textContaining("Can't reach SprigCast"));
    // Petal's review 2: the picture says to open SprigCast, with a way to go live from the phone
    expect(find.text('Open SprigCast On Your PC'), findsOneWidget);
    expect(tester.widget<BigButton>(find.byKey(const Key('homeGo'))).onTap, isNull, reason: 'dim until the PC answers');
    await shot(tester, 'on-wifi-pc-gone');
    await tester.tap(find.byKey(const Key('homeFromPhone')));
    await settle(tester);
    expect(find.byKey(const Key('from-phone')), findsOneWidget);
    await shot(tester, 'on-wifi-pc-gone-stream-from');
    Navigator.of(tester.element(find.byKey(const Key('from-phone')))).pop();
    await settle(tester);
    await close(tester, model);
  });

  testWidgets('live, then no answer for 10 s: the LIVE pill and On Air go, a short gap keeps them', (tester) async {
    final model = await open(tester, wifi: true);
    expect(model.link, Link.reconnecting);
    model.liveSince = DateTime.now().subtract(const Duration(minutes: 62));
    model.notifyListeners();
    await tester.pump(const Duration(seconds: 2));
    expect(model.pcUnsure, isFalse, reason: 'a short gap changes nothing');
    expect(find.byType(OnAirPill), findsWidgets);
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 10)));
    await tester.pump(const Duration(seconds: 9));
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 10)));
    await tester.pump();
    expect(model.pcUnsure, isTrue);
    expect(find.byType(OnAirPill), findsNothing, reason: 'the phone no longer knows it is live');
    expect(find.text('Muted'), findsNothing);
    await shot(tester, 'pc-gone-was-live');
    await close(tester, model);
  });

  testWidgets("on the PC's own Wi-Fi with SprigCast closed the line says to open it", (tester) async {
    final model = await open(tester, wifi: true, near: true);
    await onDeck(tester, find.text('Reconnecting to SprigCast…')); // a restart or a short drop: nothing to do yet
    down = true;
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 3300)));
    await tester.pump(const Duration(seconds: 4));
    await settle(tester);
    await onDeck(tester, find.text('Open SprigCast on your PC. This phone reconnects by itself.'));
    expect(find.text('Open SprigCast On Your PC'), findsOneWidget);
    await shot(tester, 'pc-closed');
    await close(tester, model);
  });

  testWidgets("on another Wi-Fi the line is calm: it reconnects back home", (tester) async {
    final model = await open(tester, wifi: true, near: false);
    await onDeck(tester, find.textContaining('different network than SprigCast'));
    expect(find.text("Join Your PC's Wi-Fi"), findsOneWidget, reason: 'another network: join the PC\'s');
    await shot(tester, 'other-wifi');
    await close(tester, model);
  });

  testWidgets('iPhone with Local Network off: Home says to turn it on and opens Settings, on every try', (
    tester,
  ) async {
    final model = await open(tester, wifi: true);
    final said = <String>[];
    model.client
      ..note = said.add
      ..blocked = (_, _) async => true;
    down = true;
    for (var i = 0; i < 20 && model.client.why != Why.blocked; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 300)));
      await tester.pump(const Duration(seconds: 1));
    }
    for (var i = 0; i < 3; i++) {
      await settle(tester);
      expect(model.client.why, Why.blocked, reason: 'look $i, ${model.client.misses} misses');
      expect(find.text('Turn On Local Network'), findsOneWidget);
      expect(find.text('Not Connected'), findsWidgets);
      expect(find.text('Open SprigCast On Your PC'), findsNothing, reason: "opening SprigCast wouldn't help");
      expect(find.byKey(const Key('homeFromPhone')), findsNothing);
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 2200)));
      await tester.pump(const Duration(seconds: 4));
    }
    expect(model.client.misses, greaterThan(2), reason: 'later tries ran too');
    final asked = <String>[];
    const find0 = MethodChannel('sprigcast/find');
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(find0, (c) async {
      asked.add(c.method);
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(find0, null));
    await tester.tap(find.byKey(const Key('homeOpenSettings')));
    await tester.pump();
    expect(asked, contains('openSettings'));
    await onDeck(tester, find.textContaining('Local Network is off for this app'));
    expect(said.where((l) => l.contains('Local Network')), ['link: Local Network is off for this app']);
    await shot(tester, 'local-network-off');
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
