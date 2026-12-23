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
import 'package:web_socket_channel/web_socket_channel.dart';

import '../feel.dart';
import '../log.dart';
import '../i18n.dart';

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

/// A call that was on dropped and is trying again (up to 30 s).
String get guestTryingAgain => t('Lost the link for a moment. Trying again…');
String get guestFailed => t("Couldn't connect: this network blocks direct calls.");
List<String> get guestTips => [
  t('Try another network, like home Wi-Fi instead of work or school.'),
  t('Turn off any VPN.'),
  t("Use your phone's hotspot."),
];

/// Away: the phone is in its room but SprigCast's side hasn't come.
String get awayNoPc => t(
  "SprigCast on your PC isn't answering yet. Make sure it's open and Camera From Anywhere is on for this phone. Still waiting…",
);

/// Away: SprigCast never came, so the camera, mic and screen-on stop instead of running until the battery is gone.
String get awayGaveUp => t(
  "SprigCast on your PC never answered, so the camera stopped to save your battery. Tap Send Again when it's open.",
);

/// User 2026-12-14: on the same Wi-Fi as the streamer's PC the blocked-network tips fit nothing. The PC's page hides
/// its home address (a ".local" name this phone can't look up), so the call has to go out and back in through the
/// router, which many home routers don't allow. Seen as: our public address is the PC's public address.
String get guestSameWifi => t("Couldn't connect to the streamer's PC from the same Wi-Fi.");
List<String> get guestSameWifiTips => [t('Switch this phone to mobile data and tap Join again.')];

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
  GuestCall(
    this.room, {
    SocketMaker? socket,
    PeerMaker? peer,
    MediaMaker? media,
    this.connectS = 20,
    this.retryS = 30,
    this.iceWaitMs = 5000,
    String? pass,
    this.awayWaitS = 30,
    this.awayGiveUpS = 600,
  }) : away = pass != null,
       _pass = pass ?? '',
       note = pass != null ? t('Not sending') : t('Not joined yet.'),
       _socket = socket ?? WebSocketChannel.connect,
       _peer = peer ?? createPeerConnection,
       _media = media ?? navigator.mediaDevices.getUserMedia;

  final String room;
  final int connectS;

  /// Camera From Anywhere (lib/guest/away.dart): this phone's own private room, joined with the pass the PC gave it
  /// at home. No Let In, and the other end is SprigCast itself, which opens its side when the phone knocks.
  final bool away;

  /// Away: SprigCast's side hasn't opened after this long (PC off, SprigCast closed, or the switch off).
  final int awayWaitS;

  /// Away: still nobody after this long, so the call stops (camera, mic and the screen kept on all cost battery).
  final int awayGiveUpS;

  /// A call that was on and dropped (Wi-Fi blip, guest server hiccup) tries again for this long.
  final int retryS;

  /// A live call that loses its link this long gets a new offer (ICE often comes back by itself first).
  final int iceWaitMs;
  final SocketMaker _socket;
  final PeerMaker _peer;
  final MediaMaker _media;

  GuestState state = GuestState.idle;
  String note;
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
  Timer? _ping, _connectTimer, _retryTimer, _iceTimer, _awayTimer;
  bool _done = false;

  /// The page closed (disposed).
  bool _gone = false;

  String _name = '';

  /// This link's pass, once the streamer let this phone in: a drop comes straight back in, with nobody at the PC to
  /// press Let In again. Kept in memory for this link only, never logged.
  String _pass;
  String _stun = 'stun:stun.cloudflare.com:3478';
  bool _wasLive = false; // the call was on once: a drop is a blip, not a blocked network
  DateTime? _lostAt; // first drop of this blip
  int _tries = 0;

  /// Trying again after a drop (shown as Connecting, with its own words).
  bool get retrying => _lostAt != null;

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
      final got = await _media(_constraints());
      if (_gone) {
        // the page closed while the camera was still opening: it must not stay on
        for (final track in got.getTracks()) {
          await track.stop();
        }
        await got.dispose();
        return false;
      }
      stream = got;
      _applyMic();
      notifyListeners();
      return true;
    } catch (e) {
      debugPrint('GuestCall: no camera or mic: $e');
      if (_gone) return false;
      _set(GuestState.failed, t('The camera or mic didn\'t start. Allow both for SprigCast Companion and try again.'));
      return false;
    }
  }

  /// Joins the link under [name].
  Future<void> join(String name) async {
    if (inCall) return;
    _done = false;
    _wasLive = false;
    _lostAt = null;
    _tries = 0;
    _name = name.trim();
    _set(GuestState.starting, t('Starting…'));
    PhoneLog.add('guest: joining a link');
    if (!await preview()) {
      if (_gone) return;
      PhoneLog.add('guest: camera or mic did not start');
      return;
    }
    _open();
  }

  void _open() {
    KeepAwake.want('guest', true);
    final ws = _socket(Uri.parse('wss://$guestHost/v1/room/$room?role=guest'));
    _ws = ws;
    if (!retrying) _set(GuestState.waiting, _waitingWords);
    _waitForPc();
    _sub = ws.stream.listen(
      (m) => _message(m),
      onDone: () {
        if (!identical(ws, _ws)) return;
        _ping?.cancel();
        if (!_done && state != GuestState.failed && state != GuestState.ended) {
          PhoneLog.add('guest: link to the guest server closed (${ws.closeCode ?? 'no code'})');
          _lost();
        }
      },
      onError: (e) => PhoneLog.add('guest: guest server error: ${e.runtimeType}'),
    );
    try {
      ws.sink.add(
        jsonEncode({
          'type': 'name',
          'name': _name,
          if (_pass.isNotEmpty) 'pass': _pass,
          if (away) 'device': defaultTargetPlatform.name,
        }),
      );
    } catch (_) {}
    _ping = Timer.periodic(const Duration(seconds: 30), (_) {
      try {
        ws.sink.add('ping');
      } catch (_) {}
    });
  }

  String get _waitingWords => away ? t('Waiting for SprigCast on your PC…') : t('Waiting for the streamer…');

  /// Away: say so when SprigCast's side doesn't open (keeps waiting: it comes the moment SprigCast does).
  void _waitForPc() {
    _awayTimer?.cancel();
    if (!away) return;
    _awayTimer = Timer(Duration(seconds: awayWaitS), () {
      if (_done || state != GuestState.waiting) return;
      PhoneLog.add('guest: SprigCast not here after $awayWaitS s, still waiting');
      _set(GuestState.waiting, awayNoPc);
      _awayTimer = Timer(Duration(seconds: (awayGiveUpS - awayWaitS).clamp(0, awayGiveUpS)), () {
        if (_done || state != GuestState.waiting) return;
        PhoneLog.add('guest: SprigCast not here after $awayGiveUpS s, stopped');
        leave();
        _set(GuestState.ended, awayGaveUp);
      });
    });
  }

  void _send(Map<String, dynamic> data) {
    try {
      _ws?.sink.add(jsonEncode(data));
    } catch (_) {}
  }

  /// A drop: try again for [retryS] seconds (1, 2, 4, 8 s apart), then say so.
  void _lost() {
    _iceTimer?.cancel();
    _retryTimer?.cancel();
    _drop();
    final now = DateTime.now();
    _lostAt ??= now;
    final gone = now.difference(_lostAt!).inMilliseconds;
    if (_done || gone >= retryS * 1000) {
      PhoneLog.add('guest: gave up trying again after ${gone ~/ 1000} s ($_tries tries)');
      _done = true;
      _lostAt = null;
      _set(GuestState.ended, t('Lost the link to the streamer. Tap Join to try again.'));
      return;
    }
    final wait = [1, 2, 4, 8][_tries.clamp(0, 3)] * 1000;
    _tries++;
    PhoneLog.add('guest: trying again in ${wait ~/ 1000} s (try $_tries)');
    _set(GuestState.connecting, guestTryingAgain);
    _retryTimer = Timer(Duration(milliseconds: wait.clamp(0, retryS * 1000 - gone)), () {
      if (_done || !retrying) return;
      _open();
    });
  }

  /// The call is on again: the blip is over.
  void _back() {
    if (_lostAt != null) {
      PhoneLog.add('guest: back after ${DateTime.now().difference(_lostAt!).inMilliseconds} ms ($_tries tries)');
    }
    _lostAt = null;
    _tries = 0;
    _retryTimer?.cancel();
    _iceTimer?.cancel();
  }

  Future<void> _message(dynamic raw) async {
    if (raw is! String || raw == 'pong') return;
    final Map<String, dynamic> data;
    try {
      data = jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    switch (data['type']) {
      case 'error' when retrying:
        // the guest server may still hold the dropped link for a moment ("someone is already on")
        PhoneLog.add('guest: link said error while trying again');
        _lost();
      case 'error':
      case 'ended':
        PhoneLog.add('guest: link said ${data['type']}');
        _done = true;
        _drop();
        _set(GuestState.ended, _sentence('${data['why'] ?? t('This guest link has ended.')}'));
      case 'asking':
        // a knock: the streamer has to press Let In (also after a drop when the pass is no good, so nothing here
        // keeps counting down)
        PhoneLog.add('guest: asking to be let in');
        _lostAt = null;
        _tries = 0;
        _set(GuestState.waiting, t('Asking the streamer to let you in…'));
      case 'admitted':
        PhoneLog.add('guest: let in');
        // a phone room hands no pass back: this phone already has its own
        if (data['pass'] != null) _pass = '${data['pass']}';
        if (!retrying) _set(GuestState.waiting, _waitingWords);
      case 'left':
        PhoneLog.add('guest: the streamer\'s page left');
        _back();
        await _closePeer();
        _waitForPc();
        _set(GuestState.waiting, away ? _waitingWords : t('The streamer stepped away. Waiting for them…'));
      case 'ready':
        PhoneLog.add('guest: streamer\'s page is here, calling');
        _awayTimer?.cancel();
        _stun = '${data['stun'] ?? _stun}';
        await _offer(_stun);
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
    _set(GuestState.connecting, retrying ? guestTryingAgain : t('Connecting…'));
    final pc = await _peer({
      'iceServers': [
        {'urls': stun},
      ],
      'sdpSemantics': 'unified-plan',
    });
    if (_done) return pc.close(); // left meanwhile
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
        _wasLive = true;
        _back();
        if (state != GuestState.live) {
          PhoneLog.add(
            'guest: on; phone sent ${_counts(_ours)}; PC sent ${_counts(_theirs)} ($_theirHidden hidden as .local)',
          );
        }
        _set(GuestState.live, away ? t('Live in SprigCast') : t("You're on. The streamer can see and hear you."));
      } else if (s == RTCIceConnectionState.RTCIceConnectionStateFailed) {
        _wasLive ? _reoffer() : _blocked();
      } else if (s == RTCIceConnectionState.RTCIceConnectionStateDisconnected && state == GuestState.live) {
        _lostAt ??= DateTime.now();
        _set(GuestState.connecting, guestTryingAgain);
        _iceTimer?.cancel();
        _iceTimer = Timer(Duration(milliseconds: iceWaitMs), () {
          if (identical(pc, _pc) && state != GuestState.live) _reoffer();
        });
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
        _wasLive ? _reoffer() : _blocked();
      }
    });
    final offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    _send({
      'type': 'offer',
      'sdp': {'type': offer.type, 'sdp': offer.sdp},
    });
  }

  /// A call that was on lost its link: a new offer on the same guest server link while time is left.
  Future<void> _reoffer() async {
    _iceTimer?.cancel();
    _lostAt ??= DateTime.now();
    final gone = DateTime.now().difference(_lostAt!).inMilliseconds;
    if (_ws == null || gone >= retryS * 1000) {
      _lost();
      return;
    }
    _tries++;
    PhoneLog.add('guest: call link lost, new offer (try $_tries)');
    await _offer(_stun);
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
    _awayTimer?.cancel();
    _closePeer();
    _sub?.cancel();
    _sub = null;
    try {
      _ws?.sink.close();
    } catch (_) {}
    _ws = null;
    KeepAwake.want('guest', false);
  }

  /// Leaves the call; the camera stays on for the preview so the guest can join again.
  void leave() {
    _done = true;
    _lostAt = null;
    _retryTimer?.cancel();
    _iceTimer?.cancel();
    _drop();
    _set(GuestState.ended, away ? t('Stopped.') : t('You left.'));
  }

  @override
  void dispose() {
    _done = true;
    _gone = true;
    _retryTimer?.cancel();
    _iceTimer?.cancel();
    _drop();
    for (final t in stream?.getTracks() ?? const <MediaStreamTrack>[]) {
      t.stop();
    }
    stream?.dispose();
    stream = null;
    super.dispose();
  }
}
