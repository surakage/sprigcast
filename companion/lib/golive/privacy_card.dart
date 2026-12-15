import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

/// What viewers see during Privacy Lock, and while the streamer is in another app (user 2026-12-15: "make it clear
/// its not a broken stream but currently locked for privacy reason while still being funny"). Every card has a big
/// plain title, a status line that is always there ("Stream Is Fine · Back Soon" and the true mic state), and one
/// small joke. Nothing on it looks like a fault (no static, no loading bar, no "technical difficulties") and nothing
/// hints at what the streamer is doing. Drawn ahead as one still picture, like the Stand By card.

const privacyStyles = ['padlock', 'dnd', 'curtain', 'secret'];
const privacyNames = {
  'padlock': 'Cool Padlock',
  'dnd': 'Do Not Disturb',
  'curtain': 'Curtain Closed',
  'secret': 'Top Secret',
};

const privacyJokes = [
  "Nothing's broken. We're just being mysterious.",
  'This part is above your clearance level.',
  'The camera signed an NDA.',
  'Some things are between us and the houseplants.',
  "Stream's fine. Secrets are happening.",
  'Our lawyer is a fern, and it said no peeking.',
  "Protecting someone's privacy. Possibly a sandwich's.",
  'The camera is in a top secret meeting.',
  'Classified. Snacks may be involved.',
];

final _random = math.Random();

/// A style that isn't [last].
String pickPrivacyStyle({String last = ''}) {
  final choices = privacyStyles.where((s) => s != last).toList();
  return choices[_random.nextInt(choices.length)];
}

/// A joke that isn't [last].
String nextPrivacyJoke({String last = ''}) {
  final choices = privacyJokes.where((j) => j != last).toList();
  return choices[_random.nextInt(choices.length)];
}

/// The two plain lines every card says. [locked]: Privacy Lock (the mic is always silent then); else the streamer
/// left the app, and [micOn] says whether viewers still hear them.
(String title, String status, String mic) privacyWords({required bool locked, required bool micOn}) => (
  locked ? 'PRIVACY LOCK ON' : 'PRIVACY BREAK',
  'Stream Is Fine · Back Soon',
  locked || !micOn ? 'Mic Is Off' : 'You Can Still Hear Us',
);

Future<ui.Image> paintPrivacy(String style, String joke, int w, int h, {required bool locked, required bool micOn}) {
  w = math.max(16, w);
  h = math.max(16, h);
  final recorder = ui.PictureRecorder();
  final c = Canvas(recorder, Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()));
  drawPrivacy(c, style, joke, w.toDouble(), h.toDouble(), locked: locked, micOn: micOn);
  return recorder.endRecording().toImage(w, h);
}

Future<({Uint8List rgba, int width, int height})> privacyRgba(
  String style,
  String joke,
  int w,
  int h, {
  required bool locked,
  required bool micOn,
}) async {
  final image = await paintPrivacy(style, joke, w, h, locked: locked, micOn: micOn);
  try {
    final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    return (rgba: data!.buffer.asUint8List(), width: image.width, height: image.height);
  } finally {
    image.dispose();
  }
}

class _Look {
  const _Look(this.top, this.bottom, this.title, this.words, this.soft, this.chip);
  final Color top, bottom, title, words, soft, chip;
}

const _looks = {
  'padlock': _Look(
    Color(0xff22365c),
    Color(0xff0f1a30),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffb9c6e0),
    Color(0xff2fae6b),
  ),
  'dnd': _Look(
    Color(0xff6b4528),
    Color(0xff3e2614),
    Color(0xffffffff),
    Color(0xffffffff),
    Color(0xffe8d3bd),
    Color(0xff2fae6b),
  ),
  'curtain': _Look(
    Color(0xff8e1b2c),
    Color(0xff4a0c17),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xfff2c4cb),
    Color(0xff2fae6b),
  ),
  'secret': _Look(
    Color(0xff1d2620),
    Color(0xff0e1410),
    Color(0xffffffff),
    Color(0xffffffff),
    Color(0xffc7d6cc),
    Color(0xff2fae6b),
  ),
};

/// Draws the card: the picture on one side (on top when tall), the words on the other.
void drawPrivacy(Canvas c, String style, String joke, double w, double h, {required bool locked, required bool micOn}) {
  style = privacyStyles.contains(style) ? style : 'padlock';
  final look = _looks[style]!;
  c.save();
  c.clipRect(Rect.fromLTWH(0, 0, w, h));
  c.drawRect(
    Rect.fromLTWH(0, 0, w, h),
    Paint()..shader = ui.Gradient.linear(Offset(0, 0), Offset(0, h), [look.top, look.bottom]),
  );
  final tall = h > w * 1.1;
  final art = tall ? Rect.fromLTWH(0, h * 0.06, w, h * 0.42) : Rect.fromLTWH(w * 0.03, 0, w * 0.40, h);
  final text = tall ? Rect.fromLTWH(w * 0.07, h * 0.48, w * 0.86, h * 0.48) : Rect.fromLTWH(w * 0.44, 0, w * 0.52, h);
  if (style == 'curtain') _curtainBack(c, w, h);
  switch (style) {
    case 'dnd':
      _doorSign(c, art);
    case 'curtain':
      _curtainSign(c, art);
    case 'secret':
      _folder(c, art);
    default:
      _padlock(c, art);
  }
  final (title, status, mic) = privacyWords(locked: locked, micOn: micOn);
  _words(c, text, look, title, status, mic, joke.trim(), tall);
  c.restore();
}

Paint _p(Color colour) => Paint()
  ..color = colour
  ..isAntiAlias = true;

Paint _stroke(Color colour, double width) => Paint()
  ..color = colour
  ..style = PaintingStyle.stroke
  ..strokeWidth = width
  ..strokeCap = StrokeCap.round
  ..isAntiAlias = true;

/// The art's square: the biggest square in [r] with some air around it.
Rect _square(Rect r, [double share = 0.78]) {
  final s = math.min(r.width, r.height) * share;
  return Rect.fromCenter(center: r.center, width: s, height: s);
}

void _padlock(Canvas c, Rect r) {
  final s = _square(r);
  final u = s.width;
  final body = Rect.fromLTWH(s.left + u * 0.12, s.top + u * 0.40, u * 0.76, u * 0.56);
  // the shackle
  c.drawArc(
    Rect.fromLTWH(s.left + u * 0.25, s.top + u * 0.08, u * 0.50, u * 0.58),
    math.pi,
    math.pi,
    false,
    _stroke(const Color(0xffc9d2de), u * 0.09),
  );
  c.drawLine(
    Offset(s.left + u * 0.25, s.top + u * 0.37),
    Offset(s.left + u * 0.25, s.top + u * 0.45),
    _stroke(const Color(0xffc9d2de), u * 0.09),
  );
  c.drawLine(
    Offset(s.left + u * 0.75, s.top + u * 0.37),
    Offset(s.left + u * 0.75, s.top + u * 0.45),
    _stroke(const Color(0xffc9d2de), u * 0.09),
  );
  c.drawRRect(
    RRect.fromRectAndRadius(body.shift(Offset(0, u * 0.02)), Radius.circular(u * 0.1)),
    _p(const Color(0x55000000)),
  );
  c.drawRRect(RRect.fromRectAndRadius(body, Radius.circular(u * 0.1)), _p(const Color(0xffffc233)));
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(body.left, body.top, body.width, body.height * 0.18),
      Radius.circular(u * 0.1),
    ),
    _p(const Color(0xffffd76b)),
  );
  // sunglasses
  final gy = body.top + body.height * 0.34;
  final lw = body.width * 0.36, lh = body.height * 0.26;
  final dark = _p(const Color(0xff111318));
  for (final x in [body.left + body.width * 0.08, body.left + body.width * 0.56]) {
    c.drawRRect(
      RRect.fromRectAndCorners(
        Rect.fromLTWH(x, gy, lw, lh),
        bottomLeft: Radius.circular(lh * 0.7),
        bottomRight: Radius.circular(lh * 0.7),
        topLeft: Radius.circular(lh * 0.15),
        topRight: Radius.circular(lh * 0.15),
      ),
      dark,
    );
    c.drawLine(
      Offset(x + lw * 0.2, gy + lh * 0.25),
      Offset(x + lw * 0.45, gy + lh * 0.25),
      _stroke(const Color(0x66ffffff), lh * 0.12),
    );
  }
  c.drawLine(
    Offset(body.left + body.width * 0.44, gy + lh * 0.2),
    Offset(body.left + body.width * 0.56, gy + lh * 0.2),
    _stroke(const Color(0xff111318), lh * 0.18),
  );
  // a small confident smile
  final smile = Path()
    ..moveTo(body.left + body.width * 0.38, body.top + body.height * 0.75)
    ..quadraticBezierTo(
      body.left + body.width * 0.55,
      body.top + body.height * 0.86,
      body.left + body.width * 0.66,
      body.top + body.height * 0.70,
    );
  c.drawPath(smile, _stroke(const Color(0xff7a4d00), u * 0.03));
}

void _doorSign(Canvas c, Rect r) {
  final s = _square(r, 0.86);
  final u = s.width;
  // the door behind
  final door = Rect.fromLTWH(s.left + u * 0.14, s.top, u * 0.72, u);
  c.drawRRect(RRect.fromRectAndRadius(door, Radius.circular(u * 0.03)), _p(const Color(0xff8a5a34)));
  for (final y in [0.08, 0.55]) {
    c.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(door.left + u * 0.08, door.top + u * y, door.width - u * 0.16, u * 0.36),
        Radius.circular(u * 0.02),
      ),
      _stroke(const Color(0xff6b4528), u * 0.02),
    );
  }
  c.drawCircle(Offset(door.right - u * 0.1, door.top + u * 0.52), u * 0.035, _p(const Color(0xffffd35a)));
  // the hanger on the knob
  final sign = Rect.fromLTWH(s.left + u * 0.30, s.top + u * 0.30, u * 0.46, u * 0.62);
  c.save();
  c.translate(sign.center.dx, sign.top);
  c.rotate(-6 * math.pi / 180);
  c.translate(-sign.center.dx, -sign.top);
  c.drawRRect(
    RRect.fromRectAndRadius(sign.shift(Offset(u * 0.015, u * 0.02)), Radius.circular(u * 0.05)),
    _p(const Color(0x55000000)),
  );
  c.drawRRect(RRect.fromRectAndRadius(sign, Radius.circular(u * 0.05)), _p(const Color(0xffd6424a)));
  c.drawCircle(Offset(sign.center.dx, sign.top + u * 0.09), u * 0.055, _p(const Color(0xff8a5a34)));
  final words = ['DO NOT', 'DISTURB'];
  final size = _fit(words, FontWeight.w900, u * 0.11, sign.width * 0.86);
  var y = sign.top + u * 0.22;
  for (final t in words) {
    final tp = _text(t, FontWeight.w900, size, const Color(0xffffffff));
    tp.paint(c, Offset(sign.center.dx - tp.width / 2, y));
    y += tp.height * 0.95;
  }
  final z = _text('zzz', FontWeight.w800, size * 0.8, const Color(0xffffe1e3));
  z.paint(c, Offset(sign.center.dx - z.width / 2, y + size * 0.1));
  c.restore();
}

void _curtainBack(Canvas c, double w, double h) {
  // folds across the whole card, darker at the edges
  final folds = math.max(8, (w / 60).round());
  final fw = w / folds;
  for (var i = 0; i < folds; i++) {
    c.drawRect(
      Rect.fromLTWH(i * fw, 0, fw + 1, h),
      Paint()
        ..shader = ui.Gradient.linear(
          Offset(i * fw, 0),
          Offset((i + 1) * fw, 0),
          [const Color(0x33000000), const Color(0x00000000), const Color(0x40000000)],
          [0, 0.45, 1],
        ),
    );
  }
  // the gold rail at the top
  c.drawRect(Rect.fromLTWH(0, 0, w, math.max(6, h * 0.035)), _p(const Color(0xffd9a02e)));
}

void _curtainSign(Canvas c, Rect r) {
  final s = _square(r, 0.8);
  final u = s.width;
  final board = Rect.fromLTWH(s.left + u * 0.05, s.top + u * 0.28, u * 0.9, u * 0.5);
  // the cords
  c.drawLine(
    Offset(board.left + u * 0.15, s.top),
    Offset(board.left + u * 0.15, board.top),
    _stroke(const Color(0xffd9a02e), u * 0.02),
  );
  c.drawLine(
    Offset(board.right - u * 0.15, s.top),
    Offset(board.right - u * 0.15, board.top),
    _stroke(const Color(0xffd9a02e), u * 0.02),
  );
  c.drawRRect(
    RRect.fromRectAndRadius(board.shift(Offset(0, u * 0.02)), Radius.circular(u * 0.06)),
    _p(const Color(0x66000000)),
  );
  c.drawRRect(RRect.fromRectAndRadius(board, Radius.circular(u * 0.06)), _p(const Color(0xfff4ead2)));
  c.drawRRect(
    RRect.fromRectAndRadius(board.deflate(u * 0.025), Radius.circular(u * 0.05)),
    _stroke(const Color(0xffd9a02e), u * 0.015),
  );
  final words = ['INTERMISSION'];
  final size = _fit(words, FontWeight.w900, u * 0.13, board.width * 0.84);
  final tp = _text(words[0], FontWeight.w900, size, const Color(0xff8e1b2c));
  tp.paint(c, Offset(board.center.dx - tp.width / 2, board.center.dy - tp.height * 0.75));
  final sub = _text('The show goes on soon', FontWeight.w700, size * 0.55, const Color(0xff6b4528));
  sub.paint(c, Offset(board.center.dx - sub.width / 2, board.center.dy + tp.height * 0.2));
}

void _folder(Canvas c, Rect r) {
  final s = _square(r, 0.84);
  final u = s.width;
  final back = Rect.fromLTWH(s.left, s.top + u * 0.16, u, u * 0.72);
  final tab = Rect.fromLTWH(s.left + u * 0.06, s.top + u * 0.08, u * 0.34, u * 0.14);
  c.save();
  c.translate(s.center.dx, s.center.dy);
  c.rotate(-4 * math.pi / 180);
  c.translate(-s.center.dx, -s.center.dy);
  c.drawRRect(
    RRect.fromRectAndRadius(back.shift(Offset(u * 0.02, u * 0.03)), Radius.circular(u * 0.04)),
    _p(const Color(0x66000000)),
  );
  c.drawRRect(RRect.fromRectAndRadius(tab, Radius.circular(u * 0.03)), _p(const Color(0xffc9a45c)));
  c.drawRRect(RRect.fromRectAndRadius(back, Radius.circular(u * 0.04)), _p(const Color(0xffe2bd73)));
  // a paper peeking out
  c.drawRect(Rect.fromLTWH(back.left + u * 0.1, back.top - u * 0.05, u * 0.74, u * 0.2), _p(const Color(0xfff7f4ec)));
  final front = Rect.fromLTWH(back.left, back.top + u * 0.08, back.width, back.height - u * 0.08);
  c.drawRRect(RRect.fromRectAndRadius(front, Radius.circular(u * 0.04)), _p(const Color(0xffeccb85)));
  // the red stamp
  c.save();
  c.translate(front.center.dx, front.center.dy);
  c.rotate(-10 * math.pi / 180);
  final words = ['TOP SECRET'];
  final size = _fit(words, FontWeight.w900, u * 0.13, front.width * 0.74);
  final tp = _text(words[0], FontWeight.w900, size, const Color(0xffc8303a));
  final box = Rect.fromCenter(center: Offset.zero, width: tp.width + size * 0.8, height: tp.height + size * 0.35);
  c.drawRRect(RRect.fromRectAndRadius(box, Radius.circular(size * 0.2)), _stroke(const Color(0xffc8303a), size * 0.12));
  tp.paint(c, Offset(-tp.width / 2, -tp.height / 2));
  c.restore();
  c.restore();
}

void _words(Canvas c, Rect r, _Look look, String title, String status, String mic, String joke, bool tall) {
  final base = tall ? r.width * 0.15 : r.height * 0.12;
  final room = r.width;
  final titleLines = tall
      ? title.split(' ').fold<List<String>>([], (l, w) {
          if (l.isEmpty || l.last.length + w.length > 8) return [...l, w];
          return [...l.sublist(0, l.length - 1), '${l.last} $w'];
        })
      : [title];
  final f1 = _fit(titleLines, FontWeight.w900, base, room);
  final f2 = _fit([status], FontWeight.w800, base * 0.5, room);
  final f3 = _fit([mic], FontWeight.w800, f2, room * 0.9);
  final jokeLines = _split(joke, FontWeight.w600, f2 * 0.82, room);
  final f4 = jokeLines.isEmpty ? 0.0 : _fit(jokeLines, FontWeight.w600, f2 * 0.82, room);
  final h1 = _text('Hg', FontWeight.w900, f1, look.title).height;
  final h2 = _text('Hg', FontWeight.w800, f2, look.words).height;
  final h3 = _text('Hg', FontWeight.w800, f3, look.words).height * 1.5;
  final h4 = f4 == 0 ? 0.0 : _text('Hg', FontWeight.w600, f4, look.soft).height;
  final gap = h2 * 0.5;
  final total = titleLines.length * h1 * 0.95 + gap + h2 + gap * 0.6 + h3 + (h4 == 0 ? 0 : gap + h4 * jokeLines.length);
  var y = r.top + math.max(0, (r.height - total) / 2);
  void line(String t, FontWeight weight, double size, Color colour) {
    final tp = _text(t, weight, size, colour);
    tp.paint(c, Offset(r.center.dx - tp.width / 2, y));
  }

  for (final t in titleLines) {
    line(t, FontWeight.w900, f1, look.title);
    y += h1 * 0.95;
  }
  y += gap;
  line(status, FontWeight.w800, f2, look.words);
  y += h2 + gap * 0.6;
  // the mic state on its own chip, so it reads at a glance
  final micText = _text(mic, FontWeight.w800, f3, const Color(0xffffffff));
  final chip = Rect.fromCenter(center: Offset(r.center.dx, y + h3 / 2), width: micText.width + f3 * 1.4, height: h3);
  c.drawRRect(
    RRect.fromRectAndRadius(chip, Radius.circular(h3 / 2)),
    _p(mic == 'Mic Is Off' ? const Color(0xcc0b0f14) : look.chip),
  );
  micText.paint(c, Offset(chip.center.dx - micText.width / 2, chip.center.dy - micText.height / 2));
  y += h3;
  if (h4 > 0) {
    y += gap;
    for (final t in jokeLines) {
      line(t, FontWeight.w600, f4, look.soft);
      y += h4;
    }
  }
}

TextPainter _text(String text, FontWeight weight, double size, Color colour) => TextPainter(
  text: TextSpan(
    text: text,
    style: TextStyle(fontFamily: 'Nunito', fontWeight: weight, fontSize: size, color: colour, height: 1.1),
  ),
  textDirection: TextDirection.ltr,
  maxLines: 1,
)..layout();

double _fit(List<String> texts, FontWeight weight, double px, double room) {
  var top = math.max(8, px.floor());
  bool fits(int size) => texts.every((t) => _text(t, weight, size.toDouble(), const Color(0x00000000)).width <= room);
  if (fits(top)) return top.toDouble();
  var low = 8;
  while (top - low > 1) {
    final mid = (low + top) ~/ 2;
    fits(mid) ? low = mid : top = mid;
  }
  return low.toDouble();
}

/// The joke on one line, or two when one would shrink below 3/4 of its size.
List<String> _split(String line, FontWeight weight, double px, double room) {
  if (line.isEmpty) return [];
  if (_fit([line], weight, px, room) >= px * 0.75) return [line];
  final words = line.split(RegExp(r'\s+'));
  if (words.length < 2) return [line];
  var best = 1, bestGap = 1 << 30;
  for (var k = 1; k < words.length; k++) {
    final gap = (words.take(k).join(' ').length - words.skip(k).join(' ').length).abs();
    if (gap < bestGap) {
      best = k;
      bestGap = gap;
    }
  }
  return [words.take(best).join(' '), words.skip(best).join(' ')];
}
