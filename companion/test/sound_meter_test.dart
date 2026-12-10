// The Mic / Phone Sound meter: where a peak lands on the bar, and the cards fit the smallest phone in both looks.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/sound_meter_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  test('peaks land on the bar by dB', () {
    expect(meterFill(0), 0);
    expect(meterFill(1), 1);
    expect(meterFill(0.5), closeTo(0.9, 0.01)); // -6 dB: red starts at -7
    expect(meterFill(0.126), closeTo(0.7, 0.01)); // -18 dB: where yellow starts
    expect(meterFill(0.0005), 0);
  });

  for (final dark in [true, false]) {
    testWidgets('meters fit 320 wide, ${dark ? 'Dark' : 'Light'}', (tester) async {
      tester.view.physicalSize = const Size(320, 200) * 3;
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
            home: const Scaffold(
              body: Padding(
                padding: EdgeInsets.all(16),
                child: Column(
                  children: [
                    SoundMeter(
                      label: 'Mic',
                      icon: Icons.mic_rounded,
                      mutedIcon: Icons.mic_off_rounded,
                      level: 0.2,
                      muted: true,
                      onTap: _noop,
                    ),
                    SizedBox(height: 10),
                    SoundMeter(label: 'Phone Sound', icon: Icons.volume_up_rounded, level: 0.7),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
      expect(tester.takeException(), isNull);
      expect(find.text('Phone Sound'), findsOneWidget);
      expect(find.text('Muted'), findsOneWidget);
      if (shots != null) {
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/meter-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }
    });
  }
}

void _noop() {}
