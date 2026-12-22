import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

import '../i18n.dart';
import 'my_pictures.dart';

/// What viewers see during Privacy Lock, and while the streamer is in another app (user 2026-12-15: "make it clear
/// its not a broken stream but currently locked for privacy reason while still being funny"). Every card has a big
/// plain title, a status line that is always there ("Stream Is Fine · Back Soon" and the true mic state), and one
/// small joke. Nothing on it looks like a fault (no static, no loading bar, no "technical difficulties") and nothing
/// hints at what the streamer is doing. Drawn ahead as one still picture, like the Stand By card.

const privacyStyles = [
  'padlock',
  'dnd',
  'curtain',
  'secret',
  'vault',
  'undercover',
  'sloth',
  'censored',
  'backstage',
  'witness',
];
Map<String, String> get privacyNames => {
  'padlock': t('Cool Padlock'),
  'dnd': t('Do Not Disturb'),
  'curtain': t('Curtain Closed'),
  'secret': t('Top Secret'),
  'vault': t('The Vault'),
  'undercover': t('Undercover Plant'),
  'sloth': t('Sloth Security'),
  'censored': t('Censored'),
  'backstage': t('Backstage'),
  'witness': t('Witness Protection'),
};

List<String> get privacyJokes => [
  t("Nothing's broken. We're just being mysterious."),
  t('This part is above your clearance level.'),
  t('The camera signed an NDA.'),
  t('Some things are between us and the houseplants.'),
  t("Stream's fine. Secrets are happening."),
  t('Our lawyer is a fern, and it said no peeking.'),
  t("Protecting someone's privacy. Possibly a sandwich's."),
  t('The camera is in a top secret meeting.'),
  t('Classified. Snacks may be involved.'),
  // user 2026-12-15: "add a few more for more variations and humor"
  t('Security is on it. Security is a sloth.'),
  t('You saw nothing. Good job.'),
  t('This scene was cut for being too classified.'),
  t("Even we don't know what's behind this card."),
  t('Please enjoy this very professional rectangle.'),
  t('Privacy mode: because the internet never forgets.'),
  t('The plant in the trench coat will take your questions.'),
  t('Authorized plants only beyond this point.'),
  t('We blurred it, then hid the blur.'),
  t('Nothing to see here, and we worked hard on that.'),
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

/// Dead zones (user 2026-12-18): the card viewers see while the phone's upload is stuck on mobile data. The same
/// calm look, saying plainly that the signal dropped and the stream is coming back by itself.
/// Its own art (signal bars with one left), not the privacy pictures: nothing on it hints at a privacy break.
const deadZoneStyles = ['signal', 'signalNight'];
Map<String, String> get deadZoneNames => {'signal': t('Day'), 'signalNight': t('Night')};

/// User 2026-12-22 ("add the option to change privacy, and the other cards with your own"): the streamer's own
/// picture for the Privacy and Lost Signal cards too. The plain words stay on it (a strip at the bottom), so viewers
/// still know the stream is fine and coming back.
String ownCardLine({required bool locked, required bool micOn, bool deadZone = false}) {
  final (title, status, mic) = privacyWords(locked: locked, micOn: micOn, deadZone: deadZone);
  final head = title.isEmpty ? '' : title[0] + title.substring(1).toLowerCase();
  return '$head · $status · $mic';
}

Future<({Uint8List rgba, int width, int height})> ownCardRgba(
  String path,
  int w,
  int h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) => myPictureRgba(path, ownCardLine(locked: locked, micOn: micOn, deadZone: deadZone), w, h);

List<String> get deadZoneJokes => [
  t('The signal took a scenic detour.'),
  t('Somewhere between two cell towers.'),
  t('Driving through a no-bars zone. Hang tight.'),
  t('Even the sloth is faster than this signal.'),
  t('Reception went exploring. It will be back.'),
  t('Back as soon as the bars are.'),
  t('The internet is catching its breath.'),
  t('Tunnel, hill, or a very thick tree. Nearly through.'),
];

/// A dead zone joke that isn't [last].
String nextDeadZoneJoke({String last = ''}) {
  final choices = deadZoneJokes.where((j) => j != last).toList();
  return choices[_random.nextInt(choices.length)];
}

/// The two plain lines every card says. [locked]: Privacy Lock (the mic is always silent then); else the streamer
/// left the app, and [micOn] says whether viewers still hear them. [deadZone]: the Lost Signal card instead.
(String title, String status, String mic) privacyWords({
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) => deadZone
    ? (t('LOST SIGNAL'), t('On The Move · Back Soon'), t('Stream Still On'))
    : (
        locked ? t('PRIVACY LOCK ON') : t('PRIVACY BREAK'),
        t('Stream Is Fine · Back Soon'),
        locked || !micOn ? t('Mic Is Off') : t('You Can Still Hear Us'),
      );

Future<ui.Image> paintPrivacy(
  String style,
  String joke,
  int w,
  int h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) {
  w = math.max(16, w);
  h = math.max(16, h);
  final recorder = ui.PictureRecorder();
  final c = Canvas(recorder, Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()));
  drawPrivacy(c, style, joke, w.toDouble(), h.toDouble(), locked: locked, micOn: micOn, deadZone: deadZone);
  return recorder.endRecording().toImage(w, h);
}

Future<({Uint8List rgba, int width, int height})> privacyRgba(
  String style,
  String joke,
  int w,
  int h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) async {
  final image = await paintPrivacy(style, joke, w, h, locked: locked, micOn: micOn, deadZone: deadZone);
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
  'vault': _Look(
    Color(0xff3a4048),
    Color(0xff1c2026),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffc9d0d8),
    Color(0xff2fae6b),
  ),
  'undercover': _Look(
    Color(0xff2b3a2f),
    Color(0xff141c17),
    Color(0xffffffff),
    Color(0xffffffff),
    Color(0xffc7d6cc),
    Color(0xff2fae6b),
  ),
  'sloth': _Look(
    Color(0xff2f5d46),
    Color(0xff173224),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffcfe3d6),
    Color(0xff2fae6b),
  ),
  'censored': _Look(
    Color(0xff3b2a5c),
    Color(0xff1c1230),
    Color(0xffffffff),
    Color(0xffffffff),
    Color(0xffd6c8ee),
    Color(0xff2fae6b),
  ),
  'backstage': _Look(
    Color(0xff20232b),
    Color(0xff0c0d12),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffcfd3dc),
    Color(0xff2fae6b),
  ),
  'signal': _Look(
    Color(0xff2f5d46),
    Color(0xff173224),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffcfe3d6),
    Color(0xff2fae6b),
  ),
  'signalNight': _Look(
    Color(0xff1d2620),
    Color(0xff0a0e0c),
    Color(0xffffd35a),
    Color(0xffffffff),
    Color(0xffc7d6cc),
    Color(0xff2fae6b),
  ),
  'witness': _Look(
    Color(0xff27415a),
    Color(0xff121f2c),
    Color(0xffffffff),
    Color(0xffffffff),
    Color(0xffc3d3e3),
    Color(0xff2fae6b),
  ),
};

/// Draws the card: the picture on one side (on top when tall), the words on the other.
void drawPrivacy(
  Canvas c,
  String style,
  String joke,
  double w,
  double h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) {
  style = privacyStyles.contains(style) || deadZoneStyles.contains(style) ? style : 'padlock';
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
    case 'vault':
      _vault(c, art);
    case 'undercover':
      _undercover(c, art);
    case 'sloth':
      _sloth(c, art);
    case 'censored':
      _censored(c, art);
    case 'backstage':
      _backstage(c, art);
    case 'witness':
      _witness(c, art);
    case 'signal' || 'signalNight':
      _signal(c, art);
    default:
      _padlock(c, art);
  }
  final (title, status, mic) = privacyWords(locked: locked, micOn: micOn, deadZone: deadZone);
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
  final words = [t('DO NOT'), t('DISTURB')];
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
  final words = [t('INTERMISSION')];
  final size = _fit(words, FontWeight.w900, u * 0.13, board.width * 0.84);
  final tp = _text(words[0], FontWeight.w900, size, const Color(0xff8e1b2c));
  tp.paint(c, Offset(board.center.dx - tp.width / 2, board.center.dy - tp.height * 0.75));
  final sub = _text(t('The show goes on soon'), FontWeight.w700, size * 0.55, const Color(0xff6b4528));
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
  final words = [t('TOP SECRET')];
  final size = _fit(words, FontWeight.w900, u * 0.13, front.width * 0.74);
  final tp = _text(words[0], FontWeight.w900, size, const Color(0xffc8303a));
  final box = Rect.fromCenter(center: Offset.zero, width: tp.width + size * 0.8, height: tp.height + size * 0.35);
  c.drawRRect(RRect.fromRectAndRadius(box, Radius.circular(size * 0.2)), _stroke(const Color(0xffc8303a), size * 0.12));
  tp.paint(c, Offset(-tp.width / 2, -tp.height / 2));
  c.restore();
  c.restore();
}

/// A little potted sprig (the guard in the vault, the plant behind the rope).
void _sprig(Canvas c, Offset base, double u) {
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromCenter(center: base.translate(0, -u * 0.06), width: u * 0.16, height: u * 0.12),
      Radius.circular(u * 0.02),
    ),
    _p(const Color(0xffc8703a)),
  );
  c.drawLine(base.translate(0, -u * 0.12), base.translate(0, -u * 0.3), _stroke(const Color(0xff2fae6b), u * 0.025));
  for (final (dx, dy, a) in [(-1.0, 0.22, -0.6), (1.0, 0.27, 0.6)]) {
    c.save();
    c.translate(base.dx + dx * u * 0.05, base.dy - u * dy);
    c.rotate(a);
    c.drawOval(Rect.fromCenter(center: Offset.zero, width: u * 0.14, height: u * 0.07), _p(const Color(0xff5fdd97)));
    c.restore();
  }
}

/// A round bank vault door with its wheel, and a tiny sprig standing guard.
void _vault(Canvas c, Rect r) {
  final s = _square(r, 0.84);
  final u = s.width;
  final centre = s.center.translate(-u * 0.06, -u * 0.02);
  c.drawCircle(centre.translate(u * 0.015, u * 0.025), u * 0.42, _p(const Color(0x66000000)));
  c.drawCircle(centre, u * 0.42, _p(const Color(0xff8c96a3)));
  c.drawCircle(centre, u * 0.36, _p(const Color(0xffb7c0cb)));
  for (var i = 0; i < 12; i++) {
    final a = i * math.pi / 6;
    c.drawCircle(centre + Offset(math.cos(a), math.sin(a)) * u * 0.39, u * 0.018, _p(const Color(0xff5d6672)));
  }
  final wheel = _stroke(const Color(0xff4a525c), u * 0.035);
  c.drawCircle(centre, u * 0.13, wheel);
  for (var i = 0; i < 3; i++) {
    final a = i * math.pi / 3 + 0.3;
    final d = Offset(math.cos(a), math.sin(a)) * u * 0.2;
    c.drawLine(centre - d, centre + d, wheel);
  }
  c.drawCircle(centre, u * 0.04, _p(const Color(0xffffd35a)));
  _sprig(c, Offset(s.right - u * 0.02, s.bottom), u);
  // the guard's tiny cap
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(s.right - u * 0.08, s.bottom - u * 0.37, u * 0.12, u * 0.04),
      Radius.circular(u * 0.01),
    ),
    _p(const Color(0xff1f2a44)),
  );
}

/// A potted plant in a trench coat, a hat and a fake moustache.
void _undercover(Canvas c, Rect r) {
  final s = _square(r, 0.86);
  final u = s.width;
  final cx = s.center.dx;
  // the pot under the coat
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx - u * 0.16, s.bottom - u * 0.16, u * 0.32, u * 0.16),
      Radius.circular(u * 0.03),
    ),
    _p(const Color(0xffc8703a)),
  );
  // the coat
  final coat = Path()
    ..moveTo(cx - u * 0.2, s.top + u * 0.38)
    ..lineTo(cx + u * 0.2, s.top + u * 0.38)
    ..lineTo(cx + u * 0.27, s.bottom - u * 0.16)
    ..lineTo(cx - u * 0.27, s.bottom - u * 0.16)
    ..close();
  c.drawPath(coat, _p(const Color(0xffb08a55)));
  c.drawLine(
    Offset(cx, s.top + u * 0.42),
    Offset(cx, s.bottom - u * 0.18),
    _stroke(const Color(0xff7d5f35), u * 0.015),
  );
  for (final y in [0.5, 0.6, 0.7]) {
    c.drawCircle(Offset(cx + u * 0.04, s.top + u * y), u * 0.015, _p(const Color(0xff4a3820)));
  }
  c.drawLine(
    Offset(cx - u * 0.24, s.top + u * 0.62),
    Offset(cx + u * 0.24, s.top + u * 0.62),
    _stroke(const Color(0xff7d5f35), u * 0.03),
  );
  // leafy head
  c.drawCircle(Offset(cx, s.top + u * 0.3), u * 0.13, _p(const Color(0xff2fae6b)));
  c.drawCircle(Offset(cx - u * 0.1, s.top + u * 0.34), u * 0.07, _p(const Color(0xff5fdd97)));
  c.drawCircle(Offset(cx + u * 0.1, s.top + u * 0.34), u * 0.07, _p(const Color(0xff5fdd97)));
  // the hat
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx - u * 0.22, s.top + u * 0.17, u * 0.44, u * 0.04),
      Radius.circular(u * 0.02),
    ),
    _p(const Color(0xff3a2e22)),
  );
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx - u * 0.12, s.top + u * 0.05, u * 0.24, u * 0.14),
      Radius.circular(u * 0.03),
    ),
    _p(const Color(0xff4a3b2b)),
  );
  // sunglasses and the moustache
  for (final dx in [-0.06, 0.06]) {
    c.drawOval(
      Rect.fromCenter(center: Offset(cx + u * dx, s.top + u * 0.28), width: u * 0.09, height: u * 0.05),
      _p(const Color(0xff111318)),
    );
  }
  final m = Path()
    ..moveTo(cx, s.top + u * 0.33)
    ..quadraticBezierTo(cx - u * 0.07, s.top + u * 0.31, cx - u * 0.1, s.top + u * 0.36)
    ..quadraticBezierTo(cx - u * 0.04, s.top + u * 0.36, cx, s.top + u * 0.345)
    ..quadraticBezierTo(cx + u * 0.04, s.top + u * 0.36, cx + u * 0.1, s.top + u * 0.36)
    ..quadraticBezierTo(cx + u * 0.07, s.top + u * 0.31, cx, s.top + u * 0.33);
  c.drawPath(m, _p(const Color(0xff2b2118)));
}

/// A sloth in a guard cap, slowly holding up a stop sign.
void _sloth(Canvas c, Rect r) {
  final s = _square(r, 0.88);
  final u = s.width;
  final head = Offset(s.left + u * 0.36, s.top + u * 0.52);
  // body
  c.drawOval(
    Rect.fromCenter(center: head.translate(0, u * 0.3), width: u * 0.5, height: u * 0.42),
    _p(const Color(0xff8a6a4f)),
  );
  // the slow arm up to the sign
  c.drawLine(
    head.translate(u * 0.18, u * 0.22),
    Offset(s.left + u * 0.74, s.top + u * 0.4),
    _stroke(const Color(0xff8a6a4f), u * 0.09),
  );
  // stop sign
  final sc = Offset(s.left + u * 0.78, s.top + u * 0.22);
  c.drawLine(sc, sc.translate(0, u * 0.26), _stroke(const Color(0xff9aa3ad), u * 0.025));
  final oct = Path();
  for (var i = 0; i < 8; i++) {
    final a = math.pi / 8 + i * math.pi / 4;
    final p = sc + Offset(math.cos(a), math.sin(a)) * u * 0.16;
    i == 0 ? oct.moveTo(p.dx, p.dy) : oct.lineTo(p.dx, p.dy);
  }
  oct.close();
  c.drawPath(oct, _p(const Color(0xffd6424a)));
  c.drawPath(oct, _stroke(const Color(0xffffffff), u * 0.012));
  final word = _text('STOP', FontWeight.w900, u * 0.085, const Color(0xffffffff));
  word.paint(c, sc - Offset(word.width / 2, word.height / 2));
  // head and face mask
  c.drawCircle(head, u * 0.17, _p(const Color(0xffa98463)));
  c.drawOval(
    Rect.fromCenter(center: head.translate(0, u * 0.02), width: u * 0.26, height: u * 0.2),
    _p(const Color(0xffe8d6bd)),
  );
  for (final dx in [-0.065, 0.065]) {
    c.save();
    c.translate(head.dx + u * dx, head.dy);
    c.rotate(dx < 0 ? 0.35 : -0.35);
    c.drawOval(Rect.fromCenter(center: Offset.zero, width: u * 0.1, height: u * 0.06), _p(const Color(0xff4a3524)));
    c.restore();
    // sleepy eyes
    c.drawLine(
      head.translate(u * dx - u * 0.02, 0),
      head.translate(u * dx + u * 0.02, 0),
      _stroke(const Color(0xff111318), u * 0.012),
    );
  }
  c.drawCircle(head.translate(0, u * 0.05), u * 0.02, _p(const Color(0xff2b1d12)));
  // guard cap
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(head.dx - u * 0.15, head.dy - u * 0.2, u * 0.3, u * 0.08),
      Radius.circular(u * 0.03),
    ),
    _p(const Color(0xff1f2a44)),
  );
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(head.dx - u * 0.02, head.dy - u * 0.13, u * 0.22, u * 0.035),
      Radius.circular(u * 0.02),
    ),
    _p(const Color(0xff16203a)),
  );
  c.drawCircle(head.translate(0, -u * 0.165), u * 0.02, _p(const Color(0xffffd35a)));
  // zzz of a very relaxed guard
  final z = _text('z z', FontWeight.w800, u * 0.07, const Color(0xffcfe3d6));
  z.paint(c, head.translate(-u * 0.32, -u * 0.28));
}

/// A big pixel-blur block, tied up with a bow like a present.
void _censored(Canvas c, Rect r) {
  final s = _square(r, 0.8);
  final u = s.width;
  const tiles = 6;
  final t = u / tiles;
  final shades = math.Random(11);
  const colours = [0xff8e7bb8, 0xffb39ad6, 0xff6c5a94, 0xffcbb8e8, 0xff9f86c9, 0xff7a68a6];
  for (var y = 0; y < tiles; y++) {
    for (var x = 0; x < tiles; x++) {
      c.drawRect(
        Rect.fromLTWH(s.left + x * t, s.top + y * t, t + 0.5, t + 0.5),
        _p(Color(colours[shades.nextInt(colours.length)])),
      );
    }
  }
  final ribbon = _p(const Color(0xffd6424a));
  c.drawRect(Rect.fromLTWH(s.center.dx - u * 0.05, s.top, u * 0.1, u), ribbon);
  c.drawRect(Rect.fromLTWH(s.left, s.center.dy - u * 0.05, u, u * 0.1), ribbon);
  for (final dx in [-1.0, 1.0]) {
    final loop = Path()
      ..moveTo(s.center.dx, s.top + u * 0.02)
      ..quadraticBezierTo(s.center.dx + dx * u * 0.3, s.top - u * 0.18, s.center.dx + dx * u * 0.08, s.top + u * 0.04);
    c.drawPath(loop, _stroke(const Color(0xffd6424a), u * 0.06));
  }
  c.drawCircle(Offset(s.center.dx, s.top + u * 0.02), u * 0.05, _p(const Color(0xffb02e36)));
}

/// A velvet rope between two brass posts, and a sign: Authorized Plants Only.
void _backstage(Canvas c, Rect r) {
  final s = _square(r, 0.88);
  final u = s.width;
  final brass = _p(const Color(0xffd9a02e));
  final floor = s.top + u * 0.92;
  for (final x in [s.left + u * 0.12, s.right - u * 0.12]) {
    c.drawRect(Rect.fromLTWH(x - u * 0.025, s.top + u * 0.5, u * 0.05, floor - s.top - u * 0.5), brass);
    c.drawCircle(Offset(x, s.top + u * 0.49), u * 0.045, brass);
    c.drawOval(Rect.fromCenter(center: Offset(x, floor), width: u * 0.18, height: u * 0.05), brass);
  }
  final rope = Path()
    ..moveTo(s.left + u * 0.15, s.top + u * 0.53)
    ..quadraticBezierTo(s.center.dx, s.top + u * 0.75, s.right - u * 0.15, s.top + u * 0.53);
  c.drawPath(rope, _stroke(const Color(0xffa3142b), u * 0.05));
  // the sign above
  final sign = Rect.fromLTWH(s.left + u * 0.1, s.top + u * 0.06, u * 0.8, u * 0.3);
  c.drawRRect(RRect.fromRectAndRadius(sign, Radius.circular(u * 0.04)), _p(const Color(0xfff4ead2)));
  c.drawRRect(
    RRect.fromRectAndRadius(sign.deflate(u * 0.02), Radius.circular(u * 0.03)),
    _stroke(const Color(0xffd9a02e), u * 0.012),
  );
  final words = [t('AUTHORIZED'), t('PLANTS ONLY')];
  final size = _fit(words, FontWeight.w900, u * 0.1, sign.width * 0.84);
  var y = sign.top + (sign.height - size * 2.3) / 2;
  for (final w in words) {
    final tp = _text(w, FontWeight.w900, size, const Color(0xff20232b));
    tp.paint(c, Offset(sign.center.dx - tp.width / 2, y));
    y += tp.height;
  }
  _sprig(c, Offset(s.center.dx + u * 0.02, floor), u * 0.9);
}

/// A cactus in silhouette behind frosted glass, like a TV witness.
/// Dead zone art: four signal bars with only the first one lit, and a small sprig waiting beside them.
void _signal(Canvas c, Rect r) {
  final box = _square(r, 0.86);
  final u = box.width;
  final bw = u * 0.15, gap = u * 0.08;
  final left = box.left + (u - (4 * bw + 3 * gap)) / 2;
  final base = box.top + u * 0.82;
  for (var i = 0; i < 4; i++) {
    final h = u * (0.22 + i * 0.17);
    final bar = Rect.fromLTWH(left + i * (bw + gap), base - h, bw, h);
    c.drawRRect(
      RRect.fromRectAndRadius(bar, Radius.circular(bw * 0.25)),
      i == 0 ? _p(const Color(0xffffd35a)) : _p(const Color(0x33ffffff)),
    );
    if (i > 0) {
      c.drawRRect(
        RRect.fromRectAndRadius(bar.deflate(u * 0.006), Radius.circular(bw * 0.22)),
        _stroke(const Color(0x66ffffff), u * 0.012),
      );
    }
  }
  _sprig(c, Offset(left - u * 0.08, base), u * 0.7);
  c.drawLine(
    Offset(box.left, base + u * 0.02),
    Offset(box.right, base + u * 0.02),
    _stroke(const Color(0x55ffffff), u * 0.012),
  );
}

void _witness(Canvas c, Rect r) {
  final s = _square(r, 0.84);
  final u = s.width;
  final glass = Rect.fromLTWH(s.left, s.top + u * 0.04, u, u * 0.86);
  c.drawRRect(RRect.fromRectAndRadius(glass, Radius.circular(u * 0.04)), _p(const Color(0xff9fb6cc)));
  // the silhouette, softened by the glass
  final shadow = Paint()
    ..color = const Color(0xaa1d2b38)
    ..maskFilter = MaskFilter.blur(BlurStyle.normal, u * 0.03);
  final cx = s.center.dx;
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx - u * 0.08, s.top + u * 0.2, u * 0.16, u * 0.6),
      Radius.circular(u * 0.08),
    ),
    shadow,
  );
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx - u * 0.26, s.top + u * 0.36, u * 0.1, u * 0.22),
      Radius.circular(u * 0.05),
    ),
    shadow,
  );
  c.drawRect(Rect.fromLTWH(cx - u * 0.22, s.top + u * 0.52, u * 0.16, u * 0.06), shadow);
  c.drawRRect(
    RRect.fromRectAndRadius(
      Rect.fromLTWH(cx + u * 0.16, s.top + u * 0.28, u * 0.1, u * 0.22),
      Radius.circular(u * 0.05),
    ),
    shadow,
  );
  c.drawRect(Rect.fromLTWH(cx + u * 0.06, s.top + u * 0.44, u * 0.16, u * 0.06), shadow);
  // frost streaks and the frame
  for (var i = 0; i < 6; i++) {
    final x = glass.left + glass.width * (0.1 + i * 0.16);
    c.drawLine(
      Offset(x, glass.top + u * 0.05),
      Offset(x + u * 0.12, glass.bottom - u * 0.05),
      _stroke(const Color(0x33ffffff), u * 0.03),
    );
  }
  c.drawRRect(RRect.fromRectAndRadius(glass, Radius.circular(u * 0.04)), _stroke(const Color(0xff5d6f82), u * 0.025));
  final tag = _text(t('IDENTITY HIDDEN'), FontWeight.w900, u * 0.065, const Color(0xffffffff));
  final box = Rect.fromCenter(
    center: Offset(cx, glass.bottom + u * 0.06),
    width: tag.width + u * 0.08,
    height: tag.height + u * 0.02,
  );
  c.drawRRect(RRect.fromRectAndRadius(box, Radius.circular(u * 0.02)), _p(const Color(0xffd6424a)));
  tag.paint(c, Offset(cx - tag.width / 2, box.top + u * 0.01));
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
    _p(mic == t('Mic Is Off') ? const Color(0xcc0b0f14) : look.chip),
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
