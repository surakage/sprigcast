// The phone camera goes straight to SprigCast's engine (sprigcast/directCamera) when the leaf's caps list "camera",
// and keeps WebRTC on older PCs.
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';

class FakeSignal extends CameraSignal {
  FakeSignal(this.given) : super(CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/abc'), key: 'k'));
  final Map<String, dynamic>? given;
  @override
  Future<Map<String, dynamic>?> caps() async => given;
  @override
  Future<void> check({bool Function()? wanted}) async {}
  @override
  Future<void> state(String state) async {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const camera = MethodChannel('sprigcast/directCamera');
  late List<MethodCall> calls;

  setUp(() {
    calls = [];
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      const MethodChannel('FlutterWebRTC.Method'),
      (call) async => call.method == 'createVideoRenderer' ? {'textureId': 1} : null,
    );
    messenger.setMockMethodCallHandler(camera, (call) async {
      calls.add(call);
      return call.method == 'start' ? {'textureId': 7} : null;
    });
  });

  Future<void> event(Map<String, dynamic> args) async {
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    await messenger.handlePlatformMessage(
      camera.name,
      const StandardMethodCodec().encodeMethodCall(MethodCall('event', args)),
      (_) {},
    );
  }

  test('a PC that takes the camera direct gets it, at the picked size, with HEVC when offered', () async {
    final sender = CameraSender(
      FakeSignal({
        'kinds': ['screen', 'camera'],
        'stream': ['mpegts-hevc', 'mpegts-h264'],
        'maxLongSide': 1920,
        'fps': 60,
        'rotation': ['sprg1'],
      }),
    );
    await sender.start();
    expect(sender.cameraDirect, isTrue);
    expect(sender.previewTexture, 7);
    final start = calls.single;
    expect(start.method, 'start');
    expect(start.arguments['maxLongSide'], 1280); // 720p picked
    expect(start.arguments['fps'], 30);
    expect(start.arguments['video'], 'hevc');
    expect(start.arguments['front'], isFalse);
    expect(start.arguments['rotation'], isTrue);
    expect(sender.state, Sending.waiting);

    await event({'state': 'size', 'note': '720x1280'});
    expect(sender.previewAspect, closeTo(0.5625, 0.001));
    expect(sender.liveSince, isNull);
    await event({'state': 'live', 'note': ''});
    expect(sender.state, Sending.live);
    final since = sender.liveSince;
    expect(since, isNotNull);
    await event({'state': 'paused', 'note': ''});
    expect(sender.state, Sending.waiting);
    expect(sender.liveSince, since); // the share timer runs on through a pause
    // SprigCast isn't showing the leaf (503 + Retry-After): waiting, not lost
    await event({'state': 'waiting', 'note': "SprigCast isn't showing this sprig right now. Waiting…"});
    expect(sender.state, Sending.waiting);
    expect(sender.note, contains("isn't showing this sprig"));
    expect(sender.lost, isFalse);

    await sender.pause(true);
    expect(calls.last.method, 'pause');
    expect(calls.last.arguments['on'], isTrue);
    expect(sender.paused, isTrue);
    await sender.pause(false);
    expect(calls.last.arguments['on'], isFalse);
    await sender.pause(true);

    await sender.flip();
    expect(calls.last.method, 'flip');
    expect(sender.back, isFalse);
    await sender.stop();
    expect(calls.last.method, 'stop');
    expect(sender.state, Sending.off);
    expect(sender.liveSince, isNull);
    expect(sender.paused, isFalse, reason: 'a new share never starts paused');
    expect(sender.previewTexture, isNull);
  });

  test('a dead link (forget) ends the camera share and marks the link lost', () async {
    final sender = CameraSender(
      FakeSignal({
        'kinds': ['camera'],
        'stream': ['mpegts-h264'],
      }),
    );
    await sender.start();
    await event({'state': 'ended', 'note': "This sprig isn't in SprigCast anymore. Link it again.", 'forget': true});
    expect(sender.state, Sending.failed);
    expect(sender.lost, isTrue);
    expect(sender.cameraDirect, isFalse);
  });

  test('an older PC (no "camera" kind) keeps WebRTC', () async {
    final sender = CameraSender(
      FakeSignal({
        'stream': ['mpegts-h264'],
      }),
    );
    await sender.start();
    expect(calls, isEmpty);
    expect(sender.cameraDirect, isFalse);
  });

  test('level readings from the direct camera feed the meter and go away at the stop', () async {
    final sender = CameraSender(
      FakeSignal({
        'kinds': ['camera'],
        'stream': ['mpegts-h264'],
      }),
    );
    await sender.start();
    expect(sender.level.value, isNull);
    await event({'state': 'level', 'note': '0.500'});
    expect(sender.level.value, 0.5);
    await event({'state': 'level', 'note': '0.000'});
    expect(sender.level.value, closeTo(0.3, 1e-9)); // falls gently
    await event({'state': 'ended', 'note': '', 'stopped': true});
    expect(sender.level.value, isNull);
  });
}
