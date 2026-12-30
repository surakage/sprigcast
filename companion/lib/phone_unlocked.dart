// iOS can start the app by itself while the phone is locked (seen right after an install, 2026-12-30). Everything the
// app keeps is shut away then (keychain error -25308), so the saved PC, sign-ins and settings all read as missing, and
// the app opened later as if it was new. So nothing is read and no page is made until the phone is unlocked.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'log.dart';

bool _shut(Object e) => e is PlatformException && '${e.code} ${e.message} ${e.details}'.contains('-25308');

/// Done at once on Android and on an unlocked iPhone. Asks twice a second while it's locked (iOS pauses an app out of
/// sight, so that costs nothing); with the app on screen the phone is unlocked, so it then gives up after 3 seconds.
Future<void> phoneUnlocked({Future<void> Function()? read}) async {
  if (defaultTargetPlatform != TargetPlatform.iOS) return;
  final ask = read ?? () => const FlutterSecureStorage().read(key: 'look');
  var waited = false, seen = 0;
  while (true) {
    try {
      await ask();
      break;
    } catch (e) {
      if (!_shut(e)) return; // something else: each page has its own answer to that
      if (!waited) PhoneLog.add('app: started while the phone is locked, waiting');
      waited = true;
      if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed && ++seen > 6) {
        PhoneLog.add('app: saved settings still locked');
        return;
      }
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
  }
  if (waited) PhoneLog.add('app: phone unlocked');
}
