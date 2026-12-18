// Every tab fits on every phone we support, from the smallest to the biggest: no "overflowed" stripes, nothing cut.
// iPhone: iOS 15 and up (user 2026-12-09), so the 4-inch iPhone SE (320 x 568 points) is the smallest screen.
// Uses the app's real Nunito font, so text takes its true width.
//
// To also save a picture of each tab:  SHOTS=/some/folder flutter test test/fit_test.dart
import 'dart:io';
import 'dart:ui' as ui;
import 'dart:ui' show DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';

/// Screen size in points, the notch / home bar room iOS keeps clear, and the platform it runs on.
typedef Phone = ({String name, Size size, EdgeInsets safe, TargetPlatform platform});

const iPhones = <Phone>[
  (name: 'iphone-se-1st', size: Size(320, 568), safe: EdgeInsets.only(top: 20), platform: TargetPlatform.iOS),
  (name: 'iphone-se-3rd', size: Size(375, 667), safe: EdgeInsets.only(top: 20), platform: TargetPlatform.iOS),
  (
    name: 'iphone-13-mini',
    size: Size(375, 812),
    safe: EdgeInsets.only(top: 50, bottom: 34),
    platform: TargetPlatform.iOS,
  ),
  (name: 'iphone-14', size: Size(390, 844), safe: EdgeInsets.only(top: 47, bottom: 34), platform: TargetPlatform.iOS),
  (
    name: 'iphone-17-pro',
    size: Size(402, 874),
    safe: EdgeInsets.only(top: 62, bottom: 34),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'iphone-17-pro-max',
    size: Size(440, 956),
    safe: EdgeInsets.only(top: 62, bottom: 34),
    platform: TargetPlatform.iOS,
  ),
];

// Android: 7.0 and up, from small 320 dp phones to foldables (Z Flip cover screen, Fold open) and a Duo-wide
// screen, where Chat moves beside the picked tab.
const androids = <Phone>[
  (name: 'android-small', size: Size(320, 568), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'android-360', size: Size(360, 800), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'galaxy-s25-ultra', size: Size(412, 892), safe: EdgeInsets.only(top: 32), platform: TargetPlatform.android),
  (name: 'z-flip-cover', size: Size(360, 400), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'z-fold-open', size: Size(768, 840), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'duo-wide', size: Size(1114, 720), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
];

// Sideways: phones turned on their side (games, videos). Short and wide: the slim bar and, past 600 wide, two panes.
const sideways = <Phone>[
  (name: 'iphone-se-1st-sideways', size: Size(568, 320), safe: EdgeInsets.zero, platform: TargetPlatform.iOS),
  (
    name: 'iphone-14-sideways',
    size: Size(844, 390),
    safe: EdgeInsets.only(left: 47, right: 47, bottom: 21),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'iphone-17-pro-max-sideways',
    size: Size(956, 440),
    safe: EdgeInsets.only(left: 62, right: 62, bottom: 21),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'android-small-sideways',
    size: Size(568, 320),
    safe: EdgeInsets.only(top: 24),
    platform: TargetPlatform.android,
  ),
  (
    name: 'galaxy-s25-ultra-sideways',
    size: Size(892, 412),
    safe: EdgeInsets.only(left: 32, top: 24),
    platform: TargetPlatform.android,
  ),
];

// Tablets and split-screen windows (user 2026-12-15: "tablet looks like it was built for that"): tabs down the side,
// Chat beside the tab; a narrow split window is a phone. Plus a flip phone half open on a table (fold across).
const tablets = <Phone>[
  (name: 'tablet-upright', size: Size(800, 1280), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'tablet-sideways', size: Size(1280, 800), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'ipad-mini', size: Size(744, 1133), safe: EdgeInsets.only(top: 24, bottom: 20), platform: TargetPlatform.iOS),
  (
    name: 'ipad-13-sideways',
    size: Size(1366, 1024),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (name: 'split-window', size: Size(507, 900), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  // user 2026-12-15 "make sure this is updated for android tablets as well": small 8" (Tab A, Lenovo M8), big 14.6"
  // (Tab S Ultra), and a floating / desktop window, both ways where they turn
  (name: 'tab-8-upright', size: Size(600, 960), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'tab-8-sideways', size: Size(960, 600), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'tab-ultra-upright', size: Size(924, 1478), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'tab-ultra-sideways', size: Size(1478, 924), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (name: 'tab-split-half', size: Size(640, 800), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  // iPad Pro 12.9 with Display Zoom "Larger Text" (the user's iPad): Flutter sees 768x1024 points
  (
    name: 'ipad-zoomed-upright',
    size: Size(768, 1024),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-zoomed-sideways',
    size: Size(1024, 768),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (name: 'desktop-window', size: Size(1024, 700), safe: EdgeInsets.zero, platform: TargetPlatform.android),
  (name: 'flip-tabletop', size: Size(412, 915), safe: EdgeInsets.only(top: 24), platform: TargetPlatform.android),
  (
    name: 'ipad-13-upright',
    size: Size(1024, 1366),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (name: 'ipad-air', size: Size(820, 1180), safe: EdgeInsets.only(top: 24, bottom: 20), platform: TargetPlatform.iOS),
  (
    name: 'ipad-air-sideways',
    size: Size(1180, 820),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-mini-sideways',
    size: Size(1133, 744),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-13-split-half',
    size: Size(678, 1024),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-13-split-third',
    size: Size(375, 1024),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-13-split-two-thirds',
    size: Size(981, 1024),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-13-upright-split-big',
    size: Size(639, 1366),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-13-upright-split-small',
    size: Size(384, 1366),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-slide-over',
    size: Size(320, 980),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-stage-small',
    size: Size(700, 520),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
  (
    name: 'ipad-stage-wide',
    size: Size(960, 600),
    safe: EdgeInsets.only(top: 24, bottom: 20),
    platform: TargetPlatform.iOS,
  ),
];

/// The half-open fold of 'flip-tabletop', across the middle.
const tabletopFold = Rect.fromLTWH(0, 448, 412, 18);

// Share holds Camera and Screen (user 2026-12-12 overhaul): its tab, then the pick at its top
const tabs = ['Home', 'Chat', 'Camera', 'Screen'];
const tabIcons = [Icons.home_rounded, Icons.chat_bubble_rounded, Icons.cast_rounded, Icons.cast_rounded];
const sharePicks = {'Camera': Icons.videocam_rounded, 'Screen': Icons.stay_current_portrait_rounded};

Future<void> loadFonts() async {
  final nunito = FontLoader('Nunito');
  for (final w in ['Regular', 'SemiBold', 'Bold', 'ExtraBold']) {
    nunito.addFont(File('assets/fonts/Nunito-$w.ttf').readAsBytes().then((b) => ByteData.sublistView(b)));
  }
  await nunito.load();
  await (FontLoader(
    'PressStart2P',
  )..addFont(File('assets/fonts/PressStart2P-Regular.ttf').readAsBytes().then((b) => ByteData.sublistView(b)))).load();
  final root = Platform.environment['FLUTTER_ROOT'];
  final icons = File('$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf');
  if (root != null && icons.existsSync()) {
    await (FontLoader('MaterialIcons')..addFont(icons.readAsBytes().then((b) => ByteData.sublistView(b)))).load();
  }
}

FakeSprigCast busyPc() => FakeSprigCast()
  ..answers['app.info'] = {
    'features': ['phone.cameras'],
  }
  ..answers['stream.status'] = {
    'on': true,
    'seconds': 3725,
    'frames': 990,
    'skipped': 10,
    'places': [
      {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
      {'place': 'out-2', 'name': 'YouTube', 'service': 'youtube', 'state': 'live'},
      {'place': 'out-3', 'name': 'Kick', 'service': 'kick', 'state': 'live'},
    ],
  }
  ..answers['record.status'] = {'on': true, 'seconds': 3725}
  ..answers['blooms.list'] = {
    'blooms': [
      for (final (i, n) in [
        'Starting Soon',
        'Just Chatting With Everyone',
        'Gaming With Friends Late Night',
        'BRB',
        'Art Stream: Painting the Sloth Village',
      ].indexed)
        {
          'id': 'b$i',
          'name': n,
          'shapes': {'horizontal': 'b$i', 'vertical': 'b${i}v'},
          'onAir': i == 2 ? ['horizontal', 'vertical'] : [],
        },
    ],
  }
  ..answers['chat.recent'] = {
    'lines': [
      for (var i = 0; i < 12; i++)
        {
          'platform': ['twitch', 'youtube', 'kick'][i % 3],
          'id': '$i',
          'user': i == 3 ? 'AVeryLongDisplayNameThatGoesOnAndOn' : 'MossyMoth$i',
          'userId': 'u$i',
          'text': i == 5
              ? 'A long message to check wrapping: supercalifragilisticexpialidocious and then some more words here.'
              : 'hi there 👋',
          'color': '#B48CFF',
        },
    ],
    'reading': {'twitch': 'live', 'youtube': 'live', 'kick': 'connecting'},
  }
  ..answers['phone.cameras'] = {
    'cameras': [
      {'name': 'Phone Camera', 'sourceId': 's1', 'kind': 'camera'},
      {'name': 'Phone Screen (Wi-Fi) For Mobile Games', 'sourceId': 's2', 'kind': 'screen'},
    ],
  };

Future<void> shot(WidgetTester tester, String path) async {
  final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('fit-shot')));
  await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: 2);
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    await File(path).writeAsBytes(png!.buffer.asUint8List());
  });
}

void main() {
  final shots = Platform.environment['SHOTS'];

  setUpAll(() async {
    // What's New and the first-run cards already seen, so it doesn't cover the tabs (whats_new_test.dart checks the sheet itself)
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    await loadFonts();
  });

  // Spanish and French (user 2026-12-18) run the small and common screens too: their words are longer
  const langPhones = [
    'iphone-se-1st',
    'iphone-14',
    'android-small',
    'android-360',
    'galaxy-s25-ultra',
    'z-flip-cover',
    'z-fold-open',
    'iphone-se-1st-sideways',
    'android-small-sideways',
  ];
  for (final lang in ['en', 'es', 'fr']) {
    for (final phone in [...iPhones, ...androids, ...sideways, ...tablets]) {
      if (lang != 'en' && !langPhones.contains(phone.name)) continue;
      for (final dark in [true, false]) {
        if (lang != 'en' && !dark) continue;
        for (final textScale in [1.0, 1.5]) {
          // the bigger text size only on the smallest and the most common phone, to keep the run short
          if (textScale > 1 &&
              !const [
                'iphone-se-1st',
                'iphone-14',
                'android-small',
                'z-flip-cover',
                'iphone-se-1st-sideways',
                'android-small-sideways',
              ].contains(phone.name)) {
            continue;
          }
          final label = '${lang == 'en' ? '' : '$lang '}${phone.name} ${dark ? 'dark' : 'light'} text x$textScale';
          testWidgets('every tab fits: $label', (tester) async {
            appLang.value = lang;
            addTearDown(() => appLang.value = 'en');
            debugDefaultTargetPlatformOverride = phone.platform;
            addTearDown(() => debugDefaultTargetPlatformOverride = null);
            tester.view.physicalSize = phone.size * 3;
            tester.view.devicePixelRatio = 3;
            tester.view.padding = FakeViewPadding(
              left: phone.safe.left * 3,
              top: phone.safe.top * 3,
              right: phone.safe.right * 3,
              bottom: phone.safe.bottom * 3,
            );
            tester.view.viewPadding = tester.view.padding;
            if (phone.name == 'flip-tabletop') {
              tester.view.displayFeatures = [
                ui.DisplayFeature(
                  bounds: tabletopFold, // MediaQuery hands these on as they are: screen points
                  type: DisplayFeatureType.fold,
                  state: DisplayFeatureState.postureHalfOpened,
                ),
              ];
            }
            tester.platformDispatcher.textScaleFactorTestValue = textScale;
            addTearDown(tester.view.reset);
            addTearDown(tester.platformDispatcher.clearAllTestValues);

            // the phone's keep-awake switch has no phone here: answer "done"
            for (final call in ['toggle', 'isEnabled']) {
              tester.binding.defaultBinaryMessenger.setMockMessageHandler(
                'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
                (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
              );
            }
            // US App Store, so the Tip heart shows too (the most crowded top bar)
            tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
              const MethodChannel('sprigcast/storefront'),
              (_) async => 'USA',
            );
            final pc = busyPc();
            final model = CompanionModel(
              SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
            );
            Canopy.use(dark);
            await tester.pumpWidget(
              RepaintBoundary(
                key: const ValueKey('fit-shot'),
                child: MaterialApp(
                  debugShowCheckedModeBanner: false,
                  theme: Canopy.theme(),
                  builder: fitTextToScreen,
                  home: Home(model: model, onForget: () {}),
                ),
              ),
            );
            model.client.connect();
            for (var i = 0; i < 5; i++) {
              await tester.pump(const Duration(milliseconds: 50));
            }
            // Chat has its own pane side by side there, not a tab; upright screens (a half-open flip too) keep the tab
            final tablet = phone.size.shortestSide >= 600;
            final wide =
                phone.size.width >= 600 &&
                (!tablet || (phone.size.width >= 720 && phone.size.width > phone.size.height));
            // a tablet on its side gives Chat room for its full words (user 2026-12-15 iPad: "the chat is still
            // squeezed in landscape")
            if (wide && tablet && phone.size.width >= 960 && textScale == 1.0 && lang == 'en') {
              expect(find.text('Events Only'), findsOneWidget, reason: '${phone.name}: Chat is narrow');
            }
            // the line between the page and Chat drags, stops at 380 for the page and 320 for Chat, and a double tap puts it back
            if (wide && phone.name == 'ipad-zoomed-sideways' && dark) {
              final grip = find.byKey(const Key('paneGrip'));
              final before = tester.getTopLeft(grip).dx;
              await tester.drag(grip, const Offset(-300, 0));
              await tester.pump();
              final moved = tester.getTopLeft(grip).dx;
              expect(moved, lessThan(before));
              expect(moved - 92, greaterThanOrEqualTo(379)); // the tablet rail is 92 wide
              if (shots != null) await shot(tester, '$shots/${phone.name}-split-smallest-page.png');
              await tester.drag(grip, const Offset(900, 0));
              await tester.pump();
              expect(phone.size.width - tester.getTopRight(grip).dx, greaterThanOrEqualTo(319));
              if (shots != null) await shot(tester, '$shots/${phone.name}-split-smallest-chat.png');
              await tester.tap(grip);
              await tester.pump(const Duration(milliseconds: 50));
              await tester.tap(grip);
              await tester.pump(const Duration(milliseconds: 400));
              expect(tester.getTopLeft(grip).dx, closeTo(before, 1));
              expect(tester.takeException(), isNull);
            }
            for (final (i, tab) in tabs.indexed) {
              if (wide && tab == 'Chat') continue;
              // by the tab's icon: short screens (Flip cover) show icons only; the tab bar comes last in the tree
              await tester.tap(find.byIcon(tabIcons[i]).last);
              for (var j = 0; j < 4; j++) {
                await tester.pump(const Duration(milliseconds: 50));
              }
              if (sharePicks[tab] case final pick?) {
                await tester.tap(find.descendant(of: find.byKey(const Key('sharePick')), matching: find.byIcon(pick)));
                for (var j = 0; j < 4; j++) {
                  await tester.pump(const Duration(milliseconds: 50));
                }
              }
              if (shots != null) {
                await shot(
                  tester,
                  '$shots/${lang == 'en' ? '' : '$lang-'}${phone.name}-${dark ? 'dark' : 'light'}-x$textScale-${i + 1}-${tab.toLowerCase()}.png',
                );
              }
              final problem = tester.takeException();
              expect(
                problem,
                isNull,
                reason: '$tab tab on $label: ${problem is FlutterError ? problem.toStringDeep() : problem}',
              );
            }
            model.client.close();
            await tester.pumpWidget(const SizedBox());
            await tester.pump(const Duration(seconds: 6));
          });
        }
      }
    }
  }
}
