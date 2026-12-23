// The Camera and Screen tabs' senders live here, not in the tabs: a tab is rebuilt when the phone turns (one pane
// becomes two) or when another tab is picked, and a share must only stop on Stop, Forget or when the app closes.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../feel.dart';
import '../log.dart';
import 'camera_link.dart';
import 'camera_sender.dart';

/// Keeps the camera leaf link in the phone's secure storage.
class CameraKeeper {
  const CameraKeeper([this.prefix = 'camera']);
  final String prefix;
  static const _s = FlutterSecureStorage();
  static const _keys = ['url', 'key', 'fingerprint'];

  Future<CameraLink?> load() async {
    final read = await Future.wait([for (final k in _keys) _s.read(key: '$prefix.$k')]);
    return CameraLink.fromMap({for (final (i, k) in _keys.indexed) k: read[i]});
  }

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
    if (screen) {
      const FlutterSecureStorage().read(key: 'screen.hidePopups').then((v) => hidePopups = v == 'on', onError: (_) {});
    }
    this.keeper.load().then((saved) {
      if (_gone) return;
      loading = false;
      if (saved != null && saved.key.isNotEmpty) {
        use(saved);
        _kept = '${saved.toMap()}';
      } else {
        notifyListeners();
      }
    }, onError: (e) => _unread(e));
  }

  /// The phone's secure storage didn't answer: the tab asks to link again instead of staying empty.
  void _unread(Object why) {
    PhoneLog.add('${screen ? 'screen' : 'camera'}: saved link not read: ${why.runtimeType}');
    if (_gone) return;
    loading = false;
    notifyListeners();
  }

  final bool screen;
  final CameraKeeper keeper;

  /// The Control API link runs over the USB cable now: the leaf is reached the same way (127.0.0.1, same port).
  final bool Function()? overUsb;
  CameraLink? link;

  /// The link as last written, so a sender's news (many a minute) writes to the phone's storage only when it changed.
  String _kept = '';

  void _keep(CameraLink l) {
    final now = '${l.toMap()}';
    if (now == _kept) return;
    _kept = now;
    keeper.save(l).catchError((Object e) {
      _kept = ''; // the next news tries again
      PhoneLog.add('${screen ? 'screen' : 'camera'}: link not saved: ${e.runtimeType}');
    });
  }

  CameraSender? sender;
  bool loading = true;
  bool _gone = false;

  /// Android Screen tab: Do Not Disturb (alarms only) while the screen goes to SprigCast, so no message pop-up shows
  /// on stream. Needs the streamer's yes in Android's Do Not Disturb access; their own setting comes back on Stop.
  bool hidePopups = false;
  bool _popupsHidden = false;
  static const _device = MethodChannel('sprigcast/device');

  Future<void> setHidePopups(bool on) async {
    hidePopups = on;
    notifyListeners();
    try {
      await const FlutterSecureStorage().write(key: 'screen.hidePopups', value: on ? 'on' : 'off');
    } catch (_) {}
    if (on && await _device.invokeMethod<bool>('popupsAllowed').catchError((_) => false) != true) {
      await _device.invokeMethod('askPopups').catchError((_) => null);
    }
    _popups();
  }

  /// Hidden while a share is on its way or live; back the moment it stops.
  void _popups() {
    final s = sender;
    final want = screen && hidePopups && s != null && s.state != Sending.off && s.state != Sending.failed;
    if (want == _popupsHidden || defaultTargetPlatform != TargetPlatform.android) return;
    _popupsHidden = want;
    _device.invokeMethod('popups', {'hide': want}).catchError((_) => null);
  }

  /// Why the last link was dropped, shown on the link screen until a new link is made.
  String? lostNote;

  void use(CameraLink l) {
    lostNote = null;
    _kept = '';
    sender?.dispose();
    link = l;
    sender = CameraSender(
      CameraSignal(l, usb: overUsb),
      screen: screen,
      iPhone: defaultTargetPlatform == TargetPlatform.iOS,
    )..addListener(_changed);
    // another leaf picked while sending: the old share is over, and so is what it held on to
    KeepAwake.want('slot$screen', false);
    _popups();
    notifyListeners();
  }

  void _changed() {
    final s = sender;
    if (s == null) return;
    KeepAwake.want('slot$screen', s.state != Sending.off && s.state != Sending.failed);
    _popups();
    if (s.lost && s.state == Sending.failed) {
      // the link is dead (SprigCast reset, leaf deleted): drop it so the tab asks to link again, keeping the reason
      final why = s.note;
      forget().then((_) {
        if (_gone) return;
        lostNote = why;
        notifyListeners();
      });
      return;
    }
    // the certificate is remembered on first use: keep it
    if (link != null) _keep(link!);
    notifyListeners();
  }

  /// SprigCast renewed its certificate (Root: under 398 days, iOS refuses longer) and said so over the paired,
  /// password-checked Control API (phone.cameras): pin the new one, so the link doesn't need linking again.
  void repin(String fingerprint) {
    final l = link;
    if (l == null || l.fingerprint == fingerprint) return;
    l.fingerprint = fingerprint;
    _keep(l);
  }

  /// The PC has a new home address or port: the leaf link follows. A share running now tries there next.
  void moveTo(String host, int? phonePort) {
    final l = link;
    if (l == null || l.url.host == host && (phonePort == null || l.url.port == phonePort)) return;
    l.url = l.url.replace(host: host, port: phonePort ?? l.url.port);
    _keep(l);
    sender?.moved();
    notifyListeners();
  }

  Future<void> forget() async {
    final old = sender;
    await old?.stop();
    if (!_gone) old?.dispose(); // (closed meanwhile: dispose did it)
    if (identical(sender, old)) sender = null;
    _kept = '';
    await keeper.forget();
    link = null;
    if (!_gone) notifyListeners();
  }

  @override
  void dispose() {
    _gone = true;
    if (_popupsHidden) _device.invokeMethod('popups', {'hide': false}).catchError((_) => null);
    sender?.dispose();
    KeepAwake.want('slot$screen', false);
    super.dispose();
  }
}
