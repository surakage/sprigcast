// The Mic button while the camera is sharing (it was dead until the share stopped), a leaf linked after the phone's
// last battery reading, and the Dead Zone card the iPhone doesn't have.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/ui/action_disc.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show busyPc;

class Leaf extends CameraSignal {
  Leaf() : super(CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/abc'), key: 'k'));
  bool answers = true;
  @override
  Future<Map<String, dynamic>?> caps() async => answers
      ? {
          'kinds': ['camera'],
          'stream': ['mpegts-h264'],
        }
      : null;
  @override
  Future<void> check({bool Function()? wanted}) async {}
  @override
  Future<void> state(String state) async {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  const camera = MethodChannel('sprigcast/directCamera');
  late List<MethodCall> calls;

  setUp(() {
    calls = [];
    FlutterSecureStorage.setMockInitialValues({});
    messenger.setMockMethodCallHandler(camera, (call) async {
      calls.add(call);
      return call.method == 'start' ? {'textureId': 7} : null;
    });
  });
  tearDown(() => messenger.setMockMethodCallHandler(camera, null));

  test('the Mic button mutes and unmutes while sharing', () async {
    final s = CameraSender(Leaf());
    await s.start();
    expect(s.soundOn, isTrue);
    expect(await s.tapSound(), isNull);
    expect((s.soundOn, calls.last.method, calls.last.arguments['on']), (false, 'mute', true));
    expect(await s.tapSound(), isNull);
    expect((s.soundOn, calls.last.method, calls.last.arguments['on']), (true, 'mute', false));
    expect(calls.where((c) => c.method == 'start').length, 1);
    s.dispose();
  });

  test('a share that started with the mic off opens again with it', () async {
    final s = CameraSender(Leaf())..mic = false;
    await s.start();
    expect(calls.single.arguments['audio'], isFalse);
    expect(await s.tapSound(), isNull);
    expect((calls.last.method, calls.last.arguments['audio'], calls.last.arguments['muted']), ('start', true, false));
    expect((s.soundOn, s.cameraDirect), (true, true));
    s.dispose();
  });

  test('the camera keeps sending when the mic cannot be added', () async {
    final leaf = Leaf();
    final s = CameraSender(leaf)..mic = false;
    await s.start();
    await s.pause(true);
    expect(await s.tapSound(), contains('Resume first')); // opening again would show the camera for a moment
    await s.pause(false);
    leaf.answers = false;
    expect(await s.tapSound(), contains('still off'));
    expect((s.soundOn, s.cameraDirect), (false, true));
    expect(calls.where((c) => c.method == 'start').length, 1);
    s.dispose();
  });

  test('muted when the share ended: the next one starts with the mic off, as the button says', () async {
    final s = CameraSender(Leaf());
    await s.start();
    await s.mute(true);
    await s.stop();
    expect((s.muted, s.soundOn), (false, false));
    await s.start();
    expect(calls.last.arguments['audio'], isFalse);
    s.dispose();
  });

  testWidgets('the Mic button works on the Share tab, and a new leaf gets the battery at once', (tester) async {
    const device = MethodChannel('sprigcast/device');
    messenger.setMockMethodCallHandler(device, (call) async => null);
    final pc = busyPc()
      ..answers['app.info'] = {
        'features': ['phone.cameras', 'phone.update'],
      }
      ..answers['phone.cameras'] = {'cameras': <Map<String, dynamic>>[]};
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    Future<void> settle() async {
      for (var i = 0; i < 12; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
        await tester.pump(const Duration(milliseconds: 50));
      }
    }

    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(body: CameraTab(model: model)),
      ),
    );
    model.client.connect();
    await settle();
    await messenger.handlePlatformMessage(
      device.name,
      const StandardMethodCodec().encodeMethodCall(const MethodCall('battery', {'pct': 100, 'charging': true})),
      (_) {},
    );
    List<Object?> told() => [
      for (final m in pc.got)
        if (m['do'] == 'phone.update' && (m['data'] as Map)['battery'] != null) (m['data'] as Map)['code'],
    ];
    expect(told(), isEmpty); // no leaf yet
    final slot = model.cameraSlot(screen: false);
    slot.use(CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/c9'), key: 'k9'));
    await settle();
    expect(told(), ['c9']);

    // sharing: the button is alive and follows the mute
    final s = slot.sender!..state = Sending.live;
    s.notifyListeners();
    await tester.pump();
    ActionDisc mic() => tester.widget<ActionDisc>(find.byKey(const Key('shareMic')));
    expect((mic().label, mic().onTap != null), ('Mic On', true));
    await tester.tap(find.byKey(const Key('shareMic')));
    await settle();
    expect((mic().label, s.muted), ('Mic Muted', true));
    expect(told(), ['c9']); // said once, not at each change
    s.state = Sending.off;

    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 10));
    messenger.setMockMethodCallHandler(device, null);
  });

  for (final android in [true, false]) {
    test('the Dead Zone card goes to ${android ? 'an Android phone' : 'no iPhone'}', () async {
      GoSetup.testAndroid = android;
      const ch = MethodChannel('sprigcast/phoneLive');
      final sent = <String>[];
      messenger.setMockMethodCallHandler(ch, (call) async {
        sent.add(call.method);
        return call.method == 'start' ? {'textureId': 7} : null;
      });
      final setup = GoSetup();
      await setup.load();
      final live = PhoneLive();
      await live.start(setup, upright: false);
      await Future<void>.delayed(const Duration(milliseconds: 800));
      expect(sent, contains('start'));
      expect(sent.contains('deadZoneCard'), android);
      await live.stop();
      live.dispose();
      messenger.setMockMethodCallHandler(ch, null);
      GoSetup.testAndroid = null;
    });
  }
}
