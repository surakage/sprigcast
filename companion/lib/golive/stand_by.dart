import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

import '../i18n.dart';

/// The Stand By card for Go Live On Phone's camera pause (user 2026-12-11: "this is for mobile when they want to
/// pause the camera so they do not show something private but still can talk"). Viewers see a joke "PLEASE STAND
/// BY" card while the phone's mic keeps going.
///
/// The same cards as the PC's (Bramble's src/sprigcast/core/stand_by.py on claude/stand-by-more): the same styles,
/// words, jokes and drawings, painted here with Flutter so the phone needs no PC. Plain shapes and seeded
/// randomness, so each card is the same picture every time. It is drawn once when Go Live starts (and again only
/// when the picks change), then handed to the stream as one still picture: pausing costs nothing per frame.

/// Style ids in menu order ([surprise] first: a different style each pause, never the same twice in a row).
const surprise = 'random';
const standByStyles = ['bars', 'dark', 'light', 'static', 'loading', 'construction', 'paused', 'coffee'];
Map<String, String> get standByNames => {
  surprise: t('Surprise Me'),
  'bars': t('Color Bars'),
  'dark': t('Canopy Dark'),
  'light': t('Canopy Light'),
  'static': t('TV Static'),
  'loading': t('Stuck Loading'),
  'construction': t('Under Construction'),
  'paused': t('Game Paused'),
  'coffee': t('Coffee Break'),
};

String get _title => t('PLEASE STAND BY');
String get _subtitle => t('Technical Difficulties');

/// Each style's own words: title lines wide, title lines tall, subtitle.
Map<String, (List<String>, List<String>, String)> get _words => {
  'loading': ([t('LOADING... 99%')], ['LOADING...', '99%'], t('Please Stand By')),
  'construction': ([t('UNDER CONSTRUCTION')], [t('UNDER'), t('CONSTRUCTION')], t('Please Stand By')),
  'paused': ([t('GAME PAUSED')], [t('GAME'), t('PAUSED')], t('Press Start to Continue')),
  'coffee': ([t('BRB: COFFEE')], [t('BRB:'), t('COFFEE')], t('Please Stand By')),
};

List<String> get standByJokes => [
  t("Our camera saw something it can't unsee."),
  t('Error 404: Face Not Found'),
  t('A technician has been sent. They are also confused.'),
  t('Have you tried turning the streamer off and on again?'),
  t('The hamster that powers the camera is on break.'),
  t('Nothing to see here. Literally.'),
  t("We're legally not allowed to show you this."),
  t('Camera is buffering its feelings.'),
  t('BRB, untangling cables.'),
  t('Paused for snack reasons.'),
  t('The camera is shy right now.'),
  t('Plot twist incoming. Please hold.'),
  t('Our intern unplugged something.'),
  t('Reticulating splines...'),
  t('Still talking, just not showing. Trust us.'),
];

/// Letters in a streamer's own line.
const standByLineMost = 60;

const _bars = [0xffc0c0c0, 0xffc0c000, 0xff00c0c0, 0xff00c000, 0xffc000c0, 0xffc00000, 0xff0000c0];
const _low = [0xff0000c0, 0xff131313, 0xffc000c0, 0xff131313, 0xff00c0c0, 0xff131313, 0xffc0c0c0];
const _strip = [0xff00214c, 0xffffffff, 0xff32006a, 0xff131313, 0xff090909, 0xff131313, 0xff1d1d1d, 0xff131313];

final _random = math.Random();

/// The style to show this time: the chosen one, or for Surprise Me a random one that isn't [last].
String pickStandByStyle(String chosen, {String last = ''}) {
  if (standByStyles.contains(chosen)) return chosen;
  final choices = standByStyles.where((s) => s != last).toList();
  return choices[_random.nextInt(choices.length)];
}

/// A joke line, never [last] again.
String nextStandByJoke({String last = ''}) {
  final choices = standByJokes.where((j) => j != last).toList();
  return choices[_random.nextInt(choices.length)];
}

/// The card at [w] x [h] as a picture. [line] = the small bottom line (a joke or the streamer's own; '' = none).
Future<ui.Image> paintStandBy(String style, String line, int w, int h) {
  w = math.max(16, w);
  h = math.max(16, h);
  final recorder = ui.PictureRecorder();
  final c = Canvas(recorder, Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()));
  drawStandBy(c, style, line, w.toDouble(), h.toDouble());
  return recorder.endRecording().toImage(w, h);
}

/// The card as raw RGBA bytes (what the stream takes), with its size.
Future<({Uint8List rgba, int width, int height})> standByRgba(String style, String line, int w, int h) async {
  final image = await paintStandBy(style, line, w, h);
  try {
    final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    return (rgba: data!.buffer.asUint8List(), width: image.width, height: image.height);
  } finally {
    image.dispose();
  }
}

/// Draws the card into [c] (also used for the setup's small preview).
void drawStandBy(Canvas c, String style, String line, double w, double h) {
  style = standByStyles.contains(style) ? style : 'bars';
  line = line.trim();
  if (line.length > standByLineMost) line = line.substring(0, standByLineMost);
  c.save();
  c.clipRect(Rect.fromLTWH(0, 0, w, h));
  c.drawRect(Rect.fromLTWH(0, 0, w, h), Paint()..color = const Color(0xff0e0e10));
  final (band, colours) = switch (style) {
    'bars' => _drawBars(c, w, h),
    'static' => _drawStatic(c, w, h),
    'loading' => _drawLoading(c, w, h),
    'construction' => _drawConstruction(c, w, h),
    'paused' => _drawPaused(c, w, h),
    'coffee' => _drawCoffee(c, w, h),
    _ => _drawCanopy(c, w, h, style == 'dark'),
  };
  _drawWords(c, w, h, band, colours, line, style);
  c.restore();
}

typedef _Band = (double, double);
typedef _Colours = (Color, Color, Color); // accent, words, background

Paint _fill(int argb) => Paint()
  ..color = Color(argb)
  ..isAntiAlias = true;

Paint _pen(int argb, double width) => Paint()
  ..color = Color(argb)
  ..style = PaintingStyle.stroke
  ..strokeWidth = width
  ..strokeCap = StrokeCap.round
  ..isAntiAlias = true;

void _rect(Canvas c, double x0, double y0, double x1, double y1, int argb) =>
    c.drawRect(Rect.fromLTRB(x0, y0, x1, y1), Paint()..color = Color(argb));

void _plain(Canvas c, double w, double h, int argb) => _rect(c, 0, 0, w, h, argb);

(_Band, _Colours) _drawBars(Canvas c, double w, double h) {
  final tall = h > w;
  final bh = h * (tall ? 0.5 : 0.58);
  final bw = w / 7;
  for (var i = 0; i < 7; i++) {
    _rect(c, i * bw, 0, (i + 1) * bw + 1, bh, _bars[i]);
  }
  final lh = h * 0.07;
  for (var i = 0; i < 7; i++) {
    _rect(c, i * bw, bh, (i + 1) * bw + 1, bh + lh, _low[i]);
  }
  final sh = h * 0.06;
  final sw = w / _strip.length;
  for (var i = 0; i < _strip.length; i++) {
    _rect(c, i * sw, h - sh, (i + 1) * sw + 1, h, _strip[i]);
  }
  final drips = math.Random(7); // the same drips every time
  for (var i = 0; i < 7; i++) {
    final p = _fill(_bars[i]);
    for (var k = 0; k < 2; k++) {
      final x = i * bw + bw * (0.25 + 0.5 * k);
      final dw = math.max(6.0, bw * 0.12);
      final length = h * (0.03 + drips.nextDouble() * 0.06);
      c.drawRRect(
        RRect.fromRectAndRadius(Rect.fromLTWH(x - dw / 2, bh - 4, dw, length + 4), Radius.circular(dw / 2)),
        p,
      );
      c.drawOval(Rect.fromCenter(center: Offset(x, bh + length + dw * 0.1), width: dw * 1.4, height: dw * 1.4), p);
    }
  }
  _stickyNote(c, w, h, bh, tall);
  return ((bh + lh, h - sh), (const Color(0xffffd640), const Color(0xffffffff), const Color(0xff0e0e10)));
}

void _stickyNote(Canvas c, double w, double h, double barsBottom, bool tall) {
  final nw = math.min(w, h) * (tall ? 0.5 : 0.30);
  final nh = nw * 0.62;
  final x = w * (tall ? 0.38 : 0.62);
  final y = barsBottom * 0.18;
  c.save();
  c.translate(x + nw / 2, y + nh / 2);
  c.rotate(8 * math.pi / 180);
  c.translate(-nw / 2, -nh / 2);
  c.drawRect(Rect.fromLTWH(3, 5, nw, nh), Paint()..color = const Color(0x3c000000)); // a soft shadow
  c.drawRect(Rect.fromLTWH(0, 0, nw, nh), Paint()..color = const Color(0xffffec78));
  c.drawRect(Rect.fromLTWH(0, 0, nw, nh * 0.16), Paint()..color = const Color(0xfff2d65a));
  final texts = [t('BRB,'), t('fixing it with tape')];
  final size = _fit(texts, 'Nunito', FontWeight.w800, nh * 0.2, nw * 0.86);
  final top = nh * 0.30;
  for (var k = 0; k < texts.length; k++) {
    final tp = _text(texts[k], 'Nunito', FontWeight.w800, size, const Color(0xff3c3214));
    tp.paint(c, Offset((nw - tp.width) / 2, top + k * tp.height * 1.05));
  }
  final tape = Path()
    ..moveTo(nw * 0.36, -nh * 0.08)
    ..lineTo(nw * 0.62, -nh * 0.05)
    ..lineTo(nw * 0.61, nh * 0.1)
    ..lineTo(nw * 0.35, nh * 0.07)
    ..close();
  c.drawPath(tape, Paint()..color = const Color(0xdce1e1d7));
  c.restore();
}

(_Band, _Colours) _drawCanopy(Canvas c, double w, double h, bool dark) {
  final bg = dark ? 0xff14211b : 0xffeef4ef;
  final fg = dark ? 0xffecf3ee : 0xff1f2e27;
  final accent = dark ? 0xffffc44d : 0xffb07000;
  _plain(c, w, h, bg);
  final rh = math.max(8.0, h * 0.035);
  final bw = w / 7;
  for (var i = 0; i < 7; i++) {
    _rect(c, i * bw, 0, (i + 1) * bw + 1, rh, _bars[i]);
    _rect(c, i * bw, h - rh, (i + 1) * bw + 1, h, _bars[i]);
  }
  final tall = h > w;
  final cx = w / 2;
  final s = tall ? w * 0.22 : math.min(w, h) * 0.16;
  final ty = h * (tall ? 0.36 : 0.30);
  final lw = math.max(3.0, s / 14);
  final iw = s * 1.6 / 7;
  for (var i = 0; i < 7; i++) {
    // its screen
    _rect(c, cx - s * 0.8 + i * iw, ty - s * 0.48, cx - s * 0.8 + (i + 1) * iw + 0.5, ty + s * 0.48, _bars[i]);
  }
  final pen = _pen(fg, lw);
  c.drawRRect(
    RRect.fromRectAndRadius(Rect.fromLTWH(cx - s, ty - s * 0.7, 2 * s, 1.4 * s), Radius.circular(s / 5)),
    pen,
  );
  c.drawLine(Offset(cx - s / 3, ty - s * 0.7), Offset(cx - s * 0.7, ty - s * 1.1), pen);
  c.drawLine(Offset(cx + s / 3, ty - s * 0.7), Offset(cx + s * 0.7, ty - s * 1.1), pen);
  // knocked out: X eyes and a frown
  final e = s * 0.16;
  for (final ex in [cx - s * 0.38, cx + s * 0.38]) {
    final ey = ty - s * 0.12;
    c.drawCircle(Offset(ex, ey), e * 1.3, _fill(0xff141414));
    final x = _pen(0xffffffff, lw);
    c.drawLine(Offset(ex - e * 0.8, ey - e * 0.8), Offset(ex + e * 0.8, ey + e * 0.8), x);
    c.drawLine(Offset(ex - e * 0.8, ey + e * 0.8), Offset(ex + e * 0.8, ey - e * 0.8), x);
  }
  // Qt's arc runs counter-clockwise from 3 o'clock (20 to 160 degrees: the top of the oval, a frown)
  c.drawArc(
    Rect.fromLTWH(cx - s * 0.3, ty + s * 0.12, s * 0.6, s * 0.43),
    -20 * math.pi / 180,
    -140 * math.pi / 180,
    false,
    _pen(0xff141414, lw + 2),
  );
  // a bandage on its corner
  final bs = s * 0.32;
  for (final angle in [35.0, -55.0]) {
    c.save();
    c.translate(cx + s * 0.82, ty - s * 0.58);
    c.rotate(-angle * math.pi / 180);
    final r = RRect.fromRectAndRadius(Rect.fromLTWH(-bs, -bs * 0.35, bs * 2, bs * 0.7), Radius.circular(bs / 3));
    c.drawRRect(r, _fill(0xffe8be96));
    c.drawRRect(r, _pen(0xff966e50, 2));
    c.drawRect(Rect.fromLTWH(-bs * 0.3, -bs * 0.23, bs * 0.6, bs * 0.46), _fill(0xfffae1c8));
    c.restore();
  }
  // smoke
  final smoke = _pen(dark ? 0xff96a09b : 0xffaab4af, lw);
  for (final (ox, oy, r) in [(0.55, -1.25, 0.13), (0.75, -1.45, 0.17), (0.98, -1.62, 0.21)]) {
    c.drawCircle(Offset(cx + s * ox, ty + s * oy), s * r, smoke);
  }
  return ((ty + s * 0.9, h - rh), (Color(accent), Color(fg), Color(bg)));
}

(_Band, _Colours) _drawStatic(Canvas c, double w, double h) {
  _plain(c, w, h, 0xff202020);
  final noise = math.Random(11);
  final cell = math.max(4, (math.min(w, h) / 90).round());
  final paint = Paint();
  for (var y = 0; y < h; y += cell) {
    final shadeRow = noise.nextInt(41) - 20; // a few brighter rolling lines
    for (var x = 0; x < w; x += cell) {
      final v = (noise.nextInt(201) + 30 + shadeRow).clamp(0, 255);
      paint.color = Color.fromARGB(255, v, v, v);
      c.drawRect(Rect.fromLTWH(x.toDouble(), y.toDouble(), cell.toDouble(), cell.toDouble()), paint);
    }
  }
  final tall = h > w;
  final (top, bottom) = tall ? (h * 0.34, h * 0.70) : (h * 0.30, h * 0.72);
  c.drawRect(Rect.fromLTRB(0, top, w, bottom), Paint()..color = const Color.fromARGB(235, 10, 10, 12));
  return ((top, bottom), (const Color(0xffffd640), const Color(0xffffffff), const Color(0xff0e0e10)));
}

(_Band, _Colours) _drawLoading(Canvas c, double w, double h) {
  _plain(c, w, h, 0xff14211b);
  final tall = h > w;
  final bw = w * (tall ? 0.7 : 0.5);
  final bh = math.max(14.0, h * 0.045);
  final x = (w - bw) / 2;
  final y = h * (tall ? 0.30 : 0.26);
  c.drawRRect(
    RRect.fromRectAndRadius(Rect.fromLTWH(x, y, bw, bh), Radius.circular(bh / 2)),
    _pen(0xffecf3ee, math.max(3.0, bh * 0.18)),
  );
  final inset = bh * 0.22;
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(x + inset, y + inset, (bw - 2 * inset) * 0.99, bh - 2 * inset),
      Radius.circular(bh / 3),
    ),
    _fill(0xff4fd08a),
  );
  final r = bh * 1.1; // the spinner: dots fading round, one fallen off
  final cx = w / 2;
  final cy = y - r * 2.2;
  for (var k = 0; k < 8; k++) {
    final a = k / 8 * math.pi * 2;
    c.drawCircle(
      Offset(cx + math.cos(a) * r, cy + math.sin(a) * r),
      r * 0.18,
      Paint()
        ..color = Color.fromARGB(60 + k * 24, 236, 243, 238)
        ..isAntiAlias = true,
    );
  }
  c.drawCircle(Offset(cx + r * 1.9, cy + r * 1.6), r * 0.18, _fill(0xffecf3ee)); // the one that fell
  return ((y + bh * 1.6, h * 0.95), (const Color(0xffffc44d), const Color(0xffecf3ee), const Color(0xff14211b)));
}

(_Band, _Colours) _drawConstruction(Canvas c, double w, double h) {
  _plain(c, w, h, 0xff1c1c1c);
  final sh = math.max(18.0, h * 0.07);
  for (final y0 in [0.0, h - sh]) {
    c.save();
    c.clipRect(Rect.fromLTWH(0, y0, w, sh));
    c.drawRect(Rect.fromLTWH(0, y0, w, sh), Paint()..color = const Color(0xffffc928));
    final dark = _fill(0xff151515);
    final step = sh * 1.4;
    var x = -sh;
    while (x < w + sh) {
      c.drawPath(
        Path()
          ..moveTo(x, y0 + sh)
          ..lineTo(x + step / 2, y0 + sh)
          ..lineTo(x + step / 2 + sh, y0)
          ..lineTo(x + sh, y0)
          ..close(),
        dark,
      );
      x += step;
    }
    c.restore();
  }
  final tall = h > w;
  final s = tall ? w * 0.3 : h * 0.2;
  final cx = w / 2;
  final base = h * (tall ? 0.40 : 0.42);
  c.drawPath(
    Path()
      ..moveTo(cx - s * 0.12, base - s)
      ..lineTo(cx + s * 0.12, base - s)
      ..lineTo(cx + s * 0.45, base)
      ..lineTo(cx - s * 0.45, base)
      ..close(),
    _fill(0xffff7a1a),
  );
  double at(double t) => s * (0.12 + (0.45 - 0.12) * t);
  for (final (t0, t1) in [(0.35, 0.5), (0.65, 0.8)]) {
    c.drawPath(
      Path()
        ..moveTo(cx - at(t0), base - s + s * t0)
        ..lineTo(cx + at(t0), base - s + s * t0)
        ..lineTo(cx + at(t1), base - s + s * t1)
        ..lineTo(cx - at(t1), base - s + s * t1)
        ..close(),
      _fill(0xfff4f4f4),
    );
  }
  c.drawRRect(
    RRect.fromRectAndRadius(Rect.fromLTWH(cx - s * 0.6, base, s * 1.2, s * 0.12), Radius.circular(s * 0.04)),
    _fill(0xffff7a1a),
  );
  return ((base + s * 0.2, h - sh), (const Color(0xffffc928), const Color(0xffffffff), const Color(0xff1c1c1c)));
}

(_Band, _Colours) _drawPaused(Canvas c, double w, double h) {
  _plain(c, w, h, 0xff1a1630);
  final tall = h > w;
  final u = tall ? w * 0.022 : h * 0.012;
  final step = math.max(2, (u * 0.6).round());
  final scan = Paint()..color = const Color.fromARGB(50, 0, 0, 0);
  for (var y = 0; y < h; y += step) {
    // scanlines
    if ((y ~/ step).isOdd) {
      c.drawRect(Rect.fromLTWH(0, y.toDouble(), w, math.max(1, (u * 0.3).round()).toDouble()), scan);
    }
  }
  final s = u * 10;
  final cx = w / 2;
  final cy = h * (tall ? 0.26 : 0.24);
  for (final dx in [-0.55, 0.15]) {
    c.drawRect(Rect.fromLTWH(cx + s * dx, cy - s * 0.6, s * 0.4, s * 1.2), Paint()..color = const Color(0xffffffff));
  }
  const heart = ['01100110', '11111111', '11111111', '01111110', '00111100', '00011000'];
  final px = u * 0.9;
  for (var k = 0; k < 3; k++) {
    final hx = cx + (k - 1) * px * 11 - px * 4;
    final hy = cy + s * 0.95;
    final paint = Paint()..color = Color(k < 2 ? 0xffff4d6d : 0xff4a4566);
    for (var r = 0; r < heart.length; r++) {
      for (var col = 0; col < heart[r].length; col++) {
        if (heart[r][col] == '1') c.drawRect(Rect.fromLTWH(hx + col * px, hy + r * px, px, px), paint);
      }
    }
  }
  return (
    (cy + s * 0.95 + px * 8, h * 0.95),
    (const Color(0xffffd640), const Color(0xffffffff), const Color(0xff1a1630)),
  );
}

(_Band, _Colours) _drawCoffee(Canvas c, double w, double h) {
  _plain(c, w, h, 0xffeef4ef);
  final tall = h > w;
  final s = tall ? w * 0.3 : h * 0.2;
  final cx = w / 2;
  final top = h * (tall ? 0.26 : 0.22);
  c.drawRRect(
    RRect.fromRectAndRadius(Rect.fromLTWH(cx - s * 0.55, top, s * 1.1, s), Radius.circular(s * 0.12)),
    _fill(0xff7a4b2a),
  );
  c.drawOval(
    Rect.fromCenter(center: Offset(cx + s * 0.62, top + s * 0.45), width: s * 0.44, height: s * 0.5),
    _pen(0xff7a4b2a, s * 0.12),
  );
  c.drawCircle(Offset(cx, top + s * 0.55), s * 0.16, _fill(0xff4fd08a)); // a little leaf mark on the mug
  final steam = _pen(0xff9fb0a7, math.max(3.0, s * 0.05));
  for (final dx in [-0.25, 0.0, 0.25]) {
    c.drawPath(
      Path()
        ..moveTo(cx + s * dx, top - s * 0.08)
        ..cubicTo(
          cx + s * (dx - 0.15),
          top - s * 0.3,
          cx + s * (dx + 0.15),
          top - s * 0.45,
          cx + s * dx,
          top - s * 0.65,
        ),
      steam,
    );
  }
  _rect(c, cx - s * 0.75, top + s, cx + s * 0.75, top + s * 1.06, 0xffc9d6cd); // the table
  return ((top + s * 1.2, h * 0.95), (const Color(0xffb07000), const Color(0xff1f2e27), const Color(0xffeef4ef)));
}

TextPainter _text(String text, String family, FontWeight weight, double size, Color colour) => TextPainter(
  text: TextSpan(
    text: text,
    style: TextStyle(fontFamily: family, fontWeight: weight, fontSize: size, color: colour),
  ),
  textDirection: TextDirection.ltr,
  maxLines: 1,
)..layout();

/// The biggest size (up to [px], whole pixels, at least 8) at which every text fits in [room].
double _fit(List<String> texts, String family, FontWeight weight, double px, double room) {
  var top = math.max(8, px.floor());
  bool fits(int size) =>
      texts.every((t) => _text(t, family, weight, size.toDouble(), const Color(0x00000000)).width <= room);
  if (fits(top)) return top.toDouble();
  var low = 8;
  while (top - low > 1) {
    final mid = (low + top) ~/ 2;
    fits(mid) ? low = mid : top = mid;
  }
  return low.toDouble();
}

double _height(String family, FontWeight weight, double size) =>
    _text('Hg', family, weight, size, const Color(0x00000000)).height;

/// The bottom line as one line, or two when one line would have to shrink below 3/4 of its size.
List<String> _jokeLines(String line, double px, double room) {
  if (line.isEmpty) return [];
  if (_fit([line], 'Nunito', FontWeight.w600, px, room) >= _fit(['x'], 'Nunito', FontWeight.w600, px * 0.75, room)) {
    return [line];
  }
  final words = line.split(RegExp(r'\s+'));
  if (words.length < 2) return [line];
  var best = 1;
  var bestGap = 1 << 30;
  for (var k = 1; k < words.length; k++) {
    final gap = (words.take(k).join(' ').length - words.skip(k).join(' ').length).abs();
    if (gap < bestGap) {
      best = k;
      bestGap = gap;
    }
  }
  return [words.take(best).join(' '), words.skip(best).join(' ')];
}

/// The title (two lines on a tall card), the subtitle and the joke line, centred in [band].
void _drawWords(Canvas c, double w, double h, _Band band, _Colours colours, String line, String style) {
  final (accent, fg, bg) = colours;
  final (top, bottom) = band;
  final tall = h > w;
  final base = tall ? w * 0.13 : h * (style == 'bars' || style == 'static' ? 0.065 : 0.085);
  final room = w * 0.86;
  final (wideTitles, tallTitles, subtitle) = _words[style] ?? ([_title], [t('PLEASE'), t('STAND BY')], _subtitle);
  final titles = tall ? tallTitles : wideTitles;
  final title = 'PressStart2P';
  final f1 = _fit(titles, title, FontWeight.w400, base, room);
  final f2 = _fit([subtitle], 'Nunito', FontWeight.w800, base * (tall ? 0.75 : 0.95), room);
  final small = math.max(12.0, base * 0.5);
  final lines = _jokeLines(line, small, room);
  final f3 = line.isEmpty ? null : _fit(lines, 'Nunito', FontWeight.w600, small, room);
  final m1 = _height(title, FontWeight.w400, f1);
  final m2 = _height('Nunito', FontWeight.w800, f2);
  final m3 = f3 == null ? 0.0 : _height('Nunito', FontWeight.w600, f3);
  final gap = m1 * 0.6;
  var total = titles.length * m1 + (titles.length - 1) * m1 * 0.4 + gap + m2;
  if (f3 != null) total += gap / 2 + m3 * lines.length;
  var y = math.max(top, (top + bottom) / 2 - total / 2);
  void centred(String text, String family, FontWeight weight, double size, Color colour) {
    final tp = _text(text, family, weight, size, colour);
    tp.paint(c, Offset((w - tp.width) / 2, y));
  }

  for (final t in titles) {
    centred(t, title, FontWeight.w400, f1, accent);
    y += m1 * 1.4;
  }
  y += gap - m1 * 0.4;
  centred(subtitle, 'Nunito', FontWeight.w800, f2, fg);
  y += m2 + gap / 2;
  if (f3 != null) {
    final soft = Color.lerp(bg, fg, 0.7)!;
    for (final text in lines) {
      centred(text, 'Nunito', FontWeight.w600, f3, soft);
      y += m3;
    }
  }
}
