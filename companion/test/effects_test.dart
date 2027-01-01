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
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/fun.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;
import 'spacing.dart';

const _ch = MethodChannel('sprigcast/phoneLive');

void main() {
  final shots = Platform.environment['SHOTS'];
  final calls = <MethodCall>[];
  setUpAll(loadFonts);
  setUp(() {
    calls.clear();
    FlutterSecureStorage.setMockInitialValues({}); // no effects kept from an earlier test
    GoSetup.testAndroid = true;
    GoFun.folder = () async => Directory.systemTemp.createTemp('fun');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_ch, (c) async {
      calls.add(c);
      if (c.method == 'effects') return {'voice': true, 'sounds': true, 'beauty': true, 'face': true};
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

  test('the face pack is current and every picture is there', () {
    final f = jsonDecode(File('assets/face/faces.json').readAsStringSync()) as Map<String, dynamic>;
    for (final x in [...f['filters'] as List, ...f['beauty'] as List]) {
      final m = x as Map;
      expect(File('assets/face/tiles/${m['id']}.webp').existsSync(), isTrue, reason: '${m['id']}');
      for (final k in ['paint', 'deep', 'makeup', 'makeupDeep']) {
        if (m[k] != null) expect(File('${m[k]}').existsSync(), isTrue, reason: '${m[k]}');
      }
    }
    final r = Process.runSync('python3', ['tool/face_pack.py', 'check']);
    expect(r.exitCode, 0, reason: '${r.stdout}${r.stderr}');
  });

  test('every picture faces.json names is packed into the app', () {
    // (Flutter packs only the folders pubspec.yaml lists, not the folders inside them: the fruit's pictures were left
    // out of the app until assets/face/fruit/ was listed)
    final listed = {
      for (final line in File('pubspec.yaml').readAsLinesSync())
        if (RegExp(r'^\s+- (assets/\S+/)$').firstMatch(line) case final m?) m.group(1)!,
    };
    final named = <String>[];
    void walk(Object? v) {
      if (v is String && v.startsWith('assets/')) named.add(v);
      if (v is Map) v.values.forEach(walk);
      if (v is List) v.forEach(walk);
    }

    walk(jsonDecode(File('assets/face/faces.json').readAsStringSync()));
    expect(named, isNotEmpty);
    for (final file in named) {
      expect(File(file).existsSync(), isTrue, reason: file);
      expect(
        listed,
        contains(file.substring(0, file.lastIndexOf('/') + 1)),
        reason: '$file: its folder is not in pubspec.yaml',
      );
    }
  });

  testWidgets('every Face tab name fits two lines on the smallest tile, in every language', (tester) async {
    final live = PhoneLive();
    await tester.runAsync(() => live.fun.load('camera'));
    final was = appLang.value;
    final cut = <String>[];
    for (final lang in ['en', 'es', 'fr']) {
      appLang.value = lang;
      for (final f in live.fun.faces) {
        final tp = TextPainter(
          text: TextSpan(
            text: t(f.name),
            style: const TextStyle(fontFamily: 'Nunito', fontWeight: FontWeight.w800, fontSize: 12, height: 1.2),
          ),
          maxLines: 2,
          textDirection: TextDirection.ltr,
        )..layout(maxWidth: 62);
        if (tp.didExceedMaxLines) cut.add('$lang: ${t(f.name)}');
        tp.dispose();
      }
    }
    appLang.value = was;
    expect(cut, isEmpty, reason: 'names that need a third line on a 62 px tile');
    live.dispose();
  });

  testWidgets('a face filter, makeup and the sliders go to the phone whole', (tester) async {
    final live = PhoneLive();
    await tester.runAsync(() => live.fun.load('camera'));
    expect(live.fun.faces.length, greaterThan(10));
    await live.fun.setFace('skull');
    var fx = calls.lastWhere((c) => c.method == 'fx').arguments as Map;
    expect((fx['face'] as Map)['paint'], 'assets/face/paint-skull.webp');
    expect(fx['beauty'], isNull);
    expect(live.fun.onWords, 'Sugar Skull');
    await live.fun.setBeauty(smooth: 0.45, brighten: 0.2, done: true);
    fx = calls.last.arguments as Map;
    expect((fx['beauty'] as Map)['smooth'], 0.45);
    expect((fx['beauty'] as Map)['glow'], 0.2);
    expect(fx['face'], isNotNull);
    // a critter goes with its paint, ears and mane (user 12-31: "fix the sloth and the others")
    await live.fun.setFace('sloth');
    fx = calls.last.arguments as Map;
    expect((fx['face'] as Map)['paint'], 'assets/face/paint-sloth.webp');
    final ears = ((fx['face'] as Map)['critter'] as Map)['ears'] as List;
    expect(ears.length, 2);
    expect(ears.map((e) => (e as Map)['side']), [-1, 1]);
    for (final e in ears) {
      expect(File('${(e as Map)['file']}').existsSync(), isTrue);
    }
    await live.fun.setFace('lion');
    fx = calls.last.arguments as Map;
    expect((((fx['face'] as Map)['critter'] as Map)['mane'] as Map)['snug'], 0.8);
    expect(live.fun.faces.take(6).map((f) => f.id), ['sloth', 'bunny', 'bear', 'fox', 'cat', 'lion']);
    // a fruit goes whole, every picture with its turn and nod (user 12-31: banana and three more)
    await live.fun.setFace('banana');
    fx = calls.last.arguments as Map;
    final fruit = (fx['face'] as Map)['fruit'] as Map;
    expect((fruit['pictures'] as List).length, 19);
    for (final p in fruit['pictures'] as List) {
      expect(File('${(p as Map)['file']}').existsSync(), isTrue);
    }
    expect(live.fun.faces.where((f) => f.fruit != null).map((f) => f.id), [
      'banana',
      'apple',
      'strawberry',
      'pineapple',
    ]);
    // makeup goes with the touch-up, and has a copy for deep skin
    await live.fun.setFace('glam');
    fx = calls.last.arguments as Map;
    expect(fx['face'], isNull);
    expect((fx['beauty'] as Map)['makeup'], 'assets/face/paint-glam.webp');
    expect((fx['beauty'] as Map)['makeupDeep'], 'assets/face/paint-glam@deep.webp');
    await live.fun.setFace(null);
    await live.fun.setBeauty(smooth: 0, brighten: 0);
    fx = calls.last.arguments as Map;
    expect(fx['face'], isNull);
    expect(fx['beauty'], isNull);
    expect(live.fun.onWords, '');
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

  for (final (form, w, h, fold, source) in const [
    ('phone', 412.0, 915.0, null, 'camera'),
    ('small', 320.0, 568.0, null, 'camera'),
    ('phone-sideways', 915.0, 412.0, null, 'camera'),
    ('small-sideways', 568.0, 320.0, null, 'camera'),
    ('small-sideways-cameras', 568.0, 320.0, null, 'cameras'),
    ('tablet-upright', 800.0, 1280.0, null, 'camera'),
    ('tablet-sideways', 1280.0, 800.0, null, 'camera'),
    ('fold-open', 884.0, 1104.0, Rect.fromLTWH(440, 0, 4, 1104), 'camera'),
    ('flip-tabletop', 412.0, 915.0, Rect.fromLTWH(0, 448, 412, 18), 'camera'),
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
        final live = PhoneLive()
          ..live = true
          ..source = source;
        live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
        live.onEvent({'type': 'stats', 'seconds': 768, 'kbps': 4400, 'health': 'good'});
        await tester.runAsync(() => live.fun.load('camera'));
        final s = await tester.runAsync(_setup);
        final model = await _chatModel(tester);
        await _show(tester, LiveScreen(live: live, setup: s!, model: model, stand: _person()));
        expect(find.byKey(const Key('liveEffects')), findsOneWidget);
        Future<void> shot(String what) async {
          expect(tester.takeException(), isNull);
          if (shots != null) await shotEveryLanguage(tester, '$shots/$what-$name');
        }

        await shot('fx-button');
        await tester.tap(find.byKey(const Key('liveEffects')));
        await tester.pump();
        expect(find.byKey(const Key('effectsPanel')), findsOneWidget);
        // a camera: Face comes first
        expect(find.byKey(const Key('effectsTab-face')), findsOneWidget);
        await tester.tap(find.byKey(const Key('face-sloth')));
        await tester.pump();
        await live.fun.setBeauty(smooth: 0.45, brighten: 0.2);
        await tester.pump();
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
        });
        await tester.pump();
        expect(find.byKey(const Key('faceSmooth')), findsOneWidget);
        expect(find.text('Looking for your face…'), findsOneWidget);
        await shot('fx-face');
        await tester.tap(find.byKey(const Key('effectsTab-voice')));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        await tester.tap(find.byKey(const Key('voice-deep')));
        await tester.pump();
        // the voices' drawn pictures load before the picture is taken
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
        });
        await tester.pump();
        await shot('fx-voice');
        await tester.tap(find.byKey(const Key('effectsTab-sounds')));
        await tester.pump(); // the slide starts on this frame
        await tester.pump(const Duration(milliseconds: 300)); // and has ended by this one
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
        });
        await tester.pump();
        // the picked pill sits on Sounds, not Voice, once the slide ends
        Color pill(String t0) =>
            ((tester
                        .widget<AnimatedContainer>(
                          find.descendant(
                            of: find.byKey(Key('effectsTab-$t0')),
                            matching: find.byType(AnimatedContainer),
                          ),
                        )
                        .decoration
                    as BoxDecoration?)!
                .color!);
        expect(pill('voice'), Colors.transparent);
        expect(pill('sounds'), isNot(Colors.transparent));
        await shot('fx-sounds-idle');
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
        expect(live.fun.onWords, 'Sloth Face · Deep Voice');
        // the face lost with a filter on: the chip says so (Petal: a filter is never let go quietly)
        live.onEvent({'type': 'face', 'seen': false});
        await tester.pump();
        expect(live.fun.lostWords, 'No face seen · Sloth Face');
        expect(live.fun.faceLost, isTrue);
        await shot('fx-on-face-lost');
        live.onEvent({'type': 'face', 'seen': true});
        await tester.pump();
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

/// A linked PC with three chat lines.
Future<CompanionModel> _chatModel(WidgetTester tester) async {
  final pc = FakeSprigCast()
    ..answers['app.info'] = {
      'features': ['chat.parts'],
    }
    ..answers['chat.recent'] = {
      'lines': [
        for (final (i, (u, t)) in [
          ('pip_fan', 'lets goooo'),
          ('cozy_newbie', 'hi from the phone!'),
          ('night_owl', 'audio sounds great'),
        ].indexed)
          {'platform': 'twitch', 'id': '$i', 'user': u, 'userId': 'u$i', 'text': t, 'color': '#C79BFF'},
      ],
    };
  final model = CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
  );
  await tester.runAsync(() async => model.client.connect());
  for (var i = 0; i < 40 && model.chat.length < 3; i++) {
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 20));
  }
  return model;
}

/// The camera as the phone shows it: the stream's 16:9 box fitted whole (so a shrunk view shows the whole face).
Widget _person() => FittedBox(
  fit: BoxFit.contain,
  child: SizedBox(width: 1920, height: 1080, child: _room()),
);

Widget _room() => Container(
  decoration: const BoxDecoration(
    gradient: RadialGradient(
      center: Alignment(0, -0.5),
      radius: 1.2,
      colors: [Color(0xFFB98A5C), Color(0xFF4A3526), Color(0xFF1B1511)],
    ),
  ),
  child: Align(
    alignment: const Alignment(0, 0.2),
    child: Container(
      width: 340,
      height: 440,
      decoration: BoxDecoration(
        color: const Color(0xFFE0B48C),
        borderRadius: BorderRadius.circular(170),
        border: Border.all(color: const Color(0xFF3A2A20), width: 40),
      ),
      child: const Center(
        child: Text('face', style: TextStyle(fontSize: 90, color: Color(0xFF3A2A20))),
      ),
    ),
  ),
);
