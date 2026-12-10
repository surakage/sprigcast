// The Camera and Screen tabs' senders live here, not in the tabs: a tab is rebuilt when the phone turns (one pane
// becomes two) or when another tab is picked, and a share must only stop on Stop, Forget or when the app closes.
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

import 'camera_link.dart';
import 'camera_sender.dart';

/// Keeps the camera leaf link in the phone's secure storage.
class CameraKeeper {
  const CameraKeeper([this.prefix = 'camera']);
  final String prefix;
  static const _s = FlutterSecureStorage();
  static const _keys = ['url', 'key', 'fingerprint'];

  Future<CameraLink?> load() async => CameraLink.fromMap({for (final k in _keys) k: await _s.read(key: '$prefix.$k')});

  Future<void> save(CameraLink link) async {
    for (final e in link.toMap().entries) {
      await _s.write(key: '$prefix.${e.key}', value: e.value);
    }
  }

  Future<void> forget() async {
    for (final k in _keys) {
      await _s.delete(key: '$prefix.$k');
    }
  }
}

/// One leaf link and its sender (the camera's or the screen's), kept as long as the PC stays paired.
class CameraSlot extends ChangeNotifier {
  CameraSlot({required this.screen, CameraKeeper? keeper, this.overUsb})
    : keeper = keeper ?? CameraKeeper(screen ? 'screen' : 'camera') {
    this.keeper.load().then((saved) {
      if (_gone) return;
      loading = false;
      if (saved != null && saved.key.isNotEmpty) {
        use(saved);
      } else {
        notifyListeners();
      }
    });
  }

  final bool screen;
  final CameraKeeper keeper;

  /// The Control API link runs over the USB cable now: the leaf is reached the same way (127.0.0.1, same port).
  final bool Function()? overUsb;
  CameraLink? link;
  CameraSender? sender;
  bool loading = true;
  bool _gone = false;

  /// Why the last link was dropped, shown on the link screen until a new link is made.
  String? lostNote;

  void use(CameraLink l) {
    lostNote = null;
    sender?.dispose();
    link = l;
    sender = CameraSender(
      CameraSignal(l, usb: overUsb),
      screen: screen,
      iPhone: defaultTargetPlatform == TargetPlatform.iOS,
    )..addListener(_changed);
    notifyListeners();
  }

  void _changed() {
    final s = sender;
    if (s == null) return;
    s.state == Sending.off || s.state == Sending.failed ? WakelockPlus.disable() : WakelockPlus.enable();
    if (s.lost && s.state == Sending.failed) {
      // the link is dead (SprigCast reset, leaf deleted): drop it so the tab asks to link again, keeping the reason
      final why = s.note;
      forget().then((_) {
        lostNote = why;
        notifyListeners();
      });
      return;
    }
    // the certificate is remembered on first use: keep it
    if (link != null) keeper.save(link!);
    notifyListeners();
  }

  /// SprigCast renewed its certificate (Root: under 398 days, iOS refuses longer) and said so over the paired,
  /// password-checked Control API (phone.cameras): pin the new one, so the link doesn't need linking again.
  void repin(String fingerprint) {
    final l = link;
    if (l == null || l.fingerprint == fingerprint) return;
    l.fingerprint = fingerprint;
    keeper.save(l);
  }

  /// The PC has a new home address (found again by its advert): the leaf link follows, unless a share runs now.
  void moveTo(String host, int? phonePort) {
    final l = link;
    final s = sender;
    if (l == null || l.url.host == host && (phonePort == null || l.url.port == phonePort)) return;
    if (s != null && s.state != Sending.off && s.state != Sending.failed) return;
    final moved = CameraLink(
      url: l.url.replace(host: host, port: phonePort ?? l.url.port),
      key: l.key,
      fingerprint: l.fingerprint,
    );
    keeper.save(moved);
    use(moved);
  }

  Future<void> forget() async {
    await sender?.stop();
    sender?.dispose();
    await keeper.forget();
    sender = null;
    link = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _gone = true;
    sender?.dispose();
    WakelockPlus.disable();
    super.dispose();
  }
}
