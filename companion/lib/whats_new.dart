// The build number (set by CI from its run number, so every APK is told apart: before, every build said 0.1.0) and
// "What's New": short notes in the streamer's words, newest first, shown once after an update and from the menu.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

const appVersion = '0.1.0';
const buildNumber = int.fromEnvironment('BUILD_NUMBER');
const buildSha = String.fromEnvironment('BUILD_SHA');

/// "Version 0.1.0 · Build 412 (926571d)", or "(test copy)" for one built by hand.
String get buildLabel =>
    buildNumber == 0 ? 'Version $appVersion (test copy)' : 'Version $appVersion · Build $buildNumber ($buildSha)';

class WhatsNew {
  const WhatsNew(this.id, this.title, this.lines);

  /// Stays the same for one set of notes; a new id shows the notes once after the update.
  final String id;
  final String title;
  final List<String> lines;
}

const whatsNew = [
  WhatsNew('2026-12-10', 'Lighter and Steadier', [
    'Your camera goes straight to SprigCast, lighter on your PC.',
    'Turning your phone turns the picture smoothly in SprigCast.',
    'Your screen share sends at the size you pick (720p or 1080p).',
    'When your phone is warm or Battery Saver is on, sharing gets lighter by itself.',
    'If your phone leaves Wi-Fi, sharing stops and tells you why.',
    'A tip before sharing on slow or weak Wi-Fi.',
    'If your PC gets a new address, the app finds it again by itself.',
    'The app checks it is talking to your own PC from the first connect.',
    'A timer shows how long you have been sharing, and Share Again restarts a share that stopped.',
    'The build number now shows in the menu.',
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
