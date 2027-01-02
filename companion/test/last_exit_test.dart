// "Android closed the app last time" (user's S26, 2027-01-02): the note lay over the Smooth Skin slider while live and
// never left, and its Send Log was black on dark green.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show goSetup, phoneLive;
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/kit.dart' show BigButton, SmallButton;
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  const words = 'Android closed the app last time to free memory.';
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  tearDown(() {
    phoneLive.starting = false;
    Canopy.use(true);
  });

  Future<CompanionModel> open(WidgetTester tester, {bool dark = true, double width = 412}) async {
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    final messenger = tester.binding.defaultBinaryMessenger;
    for (final call in ['toggle', 'isEnabled']) {
      messenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    messenger.setMockMethodCallHandler(
      const MethodChannel('sprigcast/device'),
      (call) async => call.method == 'lastExit' ? {'kind': 'memory', 'time': 1, 'detail': ''} : null,
    );
    addTearDown(() => messenger.setMockMethodCallHandler(const MethodChannel('sprigcast/device'), null));
    Canopy.use(dark);
    tester.view.physicalSize = Size(width, 892) * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    goSetup.setMode('pc');
    final pc = FakeSprigCast();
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
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 30)));
      await tester.pump(const Duration(milliseconds: 100));
    }
    model.features.add('phone.log');
    return model;
  }

  Future<void> wait(WidgetTester tester, int tenths) async {
    for (var i = 0; i < tenths; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await box.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  for (final dark in [true, false]) {
    testWidgets('the note reads well and leaves by itself (${dark ? 'dark' : 'light'})', (tester) async {
      final model = await open(tester, dark: dark);
      await wait(tester, 35);
      expect(find.text(words), findsOneWidget);
      final label = tester.renderObject<RenderParagraph>(find.text('Send Log')).text.style!.color!;
      final a = label.computeLuminance(), b = Canopy.card.computeLuminance();
      expect((a > b ? a + 0.05 : b + 0.05) / (a > b ? b + 0.05 : a + 0.05), greaterThan(4.5));
      await shot(tester, 'last-exit-${dark ? 'dark' : 'light'}');
      await wait(tester, 110);
      expect(find.text(words), findsNothing);
      await close(tester, model);
    });
  }

  for (final code in ['es', 'fr']) {
    testWidgets('320 wide in $code: the button stays on one line, level with Go Live', (tester) async {
      appLang.value = code;
      addTearDown(() => appLang.value = 'en');
      final model = await open(tester, width: 320);
      await wait(tester, 35);
      final button = find.widgetWithText(SmallButton, t('Send Log'));
      expect(button, findsOneWidget);
      expect(tester.getSize(button).height, lessThan(50));
      final note = tester.getRect(find.descendant(of: find.byType(SnackBar), matching: find.byType(Material)).first);
      final go = tester.getRect(find.byType(BigButton).last);
      expect([note.left, note.right], [go.left, go.right]);
      await shot(tester, 'last-exit-320-$code');
      await close(tester, model);
    });
  }

  testWidgets('going live from the phone takes the note away at once', (tester) async {
    final model = await open(tester);
    await wait(tester, 35);
    expect(find.text(words), findsOneWidget);
    phoneLive.starting = true;
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    phoneLive.notifyListeners();
    await wait(tester, 10);
    expect(find.text(words), findsNothing);
    await close(tester, model);
  });

  testWidgets('no note over a live already running', (tester) async {
    final model = await open(tester);
    phoneLive.starting = true;
    await wait(tester, 40);
    expect(find.text(words), findsNothing);
    await close(tester, model);
  });
}
