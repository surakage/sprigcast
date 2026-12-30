// What the app opens on: the start screen on a new phone, and a phone set up to stream by itself comes back to its own
// Go Live page (it used to ask again every time).
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart' show Pairing;
import 'package:sprigcast_companion/golive/live_screens.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/main.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/pair_screen.dart';
import 'package:sprigcast_companion/ui/splash.dart';
import 'package:sprigcast_companion/ui/theme.dart';

class NoPc implements PairingStore {
  @override
  Future<Pairing?> load() async => null;
  @override
  Future<void> save(Pairing pairing) async {}
  @override
  Future<void> forget() async {}
  @override
  Future<String?> look() async => 'dark';
  @override
  Future<void> keepLook(String value) async {}
}

class LinkedPc extends NoPc {
  bool forgotten = false;
  @override
  Future<Pairing?> load() async => const Pairing(host: '127.0.0.1', port: 9, key: 'k');
  @override
  Future<void> forget() async => forgotten = true;
}

void main() {
  Future<void> open(WidgetTester tester, Map<String, String> saved, {PairingStore? store, bool logos = false}) async {
    FlutterSecureStorage.setMockInitialValues({'firstRunSeenPhone': 'yes', ...saved});
    GoSetup.testAndroid = true;
    addTearDown(() => GoSetup.testAndroid = null);
    tester.view.physicalSize = const Size(412, 892);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('sprigcast/phoneLive'),
      (_) async => null,
    );
    Canopy.use(true);
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        builder: logos ? (_, child) => Splash(child: child!) : null,
        home: Root(store: store ?? NoPc()),
      ),
    );
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Future<void> close(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 10));
  }

  const ready = {'golive.key.twitch': 'k', 'golive.on.twitch': 'on'};

  testWidgets('a new phone asks I Stream or I Watch, and both can go back', (tester) async {
    await open(tester, {});
    expect(find.byType(PairScreen), findsNothing);
    await tester.tap(find.byKey(const Key('iWatch')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byKey(const Key('watch-twitch')), findsOneWidget);
    await tester.tap(find.byKey(const Key('watchBack')));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byKey(const Key('iStream')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byType(PairScreen), findsOneWidget);
    await tester.tap(find.byKey(const Key('pairBack')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byKey(const Key('iStream')), findsOneWidget);
    await close(tester);
  });

  testWidgets('I Stream: every way to start is one tap away', (tester) async {
    await open(tester, {});
    await tester.tap(find.byKey(const Key('iStream')));
    await tester.pump(const Duration(milliseconds: 100));
    for (final k in ['withPc', 'withPcType', 'goLiveOnPhone', 'joinAsGuest']) {
      expect(find.byKey(Key(k)), findsOneWidget, reason: k);
    }
    await close(tester);
  });

  testWidgets('the PC forgets this phone: back to the start screen, saying so, with no error', (tester) async {
    final store = LinkedPc();
    await open(tester, {}, store: store);
    final m = tester.widget<Home>(find.byType(Home)).model;
    // the link was thrown away while it was still telling its listeners (iPhone log, 2026-12-12: RangeError)
    m.client
      ..key = null
      ..connect();
    await tester.pump();
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(store.forgotten, isTrue);
    expect(find.byType(PairScreen), findsOneWidget);
    expect(find.textContaining('This phone was removed in SprigCast'), findsOneWidget);
    await close(tester);
  });

  testWidgets('a PC that is live leaves the opening logos their time; a tap still skips them', (tester) async {
    await open(tester, {}, store: LinkedPc(), logos: true);
    final m = tester.widget<Home>(find.byType(Home, skipOffstage: false)).model;
    m
      ..liveSince = DateTime.now()
      ..notifyListeners(); // the 24/7 stream: linked and live a tenth of a second in (iPhone, 2026-12-30)
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('SlothBloom'), findsOneWidget);
    await tester.tap(find.byKey(const Key('splash')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pump();
    expect(find.byKey(const Key('splash')), findsNothing);
    await close(tester);
  });

  testWidgets('set up to stream by itself: opens on its own page', (tester) async {
    await open(tester, {...ready, 'golive.mode': 'phone'});
    expect(find.byType(GoLivePage), findsOneWidget);
    expect(find.byType(PairScreen), findsNothing);
    await close(tester);
  });

  testWidgets('places from before: one tap opens the page, and it is kept', (tester) async {
    await open(tester, ready);
    await tester.tap(find.byKey(const Key('iStream')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byType(PairScreen), findsOneWidget);
    await tester.tap(find.byKey(const Key('goLiveOnPhone')));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byType(GoLivePage), findsOneWidget);
    expect(goSetup.mode, 'phone');
    await close(tester);
  });
}
