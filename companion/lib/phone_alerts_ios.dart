// The iPhone's side of the PC's alerts with the app closed: the address Apple gives this phone, and what the Alerts
// extension needs to write an alert in the app's language (ios/Runner/AlertsChannel.swift says what each call does).
// The room, the link and what a press does belong to the caller; nothing here runs until it's asked.
import 'package:flutter/services.dart';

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

/// Where Apple reaches this phone. [token] is null when notifications are off or Apple gave none. The room is told
/// {"t": "push", "apns": token, "sandbox": sandbox}.
class PushAddress {
  const PushAddress({required this.allowed, this.token, this.sandbox = false});
  final bool allowed, sandbox;
  final String? token;
}

class PhoneAlertsIos {
  PhoneAlertsIos({MethodChannel? channel}) : _ch = channel ?? const MethodChannel('sprigcast/alerts');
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
          onAddress(PushAddress(allowed: true, token: a['token'] as String?, sandbox: a['sandbox'] == true));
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
