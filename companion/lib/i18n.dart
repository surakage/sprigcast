// The phone app's languages (user 2026-12-18): English, Spanish and French. Every word on screen goes through t(),
// keyed by its English; the catalogs in l10n/ hold the Spanish and French. A missing line falls back to English, so
// a new screen never shows a blank. SprigCast's own words stay as the desktop app has them (Poppy's catalogs):
// Bloom, sprig, leaf, Live, Build. Spanish uses tú; French uses vous.
import 'package:flutter/foundation.dart' show ValueNotifier, visibleForTesting;
import 'package:flutter/services.dart' show MethodChannel;
import 'package:flutter/widgets.dart' show WidgetsBinding;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'l10n/es.dart';
import 'l10n/fr.dart';

/// The languages the app offers, each named in its own language.
const appLanguages = {'en': 'English', 'es': 'Español', 'fr': 'Français'};

const _catalogs = <String, Map<String, String>>{'es': es, 'fr': fr};

/// The language in use now ('en', 'es' or 'fr'). The app rebuilds when it changes.
// (APP_LANG lets a test run start in another language: flutter test --dart-define=APP_LANG=es)
final appLang = ValueNotifier<String>(const String.fromEnvironment('APP_LANG', defaultValue: 'en'));

/// What the streamer picked in the menu: 'system' (follow the phone) or a language code.
String langPick = 'system';

const _key = 'app.lang';

/// The phone's own language, when the app has it.
String phoneLanguage() {
  for (final l in WidgetsBinding.instance.platformDispatcher.locales) {
    if (appLanguages.containsKey(l.languageCode)) return l.languageCode;
  }
  return 'en';
}

/// Reads the saved pick at start (before the first frame is fine: it only changes [appLang]).
Future<void> loadLanguage() async {
  try {
    langPick = await const FlutterSecureStorage().read(key: _key) ?? 'system';
  } catch (_) {
    langPick = 'system';
  }
  applyLanguage();
  tellNativeLanguage();
}

/// The phone's own side (Android notifications, the Quick Settings tile, the bubble) speaks the same language.
void tellNativeLanguage() {
  const MethodChannel('sprigcast/device').invokeMethod<void>('language', {'code': appLang.value}).catchError((_) {});
}

/// Follows [langPick] (or the phone, for 'system').
void applyLanguage() {
  final code = langPick == 'system' ? phoneLanguage() : langPick;
  appLang.value = appLanguages.containsKey(code) ? code : 'en';
}

Future<void> pickLanguage(String pick) async {
  langPick = pick;
  applyLanguage();
  try {
    await const FlutterSecureStorage().write(key: _key, value: pick);
  } catch (_) {}
}

/// [en] in the app's language; {0}, {1} ... take [args] in order.
/// A key may carry a note after '|' when the same English means two things ('Back|camera' vs 'Back'); English
/// shows the part before it.
String t(String en, [List<Object?> args = const []]) {
  final s = _catalogs[appLang.value]?[en] ?? (en.contains('|') ? en.substring(0, en.indexOf('|')) : en);
  if (args.isEmpty) return s;
  var out = s;
  for (var i = 0; i < args.length; i++) {
    out = out.replaceAll('{$i}', '${args[i]}');
  }
  // Spanish says "la una" and "las dos": "hasta la 01:00", "a la 1:30" (Poppy, 2027-01-01; the PC does the same)
  if (appLang.value == 'es') out = out.replaceAllMapped(_lasOne, (m) => '${m[1]}a ${m[2]}');
  return out;
}

final _lasOne = RegExp(r'\b([Ll])as (0?1:\d\d)');

/// For tests: every catalog by code.
@visibleForTesting
Map<String, Map<String, String>> get catalogs => _catalogs;

/// A number with [places] after the point, as the language writes it: 4.0 in English, 4,0 in Spanish and French.
String decimal(num value, [int places = 1]) {
  final words = value.toStringAsFixed(places);
  return appLang.value == 'en' ? words : words.replaceFirst('.', ',');
}
