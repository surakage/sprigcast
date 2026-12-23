// Camera From Anywhere: the room and pass worked out from the leaf's secret (same as SprigCast's side), the call into
// this phone's own guest room (pass, no Let In, waiting words), the model keeping the secret in step with
// phone.cameras, and the Camera tab's switch at home and Send From Anywhere button away.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/away_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart' show RTCIceConnectionState;
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_slot.dart';
import 'package:sprigcast_companion/guest/away.dart';
import 'package:sprigcast_companion/guest/guest_call.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';
import 'package:sprigcast_companion/ui/guest_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart' as pc_fake;
import 'fit_test.dart' show loadFonts;
import 'guest_test.dart' show FakeSocket, FakePeer, FakeStream, flush;

// 32 bytes 0..31; room and pass checked with Python's hmac + base64.urlsafe_b64encode (padding cut)
const secret = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';
const wantRoom = 'uVIu_-1tsrsq8wXT';
const wantPass = 'NmPsnXhn6bcVhFaUcwVln_YXzyg2Jbp8wpWuiN2kDl0';

class SavedCamera extends CameraKeeper {
  const SavedCamera() : super('camera');
  @override
  Future<CameraLink?> load() async => CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/c1'), key: 'k');
  @override
  Future<void> save(CameraLink link) async {}
}

void main() {
  final shots = Platform.environment['SHOTS'];
  TestWidgetsFlutterBinding.ensureInitialized();
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler(
    'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.toggle',
    (_) async => const StandardMessageCodec().encodeMessage([null]),
  );
  setUpAll(loadFonts);
  setUp(() => AwayKeeper.memory = {});
  tearDown(() => AwayKeeper.memory = null);

  test('room and pass come from the secret, the same way SprigCast works them out', () {
    final r = AwayRoom.fromSecret(secret)!;
    expect(r.room, wantRoom);
    expect(guestRoom(r.room), wantRoom); // a valid guest room id
    expect(r.pass, wantPass);
    expect(AwayRoom.fromSecret('short'), isNull);
    expect(AwayRoom.fromSecret('not base64 !!'), isNull);
  });

  test('away call: SprigCast never comes, so it stops instead of running the battery down', () async {
    final socket = FakeSocket();
    final call = GuestCall(
      wantRoom,
      pass: wantPass,
      awayWaitS: 0,
      awayGiveUpS: 0,
      socket: (_) => socket,
      peer: (c) async => FakePeer(),
      media: (_) async => FakeStream(),
    );
    await call.join('Phone Camera');
    socket.say({'type': 'admitted'});
    await flush();
    await Future.delayed(const Duration(milliseconds: 20));
    expect(call.state, GuestState.ended);
    expect(call.note, awayGaveUp);
    expect(call.inCall, isFalse);
    call.dispose();
  });

  test('away call: brings its pass, no pass handed back keeps it, waits for SprigCast with its own words', () async {
    final socket = FakeSocket();
    final peers = [FakePeer()];
    final call = GuestCall(
      wantRoom,
      pass: wantPass,
      awayWaitS: 0,
      socket: (u) => socket
        ..url = u
        ..opens += 1,
      peer: (c) async => peers.last..config = c,
      media: (_) async => FakeStream(),
    );
    expect(call.away, isTrue);
    await call.join('Phone Camera');
    expect(socket.url.toString(), 'wss://guest.slothbloom.com/v1/room/$wantRoom?role=guest');
    expect(socket.sentJson.first, {'type': 'name', 'name': 'Phone Camera', 'pass': wantPass, 'device': 'android'});
    expect(call.note, 'Waiting for SprigCast on your PC…');

    socket.say({'type': 'hello', 'stun': 'stun:stun.example:3478', 'ask': false, 'phone': true});
    socket.say({'type': 'admitted'});
    await flush();
    expect(call.state, GuestState.waiting);
    expect(call.note, awayNoPc); // nobody opened SprigCast's side yet: say so, keep waiting

    socket.say({'type': 'ready', 'stun': 'stun:stun.example:3478'});
    await flush();
    expect(call.state, GuestState.connecting);
    peers.last.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
    expect(call.note, 'Live in SprigCast');

    // a drop comes back with the same pass (none was handed back)
    socket.incoming.add('{"type":"left","who":"host"}');
    await flush();
    call.leave();
    expect(call.note, 'Stopped.');
    await call.join('Phone Camera');
    expect(socket.sentJson.last['pass'], wantPass);
    call.dispose();
  });

  testWidgets('the model asks for a missing secret at home, and forgets one SprigCast turned off', (tester) async {
    final pc = pc_fake.FakeSprigCast()
      ..answers['app.info'] = {
        'features': ['phone.cameras', 'phone.away'],
      }
      ..answers['phone.cameras'] = {
        'cameras': [
          {
            'name': 'Phone Camera',
            'code': 'c1',
            'kind': 'camera',
            'away': {'on': true, 'room': wantRoom, 'state': 'watching'},
          },
          {
            'name': 'Spare Cam',
            'code': 'c2',
            'kind': 'camera',
            'away': {'on': false, 'state': 'off'},
          },
        ],
      }
      ..answers['phone.away'] = {'on': true, 'secret': secret, 'room': wantRoom, 'state': 'watching'};
    // another phone's leaf, switched on too: not this phone's secret to ask for
    ((pc.answers['phone.cameras'] as Map)['cameras'] as List).add({
      'name': 'Other Phone',
      'code': 'c3',
      'kind': 'camera',
      'away': {'on': true, 'room': 'x', 'state': 'watching'},
    });
    // this phone feeds c1; its Camera tab hasn't been opened
    FlutterSecureStorage.setMockInitialValues({'camera.url': 'https://192.168.1.20:4456/phone/c1', 'camera.key': 'k'});
    AwayKeeper.memory!['away.c2'] = secret;
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    model.client.connect();
    for (var i = 0; i < 20 && AwayKeeper.memory!['away.c1'] == null; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
      await tester.pump(const Duration(milliseconds: 50));
    }
    expect(pc.got.where((m) => m['do'] == 'phone.away').length, 1); // only c1: c2 was off
    expect(AwayKeeper.memory!['away.c1'], secret);
    expect(AwayKeeper.memory!['away.c1.name'], 'Phone Camera');
    expect(AwayKeeper.memory!.containsKey('away.c2'), isFalse);
    expect(AwayKeeper.memory!.containsKey('away.c3'), isFalse);
    expect(model.away['c1'], (on: true, state: 'watching'));
    model.client.close();
    await tester.pump(const Duration(seconds: 10));
  });

  for (final lang in ['en', 'es', 'fr']) {
    for (final width in [412.0, 320.0]) {
      testWidgets('Camera tab: switch at home, Send From Anywhere away ($lang, ${width.toInt()} wide)', (tester) async {
        FlutterSecureStorage.setMockInitialValues({});
        appLang.value = lang;
        addTearDown(() => appLang.value = 'en');
        tester.view.physicalSize = Size(width, 760) * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          const MethodChannel('FlutterWebRTC.Method'),
          (_) async => null,
        );
        Canopy.use(true);

        Future<void> shoot(String name) async {
          if (shots == null) return;
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final image = await boundary.toImage(pixelRatio: 2);
            final png = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/$name-$lang-${width.toInt()}.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }

        Widget app(CompanionModel model) => RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: ListenableBuilder(
              listenable: model,
              builder: (_, _) => Scaffold(
                backgroundColor: Canopy.bg,
                body: SafeArea(
                  child: CameraTab(model: model, keeper: const SavedCamera()),
                ),
              ),
            ),
          ),
        );

        // at home: the switch, with SprigCast's side shown under it
        final pc = pc_fake.FakeSprigCast()
          ..answers['app.info'] = {
            'features': ['phone.cameras', 'phone.away'],
          }
          ..answers['phone.cameras'] = {
            'cameras': [
              {
                'name': 'Phone Camera',
                'code': 'c1',
                'kind': 'camera',
                'away': {'on': true, 'room': wantRoom, 'state': 'watching'},
              },
            ],
          }
          ..answers['phone.away'] = {'on': false, 'state': 'off'};
        AwayKeeper.memory!['away.c1'] = secret;
        final home = CompanionModel(
          SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
        );
        await tester.pumpWidget(app(home));
        home.client.connect();
        for (var i = 0; i < 10; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
          await tester.pump(const Duration(milliseconds: 50));
        }
        await tester.tap(find.byKey(const Key('shareOptions')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('awaySwitch')), findsOneWidget);
        expect(find.text(t('Camera From Anywhere')), findsOneWidget);
        expect(find.text(t('Ready. Off home Wi-Fi, tap Send From Anywhere here.')), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shoot('away-switch');
        home.client.close();
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 10));

        // away from home Wi-Fi (no link to the PC): the button that sends through the private room
        AwayKeeper.memory!['away.c1.name'] = 'Phone Camera';
        final away = CompanionModel(
          SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
        );
        await tester.pumpWidget(app(away));
        for (var i = 0; i < 4; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
          await tester.pump(const Duration(milliseconds: 50));
        }
        expect(find.byKey(const Key('awaySend')), findsOneWidget);
        expect(find.byKey(const Key('awaySwitch')), findsNothing);
        expect(tester.takeException(), isNull);
        await shoot('away-send');
        away.client.close();

        // on the PC's own Wi-Fi with SprigCast closed: sending from anywhere can't work either, so say what does
        final shut = CompanionModel(
          SprigCastClient(
            host: 'pc',
            port: 4455,
            key: 'k',
            events: CompanionModel.wanted,
            socket: (_) => pc_fake.FakeSocket(pc)..hangUp(1006),
          )..nearPc = (_) async => true,
        );
        await tester.pumpWidget(app(shut));
        await tester.runAsync(() async => shut.client.start());
        for (var i = 0; i < 6; i++) {
          await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
          await tester.pump(const Duration(milliseconds: 50));
        }
        expect(find.byKey(const Key('awayOpenPc')), findsOneWidget);
        expect(find.byKey(const Key('awaySend')), findsNothing);
        expect(tester.takeException(), isNull);
        await shoot('away-pc-closed');
        await tester.tap(find.byKey(const Key('awayNotHome')));
        await tester.pump();
        expect(find.byKey(const Key('awaySend')), findsOneWidget); // another place can use the same addresses
        shut.client.close();

        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 10));

        // the screen it opens: no name to type (it's this phone's own leaf), Send Camera, the leaf's name
        final room = (await tester.runAsync(() => AwayKeeper().room('c1')))!;
        expect(room.leaf, 'Phone Camera');
        final call = GuestCall(
          room.room,
          pass: room.pass,
          socket: (_) => FakeSocket(),
          media: (_) async => FakeStream(),
        );
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: GuestScreen(room: room.room, pass: room.pass, leaf: room.leaf, makeCall: (_) => call),
            ),
          ),
        );
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.text(t('Send From Anywhere')), findsOneWidget);
        expect(find.byKey(const Key('guestName')), findsNothing);
        expect(find.text(t('Send Camera')), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shoot('away-screen');
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 10));
      });
    }
  }
}
