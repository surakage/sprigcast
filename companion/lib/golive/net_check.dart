// The network test before Go Live On Phone: Wi-Fi or mobile data, how fast the upload is, and the best quality for
// the places picked. It runs on its own when the setup opens (again after 2 minutes, or on Test Again), so the
// streamer can set up before going live. One encode goes to every place, but each place gets its own upload copy.
import 'package:flutter/foundation.dart' show ChangeNotifier, visibleForTesting;
import 'package:flutter/services.dart' show MethodChannel;

import '../log.dart';
import 'phone_live.dart';

/// 'wifi', 'mobile', 'ethernet', 'none', or '' when the phone didn't say (older iPhone build).
Future<String> connectionKind() async {
  try {
    return await const MethodChannel('sprigcast/phoneLive').invokeMethod<String>('network') ?? '';
  } catch (_) {
    return '';
  }
}

/// The suggestion for [mbps] of upload and [places] places: light and smooth first, so the best pick is never past
/// 720p 60 fps (1080p stays a manual pick). Mobile data keeps much more room than Wi-Fi (its upload swings and data
/// costs), so a phone network never runs as hard as Wi-Fi.
({GoQuality quality, bool fits}) bestFor(double mbps, int places, String network) {
  final usable = mbps * (network == 'mobile' ? 0.6 : 0.85);
  final choices = [
    for (final q in goQualities)
      if (q.long <= 1280) q,
  ];
  GoQuality? best;
  for (final q in choices) {
    if (needsMbps(q.kbps, places) <= usable) best = q;
  }
  return best == null ? (quality: choices.first, fits: false) : (quality: best, fits: true);
}

/// About how much mobile data an hour uses at [kbps] to [places] places, in GB.
double gbPerHour(int kbps, int places) => kbps * (places < 1 ? 1 : places) * 3600 / 8 / 1e6;

class NetCheck extends ChangeNotifier {
  NetCheck({Future<double?> Function()? measure, Future<String> Function()? kind, bool Function()? onAir})
    : _measure = measure ?? uploadMbps,
      _kind = kind ?? connectionKind,
      _onAir = onAir ?? (() => phoneLive.live);

  final Future<double?> Function() _measure;
  final Future<String> Function() _kind;

  /// A test while live would race the stream's own upload (S26 log 2026-12-11: 11 tests during a stream).
  final bool Function() _onAir;

  String network = '';
  double? mbps;
  bool running = false;
  DateTime? at;

  /// True once a test has finished (with or without a speed).
  bool get done => at != null;

  /// Tests unless one finished in the last 2 minutes (or [force]).
  Future<void> run({bool force = false}) async {
    if (running) return;
    if (_onAir()) return;
    if (!force && at != null && DateTime.now().difference(at!) < const Duration(minutes: 2)) return;
    running = true;
    notifyListeners();
    try {
      network = await _kind();
      mbps = network == 'none' ? null : await _measure();
      if (mbps != null) lastUploadMbps = mbps;
      PhoneLog.add(
        'ready check: $network, upload ${mbps == null ? 'not measured' : '${mbps!.toStringAsFixed(1)} Mbps'}',
      );
    } finally {
      running = false;
      at = DateTime.now();
      notifyListeners();
    }
  }

  @visibleForTesting
  void show({required String network, double? mbps}) {
    this.network = network;
    this.mbps = mbps;
    if (mbps != null) lastUploadMbps = mbps;
    running = false;
    at = DateTime.now();
    notifyListeners();
  }
}

/// The last upload check (Mbps), so the setup's dot can say if the picked quality fits. Null: not checked yet.
double? lastUploadMbps;

NetCheck? _net;

/// The one network test the app has (the setup and the Ready Check share it).
NetCheck get netCheck => _net ??= NetCheck();

@visibleForTesting
set netCheckForTest(NetCheck n) => _net = n;
