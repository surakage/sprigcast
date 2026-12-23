import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';
import 'package:flutter/services.dart' show rootBundle;

import '../i18n.dart';
import '../log.dart';

/// What viewers see during Privacy Lock, and while the streamer is in another app (user 2026-12-15: "make it clear
/// its not a broken stream but currently locked for privacy reason while still being funny"). Every card has a big
/// plain title, a status line that is always there ("Stream Is Fine · Back Soon" and the true mic state), and one
/// small joke. Nothing on it looks like a fault (no static, no loading bar, no "technical difficulties") and nothing
/// hints at what the streamer is doing. Made ahead as one still picture, like the Stand By card.
///
/// The pictures are the user's own art (2026-12-16), the same ten the PC program has in data/privacy, on its dark
/// green card with a soft glow. They're in assets/privacy, named by the style ids here (kept from the first drawn
/// cards, so a style picked before stays picked).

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

Map<String, String> get deadZoneNames => {'signal': t('Lost Signal'), 'signalNight': t('Lost Signal, Night')};

/// The chosen dead zone style, or for Surprise Me one that isn't [last].
String pickDeadZoneStyle(String chosen, {String last = ''}) {
  if (deadZoneStyles.contains(chosen)) return chosen;
  final choices = deadZoneStyles.where((s) => s != last).toList();
  return choices[_random.nextInt(choices.length)];
}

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

/// A privacy style's picture, at most [size] pixels on its longer side. Null for a dead zone style (those are drawn)
/// and when it can't be read: the card then shows its words alone, so a lock never waits on a picture.
Future<ui.Image?> privacyPicture(String style, {int size = 640}) async {
  if (!privacyStyles.contains(style)) return null;
  try {
    final data = await rootBundle.load('assets/privacy/$style.webp');
    final buffer = await ui.ImmutableBuffer.fromUint8List(Uint8List.sublistView(data));
    final codec = await ui.instantiateImageCodecWithSize(
      buffer,
      getTargetSize: (w, h) {
        final scale = math.min(1.0, size / math.max(w, h));
        return ui.TargetImageSize(width: (w * scale).round(), height: (h * scale).round());
      },
    );
    try {
      return (await codec.getNextFrame()).image;
    } finally {
      codec.dispose();
    }
  } catch (e) {
    PhoneLog.add('cards: privacy picture $style not read (${e.runtimeType})');
    return null;
  }
}

Future<ui.Image> paintPrivacy(
  String style,
  String joke,
  int w,
  int h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
}) async {
  w = math.max(16, w);
  h = math.max(16, h);
  final art = await privacyPicture(style);
  final recorder = ui.PictureRecorder();
  final c = Canvas(recorder, Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()));
  drawPrivacy(c, style, joke, w.toDouble(), h.toDouble(), locked: locked, micOn: micOn, deadZone: deadZone, art: art);
  try {
    return await recorder.endRecording().toImage(w, h);
  } finally {
    art?.dispose();
  }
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

/// The PC program's cover colours (core/stand_by.py): every privacy picture was made for this green.
const _privacyLook = _Look(
  Color(0xff14211b),
  Color(0xff14211b),
  Color(0xffffc44d),
  Color(0xffecf3ee),
  Color(0xffabb5af),
  Color(0xff2fae6b),
);

const _deadZoneLooks = {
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
};

/// Draws the card: the picture ([art], from [privacyPicture]) on one side (on top when tall), the words on the other.
void drawPrivacy(
  Canvas c,
  String style,
  String joke,
  double w,
  double h, {
  required bool locked,
  required bool micOn,
  bool deadZone = false,
  ui.Image? art,
}) {
  final signal = _deadZoneLooks[style];
  final look = signal ?? _privacyLook;
  c.save();
  c.clipRect(Rect.fromLTWH(0, 0, w, h));
  c.drawRect(
    Rect.fromLTWH(0, 0, w, h),
    Paint()..shader = ui.Gradient.linear(Offset(0, 0), Offset(0, h), [look.top, look.bottom]),
  );
  final tall = h > w * 1.1;
  final side = tall ? Rect.fromLTWH(0, h * 0.06, w, h * 0.42) : Rect.fromLTWH(w * 0.03, 0, w * 0.40, h);
  final text = tall ? Rect.fromLTWH(w * 0.07, h * 0.48, w * 0.86, h * 0.48) : Rect.fromLTWH(w * 0.44, 0, w * 0.52, h);
  signal != null ? _signal(c, side) : _picture(c, side, art);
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

/// A little potted sprig, beside the signal bars.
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

/// A cactus in silhouette behind frosted glass, like a TV witness.
/// Dead zone art: four signal bars with only the first one lit, and a small sprig waiting beside them.
/// The picture, whole, on a soft green glow.
void _picture(Canvas c, Rect r, ui.Image? art) {
  final box = Rect.fromCenter(center: r.center, width: r.width * 0.92, height: r.height * 0.84);
  final glow = box.longestSide * 0.62;
  c.drawCircle(
    box.center,
    glow,
    Paint()..shader = ui.Gradient.radial(box.center, glow, const [Color(0x463ddc84), Color(0x003ddc84)]),
  );
  if (art == null) return;
  final size = applyBoxFit(BoxFit.contain, Size(art.width.toDouble(), art.height.toDouble()), box.size).destination;
  c.drawImageRect(
    art,
    Rect.fromLTWH(0, 0, art.width.toDouble(), art.height.toDouble()),
    Alignment.center.inscribe(size, box),
    Paint()..filterQuality = FilterQuality.medium,
  );
}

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
  // always room for two joke lines, so the title sits at the same height on every card
  final total = titleLines.length * h1 * 0.95 + gap + h2 + gap * 0.6 + h3 + (h4 == 0 ? 0 : gap + h4 * 2);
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

/// The joke on one line, or on two when it doesn't fit at its full size (one size on every card).
List<String> _split(String line, FontWeight weight, double px, double room) {
  if (line.isEmpty) return [];
  if (_fit([line], weight, px, room) >= px.floor()) return [line];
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
