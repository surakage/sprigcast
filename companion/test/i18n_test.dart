// Spanish and French (user 2026-12-18): every word the app shows has both, with the same {0} slots, and the
// language follows the phone unless picked in the menu.
import 'dart:io';
import 'dart:ui' show Locale;

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/i18n.dart';

final _dartT = RegExp(r'''(?<![\w.$])t\(\s*(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)")\s*[,)]''');
final _ktT = RegExp(r'''Tr\.t\(\s*"((?:[^"\\\n]|\\.)*)"\s*[,)]''');
final _slot = RegExp(r'\{\d+\}');

String _unescape(String s) => s.replaceAllMapped(RegExp(r'\\(.)'), (m) => m[1] == 'n' ? '\n' : m[1]!);

Set<String> _usedKeys() {
  final keys = <String>{'Modes', 'Auto Mod', 'Chatters', 'Unfollows'};
  for (final f in Directory('lib').listSync(recursive: true).whereType<File>()) {
    if (!f.path.endsWith('.dart') || f.path.contains('l10n')) continue;
    for (final m in _dartT.allMatches(f.readAsStringSync())) {
      keys.add(_unescape(m[1] ?? m[2]!));
    }
  }
  return keys;
}

void main() {
  test('every word has Spanish and French (python3 tool/i18n_build.py missing lists gaps)', () {
    final used = _usedKeys();
    expect(used.length, greaterThan(900));
    for (final code in ['es', 'fr']) {
      final missing = used.where((k) => catalogs[code]![k] == null).toList();
      expect(missing, isEmpty, reason: '$code is missing ${missing.length}: ${missing.take(10)}');
    }
  });

  test('the Android side has its words too', () {
    final dir = Directory('android/app/src/main/kotlin/com/slothbloom/sprigcast_companion');
    final cat = File('${dir.path}/TrCatalog.kt').readAsStringSync();
    for (final f in dir.listSync().whereType<File>().where((f) => f.path.endsWith('.kt'))) {
      for (final m in _ktT.allMatches(f.readAsStringSync())) {
        final k = m[1]!;
        expect(
          cat.contains('"$k" to'),
          isTrue,
          reason: '${f.path}: "$k" has no Spanish/French; run tool/i18n_build.py',
        );
      }
    }
  });

  test('translations keep the same {0} slots', () {
    for (final code in ['es', 'fr']) {
      catalogs[code]!.forEach((en, tr) {
        final want = _slot.allMatches(en).map((m) => m[0]).toSet();
        final got = _slot.allMatches(tr).map((m) => m[0]).toSet();
        expect(got, want, reason: '$code "$en" -> "$tr"');
      });
    }
  });

  test('Spanish says la 01:00 but las 02:00 and las 11:00', () {
    addTearDown(() => appLang.value = 'en');
    appLang.value = 'es';
    expect(t('Paused until {0}', ['01:00']).endsWith('01:00'), isTrue);
    expect(t('x a las {0}', ['01:00']), 'x a la 01:00');
    expect(t('Las {0}', ['1:30']), 'La 1:30');
    expect(t('x a las {0}', ['11:00']), 'x a las 11:00');
    expect(t('x a las {0}', ['02:00']), 'x a las 02:00');
    appLang.value = 'fr';
    expect(t('x a las {0}', ['01:00']), 'x a las 01:00');
  });

  test('t() fills slots, falls back to English and drops a | note', () {
    addTearDown(() => appLang.value = 'en');
    appLang.value = 'es';
    expect(t('Cancel'), 'Cancelar');
    expect(t('Ban {0}?', ['Ana']), '¿Banear a Ana?');
    expect(t('Not a key anywhere'), 'Not a key anywhere');
    appLang.value = 'fr';
    expect(t('Good|signal'), 'Bon');
    appLang.value = 'en';
    expect(t('Good|signal'), 'Good');
    expect(t('{0} and {1}', [1, 2]), '1 and 2');
  });

  test("Phone's Language follows the phone; a pick wins", () async {
    final binding = TestWidgetsFlutterBinding.ensureInitialized();
    addTearDown(() {
      binding.platformDispatcher.clearLocalesTestValue();
      langPick = 'system';
      appLang.value = 'en';
    });
    binding.platformDispatcher.localesTestValue = const [Locale('de', 'DE'), Locale('fr', 'CA')];
    langPick = 'system';
    applyLanguage();
    expect(appLang.value, 'fr');
    binding.platformDispatcher.localesTestValue = const [Locale('de')];
    applyLanguage();
    expect(appLang.value, 'en');
    langPick = 'es';
    applyLanguage();
    expect(appLang.value, 'es');
  });
}
