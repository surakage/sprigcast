// Effects on the live screen (user 2026-12-29; Petal phone-07/v3/live-effects): the Effects button, its panel with
// Voice and Sounds, the chip while a voice is on, on phones, tablets and folds, upright and sideways, in both looks.
// To also save pictures:  SHOTS=/some/folder flutter test test/effects_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;
import 'dart:ui' show DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/fun.dart';
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;
import 'spacing.dart';

const _ch = MethodChannel('sprigcast/phoneLive');

void main() {
  final shots = Platform.environment['SHOTS'];
  final calls = <MethodCall>[];
  setUpAll(loadFonts);
  setUp(() {
    calls.clear();
    GoSetup.testAndroid = true;
    GoFun.folder = () async => Directory.systemTemp.createTemp('fun');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_ch, (c) async {
      calls.add(c);
      if (c.method == 'effects') return {'voice': true, 'sounds': true, 'beauty': false, 'face': false};
      return null;
    });
  });
  tearDown(() {
    GoSetup.testAndroid = null;
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_ch, null);
  });

  test('every voice the phone offers has its blocks, and the pack is current', () {
    final v = jsonDecode(File('assets/fun/voices.json').readAsStringSync()) as Map<String, dynamic>;
    const runs = {
      'low_cut', 'high_cut', 'band', 'tone', 'echo', 'chorus', 'flanger', 'phaser', 'vibrato', 'tremolo', 'drive', //
      'crunch', 'buzz', 'shift', 'compress', 'limit', 'level',
    };
    for (final x in v['voices'] as List) {
      for (final b in (x as Map)['blocks'] as List) {
        expect(runs, contains((b as Map)['block']), reason: '${x['id']}');
      }
    }
    final s = jsonDecode(File('assets/fun/sounds.json').readAsStringSync()) as Map<String, dynamic>;
    for (final x in s['sounds'] as List) {
      expect(File('assets/fun/sounds/${(x as Map)['id']}.m4a').existsSync(), isTrue, reason: '${x['id']}');
    }
    final r = Process.runSync('python3', ['tool/fun_pack.py', 'check']);
    expect(r.exitCode, 0, reason: '${r.stdout}');
  });

  testWidgets('a voice goes to the phone whole, sounds play and stop', (tester) async {
    final live = PhoneLive();
    await tester.runAsync(() => live.fun.load('camera'));
    expect(calls.first.arguments, {'source': 'camera'});
    expect(live.fun.voices.length, greaterThan(50));
    await live.fun.setVoice('female');
    final fx = calls.lastWhere((c) => c.method == 'fx').arguments as Map;
    expect((fx['voice'] as Map)['pitch'], 4);
    expect(live.fun.onWords, 'Female');
    await live.fun.setVoice(null);
    expect((calls.last.arguments as Map)['voice'], isNull);
    await tester.runAsync(() => live.fun.play(live.fun.sounds.first));
    final play = calls.lastWhere((c) => c.method == 'soundPlay').arguments as Map;
    expect(File('${play['path']}').existsSync(), isTrue);
    live.onEvent({'type': 'sound', 'id': play['id'], 'playing': true, 'ms': 1200});
    expect(live.fun.playing, contains(play['id']));
    live.onEvent({'type': 'sound', 'id': play['id'], 'playing': false});
    expect(live.fun.playing, isEmpty);
    live.dispose();
  });

  testWidgets('nothing on offer: no Effects button', (tester) async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      _ch,
      (c) async => c.method == 'effects' ? {'voice': false, 'sounds': false} : null,
    );
    final live = PhoneLive()..live = true;
    await tester.runAsync(() => live.fun.load('screen'));
    final s = await tester.runAsync(_setup);
    await _show(tester, LiveScreen(live: live, setup: s!, stand: _person()));
    expect(find.byKey(const Key('liveEffects')), findsNothing);
    live.dispose();
  });

  for (final (form, w, h, fold) in const [
    ('phone', 412.0, 915.0, null),
    ('small', 320.0, 568.0, null),
    ('phone-sideways', 915.0, 412.0, null),
    ('small-sideways', 568.0, 320.0, null),
    ('tablet-upright', 800.0, 1280.0, null),
    ('tablet-sideways', 1280.0, 800.0, null),
    ('fold-open', 884.0, 1104.0, Rect.fromLTWH(440, 0, 4, 1104)),
    ('flip-tabletop', 412.0, 915.0, Rect.fromLTWH(0, 448, 412, 18)),
  ]) {
    for (final dark in [true, false]) {
      final name = '$form-${dark ? 'dark' : 'light'}';
      testWidgets('Effects fits: $name', (tester) async {
        tester.view.physicalSize = Size(w, h) * 2;
        tester.view.devicePixelRatio = 2;
        if (fold != null) {
          tester.view.displayFeatures = [
            ui.DisplayFeature(
              bounds: fold,
              type: DisplayFeatureType.fold,
              state: fold.width < fold.height ? DisplayFeatureState.postureFlat : DisplayFeatureState.postureHalfOpened,
            ),
          ];
        }
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        final live = PhoneLive()..live = true;
        live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
        live.onEvent({'type': 'stats', 'seconds': 768, 'kbps': 4400, 'health': 'good'});
        await tester.runAsync(() => live.fun.load('camera'));
        final s = await tester.runAsync(_setup);
        await _show(tester, LiveScreen(live: live, setup: s!, stand: _person()));
        expect(find.byKey(const Key('liveEffects')), findsOneWidget);
        Future<void> shot(String what) async {
          expect(tester.takeException(), isNull);
          if (shots != null) await shotEveryLanguage(tester, '$shots/$what-$name');
        }

        await shot('fx-button');
        await tester.tap(find.byKey(const Key('liveEffects')));
        await tester.pump();
        expect(find.byKey(const Key('effectsPanel')), findsOneWidget);
        // no face finder yet: Voice comes first
        expect(find.byKey(const Key('effectsTab-face')), findsNothing);
        await tester.tap(find.byKey(const Key('voice-deep')));
        await tester.pump();
        await shot('fx-voice');
        await tester.tap(find.byKey(const Key('effectsTab-sounds')));
        await tester.pump();
        live.onEvent({'type': 'sound', 'id': 'air-horn', 'playing': true, 'ms': 2000});
        await tester.pump(const Duration(milliseconds: 600));
        await shot('fx-sounds');
        await tester.tap(find.byKey(const Key('effectsClose')));
        await tester.pump();
        expect(find.byKey(const Key('effectsPanel')), findsNothing);
        // closed with a voice on: the chip says it, and a tap opens the panel again
        expect(find.byKey(const Key('effectsChip')), findsOneWidget);
        expect(find.byKey(const Key('effectsOnDot')), findsOneWidget);
        await shot('fx-on');
        await tester.tap(find.byKey(const Key('effectsChip')));
        await tester.pump();
        expect(find.byKey(const Key('effectsPanel')), findsOneWidget);
        live.onEvent({'type': 'sound', 'id': 'air-horn', 'playing': false});
        await tester.pumpWidget(const SizedBox());
        live.dispose();
      });
    }
  }
}

Future<GoSetup> _setup() async {
  FlutterSecureStorage.setMockInitialValues({
    'firstRunSeenPhone': 'yes',
    'golive.mode': 'phone',
    'golive.key.twitch': 'live_123456789',
    'golive.on.twitch': 'on',
  });
  final s = GoSetup();
  await s.load();
  return s;
}

Future<void> _show(WidgetTester tester, Widget page) async {
  await tester.pumpWidget(
    RepaintBoundary(
      key: const ValueKey('shot'),
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: Canopy.theme(),
        builder: fitTextToScreen,
        home: page,
      ),
    ),
  );
  await tester.pump();
}

Widget _person() => Container(
  decoration: const BoxDecoration(
    gradient: RadialGradient(
      center: Alignment(0, -0.5),
      radius: 1.2,
      colors: [Color(0xFFB98A5C), Color(0xFF4A3526), Color(0xFF1B1511)],
    ),
  ),
  child: Align(
    alignment: const Alignment(0, 0.4),
    child: Container(
      width: 120,
      height: 150,
      decoration: const BoxDecoration(color: Color(0xFF3A2A20), shape: BoxShape.circle),
    ),
  ),
);
