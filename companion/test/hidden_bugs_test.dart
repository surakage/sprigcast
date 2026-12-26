// Bugs found reading the app through on 2026-12-23: a share that went on after Stop, a mute or Privacy Pause lost on a
// reconnect, follows and subs leaving the feed, a health reading that stopped, banned chatters' lines staying, and
// cards that said the mic was on after it was muted.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart' show SizedBox;
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/camera/camera_slot.dart';
import 'package:sprigcast_companion/golive/own_chat.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/guest/guest_call.dart';
import 'package:sprigcast_companion/main.dart';
import 'package:sprigcast_companion/ui/viewer_start.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'fake_sprigcast.dart';

const direct = {
  'kinds': ['camera'],
  'stream': ['mpegts-h264'],
};

class Leaf extends CameraSignal {
  Leaf(this.given) : super(CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone/abc'), key: 'k'));
  Future<Map<String, dynamic>?> given;
  @override
  Future<Map<String, dynamic>?> caps() => given;
  @override
  Future<void> check({bool Function()? wanted}) async {}
  @override
  Future<void> state(String state) async {}
}

class Track implements MediaStreamTrack {
  Track(this.kind);
  @override
  final String kind;
  @override
  bool enabled = true;
  bool stopped = false;
  @override
  Future<void> stop() async => stopped = true;
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class Media implements MediaStream {
  final audio = Track('audio'), video = Track('video');
  @override
  List<MediaStreamTrack> getTracks() => [audio, video];
  @override
  List<MediaStreamTrack> getAudioTracks() => [audio];
  @override
  List<MediaStreamTrack> getVideoTracks() => [video];
  @override
  Future<void> dispose() async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class LockedKeeper extends CameraKeeper {
  const LockedKeeper();
  @override
  Future<CameraLink?> load() async => throw PlatformException(code: 'BadPadding');
}

class LockedStore implements PairingStore {
  @override
  Future<Pairing?> load() async => throw PlatformException(code: 'BadPadding');
  @override
  Future<void> save(Pairing p) async {}
  @override
  Future<void> forget() async {}
  @override
  Future<String?> look() async => 'dark';
  @override
  Future<void> keepLook(String value) async {}
}

Future<void> settle([int ms = 30]) => Future<void>.delayed(Duration(milliseconds: ms));

void main() {
  test('My Own Place: a server link with a sign-in word is fine, one with an impossible port or a space is not', () {
    for (final good in [
      'rtmp://live.example.com/app?token=a1',
      'rtmps://live.example.com:443/app/',
      ' rtmp://1.2.3.4/x ',
    ]) {
      expect(goodServer(good), isTrue, reason: good);
    }
    for (final bad in [
      'rtmp://live.example.com:70000/app',
      'rtmp://live.example.com/a b',
      'rtmp://live.example.com/a\nb',
    ]) {
      expect(goodServer(bad), isFalse, reason: bad);
    }
  });

  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  const camera = MethodChannel('sprigcast/directCamera');
  late List<String> calls;
  Completer<void>? opening;
  Object? refuse;

  setUp(() {
    calls = [];
    opening = null;
    refuse = null;
    FlutterSecureStorage.setMockInitialValues({});
    messenger.setMockMethodCallHandler(
      const MethodChannel('FlutterWebRTC.Method'),
      (call) async => call.method == 'createVideoRenderer' ? {'textureId': 1} : null,
    );
    messenger.setMockMethodCallHandler(camera, (call) async {
      final on = call.arguments is Map ? (call.arguments as Map)['on'] : null;
      calls.add(on == null ? call.method : '${call.method} $on');
      if (call.method == 'start') {
        await opening?.future;
        return {'textureId': 7};
      }
      if (call.method == 'mute' && refuse != null) throw refuse!;
      return null;
    });
  });

  group('sharing the camera', () {
    test('Stop while SprigCast is still being asked: the camera never starts', () async {
      final answer = Completer<Map<String, dynamic>?>();
      final sender = CameraSender(Leaf(answer.future));
      final starting = sender.start();
      await settle();
      await sender.stop();
      answer.complete(direct);
      await starting;
      expect(calls, isEmpty);
      expect((sender.state, sender.cameraDirect), (Sending.off, false));
    });

    test('Stop while the camera is opening: it is stopped, and says so', () async {
      opening = Completer();
      final sender = CameraSender(Leaf(Future.value(direct)));
      final starting = sender.start();
      await settle();
      await sender.stop();
      opening!.complete();
      await starting;
      expect(calls, ['start', 'stop']);
      expect((sender.state, sender.cameraDirect), (Sending.off, false));
    });

    test('Mute, Privacy Pause and a flip tapped while it opens still count', () async {
      opening = Completer();
      final sender = CameraSender(Leaf(Future.value(direct)));
      final starting = sender.start();
      await settle();
      await sender.mute(true);
      await sender.pause(true);
      await sender.flip();
      opening!.complete();
      await starting;
      expect(calls, ['start', 'flip', 'mute true', 'pause true']);
      expect((sender.muted, sender.paused, sender.back), (true, true, false));
    });

    test('a mute the phone refuses never shows as muted', () async {
      final sender = CameraSender(Leaf(Future.value(direct)));
      await sender.start();
      refuse = MissingPluginException();
      await sender.mute(true);
      expect(sender.muted, isFalse);
    });

    test('older PCs: a reconnect keeps the mute and the Privacy Pause, and Resume keeps the mute', () async {
      final got = <Media>[];
      final sender = CameraSender(
        Leaf(Future.value(null)),
        capture: () async {
          got.add(Media());
          return got.last;
        },
      );
      Future<void> go({bool again = false}) async {
        try {
          await sender.start(again: again);
        } catch (_) {} // no real connection in tests
      }

      await go();
      await sender.mute(true);
      expect((got.last.audio.enabled, got.last.video.enabled), (false, true));
      await sender.pause(true);
      await go(again: true);
      expect(got.length, 2);
      expect((got.last.audio.enabled, got.last.video.enabled), (false, false));
      await sender.pause(false);
      expect((got.last.audio.enabled, got.last.video.enabled), (false, true));
    });

    test('older PCs: Stop while the camera opens turns it off again', () async {
      final media = Completer<MediaStream>();
      final sender = CameraSender(Leaf(Future.value(null)), capture: () => media.future);
      final starting = sender.start();
      await settle();
      await sender.stop();
      final got = Media();
      media.complete(got);
      await starting;
      expect((got.audio.stopped, got.video.stopped), (true, true));
      expect(sender.state, Sending.off);
    });

    test("a saved link that can't be read asks to link again instead of an empty page", () async {
      final slot = CameraSlot(screen: false, keeper: const LockedKeeper());
      await settle();
      expect(slot.loading, isFalse);
    });
  });

  testWidgets("a saved PC that can't be read opens the first page, not an empty one", (tester) async {
    await tester.pumpWidget(CompanionApp(store: LockedStore()));
    await tester.pump(const Duration(seconds: 7)); // the opening logos
    await tester.pump(const Duration(seconds: 1));
    expect(find.byType(WelcomePage), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });

  test('guest: leaving while the camera opens turns it off', () async {
    final media = Completer<MediaStream>();
    final call = GuestCall('room', media: (_) => media.future);
    final opening = call.preview();
    call.dispose();
    final got = Media();
    media.complete(got);
    expect(await opening, isFalse);
    expect((got.audio.stopped, got.video.stopped), (true, true));
  });

  group('the PC', () {
    late FakeSprigCast pc;
    late CompanionModel model;
    setUp(() async {
      pc = FakeSprigCast()
        ..answers['stream.status'] = {'on': true, 'seconds': 5, 'frames': 100, 'skipped': 0}
        ..answers['chat.recent'] = {
          'lines': [
            {'platform': 'twitch', 'id': '1', 'user': 'Fern', 'userId': 'u1', 'text': 'one'},
            {'platform': 'twitch', 'id': '2', 'user': 'Moss', 'userId': 'u2', 'text': 'two'},
          ],
        };
      model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      model.client.connect();
      await settle();
    });
    tearDown(() => model.dispose());

    test('follows and subs stay in the feed, in their place, when the phone comes back', () async {
      pc.event('alert.follow', {'platform': 'twitch', 'id': 'f1', 'user': 'Leaf'});
      pc.event('chat.received', {'platform': 'twitch', 'id': '3', 'user': 'Fern', 'userId': 'u1', 'text': 'three'});
      pc.event('alert.raid', {'platform': 'twitch', 'id': 'r1', 'user': 'Big', 'amount': 9});
      await settle();
      pc.answers['chat.recent'] = {
        'lines': [
          for (final (id, text) in [('2', 'two'), ('3', 'three'), ('4', 'missed')])
            {'platform': 'twitch', 'id': id, 'user': 'Fern', 'userId': 'u1', 'text': text},
        ],
      };
      pc.last!.hangUp(1006);
      await settle(3000);
      expect(model.link, Link.connected);
      expect(model.chat.map((l) => l.alert ?? l.text), ['two', 'follow', 'three', 'raid', 'missed']);
    });

    test('one failed look at the stream does not end the health reading', () async {
      pc.errors['stream.status'] = {'code': 'failed', 'message': 'busy'};
      await settle(5200);
      final asked = pc.got.where((m) => m['do'] == 'stream.status').length;
      pc.errors.clear();
      pc.answers['stream.status'] = {'on': true, 'seconds': 15, 'frames': 90, 'skipped': 10};
      await settle(5200);
      expect(pc.got.where((m) => m['do'] == 'stream.status').length, greaterThan(asked));
      expect(model.health.droppedPercent, closeTo(10, 0.01));
    });

    test('chat lines are counted past the ones kept', () async {
      for (var i = 0; i < CompanionModel.keep + 50; i++) {
        pc.event('chat.received', {'platform': 'kick', 'id': 'k$i', 'user': 'a', 'userId': 'a', 'text': 'x'});
      }
      await settle();
      expect((model.chat.length, model.chatTotal), (CompanionModel.keep, CompanionModel.keep + 50));
    });
  });

  test("the phone's own chat: a banned chatter's lines go", () async {
    final sockets = <FakeOwn>[];
    final chat = OwnChat(
      socket: (u) {
        sockets.add(FakeOwn());
        return sockets.last;
      },
    )..start({'twitch': 'sloth', 'kick': 'sloth'});
    String irc(String user, String id) =>
        '@display-name=$user;id=$id;user-id=$user :a!a@a.tmi.twitch.tv PRIVMSG #sloth :hi';
    final [twitch, kick] = sockets;
    twitch.incoming
      ..add(irc('bad', '1'))
      ..add(irc('good', '2'));
    kick.incoming.add(
      jsonEncode({
        'type': 'event',
        'event': 'chat.message.sent',
        'data': {
          'message_id': 'k1',
          'content': 'spam',
          'sender': {'username': 'spam', 'user_id': 9},
        },
      }),
    );
    await settle();
    expect(chat.lines.length, 3);
    twitch.incoming.add('@ban-duration=600;target-user-id=bad :tmi.twitch.tv CLEARCHAT #sloth :bad');
    kick.incoming.add(
      jsonEncode({
        'type': 'event',
        'event': 'moderation.banned',
        'data': {
          'banned_user': {'user_id': 9},
        },
      }),
    );
    await settle();
    expect(chat.lines.map((l) => l.id), ['2']);
    expect(chat.total, 3);
    chat.stop();

    final (ids, users) = youtubeRemoved(
      jsonEncode({
        'continuationContents': {
          'liveChatContinuation': {
            'actions': [
              {
                'markChatItemAsDeletedAction': {'targetItemId': 'y1'},
              },
              {
                'markChatItemsByAuthorAsDeletedAction': {'externalChannelId': 'UCbad'},
              },
            ],
          },
        },
      }),
    );
    expect((ids.single, users.single), ('y1', 'UCbad'));
    expect(youtubeRemoved('not json').$1, isEmpty);
  });

  testWidgets('muting while away: viewers get the card that says so', (tester) async {
    const ch = MethodChannel('sprigcast/phoneLive');
    final sent = <String>[];
    messenger.setMockMethodCallHandler(ch, (call) async {
      sent.add(call.method);
      return null;
    });
    final live = PhoneLive()
      ..live = true
      ..source = 'camera';
    await tester.runAsync(() async {
      await live.appAway(true);
      expect(live.awayPaused, isTrue);
      sent.clear();
      await live.setMuted(true);
      for (var i = 0; i < 40 && !sent.contains('deadZoneCard'); i++) {
        await settle(50);
      }
      await settle(200);
    });
    expect(sent, containsAll(['mute', 'standBy', 'deadZoneCard']));
    messenger.setMockMethodCallHandler(ch, null);
    live.dispose();
  });
}

class FakeOwn with StreamChannelMixin<dynamic> implements WebSocketChannel {
  final incoming = StreamController<dynamic>();
  @override
  Stream<dynamic> get stream => incoming.stream;
  @override
  WebSocketSink get sink => _Quiet();
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class _Quiet implements WebSocketSink {
  @override
  void add(dynamic data) {}
  @override
  Future<void> close([int? code, String? reason]) async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}
