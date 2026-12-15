// The Privacy Lock / Privacy Break cards viewers see. To also save pictures (one sheet with every card):
// SHOTS=/some/folder flutter test test/privacy_card_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/golive/privacy_card.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  test('the words never claim the wrong mic', () {
    expect(privacyWords(locked: true, micOn: true), ('PRIVACY LOCK ON', 'Stream Is Fine · Back Soon', 'Mic Is Off'));
    expect(privacyWords(locked: false, micOn: true).$3, 'You Can Still Hear Us');
    expect(privacyWords(locked: false, micOn: false).$3, 'Mic Is Off');
    expect(privacyWords(locked: false, micOn: true).$1, 'PRIVACY BREAK');
  });

  test('no joke reads like a fault', () {
    for (final j in privacyJokes) {
      expect(j.toLowerCase(), isNot(matches(RegExp(r'error|broken stream|technical|buffer|unplug|loading'))));
    }
    expect(nextPrivacyJoke(last: privacyJokes.first), isNot(privacyJokes.first));
    expect(pickPrivacyStyle(last: 'padlock'), isNot('padlock'));
  });

  test('every card paints wide, tall and small (360p)', () async {
    for (final style in privacyStyles) {
      for (final (w, h) in [(1280, 720), (720, 1280), (640, 360)]) {
        final card = await privacyRgba(style, privacyJokes[0], w, h, locked: true, micOn: true);
        expect((card.width, card.height, card.rgba.length), (w, h, w * h * 4));
      }
    }
  });

  test('one sheet with every card', () async {
    if (shots == null) return;
    // each style wide (locked, then the leave-the-app break), then every style tall, five to a row
    const cw = 640.0, ch = 360.0, tw = 240.0, th = 427.0, pad = 16.0;
    final n = privacyStyles.length;
    final tallRows = (n / 5).ceil();
    final width = pad + 2 * (cw + pad), height = pad + n * (ch + pad) + tallRows * (th + pad);
    final r = ui.PictureRecorder();
    final c = Canvas(r);
    c.drawRect(Rect.fromLTWH(0, 0, width, height), Paint()..color = const Color(0xff222222));
    for (var i = 0; i < n; i++) {
      for (var k = 0; k < 2; k++) {
        c.save();
        c.translate(pad + k * (cw + pad), pad + i * (ch + pad));
        drawPrivacy(
          c,
          privacyStyles[i],
          privacyJokes[(i * 2 + k) % privacyJokes.length],
          cw,
          ch,
          locked: k == 0,
          micOn: true,
        );
        c.restore();
      }
    }
    for (var i = 0; i < n; i++) {
      c.save();
      c.translate(pad + (i % 5) * (tw + pad * 0.6), pad + n * (ch + pad) + (i ~/ 5) * (th + pad));
      drawPrivacy(c, privacyStyles[i], privacyJokes[(i + 9) % privacyJokes.length], tw, th, locked: true, micOn: false);
      c.restore();
    }
    final image = await r.endRecording().toImage(width.toInt(), height.toInt());
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$shots/privacy-cards.png').writeAsBytes(png!.buffer.asUint8List());
  });
}
