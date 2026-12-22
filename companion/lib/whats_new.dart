// The build number (set by CI from its run number, so every APK is told apart: before, every build said 0.1.0) and
// "What's New": short notes in the streamer's words, newest first, shown once after an update and from the menu.
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform;
import 'package:flutter/services.dart' show MethodChannel;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'i18n.dart';

/// The version the streamer sees ("0.1.3"): the build's own name (--dart-define=BUILD_NAME) or pubspec's, then on
/// an iPhone the installed copy's real version, read once at start (Hawthorn 2026-12-15: the menu and logs said
/// 0.1.0 on 0.1.1-0.1.3, because App Store builds get their version when they're archived).
String appVersion = const String.fromEnvironment('BUILD_NAME', defaultValue: '0.1.0');

/// Reads the installed copy's version where the phone can say it (iPhone: the storefront channel's "install").
Future<void> readAppVersion() async {
  if (defaultTargetPlatform != TargetPlatform.iOS) return;
  try {
    final install = await const MethodChannel('sprigcast/storefront')
        .invokeMapMethod<String, dynamic>('install')
        .timeout(const Duration(seconds: 2));
    final v = '${install?['version'] ?? ''}'.trim();
    if (RegExp(r'^\d+(\.\d+)*$').hasMatch(v)) appVersion = v;
  } catch (_) {}
}

const buildNumber = int.fromEnvironment('BUILD_NUMBER');
const buildSha = String.fromEnvironment('BUILD_SHA');

/// "Version 0.1.0 · Build 412 (926571d)", or "(test copy)" for one built by hand.
String get buildLabel => buildNumber == 0
    ? t('Version {0} (test copy)', [appVersion])
    : t('Version {0} · Build {1} ({2})', [appVersion, buildNumber, buildSha]);

class WhatsNew {
  const WhatsNew(this.id, this.title, this.lines);

  /// Stays the same for one set of notes; a new id shows the notes once after the update.
  final String id;
  final String title;
  final List<String> lines;
}

List<WhatsNew> get whatsNew => [
  WhatsNew('2026-12-22', t('Easier To Use'), [
    t('Add your phone as a camera with one button, right from Share.'),
    t("Camera From Anywhere: send your camera when you're away from home, in one tap."),
    t('Your own cards: use your pictures and words for Stand By, Privacy and Dead Zone.'),
    t('Share shows which leaf your camera or screen goes to.'),
    t("Reconnects faster when your Wi-Fi drops or your PC's address changes, and says what's wrong if it can't."),
    t('A tidier Home, Chat and menu.'),
  ]),
  WhatsNew('2026-12-10', t('Lighter and Steadier'), [
    t('Your camera goes straight to SprigCast, lighter on your PC.'),
    t('Turning your phone turns the picture smoothly in SprigCast.'),
    t('Your screen share sends at the size you pick (720p or 1080p).'),
    t('When your phone is warm or Battery Saver is on, sharing gets lighter by itself.'),
    t('If your phone leaves Wi-Fi, sharing stops and tells you why.'),
    t('A tip before sharing on slow or weak Wi-Fi.'),
    t('If your PC gets a new address, the app finds it again by itself.'),
    t('The app checks it is talking to your own PC from the first connect.'),
    t('A timer shows how long you have been sharing, and Share Again restarts a share that stopped.'),
    t('The build number now shows in the menu.'),
  ]),
];

/// Remembers which notes were seen, so they show once per update.
class WhatsNewSeen {
  const WhatsNewSeen();
  static const _s = FlutterSecureStorage();

  Future<bool> unseen() async {
    try {
      return whatsNew.isNotEmpty && await _s.read(key: 'whatsNewSeen') != whatsNew.first.id;
    } catch (_) {
      return false;
    }
  }

  Future<void> seen() async {
    try {
      await _s.write(key: 'whatsNewSeen', value: whatsNew.first.id);
    } catch (_) {}
  }
}
