import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/ui/theme.dart';

void main() {
  test('viewer counts: short for a pill, whole words for a screen reader', () {
    expect(
      [shortCount(0), shortCount(950), shortCount(1000), shortCount(1250), shortCount(12400), shortCount(1300000)],
      ['0', '950', '1K', '1.3K', '12K', '1.3M'],
    );
    expect(viewerWords(1), '1 Viewer');
    expect(viewerWords(42), '42 Viewers');
  });
}
