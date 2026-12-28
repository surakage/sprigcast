// A viewer's pages on every phone and tablet, in all three languages: nothing cut, nothing overflowing, nothing too
// close. To also save pictures: SHOTS=/some/folder flutter test test/viewer_look_test.dart
// Every device: EVERY=1.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/ui/tour.dart';
import 'package:sprigcast_companion/ui/viewer_home.dart';
import 'package:sprigcast_companion/ui/viewer_start.dart';
import 'package:sprigcast_companion/viewer/guide.dart';
import 'package:sprigcast_companion/viewer/viewer.dart';

import 'fit_test.dart' show loadFonts, shot;
import 'spacing.dart';
import 'viewer_fake.dart';

const sizes = [
  ('phone', Size(412, 892)),
  ('little', Size(320, 568)),
  ('se', Size(375, 667)),
  ('duo', Size(466, 678)),
  ('duo-open', Size(669, 951)),
  ('duo-side', Size(951, 669)),
  ('fold', Size(344, 882)),
  ('fold-open', Size(768, 840)),
  ('flip-cover', Size(360, 400)),
  ('ipad', Size(820, 1180)),
  ('ipad-13', Size(1032, 1376)),
  ('ipad-side', Size(1180, 820)),
  ('ipad-split', Size(639, 1180)),
  ('tablet', Size(800, 1280)),
  ('tablet-side', Size(1280, 800)),
];

typedef Then = Future<void> Function(WidgetTester tester, FakeHelper h, Viewer v);

void main() {
  final shots = Platform.environment['SHOTS'], every = Platform.environment['EVERY'] != null;
  setUpAll(loadFonts);

  Future<void> tap(WidgetTester tester, String key) async {
    await tester.ensureVisible(find.byKey(Key(key)).first);
    await tester.tap(find.byKey(Key(key)).first);
    await settle(tester);
  }

  Future<void> tapWord(WidgetTester tester, String word) async {
    await tester.tap(find.text(word).first);
    await settle(tester);
  }

  Map<String, dynamic> full() => viewerState(
    bag: {'jar': 12, 'honey': 3},
    items: {'dewberry': 2, 'sunpetal': 1, 'zestroot': 1, 'coolmint': 4},
    hurt: hurtPartner(),
  );

  final pages = <(String, {int tab, Map<String, dynamic> Function() state, Then? then})>[
    ('welcome', tab: -1, state: viewerState, then: null),
    ('signin', tab: -2, state: viewerState, then: null),
    ('demo-stream', tab: 2, state: viewerState, then: null),
    ('demo-bag', tab: 3, state: viewerState, then: null),
    ('demo-switch', tab: 0, state: viewerState, then: (tester, h, v) => tap(tester, 'viewerChip')),
    ('starter', tab: 0, state: () => viewerState(partner: false, caught: []), then: null),
    ('partner', tab: 0, state: viewerState, then: null),
    (
      'moves',
      tab: 0,
      state: viewerState,
      then: (tester, h, v) async {
        await tap(tester, 'swapMoves');
        await tap(tester, 'into-Leaf Swipe');
      },
    ),
    for (final stop in [0, 1, 2, 3, 4, 5])
      (
        'tour$stop',
        tab: 0,
        state: viewerState,
        then: (tester, h, v) async {
          tourWanted.value++;
          await settle(tester);
          await tester.tap(find.byKey(const Key('tourStart')));
          await settle(tester);
          for (var i = 0; i < stop; i++) {
            await tester.tapAt(const Offset(2, 60)); // the shade: the next stop
            await settle(tester);
          }
          final tour = tester.state<TourState>(find.byType(Tour));
          expect(tour.at, stop);
          expect(tour.spot, isNotNull, reason: 'something is lit');
        },
      ),
    ('watching', tab: 0, state: viewerState, then: (tester, h, v) => tap(tester, 'watching')),
    ('switch', tab: 0, state: viewerState, then: (tester, h, v) => tap(tester, 'viewerChip')),
    ('critters', tab: 1, state: viewerState, then: null),
    (
      'critter',
      tab: 1,
      state: viewerState,
      then: (tester, h, v) async {
        await tester.tap(find.text(critterGuide.critter(5)!.name).first);
        await settle(tester);
      },
    ),
    ('stream', tab: 2, state: viewerState, then: null),
    ('bag', tab: 3, state: full, then: null),
    ('shop', tab: 3, state: full, then: (tester, h, v) => tapWord(tester, t('Shop'))),
    (
      'shop-end',
      tab: 3,
      state: full,
      then: (tester, h, v) async {
        await tapWord(tester, t('Shop'));
        // the shop list builds lazily: scroll its own list until the last item is on screen
        final list = Scrollable.of(tester.element(find.byKey(const Key('sale-jar')))).position;
        for (var i = 0; i < 6 && list.pixels < list.maxScrollExtent; i++) {
          list.jumpTo(list.maxScrollExtent);
          await settle(tester);
        }
        expect(find.byKey(const Key('sale-balm')), findsOneWidget);
      },
    ),
    ('shop-closed', tab: 3, state: () => viewerState(prices: null), then: (tester, h, v) => tapWord(tester, t('Shop'))),
    (
      'buy',
      tab: 3,
      state: full,
      then: (tester, h, v) async {
        await tapWord(tester, t('Shop'));
        await tap(tester, 'buy-honey');
        await tap(tester, 'more');
        await tap(tester, 'more');
      },
    ),
    (
      'buy-short',
      tab: 3,
      state: full,
      then: (tester, h, v) async {
        await tapWord(tester, t('Shop'));
        await tester.ensureVisible(find.byKey(const Key('buy-moon')));
        await settle(tester);
        await tap(tester, 'buy-moon');
        for (var i = 0; i < 3; i++) {
          await tap(tester, 'more');
        }
      },
    ),
    ('hurt', tab: 0, state: full, then: null),
    ('heal', tab: 0, state: full, then: (tester, h, v) => tap(tester, 'heal')),
    ('stream-bag', tab: 2, state: full, then: null),
    (
      'stream-empty',
      tab: 2,
      state: () => viewerState(
        bag: {},
        hurt: hurtPartner(missing: 900, effect: ''),
      ),
      then: null,
    ),
    (
      'delete',
      tab: 0,
      state: full,
      then: (tester, h, v) async {
        await tap(tester, 'viewerChip');
        await tap(tester, 'viewerApp');
        await tap(tester, 'deleteMine');
      },
    ),
    ('nobody-out', tab: 2, state: () => viewerState(out: false), then: null),
    (
      'caught',
      tab: 2,
      state: () => viewerState(caught: [1, 2]),
      then: (tester, h, v) async {
        await tap(tester, 'throwBasket');
        h.room.say({
          'type': 'state',
          ...viewerState(caught: [1, 2, 5]),
        });
        await settle(tester);
      },
    ),
  ];

  for (final (name, :tab, :state, :then) in pages) {
    for (final (kind, size, dark, lang, text) in [
      if (every)
        for (final lang in ['en', 'es', 'fr'])
          for (final (kind, size) in sizes) (kind, size, lang != 'es', lang, 1.0)
      else ...[
        for (final (i, (kind, size)) in sizes.indexed) (kind, size, i.isEven, ['en', 'es', 'fr'][i % 3], 1.0),
        for (final lang in ['en', 'es', 'fr']) ('little', const Size(320, 568), true, lang, 1.0),
      ],
      ('little', const Size(320, 568), true, 'es', 1.3),
    ]) {
      final label = 'viewer-$name-$kind-${dark ? 'dark' : 'light'}-$lang${text == 1 ? '' : '-x$text'}';
      testWidgets(label, (tester) async {
        FlutterSecureStorage.setMockInitialValues({'firstRunSeenViewer': 'yes'});
        appLang.value = lang;
        addTearDown(() => appLang.value = 'en');
        tester.platformDispatcher.textScaleFactorTestValue = text;
        addTearDown(tester.platformDispatcher.clearAllTestValues);
        tester.view.physicalSize = size * 2;
        tester.view.devicePixelRatio = 2;
        tester.view.padding = tester.view.viewPadding = const FakeViewPadding(top: 48);
        if (kind.startsWith('fold') || kind.startsWith('duo')) {
          tester.view.displayFeatures = [
            ui.DisplayFeature(
              bounds: size.width > size.height * 0.95
                  ? Rect.fromLTWH(size.width, 0, 0, size.height * 2)
                  : Rect.fromLTWH(0, size.height, size.width * 2, 0),
              type: ui.DisplayFeatureType.fold,
              state: ui.DisplayFeatureState.postureFlat,
            ),
          ];
        }
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        final h = FakeHelper()..state = state();
        final v = h.viewer();
        await tester.runAsync(() async {
          await critterGuide.load();
          await v.signIn('twitch');
          await v.watch(const Streamer('101', 'WWWWWWWWWWWWWWWWWWWWWWWWW')); // Twitch's longest name
          await v.watch(const Streamer('100', 'SlothBloom'));
          if (name.startsWith('demo')) await v.startDemo(); // (I Watch's own pretend streamer)
        });
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('fit-shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: switch (tab) {
                -1 => WelcomePage(onStream: () {}, onWatch: () {}),
                -2 => ViewerSignIn(viewer: v, onBack: () {}),
                _ => ViewerHome(viewer: v, onStream: () {}, tab: tab),
              },
            ),
          ),
        );
        await settle(tester);
        await then?.call(tester, h, v);
        if (shots != null) {
          for (var i = 0; i < 2; i++) {
            await tester.runAsync(() async {
              for (final e in find.byType(Image).evaluate()) {
                await precacheImage((e.widget as Image).image, e);
              }
            });
            await tester.pump(const Duration(milliseconds: 50));
          }
          await shot(tester, '$shots/$label.png');
        }
        final close = [
          for (final c in crowded(tester))
            // (the tour's bubble lies over the page on purpose)
            if (!c.startsWith('cut short: "WWWW') && (!name.startsWith('tour') || c.startsWith('cut'))) c,
        ];
        final problem = tester.takeException();
        expect(problem, isNull, reason: '${problem is FlutterError ? problem.toStringDeep() : problem}');
        if (text == 1) expect(close, isEmpty);
        await tester.pumpWidget(const SizedBox());
        v.dispose();
        await tester.pump(const Duration(seconds: 30));
      });
    }
  }
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
    await tester.pump(const Duration(milliseconds: 200));
  }
}
