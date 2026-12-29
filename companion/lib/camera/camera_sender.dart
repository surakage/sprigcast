// Sends the phone's camera (and mic), or its screen, to a Phone Camera leaf over WebRTC, the same way SprigCast's
// own phone page does: home network only (no outside servers, not even to find a route), one whole offer,
// SprigCast answers.
import 'dart:async';
import 'dart:math';

import 'package:flutter/services.dart';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';

import '../log.dart';
import 'camera_link.dart';
import '../i18n.dart';

enum Sending { off, starting, waiting, live, retrying, failed }

class CameraSender extends ChangeNotifier {
  CameraSender(this.signal, {this.screen = false, this.iPhone = false, @visibleForTesting this.capture});

  /// Tests: the camera's tracks, instead of a real camera.
  final Future<MediaStream> Function()? capture;

  final CameraSignal signal;

  /// The phone's screen (Android MediaProjection, iPhone broadcast extension) instead of its camera.
  final bool screen;

  /// Running on an iPhone: the screen comes from the ScreenShare broadcast extension, no foreground service.
  final bool iPhone;

  /// The screen's long side in pixels, so a screen share is scaled down to [height]'s size, not sent full size.
  int screenLongSide = 0;
  final RTCVideoRenderer preview = RTCVideoRenderer();
  Sending state = Sending.off;
  String note = t('Not sending');

  /// When this share first went live in SprigCast (kept through reconnects), for the timer on the Camera/Screen tab.
  DateTime? liveSince;
  bool back = true;
  bool mic = true;

  /// The loudest sound sent lately, 0..1 (about 10 readings a second), for the meter under Mic / Phone Sound.
  /// null while nothing reports a level (not sending, sound off, or a path that can't tell), so no meter shows.
  final ValueNotifier<double?> level = ValueNotifier(null);

  /// A new reading: up at once, down gently, so the bar doesn't flicker.
  void heard(double? peak) {
    if (peak == null || !peak.isFinite) return;
    if (muted) peak = 0;
    level.value = max(peak.clamp(0.0, 1.0), (level.value ?? 0) * 0.6);
  }

  Timer? _meter;
  RTCRtpSender? _soundSender;
  int height = 720; // 720 or 1080

  MediaStream? _stream;
  RTCPeerConnection? _pc;
  Timer? _again;
  bool _running = false;

  /// Counts every start and stop, so a start that was still waiting (the leaf, Android's yes, the camera) sees that
  /// Stop was tapped meanwhile and lets go, instead of sending after the stop.
  int _go = 0;
  int _offer = 0;
  bool _ready = false;
  Timer? _beat;

  Future<void> _set(Sending next, String text) async {
    if (next != state || text != note) PhoneLog.add('${screen ? 'screen' : 'camera'}: ${next.name} ($text)');
    // how long this share has gone, through short reconnects; a stop or a failure ends it
    if (next == Sending.live) liveSince ??= DateTime.now();
    if (next == Sending.off || next == Sending.failed) {
      liveSince = null;
      _meter?.cancel();
      level.value = null;
      paused = false;
    }
    if (next == Sending.off || next == Sending.failed) {
      // muted while sharing: the next share starts with the sound off too, as its button then says
      if (muted) mic = false;
      muted = false;
    }
    state = next;
    note = text;
    if (_serviceOn) _service.invokeMethod('update', _serviceWords()).catchError((_) => null);
    notifyListeners();
  }

  /// [again]: a retry after the link to SprigCast dropped. An Android screen share that still runs is kept and only
  /// reconnected, because a fresh capture needs a new "Start now" tap (Android gives each yes for one share), so a
  /// retry while nobody looks at the phone used to sit in "starting" until someone tapped it.
  Future<void> start({bool again = false}) async {
    final mine = ++_go;
    if (!again) _tries = 0;
    if (again && screen && !iPhone && !androidDirect && _stream != null && _stream!.getVideoTracks().isNotEmpty) {
      _running = true;
      _beat?.cancel();
      await _pc?.close();
      _pc = null;
      _soundSender = null;
      _meter?.cancel();
      await _set(Sending.starting, t('Reconnecting the screen share…'));
      await _connect();
      return;
    }
    _running = true;
    lost = false;
    _again?.cancel();
    _beat?.cancel();
    await _set(Sending.starting, screen ? t('Starting the screen share…') : t('Starting the camera…'));
    // the leaf first, before the screen or camera is captured: a SprigCast that was reset or a deleted leaf stops
    // here with "link it again", instead of capturing and retrying against a leaf that isn't there
    if (!again) {
      try {
        await signal.check(wanted: () => mine == _go);
      } on CameraError catch (e) {
        if (mine != _go) return;
        lost = e.kind == 'unpaired' || e.kind == 'changedCertificate' || e.kind == 'gone';
        _running = false;
        await _set(Sending.failed, e.message);
        return;
      }
    }
    if (mine != _go) return;
    if (!screen && await _cameraDirect(mine)) return;
    if (screen && iPhone && await _iPhoneDirect(mine)) return;
    if (screen && !iPhone && await _androidDirect(mine)) return;
    if (mine != _go) return;
    // the WebRTC preview only for WebRTC shares (the direct ones have their own or none)
    if (!_ready) {
      await preview.initialize();
      _ready = true;
    }
    try {
      await _stopMedia();
      final got = screen ? await _shareScreen() : await (capture ?? _openCamera)();
      if (mine != _go) {
        for (final track in got.getTracks()) {
          await track.stop();
        }
        await got.dispose();
        if (!_running) {
          await _stopMedia();
          await _background(false);
        }
        return;
      }
      _stream = got;
      _gate(); // a fresh capture starts with everything on: a mute or a Privacy Pause stays through a reconnect
    } catch (e) {
      if (mine != _go) return;
      debugPrint('CameraSender: ${screen ? 'screen share' : 'camera'} did not start: $e');
      _running = false;
      await _background(false);
      await _set(
        Sending.failed,
        screen
            ? (iPhone
                  ? t("Screen sharing didn't start. Tap Start Broadcast when your iPhone asks.")
                  : t("Screen sharing didn't start. Press Start Now when Android asks."))
            : t("The camera couldn't start. Allow the camera (and mic) for SprigCast."),
      );
      return;
    }
    preview.srcObject = _stream;
    await _connect();
  }

  Future<MediaStream> _openCamera() {
    final width = (height * 16 / 9).round();
    return navigator.mediaDevices.getUserMedia({
      'video': {
        'facingMode': back ? 'environment' : 'user',
        'width': {'ideal': width},
        'height': {'ideal': height},
        'frameRate': {'ideal': 30, 'max': 30},
      },
      'audio': mic ? {'echoCancellation': false, 'noiseSuppression': false, 'autoGainControl': false} : false,
    });
  }

  /// Android needs a running foreground service (with its notification) before the screen can be captured.
  /// iPhone: "broadcast" opens iOS's Start Broadcast sheet; the ScreenShare extension (ios/ScreenShare) then hands
  /// the whole screen to the app over a local socket. Without it iOS would only capture this app's own screen.
  Future<MediaStream> _shareScreen() async {
    if (iPhone) {
      return navigator.mediaDevices.getDisplayMedia({
        'video': {'deviceId': 'broadcast'},
        'audio': false,
      });
    }
    // Android 14+: a mediaProjection foreground service may only start AFTER the "Start now" yes, or Android kills
    // the app (S25, Android 16, 2026-12-09). So ask first; getDisplayMedia then uses that yes. Asked every time:
    // Android hands out each yes for one share only.
    if (!await Helper.requestCapturePermission()) throw StateError('screen capture refused');
    if (!await _background(true)) throw StateError('no foreground service');
    // Media mode, not call mode: call mode (flutter_webrtc's default) runs the phone's sound through call routing
    // and volume, so quieting the speaker didn't hold, and adds echo cancelling. No audio focus either, so a game's
    // music keeps playing.
    await Helper.setAndroidAudioConfiguration(
      AndroidAudioConfiguration(
        manageAudioFocus: false,
        androidAudioMode: AndroidAudioMode.normal,
        androidAudioStreamType: AndroidAudioStreamType.music,
        androidAudioAttributesUsageType: AndroidAudioAttributesUsageType.media,
        androidAudioAttributesContentType: AndroidAudioAttributesContentType.unknown,
      ),
    ).catchError((_) {});
    // The foreground service can take a moment to count as running; until then Android refuses the capture
    // ("Media projections require a foreground service"), which made the first tap fail (S25, 2026-12-09).
    MediaStream? display;
    for (var i = 0; display == null; i++) {
      try {
        display = await navigator.mediaDevices.getDisplayMedia({'video': true, 'audio': false});
      } catch (e) {
        if (i >= 4 || !'$e'.toLowerCase().contains('foreground service')) rethrow;
        debugPrint('CameraSender: waiting for the foreground service ($i)');
        await Future.delayed(Duration(milliseconds: 300 * (i + 1)));
      }
    }
    if (mic) await _addPhoneSound(display);
    return display;
  }

  static const _share = MethodChannel('sprigcast/share');

  /// iPhone screen straight from the ScreenShare extension to the leaf (H.264 + AAC in MPEG-TS, no WebRTC and no app
  /// in the path), when the leaf's /caps offers it. Older PCs keep the WebRTC share. iOS owns the broadcast after
  /// this: it stops from the red bar or Control Center.
  bool direct = false;

  /// The extension's phone sound level (Hawthorn: extension -> App Group -> Darwin note -> app), for the meter.
  Future<void> _onShare(MethodCall call) async {
    if (call.method != 'event' || !direct) return;
    final args = (call.arguments as Map).cast<String, dynamic>();
    if (args['state'] == 'level') heard(double.tryParse('${args['note'] ?? ''}'));
  }

  Map<String, Object?> _directHow = const {};

  Future<void> _setDirectLink(Map<String, Object?> how) => _share.invokeMethod('setDirectLink', {
    'url': signal.url.toString(),
    'key': signal.link.key,
    'fingerprint': signal.link.fingerprint,
    ...how,
  });

  /// The PC's address changed under a share: the iPhone's extension reads its link again on each try (Hawthorn PR
  /// 2206), so it gets the new one. Every other way asks [signal] for the address on each try already.
  void moved() {
    if (iPhone && direct) _setDirectLink(_directHow).catchError((_) {});
  }

  Future<bool> _iPhoneDirect(int mine) async {
    direct = false;
    final caps = await signal.caps();
    if (mine != _go) return true;
    final formats = (caps?['stream'] as List?) ?? const [];
    try {
      if (!formats.contains('mpegts-h264')) {
        await _share.invokeMethod('clearDirectLink');
        return false;
      }
      _share.setMethodCallHandler(_onShare);
      final how = {
        'audio': true,
        // lighter on the PC and Wi-Fi when SprigCast plays HEVC; the extension falls back to H.264 by itself
        if (formats.contains('mpegts-hevc')) 'video': 'hevc',
        'rotation': _turnNotes(caps),
      };
      _directHow = how;
      await _setDirectLink(how);
      if (mine != _go) return true;
      await _share.invokeMethod('showPicker');
    } on MissingPluginException {
      return false;
    } catch (e) {
      debugPrint('CameraSender: direct iPhone share did not start: $e');
      return false;
    }
    direct = true;
    await _set(Sending.waiting, t('Tap Start Broadcast when your iPhone asks.'));
    _watch?.cancel();
    _watch = Timer.periodic(const Duration(seconds: 1), (_) => _directStatus());
    return true;
  }

  Timer? _watch;
  bool _wasSharing = false;

  /// The extension's own word on the direct share: sharing, and why it ended.
  Future<void> _directStatus() async {
    try {
      final status = ((await _share.invokeMethod<Map>('status')) ?? const {}).cast<String, dynamic>();
      final sharing = status['sharing'] == true;
      if (status['state'] == 'waiting') {
        // SprigCast isn't showing this leaf (503, Hawthorn PR 1797): the extension waits, not a lost or ended share
        final note = '${status['note'] ?? ''}';
        if (state != Sending.waiting || this.note != note) await _set(Sending.waiting, note);
      } else if (sharing) {
        _wasSharing = true;
        if (state != Sending.live) await _set(Sending.live, t('Live in SprigCast'));
      } else if (status['state'] == 'ended' || _wasSharing) {
        _watch?.cancel();
        direct = false;
        _wasSharing = false;
        _running = false;
        final note = '${status['note'] ?? ''}';
        if (status['forget'] == true) lost = true; // the extension got 401/404: the link is dead
        if (status['cancelled'] == true) {
          // the Start Broadcast sheet was closed without starting: a quiet stop, not a failure
          await _set(Sending.off, t('Not sending'));
        } else {
          await _set(Sending.failed, note.isEmpty ? t('The screen share ended.') : note);
        }
      }
    } catch (_) {}
  }

  static const _camera = MethodChannel('sprigcast/directCamera');

  /// The camera (and mic) straight to SprigCast's engine (Android DirectCamera.kt, iPhone Hawthorn's camera sender:
  /// hardware H.264/HEVC + AAC in MPEG-TS, POST /stream with X-Stream: camera), when the leaf's /caps lists "camera"
  /// in "kinds". No browser page per phone leaf on the PC. Older PCs, and phones without it, keep WebRTC.
  bool cameraDirect = false;

  /// The direct camera's preview (a Flutter texture) and its shape (width / height).
  int? previewTexture;
  double previewAspect = 9 / 16;

  /// SprigCast's engine reads turn notes ("SPRG" in the stream, caps "rotation": ["sprg1"]).
  static bool _turnNotes(Map<String, dynamic>? caps) => ((caps?['rotation'] as List?) ?? const []).contains('sprg1');

  /// Answers true when it's handled: sending, or stopped while it was still opening.
  Future<bool> _cameraDirect(int mine) async {
    cameraDirect = false;
    final caps = await signal.caps();
    if (mine != _go) return true;
    final kinds = (caps?['kinds'] as List?) ?? const [];
    final formats = (caps?['stream'] as List?) ?? const [];
    if (!kinds.contains('camera') || !formats.contains('mpegts-h264')) return false;
    final front = !back;
    try {
      _camera.setMethodCallHandler(_onCamera);
      final answer = await _camera.invokeMethod<Map>('start', {
        'url': signal.url.toString(),
        'key': signal.link.key,
        'fingerprint': signal.link.fingerprint,
        'front': front,
        'audio': mic,
        'muted': muted,
        'maxLongSide': min((caps!['maxLongSide'] as num?)?.toInt() ?? 1920, height >= 1080 ? 1920 : 1280),
        'fps': min((caps['fps'] as num?)?.toInt() ?? 30, 30),
        if (formats.contains('mpegts-hevc')) 'video': 'hevc',
        // the engine turns the pictures itself (Oak PR 1609): the phone never restarts its encoder on a turn
        'rotation': _turnNotes(caps),
      });
      if (mine != _go) {
        // Stop was tapped while the camera was opening: it must not go on sending
        if (!_running) await _camera.invokeMethod('stop').catchError((_) => null);
        return true;
      }
      previewTexture = (answer?['textureId'] as num?)?.toInt();
    } on MissingPluginException {
      return false;
    } catch (e) {
      if (mine != _go) return true;
      // camera not allowed, or no direct camera on this phone: WebRTC tries (and says what's wrong)
      debugPrint('CameraSender: direct camera did not start: $e');
      return false;
    }
    cameraDirect = true;
    if (front == back) await _camera.invokeMethod('flip').catchError((_) => null); // turned while it was opening
    await _tellNative(_camera);
    if (mine != _go) return true;
    await _set(Sending.waiting, t('Waiting for SprigCast…'));
    return true;
  }

  Future<void> _onCamera(MethodCall call) async {
    if (call.method != 'event' || !cameraDirect) return;
    final args = (call.arguments as Map).cast<String, dynamic>();
    final note = '${args['note'] ?? ''}';
    switch (args['state']) {
      case 'level':
        heard(double.tryParse(note));
      case 'size':
        final parts = note.split('x').map(int.tryParse).toList();
        if (parts.length == 2 && parts[0] != null && parts[1] != null && parts[1]! > 0) {
          previewAspect = parts[0]! / parts[1]!;
          notifyListeners();
        }
      case 'live':
        // a note while live says why sharing is lighter (hot phone, Battery Saver)
        await _set(Sending.live, note.isEmpty ? t('Live in SprigCast') : note);
      case 'retrying':
        await _set(Sending.retrying, note);
      case 'waiting':
        // SprigCast isn't showing this leaf (503): nothing is sent until it is; not a lost link
        await _set(Sending.waiting, note);
      case 'paused':
        // the phone stopped the camera in the background; SprigCast keeps the last picture until it's back
        await _set(Sending.waiting, note.isEmpty ? t('The camera paused while the app is in the background.') : note);
      case 'ended':
        cameraDirect = false;
        previewTexture = null;
        _running = false;
        if (args['forget'] == true) lost = true;
        await _set(Sending.failed, note.isEmpty ? t('The camera stopped.') : note);
    }
  }

  static const _direct = MethodChannel('sprigcast/direct');

  /// Android screen straight to SprigCast's engine (DirectScreen.kt: hardware H.264 + the phone's sound as AAC in
  /// MPEG-TS, one long POST), when the leaf's /caps offers it. Lighter on the PC than WebRTC. Older PCs keep WebRTC.
  bool androidDirect = false;

  Future<bool> _androidDirect(int mine) async {
    androidDirect = false;
    final caps = await signal.caps();
    if (mine != _go) return true;
    final formats = (caps?['stream'] as List?) ?? const [];
    if (!formats.contains('mpegts-h264')) return false;
    try {
      _direct.setMethodCallHandler(_onDirect);
      if (await _direct.invokeMethod<bool>('consent', {'sound': mic}) != true) {
        throw StateError('screen capture refused');
      }
      if (mine != _go) return true;
      if (!await _background(true)) throw StateError('no foreground service');
      // Android only hands out the capture once the foreground service has fully started, which can lag the start
      // call a little (first tap failed on the S25 with "require a foreground service"); the "Start now" yes keeps.
      var started = false;
      for (var i = 0; i < 5 && !started && mine == _go; i++) {
        if (i > 0) await Future.delayed(Duration(milliseconds: 300 * i));
        started =
            await _direct.invokeMethod<bool>('start', {
              'url': signal.url.toString(),
              'key': signal.link.key,
              'fingerprint': signal.link.fingerprint,
              'sound': mic,
              // the size picked for this share (720p = long side 1280), never more than SprigCast takes: a 720p
              // share no longer encodes at 1920 (less heat and battery on the phone, less decoding on the PC)
              'maxLongSide': min((caps!['maxLongSide'] as num?)?.toInt() ?? 1920, height >= 1080 ? 1920 : 1280),
              'fps': min((caps['fps'] as num?)?.toInt() ?? 30, 30),
              // HEVC when SprigCast plays it and the phone has a hardware encoder (else H.264, decided on the phone)
              'hevc': formats.contains('mpegts-hevc'),
            }) ==
            true;
      }
      if (mine != _go) {
        if (!_running) {
          await _direct.invokeMethod('stop').catchError((_) => null);
          await _background(false);
        }
        return true;
      }
      if (!started) throw StateError('direct share did not start');
    } on MissingPluginException {
      return false;
    } catch (e) {
      if (mine != _go) return true;
      debugPrint('CameraSender: direct Android share did not start: $e');
      _running = false;
      await _background(false);
      await _set(Sending.failed, t("Screen sharing didn't start. Press Start Now when Android asks."));
      return true;
    }
    androidDirect = true;
    phoneSound = mic;
    await _tellNative(_direct);
    if (mine != _go) return true;
    await _set(Sending.waiting, t('Waiting for SprigCast…'));
    return true;
  }

  Future<void> _onDirect(MethodCall call) async {
    if (call.method != 'event' || !androidDirect) return;
    final args = (call.arguments as Map).cast<String, dynamic>();
    final note = '${args['note'] ?? ''}';
    switch (args['state']) {
      case 'level':
        heard(double.tryParse(note));
      case 'live':
        // a note while live says why sharing is lighter (hot phone, Battery Saver)
        await _set(Sending.live, note.isEmpty ? t('Live in SprigCast') : note);
      case 'retrying':
        await _set(Sending.retrying, note);
      case 'waiting':
        // SprigCast isn't showing this leaf (503): nothing is sent until it is; not a lost link
        await _set(Sending.waiting, note);
      case 'ended':
        androidDirect = false;
        _running = false;
        await _background(false);
        if (args['forget'] == true) lost = true;
        // stopped from Android's own controls (status bar chip, Quick Settings): a stop, not a failure
        if (args['stopped'] == true) {
          await _set(Sending.off, t('Screen sharing stopped.'));
        } else {
          await _set(Sending.failed, note.isEmpty ? t('The screen share ended.') : note);
        }
    }
  }

  static const _sound = MethodChannel('sprigcast/screen_sound');

  /// Whether the phone's own sound goes with the screen (Android 10+, see ScreenSound.kt). null: not tried.
  bool? phoneSound;

  /// The phone's sound with the screen: one audio track whose blocks ScreenSound.kt swaps for the phone's playback
  /// sound. If the swap can't start, the track is dropped at once, so the mic is never sent in its place.
  Future<void> _addPhoneSound(MediaStream display) async {
    phoneSound = false;
    try {
      if (await _sound.invokeMethod<bool>('supported') != true) return;
      final audio = await navigator.mediaDevices.getUserMedia({
        'audio': {'echoCancellation': false, 'noiseSuppression': false, 'autoGainControl': false},
        'video': false,
      });
      final track = audio.getAudioTracks().first;
      if (await _sound.invokeMethod<bool>('start') == true) {
        await display.addTrack(track);
        phoneSound = true;
      } else {
        await track.stop();
        await audio.dispose();
      }
    } catch (e) {
      debugPrint('CameraSender: phone sound did not start: $e');
      phoneSound = false;
    }
  }

  /// The Android screen share's own foreground service (ShareService.kt): Android only shares a screen from one,
  /// and its notification carries the share's line, timer, Mute and Stop (Petal's companion-ui-2 "shade").
  static const _service = MethodChannel('sprigcast/shareService');
  bool _serviceOn = false;

  Future<bool> _background(bool on) async {
    if (!screen || iPhone) return true;
    try {
      if (on) {
        _service.setMethodCallHandler(_onService);
        _serviceOn = await _service.invokeMethod<bool>('start', _serviceWords()) == true;
        return _serviceOn;
      }
      if (_serviceOn) await _service.invokeMethod('stop');
      _serviceOn = false;
      return true;
    } catch (_) {
      return false;
    }
  }

  Map<String, Object> _serviceWords() => {
    'line': state == Sending.live
        ? t('Phone Screen · Live in SprigCast')
        : state == Sending.retrying
        ? t('Phone Screen · Reconnecting')
        : t('Phone Screen'),
    'liveSince': liveSince?.millisecondsSinceEpoch ?? 0,
    'sound': mic && canMute,
    'muted': muted,
    'locked': paused,
  };

  /// Stop or Mute from the notification or the Quick Settings tile.
  Future<void> _onService(MethodCall call) async {
    if (call.method != 'action') return;
    switch (call.arguments) {
      case 'stop':
        await stop();
      case 'mute':
        await mute(!muted);
      case 'lock': // Privacy Lock in the notification: the same as Pause here (Resume in the app brings it back)
        await pause(true);
    }
  }

  /// The sound (mic, or the phone's sound for a screen) goes as silence while the picture keeps going.
  bool muted = false;

  /// Mute works on Android shares and WebRTC; an iPhone screen's sound comes from its extension.
  bool get canMute => !(iPhone && screen);

  /// A Mute or a Privacy Pause tapped while the share was still opening: said again now that it can hear it.
  Future<void> _tellNative(MethodChannel channel) async {
    try {
      if (muted) await channel.invokeMethod('mute', {'on': true});
    } catch (e) {
      _notMuted(e, false);
    }
    try {
      if (paused) await channel.invokeMethod('pause', {'on': true});
    } catch (_) {
      paused = false;
      notifyListeners();
    }
  }

  /// What goes out over WebRTC: nothing while paused, no sound while muted.
  void _gate() {
    for (final track in _stream?.getTracks() ?? const <MediaStreamTrack>[]) {
      track.enabled = !paused && !(muted && track.kind == 'audio');
    }
  }

  /// The phone didn't take the mute: the button says what is really going out.
  void _notMuted(Object why, bool was) {
    muted = was;
    PhoneLog.add("${screen ? 'screen' : 'camera'}: mute didn't work: $why");
    notifyListeners();
  }

  Future<void> mute(bool on) async {
    if (!canMute || on == muted) return;
    muted = on;
    PhoneLog.add('${screen ? 'screen' : 'camera'}: ${on ? 'muted' : 'unmuted'}');
    try {
      if (androidDirect) {
        await _direct.invokeMethod('mute', {'on': on});
      } else if (cameraDirect) {
        await _camera.invokeMethod('mute', {'on': on});
      } else {
        _gate();
      }
    } catch (e) {
      _notMuted(e, !on);
    }
    if (muted) level.value = 0;
    if (_serviceOn) _service.invokeMethod('update', _serviceWords()).catchError((_) => null);
    notifyListeners();
  }

  /// The sound goes out now (the Mic button while sharing).
  bool get soundOn => mic && !muted;

  /// The Mic button while the camera is sharing: mute, unmute, or, when this share started with the mic off, open the
  /// camera again with the mic (the mic isn't captured at all while it's off, so there is nothing to unmute). Answers
  /// why it couldn't, or null.
  Future<String?> tapSound() async {
    if (mic) {
      await mute(!muted);
      return null;
    }
    // a screen can't be opened again without another yes from Android
    if (screen) return t('Sound was off when this share started. Stop, then share again to send it.');
    // opening again would show the camera for a moment
    if (paused) return t('Resume first, then turn the mic on.');
    final mine = _go;
    // the camera that is sending now is only let go for a SprigCast that answers
    if (cameraDirect && await signal.caps() == null) {
      return t("SprigCast didn't answer, so the mic is still off. Try again in a moment.");
    }
    if (mine != _go || !_running || paused || mic) return null;
    mic = true;
    PhoneLog.add('camera: mic turned on while sharing');
    await start(again: true);
    return null;
  }

  Future<void> _connect() async {
    final pc = await createPeerConnection({'iceServers': <Map<String, dynamic>>[], 'sdpSemantics': 'unified-plan'});
    final media = _stream;
    if (!_running || media == null) return pc.close(); // stopped meanwhile
    _pc = pc;
    for (final track in media.getTracks()) {
      final sender = await pc.addTrack(track, media);
      if (track.kind == 'audio') _soundSender = sender;
      if (track.kind == 'video') {
        final p = sender.parameters;
        // a screen goes at the chosen size (long side 1280 or 1920), not the phone's full resolution
        final longSide = height >= 1080 ? 1920 : 1280;
        // (iPhone: the ScreenShare extension already sends a 1280 long side, inside iOS's extension memory limit, so it
        // isn't scaled twice; Hawthorn 2026-12-09: 299x647 arrived)
        final scale = screen && !iPhone && screenLongSide > longSide ? screenLongSide / longSide : 1.0;
        p.encodings = [
          RTCRtpEncoding(
            maxBitrate: height >= 1080 ? 6000000 : 3500000,
            maxFramerate: 30,
            scaleResolutionDownBy: max(1.0, scale),
          ),
        ];
        p.degradationPreference = RTCDegradationPreference.MAINTAIN_FRAMERATE;
        await sender.setParameters(p).catchError((_) => false);
      }
    }
    pc.onConnectionState = (s) {
      if (s == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
        _tries = 0;
        _set(Sending.live, t('Live in SprigCast'));
        signal.state('live');
        // SprigCast's leaf counts the phone as there only while it hears "live" every few seconds (6 s), like the
        // browser page's 2 s check-in; without it the leaf said "Waiting for your phone" while showing the screen
        _beat?.cancel();
        _beat = Timer.periodic(const Duration(seconds: 2), (_) {
          if (_running && state == Sending.live) signal.state('live');
        });
        _meterFromStats();
      } else if (s == RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
          s == RTCPeerConnectionState.RTCPeerConnectionStateDisconnected) {
        _beat?.cancel();
        signal.state('ended');
        _retry(t('Lost SprigCast. Trying again…'));
      }
    };
    final gathered = Completer<void>();
    pc.onIceGatheringState = (s) {
      if (s == RTCIceGatheringState.RTCIceGatheringStateComplete && !gathered.isCompleted) gathered.complete();
    };
    await pc.setLocalDescription(await pc.createOffer());
    await gathered.future.timeout(const Duration(milliseconds: 2500), onTimeout: () {});
    if (!identical(pc, _pc)) return; // stopped meanwhile
    await _set(Sending.waiting, t('Waiting for SprigCast…'));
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
      if (_running && mine == _offer) _retry(t("SprigCast didn't answer. Is the Phone Camera sprig in a bloom?"));
    } on CameraError catch (e) {
      if (e.kind == 'unpaired' || e.kind == 'changedCertificate' || e.kind == 'gone') {
        // SprigCast was reset, the leaf deleted, or the PC forgot this phone: stop for good and drop the old link
        // (CameraSlot forgets it), instead of retrying forever while the screen keeps being captured
        lost = true;
        await stop(quiet: true);
        await _set(Sending.failed, e.message);
        return;
      }
      _retry(e.message);
    }
  }

  /// The leaf link no longer works (SprigCast reset, leaf deleted, phone forgotten): the slot forgets it.
  bool lost = false;

  /// Retries in a row without going live. Past [_mostTries] (about a minute) the share stops instead of capturing the
  /// screen for nothing.
  int _tries = 0;
  static const _mostTries = 10;

  void _retry(String text) {
    if (!_running) return; // stopped: nothing to try again
    debugPrint('CameraSender: retrying: $text');
    if (++_tries > _mostTries) {
      _tries = 0;
      stop(quiet: true).then(
        (_) => _set(
          Sending.failed,
          screen
              ? t("SprigCast hasn't answered for a minute, so sharing stopped. Tap Share Again to try again.")
              : t("SprigCast hasn't answered for a minute, so sharing stopped. Tap Send Again to try again."),
        ),
      );
      return;
    }
    // honest about how long it keeps trying: "(try 3 of 10)" from the second try on
    _set(Sending.retrying, _tries > 1 ? '$text (try $_tries of $_mostTries)' : text);
    _again?.cancel();
    _beat?.cancel();
    if (_running) _again = Timer(const Duration(seconds: 3), () => start(again: true));
  }

  Future<void> _stopMedia() async {
    if (phoneSound == true) await _sound.invokeMethod('stop').catchError((_) => null);
    phoneSound = null;
    await _pc?.close();
    _pc = null;
    _soundSender = null;
    _meter?.cancel();
    for (final t in _stream?.getTracks() ?? <MediaStreamTrack>[]) {
      await t.stop();
    }
    await _stream?.dispose();
    _stream = null;
  }

  Future<void> stop({bool quiet = false}) async {
    _go++;
    if (cameraDirect) {
      cameraDirect = false;
      previewTexture = null;
      _running = false;
      await _camera.invokeMethod('stop').catchError((_) => null);
      await _set(Sending.off, t('Not sending'));
      return;
    }
    if (androidDirect) {
      androidDirect = false;
      _running = false;
      await _direct.invokeMethod('stop').catchError((_) => null);
      await _background(false);
      await _set(Sending.off, t('Not sending'));
      return;
    }
    if (direct) {
      _watch?.cancel();
      direct = false;
      _wasSharing = false;
      _running = false;
      await _share.invokeMethod('stop').catchError((_) => null);
      await _set(Sending.off, t('Not sending'));
      return;
    }
    _running = false;
    _again?.cancel();
    _beat?.cancel();
    await _stopMedia();
    await _background(false);
    if (_ready) preview.srcObject = null;
    if (!quiet) await signal.state('ended');
    await _set(Sending.off, t('Not sending'));
  }

  /// SprigCast's engine just opened this leaf's stream: a keyframe now (direct shares only; WebRTC asks by itself).
  void keyframe() => _toDirect('keyframe');

  /// How far behind SprigCast is with this share; the phone steers its bitrate by it (direct shares only).
  void health(int behindMs) => _toDirect('health', {'behindMs': behindMs});

  void _toDirect(String method, [Map<String, dynamic> args = const {}]) {
    final channel = cameraDirect
        ? _camera
        : androidDirect
        ? _direct
        : direct
        ? _share
        : null;
    channel?.invokeMethod(method, args).catchError((_) => null);
  }

  /// Back/front while sending: swaps the camera in place, without a new connection.
  /// Privacy Pause: SprigCast gets a plain "paused" picture and silence, while the link and the capture stay up, so
  /// Resume is instant (a text or a bank app on screen, stepping away from the camera).
  bool paused = false;

  /// The iPhone's screen pauses only on the direct share (Hawthorn: the broadcast extension's WebRTC fallback can't).
  bool get canPause => !(iPhone && screen && !direct);

  Future<void> pause(bool on) async {
    if (!canPause || on == paused || state == Sending.off || state == Sending.failed) return;
    paused = on;
    notifyListeners();
    PhoneLog.add('${screen ? 'screen' : 'camera'}: ${on ? 'privacy pause' : 'resumed'}');
    if (_serviceOn) _service.invokeMethod('update', _serviceWords()).catchError((_) => null);
    try {
      if (iPhone && screen) {
        await _share.invokeMethod('pause', {'on': on}); // App Group flag; showPicker clears it for each new share
      } else if (androidDirect) {
        await _direct.invokeMethod('pause', {'on': on});
      } else if (cameraDirect) {
        await _camera.invokeMethod('pause', {'on': on});
      } else {
        _gate(); // WebRTC: a turned-off track sends black pictures and silence
      }
    } catch (_) {
      paused = !on; // this phone's camera can't pause yet (an older iPhone build)
      notifyListeners();
    }
  }

  Future<void> flip() async {
    back = !back;
    if (cameraDirect) {
      await _camera.invokeMethod('flip').catchError((_) => null);
      notifyListeners();
      return;
    }
    final video = _stream?.getVideoTracks();
    if (video != null && video.isNotEmpty) {
      await Helper.switchCamera(video.first);
    }
    notifyListeners();
  }

  /// The camera's mic over WebRTC: its level from the sender's stats. Not for a screen, where the phone's sound
  /// replaces the track's blocks after the point those stats measure, so the bar would show the wrong sound.
  void _meterFromStats() {
    _meter?.cancel();
    final sender = _soundSender;
    if (screen || !mic || sender == null) return;
    _meter = Timer.periodic(const Duration(milliseconds: 150), (_) async {
      // the bar is only seen in the app: out of sight, no stats calls 7 times a second
      if (state != Sending.live || PhoneLog.away.value) return;
      try {
        for (final r in await sender.getStats()) {
          final v = r.values['audioLevel'];
          if (r.type == 'media-source' && v is num) heard(v.toDouble());
        }
      } catch (_) {}
    });
  }

  @override
  void dispose() {
    _go++;
    _meter?.cancel();
    level.dispose();
    _watch?.cancel();
    if (androidDirect) _direct.invokeMethod('stop').catchError((_) => null);
    if (cameraDirect) _camera.invokeMethod('stop').catchError((_) => null);
    _running = false;
    _again?.cancel();
    _beat?.cancel();
    _stopMedia();
    _background(false);
    if (_ready) preview.dispose();
    signal.close();
    super.dispose();
  }
}
