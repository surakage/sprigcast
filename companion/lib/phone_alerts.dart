// The PC's alerts with the app closed, on both phones: the address Apple (iPhone) or Firebase (Android) gives this
// phone, and what the phone's own code needs to write an alert in the app's language (ios/Runner/AlertsChannel.swift
// and android/.../Alerts.kt say what each call does). [AlertsLink] ties it to the paired PC: it tells the away room
// where this phone is, keeps the alert key when Control From Anywhere is on and forgets it when it goes.
import 'dart:async';
import 'dart:convert';

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api/client.dart' show Link;
import 'api/model.dart';
import 'i18n.dart';
import 'log.dart';

/// Every alert's title and line in the app's language. The kinds are the PC's (src/sprigcast/anywhere_alerts.py);
/// {0} stays for the phone to fill in.
Map<String, List<String>> alertWords() => {
  'pc_offline': [t('Your PC Went Offline'), t('You were live.')],
  'frames': [t('Frames Dropping'), t('Viewers may see stutters.')],
  'frames.recording': [t('Frames Dropping'), t('Your recording is losing frames.')],
  'platform': [t('Platform Disconnected')],
  'platform.named': [t('{0} Disconnected'), t('Still live on {0}.')],
  'recording': [t('Recording Stopped'), t("You didn't stop it.")],
  'recording.disk': [t('Recording Stopped'), t('The drive is almost full.')],
  'recording.error': [t('Recording Stopped'), t('Something went wrong.')],
  'mic_away': [t('Your Mic Is On'), t("You're still Away.")],
  'ends_soon': [t('Stream Ends Soon'), t('Break & End Guard is running.')],
  'ends_soon.one': [t('Stream Ends in 1 Minute'), t('Break & End Guard is running.')],
  'ends_soon.many': [t('Stream Ends in {0} Minutes'), t('Break & End Guard is running.')],
  'needs': [t('Needs You')],
  // what waits on the PC's list (src/sprigcast/phone_actions.py came_in); a snap is a meme with a webcam snap
  'needs.request': [t('Viewer Request')],
  'needs.meme': [t('Meme')],
  'needs.snap': [t('Meme')],
  'needs.drawing': [t('Drawing')],
  'needs.bingo': [t('Critter Bingo')],
  'allow': [t('Allow')],
  'skip': [t('Skip')],
  'and': [t(' and ')],
};

/// Where Apple or Firebase reaches this phone. [token] is null when notifications are off or none was given.
class PushAddress {
  const PushAddress({required this.allowed, this.token, this.sandbox = false, this.fcm = false});
  final bool allowed, sandbox;

  /// Firebase's (Android) address, not Apple's.
  final bool fcm;
  final String? token;

  /// What the room is told (integrations/away-link shapes): {"t": "push", "fcm": token, "ios": false} or
  /// {"t": "push", "apns": token, "sandbox": sandbox}.
  Map<String, Object?> get forRoom =>
      fcm ? {'t': 'push', 'fcm': token, 'ios': false} : {'t': 'push', 'apns': token, 'sandbox': sandbox};
}

class PhoneAlerts {
  PhoneAlerts({MethodChannel? channel}) : _ch = channel ?? const MethodChannel('sprigcast/alerts');
  final MethodChannel _ch;

  /// 'yes', 'no' or 'ask' (never asked yet).
  Future<String> allowed() async => '${(await _call<Map>('status'))?['allowed'] ?? 'no'}';

  /// Asks the first time, then gets the address.
  Future<PushAddress> register() async {
    final got = await _call<Map>('register');
    return PushAddress(
      allowed: got?['allowed'] == 'yes',
      token: got?['token'] as String?,
      sandbox: got?['sandbox'] == true,
      fcm: got?['fcm'] == true,
    );
  }

  /// [secret] as phone.anywhere gives it (base64url); without it only the words change (another language).
  Future<bool> keep([String? secret]) async =>
      await _call<bool>('keep', {'secret': secret, 'words': alertWords()}) ?? false;

  Future<void> forget() => _call<void>('forget');

  Future<void> openSettings() => _call<void>('settings');

  /// From here on [onPress] gets each tap on an alert ('open', 'allow' or 'skip', [id] only for "needs"), the one
  /// that started the app too, and [onAddress] a new address.
  Future<void> listen({
    required void Function(String kind, String action, String id) onPress,
    required void Function(PushAddress) onAddress,
  }) async {
    _ch.setMethodCallHandler((call) async {
      final a = call.arguments is Map ? call.arguments as Map : const {};
      switch (call.method) {
        case 'press':
          onPress('${a['kind'] ?? ''}', '${a['action'] ?? 'open'}', '${a['id'] ?? ''}');
        case 'token':
          onAddress(
            PushAddress(
              allowed: true,
              token: a['token'] as String?,
              sandbox: a['sandbox'] == true,
              fcm: a['fcm'] == true,
            ),
          );
      }
    });
    await _call<void>('ready');
  }

  Future<T?> _call<T>(String method, [Object? args]) async {
    try {
      return await _ch.invokeMethod<T>(method, args);
    } on MissingPluginException {
      return null;
    } on PlatformException catch (e) {
      PhoneLog.add('alerts: $method failed (${e.code})');
      return null;
    }
  }
}

/// The paired PC's side of alerts: one for the app, [attach]ed to each PC link in turn.
///
/// When the PC hands over the Control From Anywhere secret (or it is read back at start), the alert key and words are
/// kept and the phone asks for its address; a new address goes to the room (through the away link when it runs
/// there, else a short visit), only when it changed. When the secret goes (PC forgot the phone, switch off), so do
/// the key and the address. A press on Allow or Skip answers the PC once the link is up.
class AlertsLink {
  AlertsLink({PhoneAlerts? alerts, FlutterSecureStorage? store})
    : alerts = alerts ?? PhoneAlerts(),
      _store = store ?? const FlutterSecureStorage();
  final PhoneAlerts alerts;
  final FlutterSecureStorage _store;
  static const toldKey = 'alerts.told';
  CompanionModel? _model;
  bool _started = false;
  PushAddress? _address;

  /// What came of a press on Allow or Skip, for the app to show (null: nothing to say).
  void Function(String said)? onAnswer;

  /// Once, when the app starts.
  Future<void> start() async {
    if (_started) return;
    _started = true;
    appLang.addListener(_words); // another language: the words the phone writes alerts with change too
    await alerts.listen(onPress: _press, onAddress: _newAddress);
  }

  void attach(CompanionModel m) {
    _model = m;
    m.alertsKeep = _keep;
    m.alertsForget = _forget;
  }

  void _words() {
    if (_model?.client.away != null) unawaited(alerts.keep());
  }

  Future<void> _keep(List<int> secret) async {
    final kept = await alerts.keep(base64Url.encode(secret).replaceAll('=', ''));
    if (!kept) return;
    final a = await alerts.register();
    PhoneLog.add(
      'alerts: ${a.allowed ? 'on' : 'off'} on this phone${a.allowed && a.token == null ? ', no address yet' : ''}',
    );
    if (a.token != null) await _tell(a);
  }

  void _newAddress(PushAddress a) {
    if (_model?.client.away == null) return;
    unawaited(_tell(a));
  }

  /// The room hears this phone's address once per address (the relay keeps only the newest).
  Future<void> _tell(PushAddress a) async {
    final m = _model;
    final names = m?.client.away;
    if (m == null || names == null || a.token == null) return;
    _address = a;
    final mark = sha256.convert(utf8.encode('${names.room} ${a.token}')).toString();
    try {
      if (await _store.read(key: toldKey) == mark) return;
    } catch (_) {}
    if (!await m.client.tellRoom(a.forRoom)) {
      PhoneLog.add('alerts: the room wasn\'t reached; tried again at the next start');
      return;
    }
    PhoneLog.add('alerts: the room knows where to reach this phone'); // never the address
    try {
      await _store.write(key: toldKey, value: mark);
    } catch (_) {}
  }

  Future<void> _forget() async {
    _address = null;
    await alerts.forget();
    try {
      await _store.delete(key: toldKey);
    } catch (_) {}
  }

  /// The address in use, for tests.
  PushAddress? get address => _address;

  /// A tap on an alert itself: where it leads (lib/ui/alerts_page.dart openAlert).
  void Function(CompanionModel m, String kind)? onOpen;

  Future<void> _press(String kind, String action, String id) async {
    if (action == 'open') {
      final m = _model;
      if (m != null) onOpen?.call(m, kind);
      return;
    }
    if (kind != 'needs' || (action != 'allow' && action != 'skip') || id.isEmpty) return;
    final m = _model;
    if (m == null) return;
    // the app may have just started: give the link a moment
    for (var i = 0; i < 40 && m.link != Link.connected; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    try {
      await m.client.ask('needs.$action', {'id': int.tryParse(id) ?? id});
      PhoneLog.add('alert: needs $action answered');
      onAnswer?.call(action == 'allow' ? t('Allowed.') : t('Skipped.'));
    } catch (e) {
      // already answered on the PC (or it went): nothing to say
      if ('$e'.contains('not_found')) return PhoneLog.add('alert: needs was already answered');
      PhoneLog.add('alert: needs $action not answered (${e.runtimeType})');
      onAnswer?.call(t("Your PC didn't get that. Answer it in SprigCast."));
    }
  }
}

/// The app's one [AlertsLink].
final phoneAlerts = AlertsLink();
