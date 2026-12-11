import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  setUpAll(loadFonts);
  const style = TextStyle(fontFamily: 'Nunito', fontSize: 15, fontWeight: FontWeight.w800);

  test('a short name keeps its size; a long one steps down to fit two lines', () {
    expect(TwoLines.fit('BRB', style, 120, TextScaler.noScaling), 15);
    final long = TwoLines.fit('Art Stream: Painting the Sloth Village Together', style, 120, TextScaler.noScaling);
    expect(long, lessThan(15));
    expect(long, greaterThanOrEqualTo(12.5));
  });

  test('a single word too wide for the line counts as not fitting (no mid-word break)', () {
    expect(TwoLines.fit('Supercalifragilistic', style, 110, TextScaler.noScaling), lessThan(15));
  });
}
