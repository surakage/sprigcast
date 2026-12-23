// Found reading the whole app through again on 2026-12-23: a deleted Deck page that came back, the wrong reason for a
// PC that doesn't answer, details filed under the wrong place, a sign-in port left busy, and a link that waited out its
// pause after the phone changed networks.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/finder.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_slot.dart';
import 'package:sprigcast_companion/deck/deck.dart';
import 'package:sprigcast_companion/golive/places_page.dart';
import 'package:sprigcast_companion/golive/sign_in.dart';
import 'package:sprigcast_companion/guest/guest_call.dart';
import 'package:sprigcast_companion/ui/deck_tab.dart';
import 'package:sprigcast_companion/ui/details_sheet.dart';
import 'package:sprigcast_companion/ui/guest_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'fake_sprigcast.dart';

/// A PC's address that refuses at once, or never answers.
class DeadSocket with StreamChannelMixin<dynamic> implements WebSocketChannel {
  DeadSocket({required bool refuses}) {
    if (!refuses) return;
    _ready.completeError(Exception('Connection refused'));
    Timer.run(_in.close);
  }
  final _in = StreamController<dynamic>();
  final _ready = Completer<void>();
  @override
  Future<void> get ready => _ready.future;
  @override
  Stream<dynamic> get stream => _in.stream;
  @override
  WebSocketSink get sink => _Sink();
  @override
  int? get closeCode => null;
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class _Sink implements WebSocketSink {
  @override
  Future<void> close([int? code, String? reason]) async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class CountingKeeper extends CameraKeeper {
  CountingKeeper(this.saved);
  final CameraLink saved;
  final saves = <Map<String, String>>[];
  @override
  Future<CameraLink?> load() async => saved;
  @override
  Future<void> save(CameraLink link) async => saves.add(link.toMap());
}

const find_ = MethodChannel('sprigcast/find');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 6; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 80));
    }
  }

  CompanionModel modelOf(FakeSprigCast pc) => CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
  );

  testWidgets('deleting the last Deck page keeps it deleted', (tester) async {
    tester.view.physicalSize = const Size(915, 412);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    const keeper = DeckKeeper();
    await tester.runAsync(
      () => keeper.save([
        DeckPage('One', [DeckKey(KeyKind.live)]),
        DeckPage('Two', const []),
      ]),
    );
    final model = modelOf(FakeSprigCast());
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(body: DeckTab(model: model)),
      ),
    );
    await settle(tester);
    await tester.fling(find.byType(PageView), const Offset(-500, 0), 2000);
    await tester.pumpAndSettle();
    expect(deckTitle.value?.text, 'Two');
    deckTitle.value!.onTap!();
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete Page'));
    await tester.pumpAndSettle();
    await settle(tester);
    expect(tester.takeException(), isNull);
    final kept = await tester.runAsync(keeper.load);
    expect(kept!.map((p) => p.name), ['One']);
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 5));
  });

  testWidgets('a PC that never answers is not called closed because the USB cable was refused', (tester) async {
    final client =
        SprigCastClient(
            host: '192.168.1.20',
            port: 4455,
            key: 'k',
            events: const [],
            socket: (uri) => DeadSocket(refuses: uri.host == SprigCastClient.usbHost),
          )
          ..usbFirst = true
          ..nearPc = ((_) async => false)
          ..homeNetwork = (() async => true);
    client.connect();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(seconds: 11));
    await tester.pump(const Duration(milliseconds: 100));
    expect(client.why, Why.elsewhere);
    client.close();
  });

  testWidgets('a changed network tries the PC again at once', (tester) async {
    final asked = <MethodCall>[];
    messenger.setMockMethodCallHandler(find_, (call) async {
      asked.add(call);
      return null;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(find_, null));
    var tries = 0;
    final pc = FakeSprigCast();
    var up = false;
    final client = SprigCastClient(
      host: 'pc',
      port: 4455,
      key: 'k',
      events: const [],
      socket: (uri) {
        tries++;
        return up ? pc.connect(uri) : DeadSocket(refuses: true);
      },
    )..homeNetwork = (() async => up);
    final model = CompanionModel(client);
    expect(asked.single.method, 'watch');
    expect(asked.single.arguments, {'on': true});
    client.start();
    await tester.pump(const Duration(milliseconds: 50));
    expect(client.state, Link.needsWifi);
    expect(tries, 0);
    up = true;
    await messenger.handlePlatformMessage(
      'sprigcast/find',
      const StandardMethodCodec().encodeMethodCall(const MethodCall('network', {'online': true})),
      (_) {},
    );
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pump(const Duration(milliseconds: 50));
    expect(client.state, Link.connected); // not 20 s later
    model.dispose();
    expect(asked.last.method, 'watch');
    expect(asked.last.arguments, {'on': false});
    await tester.pump(const Duration(seconds: 20));
  });

  test('looking for the PC tells the phone which one, so it can answer early', () async {
    MethodCall? asked;
    messenger.setMockMethodCallHandler(find_, (call) async {
      asked = call;
      return [
        {
          'host': '192.168.1.9',
          'port': 4455,
          'txt': {'id': 'abc'},
        },
      ];
    });
    addTearDown(() => messenger.setMockMethodCallHandler(find_, null));
    expect((await const PcFinder().find('abc'))?.host, '192.168.1.9');
    expect(asked!.arguments, {'timeoutMs': 3000, 'id': 'abc'});
  });

  test("a sender's news writes the camera link only when it changed", () async {
    final link = CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/abcdef'), key: 'k');
    final keeper = CountingKeeper(link);
    final slot = CameraSlot(screen: false, keeper: keeper);
    await Future<void>.delayed(const Duration(milliseconds: 10));
    final sender = slot.sender!;
    for (var i = 0; i < 5; i++) {
      // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
      sender.notifyListeners();
    }
    expect(keeper.saves, isEmpty);
    link.fingerprint = 'ff' * 32;
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    sender.notifyListeners();
    // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
    sender.notifyListeners();
    expect(keeper.saves.single['fingerprint'], 'ff' * 32);
    slot.dispose();
  });

  testWidgets('details saved while another place is picked stay with their own place', (tester) async {
    tester.view.physicalSize = const Size(412, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final saving = Completer<Map<String, dynamic>>();
    Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}]) async =>
        action == 'details.set' ? saving.future : {'title': 'On ${data['platform']}', 'canCategory': true};
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(
          body: SingleChildScrollView(
            child: DetailsSheet(ask: ask, platforms: const [('twitch', 'Twitch'), ('kick', 'Kick')]),
          ),
        ),
      ),
    );
    await tester.pump();
    final s = tester.state<DetailsSheetState>(find.byType(DetailsSheet));
    await tester.enterText(find.byType(TextField).first, 'New title');
    await tester.tap(find.text('Save to Twitch'));
    await tester.pump();
    await tester.tap(find.bySemanticsLabel('Kick').first);
    await tester.pump();
    saving.complete({'title': 'New title'});
    await tester.pump();
    await tester.pump();
    expect(s.loaded['twitch']!.raw['title'], 'New title');
    expect(s.loaded['kick']!.raw['title'], 'On kick');
    expect(s.result?.words, contains('Twitch'));
    await tester.pump(const Duration(seconds: 5));
  });

  test('a sign-in page that could not open lets its port go', () async {
    late int port;
    final run = KeySignIn(open: (_) async => throw SignInProblem('no browser'));
    await expectLater(
      run.loopbackForTest((redirect, c, s) {
        port = Uri.parse(redirect).port;
        return Uri.parse('https://example.invalid/auth');
      }),
      throwsA(isA<SignInProblem>()),
    );
    final again = KeySignIn(open: (_) async {});
    final done = again.loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth'), port: port);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    again.cancel(); // it waited for the page, so the port was free
    await expectLater(done, throwsA(isA<SignInProblem>().having((e) => '$e', 'words', isNot(contains('busy')))));
  });

  testWidgets('one guest link opens one call, however often the camera reads it', (tester) async {
    var calls = 0;
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: GuestScreen(
          camera: false,
          makeCall: (room) {
            calls++;
            return GuestCall(room);
          },
        ),
      ),
    );
    final box = tester.widget<TextField>(find.byType(TextField).first);
    box.onSubmitted!('https://guest.slothbloom.com/g/AbCdEfGh12345678');
    box.onSubmitted!('https://guest.slothbloom.com/g/AbCdEfGh12345678');
    expect(calls, 1);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets("another PC's places are not shown as this one's", (tester) async {
    addTearDown(pcPlaces.clear);
    final a = FakeSprigCast()
      ..answers['places.list'] = {
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'on': true},
        ],
      };
    final first = modelOf(a), second = modelOf(FakeSprigCast());
    await tester.runAsync(() async {
      first.client.connect();
      second.client.connect();
    });
    await settle(tester);
    await tester.runAsync(() => pcPlaces.load(first));
    expect(pcPlaces.missing(first), isFalse);
    expect(pcPlaces.missing(second), isTrue);
    await tester.runAsync(() => pcPlaces.load(second));
    expect(pcPlaces.list, isEmpty);
    first.dispose();
    second.dispose();
    await tester.pump(const Duration(seconds: 20));
  });
}
