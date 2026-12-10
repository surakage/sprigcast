import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';

void main() {
  test('the share timer reads like a clock', () {
    expect(shareTime(const Duration(seconds: 42)), '0:42');
    expect(shareTime(const Duration(minutes: 12, seconds: 5)), '12:05');
    expect(shareTime(const Duration(hours: 1, minutes: 2, seconds: 5)), '1:02:05');
  });
}
