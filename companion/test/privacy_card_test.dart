// The Privacy Lock / Privacy Break cards viewers see. To also save pictures (one sheet with every card):
// SHOTS=/some/folder flutter test test/privacy_card_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/golive/privacy_card.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);

  // user 2026-12-23: "the updated image i shared for the privacy screen was not updated it still shows the old ones"
  test('every privacy card shows its own picture', () async {
    final seen = <String>{};
    for (final style in privacyStyles) {
      final pic = await privacyPicture(style);
      expect(pic, isNotNull, reason: '$style has no picture in assets/privacy');
      expect(pic!.width > pic.height ? pic.width : pic.height, inInclusiveRange(480, 640));
      final small = await privacyPicture(style, size: 200);
      expect(small!.width <= 200 && small.height <= 200, isTrue);
      final px = (await small.toByteData())!.buffer.asUint8List();
      var clear = 0;
      for (var i = 3; i < px.length; i += 4) {
        if (px[i] == 0) clear++;
      }
      expect(clear, greaterThan(0), reason: '$style has a background of its own');
      seen.add('${pic.width}x${pic.height} ${px.fold<int>(0, (a, b) => (a * 31 + b) & 0x3fffffff)}');
      // it's on the card viewers get, not only in the app
      final card = await privacyRgba(style, '', 640, 360, locked: true, micOn: false);
      final r = ui.PictureRecorder();
      drawPrivacy(Canvas(r), style, '', 640, 360, locked: true, micOn: false);
      final plain = (await (await r.endRecording().toImage(640, 360)).toByteData())!.buffer.asUint8List();
      var changed = 0;
      for (var i = 0; i < plain.length; i += 4) {
        if ((plain[i] - card.rgba[i]).abs() > 24 || (plain[i + 1] - card.rgba[i + 1]).abs() > 24) changed++;
      }
      expect(changed, greaterThan(640 * 360 ~/ 20), reason: '$style went out without its picture');
    }
    expect(seen.length, privacyStyles.length);
    expect(await privacyPicture(deadZoneStyles[0]), isNull);
  });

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

  test('the dead zone card says the signal dropped and the stream is still on', () async {
    expect(privacyWords(locked: false, micOn: true, deadZone: true), (
      'LOST SIGNAL',
      'On The Move · Back Soon',
      'Stream Still On',
    ));
    expect(deadZoneStyles.any(privacyStyles.contains), isFalse); // its own art, no privacy pictures
    expect(nextDeadZoneJoke(last: deadZoneJokes[0]), isNot(deadZoneJokes[0]));
    for (final (w, h) in [(1280, 720), (640, 360)]) {
      final card = await privacyRgba(
        deadZoneStyles[0],
        deadZoneJokes[0],
        w,
        h,
        locked: false,
        micOn: true,
        deadZone: true,
      );
      expect(card.rgba.length, w * h * 4);
    }
    if (shots == null) return;
    const cw = 640.0, ch = 360.0, pad = 16.0;
    final rows = (deadZoneStyles.length / 2).ceil();
    final width = pad + 2 * (cw + pad), height = pad + rows * (ch + pad);
    final r = ui.PictureRecorder();
    final c = Canvas(r);
    c.drawRect(Rect.fromLTWH(0, 0, width, height), Paint()..color = const Color(0xff222222));
    for (var i = 0; i < deadZoneStyles.length; i++) {
      c.save();
      c.translate(pad + (i % 2) * (cw + pad), pad + (i ~/ 2) * (ch + pad));
      drawPrivacy(c, deadZoneStyles[i], deadZoneJokes[i * 2], cw, ch, locked: false, micOn: true, deadZone: true);
      c.restore();
    }
    final image = await r.endRecording().toImage(width.toInt(), height.toInt());
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$shots/dead-zone-cards.png').writeAsBytes(png!.buffer.asUint8List());
  });

  test('one sheet with every card', () async {
    if (shots == null) return;
    // each style wide (locked, then the leave-the-app break), then every style tall, five to a row
    final art = {for (final s in privacyStyles) s: await privacyPicture(s)};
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
          art: art[privacyStyles[i]],
        );
        c.restore();
      }
    }
    for (var i = 0; i < n; i++) {
      c.save();
      c.translate(pad + (i % 5) * (tw + pad * 0.6), pad + n * (ch + pad) + (i ~/ 5) * (th + pad));
      drawPrivacy(
        c,
        privacyStyles[i],
        privacyJokes[(i + 9) % privacyJokes.length],
        tw,
        th,
        locked: true,
        micOn: false,
        art: art[privacyStyles[i]],
      );
      c.restore();
    }
    final image = await r.endRecording().toImage(width.toInt(), height.toInt());
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$shots/privacy-cards.png').writeAsBytes(png!.buffer.asUint8List());
  });
}
