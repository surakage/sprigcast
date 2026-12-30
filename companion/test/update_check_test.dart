// The update check: only Play / App Store copies look, on every open (Later quiets that build for the day), never over a live stream; the pop-up's
// Update Now hands over and Later closes. To also save pictures: SHOTS=/some/folder flutter test test/update_check_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/update_check.dart';

import 'fit_test.dart' show loadFonts;

class _Days implements UpdateDays {
  String? day;
  @override
  Future<String?> read() async => day;
  @override
  Future<void> write(String d) async => day = d;
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    resetUpdateCheck();
    phoneLive.live = false;
    phoneLive.starting = false;
  });

  test('versions compare number by number', () {
    expect(isNewer('0.2.0', '0.1.0'), isTrue);
    expect(isNewer('0.10.0', '0.9.9'), isTrue);
    expect(isNewer('0.1', '0.1.0'), isFalse);
    expect(isNewer('0.1.0', '0.1.0'), isFalse);
    expect(isNewer('0.0.9', '0.1.0'), isFalse);
  });

  Future<BuildContext> app(WidgetTester tester, {bool dark = true}) async {
    Canopy.use(dark);
    late BuildContext ctx;
    await tester.pumpWidget(
      RepaintBoundary(
        key: const Key('shot'),
        child: MaterialApp(
          theme: Canopy.theme(),
          home: Builder(
            builder: (c) {
              ctx = c;
              return Scaffold(backgroundColor: Canopy.bg);
            },
          ),
        ),
      ),
    );
    return ctx;
  }

  testWidgets('website and test copies never look', (tester) async {
    var looked = 0;
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async {
        looked++;
        return null;
      },
    );
    await checkForUpdate(ctx, platform: TargetPlatform.android, storeName: '', sources: src, days: _Days());
    resetUpdateCheck();
    await checkForUpdate(ctx, platform: TargetPlatform.iOS, storeName: 'play', sources: src, days: _Days());
    expect(looked, 0);
  });

  testWidgets('Play copy: pop-up, Update Now hands over, looks every open', (tester) async {
    var went = 0, looked = 0;
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async {
        looked++;
        return UpdateOffer(
          version: 'Build 10240',
          go: () async {
            went++;
            return null;
          },
        );
      },
    );
    final first = checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    await tester.pumpAndSettle();
    expect(find.text('Update Ready'), findsOneWidget);
    expect(find.textContaining('Build 10240'), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateNow')));
    await tester.pumpAndSettle();
    expect(went, 1);
    expect(find.byKey(const Key('updateSheet')), findsNothing);
    await first;
    resetUpdateCheck(); // the app opened again the same day: looks again (Dec 11: 292 came out after the morning check)
    final again = checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    await tester.pumpAndSettle();
    expect(looked, 2);
    expect(find.byKey(const Key('updateSheet')), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateLater')));
    await tester.pumpAndSettle();
    await again;
  });

  testWidgets('Later quiets that build until tomorrow, a newer build still asks', (tester) async {
    final days = _Days();
    var build = 'Build 10240';
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async => UpdateOffer(version: build, go: () async => null),
    );
    Future<void> open({DateTime? at}) async {
      resetUpdateCheck();
      final c = checkForUpdate(
        ctx,
        platform: TargetPlatform.android,
        storeName: 'play',
        sources: src,
        days: days,
        now: () => at ?? DateTime.now(),
      );
      await tester.pumpAndSettle();
      if (find.byKey(const Key('updateSheet')).evaluate().isNotEmpty) {
        await tester.tap(find.byKey(const Key('updateLater')));
        await tester.pumpAndSettle();
      }
      await c;
    }

    await open();
    expect(days.day, startsWith('Build 10240|'));
    final kept = days.day;
    await open(); // same day, same build: quiet
    expect(days.day, kept);
    build = 'Build 10250';
    await open(); // newer build: asks again
    expect(days.day, startsWith('Build 10250|'));
    await open(at: DateTime.now().add(const Duration(days: 1))); // tomorrow: asks again
    expect(
      days.day,
      startsWith('Build 10250|${DateTime.now().add(const Duration(days: 1)).toIso8601String().substring(0, 10)}'),
    );
  });

  testWidgets('the opening pages take the offer; Later there quiets it too; without them, the pop-up', (tester) async {
    final days = _Days();
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async => UpdateOffer(version: 'Build 10240', go: () async => null),
    );
    Future<void> look(String? said) => checkForUpdate(
      ctx,
      platform: TargetPlatform.android,
      storeName: 'play',
      sources: src,
      days: days,
      onOpening: (_) async => said,
    );
    await look('updating');
    expect(days.day, isNull);
    resetUpdateCheck();
    final late = look(null);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('updateSheet')), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateNow')));
    await tester.pumpAndSettle();
    await late;
    expect(days.day, isNull);
    resetUpdateCheck();
    await look('later');
    expect(days.day, startsWith('Build 10240|'));
    expect(find.byKey(const Key('updateSheet')), findsNothing);
  });

  testWidgets('a failed look shows nothing and the next open tries again', (tester) async {
    var looked = 0;
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async {
        looked++;
        throw Exception('no internet');
      },
    );
    await checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    resetUpdateCheck();
    await checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    expect(looked, 2);
    expect(find.byKey(const Key('updateSheet')), findsNothing);
  });

  testWidgets('Menu > Updates always answers', (tester) async {
    final ctx = await app(tester);
    final none = UpdateSources(android: () async => null);
    expect(
      await checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: '', sources: none),
      "This Is A Test Copy, So Google Play Can't Update It.",
    );
    expect(
      await checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: 'play', sources: none),
      'You Have The Newest Version.',
    );
    final broken = UpdateSources(android: () async => throw Exception('offline'));
    expect(
      await checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: 'play', sources: broken),
      "Couldn't Reach Google Play. Try Again Later.",
    );
    final newer = UpdateSources(
      android: () async => UpdateOffer(version: 'Build 10320', go: () async => null),
    );
    final asked = checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: 'play', sources: newer);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('updateSheet')), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateLater')));
    await tester.pumpAndSettle();
    expect(await asked, isNull);
  });

  testWidgets('a copy Play did not install is told so, not that Play is out of reach', (tester) async {
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async => throw PlatformException(
        code: 'TASK_FAILURE',
        message: '-10: Install Error(-10): The app is not owned by any user on this device.',
      ),
    );
    final said = await checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src);
    expect(said, contains("Isn't From Google Play"));
    final broken = UpdateSources(
      android: () async => throw PlatformException(code: 'TASK_FAILURE', message: '-6: x'),
    );
    expect(
      await checkForUpdateNow(ctx, platform: TargetPlatform.android, storeName: 'play', sources: broken),
      contains("Couldn't Reach"),
    );
  });

  testWidgets('a failed update says why and stays open; Later closes', (tester) async {
    final ctx = await app(tester);
    final src = UpdateSources(
      android: () async => UpdateOffer(version: 'Build 10240', go: () async => 'Update Cancelled.'),
    );
    final check = checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('updateNow')));
    await tester.pumpAndSettle();
    expect(find.text('Update Cancelled.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateLater')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('updateSheet')), findsNothing);
    await check;
  });

  testWidgets('never over a live stream: waits until Go Live ends', (tester) async {
    final ctx = await app(tester);
    phoneLive.live = true;
    final src = UpdateSources(
      android: () async => UpdateOffer(version: 'Build 10240', go: () async => null),
    );
    final check = checkForUpdate(ctx, platform: TargetPlatform.android, storeName: 'play', sources: src, days: _Days());
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('updateSheet')), findsNothing);
    phoneLive.live = false;
    phoneLive.notifyListeners();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('updateSheet')), findsOneWidget);
    await tester.tap(find.byKey(const Key('updateLater')));
    await tester.pumpAndSettle();
    await check;
  });

  for (final dark in [true, false]) {
    testWidgets('pop-up picture ${dark ? 'dark' : 'light'}', (tester) async {
      await tester.binding.setSurfaceSize(const Size(390, 844));
      final ctx = await app(tester, dark: dark);
      final src = UpdateSources(
        android: () async => UpdateOffer(version: 'Build 10240', go: () async => null),
      );
      final check = checkForUpdate(
        ctx,
        platform: TargetPlatform.android,
        storeName: 'play',
        sources: src,
        days: _Days(),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'fits a 390 wide phone');
      if (shots != null) {
        await tester.runAsync(() async {
          final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
          final image = await box.toImage(pixelRatio: 3);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          File('$shots/update-popup-${dark ? 'dark' : 'light'}.png')
            ..createSync(recursive: true)
            ..writeAsBytesSync(png!.buffer.asUint8List());
        });
      }
      await tester.tap(find.byKey(const Key('updateLater')));
      await tester.pumpAndSettle();
      await check;
      await tester.binding.setSurfaceSize(null);
    });
  }
}
