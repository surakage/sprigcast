// Go Live On Phone: the setup, keys, Ready Check, live screen, Hold to End and Stream Ended (Petal companion-ui-4).
// To also save pictures:  SHOTS=/some/folder flutter test test/golive_test.dart
import 'dart:io';
import 'dart:ui' as ui;
import 'dart:ui' show DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/golive/net_check.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/read_aloud.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/ui/action_disc.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    GoSetup.testAndroid = true;
    netCheckForTest = NetCheck(measure: () async => null, kind: () async => '');
  });
  tearDown(() => GoSetup.testAndroid = null);

  test('best settings for the network: mobile keeps room and stays at 720p', () {
    expect(bestFor(20, 2, 'wifi').quality.id, '720p60'); // light and smooth: never past 720p60
    expect(bestFor(8, 1, 'wifi').quality.id, '720p60');
    expect(bestFor(6, 1, 'wifi').quality.id, '720p30');
    expect(bestFor(8, 1, 'mobile').quality.id, '720p30'); // mobile keeps more room than Wi-Fi
    expect(bestFor(12, 1, 'mobile').quality.id, '720p60');
    // user 2026-12-15: a weak mobile signal now gets 480p or 360p instead of a 720p that doesn't fit
    final slow = bestFor(5, 2, 'mobile');
    expect(slow.fits, isTrue);
    expect(slow.quality.id, '360p30');
    expect(bestFor(4, 1, 'mobile').quality.id, '480p30');
    final none = bestFor(0.5, 1, 'mobile');
    expect(none.fits, isFalse);
    expect(none.quality.id, '360p30');
    expect(goQuality('nonsense').id, '720p30'); // new setups start at 720p 30
    expect(gbPerHour(3000, 1), closeTo(1.35, 0.01));
  });

  testWidgets('the network card suggests and uses the best settings', (tester) async {
    tester.view.physicalSize = const Size(412, 915) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    FlutterSecureStorage.setMockInitialValues({
      'golive.key.twitch': 'live_1',
      'golive.on.twitch': 'on',
      'golive.quality': '1080p30',
    });
    final s = GoSetup();
    await tester.runAsync(s.load);
    final net = NetCheck(measure: () async => 12.0, kind: () async => 'mobile');
    Canopy.use(true);
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(
          body: SingleChildScrollView(
            child: RepaintBoundary(
              key: const Key('netShot'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: GoLiveSetup(setup: s, onNext: () {}, net: net),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    // the network test sits behind the violet Quality tile (user 2026-12-12 overhaul: one-page setup)
    await tester.tap(find.byKey(const Key('goQuality')));
    await tester.pumpAndSettle();
    expect(find.text('Mobile Data'), findsOneWidget);
    expect(find.text('12.0 Mbps up'), findsOneWidget);
    expect(find.text('Best for 1 place: 720p 60 fps'), findsOneWidget);
    expect(find.textContaining('GB an hour'), findsOneWidget);
    await tester.tap(find.byKey(const Key('netUseBest')));
    await tester.pump();
    expect(s.quality, '720p60');
    expect(find.byKey(const Key('netUseBest')), findsNothing);
    if (shots != null) {
      await tester.runAsync(() async {
        final png =
            await (await tester
                    .renderObject<RenderRepaintBoundary>(find.byKey(const Key('netShot')))
                    .toImage(pixelRatio: 2))
                .toByteData(format: ui.ImageByteFormat.png);
        await File('$shots/golnet-mobile-dark-412.png').writeAsBytes(png!.buffer.asUint8List());
      });
    }
    expect(tester.takeException(), isNull);
  });

  test('upload needed counts each place', () {
    expect(needsMbps(4500, 1), 6);
    expect(needsMbps(4500, 2), 12);
    expect(needsMbps(3000, 0), 4);
  });

  test('keys stay on the phone; a saved key turns its place on', () async {
    FlutterSecureStorage.setMockInitialValues({
      'golive.mode': 'phone',
      'golive.key.twitch': 'live_123',
      'golive.on.twitch': 'on',
      'golive.on.kick': 'on', // no key: stays off
      'golive.source': 'both',
    });
    final s = GoSetup();
    await s.load();
    expect(s.mode, 'phone');
    expect(s.picked.map((p) => p.id), ['twitch']);
    expect(s.source, 'both');
    s.saveKey('youtube', ' abcd-efgh ', null);
    expect(s.keys['youtube'], 'abcd-efgh');
    expect(s.picked.map((p) => p.id), ['twitch', 'youtube']);
    expect(s.serverFor('youtube'), 'rtmps://a.rtmps.youtube.com:443/live2');
    s.saveKey('kick', 'sk_1', 'rtmps://my.server/app');
    expect(s.serverFor('kick'), 'rtmps://my.server/app');
    s.saveKey('twitch', '', null);
    expect(s.picked.map((p) => p.id), ['youtube', 'kick']);
    final kept = await const FlutterSecureStorage().readAll();
    expect(kept['golive.key.youtube'], 'abcd-efgh');
    expect(kept.containsKey('golive.key.twitch'), isFalse);

    GoSetup.testAndroid = false; // iPhone: no Both
    final again = GoSetup();
    await again.load();
    expect(again.source, 'camera');
  });

  test('the live numbers follow the phone', () {
    final live = PhoneLive();
    live.live = true;
    live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
    live.onEvent({
      'type': 'stats',
      'seconds': 768,
      'kbps': 4400,
      'targetKbps': 4500,
      'health': 'good',
      'heat': 36.5,
      'battery': 64,
      'places': [
        {'name': 'Twitch', 'state': 'live', 'dropped': 3},
      ],
    });
    expect(live.places['Twitch']!.state, 'live');
    expect(live.places['Twitch']!.dropped, 3);
    expect(live.seconds, 768);
    live.onEvent({'type': 'stepdown', 'kbps': 3400, 'words': 'Upload is slow: quality lowered to 3.4 Mbps.'});
    expect(live.toast, contains('3.4 Mbps'));
    live.onEvent({'type': 'ended', 'why': 'Android stopped the screen share.', 'seconds': 770});
    expect(live.live, isFalse);
    expect(live.endedWhy, 'Android stopped the screen share.');
    live.dispose();
  });

  test('dead zones: the live screen hears of them and Stream Ended lists them by time', () {
    final live = PhoneLive();
    live.live = true;
    live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
    live.onEvent({'type': 'place', 'name': 'Kick', 'state': 'live', 'words': 'Live'});
    live.onEvent({'type': 'deadZone', 'on': true, 'main': 'Twitch'});
    expect(live.deadZone, isTrue);
    expect(live.toast, 'Lost Signal · Viewers See Back Soon · Twitch First');
    live.onEvent({'type': 'deadZone', 'on': false, 'seconds': 40});
    expect(live.deadZone, isFalse);
    expect(live.toast, 'Signal Back · Live Picture Again');
    live.onEvent({
      'type': 'ended',
      'seconds': 900,
      'deadZones': [
        {'at': 95, 'seconds': 40},
      ],
    });
    live.onEvent({'type': 'kept', 'seconds': 45, 'where': 'Movies/SprigCast'});
    expect(live.summary!['keptCopies'], 1);
    live.dispose();

    expect(deadZoneLine(const {}), isNull);
    expect(
      deadZoneLine(const {
        'deadZones': [
          {'at': 5700, 'seconds': 40},
        ],
      }),
      '1 Dead Zone · Longest 40 s · At 1:35:00',
    );
    expect(
      deadZoneLine(const {
        'deadZones': [
          {'at': 95, 'seconds': 12},
          {'at': 113, 'seconds': 75},
          {'at': 130, 'seconds': 5},
        ],
        'keptCopies': 1,
      }),
      '3 Dead Zones · Longest 1 min 15 s · At 0:01:35, 0:01:53 and 0:02:10\nKept On This Phone In Movies/SprigCast',
    );
  });

  test('a place that never went live ends as failed, not "cleanly"', () {
    final live = PhoneLive();
    live.live = true;
    live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'retrying', 'words': 'Reconnecting in 4 s'});
    live.onEvent({'type': 'place', 'name': 'YouTube', 'state': 'live', 'words': 'Live'});
    live.onEvent({'type': 'place', 'name': 'YouTube', 'state': 'retrying', 'words': 'Reconnecting in 2 s'});
    live.onEvent({'type': 'ended', 'seconds': 16});
    expect(live.places['Twitch']!.state, 'failed');
    expect(live.places['Twitch']!.words, 'Never Went Live: Reconnecting in 4 s');
    expect(live.places['YouTube']!.state, 'stopped');
    live.dispose();
  });

  // A stand-in camera picture: a warm room and a head and shoulders, like Petal's mockups.
  Widget person() => Container(
    decoration: const BoxDecoration(
      gradient: RadialGradient(
        center: Alignment(0, -0.5),
        radius: 1.2,
        colors: [Color(0xFFB98A5C), Color(0xFF4A3526), Color(0xFF1B1511)],
      ),
    ),
    child: Align(
      alignment: const Alignment(0, 1),
      child: SizedBox(
        width: 260,
        height: 380,
        child: Stack(
          alignment: Alignment.topCenter,
          children: [
            Positioned(
              top: 0,
              child: Container(
                width: 110,
                height: 110,
                decoration: const BoxDecoration(color: Color(0xFF3A2A20), shape: BoxShape.circle),
              ),
            ),
            Positioned(
              top: 120,
              child: Container(
                width: 240,
                height: 280,
                decoration: const BoxDecoration(
                  color: Color(0xFF3F6656),
                  borderRadius: BorderRadius.vertical(top: Radius.circular(120)),
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );

  for (final (w, h) in [(412.0, 915.0), (320.0, 568.0)]) {
    for (final dark in [true, false]) {
      final name = '${dark ? 'dark' : 'light'}-${w.round()}';

      Future<void> size(WidgetTester tester, {bool sideways = false}) async {
        final s = sideways ? Size(h, w) : Size(w, h);
        tester.view.physicalSize = s * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
      }

      Future<void> show(WidgetTester tester, Widget page) async {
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
        // the logos load before the picture
        await tester.runAsync(() async {
          final at = tester.element(find.byType(Scaffold).first);
          for (final a in [Canopy.logo, for (final p in goPlaces) 'assets/brand/${p.id}.png']) {
            await precacheImage(AssetImage(a), at);
          }
        });
        await tester.pump();
      }

      // a linked PC that isn't connected: enough for the violet menu
      CompanionModel pcModel() => CompanionModel(
        SprigCastClient(
          host: 'pc',
          port: 4455,
          key: 'k',
          events: CompanionModel.wanted,
          socket: FakeSprigCast().connect,
        ),
      );

      Future<void> shot(WidgetTester tester, String what, {String? as}) async {
        if (shots == null) return;
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/$what-${as ?? name}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      Future<GoSetup> setup({String source = 'camera'}) async {
        FlutterSecureStorage.setMockInitialValues({
          'golive.mode': 'phone',
          'golive.key.twitch': 'live_123456789',
          'golive.on.twitch': 'on',
          'golive.source': source,
        });
        final s = GoSetup();
        await s.load();
        return s;
      }

      testWidgets('setup and the key sheet, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        netCheckForTest = NetCheck()..show(network: 'wifi', mbps: 12.4);
        var next = 0;
        await show(
          tester,
          Scaffold(
            body: SafeArea(
              child: Column(
                children: [
                  GoHeader('Go Live On Phone', model: pcModel()),
                  Expanded(
                    child: ListView(
                      padding: w < 340
                          ? const EdgeInsets.fromLTRB(10, 10, 10, 16)
                          : const EdgeInsets.fromLTRB(16, 14, 16, 20),
                      children: [
                        ListenableBuilder(
                          listenable: s!,
                          builder: (context, _) => IconPick<String>(
                            items: const [
                              ('pc', Icons.desktop_windows_rounded, 'My PC'),
                              ('phone', Icons.smartphone_rounded, 'This Phone'),
                            ],
                            value: s.mode,
                            onPick: s.setMode,
                          ),
                        ),
                        const SizedBox(height: 12),
                        GoLiveSetup(setup: s, onNext: () => next++),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        );
        await tester.pump();
        expect(find.text('Both'), findsOneWidget);
        expect(find.byKey(const Key('add-youtube')), findsOneWidget);
        expect(find.byKey(const Key('add-kick')), findsOneWidget);
        expect(find.text('720p · 30 fps · 3.0 Mbps'), findsOneWidget);
        // Read Chat Aloud is a real switch on this first page (user 2026-12-12)
        expect(find.byKey(const Key('readAloudSwitch')), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golsetup');
        final was = readAloud.on;
        await tester.ensureVisible(find.byKey(const Key('readAloudSwitch')));
        await tester.pump();
        await tester.tap(find.byKey(const Key('readAloudSwitch')));
        await tester.pump();
        expect(readAloud.on, !was);
        await tester.pump(const Duration(milliseconds: 400));
        await shot(tester, 'golsetup-readaloud');
        await tester.tap(find.byKey(const Key('readAloudSwitch')));
        await tester.pump();
        expect(readAloud.on, was);

        await tester.ensureVisible(find.byKey(const Key('source-both')));
        await tester.pump();
        await tester.tap(find.byKey(const Key('source-both')));
        await tester.pump();
        expect(s.source, 'both');
        await shot(tester, 'golboth');
        await tester.tap(find.byKey(const Key('source-camera')));
        await tester.pump(); // Camera adds the Stand By card in the Quality sheet

        await tester.ensureVisible(find.byKey(const Key('goNext')));
        await tester.pump();
        await tester.tap(find.byKey(const Key('goNext')));
        expect(next, 1);

        await tester.ensureVisible(find.byKey(const Key('add-youtube')));
        await tester.pump();
        await tester.tap(find.byKey(const Key('add-youtube')));
        await tester.pumpAndSettle();
        await tester.enterText(find.byKey(const Key('keyField')), 'abcd-efgh-ijkl-mnop');
        await tester.pump();
        expect(tester.takeException(), isNull);
        await shot(tester, 'golkey');
        await tester.tap(find.byKey(const Key('saveKey')));
        await tester.pumpAndSettle();
        expect(s.picked.map((p) => p.id), ['twitch', 'youtube']);
        // the Quality sheet: the upload two places need
        await tester.ensureVisible(find.byKey(const Key('goQuality')));
        await tester.tap(find.byKey(const Key('goQuality')));
        await tester.pumpAndSettle();
        expect(find.text('3,000 kbps · Needs 8 Mbps Upload'), findsOneWidget);
        // user 2026-12-15: lower picks for mobile, and the data an hour for every place's copy
        expect(find.byKey(const Key('quality-480p30')), findsOneWidget);
        expect(find.byKey(const Key('quality-360p30')), findsOneWidget);
        expect(find.text('About 2.7 GB Data An Hour · 2 Places'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golquality');
        await tester.tap(find.byKey(const Key('quality-480p30')));
        await tester.pump();
        expect(s.quality, '480p30');
        expect(find.text('1,500 kbps · Needs 4 Mbps Upload'), findsOneWidget);
        await tester.tap(find.byKey(const Key('quality-720p60')));
        await tester.pump();
        expect(find.byKey(const Key('camera60Note')), findsOneWidget); // honest: 60 only if the camera can
        expect(tester.takeException(), isNull);
        await shot(tester, 'golquality60');
        await tester.tap(find.byKey(const Key('quality-720p30')));
        await tester.pump();
        // Long Stream: off at first, kept once picked
        expect(s.longStream, isFalse);
        await tester.ensureVisible(find.byKey(const Key('longStream')));
        await tester.tap(find.byKey(const Key('longStream')));
        await tester.pump();
        expect(s.longStream, isTrue);
        await tester.pump(const Duration(milliseconds: 400));
        await shot(tester, 'gollongstream');
        final kept = await tester.runAsync(() => const FlutterSecureStorage().read(key: 'golive.long'));
        expect(kept, 'on');
      });

      testWidgets('keys from my PC, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        var answer = 'send';
        var calls = 0;
        Future<Map<String, dynamic>> ask() async {
          if (answer == 'declined') throw ApiError('declined', 'The streamer said no.');
          if (++calls < 3) return {'waiting': true};
          return {
            'places': [
              {'service': 'twitch', 'shape': 'vertical', 'server': '', 'key': 'live_vertical'},
              {'service': 'twitch', 'shape': 'horizontal', 'server': 'rtmp://live.twitch.tv/app', 'key': 'live_pc_key'},
              {'service': 'youtube', 'name': 'YouTube', 'server': '', 'key': 'yt-pc-key'},
              {'service': 'facebook', 'name': 'Facebook', 'server': '', 'key': 'fb'},
              {'service': 'kick', 'name': 'Kick', 'server': '', 'key': ''},
            ],
          };
        }

        await show(
          tester,
          Scaffold(
            body: SafeArea(
              child: ListView(
                padding: w < 340
                    ? const EdgeInsets.fromLTRB(10, 10, 10, 16)
                    : const EdgeInsets.fromLTRB(16, 14, 16, 20),
                children: [GoLiveSetup(setup: s!, onNext: () {}, askPc: ask)],
              ),
            ),
          ),
        );
        expect(find.text('Get Keys From My PC'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golfrompc');

        await tester.tap(find.byKey(const Key('keysFromPc')));
        await tester.pump();
        expect(find.text('Answer on Your PC'), findsOneWidget);
        await tester.pump(const Duration(seconds: 2));
        await tester.pump(const Duration(seconds: 2));
        await tester.pump();
        expect(calls, 3);
        expect(s.keys['twitch'], 'live_pc_key');
        expect(s.keys['youtube'], 'yt-pc-key');
        expect(s.keys.containsKey('kick'), isFalse);
        expect(s.servers.containsKey('twitch'), isFalse, reason: 'the default server is not kept as own');
        expect(find.text('2 Keys Saved'), findsOneWidget);
        await tester.pump(const Duration(seconds: 1));
        await shot(tester, 'golfrompc-done');

        answer = 'declined';
        await tester.pumpAndSettle(const Duration(seconds: 5));
        await tester.tap(find.byKey(const Key('keysFromPc')));
        await tester.pump();
        await tester.pump();
        expect(find.text('Not Sent'), findsOneWidget);
        await tester.pumpAndSettle(const Duration(seconds: 5));
      });

      testWidgets('no PC, no button, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        await show(
          tester,
          Scaffold(
            body: ListView(
              children: [GoLiveSetup(setup: s!, onNext: () {})],
            ),
          ),
        );
        expect(find.byKey(const Key('keysFromPc')), findsNothing);
        // a pasted Twitch key has no sign-in: the row says how to get Stream Details
        expect(find.byKey(const Key('signInHint-twitch')), findsOneWidget);
        s.keepSignIn('twitch', 'refresh-token');
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('signInHint-twitch')), findsNothing);
      });

      testWidgets('Ready Check, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        final live = PhoneLive();
        await show(tester, ReadyCheck(setup: s!, live: live, check: false, model: pcModel()));
        tester
            .state<ReadyCheckState>(find.byType(ReadyCheck))
            .show(upload: 12.4, status: const PhoneStatus(battery: 64, heatC: 33));
        await tester.pump();
        expect(find.text('12.4 Mbps'), findsOneWidget);
        expect(find.text('Twitch Key'), findsOneWidget);
        expect(find.text('64% · Not Charging'), findsOneWidget);
        expect(find.text('Go Live on Twitch'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golcheck');
        live.dispose();
      });

      for (final (what, source, weak, holding) in [
        ('gollive', 'camera', false, false),
        ('golweak', 'camera', true, false),
        ('golhold', 'camera', false, true),
        ('golbothlive', 'both', false, false),
        ('golscreen', 'screen', false, false),
      ]) {
        testWidgets('$what, $name', (tester) async {
          await size(tester);
          final s = await tester.runAsync(() => setup(source: source));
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
          final live = PhoneLive()
            ..live = true
            ..source = source
            ..muted = weak;
          live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
          live.onEvent({'type': 'stats', 'seconds': 768, 'kbps': weak ? 1800 : 4400, 'health': weak ? 'weak' : 'good'});
          if (weak) {
            live.onEvent({
              'type': 'stepdown',
              'kbps': 1500,
              'up': false,
              'label': '480p 1.5 Mbps',
              'why': 'upload 900 ms behind',
            });
          }
          await show(
            tester,
            LiveScreen(
              live: live,
              setup: s!,
              model: model,
              stand: source == 'screen'
                  ? null
                  : source == 'both'
                  ? LayoutBuilder(
                      builder: (context, box) {
                        final c = bubbleCorners(box.biggest, sideways: false, chat: true).first;
                        final side = 0.30 * box.maxWidth;
                        return Stack(
                          fit: StackFit.expand,
                          children: [
                            Container(color: const Color(0xFF203A5A)),
                            Positioned(
                              left: c.dx * box.maxWidth - side / 2,
                              top: c.dy * box.maxHeight - side / 2,
                              width: side,
                              height: side,
                              child: Container(
                                decoration: BoxDecoration(
                                  shape: BoxShape.circle,
                                  border: Border.all(color: Colors.white, width: 3),
                                  boxShadow: const [BoxShadow(color: Color(0x59000000), blurRadius: 8)],
                                ),
                                child: ClipOval(
                                  child: FittedBox(
                                    fit: BoxFit.cover,
                                    child: SizedBox(width: 300, height: 420, child: person()),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        );
                      },
                    )
                  : person(),
            ),
          );
          await tester.pump();
          if (holding) {
            final g = await tester.startGesture(tester.getCenter(find.byKey(const Key('holdToEnd'))));
            await tester.pump();
            await tester.pump(const Duration(milliseconds: 900));
            expect(find.textContaining('Keep Holding'), findsOneWidget);
            await shot(tester, what);
            await g.up();
            await tester.pumpAndSettle();
            expect(live.live, isTrue, reason: 'let go early: still live');
          } else {
            expect(find.text('Chat'), findsOneWidget);
            // upright (user 2026-12-15 "make nothing overlap"): the picture first, Chat is its own view
            if (find.byKey(const Key('livePicture')).evaluate().isNotEmpty) {
              expect(find.textContaining('night_owl'), findsNothing);
              await shot(tester, '$what-picture');
              await tester.tap(find.byKey(const Key('liveChat')));
              await tester.pump(const Duration(milliseconds: 300));
            }
            expect(find.textContaining('night_owl'), findsOneWidget);
            if (source == 'both') expect(find.text('Bubble'), findsOneWidget);
            if (source == 'screen') expect(find.text('Flip'), findsNothing);
            expect(tester.takeException(), isNull);
            await shot(tester, what);
            if (what == 'gollive') {
              // a new event: a card in the chat and a pop-up for 4 s (user 2026-12-11)
              pc.event('alert.raid', {'platform': 'twitch', 'id': 'r1', 'user': 'big_raider', 'amount': 42});
              for (var i = 0; i < 40 && find.byKey(const Key('eventPopup')).evaluate().isEmpty; i++) {
                await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
                await tester.pump(const Duration(milliseconds: 20));
              }
              await tester.pump(const Duration(milliseconds: 300));
              expect(find.byKey(const Key('eventPopup')), findsOneWidget);
              expect(find.text('big_raider raided with 42'), findsNWidgets(2), reason: 'pop-up and chat card');
              expect(find.byKey(const Key('liveChatList')), findsOneWidget);
              expect(tester.takeException(), isNull);
              await shot(tester, 'golpopup');
            }
          }
          live.dispose();
          model.dispose();
        });
      }

      testWidgets('Stream Ended, $name', (tester) async {
        await size(tester);
        await show(
          tester,
          StreamEnded(
            summary: const {
              'seconds': 5051,
              'dropped': 450,
              'averageKbps': 4400,
              'hottest': 38.2,
              'deadZones': [
                {'at': 2100, 'seconds': 40},
                {'at': 3420, 'seconds': 12},
              ],
              'keptCopies': 2,
            },
            places: {'Twitch': PlaceNow('Twitch', state: 'stopped', words: 'Stopped')},
            fps: 60,
            mostViewers: 52,
            chatLines: 318,
            model: pcModel(),
          ),
        );
        await tester.pump();
        expect(find.text('Ended Cleanly'), findsOneWidget);
        expect(find.text('1:24:11'), findsOneWidget);
        expect(find.text('0.1%'), findsOneWidget);
        expect(find.text('38°C'), findsOneWidget);
        expect(find.byKey(const Key('endedDeadZones')), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golend');
      });

      testWidgets('live buttons answer each tap, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        final live = PhoneLive()..live = true;
        await show(tester, LiveScreen(live: live, setup: s!, stand: person()));
        await tester.pump();
        // Read Chat Aloud can be switched on mid-stream: its chip is always there
        expect(find.byKey(const Key('readAloudChip')), findsOneWidget);
        await tester.tap(find.byKey(const Key('liveMic')));
        await tester.pump();
        expect(live.muted, isTrue);
        expect(find.text('Mic Off'), findsOneWidget);
        expect(find.byIcon(Icons.mic_off_rounded), findsOneWidget);
        await tester.tap(find.byKey(const Key('liveFlip')));
        await tester.pump();
        expect(live.front, isFalse);
        expect(find.text('Back Camera'), findsOneWidget);
        expect(find.text('Mic Off'), findsNothing);
        await tester.pump(const Duration(milliseconds: 1300));
        expect(live.note, isNull);
        // the mic's level ring follows level events, and stays empty while muted
        live.onEvent({'type': 'level', 'level': 0.5});
        expect(live.micLevel.value, 0);
        await tester.tap(find.byKey(const Key('liveMic')));
        await tester.pump();
        live.onEvent({'type': 'level', 'level': 0.15});
        await tester.pump(const Duration(milliseconds: 200));
        expect(live.micLevel.value, 0.15);
        expect(find.byKey(const Key('liveMicLevel')), findsOneWidget);
        await shot(tester, 'gollevel');
        await tester.pump(const Duration(milliseconds: 1300));
        // pressed: the button shrinks while the finger is down
        final g = await tester.startGesture(tester.getCenter(find.byKey(const Key('liveMic'))));
        await tester.pump(const Duration(milliseconds: 100));
        final scale = tester.widget<AnimatedScale>(
          find.descendant(of: find.byKey(const Key('liveMic')), matching: find.byType(AnimatedScale)),
        );
        expect(scale.scale, lessThan(1));
        await g.up();
        await tester.pump(const Duration(milliseconds: 1300));
        expect(tester.takeException(), isNull);
        live.dispose();
      });

      testWidgets('left the app: Privacy Break, then a countdown with Stay Paused, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        final live = PhoneLive()
          ..live = true
          ..paused = true
          ..awayPaused = true;
        await show(tester, LiveScreen(live: live, setup: s!, stand: person()));
        await tester.pump();
        expect(find.text('Viewers See Your Privacy Break Card'), findsOneWidget);
        await shot(tester, 'golaway');
        live
          ..backIn = 3
          ..notifyListeners();
        await tester.pump();
        expect(find.text('Camera Back In 3'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'golbackin');
        await tester.tap(find.byKey(const Key('stayPaused')));
        await tester.pump();
        expect((live.paused, live.awayPaused, live.backIn), (true, false, 0));
        expect(find.byKey(const Key('pausedNote')), findsOneWidget);
        await tester.pump(const Duration(milliseconds: 1300));
        live.dispose();
      });

      testWidgets('the whole-screen warning fits and Don\'t Show Again keeps it away, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        bool? answer;
        await show(
          tester,
          Builder(
            builder: (context) => Scaffold(
              body: Center(
                child: TextButton(
                  onPressed: () async => answer = await showScreenWarning(context, s!),
                  child: const Text('open'),
                ),
              ),
            ),
          ),
        );
        await tester.tap(find.text('open'));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        await shot(tester, 'golscreenwarn');
        await tester.tap(find.byKey(const Key('screenWarningNever')));
        await tester.pump();
        await tester.ensureVisible(find.byKey(const Key('screenWarningGo')));
        await tester.tap(find.byKey(const Key('screenWarningGo')));
        await tester.pumpAndSettle();
        expect((answer, s!.screenWarned), (true, true));
        final kept = await tester.runAsync(() => const FlutterSecureStorage().read(key: 'golive.screen.warned'));
        expect(kept, 'yes');
      });

      testWidgets('Privacy Lock: one tap locks, only a hold unlocks, $name', (tester) async {
        await size(tester);
        final s = await tester.runAsync(setup);
        final live = PhoneLive()..live = true;
        await show(tester, LiveScreen(live: live, setup: s!, stand: person()));
        await tester.pump();
        await shot(tester, 'gollockbutton');
        await tester.tap(find.byKey(const Key('liveLock')));
        await tester.pump();
        expect((live.locked, live.paused), (true, true));
        expect(find.text('Privacy Lock On'), findsWidgets);
        expect(find.text('Viewers Can\'t See Or Hear You'), findsOneWidget);
        // while locked: no Stand By/Resume (nothing but the hold brings the picture back) and no second Lock
        expect(find.byKey(const Key('liveCamera')), findsNothing);
        expect(find.byKey(const Key('liveLock')), findsNothing);
        expect(tester.takeException(), isNull);
        await tester.pump(const Duration(milliseconds: 1300));
        await shot(tester, 'gollocked');
        // a quick tap on the bar does nothing
        await tester.tap(find.byKey(const Key('holdToUnlock')));
        await tester.pump(const Duration(milliseconds: 300));
        await tester.pump(const Duration(milliseconds: 1100));
        expect(live.locked, isTrue);
        final g = await tester.startGesture(tester.getCenter(find.byKey(const Key('holdToUnlock'))));
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 500));
        await tester.pump(const Duration(milliseconds: 600));
        await g.up();
        await tester.pump();
        expect((live.locked, live.paused), (false, false));
        expect(find.byKey(const Key('lockBanner')), findsNothing);
        await tester.pump(const Duration(milliseconds: 1300));
        expect(tester.takeException(), isNull);
        live.dispose();
      });

      if (w > 400) {
        testWidgets('sideways live, $name', (tester) async {
          await size(tester, sideways: true);
          final s = await tester.runAsync(setup);
          final live = PhoneLive()..live = true;
          live.onEvent({'type': 'stats', 'seconds': 768, 'kbps': 4400, 'health': 'good'});
          await show(tester, LiveScreen(live: live, setup: s!, stand: person()));
          await tester.pump();
          expect(tester.takeException(), isNull);
          await shot(tester, 'golland', as: '${dark ? 'dark' : 'light'}-915');
          live.dispose();
        });
      }
    }
  }

  testWidgets('Screen: the whole-screen warning comes first, Not Yet starts nothing', (tester) async {
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({
        'golive.key.kick': 'sk_9',
        'golive.on.kick': 'on',
        'golive.source': 'screen',
      });
      final s = GoSetup();
      await s.load();
      return s;
    });
    final calls = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), (
      call,
    ) async {
      calls.add(call.method);
      return call.method == 'allow' ? {'camera': true, 'mic': true} : null;
    });
    final live = PhoneLive();
    await show2(tester, ReadyCheck(setup: s!, live: live, check: false));
    await tester.tap(find.byKey(const Key('goLive')));
    await tester.pumpAndSettle();
    expect(find.text('Viewers See Your Whole Screen'), findsOneWidget);
    await tester.tap(find.byKey(const Key('screenWarningNo')));
    await tester.pumpAndSettle();
    expect(calls, ['allow']);
    expect((live.live, s.screenWarned), (false, false));
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), null);
    live.dispose();
  });

  testWidgets('iPhone: a Screen stream still running when the app reopens gets its live page back', (tester) async {
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({
        'golive.key.twitch': 'live_1',
        'golive.on.twitch': 'on',
        'golive.source': 'screen',
      });
      final s = GoSetup();
      await s.load();
      return s;
    });
    final calls = <String>[];
    var running = true;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), (
      call,
    ) async {
      calls.add(call.method);
      if (call.method != 'status') return null;
      return {
        'battery': 80,
        if (running)
          'screenLive': {
            'seconds': 960,
            'fps': 30,
            'kbps': 3400,
            'places': [
              {'name': 'Twitch', 'state': 'live', 'dropped': 2},
            ],
          },
      };
    });
    final nav = GlobalKey<NavigatorState>();
    final live = PhoneLive();
    await tester.pumpWidget(
      MaterialApp(
        navigatorKey: nav,
        theme: Canopy.theme(),
        home: const Scaffold(body: Text('home')),
      ),
    );
    final opened = await resumeScreenLive(nav.currentState, live: live, setup: s);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(opened, isTrue);
    expect((live.live, live.source, live.seconds, live.kbps), (true, 'screen', 960, 3400));
    expect(live.places['Twitch']?.state, 'live');
    expect(live.places['Twitch']?.dropped, 2);
    expect(find.byType(LiveScreen), findsOneWidget);
    // a second look (the app comes to the front again) doesn't open another page
    expect(await resumeScreenLive(nav.currentState, live: live, setup: s), isFalse);
    // nothing running: nothing opens
    running = false;
    final idle = PhoneLive();
    expect(await resumeScreenLive(nav.currentState, live: idle, setup: s), isFalse);
    expect(idle.live, isFalse);
    expect(calls.where((c) => c == 'status').length, 2);
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), null);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 5));
  });

  test('iPhone: Go Live while the old screen stream still runs picks it up instead of failing', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    final m = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), (call) async {
      if (call.method == 'allow') return {'camera': true, 'mic': true};
      if (call.method == 'start') {
        throw PlatformException(
          code: 'live',
          message: 'Your screen is still streaming. End that stream first.',
          details: {'seconds': 300, 'kbps': 2900},
        );
      }
      return null;
    });
    FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
    final s = GoSetup();
    await s.load();
    final live = PhoneLive();
    await live.start(s, upright: false);
    expect((live.live, live.starting, live.source, live.seconds, live.kbps), (true, false, 'screen', 300, 2900));
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), null);
  });

  testWidgets('every Go Live page that was pushed has a Back at the top (iPad has no system Back)', (tester) async {
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
      final s = GoSetup();
      await s.load();
      return s;
    });
    final live = PhoneLive();
    final nav = GlobalKey<NavigatorState>();
    await tester.pumpWidget(
      MaterialApp(
        navigatorKey: nav,
        theme: Canopy.theme(),
        home: const Scaffold(body: Text('home')),
      ),
    );
    for (final page in <Widget>[ReadyCheck(setup: s!, live: live, check: false), const GoLivePage()]) {
      nav.currentState!.push(MaterialPageRoute<void>(builder: (_) => page));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('goBack')), findsOneWidget, reason: '${page.runtimeType}');
      expect(tester.getSize(find.byKey(const Key('goBack'))).width, greaterThanOrEqualTo(44));
      expect(tester.getTopLeft(find.byKey(const Key('goBack'))).dx, lessThan(30));
      await tester.tap(find.byKey(const Key('goBack')));
      await tester.pumpAndSettle();
      expect(find.text('home'), findsOneWidget, reason: '${page.runtimeType} goes back');
    }
    // the first page has nowhere to go back to: the logo stays
    await tester.pumpWidget(MaterialApp(theme: Canopy.theme(), home: const GoLivePage()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('goBack')), findsNothing);
    live.dispose();
  });

  testWidgets('Go Live asks for the camera, then starts with the picked places', (tester) async {
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
      final s = GoSetup();
      await s.load();
      return s;
    });
    final calls = <MethodCall>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), (
      call,
    ) async {
      calls.add(call);
      return switch (call.method) {
        'allow' => {'camera': true, 'mic': true},
        'start' => {'textureId': 7},
        _ => null,
      };
    });
    final live = PhoneLive();
    await show2(tester, ReadyCheck(setup: s!, live: live, check: false));
    await tester.tap(find.byKey(const Key('goLive')));
    await tester.pumpAndSettle();
    expect(calls.map((c) => c.method), ['allow', 'start']);
    final start = calls[1].arguments as Map;
    expect(start['places'], [
      {'name': 'Kick', 'server': goPlace('kick').server, 'key': 'sk_9'},
    ]);
    expect(start['fps'], 30); // new setups start at 720p 30 fps
    expect(start['longStream'], isFalse); // Long Stream is a pick, off at first
    expect(live.live, isTrue);
    expect(find.byType(LiveScreen), findsOneWidget);
    // the phone ends it (e.g. Android stopped it): Stream Ended shows
    live.onEvent({'type': 'ended', 'why': 'Android stopped the screen share.'});
    await tester.pumpAndSettle();
    expect(find.text('Stream Ended'), findsOneWidget);
    expect(find.text('Android stopped the screen share.'), findsOneWidget);
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), null);
  });

  testWidgets('iPhone: Screen goes through the sheet, no Both; a closed sheet goes back to the Ready Check', (
    tester,
  ) async {
    GoSetup.testAndroid = false;
    final s = await tester.runAsync(() async {
      FlutterSecureStorage.setMockInitialValues({
        'golive.key.twitch': 'live_1',
        'golive.on.twitch': 'on',
        'golive.source': 'screen',
      });
      final s = GoSetup();
      await s.load();
      return s;
    });
    expect(GoSetup.supported, isTrue);
    expect(GoSetup.bothAllowed, isFalse);
    final calls = <String>[];
    final m = tester.binding.defaultBinaryMessenger;
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), (call) async {
      calls.add(call.method);
      return switch (call.method) {
        'allow' => {'camera': true, 'mic': true},
        'start' => {'textureId': -1},
        _ => null,
      };
    });
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/direct'), (call) async {
      calls.add('direct.${call.method}');
      return true;
    });
    final live = PhoneLive();
    await show2(tester, ReadyCheck(setup: s!, live: live, check: false));
    expect(find.text('Turn On in the Sheet'), findsOneWidget);
    expect(find.text('Pop-ups'), findsNothing);
    await tester.tap(find.byKey(const Key('goLive')));
    await tester.pumpAndSettle();
    // the whole-screen warning first
    await tester.tap(find.byKey(const Key('screenWarningGo')));
    await tester.pumpAndSettle();
    expect(calls, ['allow', 'start']);
    expect(find.text('Your Screen Is Live'), findsOneWidget);
    live.onEvent({'type': 'ended', 'why': "Screen sharing didn't start.", 'cancelled': true});
    await tester.pumpAndSettle();
    expect(find.text('Ready Check'), findsOneWidget);
    // the header now always has the menu (no PC linked too), so the list may need a scroll on a short screen
    await tester.scrollUntilVisible(
      find.text("Screen sharing didn't start."),
      100,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text("Screen sharing didn't start."), findsOneWidget);
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/phoneLive'), null);
    m.setMockMethodCallHandler(const MethodChannel('sprigcast/direct'), null);
  });
  group('Privacy Lock', () {
    late List<MethodCall> calls;
    late PhoneLive live;
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    const ch = MethodChannel('sprigcast/phoneLive');
    setUp(() {
      calls = [];
      messenger.setMockMethodCallHandler(ch, (call) async {
        calls.add(call);
        return call.method == 'lock' ? (call.arguments as Map)['on'] : null;
      });
      live = PhoneLive()
        ..live = true
        ..source = 'camera';
    });
    tearDown(() {
      messenger.setMockMethodCallHandler(ch, null);
      live.dispose();
    });
    String said() => calls.map((c) => '${c.method} ${c.arguments}').join(', ');

    test('leaving and coming back never unlocks', () async {
      PhoneLive.backInSeconds = Duration.zero;
      await live.lock();
      await live.appAway(true);
      await live.appAway(false);
      await live.pause(false); // a stray Resume
      expect((live.locked, live.paused), (true, true));
      expect(said(), 'lock {on: true}');
      PhoneLive.backInSeconds = const Duration(seconds: 3);
    });

    test('a muted mic stays muted after unlocking', () async {
      await live.setMuted(true);
      await live.lock();
      await live.unlock();
      expect((live.locked, live.paused, live.muted), (false, false, true));
      expect(said(), 'mute {on: true}, lock {on: true}, lock {on: false}');
    });

    test('a Stand By the streamer chose stays after unlocking', () async {
      await live.pause(true);
      await live.lock();
      await live.unlock();
      expect((live.locked, live.paused), (false, true));
    });

    test('the notification locks it from the phone side', () async {
      live.onEvent({'type': 'locked', 'on': true, 'from': 'notification'});
      expect((live.locked, live.paused), (true, true));
      live.onEvent({'type': 'locked', 'on': true, 'from': 'app'}); // the echo of a tap changes nothing
      expect(live.locked, isTrue);
      await live.unlock();
      expect((live.locked, live.paused), (false, false));
    });

    test('a phone build without its own lock is locked by pause and mute', () async {
      messenger.setMockMethodCallHandler(ch, (call) async {
        calls.add(call);
        if (call.method == 'lock') throw MissingPluginException();
        return null;
      });
      await live.lock();
      await live.setMuted(false); // Mic On while locked: held until the unlock
      await live.unlock();
      expect(said(), 'lock {on: true}, pause {on: true}, mute {on: true}, pause {on: false}, mute {on: false}');
    });

    test('a stream that ends drops the lock', () async {
      await live.lock();
      live.onEvent({'type': 'ended', 'why': 'test'});
      expect(live.locked, isFalse);
    });
  });
  // user 2026-12-15: each form factor gets its own live layout (tablet: Chat column; half open: picture above the fold)
  for (final (form, w, h, fold) in const [
    ('tablet-sideways', 1280.0, 800.0, null),
    ('tablet-upright', 800.0, 1280.0, null),
    ('tab-8-upright', 600.0, 960.0, null),
    ('tab-8-sideways', 960.0, 600.0, null),
    ('tab-ultra-sideways', 1478.0, 924.0, null),
    ('phone-upright', 412.0, 915.0, null),
    ('fold-open', 884.0, 1104.0, Rect.fromLTWH(440, 0, 4, 1104)),
    ('flip-tabletop', 412.0, 915.0, Rect.fromLTWH(0, 448, 412, 18)),
  ]) {
    for (final locked in [false, true]) {
      testWidgets('live screen fits the form: $form${locked ? ', locked' : ''}', (tester) async {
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
        Canopy.use(true);
        final s = await tester.runAsync(() async {
          FlutterSecureStorage.setMockInitialValues({
            'golive.mode': 'phone',
            'golive.key.twitch': 'live_123456789',
            'golive.on.twitch': 'on',
          });
          final s = GoSetup();
          await s.load();
          return s;
        });
        final pc = FakeSprigCast()
          ..answers['app.info'] = {
            'features': ['chat.parts'],
          }
          ..answers['chat.recent'] = {
            'lines': [
              for (final (i, (u, t)) in [
                ('pip_fan', 'lets goooo'),
                ('cozy_newbie', 'hi from the tablet!'),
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
        final live = PhoneLive()..live = true;
        live.onEvent({'type': 'place', 'name': 'Twitch', 'state': 'live', 'words': 'Live'});
        live.onEvent({'type': 'stats', 'seconds': 768, 'kbps': 4400, 'health': 'good'});
        if (locked) live.onEvent({'type': 'locked', 'on': true, 'from': 'app'});
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: LiveScreen(live: live, setup: s!, model: model, stand: person()),
            ),
          ),
        );
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 300));
        expect(tester.takeException(), isNull);
        // sideways with room: Chat in its own column; upright: Chat is its own view in the picture's place
        final beside = w > h && w >= 840; // Chat gets its own column only sideways with room
        expect(find.byKey(const Key('liveChatPanel')), beside ? findsOneWidget : findsNothing);
        if (form == 'phone-upright') {
          // user 2026-12-17 "It should overlay like normal": a phone keeps the whole picture with Chat over it
          expect(find.byKey(const Key('livePane')), findsNothing);
          expect(find.byKey(const Key('liveChatView')), findsNothing);
          expect(find.textContaining('night_owl'), findsOneWidget, reason: 'Chat shows over the picture');
          await tester.tap(find.byKey(const Key('liveChat')));
          await tester.pump(const Duration(milliseconds: 300));
          expect(find.textContaining('night_owl'), findsNothing, reason: 'the Chat button hides it');
          await tester.tap(find.byKey(const Key('liveChat')));
          await tester.pump(const Duration(milliseconds: 300));
          expect(find.textContaining('night_owl'), findsOneWidget);
          await tester.pump(const Duration(seconds: 3)); // the tap's note fades
        } else if (form != 'flip-tabletop') {
          // user 2026-12-15: nothing overlaps, and Hold to End is centred in its own pane
          final pane = tester.getRect(find.byKey(const Key('livePane')));
          final hold = tester.getRect(find.byKey(const Key('holdToEnd')));
          expect((hold.center.dx - pane.center.dx).abs(), lessThan(1), reason: 'Hold to End centred in its pane');
          final pic = tester.getRect(find.byKey(const Key('livePicture')));
          expect(pic.overlaps(hold), isFalse);
          for (final k in ['liveMic', 'lockBanner']) {
            final f = find.byKey(Key(k));
            if (f.evaluate().isNotEmpty) expect(tester.getRect(f).overlaps(pic), isFalse, reason: '$k on the picture');
          }
          // upright, the Chat button swaps the picture for Chat's own view, and back
          if (!beside) {
            await tester.tap(find.byKey(const Key('liveChat')));
            await tester.pump(const Duration(milliseconds: 300));
            expect(find.byKey(const Key('liveChatView')), findsOneWidget);
            expect(find.byKey(const Key('livePicture')), findsNothing);
            if (shots != null) {
              final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
              await tester.runAsync(() async {
                final image = await boundary.toImage(pixelRatio: 1.5);
                final png = await image.toByteData(format: ui.ImageByteFormat.png);
                await File('$shots/golform-$form-chat${locked ? '-locked' : ''}.png')
                    .writeAsBytes(png!.buffer.asUint8List());
              });
            }
            await tester.tap(find.byKey(const Key('liveChat')));
            await tester.pump(const Duration(milliseconds: 300));
            await tester.pump(const Duration(seconds: 3)); // the tap's note fades
          }
        }
        expect(find.byKey(const Key('holdToEnd')), findsOneWidget);
        if (locked) expect(find.byKey(const Key('holdToUnlock')), findsOneWidget);
        if (shots != null) {
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final image = await boundary.toImage(pixelRatio: 1.5);
            final png = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/golform-$form${locked ? '-locked' : ''}.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }
        await tester.pump(const Duration(milliseconds: 1500));
        model.client.close();
        live.dispose();
      });
    }
  }

  test('a warm phone says how many pictures a second it eased to', () {
    final live = PhoneLive()..live = true;
    live.onEvent({'type': 'lighter', 'on': true, 'why': 'hot', 'fps': 24});
    expect((live.lighter, live.lighterFps), ('hot', 24));
    live.onEvent({'type': 'lighter', 'on': true, 'why': 'saver', 'fps': 30});
    expect((live.lighter, live.lighterFps), ('saver', 0));
    live.onEvent({'type': 'lighter', 'on': false, 'why': ''});
    expect((live.lighter, live.lighterFps), ('', 0));
    live.dispose();
  });
}

Future<void> show2(WidgetTester tester, Widget page) =>
    tester.pumpWidget(MaterialApp(theme: Canopy.theme(), builder: fitTextToScreen, home: page));
