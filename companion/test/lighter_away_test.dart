import 'dart:typed_data';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/log.dart';
import 'package:sprigcast_companion/main.dart' show lighterAway, pictureCacheBytes;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('out of sight: decoded pictures nothing holds are let go', () async {
    final cache = PaintingBinding.instance.imageCache;
    cache.maximumSizeBytes = pictureCacheBytes;
    expect(cache.maximumSizeBytes, 40 << 20);
    final pic = MemoryImage(_png);
    final done = pic.resolve(ImageConfiguration.empty);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(cache.containsKey(pic) || done.key != null, isTrue);
    lighterAway();
    expect(cache.currentSize, 0);
    expect(PhoneLog.away.value, isFalse);
  });
}

// a 1x1 PNG
final _png = Uint8List.fromList(const [
  0x89,
  0x50,
  0x4E,
  0x47,
  0x0D,
  0x0A,
  0x1A,
  0x0A,
  0x00,
  0x00,
  0x00,
  0x0D,
  0x49,
  0x48,
  0x44,
  0x52,
  0x00,
  0x00,
  0x00,
  0x01,
  0x00,
  0x00,
  0x00,
  0x01,
  0x08,
  0x06,
  0x00,
  0x00,
  0x00,
  0x1F,
  0x15,
  0xC4,
  0x89,
  0x00,
  0x00,
  0x00,
  0x0D,
  0x49,
  0x44,
  0x41,
  0x54,
  0x78,
  0x9C,
  0x63,
  0xF8,
  0xCF,
  0xC0,
  0xF0,
  0x1F,
  0x00,
  0x05,
  0x00,
  0x01,
  0xFF,
  0x89,
  0x99,
  0x3D,
  0x1D,
  0x00,
  0x00,
  0x00,
  0x00,
  0x49,
  0x45,
  0x4E,
  0x44,
  0xAE,
  0x42,
  0x60,
  0x82,
]);
