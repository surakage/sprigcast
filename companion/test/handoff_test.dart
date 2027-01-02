// Move To This Phone (handoff.dart): the phone waits for the PC's stream to end before it starts, never starts on a
// test run, and the stream stays on the PC when the move is cancelled, refused or the PC doesn't end.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/handoff_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/handoff.dart';
import 'package:sprigcast_companion/golive/handoff_sheet.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup, PhoneLive, goSetup;
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/ui/details_sheet.dart' show StreamDetails;
import 'package:sprigcast_companion/ui/home_tab.dart' show showOnAir;
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/golive/places_page.dart' show PlacesPage;
import 'package:sprigcast_companion/ui/get_ready.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/me_tab.dart' show showStreamFrom;
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

class _Pc {
  final live = ValueNotifier(true);
  final asked = <(String, Map<String, dynamic>, bool)>[];
  Object? refuse;
  Map<String, dynamic> answer = {
    'endsIn': 5,
    'bloom': 'Be Right Back',
    'details': [
      {
        'platform': 'twitch',
        'title': 'Twitch title',
        'tags': ['cozy'],
      },
      {
        'platform': 'youtube',
        'title': 'Moving day',
        'tags': ['sloth', 'live'],
        'description': 'From the phone now',
        'privacy': 'unlisted',
        'videoCategoryId': '20',
      },
    ],
    'dry': false,
    'live': ['twitch', 'youtube'],
  };

  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}, bool held = false]) async {
    asked.add((action, data, held));
    if (refuse != null && action == 'handoff.start') throw refuse!;
    if (action == 'handoff.cancel') return {'canceled': true};
    return {...answer, 'dry': data['dry'] == true};
  }
}

GoSetup _setup({bool youtube = true}) {
  final s = GoSetup();
  s.saveKey('twitch', 'live_123', null);
  s.setOn('twitch', true);
  if (youtube) {
    s.saveKey('youtube', 'abcd-efgh', null);
    s.setOn('youtube', true);
    s.youtubeSignIn = 'refresh'; // the PC's YouTube is unlisted: moving it needs the phone's own sign-in
  }
  return s;
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    GoSetup.testAndroid = true;
  });
  tearDown(() => GoSetup.testAndroid = null);

  Handoff make(_Pc pc, GoSetup s, {Set<String> moving = const {'twitch', 'youtube'}}) =>
      Handoff(ask: pc.ask, pcLive: () => pc.live.value, pc: pc.live, setup: s, moving: moving);

  testWidgets('an unlisted YouTube stream doesn\'t move without the phone\'s YouTube sign-in', (tester) async {
    final pc = _Pc(), s = _setup()..youtubeSignIn = null, h = make(pc, s);
    await h.start();
    expect(h.step, HandoffStep.failed);
    expect(pc.asked.map((a) => a.$1), ['handoff.start', 'handoff.cancel']);
    expect(pc.live.value, isTrue, reason: 'the PC stays live');
  });

  testWidgets('the phone starts only once the PC has ended, with YouTube\'s details kept', (tester) async {
    final pc = _Pc(), s = _setup(), h = make(pc, s);
    await h.start();
    expect(pc.asked.single.$1, 'handoff.start');
    expect(pc.asked.single.$3, isTrue, reason: 'sent held');
    expect(pc.asked.single.$2.containsKey('dry'), isFalse);
    expect(h.step, HandoffStep.countdown);
    expect(h.left, 5);
    expect(s.title, 'Moving day');
    expect(s.ytTags, ['sloth', 'live']);
    expect(s.ytPrivacy, 'unlisted');
    expect(s.ytCategory, '20');
    await tester.pump(const Duration(seconds: 3));
    expect(h.left, 2);
    expect(h.step, HandoffStep.countdown);
    await tester.pump(const Duration(seconds: 2));
    expect(h.step, HandoffStep.waiting, reason: 'the countdown ran out but the PC is still live');
    pc.live.value = false;
    expect(h.step, HandoffStep.goLive);
    h.dispose();
  });

  testWidgets('the PC ending before the countdown runs out starts the phone at once', (tester) async {
    final pc = _Pc(), h = make(pc, _setup());
    await h.start();
    await tester.pump(const Duration(seconds: 1));
    pc.live.value = false;
    expect(h.step, HandoffStep.goLive);
    await tester.pump(const Duration(seconds: 30));
    expect(h.step, HandoffStep.goLive);
    h.dispose();
  });

  testWidgets('a PC that never ends: nothing starts on the phone', (tester) async {
    final pc = _Pc(), h = make(pc, _setup());
    await h.start();
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(seconds: 21));
    expect(h.step, HandoffStep.failed);
    // (the test's own screen is tablet-sized)
    expect(h.problem, t('Your PC is still live, so this tablet didn\'t start.'));
    pc.live.value = false; // too late: still nothing
    expect(h.step, HandoffStep.failed);
    h.dispose();
  });

  testWidgets('Cancel tells the PC, and the stream stays there', (tester) async {
    final pc = _Pc(), h = make(pc, _setup());
    await h.start();
    await tester.pump(const Duration(seconds: 2));
    await h.cancel();
    expect(pc.asked.map((a) => a.$1), ['handoff.start', 'handoff.cancel']);
    expect(h.step, HandoffStep.cancelled);
    pc.live.value = false;
    await tester.pump(const Duration(seconds: 10));
    expect(h.step, HandoffStep.cancelled);
    h.dispose();
  });

  testWidgets('a test run asks dry, ends on its own and never starts the phone', (tester) async {
    final pc = _Pc(), h = make(pc, _setup());
    await h.start(practice: true);
    expect(pc.asked.single.$2, {'dry': true});
    pc.live.value = false; // even if the PC were to end
    expect(h.step, HandoffStep.countdown);
    await tester.pump(const Duration(seconds: 5));
    expect(h.step, HandoffStep.practiceDone);
    h.dispose();
  });

  testWidgets('the PC saying no: nothing moves', (tester) async {
    final pc = _Pc()..refuse = ApiError('not_allowed', 'Not live.');
    final h = make(pc, _setup());
    await h.start();
    expect(h.step, HandoffStep.failed);
    expect(h.problem, contains('Not live.'));
    h.dispose();
  });

  testWidgets('YouTube\'s details are kept only when this phone streams to YouTube', (tester) async {
    final pc = _Pc(), s = _setup(youtube: false), h = make(pc, s);
    await h.start();
    expect(s.title, '');
    expect(Handoff.keep(s, pc.answer['details'] as List), 0);
    h.dispose();
  });

  testWidgets('no keys on the phone: nothing is asked', (tester) async {
    final pc = _Pc(), h = make(pc, GoSetup());
    await h.start();
    expect(pc.asked, isEmpty);
    expect(h.step, HandoffStep.failed);
    h.dispose();
  });

  testWidgets('the PC live on Twitch only: the phone goes live on Twitch only, though it has a YouTube key', (
    tester,
  ) async {
    // Dew's hand-off test 2027-01-01: the phone went live on every place it had a key for
    final pc = _Pc(), s = _setup(), h = make(pc, s, moving: {'twitch'});
    expect(h.places.map((p) => p.id), ['twitch']);
    await h.start();
    expect(s.picked.map((p) => p.id), ['twitch']);
    await tester.pump(const Duration(seconds: 6));
    pc.live.value = false;
    await tester.pump();
    expect(h.step, HandoffStep.goLive);
    expect(s.picked.map((p) => p.id), ['twitch'], reason: 'checked again right before the start');
    h.dispose();
  });

  testWidgets('a PC that doesn\'t say where it is live (older): nothing starts, the stream stays there', (
    tester,
  ) async {
    final pc = _Pc()..answer.remove('live');
    final s = _setup(), h = make(pc, s);
    await h.start();
    expect(h.step, HandoffStep.failed);
    expect(pc.asked.map((a) => a.$1), ['handoff.start', 'handoff.cancel']);
    h.dispose();
  });

  testWidgets('the PC says Twitch only: YouTube stays off though the phone was told both', (tester) async {
    final pc = _Pc()..answer['live'] = ['twitch'];
    final s = _setup(), h = make(pc, s);
    await h.start();
    expect(h.places.map((p) => p.id), ['twitch']);
    await tester.pump(const Duration(seconds: 6));
    pc.live.value = false;
    await tester.pump();
    expect(h.step, HandoffStep.goLive);
    expect(s.picked.map((p) => p.id), ['twitch']);
    h.dispose();
  });

  testWidgets('the PC on Twitch Test Only: the phone goes Test Only too, and never turns its own off', (tester) async {
    // Dew, 2027-01-01: a hidden PC stream must never move here in public; going public needs the user
    for (final (pcTest, phoneTest, after) in [(true, false, true), (false, true, true), (false, false, false)]) {
      final pc = _Pc()..answer['twitchTest'] = pcTest;
      final s = _setup()..setTwitchTest(phoneTest), h = make(pc, s);
      await h.start();
      expect(s.twitchTest, after, reason: 'PC $pcTest, phone $phoneTest');
      expect(s.keyToSend('twitch').contains('bandwidthtest'), after);
      h.dispose();
    }
    // an older PC doesn't say: the phone's own switch stands
    final pc = _Pc(), s = _setup()..setTwitchTest(true), h = make(pc, s);
    await h.start();
    expect(s.twitchTest, isTrue);
    h.dispose();
  });

  testWidgets('waiting: the phone asks the PC, so a link that died quietly still starts or says why', (tester) async {
    // Dew's run C, 2027-01-01: the PC ended, the phone never heard and said Nothing Moved
    for (final (answer, step) in [(false, HandoffStep.goLive), (null, HandoffStep.failed)]) {
      final pc = _Pc(), s = _setup();
      final h = Handoff(
        ask: pc.ask,
        pcLive: () => pc.live.value,
        pc: pc.live,
        setup: s,
        moving: {'twitch', 'youtube'},
        check: () async => answer,
      );
      await h.start();
      await tester.pump(const Duration(seconds: 6)); // the countdown, then waiting
      for (var i = 0; i < 12; i++) {
        await tester.pump(const Duration(seconds: 2));
      }
      expect(h.step, step, reason: 'the PC answers $answer');
      if (answer == null) expect(h.problem, contains('May Be Off'));
      h.dispose();
    }
  });

  testWidgets('the PC live nowhere the phone has a key: nothing is asked', (tester) async {
    final pc = _Pc(), h = make(pc, _setup(), moving: {'kick'});
    await h.start();
    expect(pc.asked, isEmpty);
    expect(h.step, HandoffStep.failed);
    h.dispose();
  });

  // ---------------------------------------------------------------- on screen (Petal)

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 80));
    }
  }

  late FakeSprigCast lastPc;

  Future<CompanionModel> open(
    WidgetTester tester, {
    required Size size,
    required String lang,
    required bool dark,
  }) async {
    FlutterSecureStorage.setMockInitialValues({'whatsNewSeen': whatsNew.first.id, 'firstRunSeen': 'yes'});
    for (final call in ['toggle', 'isEnabled']) {
      tester.binding.defaultBinaryMessenger.setMockMessageHandler(
        'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.$call',
        (_) async => const StandardMessageCodec().encodeMessage(<Object?>[false]),
      );
    }
    look.value = dark ? 'dark' : 'light';
    Canopy.use(dark);
    addTearDown(() => Canopy.use(true));
    appLang.value = lang;
    addTearDown(() => appLang.value = 'en');
    tester.view.physicalSize = size * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    goSetup.setMode('pc');
    final pc = FakeSprigCast()
      ..answers['app.info'] = {
        'features': ['phone.handoff', 'phone.streamKeys', 'phone.anywhere'],
      }
      ..answers['stream.status'] = {
        'on': true,
        'seconds': 3725,
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live', 'on': true},
          {'place': 'out-2', 'name': 'Kick', 'service': 'kick', 'state': 'live', 'on': true},
          {'place': 'out-3', 'name': 'TikTok', 'service': 'tiktok', 'state': 'live', 'on': true},
          // every place is listed, switched off or not (the PC's stream.status): an off one never moves
          {'place': 'out-4', 'name': 'YouTube', 'service': 'youtube', 'state': 'stopped', 'on': false},
        ],
      };
    lastPc = pc;
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.pumpWidget(
      RepaintBoundary(
        key: const ValueKey('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          locale: Locale(lang),
          supportedLocales: const [Locale('en'), Locale('es'), Locale('fr')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          home: Home(model: model, onForget: () {}),
        ),
      ),
    );
    await tester.runAsync(() async => model.client.connect());
    await settle(tester);
    return model;
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/handoff-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('tablet-dark-en', const Size(800, 1280), 'en', true),
  ]) {
    testWidgets('Move to Phone on screen ($name)', (tester) async {
      final model = await open(tester, size: size, lang: lang, dark: dark);
      expect(model.live, isTrue);
      expect(canHandOff(model), isTrue);
      final big = name.startsWith('tablet'); // a tablet never calls itself a phone
      final s = _setup(), pc = _Pc();
      final ctx = tester.element(find.byType(Home));
      final nav = Navigator.of(ctx);

      // the Stream tab offers it among its options while the PC is live, over Hold To End Stream
      showOnAir(ctx, model);
      await settle(tester);
      expect(find.byKey(const Key('optMove')), findsOneWidget);
      expect(find.byKey(const Key('endHold')), findsOneWidget);
      await shot(tester, 'on-air-$name');

      // every place live on the PC; one that can't move says why
      final titles = Titles((action, [data = const {}]) async => <String, dynamic>{})
        ..read['twitch'] = StreamDetails({
          'title': 'Cozy Sunday Stream',
          'category': {'id': '1', 'name': 'Just Chatting'},
        });
      showHandoff(ctx, model, setup: s, titles: titles);
      await settle(tester);
      expect(find.byKey(const Key('handoffHold')), findsOneWidget);
      expect(find.byKey(const Key('handoffPlace-twitch')), findsOneWidget);
      expect(find.byKey(const Key('handoffPlace-kick')), findsOneWidget);
      expect(find.text(big ? t('No stream key on this tablet') : t('No stream key on this phone')), findsOneWidget);
      expect(find.text(big ? t('Can\'t move to a tablet yet') : t('Can\'t move to a phone yet')), findsOneWidget);
      expect(find.byKey(const Key('handoffPlace-youtube')), findsNothing, reason: 'not live on the PC: no new stream');
      expect(find.byKey(const Key('handoffEnding')), findsOneWidget);
      // Kick has no key here: the PC can send it right from this sheet (home link only)
      expect(find.byKey(const Key('handoffKeys')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'ready-$name');
      nav.pop();
      await settle(tester);

      // no keys on this phone
      showHandoff(ctx, model, setup: GoSetup(), titles: titles);
      await settle(tester);
      expect(find.byKey(const Key('handoffHold')), findsNothing);
      expect(find.text(t('Send Your Keys First')), findsOneWidget);
      expect(find.byKey(const Key('handoffPlace-twitch')), findsNothing);
      expect(find.byKey(const Key('handoffKeys')), findsOneWidget);
      await shot(tester, 'no-keys-$name');
      nav.pop();
      await settle(tester);

      Future<Handoff> page({bool practice = false, PhoneLive? live, Set<String>? moving}) async {
        final h = moving == null ? make(pc, s) : make(pc, s, moving: moving);
        nav.push(
          MaterialPageRoute<void>(
            builder: (_) => HandoffPage(
              model: model,
              handoff: h,
              setup: s,
              live: live,
              start: false,
              stand: const ColoredBox(color: Color(0xFF3A6B8C)),
            ),
          ),
        );
        await settle(tester);
        await h.start(practice: practice);
        await settle(tester);
        return h;
      }

      // moving: the picture with the count over it, one button back to the PC, no swipe away
      await page();
      expect(find.byKey(const Key('handoffCount')), findsOneWidget);
      expect(find.byKey(const Key('handoffWhere')), findsOneWidget);
      expect(find.byKey(const Key('handoffCancel')), findsOneWidget);
      expect(find.text(t('Cancel')), findsNothing);
      expect(tester.takeException(), isNull);
      await shot(tester, 'countdown-$name');
      await nav.maybePop();
      await settle(tester);
      expect(find.byKey(const Key('handoffMoving')), findsOneWidget, reason: 'a running move stays on screen');
      await tester.pump(const Duration(seconds: 5));
      await settle(tester);
      await shot(tester, 'waiting-$name');
      await tester.pump(const Duration(seconds: 21));
      await settle(tester);
      expect(find.text(t('Nothing Moved')), findsOneWidget);
      await shot(tester, 'failed-$name');
      await tester.tap(find.byKey(const Key('handoffClose')));
      await settle(tester);

      // the PC's YouTube is unlisted and this phone isn't signed in to YouTube: nothing moves, and it says why
      s.youtubeSignIn = null;
      await page();
      expect(find.text(t('Nothing Moved')), findsOneWidget);
      expect(find.textContaining(t('Unlisted').replaceAll(' ', '\u00a0')), findsOneWidget);
      expect(find.byKey(const Key('handoffYoutubeSignIn')), findsOneWidget, reason: 'the same sign-in as Places');
      expect(tester.takeException(), isNull);
      await shot(tester, 'youtube-unlisted-$name');
      await tester.tap(find.byKey(const Key('handoffClose')));
      await settle(tester);
      s.youtubeSignIn = 'refresh';

      // the longest countdown line: three places, YouTube unlisted
      s.saveKey('kick', 'sk_1', null);
      s.setOn('kick', true);
      pc.answer = {
        ...pc.answer,
        'live': ['twitch', 'youtube', 'kick'],
      };
      await page(moving: {'twitch', 'youtube', 'kick'});
      expect(find.byKey(const Key('handoffWhere')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'countdown-three-$name');
      await nav.maybePop();
      await tester.pump(const Duration(seconds: 30));
      await settle(tester);
      if (find.byKey(const Key('handoffClose')).evaluate().isNotEmpty) {
        await tester.tap(find.byKey(const Key('handoffClose')));
        await settle(tester);
      }
      pc.answer = {
        ...pc.answer,
        'live': ['twitch', 'youtube'],
      };
      s.saveKey('kick', '', null);
      s.setOn('kick', false);

      // a test run, done
      await page(practice: true);
      await tester.pump(const Duration(seconds: 5));
      await settle(tester);
      expect(find.text(t('Test Run Done')), findsOneWidget);
      await shot(tester, 'test-run-done-$name');
      await tester.tap(find.byKey(const Key('handoffClose')));
      await settle(tester);

      // the PC ended but this phone can't start: the stream is off, and Try Again
      const ch = MethodChannel('test/handoff-live');
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        ch,
        (call) async => call.method == 'allow' ? {'camera': false, 'mic': true} : null,
      );
      await page(live: PhoneLive(channel: ch));
      pc.live.value = false;
      await settle(tester);
      await settle(tester);
      expect(find.text(t('Your Stream Is Off')), findsOneWidget);
      expect(find.byKey(const Key('handoffAgain')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'stream-off-$name');
      await tester.tap(find.byKey(const Key('handoffClose')));
      await settle(tester);
      pc.live.value = true;
      goSetup.setMode('pc');

      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 20));
    });
  }

  // Getting the keys from the PC, made easier after the hand-off test (user 2027-01-01): Get Ready after pairing,
  // My PC always reachable while the PC is live, the button in My PC mode, and a PC place turned on only on a yes.
  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
    ('375-dark-es', const Size(375, 667), 'es', true),
    ('tablet-dark-en', const Size(800, 1280), 'en', true),
  ]) {
    testWidgets('easier keys from the PC ($name)', (tester) async {
      final model = await open(tester, size: size, lang: lang, dark: dark);
      final pc = lastPc
        ..answers['phone.streamKeys'] = {
          'places': [
            {'service': 'twitch', 'key': 'live_abc123'},
            {'service': 'kick', 'key': 'sk_abc123'},
          ],
        };
      final ctx = tester.element(find.byType(Home));
      final nav = Navigator.of(ctx);
      for (final p in ['twitch', 'youtube', 'kick']) {
        goSetup.saveKey(p, '', null);
      }

      // This Phone Only while the PC is live: My PC can still be picked (only a live phone holds it)
      goSetup.setMode('phone');
      await settle(tester);
      showStreamFrom(ctx, model);
      await settle(tester);
      await tester.tap(find.byKey(const Key('from-pc')));
      await settle(tester);
      expect(goSetup.mode, 'pc');
      nav.pop();
      await settle(tester);

      // My PC while the PC is live: This Phone Only offers to move the stream here instead of being locked
      showStreamFrom(ctx, model);
      await settle(tester);
      expect(find.text(t('Your PC is live: this moves the stream here.')), findsOneWidget);
      await shot(tester, 'stream-from-live-$name');
      await tester.tap(find.byKey(const Key('from-phone')));
      await settle(tester);
      expect(find.byKey(const Key('handoffReady')), findsOneWidget);
      expect(goSetup.mode, 'pc', reason: 'nothing switched until the move itself');
      nav.pop();
      await settle(tester);

      // Get Ready: Control From Anywhere's state and where it's switched on, and the keys in one tap
      nav.push(MaterialPageRoute<void>(builder: (_) => GetReadyPage(model: model)));
      await settle(tester);
      expect(getReadyHelps(model), isTrue);
      expect(find.byKey(const Key('readyAnywhere')), findsOneWidget);
      expect(find.byKey(const Key('readyAnywhereOn')), findsOneWidget, reason: 'at home: Turn On asks the PC');
      expect(find.byKey(const Key('readyKeysFromPc')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'get-ready-$name');
      await tester.tap(find.byKey(const Key('readyKeysFromPc')));
      await settle(tester);
      expect(pc.got.where((a) => a['do'] == 'phone.streamKeys'), isNotEmpty);
      expect(goSetup.keys.keys, containsAll(['twitch', 'kick']));
      expect(find.text('Twitch, Kick'), findsOneWidget);
      // keys in: the big button becomes a quiet Get Again on the row, and no note covers Done (Petal)
      expect(find.byKey(const Key('readyKeysFromPc')), findsNothing);
      expect(find.byKey(const Key('readyKeysAgain')), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
      expect(tester.takeException(), isNull);
      await shot(tester, 'get-ready-keys-$name');
      await tester.tap(find.byKey(const Key('getReadyDone')));
      await settle(tester);
      for (final p in ['twitch', 'kick']) {
        goSetup.saveKey(p, '', null);
      }

      // Places in My PC mode offers the keys too; turning a place on asks first (not while live)
      pc.answers['places.list'] = {
        'places': [
          {'id': 'p1', 'service': 'twitch', 'name': 'Twitch', 'on': true},
          {'id': 'p2', 'service': 'youtube', 'name': 'YouTube', 'on': false},
        ],
      };
      pc.answers['stream.status'] = {'on': false, 'places': const []};
      pc.event('stream.changed', const {});
      await settle(tester);
      expect(model.live, isFalse);
      nav.push(MaterialPageRoute<void>(builder: (_) => PlacesPage(model: model)));
      await settle(tester);
      expect(find.byKey(const Key('keysFromPc')), findsOneWidget);
      await tester.tap(
        find.descendant(of: find.byKey(const Key('place-p2')), matching: find.byType(GestureDetector)).last,
      );
      await settle(tester);
      expect(find.byKey(const Key('placeOnYes')), findsOneWidget);
      expect(pc.got.where((a) => a['do'] == 'place.set'), isEmpty, reason: 'nothing turned on before the yes');
      expect(tester.takeException(), isNull);
      await shot(tester, 'place-on-ask-$name');
      await tester.tap(find.byKey(const Key('placeOnYes')));
      await settle(tester);
      expect(pc.got.where((a) => a['do'] == 'place.set'), isNotEmpty);

      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 20));
    });
  }
}
