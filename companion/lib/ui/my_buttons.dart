// My Buttons, as older versions kept them on this phone: mutes (now Home's three sounds) and hotkey actions (now a page
// on the Deck). Only read, so nobody loses their buttons.
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// One picked button: kind "sound" (id = sound id) or "hotkey" (id = hotkey action id).
class MyButton {
  const MyButton(this.kind, this.id, this.label);
  final String kind, id, label;

  static MyButton? fromJson(Object? j) => j is Map && j['kind'] is String && j['id'] is String
      ? MyButton('${j['kind']}', '${j['id']}', '${j['label'] ?? j['id']}')
      : null;
}

/// Keeps the picked buttons in the phone's storage.
class ButtonsKeeper {
  const ButtonsKeeper();
  static const _s = FlutterSecureStorage();

  Future<List<MyButton>> load() async {
    try {
      final raw = await _s.read(key: 'buttons');
      if (raw == null) return [];
      return (jsonDecode(raw) as List).map(MyButton.fromJson).whereType<MyButton>().toList();
    } catch (_) {
      return [];
    }
  }

  /// The actions already have their Deck page.
  Future<bool> moved() async => await _s.read(key: 'buttonsMoved').catchError((_) => 'yes') == 'yes';
  Future<void> setMoved() => _s.write(key: 'buttonsMoved', value: 'yes').catchError((_) {});
}
