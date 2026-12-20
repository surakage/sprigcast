// Join As A Guest: reading guest links, the call's messages with the Guest link Worker, and the screen.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/guest_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/guest/guest_call.dart';
import 'package:sprigcast_companion/ui/guest_screen.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'fit_test.dart' show loadFonts;

const room = 'AbCdEfGh12345678';

class FakeSink implements WebSocketSink {
  final sent = <String>[];
  bool closed = false;
  @override
  void add(dynamic data) => sent.add('$data');
  @override
  Future close([int? code, String? reason]) async => closed = true;
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class FakeSocket implements WebSocketChannel {
  final incoming = StreamController<dynamic>.broadcast(); // a guest can join again on the same link
  @override
  final FakeSink sink = FakeSink();
  Uri? url;
  int opens = 0;
  @override
  Stream get stream => incoming.stream;
  void say(Map<String, dynamic> m) => incoming.add(jsonEncode(m));
  List<Map<String, dynamic>> get sentJson =>
      sink.sent.where((s) => s.startsWith('{')).map((s) => jsonDecode(s) as Map<String, dynamic>).toList();
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class FakeTrack implements MediaStreamTrack {
  FakeTrack(this.kind);
  @override
  final String kind;
  @override
  bool enabled = true;
  @override
  Future<void> stop() async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class FakeStream implements MediaStream {
  final audio = FakeTrack('audio'), video = FakeTrack('video');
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

class FakePeer implements RTCPeerConnection {
  Map<String, dynamic>? config;
  RTCSessionDescription? remote;
  final candidates = <RTCIceCandidate>[];
  int tracks = 0;
  bool closed = false;
  @override
  Function(RTCIceCandidate)? onIceCandidate;
  @override
  Function(RTCIceConnectionState)? onIceConnectionState;
  @override
  Future<RTCSessionDescription> createOffer([Map<String, dynamic>? c]) async => RTCSessionDescription('v=0', 'offer');
  @override
  Future<void> setLocalDescription(RTCSessionDescription d) async {}
  @override
  Future<void> setRemoteDescription(RTCSessionDescription d) async => remote = d;
  @override
  Future<void> addCandidate(RTCIceCandidate c) async => candidates.add(c);
  @override
  Future<RTCRtpSender> addTrack(MediaStreamTrack t, [MediaStream? s]) async {
    tracks++;
    return _Sender();
  }

  @override
  Future<void> close() async => closed = true;
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class _Sender implements RTCRtpSender {
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

({GuestCall call, FakeSocket socket, List<FakePeer> peers, FakeStream media}) makeCall({
  int connectS = 20,
  int retryS = 30,
  int iceWaitMs = 5000,
}) {
  final socket = FakeSocket();
  final peers = <FakePeer>[];
  final media = FakeStream();
  final call = GuestCall(
    room,
    connectS: connectS,
    retryS: retryS,
    iceWaitMs: iceWaitMs,
    socket: (u) => socket
      ..url = u
      ..opens += 1,
    peer: (c) async => peers.last..config = c,
    media: (_) async => media,
  );
  // each "ready" makes a new peer
  peers.add(FakePeer());
  return (call: call, socket: socket, peers: peers, media: media);
}

Future<void> flush() => Future.delayed(const Duration(milliseconds: 5));

void main() {
  final shots = Platform.environment['SHOTS'];
  TestWidgetsFlutterBinding.ensureInitialized();
  // wakelock has no plugin in tests
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMessageHandler(
    'dev.flutter.pigeon.wakelock_plus_platform_interface.WakelockPlusApi.toggle',
    (_) async => const StandardMessageCodec().encodeMessage([null]),
  );

  test('guest links: only guest.slothbloom.com, a 16-letter room', () {
    expect(guestRoom('https://guest.slothbloom.com/g/$room'), room);
    expect(guestRoom('guest.slothbloom.com/g/$room'), room);
    expect(guestRoom('  $room '), room);
    expect(guestRoom('https://evil.example/g/$room'), isNull);
    expect(guestRoom('https://guest.slothbloom.com/h#$room.key'), isNull);
    expect(guestRoom('https://guest.slothbloom.com/g/short'), isNull);
    expect(guestRoom('hello'), isNull);
  });

  test('joins: name, offer on ready, answer and ICE, live on connect', () async {
    final t = makeCall();
    await t.call.join('  Moss ');
    expect(t.socket.url.toString(), 'wss://guest.slothbloom.com/v1/room/$room?role=guest');
    expect(t.socket.sentJson.first, {'type': 'name', 'name': 'Moss'});
    expect(t.call.state, GuestState.waiting);

    t.socket.say({'type': 'ready', 'stun': 'stun:stun.example:3478', 'name': 'Moss'});
    await flush();
    final pc = t.peers.last;
    expect(pc.config!['iceServers'], [
      {'urls': 'stun:stun.example:3478'},
    ]);
    expect(pc.tracks, 2);
    expect(t.socket.sentJson.last, {
      'type': 'offer',
      'sdp': {'type': 'offer', 'sdp': 'v=0'},
    });
    expect(t.call.state, GuestState.connecting);

    pc.onIceCandidate!(RTCIceCandidate('candidate:1 1 udp 1 1.2.3.4 5 typ host', '0', 0));
    expect(t.socket.sentJson.last['type'], 'ice');
    expect((t.socket.sentJson.last['candidate'] as Map)['sdpMLineIndex'], 0);

    t.socket.say({
      'type': 'answer',
      'sdp': {'type': 'answer', 'sdp': 'v=0 answer'},
    });
    t.socket.say({
      'type': 'ice',
      'candidate': {'candidate': 'candidate:2', 'sdpMid': '0', 'sdpMLineIndex': 0},
    });
    await flush();
    expect(pc.remote!.type, 'answer');
    expect(pc.candidates.single.candidate, 'candidate:2');

    pc.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
    expect(t.call.state, GuestState.live);
    expect(t.call.note, contains("You're on"));

    // the streamer steps away, then comes back: a new offer on a new peer
    t.socket.say({'type': 'left', 'who': 'host'});
    await flush();
    expect(pc.closed, isTrue);
    expect(t.call.state, GuestState.waiting);
    t.peers.add(FakePeer());
    t.socket.say({'type': 'ready', 'stun': 'stun:x'});
    await flush();
    expect(t.socket.sentJson.where((m) => m['type'] == 'offer'), hasLength(2));

    t.call.leave();
    expect(t.call.state, GuestState.ended);
    expect(t.socket.sink.closed, isTrue);
    t.call.dispose();
  });

  test('mic off turns the audio track off; Worker refusals read as sentences', () async {
    final t = makeCall();
    await t.call.preview();
    t.call.toggleMic();
    expect(t.media.audio.enabled, isFalse);
    await t.call.join('');
    t.socket.say({'type': 'error', 'why': 'someone is already on this guest link'});
    await flush();
    expect(t.call.state, GuestState.ended);
    expect(t.call.note, 'Someone is already on this guest link.');
    t.call.dispose();
  });

  test('a call that never connects: blocked network words and tips', () async {
    final t = makeCall(connectS: 0);
    await t.call.join('Fern');
    t.socket.say({'type': 'ready', 'stun': 'stun:x'});
    await Future.delayed(const Duration(milliseconds: 30));
    expect(t.call.state, GuestState.failed);
    expect(t.call.note, guestFailed);
    expect(t.call.tips, isTrue);
    t.call.dispose();
  });

  test('user 2026-12-14: same Wi-Fi as the PC gets its own words, not the blocked-network tips', () async {
    final t = makeCall();
    await t.call.join('Fern');
    t.socket.say({'type': 'ready', 'stun': 'stun:x'});
    await flush();
    final pc = t.peers.last;
    pc.onIceCandidate!(RTCIceCandidate('candidate:1 1 udp 2122 192.168.1.20 40000 typ host', '0', 0));
    pc.onIceCandidate!(
      RTCIceCandidate('candidate:2 1 udp 1686 203.0.113.7 40001 typ srflx raddr 0.0.0.0 rport 0', '0', 0),
    );
    // the PC's page: its home address hidden as a .local name, the same public address
    t.socket.say({
      'type': 'ice',
      'candidate': {
        'candidate': 'candidate:3 1 udp 2122 4b1c2d.local 50000 typ host',
        'sdpMid': '0',
        'sdpMLineIndex': 0,
      },
    });
    t.socket.say({
      'type': 'ice',
      'candidate': {
        'candidate': 'candidate:4 1 udp 1686 203.0.113.7 50001 typ srflx raddr 0.0.0.0 rport 0',
        'sdpMid': '0',
        'sdpMLineIndex': 0,
      },
    });
    await flush();
    pc.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateFailed);
    expect(t.call.state, GuestState.failed);
    expect(t.call.sameWifi, isTrue);
    expect(t.call.note, guestSameWifi);
    expect(t.call.tipLines, guestSameWifiTips);
    t.call.dispose();
  });

  test('user 2026-12-15: a call that was on and drops tries again for 30 s, then says so', () async {
    final t = makeCall(retryS: 1);
    await t.call.join('Fern');
    t.socket.say({'type': 'ready', 'stun': 'stun:x'});
    await flush();
    t.peers.last.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
    expect(t.call.state, GuestState.live);

    // the guest server link closes: trying again, same name
    await t.socket.incoming.close();
    await flush();
    expect(t.call.state, GuestState.connecting);
    expect(t.call.retrying, isTrue);
    expect(t.call.note, guestTryingAgain);
    // after the 1 s wait (clamped to what is left) it opens again and says its name
    await Future.delayed(const Duration(milliseconds: 1100));
    expect(t.socket.opens, 2);
    expect(t.socket.sentJson.where((m) => m['type'] == 'name' && m['name'] == 'Fern'), hasLength(2));
    // still no link when time is up: the old words
    await Future.delayed(const Duration(milliseconds: 200));
    expect(t.call.state, GuestState.ended);
    expect(t.call.note, contains('Tap Join'));
    t.call.dispose();
  });

  test('let in once: a drop brings the pass back, so nobody has to press Let In again', () async {
    final t = makeCall();
    await t.call.join('Fern');
    await flush();
    expect(t.socket.sentJson.first, {'type': 'name', 'name': 'Fern'}); // no pass yet
    t.socket.say({'type': 'asking'});
    await flush();
    expect(t.call.state, GuestState.waiting);
    expect(t.call.note, 'Asking the streamer to let you in…');
    t.socket.say({'type': 'admitted', 'pass': 'pass123'});
    await flush();
    expect(t.call.note, 'Waiting for the streamer…');
    t.call.leave();
    await t.call.join('Fern'); // the same link again
    await flush();
    expect(t.socket.sentJson.last, {'type': 'name', 'name': 'Fern', 'pass': 'pass123'});
    t.call.dispose();
  });

  test('a live call that loses its link gets a new offer and comes back', () async {
    final t = makeCall(iceWaitMs: 0);
    await t.call.join('Fern');
    t.socket.say({'type': 'ready', 'stun': 'stun:x'});
    await flush();
    t.peers.last.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
    final first = t.peers.last;
    t.peers.add(FakePeer());
    first.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateDisconnected);
    expect(t.call.note, guestTryingAgain);
    await Future.delayed(const Duration(milliseconds: 20));
    expect(first.closed, isTrue);
    expect(t.socket.sentJson.where((m) => m['type'] == 'offer'), hasLength(2));
    expect(t.peers.last.config!['iceServers'], [
      {'urls': 'stun:x'},
    ]);
    t.peers.last.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
    expect(t.call.state, GuestState.live);
    expect(t.call.retrying, isFalse);

    // a failed link after being on is a blip too, not a blocked network
    t.peers.add(FakePeer());
    t.peers[1].onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateFailed);
    await flush();
    expect(t.call.state, GuestState.connecting);
    expect(t.call.tips, isFalse);
    expect(t.socket.sentJson.where((m) => m['type'] == 'offer'), hasLength(3));

    // Leave stops trying
    t.call.leave();
    expect(t.call.state, GuestState.ended);
    expect(t.call.retrying, isFalse);
    t.call.dispose();
  });

  test('candidate lines: type, address and hidden .local names', () {
    final p = candidateParts('candidate:3 1 udp 2122 4b1c2d.local 50000 typ host generation 0');
    expect(p?.type, 'host');
    expect(p?.hidden, isTrue);
    expect(candidateParts('candidate:4 1 udp 1686 203.0.113.7 50001 typ srflx raddr 0.0.0.0 rport 0')?.type, 'srflx');
    expect(candidateParts('garbage'), isNull);
  });

  setUpAll(loadFonts);
  for (final dark in [true, false]) {
    final name = dark ? 'dark' : 'light';
    testWidgets('the guest screen, $name', (tester) async {
      tester.view.physicalSize = const Size(412, 915) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      final t = makeCall();
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: GuestScreen(camera: false, makeCall: (_) => t.call),
          ),
        ),
      );
      Future<void> shot(String what) async {
        if (shots == null) return;
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/guest-$what-$name.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await shot('link');
      await tester.enterText(find.byKey(const Key('guestLink')), 'https://example.com/g/$room');
      await tester.tap(find.text('Next'));
      await tester.pump();
      expect(find.textContaining("isn't a SprigCast guest link"), findsOneWidget);

      await tester.enterText(find.byKey(const Key('guestLink')), 'https://guest.slothbloom.com/g/$room');
      await tester.tap(find.text('Next'));
      await tester.pump();
      expect(find.text('Join'), findsOneWidget);
      expect(find.text('Front Camera'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('guestName')), 'Moss');
      await shot('greenroom');

      await tester.runAsync(() async {
        await tester.tap(find.text('Join'));
        await flush();
      });
      await tester.pump();
      expect(find.text('Waiting for the streamer…'), findsOneWidget);
      expect(find.text('Leave'), findsOneWidget);

      await tester.runAsync(() async {
        t.socket.say({'type': 'ready', 'stun': 'stun:x'});
        await flush();
        t.peers.last.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateConnected);
      });
      await tester.pump();
      expect(find.text('ON WITH THE STREAMER'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot('live');

      await tester.tap(find.text('Leave'));
      await tester.pump();
      expect(find.text('You left.'), findsOneWidget);
      expect(find.text('Join Again'), findsOneWidget);

      // same Wi-Fi as the PC: its own words (user 2026-12-14)
      await tester.runAsync(() async {
        await t.call.join('Moss');
        await flush();
        t.socket.say({'type': 'ready', 'stun': 'stun:x'});
        await flush();
        final pc = t.peers.last;
        pc.onIceCandidate!(
          RTCIceCandidate('candidate:2 1 udp 1686 203.0.113.7 4 typ srflx raddr 0.0.0.0 rport 0', '0', 0),
        );
        t.socket.say({
          'type': 'ice',
          'candidate': {
            'candidate': 'candidate:4 1 udp 1686 203.0.113.7 5 typ srflx',
            'sdpMid': '0',
            'sdpMLineIndex': 0,
          },
        });
        await flush();
        pc.onIceConnectionState!(RTCIceConnectionState.RTCIceConnectionStateFailed);
      });
      await tester.pump();
      expect(find.text(guestSameWifi), findsOneWidget);
      expect(find.text('• ${guestSameWifiTips.first}'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot('samewifi');
    });
  }
}
