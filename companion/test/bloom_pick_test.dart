// Live tab, Blooms in the "Both" view: a Both bloom that a one-shape bloom replaced on one canvas only is not shown as
// picked; it says which canvas it's still on (user 2026-12-09: both tiles stayed highlighted on the iPhone).
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({'firstRunSeen': 'yes'});
    await loadFonts();
  });

  testWidgets('Both view: half-replaced Both bloom shows On Vertical, the new pick is the full pick', (tester) async {
    tester.view.physicalSize = const Size(412, 1400) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    for (final call in ['toggle', 'isEnabled']) {
      tester.binding.defaultBinaryMessenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    final pc = FakeSprigCast()
      ..answers['blooms.list'] = {
        'blooms': [
          {
            'id': 'start',
            'name': 'Starting Soon',
            'shapes': {'horizontal': 'h1', 'vertical': 'v1'},
            'onAir': ['vertical'],
          },
          {
            'id': 'brb',
            'name': 'Be Right Back',
            'shapes': {'horizontal': 'h2'},
            'onAir': ['horizontal'],
          },
          {
            'id': 'game',
            'name': 'Gaming',
            'shapes': {'horizontal': 'h3', 'vertical': 'v3'},
            'onAir': [],
          },
        ],
      };
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    Canopy.use(true);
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
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    // SHOT=/some/file.png saves a picture
    final shot = Platform.environment['SHOT'];
    if (shot != null) {
      final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
      await tester.runAsync(() async {
        final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
        await File(shot).writeAsBytes(png!.buffer.asUint8List());
      });
    }
    // Starting Soon: still on the vertical canvas only, and its tile says so
    expect(find.descendant(of: find.byKey(const Key('tile-start')), matching: find.text('Vertical')), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('tile-brb')), matching: find.text('Horizontal')), findsNothing);
    await tester.pumpAndSettle();
    if (find.text('Got It').evaluate().isNotEmpty) await tester.tap(find.text('Got It')); // What's New
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('allBlooms')));
    await tester.pumpAndSettle();
    expect(
      find.descendant(of: find.byKey(const Key('bloom-start')), matching: find.text('On Vertical')),
      findsOneWidget,
    );
    expect(find.descendant(of: find.byKey(const Key('bloom-brb')), matching: find.text('Showing now')), findsOneWidget);
    await tester.longPress(find.byKey(const Key('bloom-start')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('showOn-horizontal')));
    await tester.pumpAndSettle();
    final show = pc.got.lastWhere((g) => g['do'] == 'bloom.show');
    expect(show['data'], {'bloom': 'start', 'shape': 'horizontal'});
  });
}
