// The phone's away rules give the PC's answer for every listed action (cases made by the PC's rule()).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/anywhere_rules.dart';

AwayRule _from(String pc) => switch (pc) {
  'allowed' => AwayRule.allowed,
  'hold' => AwayRule.hold,
  _ => AwayRule.homeOnly,
};

void main() {
  final cases = jsonDecode(File('test/anywhere_rules_cases.json').readAsStringSync()) as Map<String, dynamic>;
  test('actions', () {
    for (final e in (cases['rules'] as Map).entries) {
      expect(awayRule('${e.key}'), _from('${e.value}'), reason: '${e.key}');
    }
  });
  test('hotkeys', () {
    for (final e in (cases['hotkeys'] as Map).entries) {
      expect(awayRule('hotkey.run', hotkey: '${e.key}'), _from('${e.value}'), reason: '${e.key}');
    }
  });
}
