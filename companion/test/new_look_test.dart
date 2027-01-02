// Petal's phone design (user 2026-12-22): every new page and pop-up fits a big and a small phone, in both looks, with
// nothing cut and nothing overflowing.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/new_look_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:math' show min;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/stream_tab.dart';
import 'package:sprigcast_companion/golive/tiktok_sheet.dart';
import 'package:sprigcast_companion/ui/share_page.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/critters.dart' show Keeper;
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/golive/cards_page.dart';
import 'package:sprigcast_companion/golive/go_sheet.dart';
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/golive/net_check.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/picture.dart';
import 'package:sprigcast_companion/golive/place_sheets.dart';
import 'package:sprigcast_companion/golive/places_page.dart';
import 'package:sprigcast_companion/golive/read_aloud.dart';
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/chat_tab.dart';
import 'package:sprigcast_companion/ui/help_page.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/tab_bar.dart';
import 'package:sprigcast_companion/ui/home_tab.dart';
import 'package:sprigcast_companion/ui/critters_page.dart';
import 'package:sprigcast_companion/ui/kit.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/ui/panes.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/ui/tour.dart';
import 'package:sprigcast_companion/ui/updates_page.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'critter_pc.dart';
import 'fake_sprigcast.dart';
import 'fit_test.dart' show busyPc, loadFonts, shot;
import 'spacing.dart';

typedef Open = void Function(BuildContext context, CompanionModel m, Titles titles);

FakeSprigCast gardenPc({required bool live}) {
  final pc = busyPc();
  addCritters(pc, out: live);
  pc.answers['app.info'] = {
    'version': '0.7',
    'shapes': ['horizontal', 'vertical'],
    'features': [
      'bloom.new',
      'phone.cameras',
      'details.edit',
      'stream.marker',
      'viewers.counts',
      'phone.log',
      'chatbot.phone',
      'phone.addLeaf',
      'phone.away',
      'phone.streamKeys',
      'phone.handoff',
    ],
  };
  if (!live) {
    pc.answers['stream.status'] = {'on': false, 'seconds': 0, 'places': []};
    pc.answers['record.status'] = {'on': false, 'seconds': 0};
  } else {
    pc.answers['record.status'] = {'on': false, 'seconds': 0};
  }
  pc.answers['viewers.counts'] = {
    'platforms': {
      'twitch': {'live': true, 'viewers': 142},
    },
  };
  pc.answers['screenshot.take'] = {
    'shots': [
      {'shape': 'horizontal', 'png': base64Encode(File('test/data/preview.png').readAsBytesSync())},
    ],
  };
  pc.answers['sounds.list'] = {
    'sounds': [
      {'id': 'mic', 'name': 'Mic', 'muted': false, 'kind': 'audio_input', 'volumeDb': 0},
      {'id': 'desk', 'name': 'Desktop', 'muted': false, 'kind': 'audio_output', 'volumeDb': -2.9},
      {'id': 'music', 'name': 'Music', 'muted': true, 'kind': 'app_audio', 'type': 'Music', 'volumeDb': -6},
      {'id': 'game', 'name': 'Game', 'muted': false, 'kind': 'app_audio', 'type': 'Game', 'volumeDb': 0},
    ],
  };
  pc.answers['places.list'] = {
    'places': [
      {'id': 'o1', 'service': 'twitch', 'name': 'Twitch', 'shape': 'horizontal', 'on': true, 'ready': true},
      {'id': 'o2', 'service': 'youtube', 'name': 'YouTube', 'shape': 'horizontal', 'on': true, 'ready': true},
      {'id': 'o3', 'service': 'kick', 'name': 'Kick', 'shape': 'horizontal', 'on': false, 'ready': true},
      {'id': 'o4', 'service': 'tiktok', 'name': 'TikTok', 'shape': 'vertical', 'on': true, 'ready': true},
    ],
  };
  pc.answers['details.get'] = {
    'title': 'Walk With The Sloths',
    'titleMax': 140,
    'category': {'id': '1', 'name': 'Just Chatting'},
    'tags': ['Cozy', 'English'],
    'tagsMax': 10,
    'tagLength': 25,
    'description': 'Come and hang out with the sloths.\nEvery day.',
    'privacy': 'public',
    'madeForKids': false,
    'latency': 'low',
    'dvr': true,
    'videoCategoryId': '20',
    'videoCategories': [
      {'id': '20', 'name': 'Gaming'},
      {'id': '22', 'name': 'People & Blogs'},
    ],
  };
  pc.answers['phone.cameras'] = {
    'cameras': [
      {'name': 'Phone Camera', 'sourceId': 's1', 'kind': 'camera', 'code': 'cam111', 'bloom': 'Just Chatting'},
      {'name': 'Phone Screen', 'sourceId': 's2', 'kind': 'screen', 'code': 'scr222', 'bloom': 'Gaming'},
    ],
  };
  pc.answers['phone.cameraKey'] = {'url': 'https://192.168.1.20:4456/phone/cam111', 'key': 'k'};
  pc.answers['phone.away'] = {'on': true, 'state': 'watching'};
  pc.answers['hotkey.list'] = {'hotkeys': []};
  return pc;
}

/// Home with a pretend PC, at [size].
Future<CompanionModel> openHome(
  WidgetTester tester,
  FakeSprigCast pc, {
  Size size = const Size(412, 892),
  bool dark = true,
  int tab = 0,
  bool homeBar = false,
  bool folds = false,
  double right = 0,
}) async {
  tester.view.physicalSize = size * 2;
  tester.view.devicePixelRatio = 2;
  // [homeBar]: an iPhone without a home button keeps 34 points at the bottom
  tester.view.padding = FakeViewPadding(top: 48, right: right * 2, bottom: homeBar ? 68 : 0);
  tester.view.viewPadding = tester.view.padding;
  if (folds) {
    // lying flat: the fold is there, with nothing hidden by it
    final across = size.width > size.height * 0.95;
    tester.view.displayFeatures = [
      ui.DisplayFeature(
        bounds: across
            ? Rect.fromLTWH(size.width, 0, 0, size.height * 2)
            : Rect.fromLTWH(0, size.height, size.width * 2, 0),
        type: ui.DisplayFeatureType.fold,
        state: ui.DisplayFeatureState.postureFlat,
      ),
    ];
  }
  addTearDown(tester.view.reset);
  for (final call in ['toggle', 'isEnabled']) {
    tester.binding.defaultBinaryMessenger.setMockMessageHandler(
      'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
      (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
    );
  }
  pcPlaces.clear();
  homeSounds.clear();
  KeepAwake.reset();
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
        home: Home(model: model, onForget: () {}, startTab: tab),
      ),
    ),
  );
  model.client.connect();
  await settle(tester);
  return model;
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 4; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 15)));
    await tester.pump(const Duration(milliseconds: 250));
  }
}

Future<void> closeHome(WidgetTester tester, CompanionModel model) async {
  model.client.close();
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 25));
}

Future<void> phoneSetup({bool phone = false}) async {
  GoSetup.testAndroid = true;
  await goSetup.load(); // the saved setup first, so it can't come in over this one
  goSetup
    ..mode = phone ? 'phone' : 'pc'
    ..source = 'camera';
  goSetup.keys
    ..clear()
    ..addAll({'twitch': 'k1', 'youtube': 'k2'});
  goSetup.on
    ..clear()
    ..addAll({'twitch', 'youtube'});
  netCheck.show(network: 'wifi', mbps: phone ? 4 : 12);
}

/// Twitch signed in on the phone; [ranOut]: that sign-in timed out.
void signedTwitch(BuildContext c, Titles titles, {bool ranOut = false, bool sheet = true}) {
  goSetup.signIns['twitch'] = 'kept';
  if (ranOut) goSetup.ranOut.add('twitch');
  addTearDown(() {
    goSetup.signIns.clear();
    goSetup.ranOut.clear();
  });
  if (sheet) showPlaceSheet(c, goSetup, 'twitch', titles);
}

void main() {
  final shots = Platform.environment['SHOTS'];
  // every screen on every kind of device, in every language: EVERY=phone,little,duo,duo-open,...
  final every = Platform.environment['EVERY'];
  const everySize = [
    ('phone', Size(412, 892)),
    ('little', Size(320, 568)),
    ('duo', Size(466, 678)),
    ('duo-open', Size(669, 951)),
    ('duo-side', Size(951, 669)),
    ('fold', Size(344, 882)),
    ('fold-open', Size(768, 840)),
    ('flip-cover', Size(360, 400)),
    ('ipad', Size(820, 1180)),
    ('ipad-side', Size(1180, 820)),
    ('ipad-split', Size(639, 1180)), // half the screen: one page, with a Chat tab
    ('tablet', Size(800, 1280)),
    ('tablet-side', Size(1280, 800)),
  ];
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({
      'whatsNewSeen': whatsNew.first.id,
      'firstRunSeen': 'yes',
      'firstRunSeenPhone': 'yes',
      'buttonsMoved': 'yes',
    });
    // a real phone's battery and heat, so Home shows those rows
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('sprigcast/phoneLive'),
      (call) async => call.method == 'status' ? {'battery': 86, 'charging': true, 'heat': 34.0} : null,
    );
    await loadFonts();
  });

  pairAnotherPc = (_) {};
  tearDownAll(() => pairAnotherPc = null);

  const status = PhoneStatus(battery: 86, charging: true, heatC: 34);
  void alone(BuildContext c, Widget page) =>
      Navigator.of(c, rootNavigator: true).pushReplacement(MaterialPageRoute<void>(builder: (_) => page));
  void push(BuildContext c, Widget page) => openPage<void>(c, page);

  // TikTok's own place in every state (Petal's board 9)
  const fromPc = {
    'places': [
      {'service': 'twitch', 'server': '', 'key': 'a'},
      {'service': 'youtube', 'server': '', 'key': 'b'},
      {'service': 'tiktok', 'server': 'rtmp://push.example/live', 'key': 'c'},
    ],
  };
  void noTikTok() {
    for (final id in ['tiktok', 'youtube']) {
      goSetup.saveKey(id, '', null);
      goSetup.setFromPc(id, false);
      goSetup.setRefused(id, false);
    }
  }

  void savedTikTok({bool refused = false}) {
    addTearDown(noTikTok);
    goSetup.saveKey('tiktok', 'c', 'rtmp://push.example/live');
    goSetup.setFromPc('tiktok');
    if (refused) goSetup.setRefused('tiktok');
  }

  String? tapped; // a page opened by its own button
  final pages = <(String, {int tab, bool live, bool phone, Open? open})>[
    ('home', tab: 0, live: true, phone: false, open: null),
    ('home-ready', tab: 0, live: false, phone: false, open: null),
    ('home-phone', tab: 0, live: false, phone: true, open: null),
    ('chat', tab: 1, live: true, phone: false, open: null),
    ('deck', tab: 4, live: true, phone: false, open: null),
    ('stream', tab: 2, live: true, phone: false, open: null),
    ('stream-pc', tab: 2, live: false, phone: false, open: null),
    ('stream-phone', tab: 2, live: false, phone: true, open: null),
    ('share', tab: 2, live: true, phone: false, open: (c, m, _) => push(c, SharePage(model: m))),
    (
      'goesto',
      tab: 2,
      live: true,
      phone: false,
      open: (c, m, _) {
        push(c, SharePage(model: m));
        tapped = 'changeLeaf';
      },
    ),
    (
      'sharesettings',
      tab: 2,
      live: true,
      phone: false,
      open: (c, m, _) {
        push(c, SharePage(model: m));
        tapped = 'shareOptions';
      },
    ),
    ('sharescreen', tab: 2, live: true, phone: false, open: (c, m, _) => push(c, SharePage(model: m, screen: true))),
    ('tiktok', tab: 2, live: false, phone: true, open: (c, m, _) => showTikTokSheet(c, goSetup, m)),
    (
      'tiktok-wait',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        showKitSheet<void>(c, (_) => TikTokSheet(setup: goSetup, model: m, ask: () async => {'waiting': true}));
        tapped = 'tiktokGet';
      },
    ),
    (
      'tiktok-came',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        addTearDown(noTikTok);
        showKitSheet<void>(c, (_) => TikTokSheet(setup: goSetup, model: m, ask: () async => fromPc));
        tapped = 'tiktokGet';
      },
    ),
    (
      'tiktok-saved',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        savedTikTok();
        showTikTokSheet(c, goSetup, m);
      },
    ),
    (
      'tiktok-newkey',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        savedTikTok(refused: true);
        showTikTokSheet(c, goSetup, m);
      },
    ),
    (
      'tiktok-pcoff',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        m.link = Link.reconnecting;
        showTikTokSheet(c, goSetup, m);
      },
    ),
    ('stream-newkey', tab: 2, live: false, phone: true, open: (c, m, _) => savedTikTok(refused: true)),
    ('stream-tiktokpc', tab: 2, live: true, phone: true, open: null),
    (
      'stream-pcoff',
      tab: 2,
      live: false,
      phone: false,
      open: (c, m, _) {
        m.link = Link.reconnecting;
        // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
        m.notifyListeners();
      },
    ),
    (
      'modeface',
      tab: 2,
      live: false,
      phone: true,
      open: (c, m, _) {
        const store = FlutterSecureStorage();
        store.write(key: 'golive.fx.face', value: 'skull');
        addTearDown(() => store.delete(key: 'golive.fx.face'));
        goSetup.setStreamMode('saver');
        addTearDown(() => goSetup.setStreamMode('optimized'));
        showPictureSheet(c);
      },
    ),
    ('whilelive', tab: 2, live: false, phone: true, open: (c, m, _) => push(c, const WhileLivePage())),
    ('chatgear', tab: 1, live: true, phone: false, open: (c, m, _) => showChatMore(c, m)),
    ('me', tab: 6, live: false, phone: false, open: null),
    (
      'golive',
      tab: 0,
      live: false,
      phone: false,
      open: (c, m, _) => push(
        c,
        Scaffold(
          body: StreamTab(model: m, guided: false, status: status),
        ),
      ),
    ),
    (
      'golive-phone',
      tab: 0,
      live: false,
      phone: true,
      open: (c, m, _) => push(
        c,
        Scaffold(
          body: StreamTab(model: m, guided: false, status: status),
        ),
      ),
    ),
    (
      'golive-iphone', // Screen: the broadcast sheet's Microphone starts off
      tab: 0,
      live: false,
      phone: true,
      open: (c, m, _) {
        GoSetup.testAndroid = false;
        goSetup.setSource('screen');
        addTearDown(() {
          GoSetup.testAndroid = true;
          goSetup.setSource('camera');
        });
        push(
          c,
          Scaffold(
            body: StreamTab(model: m, guided: false, status: status),
          ),
        );
      },
    ),
    ('fix', tab: 0, live: false, phone: true, open: (c, m, _) => showSlowUpload(c, goSetup, onGo: () {})),
    ('onair', tab: 0, live: true, phone: false, open: (c, m, _) => showOnAir(c, m)),
    ('volume', tab: 0, live: true, phone: false, open: (c, m, _) => showVolume(c, m, 'desk', slot: 1)),
    ('mypc', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, MyPcPage(model: m))),
    ('streamfrom', tab: 6, live: false, phone: false, open: (c, m, _) => showStreamFrom(c, m)),
    ('places', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, PlacesPage(model: m))),
    ('places-phone', tab: 6, live: false, phone: true, open: (c, m, _) => push(c, PlacesPage(model: m))),
    ('title', tab: 6, live: false, phone: false, open: (c, m, ti) => showTitleSheet(c, ti, ['twitch', 'youtube'])),
    ('own', tab: 6, live: false, phone: true, open: (c, m, _) => showOwnSheet(c, goSetup)),
    ('place', tab: 6, live: false, phone: true, open: (c, m, ti) => showPlaceSheet(c, goSetup, 'twitch', ti)),
    ('place-signed', tab: 6, live: false, phone: true, open: (c, m, ti) => signedTwitch(c, ti)),
    ('place-ranout', tab: 6, live: false, phone: true, open: (c, m, ti) => signedTwitch(c, ti, ranOut: true)),
    (
      'places-ranout',
      tab: 6,
      live: false,
      phone: true,
      open: (c, m, ti) {
        signedTwitch(c, ti, ranOut: true, sheet: false);
        push(c, PlacesPage(model: m));
      },
    ),
    ('youtube', tab: 6, live: false, phone: false, open: (c, m, ti) => push(c, YouTubePage(titles: ti))),
    ('picture', tab: 6, live: false, phone: true, open: (c, m, _) => showPictureSheet(c)),
    ('morepicture', tab: 6, live: false, phone: true, open: (c, m, _) => push(c, MorePicturePage(setup: goSetup))),
    ('cards', tab: 6, live: false, phone: true, open: (c, m, _) => push(c, const CardsPage())),
    ('cards-privacy', tab: 6, live: false, phone: true, open: (c, m, _) => push(c, const CardsPage())),
    ('look', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, const LookPage())),
    (
      'look-reading', // Read Chat Aloud on, with headphones
      tab: 6,
      live: false,
      phone: false,
      open: (c, m, _) {
        readAloud
          ..on = true
          ..headphones = true;
        addTearDown(() => readAloud.on = readAloud.headphones = false);
        push(c, const LookPage());
      },
    ),
    ('updates', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, UpdatesPage(model: m))),
    ('help', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, HelpPage(model: m))),
    ('critters-none', tab: 6, live: false, phone: false, open: (c, m, _) => push(c, CrittersPage(model: m))),
    ('critters', tab: 6, live: true, phone: false, open: (c, m, _) => push(c, CrittersPage(model: m))),
    (
      'critters-viewers',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, CrittersPage(model: m, tab: 'viewers')),
    ),
    (
      'critters-guide',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, CrittersPage(model: m, tab: 'guide')),
    ),
    (
      'critter-viewer',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, KeeperPage(model: m, keeper: Keeper.from(critterKeepers[1]))),
    ),
    (
      'critter-new-viewer',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, KeeperPage(model: m, keeper: Keeper.from(critterKeepers.last))),
    ),
    (
      'critter-journal',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, JournalPage(model: m, keeper: Keeper.from(critterKeepers[1]))),
    ),
    (
      'critter-shop',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) {
        m.critters.loadShop();
        push(c, ShopPricesPage(critters: m.critters));
      },
    ),
    ('critter-page', tab: 6, live: true, phone: false, open: (c, m, _) => push(c, CritterPage(model: m, number: 5))),
    (
      'critter-guardian',
      tab: 6,
      live: true,
      phone: false,
      open: (c, m, _) => push(c, CritterPage(model: m, number: 151)),
    ),
    ('nopc', tab: 0, live: false, phone: true, open: (c, m, _) => alone(c, const GoLivePage())),
    ('nopc-me', tab: 0, live: false, phone: true, open: (c, m, _) => alone(c, const GoLivePage(startTab: 6))),
  ];

  for (final (name, :tab, :live, :phone, :open) in pages) {
    for (final (kind, size, dark, lang, text) in [
      ('big', const Size(412, 892), true, 'en', 1.0),
      ('big', const Size(412, 892), false, 'en', 1.0),
      ('s26', const Size(360, 780), true, 'en', 1.0),
      ('small', const Size(320, 568), true, 'en', 1.0),
      ('small', const Size(320, 568), false, 'fr', 1.0),
      if (shots != null) ('small', const Size(320, 568), false, 'en', 1.0), // for the style check
      ('small', const Size(320, 568), true, 'es', 1.3),
      ('homebar', const Size(375, 812), true, 'fr', 1.3),
      ('wide', const Size(800, 1280), true, 'en', 1.0),
      ('tablet-side', const Size(1280, 800), false, 'fr', 1.0),
      ('duo-open', const Size(669, 951), true, 'fr', 1.0),
      ('duo-side', const Size(951, 669), false, 'es', 1.0),
      if (every != null)
        for (final lang in ['en', 'es', 'fr'])
          for (final (kind, size) in everySize)
            if (every.split(',').contains(kind)) (kind, size, true, lang, 1.0),
    ]) {
      final label =
          '$name-$kind-${dark ? 'dark' : 'light'}${lang == 'en' ? '' : '-$lang'}${text == 1 ? '' : '-x$text'}';
      testWidgets(label, (tester) async {
        appLang.value = lang;
        addTearDown(() => appLang.value = 'en');
        tester.platformDispatcher.textScaleFactorTestValue = text;
        addTearDown(tester.platformDispatcher.clearAllTestValues);
        await phoneSetup(phone: phone);
        addTearDown(() => goSetup.mode = 'pc');
        final pc = gardenPc(live: live);
        if (name == 'stream-tiktokpc') {
          pc.answers['stream.status'] = {
            'on': true,
            'seconds': 3725,
            'places': [
              {'place': 'out-1', 'name': 'TikTok', 'service': 'tiktok', 'state': 'live', 'on': true},
            ],
          };
        }
        final model = await openHome(
          tester,
          pc,
          size: size,
          dark: dark,
          tab: tab,
          homeBar: kind == 'homebar',
          folds: kind.startsWith('fold') || kind.startsWith('duo'),
        );
        final titles = Titles(model.client.ask);
        if (open != null) {
          titles.load(['twitch', 'youtube']);
          await settle(tester);
          // on an open fold pop-ups open in the side they belong to
          final side = find.byType(Pane);
          final from = side.evaluate().isEmpty
              ? find.byType(Home)
              : find.descendant(of: side.first, matching: find.byType(Scaffold)).first;
          open(tester.element(from), model, titles);
          if (tapped != null) {
            await settle(tester);
            await tester.tap(find.byKey(Key(tapped!)));
          }
          tapped = null;
          await settle(tester);
          if (name.startsWith('critter')) {
            // its pictures come from the pretend PC, a few at a time
            for (var i = 0; i < 12; i++) {
              await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 6)));
              await tester.pump();
            }
          }
          if (name == 'cards-privacy') {
            await tester.tap(find.byKey(const Key('card-privacy')));
            await settle(tester);
            // its ten pictures are read one after the other
            for (var i = 0; i < 40; i++) {
              await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 5)));
              await tester.pump();
            }
          }
        }
        if (shots != null) {
          // pictures decode outside the test clock
          await tester.runAsync(() async {
            for (final e in find.byType(Image).evaluate()) {
              await precacheImage((e.widget as Image).image, e);
            }
          });
          await tester.pump(const Duration(milliseconds: 50));
          await shot(tester, '$shots/$label.png');
        }
        // a long bloom name may end in "…" on its tile and in the Home header, and a viewer's name of 25 wide letters
        // after two lines; nothing else may
        final close = [
          for (final c in crowded(tester))
            if (!RegExp('^cut short: "(Gaming With|Just Chatting With|Art Stream:|WWWW)').hasMatch(c)) c,
        ];
        if (text == 1) expect(close, isEmpty);
        if (kind == 'homebar') {
          for (final e in find.byType(KitSheet).evaluate()) {
            final panel = find.descendant(of: find.byWidget(e.widget), matching: find.byType(Container)).first;
            expect(tester.getRect(panel).bottom, size.height, reason: 'the pop-up reaches the bottom edge');
          }
        }
        final problem = tester.takeException();
        expect(problem, isNull, reason: '${problem is FlutterError ? problem.toStringDeep() : problem}');
        await closeHome(tester, model);
        titles.dispose();
      });
    }
  }

  // Petal, 3247 on the iPhone and iPad: the switch must not jump when it's tapped
  for (final size in const [
    Size(320, 568),
    Size(360, 640),
    Size(360, 780),
    Size(412, 892),
    Size(800, 1280),
    Size(1280, 800),
  ]) {
    testWidgets('My PC / This Phone stays put on both its sides ($size)', (tester) async {
      await phoneSetup();
      addTearDown(() => goSetup.mode = 'pc');
      final model = await openHome(tester, gardenPc(live: false), size: size, tab: 2);
      goSetup.setMode('pc');
      await settle(tester);
      final there = tester.getRect(find.byKey(const Key('streamFrom')));
      goSetup.setMode('phone');
      await settle(tester);
      expect(tester.getRect(find.byKey(const Key('streamFrom'))), there);
      expect(tester.takeException(), isNull);
      await closeHome(tester, model);
    });
  }

  // Petal, 3253 on the iPad: gaps of 32 at most, what's left over at the bottom, and nothing scrolls
  for (final size in const [Size(1376, 1032), Size(1180, 820), Size(1280, 800), Size(1133, 744), Size(1032, 1376)]) {
    testWidgets('a tablet starts at the top, either way up ($size)', (tester) async {
      await phoneSetup();
      addTearDown(() => goSetup.mode = 'pc');
      addTearDown(() => appLang.value = 'en');
      for (final lang in ['en', 'fr']) {
        appLang.value = lang;
        final model = await openHome(tester, gardenPc(live: false), size: size, tab: 2);
        for (final mode in ['pc', 'phone']) {
          goSetup.setMode(mode);
          await settle(tester);
          double top(String key) => tester.getRect(find.byKey(Key(key))).top;
          final last = tester.getRect(find.byType(OptionButton).last).bottom;
          final warned = find.byKey(const Key('goWarning')).evaluate().isNotEmpty;
          expect(top(warned ? 'goWarning' : 'goHold') - last, closeTo(32, 1), reason: '$lang $mode');
          final page = tester.state<ScrollableState>(
            find.descendant(of: find.byType(StreamTab), matching: find.byType(Scrollable)).first,
          );
          expect(page.position.maxScrollExtent, 0, reason: '$lang $mode scrolls');
          if (shots != null) await shot(tester, '$shots/pad-$mode-$lang-${size.width.round()}.png');
        }
        await tester.tap(find.text(t('Me')).last);
        await settle(tester);
        if (shots != null) await shot(tester, '$shots/pad-me-$lang-${size.width.round()}.png');
        expect(tester.takeException(), isNull);
        await closeHome(tester, model);
      }
    });
  }

  testWidgets('a tablet with no PC: the tab alone in the middle, at most 560 wide, from the top', (tester) async {
    await phoneSetup(phone: true);
    addTearDown(() => goSetup.mode = 'pc');
    for (final size in const [Size(1024, 1366), Size(1280, 800)]) {
      tester.view
        ..devicePixelRatio = 1
        ..physicalSize = size;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        RepaintBoundary(
          child: MaterialApp(key: ValueKey(size), theme: Canopy.theme(), home: const GoLivePage()),
        ),
      );
      await settle(tester);
      expect(find.byType(PlacesPage), findsNothing);
      final rail = tester.getRect(find.byType(TabRail)).right;
      for (final (tab, name) in [(StreamTab, 'stream'), (MeTab, 'me')]) {
        if (name == 'me') {
          await tester.tap(find.text(t('Me')).last);
          await settle(tester);
        }
        final page = tester.getRect(find.byType(tab));
        expect(page.width, 560);
        expect(page.center.dx, closeTo((rail + size.width) / 2, 1));
      }
      expect(tester.takeException(), isNull);
    }
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  });

  testWidgets('Look and Language name the device: iPad on an iPad, Tablet on an Android one', (tester) async {
    await phoneSetup(phone: true);
    addTearDown(() => goSetup.mode = 'pc');
    tester.view
      ..devicePixelRatio = 1
      ..physicalSize = const Size(1024, 1366);
    addTearDown(tester.view.reset);
    final name = debugDefaultTargetPlatformOverride == TargetPlatform.iOS ? 'iPad' : 'Tablet';
    await tester.pumpWidget(MaterialApp(theme: Canopy.theme(), home: const GoLivePage(startTab: 6)));
    await settle(tester);
    expect(lookName('system'), 'Same As $name');
    expect(find.text('Same As $name'), findsWidgets);
    expect(find.text("$name's Language"), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  }, variant: const TargetPlatformVariant({TargetPlatform.iOS, TargetPlatform.android}));

  testWidgets('an open fold is two phones: Me beside its page, a pop-up in its own side, Chat over both', (
    tester,
  ) async {
    await phoneSetup();
    final model = await openHome(tester, gardenPc(live: false), size: const Size(669, 951), folds: true);
    const middle = 669 / 2;
    await tester.tap(find.byKey(const Key('homeGo')));
    await settle(tester);
    expect(tester.getRect(find.byType(StreamTab)).right, lessThanOrEqualTo(middle), reason: 'Go Live opens Stream');
    await tester.tap(find.text(t('Me')).last);
    await settle(tester);
    expect(tester.getTopLeft(find.byType(MyPcPage)).dx, greaterThanOrEqualTo(middle));
    await tester.tap(find.byKey(const Key('meLook')));
    await settle(tester);
    expect(find.byType(MyPcPage), findsNothing);
    expect(tester.getTopLeft(find.byType(LookPage)).dx, greaterThanOrEqualTo(middle));
    expect(tester.getRect(find.byType(MeTab)).right, lessThanOrEqualTo(middle), reason: 'Me stays');
    await tester.tap(find.byIcon(Icons.chat_bubble_rounded).last);
    await settle(tester);
    expect(tester.getSize(find.byType(ChatTab)).width, 669);
    expect(tester.takeException(), isNull);
    await closeHome(tester, model);
  });

  testWidgets('a tablet: Chat always beside the page, every bloom, New Bloom, and On Air where it is tall', (
    tester,
  ) async {
    await phoneSetup();
    final pc = gardenPc(live: true);
    final model = await openHome(tester, pc, size: const Size(800, 1280));
    final chat = tester.getRect(find.byType(ChatTab));
    expect(chat.left, greaterThan(tester.getRect(find.byType(HomeTab)).right));
    expect(find.byIcon(Icons.chat_bubble_rounded), findsNothing, reason: 'no Chat tab');
    expect(find.byKey(const Key('chatPeek')), findsNothing);
    expect(find.byType(BloomTile), findsNWidgets(model.blooms.length));
    expect(find.text('Dropped Frames'), findsOneWidget);
    await tester.tap(find.byKey(const Key('newBloom')));
    await settle(tester);
    expect(tester.getRect(find.byType(KitSheet)).right, lessThanOrEqualTo(chat.left), reason: 'stays on its side');
    await tester.enterText(find.byKey(const Key('newBloomName')), ' Rainy Day ');
    await tester.pump();
    await tester.tap(find.byKey(const Key('newBloomAdd')));
    await settle(tester);
    expect(pc.got.where((g) => g['do'] == 'bloom.new').single['data'], {'name': 'Rainy Day'});
    await tester.tap(find.byIcon(Icons.person_rounded).last);
    await settle(tester);
    expect(find.byType(ChatTab), findsNothing);
    await tester.tap(find.byKey(const Key('meLook')));
    await settle(tester);
    expect(tester.getTopLeft(find.byType(LookPage)).dx, greaterThan(tester.getRect(find.byType(MeTab)).right));
    expect(tester.takeException(), isNull);
    await closeHome(tester, model);
  });

  // Hawthorn's iPhone simulators, 2026-12-23: Clip and Mark sat under the tab bar, and the Deck's dots touched the pill
  for (final (kind, size, right) in const [('iPhone SE', Size(375, 667), 0.0), ('closed Duo', Size(466, 678), 84.0)]) {
    testWidgets('live on a $kind: Home ends above the tab bar, and the Deck\'s dots keep off the time', (tester) async {
      final home = await openHome(tester, gardenPc(live: true), size: size, right: right);
      if (shots != null) await shot(tester, '$shots/live-home-${size.width.toInt()}.png');
      expect(tester.getRect(find.text('Clip')).bottom + 12, lessThan(tester.getRect(find.text('Chat').last).top - 20));
      expect(crowded(tester).where((c) => !c.startsWith('cut short')), isEmpty);
      await closeHome(tester, home);
      final deck = await openHome(tester, gardenPc(live: true), size: size, right: right, tab: 4);
      if (shots != null) await shot(tester, '$shots/live-deck-${size.width.toInt()}.png');
      final dots = tester.getRect(find.byKey(const Key('deckDots')));
      expect(tester.getRect(find.byType(OnAirPill)).left - dots.right, greaterThanOrEqualTo(8));
      await closeHome(tester, deck);
    });
  }

  // Hawthorn's iPhone 16 Pro picture, 2026-12-24: the last reading was cut in half behind Go Live
  test('a refused TikTok key asks for a new one until another key, or a good start', () async {
    savedTikTok();
    phoneLive.onEvent({'type': 'place', 'name': 'TikTok', 'state': 'failed', 'words': 'x'});
    expect(goSetup.refused, isEmpty, reason: 'a lost connection is not a refused key');
    phoneLive.onEvent({'type': 'place', 'name': 'TikTok', 'state': 'failed', 'words': 'x', 'refused': true});
    expect(goSetup.refused, {'tiktok'});
    goSetup.takeFromPc(fromPc['places']!);
    expect(goSetup.refused, {'tiktok'}, reason: 'the PC still has the old key');
    goSetup.saveKey('tiktok', 'new', 'rtmp://push.example/live');
    expect(goSetup.refused, isEmpty);
    goSetup.setRefused('tiktok');
    phoneLive.onEvent({'type': 'place', 'name': 'TikTok', 'state': 'live', 'words': 'x'});
    expect(goSetup.refused, isEmpty);
    phoneLive.places.clear();
  });

  for (final (size, top, bottom) in const [
    (Size(320, 568), 20.0, 0.0),
    (Size(360, 640), 24.0, 0.0),
    (Size(375, 667), 20.0, 0.0),
    (Size(360, 740), 24.0, 24.0),
    (Size(360, 780), 24.0, 24.0),
    (Size(360, 800), 24.0, 48.0),
    (Size(375, 812), 50.0, 34.0),
    (Size(390, 844), 47.0, 34.0),
    (Size(393, 852), 59.0, 34.0),
    (Size(402, 874), 62.0, 34.0),
    (Size(412, 915), 32.0, 48.0),
    (Size(440, 956), 62.0, 34.0),
  ]) {
    testWidgets(
      'This Phone: the warning and Hold To Go Live stay in sight, ${size.width.round()} x ${size.height.round()}',
      (tester) async {
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
          const MethodChannel('sprigcast/phoneLive'),
          (call) async => call.method == 'status' ? {'battery': 86, 'charging': true, 'heat': 41.0} : null,
        );
        await phoneSetup(phone: true);
        addTearDown(() => goSetup.mode = 'pc');
        final model = await openHome(tester, gardenPc(live: false), size: size, tab: 2);
        tester.view.padding = FakeViewPadding(top: top * 2, bottom: bottom * 2);
        tester.view.viewPadding = tester.view.padding;
        addTearDown(() => appLang.value = 'en');
        for (final lang in ['en', 'es', 'fr']) {
          appLang.value = lang;
          // every word on the page in this language now, not at its next change (the pictures were one behind)
          void again(Element e) {
            e.markNeedsBuild();
            e.visitChildren(again);
          }

          tester.element(find.byType(Home)).visitChildren(again);
          await settle(tester);
          expect(find.textContaining(t('Slow Upload'), findRichText: true), findsOneWidget, reason: lang);
          if (shots != null) {
            await shot(tester, '$shots/readings-${size.width.round()}x${size.height.round()}-$lang.png');
          }
          // the Stream tab may scroll; the warning and the big button sit pinned under it
          for (final source in ['screen', 'camera']) {
            goSetup.setSource(source);
            await settle(tester);
            expect(find.byKey(const Key('goWarning')).hitTestable(), findsOneWidget, reason: '$lang, $source');
            expect(find.byKey(const Key('goHold')).hitTestable(), findsOneWidget, reason: '$lang, $source');
            expect(tester.takeException(), isNull, reason: '$lang, $source');
            // at normal text every part shows whole, nothing half hidden under the warning (Petal, 3247 round 1)
            final page = tester.state<ScrollableState>(
              find.descendant(of: find.byType(StreamTab), matching: find.byType(Scrollable)).first,
            );
            expect(page.position.maxScrollExtent, 0, reason: '$lang, $source: the Stream tab scrolls');
          }
        }
        await closeHome(tester, model);
      },
    );
  }

  for (final size in const [Size(412, 892), Size(320, 568), Size(344, 882), Size(800, 1280), Size(1280, 800)]) {
    testWidgets('Pip\'s tour: a hello and every stop, ${size.width.round()} wide', (tester) async {
      await phoneSetup();
      final model = await openHome(tester, gardenPc(live: size.width < 400), size: size);
      tourWanted.value++;
      await settle(tester);
      expect(find.text("Hi, I'm Pip!"), findsOneWidget);
      if (shots != null) await shot(tester, '$shots/tour-${size.width.round()}-0.png');
      await tester.tap(find.byKey(const Key('tourStart')));
      final stops = tourStops(live: size.width < 400, bot: model.chatBot != null, critters: model.critters.here);
      expect(model.critters.here, isTrue, reason: 'the garden PC has Critter Catch');
      expect(stops.any((s) => s.text.contains('Critter Catch')), isTrue, reason: 'Make It Yours names its row');
      // wide screens put two pages side by side, beside the tab rail
      final column = size.width < Shape.wideFrom ? size.width : (size.width - 140) / 2;
      for (final (i, stop) in stops.indexed) {
        await settle(tester);
        expect(find.text(stop.title), findsOneWidget);
        expect(find.text(stop.text), findsOneWidget, reason: '${stop.title}: the words for this PC');
        if (shots != null) await shot(tester, '$shots/tour-${size.width.round()}-${i + 1}.png');
        final light = tester.state<TourState>(find.byType(Tour)).spot;
        expect(
          light?.width,
          greaterThan(const {'air', 'places', 'nav'}.contains(stop.at) ? 80 : min(column, 500) * 0.8),
          reason: '${stop.title}: the light is on the whole part',
        );
        final bubble = tester.getRect(find.byKey(const Key('tourBubble')));
        expect(bubble.top, greaterThanOrEqualTo(0), reason: stop.title);
        expect(bubble.bottom, lessThanOrEqualTo(size.height), reason: stop.title);
        expect(tester.takeException(), isNull, reason: stop.title);
        await tester.tap(find.byKey(const Key('tourNext')));
      }
      await settle(tester);
      expect(find.byType(Tour), findsNothing);
      await closeHome(tester, model);
    });

    testWidgets('Pip\'s tour for a phone on its own, ${size.width.round()} wide', (tester) async {
      await phoneSetup(phone: true);
      addTearDown(() => goSetup.mode = 'pc');
      FlutterSecureStorage.setMockInitialValues({'firstRunSeen': 'yes', 'whatsNewSeen': whatsNew.first.id});
      tester.view.physicalSize = size * 2;
      tester.view.devicePixelRatio = 2;
      addTearDown(tester.view.reset);
      Canopy.use(true);
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('fit-shot'),
          child: MaterialApp(debugShowCheckedModeBanner: false, theme: Canopy.theme(), home: const GoLivePage()),
        ),
      );
      await settle(tester);
      expect(find.text("Hi, I'm Pip!"), findsOneWidget, reason: 'the first time this page opens');
      if (shots != null) await shot(tester, '$shots/tourphone-${size.width.round()}-0.png');
      await tester.tap(find.byKey(const Key('tourStart')));
      for (final (i, stop) in tourStops(phone: true, tabs: false).indexed) {
        await settle(tester);
        expect(find.text(stop.title), findsOneWidget);
        final light = tester.state<TourState>(find.byType(Tour)).spot;
        expect(light?.width, greaterThan(40), reason: '${stop.title}: the light is on the part');
        final bubble = tester.getRect(find.byKey(const Key('tourBubble')));
        expect(bubble.top, greaterThanOrEqualTo(0), reason: stop.title);
        expect(bubble.bottom, lessThanOrEqualTo(size.height), reason: stop.title);
        expect(bubble.overlaps(light!.deflate(8)), isFalse, reason: '${stop.title}: the words are beside the part');
        if (shots != null) await shot(tester, '$shots/tourphone-${size.width.round()}-${i + 1}.png');
        expect(tester.takeException(), isNull, reason: stop.title);
        await tester.tap(find.byKey(const Key('tourNext')));
      }
      await settle(tester);
      expect(find.byType(Tour), findsNothing);
      expect(await const FirstRunSeen.phone().unseen(), isFalse);
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 6));
    });
  }
}
