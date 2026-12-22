// What's New: shows once after an update, fits the smallest and biggest phones in both looks, and the menu's
// build line reads "(test copy)" for a build made by hand.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/whats_new_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/updates_page.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];

  setUpAll(loadFonts);

  test('shows once per set of notes', () async {
    FlutterSecureStorage.setMockInitialValues({});
    expect(await const WhatsNewSeen().unseen(), isTrue);
    await const WhatsNewSeen().seen();
    expect(await const WhatsNewSeen().unseen(), isFalse);
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': 'an-older-id'});
    expect(await const WhatsNewSeen().unseen(), isTrue);
  });

  test('a build made by hand says so', () {
    expect(buildLabel, 'Version $appVersion (test copy)');
  });

  for (final (name, size) in [('small', const Size(320, 568)), ('big', const Size(440, 956))]) {
    for (final dark in [true, false]) {
      testWidgets('fits on the $name phone, ${dark ? 'Dark' : 'Light'}', (tester) async {
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: Builder(
                builder: (context) => Scaffold(
                  body: Center(
                    child: TextButton(onPressed: () => showWhatsNew(context), child: const Text('open')),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.tap(find.text('open'));
        await tester.pumpAndSettle();
        expect(find.text(whatsNew.first.title), findsOneWidget);
        expect(tester.takeException(), isNull);
        if (shots != null) {
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final image = await boundary.toImage(pixelRatio: 2);
            final png = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/whats-new-$name-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }
        await tester.tap(find.text('Got It'));
        await tester.pumpAndSettle();
        expect(find.text(whatsNew.first.title), findsNothing);
      });
    }
  }
}
