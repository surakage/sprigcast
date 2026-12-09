// Sends the phone's camera (and mic) to a Phone Camera leaf over WebRTC, the same way SprigCast's own phone page
// does: home network only (no outside servers, not even to find a route), one whole offer, SprigCast answers.
import 'dart:async';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';

import 'camera_link.dart';

enum Sending { off, starting, waiting, live, retrying, failed }

class CameraSender extends ChangeNotifier {
  CameraSender(this.signal);

  final CameraSignal signal;
  final RTCVideoRenderer preview = RTCVideoRenderer();
  Sending state = Sending.off;
  String note = 'Not sending';
  bool back = true;
  bool mic = true;
  int height = 720; // 720 or 1080

  MediaStream? _stream;
  RTCPeerConnection? _pc;
  Timer? _again;
  bool _running = false;
  int _offer = 0;
  bool _ready = false;

  Future<void> _set(Sending next, String text) async {
    state = next;
    note = text;
    notifyListeners();
  }

  Future<void> start() async {
    if (!_ready) {
      await preview.initialize();
      _ready = true;
    }
    _running = true;
    _again?.cancel();
    await _set(Sending.starting, 'Starting the camera…');
    try {
      await _stopMedia();
      final width = (height * 16 / 9).round();
      _stream = await navigator.mediaDevices.getUserMedia({
        'video': {
          'facingMode': back ? 'environment' : 'user',
          'width': {'ideal': width},
          'height': {'ideal': height},
          'frameRate': {'ideal': 30, 'max': 30},
        },
        'audio': mic ? {'echoCancellation': false, 'noiseSuppression': false, 'autoGainControl': false} : false,
      });
    } catch (_) {
      _running = false;
      await _set(Sending.failed, 'The camera couldn\'t start. Allow the camera (and mic) for SprigCast.');
      return;
    }
    preview.srcObject = _stream;
    final pc = await createPeerConnection({'iceServers': <Map<String, dynamic>>[], 'sdpSemantics': 'unified-plan'});
    _pc = pc;
    for (final track in _stream!.getTracks()) {
      final sender = await pc.addTrack(track, _stream!);
      if (track.kind == 'video') {
        final p = sender.parameters;
        p.encodings = [RTCRtpEncoding(maxBitrate: height >= 1080 ? 6000000 : 3500000, maxFramerate: 30)];
        p.degradationPreference = RTCDegradationPreference.MAINTAIN_FRAMERATE;
        await sender.setParameters(p).catchError((_) => false);
      }
    }
    pc.onConnectionState = (s) {
      if (s == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
        _set(Sending.live, 'Live in SprigCast');
        signal.state('live');
      } else if (s == RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
          s == RTCPeerConnectionState.RTCPeerConnectionStateDisconnected) {
        signal.state('ended');
        _retry('Lost SprigCast. Trying again…');
      }
    };
    final gathered = Completer<void>();
    pc.onIceGatheringState = (s) {
      if (s == RTCIceGatheringState.RTCIceGatheringStateComplete && !gathered.isCompleted) gathered.complete();
    };
    await pc.setLocalDescription(await pc.createOffer());
    await gathered.future.timeout(const Duration(milliseconds: 2500), onTimeout: () {});
    await _set(Sending.waiting, 'Waiting for SprigCast…');
    try {
      final local = await pc.getLocalDescription();
      final mine = _offer = await signal.offer(local!.sdp!);
      for (var i = 0; i < 120 && _running && mine == _offer; i++) {
        final sdp = await signal.answer(mine);
        if (sdp != null) {
          await pc.setRemoteDescription(RTCSessionDescription(sdp, 'answer'));
          return;
        }
        await Future.delayed(const Duration(milliseconds: 500));
      }
      if (_running && mine == _offer) _retry("SprigCast didn't answer. Is the Phone Camera leaf in a bloom?");
    } on CameraError catch (e) {
      if (e.kind == 'unpaired' || e.kind == 'changedCertificate') {
        await stop(quiet: true);
        await _set(Sending.failed, e.message);
        rethrow;
      }
      _retry(e.message);
    }
  }

  void _retry(String text) {
    _set(Sending.retrying, text);
    _again?.cancel();
    if (_running) _again = Timer(const Duration(seconds: 3), start);
  }

  Future<void> _stopMedia() async {
    await _pc?.close();
    _pc = null;
    for (final t in _stream?.getTracks() ?? <MediaStreamTrack>[]) {
      await t.stop();
    }
    await _stream?.dispose();
    _stream = null;
  }

  Future<void> stop({bool quiet = false}) async {
    _running = false;
    _again?.cancel();
    await _stopMedia();
    if (_ready) preview.srcObject = null;
    if (!quiet) await signal.state('ended');
    await _set(Sending.off, 'Not sending');
  }

  /// Back/front while sending: swaps the camera in place, without a new connection.
  Future<void> flip() async {
    back = !back;
    final video = _stream?.getVideoTracks();
    if (video != null && video.isNotEmpty) {
      await Helper.switchCamera(video.first);
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _running = false;
    _again?.cancel();
    _stopMedia();
    if (_ready) preview.dispose();
    signal.close();
    super.dispose();
  }
}
