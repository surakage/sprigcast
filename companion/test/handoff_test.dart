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
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup, goSetup;
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/main.dart' show look;
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/kit.dart' show showKitSheet;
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
  };

  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}, bool held = false]) async {
    asked.add((action, data, held));
    if (refuse != null && action == 'handoff.start') throw refuse!;
    if (action == 'handoff.cancel') return {'cancelled': true};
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

  Handoff make(_Pc pc, GoSetup s) => Handoff(ask: pc.ask, pcLive: () => pc.live.value, pc: pc.live, setup: s);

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
    expect(h.problem, t('Your PC is still live, so this phone didn\'t start.'));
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
    expect(h.step, HandoffStep.ready);
    h.dispose();
  });

  // ---------------------------------------------------------------- on screen (Petal)

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 25)));
      await tester.pump(const Duration(milliseconds: 80));
    }
  }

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
        'features': ['phone.handoff'],
      }
      ..answers['stream.status'] = {
        'on': true,
        'seconds': 3725,
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
        ],
      };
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
    testWidgets('Move To This Phone on screen ($name)', (tester) async {
      final model = await open(tester, size: size, lang: lang, dark: dark);
      expect(model.live, isTrue);
      expect(canHandOff(model), isTrue);
      final s = _setup(), pc = _Pc();
      final h = make(pc, s);
      final ctx = tester.element(find.byType(Home));
      // the On Air sheet offers it
      showHandoff(ctx, model, setup: s);
      await settle(tester);
      expect(find.byKey(const Key('handoffHold')), findsOneWidget);
      expect(find.byKey(const Key('handoffPlace-twitch')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'ready-$name');
      Navigator.of(ctx).pop();
      await settle(tester);

      // no keys on this phone
      showHandoff(ctx, model, setup: GoSetup());
      await settle(tester);
      expect(find.byKey(const Key('handoffHold')), findsNothing);
      await shot(tester, 'no-keys-$name');
      Navigator.of(ctx).pop();
      await settle(tester);

      // moving: the countdown with Stay Live On My PC
      showKitSheetFor(ctx, model, s, h);
      await settle(tester);
      await h.start();
      await settle(tester);
      expect(find.byKey(const Key('handoffCancel')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'countdown-$name');
      await tester.pump(const Duration(seconds: 5));
      await settle(tester);
      await shot(tester, 'waiting-$name');
      await tester.pump(const Duration(seconds: 21));
      await settle(tester);
      expect(find.text(t('Nothing Moved')), findsOneWidget);
      await shot(tester, 'failed-$name');
      Navigator.of(ctx).pop();
      await settle(tester);

      // a test run, done
      final h2 = make(pc, s);
      showKitSheetFor(ctx, model, s, h2);
      await settle(tester);
      await h2.start(practice: true);
      await tester.pump(const Duration(seconds: 5));
      await settle(tester);
      expect(find.text(t('Test Run Done')), findsOneWidget);
      await shot(tester, 'test-run-done-$name');
      Navigator.of(ctx).pop();
      await settle(tester);

      h.dispose();
      h2.dispose();
      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 20));
    });
  }
}

void showKitSheetFor(BuildContext ctx, CompanionModel m, GoSetup s, Handoff h) =>
    showKitSheet<void>(ctx, (_) => HandoffSheet(model: m, setup: s, handoff: h));
