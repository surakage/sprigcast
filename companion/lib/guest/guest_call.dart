// Join As A Guest: this phone joins a streamer's SprigCast Guest link (guest.slothbloom.com) with its camera and
// mic, like the browser guest page but with the phone's own camera picks. ONE guest per link (user 2026-12-10:
// "If they want more they can use official programs for it").
//
// The Guest link Worker (integrations/guest-link/worker.js) only passes a few short messages: the guest sends its
// name, both get "ready", the guest offers, the streamer's host page answers, ICE candidates pass until the call
// goes direct. Picture and sound go straight to the streamer's PC (free STUN only, no relay), so a network that
// blocks direct calls can't connect: after CONNECT_S we say so with the same tips as the browser page.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:wakelock_plus/wakelock_plus.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

/// The only place a guest link may point (the app never joins another server).
const guestHost = 'guest.slothbloom.com';

final _room = RegExp(r'^[A-Za-z0-9_-]{16}$');

/// The room in a guest link (`https://guest.slothbloom.com/g/<room>`) or a bare room id; null when it isn't one.
String? guestRoom(String text) {
  final t = text.trim();
  if (_room.hasMatch(t)) return t;
  final uri = Uri.tryParse(t.startsWith('http') ? t : 'https://$t');
  if (uri == null || uri.host.toLowerCase() != guestHost) return null;
  final parts = uri.pathSegments.where((p) => p.isNotEmpty).toList();
  if (parts.length == 2 && parts[0] == 'g' && _room.hasMatch(parts[1])) return parts[1];
  return null;
}

enum GuestState { idle, starting, waiting, connecting, live, failed, ended }

const guestFailed = "Couldn't connect: this network blocks direct calls.";
const guestTips = [
  'Try another network, like home Wi-Fi instead of work or school.',
  'Turn off any VPN.',
  "Use your phone's hotspot.",
];

typedef SocketMaker = WebSocketChannel Function(Uri url);
typedef PeerMaker = Future<RTCPeerConnection> Function(Map<String, dynamic> config);
typedef MediaMaker = Future<MediaStream> Function(Map<String, dynamic> constraints);

class GuestCall extends ChangeNotifier {
  GuestCall(this.room, {SocketMaker? socket, PeerMaker? peer, MediaMaker? media, this.connectS = 20})
    : _socket = socket ?? WebSocketChannel.connect,
      _peer = peer ?? createPeerConnection,
      _media = media ?? navigator.mediaDevices.getUserMedia;

  final String room;
  final int connectS;
  final SocketMaker _socket;
  final PeerMaker _peer;
  final MediaMaker _media;

  GuestState state = GuestState.idle;
  String note = 'Not joined yet.';
  bool back = false; // front camera first: a guest shows their face
  bool mic = true;
  bool tips = false; // show the network tips (a blocked network)

  MediaStream? stream;
  RTCPeerConnection? _pc;
  WebSocketChannel? _ws;
  StreamSubscription? _sub;
  Timer? _ping, _connectTimer;
  bool _done = false;

  bool get inCall => state == GuestState.waiting || state == GuestState.connecting || state == GuestState.live;

  void _set(GuestState s, String words, {bool tips = false}) {
    state = s;
    note = words;
    this.tips = tips;
    notifyListeners();
  }

  Map<String, dynamic> _constraints() => {
    'video': {
      'facingMode': back ? 'environment' : 'user',
      'width': {'ideal': 1280},
      'height': {'ideal': 720},
      'frameRate': {'ideal': 30, 'max': 30},
    },
    // a guest talks with the streamer: the phone's own echo and noise cleaning help here
    'audio': {'echoCancellation': true, 'noiseSuppression': true, 'autoGainControl': true},
  };

  /// The camera and mic for the preview, before joining (the green room).
  Future<bool> preview() async {
    if (stream != null) return true;
    try {
      stream = await _media(_constraints());
      _applyMic();
      notifyListeners();
      return true;
    } catch (e) {
      debugPrint('GuestCall: no camera or mic: $e');
      _set(GuestState.failed, 'The camera or mic didn\'t start. Allow both for SprigCast Companion and try again.');
      return false;
    }
  }

  /// Joins the link under [name].
  Future<void> join(String name) async {
    if (inCall) return;
    _done = false;
    _set(GuestState.starting, 'Starting…');
    if (!await preview()) return;
    WakelockPlus.enable().catchError((_) {});
    final ws = _socket(Uri.parse('wss://$guestHost/v1/room/$room?role=guest'));
    _ws = ws;
    _set(GuestState.waiting, 'Waiting for the streamer…');
    _sub = ws.stream.listen(
      (m) => _message(m, name),
      onDone: () {
        _ping?.cancel();
        if (!_done && state != GuestState.failed && state != GuestState.ended) {
          _drop();
          _set(GuestState.ended, 'Lost the link to the streamer. Tap Join to try again.');
        }
      },
      onError: (_) {},
    );
    try {
      ws.sink.add(jsonEncode({'type': 'name', 'name': name.trim()}));
    } catch (_) {}
    _ping = Timer.periodic(const Duration(seconds: 30), (_) {
      try {
        ws.sink.add('ping');
      } catch (_) {}
    });
  }

  void _send(Map<String, dynamic> data) {
    try {
      _ws?.sink.add(jsonEncode(data));
    } catch (_) {}
  }

  Future<void> _message(dynamic raw, String name) async {
    if (raw is! String || raw == 'pong') return;
    final Map<String, dynamic> data;
    try {
      data = jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    switch (data['type']) {
      case 'error':
      case 'ended':
        _done = true;
        _drop();
        _set(GuestState.ended, _sentence('${data['why'] ?? 'This guest link has ended.'}'));
      case 'left':
        await _closePeer();
        _set(GuestState.waiting, 'The streamer stepped away. Waiting for them…');
      case 'ready':
        await _offer('${data['stun'] ?? 'stun:stun.cloudflare.com:3478'}');
      case 'answer':
        final sdp = data['sdp'];
        if (_pc != null && sdp is Map) {
          await _pc!.setRemoteDescription(RTCSessionDescription('${sdp['sdp']}', '${sdp['type'] ?? 'answer'}'));
        }
      case 'ice':
        final c = data['candidate'];
        if (_pc != null && c is Map) {
          try {
            await _pc!.addCandidate(
              RTCIceCandidate('${c['candidate']}', c['sdpMid'] as String?, (c['sdpMLineIndex'] as num?)?.toInt()),
            );
          } catch (_) {}
        }
    }
  }

  /// The Worker's words start lower case ("this guest link has ended: ..."): shown as a sentence.
  static String _sentence(String s) {
    if (s.isEmpty) return s;
    final t = s[0].toUpperCase() + s.substring(1);
    return t.endsWith('.') ? t : '$t.';
  }

  Future<void> _offer(String stun) async {
    await _closePeer();
    _set(GuestState.connecting, 'Connecting…');
    final pc = await _peer({
      'iceServers': [
        {'urls': stun},
      ],
      'sdpSemantics': 'unified-plan',
    });
    _pc = pc;
    pc.onIceCandidate = (c) {
      if (c.candidate == null) return;
      _send({
        'type': 'ice',
        'candidate': {'candidate': c.candidate, 'sdpMid': c.sdpMid, 'sdpMLineIndex': c.sdpMLineIndex},
      });
    };
    pc.onIceConnectionState = (s) {
      if (!identical(pc, _pc)) return;
      if (s == RTCIceConnectionState.RTCIceConnectionStateConnected ||
          s == RTCIceConnectionState.RTCIceConnectionStateCompleted) {
        _connectTimer?.cancel();
        _set(GuestState.live, "You're on. The streamer can see and hear you.");
      } else if (s == RTCIceConnectionState.RTCIceConnectionStateFailed) {
        _blocked();
      } else if (s == RTCIceConnectionState.RTCIceConnectionStateDisconnected && state == GuestState.live) {
        _set(GuestState.connecting, 'Connecting…');
      }
    };
    final s = stream;
    if (s != null) {
      for (final t in s.getTracks()) {
        await pc.addTrack(t, s);
      }
    }
    _connectTimer?.cancel();
    _connectTimer = Timer(Duration(seconds: connectS), () {
      if (identical(pc, _pc) && state != GuestState.live) _blocked();
    });
    final offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    _send({
      'type': 'offer',
      'sdp': {'type': offer.type, 'sdp': offer.sdp},
    });
  }

  void _blocked() {
    _done = true;
    _drop();
    _set(GuestState.failed, guestFailed, tips: true);
  }

  /// Front or back camera, also during the call.
  Future<void> flip() async {
    back = !back;
    final video = stream?.getVideoTracks();
    if (video != null && video.isNotEmpty) {
      try {
        await Helper.switchCamera(video.first);
      } catch (e) {
        debugPrint('GuestCall: camera flip: $e');
      }
    }
    notifyListeners();
  }

  void toggleMic() {
    mic = !mic;
    _applyMic();
    notifyListeners();
  }

  void _applyMic() {
    for (final t in stream?.getAudioTracks() ?? const <MediaStreamTrack>[]) {
      t.enabled = mic;
    }
  }

  Future<void> _closePeer() async {
    _connectTimer?.cancel();
    final pc = _pc;
    _pc = null;
    if (pc != null) {
      try {
        await pc.close();
      } catch (_) {}
    }
  }

  void _drop() {
    _ping?.cancel();
    _closePeer();
    _sub?.cancel();
    _sub = null;
    try {
      _ws?.sink.close();
    } catch (_) {}
    _ws = null;
    WakelockPlus.disable().catchError((_) {});
  }

  /// Leaves the call; the camera stays on for the preview so the guest can join again.
  void leave() {
    _done = true;
    _drop();
    _set(GuestState.ended, 'You left.');
  }

  @override
  void dispose() {
    _done = true;
    _drop();
    for (final t in stream?.getTracks() ?? const <MediaStreamTrack>[]) {
      t.stop();
    }
    stream?.dispose();
    stream = null;
    super.dispose();
  }
}
