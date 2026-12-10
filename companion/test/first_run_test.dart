// The first-run cards: fit the smallest and a common phone in both looks, Next walks through, Start (or Skip) ends
// them and they don't come back.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/first_run_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/first_run.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  for (final (name, size) in [('320', const Size(320, 568)), ('412', const Size(412, 915))]) {
    for (final dark in [true, false]) {
      testWidgets('walks through on $name, ${dark ? 'Dark' : 'Light'}', (tester) async {
        FlutterSecureStorage.setMockInitialValues({});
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
                    child: TextButton(onPressed: () => showFirstRun(context), child: const Text('open')),
                  ),
                ),
              ),
            ),
          ),
        );
        expect(await const FirstRunSeen().unseen(), isTrue);
        await tester.tap(find.text('open'));
        await tester.pumpAndSettle();
        for (final (i, (_, title, _)) in intros.indexed) {
          expect(find.text(title), findsOneWidget);
          expect(tester.takeException(), isNull);
          if (shots != null) {
            final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
            await tester.runAsync(() async {
              final image = await boundary.toImage(pixelRatio: 2);
              final png = await image.toByteData(format: ui.ImageByteFormat.png);
              await File('$shots/intro${i + 1}-${dark ? 'dark' : 'light'}-$name.png')
                  .writeAsBytes(png!.buffer.asUint8List());
            });
          }
          await tester.tap(find.text(i == intros.length - 1 ? 'Start' : 'Next'));
          await tester.pumpAndSettle();
        }
        expect(find.text('Read Chat Anywhere'), findsNothing);
        expect(await const FirstRunSeen().unseen(), isFalse);
      });
    }
  }

  testWidgets('Skip ends them at once', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    await tester.pumpWidget(MaterialApp(theme: Canopy.theme(), home: const FirstRun()));
    await tester.tap(find.text('Skip'));
    await tester.pump();
    expect(await const FirstRunSeen().unseen(), isFalse);
  });
}
