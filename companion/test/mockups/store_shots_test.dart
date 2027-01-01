// The Google Play pictures, phone, foldable and both tablet sizes, in English, Spanish and French. Not a check:
//   SHOTS=/some/folder flutter test test/mockups/store_shots_test.dart
// writes <folder>/<device>/<language>/<device>-<what>.png at the sizes Play takes. Tidy sample data, Dark look.
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/stream_tab.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/golive/cards_page.dart';
import 'package:sprigcast_companion/golive/net_check.dart';
import 'package:sprigcast_companion/ui/home_tab.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/places_page.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/kit.dart';
import 'package:sprigcast_companion/ui/panes.dart';
import 'package:sprigcast_companion/whats_new.dart';

import '../fake_sprigcast.dart';
import '../fit_test.dart' show loadFonts;
import '../new_look_test.dart' show closeHome, gardenPc, openHome, phoneSetup, settle;

FakeSprigCast storePc({required bool live, required String picture}) {
  final pc = gardenPc(live: live);
  (pc.answers['app.info'] as Map)['features'] = [
    'bloom.new',
    'phone.cameras',
    'details.edit',
    'stream.marker',
    'viewers.counts',
    'chatbot.phone',
    'phone.addLeaf',
  ];
  if (live) {
    pc.answers['stream.status'] = {
      'on': true,
      'seconds': 5051,
      'frames': 3000,
      'skipped': 0,
      'places': [
        {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
        {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
        {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
      ],
    };
  }
  pc.answers['viewers.counts'] = {
    'platforms': {
      'twitch': {'live': true, 'viewers': 31},
      'youtube': {'live': true, 'viewers': 12},
      'kick': {'live': true, 'viewers': 4},
    },
  };
  pc.answers['screenshot.take'] = {
    'shots': [
      {'shape': 'horizontal', 'png': base64Encode(File(picture).readAsBytesSync())},
    ],
  };
  pc.answers['blooms.list'] = {
    'blooms': [
      for (final (i, n) in [
        'Starting Soon',
        'Game Night',
        'Just Chatting',
        'Be Right Back',
        'Cozy Corner',
        'Q And A',
        'Victory Lap',
        'Ending Soon',
      ].indexed)
        {
          'id': 'b$i',
          'name': n,
          'shapes': {'horizontal': 'b$i', 'vertical': 'b${i}v'},
          'onAir': i == 1 ? ['horizontal', 'vertical'] : [],
        },
    ],
  };
  pc.answers['chat.recent'] = {
    'lines': [
      for (final (i, (p, u, t, c)) in const [
        ('twitch', 'MossyMoth', 'that boss fight was wild', '#B48CFF'),
        ('youtube', 'Fern Leaf', 'hi from YouTube!', '#5FDD97'),
        ('kick', 'acornpal', 'gg everyone', '#53FC18'),
        ('twitch', 'pip_fan', 'the new overlay looks so clean', '#73BDEA'),
        ('youtube', 'SlowAndSteady', 'first time here, love the sloth', '#E6C55A'),
        ('twitch', 'night_owl', 'can you show the map again?', '#F0477F'),
        ('kick', 'canopy_cat', 'lets gooo', '#C2369B'),
        ('twitch', 'MossyMoth', 'hydrate check, everyone', '#B48CFF'),
        ('youtube', 'Pebble', 'what game is next?', '#73BDEA'),
        ('twitch', 'leafy_lou', 'that clip is going in the highlights', '#5FDD97'),
        ('kick', 'tree_frog', 'hello from Kick', '#E6C55A'),
        ('twitch', 'pip_fan', 'gg, that was close', '#73BDEA'),
        ('youtube', 'Fern Leaf', 'this song is my favorite', '#5FDD97'),
        ('twitch', 'night_owl', 'one more round!', '#F0477F'),
        ('kick', 'acornpal', 'raid incoming later?', '#53FC18'),
        ('twitch', 'MossyMoth', 'love the new look', '#B48CFF'),
        ('youtube', 'SlowAndSteady', 'staying for the whole stream', '#E6C55A'),
        ('twitch', 'canopy_cat', 'that music is a vibe', '#C2369B'),
        ('kick', 'tree_frog', 'clip it!', '#E6C55A'),
        ('youtube', 'Pebble', 'first time catching it live', '#73BDEA'),
        ('twitch', 'pip_fan', 'hi everyone', '#73BDEA'),
        ('kick', 'canopy_cat', 'big plays only', '#C2369B'),
        ('twitch', 'night_owl', 'chat is fast tonight', '#F0477F'),
      ].indexed)
        {'platform': p, 'id': '$i', 'user': u, 'userId': 'u$i', 'text': t, 'color': c},
    ],
    'reading': {'twitch': 'live', 'youtube': 'live', 'kick': 'live'},
  };
  return pc;
}

void main() {
  final shots = Platform.environment['SHOTS'];
  final only = Platform.environment['ONLY']?.split(',');

  // Play: a phone up to 2:1; tablets 16:9 or 9:16; a foldable open at 1:1 and 4:3, its cover upright at 10:16
  const devices = [
    ('phone', Size(400, 800), 3.0, false),
    ('tab10-sideways', Size(1280, 720), 2.0, false),
    ('tab10-upright', Size(720, 1280), 2.0, false),
    ('tab7-sideways', Size(1088, 612), 2.0, false),
    ('tab7-upright', Size(612, 1088), 2.0, false),
    ('fold-square', Size(840, 840), 2.0, true),
    ('fold-wide', Size(1120, 840), 2.0, true),
    ('fold-tall', Size(840, 1120), 2.0, true),
    ('fold-cover', Size(480, 768), 2.0, false),
  ];
  const pages = [
    // (name, tab, live, on this phone alone)
    ('home', 0, true, false),
    ('chat', 1, true, false),
    ('deck', 4, true, false),
    ('golive', 0, false, true),
    ('onair', 0, true, false),
    ('cards', 6, false, true),
    ('places', 6, false, true),
    ('stream', 2, false, true),
    ('share-screen-live', 2, true, false),
  ];

  setUpAll(() async {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      ..setMockMethodCallHandler(
        const MethodChannel('sprigcast/phoneLive'),
        (call) async => call.method == 'status' ? {'battery': 86, 'charging': true, 'heat': 34.0} : null,
      )
      ..setMockMethodCallHandler(const MethodChannel('FlutterWebRTC.Method'), (_) async => null);
    await loadFonts();
  });

  for (final (device, size, ratio, folds) in devices) {
    for (final lang in shots == null ? ['en'] : ['en', 'es', 'fr']) {
      for (final (page, tab, live, alone) in pages) {
        if (only != null && !only.contains(device)) continue;
        testWidgets('store picture $device $lang $page', (tester) async {
          FlutterSecureStorage.setMockInitialValues({
            'whatsNewSeen': whatsNew.first.id,
            'firstRunSeen': 'yes',
            'firstRunSeenPhone': 'yes',
            'buttonsMoved': 'yes',
            'camera.url': 'https://192.168.1.20:4456/phone/cam111',
            'camera.key': 'k',
            'screen.url': 'https://192.168.1.20:4456/phone/scr222',
            'screen.key': 'k',
          });
          appLang.value = lang;
          addTearDown(() => appLang.value = 'en');
          await phoneSetup(phone: alone);
          netCheck.show(network: 'wifi', mbps: 14);
          addTearDown(() => goSetup.mode = 'pc');
          final model = await openHome(
            tester,
            storePc(live: live, picture: 'test/data/store_preview.png'),
            size: size,
            tab: tab,
            folds: folds,
          );
          tester.view.padding = tester.view.viewPadding = FakeViewPadding.zero;
          await settle(tester);
          final side = find.byType(Pane);
          final from = side.evaluate().isEmpty
              ? find.byType(Home)
              : find.descendant(of: side.first, matching: find.byType(Scaffold)).first;
          final c = tester.element(from);
          switch (page) {
            case 'golive':
              openPage<void>(
                c,
                Scaffold(
                  body: StreamTab(
                    model: model,
                    guided: false,
                    status: const PhoneStatus(battery: 86, charging: true, heatC: 34),
                  ),
                ),
              );
            case 'onair':
              showOnAir(c, model);
            case 'cards':
              openPage<void>(c, const CardsPage());
            case 'places':
              openPage<void>(c, PlacesPage(model: model));
            case 'share-screen-live':
              // Share To My PC, from the Stream tab's options (Petal's layout 1)
              await tester.tap(find.byKey(const Key('optShare')));
              await settle(tester);
              await tester.tap(find.byKey(const Key('share-screen')));
              await settle(tester);
              final s = model.cameraSlot(screen: true).sender!
                ..state = Sending.live
                ..note = t('Live in SprigCast')
                ..liveSince = DateTime.now().subtract(const Duration(minutes: 12, seconds: 48));
              // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
              s.notifyListeners();
          }
          await settle(tester);
          if (page == 'cards') {
            await tester.tap(find.byKey(const Key('card-privacy')));
            await settle(tester);
            for (var i = 0; i < 40; i++) {
              await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 5)));
              await tester.pump();
            }
          }
          expect(tester.takeException(), isNull);
          if (shots != null) {
            await tester.runAsync(() async {
              for (final e in [...find.byType(Image).evaluate()]) {
                await precacheImage((e.widget as Image).image, e);
              }
            });
            await tester.pump(const Duration(milliseconds: 50));
            final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('fit-shot')));
            await tester.runAsync(() async {
              final image = await boundary.toImage(pixelRatio: ratio);
              final png = await image.toByteData(format: ui.ImageByteFormat.png);
              final file = File('$shots/$device/$lang/$device-$page.png')..parent.createSync(recursive: true);
              await file.writeAsBytes(png!.buffer.asUint8List());
            });
          }
          await closeHome(tester, model);
        });
      }
    }
  }
}
