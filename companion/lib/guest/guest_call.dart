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

import '../log.dart';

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

/// User 2026-12-14: on the same Wi-Fi as the streamer's PC the blocked-network tips fit nothing. The PC's page hides
/// its home address (a ".local" name this phone can't look up), so the call has to go out and back in through the
/// router, which many home routers don't allow. Seen as: our public address is the PC's public address.
const guestSameWifi = "Couldn't connect to the streamer's PC from the same Wi-Fi.";
const guestSameWifiTips = ['Switch this phone to mobile data and tap Join again.'];

/// What a candidate line says, for counting (types only: addresses never leave this file or reach the log).
@visibleForTesting
({String type, String address, bool hidden})? candidateParts(String line) {
  final f = line.trim().split(RegExp(r'\s+'));
  final typ = f.indexOf('typ');
  if (f.length < 8 || typ < 0 || typ + 1 >= f.length) return null;
  final address = f[4];
  return (type: f[typ + 1], address: address, hidden: address.toLowerCase().endsWith('.local'));
}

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

  /// Same public address as the streamer's PC when the call failed (both behind one router).
  bool sameWifi = false;
  List<String> get tipLines => sameWifi ? guestSameWifiTips : guestTips;

  // candidates this call, by type (counts only for the log); public addresses compared, never logged
  final Map<String, int> _ours = {}, _theirs = {};
  final Set<String> _ourPublic = {}, _theirPublic = {};
  int _theirHidden = 0;
  DateTime? _offerAt;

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
    PhoneLog.add('guest: joining a link');
    if (!await preview()) {
      PhoneLog.add('guest: camera or mic did not start');
      return;
    }
    WakelockPlus.enable().catchError((_) {});
    final ws = _socket(Uri.parse('wss://$guestHost/v1/room/$room?role=guest'));
    _ws = ws;
    _set(GuestState.waiting, 'Waiting for the streamer…');
    _sub = ws.stream.listen(
      (m) => _message(m, name),
      onDone: () {
        _ping?.cancel();
        if (!_done && state != GuestState.failed && state != GuestState.ended) {
          PhoneLog.add('guest: link to the guest server closed (${ws.closeCode ?? 'no code'})');
          _drop();
          _set(GuestState.ended, 'Lost the link to the streamer. Tap Join to try again.');
        }
      },
      onError: (e) => PhoneLog.add('guest: guest server error: ${e.runtimeType}'),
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
        PhoneLog.add('guest: link said ${data['type']}');
        _done = true;
        _drop();
        _set(GuestState.ended, _sentence('${data['why'] ?? 'This guest link has ended.'}'));
      case 'left':
        PhoneLog.add('guest: the streamer\'s page left');
        await _closePeer();
        _set(GuestState.waiting, 'The streamer stepped away. Waiting for them…');
      case 'ready':
        PhoneLog.add('guest: streamer\'s page is here, calling');
        await _offer('${data['stun'] ?? 'stun:stun.cloudflare.com:3478'}');
      case 'answer':
        final sdp = data['sdp'];
        if (_pc != null && sdp is Map) {
          PhoneLog.add('guest: answer back after ${_sinceOffer()} ms');
          await _pc!.setRemoteDescription(RTCSessionDescription('${sdp['sdp']}', '${sdp['type'] ?? 'answer'}'));
        }
      case 'ice':
        final c = data['candidate'];
        if (_pc != null && c is Map) {
          _count(_theirs, '${c['candidate']}', _theirPublic, theirs: true);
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
    _ours.clear();
    _theirs.clear();
    _ourPublic.clear();
    _theirPublic.clear();
    _theirHidden = 0;
    sameWifi = false;
    _offerAt = DateTime.now();
    pc.onIceCandidate = (c) {
      if (c.candidate == null) return;
      _count(_ours, c.candidate!, _ourPublic);
      _send({
        'type': 'ice',
        'candidate': {'candidate': c.candidate, 'sdpMid': c.sdpMid, 'sdpMLineIndex': c.sdpMLineIndex},
      });
    };
    pc.onIceConnectionState = (s) {
      if (!identical(pc, _pc)) return;
      PhoneLog.add(
        'guest: call ${s.name.replaceFirst('RTCIceConnectionState', '').toLowerCase()} after ${_sinceOffer()} ms',
      );
      if (s == RTCIceConnectionState.RTCIceConnectionStateConnected ||
          s == RTCIceConnectionState.RTCIceConnectionStateCompleted) {
        _connectTimer?.cancel();
        if (state != GuestState.live) {
          PhoneLog.add(
            'guest: on; phone sent ${_counts(_ours)}; PC sent ${_counts(_theirs)} ($_theirHidden hidden as .local)',
          );
        }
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
      if (identical(pc, _pc) && state != GuestState.live) {
        PhoneLog.add('guest: not connected after $connectS s');
        _blocked();
      }
    });
    final offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    _send({
      'type': 'offer',
      'sdp': {'type': offer.type, 'sdp': offer.sdp},
    });
  }

  int _sinceOffer() => _offerAt == null ? 0 : DateTime.now().difference(_offerAt!).inMilliseconds;

  void _count(Map<String, int> into, String line, Set<String> public, {bool theirs = false}) {
    final p = candidateParts(line);
    if (p == null) return;
    into[p.type] = (into[p.type] ?? 0) + 1;
    if (p.type == 'srflx') public.add(p.address);
    if (theirs && p.hidden) _theirHidden++;
  }

  String _counts(Map<String, int> m) => m.isEmpty ? 'none' : m.entries.map((e) => '${e.value} ${e.key}').join(', ');

  void _blocked() {
    sameWifi = _ourPublic.isNotEmpty && _ourPublic.any(_theirPublic.contains);
    PhoneLog.add(
      'guest: failed; phone sent ${_counts(_ours)}; PC sent ${_counts(_theirs)} ($_theirHidden hidden as .local); '
      'same public address ${sameWifi ? 'yes' : (_theirPublic.isEmpty || _ourPublic.isEmpty ? 'unknown' : 'no')}',
    );
    _done = true;
    _drop();
    _set(GuestState.failed, sameWifi ? guestSameWifi : guestFailed, tips: true);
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
