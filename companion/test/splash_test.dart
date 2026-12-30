// The opening logos: SlothBloom 3 s, SprigCast 3 s, a tap skips them, nothing live waits for them, and a newer copy is
// the third page.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/splash.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/update_check.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  setUpAll(loadFonts);
  setUp(() => Splash.aside.value = false);

  Future<void> open(WidgetTester tester, {Size size = const Size(412, 892), bool dark = true}) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Canopy.use(dark);
    await tester.pumpWidget(
      RepaintBoundary(
        key: const Key('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          builder: (_, child) => Splash(child: child!),
          home: const Scaffold(body: Center(child: Text('Home'))),
        ),
      ),
    );
  }

  final splash = find.byKey(const Key('splash'));

  testWidgets('SlothBloom for 3 seconds, SprigCast for 3, then the app', (tester) async {
    await open(tester);
    expect(find.text('Home'), findsOneWidget); // the app is already loading behind
    await tester.pump(const Duration(milliseconds: 2900));
    expect(find.text('SlothBloom'), findsOneWidget);
    expect(find.text('SprigCast'), findsNothing);
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pump();
    expect(find.text('SprigCast'), findsOneWidget);
    expect(find.text('SlothBloom'), findsNothing);
    await tester.pump(const Duration(milliseconds: 2300));
    expect(splash, findsOneWidget);
    await tester.pump(const Duration(milliseconds: 500)); // past 6 seconds
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
  });

  testWidgets('a tap skips the logos', (tester) async {
    await open(tester);
    await tester.tap(splash);
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
  });

  testWidgets('something live: the logos step aside', (tester) async {
    await open(tester);
    Splash.aside.value = true;
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
  });

  testWidgets('Calmer Motion: no fade, and they still go', (tester) async {
    tester.platformDispatcher.accessibilityFeaturesTestValue = const FakeAccessibilityFeatures(disableAnimations: true);
    addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
    await open(tester);
    await tester.pump(const Duration(seconds: 3));
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
  });

  UpdateOffer newer({Future<String?> Function()? go}) =>
      UpdateOffer(version: 'Version 0.2.0', go: go ?? () async => null);
  final updatePage = find.byKey(const Key('updatePage'));

  testWidgets('both logos, then the update page, and it waits for an answer', (tester) async {
    await open(tester);
    final said = Splash.update(newer());
    await tester.pump(const Duration(milliseconds: 5900));
    expect(updatePage, findsNothing);
    expect(find.text('SprigCast'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(seconds: 20));
    expect(updatePage, findsOneWidget);
    await tester.tapAt(const Offset(200, 20)); // beside the buttons: nothing
    await tester.pumpAndSettle();
    expect(updatePage, findsOneWidget);
    await tester.tap(find.byKey(const Key('updateLater')));
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
    expect(await said, 'later');
  });

  testWidgets('a tap skips the logos to the update page; a failed update says why', (tester) async {
    await open(tester);
    var fails = true;
    final said = Splash.update(newer(go: () async => fails ? "Couldn't Open the App Store." : null));
    await tester.tap(splash);
    await tester.pumpAndSettle();
    expect(find.textContaining('Version 0.2.0'), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateNow')));
    await tester.pumpAndSettle();
    expect(find.text("Couldn't Open the App Store."), findsOneWidget);
    fails = false;
    await tester.tap(find.byKey(const Key('updateNow')));
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
    expect(await said, 'updating');
  });

  testWidgets('no update page once the logos are gone, or when something goes live', (tester) async {
    await open(tester);
    final said = Splash.update(newer());
    Splash.aside.value = true;
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
    expect(await said, isNull);
    expect(await Splash.update(newer()), isNull);
  });

  testWidgets('a skipped SlothBloom fades away as itself', (tester) async {
    await open(tester);
    await tester.tap(splash);
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 50));
      expect(find.text('SprigCast'), findsNothing);
    }
    await tester.pumpAndSettle();
    expect(splash, findsNothing);
  });

  testWidgets('the first frame has its picture already', (tester) async {
    await tester.runAsync(Splash.ready);
    await open(tester);
    expect(tester.widget<RawImage>(find.descendant(of: splash, matching: find.byType(RawImage))).image, isNotNull);
    await tester.tap(splash);
    await tester.pumpAndSettle();
  });

  final shots = Platform.environment['SHOTS'];
  for (final (name, size, lang) in const [
    ('big', Size(412, 892), 'en'),
    ('small', Size(320, 568), 'en'),
    ('wide', Size(800, 360), 'en'),
    ('small-fr', Size(320, 568), 'fr'),
    ('small-es', Size(320, 568), 'es'),
  ]) {
    for (final dark in const [true, false]) {
      testWidgets('fits $name ${dark ? 'dark' : 'light'}', (tester) async {
        appLang.value = lang;
        addTearDown(() => appLang.value = 'en');
        await open(tester, size: size, dark: dark);
        final said = Splash.update(newer(go: () async => t("Couldn't Open the App Store.")));
        for (final step in ['1slothbloom', '2sprigcast', '3update', '4failed']) {
          await tester.runAsync(() async {
            for (final e in find.byType(Image).evaluate()) {
              await precacheImage((e.widget as Image).image, e);
            }
          });
          await tester.pump(const Duration(milliseconds: 400));
          expect(tester.takeException(), isNull);
          if (shots != null) {
            await tester.runAsync(() async {
              final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
              final png = await (await box.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
              File('$shots/splash-$step-$name-${dark ? 'dark' : 'light'}.png')
                  .writeAsBytesSync(png!.buffer.asUint8List());
            });
          }
          if (step == '3update') {
            await tester.ensureVisible(find.byKey(const Key('updateNow')));
            await tester.tap(find.byKey(const Key('updateNow')));
          } else if (step != '4failed') {
            await tester.pump(const Duration(seconds: 3));
          }
          await tester.pump(const Duration(milliseconds: 400));
          await tester.pump();
        }
        await tester.ensureVisible(find.byKey(const Key('updateLater')));
        await tester.tap(find.byKey(const Key('updateLater')));
        await tester.pumpAndSettle();
        expect(await said, 'later');
      });
    }
  }
}
