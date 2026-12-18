// First run (Petal's companion-ui-2 intro1-3): three swipe cards after the first pairing, each a sprout in its soil
// with a small picture of the job. Skip any time; Start on the last. Shown once (kept in secure storage).
import 'dart:math' show min;

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import 'theme.dart';
import '../i18n.dart';

class FirstRunSeen {
  const FirstRunSeen();
  static const _s = FlutterSecureStorage();

  Future<bool> unseen() async {
    try {
      return await _s.read(key: 'firstRunSeen') != 'yes';
    } catch (_) {
      return false;
    }
  }

  Future<void> seen() async {
    try {
      await _s.write(key: 'firstRunSeen', value: 'yes');
    } catch (_) {}
  }
}

enum IntroJob { live, phone, chat }

List<(IntroJob, String, String)> get intros => [
  (IntroJob.live, t('Run Your Stream'), t('Go Live, Record and switch blooms from your phone.')),
  (IntroJob.phone, t('Your Phone, on Stream'), t('Send your camera or screen to a SprigCast leaf.')),
  (IntroJob.chat, t('Read Chat Anywhere'), t('Twitch, YouTube and Kick chat in one place.')),
];

Future<void> showFirstRun(BuildContext context) =>
    Navigator.of(context).push(PageRouteBuilder<void>(pageBuilder: (_, _, _) => const FirstRun(), opaque: true));

class FirstRun extends StatefulWidget {
  const FirstRun({super.key});

  @override
  State<FirstRun> createState() => _FirstRunState();
}

class _FirstRunState extends State<FirstRun> {
  final pages = PageController();
  int at = 0;

  @override
  void dispose() {
    pages.dispose();
    super.dispose();
  }

  void _done() {
    const FirstRunSeen().seen();
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    final last = at == intros.length - 1;
    return Scaffold(
      backgroundColor: Canopy.bg,
      body: SafeArea(
        child: Padding(
          padding: EdgeInsets.fromLTRB(20, tight ? 10 : 20, 20, tight ? 12 : 20),
          child: Column(
            children: [
              Expanded(
                child: PageView(
                  controller: pages,
                  onPageChanged: (i) {
                    HapticFeedback.selectionClick();
                    setState(() => at = i);
                  },
                  children: [
                    for (final (job, title, line) in intros) _Card(job: job, title: title, line: line, onSkip: _done),
                  ],
                ),
              ),
              Padding(
                padding: EdgeInsets.symmetric(vertical: tight ? 8 : 14),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    for (var i = 0; i < intros.length; i++)
                      AnimatedContainer(
                        duration: const Duration(milliseconds: 200),
                        curve: Curves.easeOut,
                        margin: const EdgeInsets.symmetric(horizontal: 4),
                        width: i == at ? 26 : 9,
                        height: 9,
                        decoration: BoxDecoration(
                          color: i == at ? Canopy.pick : Canopy.button,
                          borderRadius: BorderRadius.circular(9),
                          border: Border.all(color: i == at ? Canopy.pickEdge : Canopy.buttonEdge),
                        ),
                      ),
                  ],
                ),
              ),
              SizedBox(
                width: double.infinity,
                child: CanopyButton.job(
                  Canopy.save,
                  big: true,
                  label: last ? t('Start') : t('Next'),
                  onTap: last
                      ? _done
                      : () => pages.nextPage(duration: const Duration(milliseconds: 300), curve: Curves.easeOut),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _Card extends StatelessWidget {
  const _Card({required this.job, required this.title, required this.line, required this.onSkip});
  final IntroJob job;
  final String title, line;
  final VoidCallback onSkip;

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    return Column(
      children: [
        Expanded(
          child: Container(
            width: double.infinity,
            decoration: BoxDecoration(
              color: Canopy.section,
              borderRadius: BorderRadius.circular(28),
              border: Border.all(color: Canopy.sectionEdge, width: 1.5),
            ),
            child: Stack(
              children: [
                Positioned.fill(
                  child: CustomPaint(painter: SproutPainter(job, dark: Canopy.dark)),
                ),
                // Skip: a small pill at the card's top right
                Positioned(
                  top: 12,
                  right: 12,
                  child: Semantics(
                    button: true,
                    child: GestureDetector(
                      onTap: onSkip,
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
                        decoration: BoxDecoration(
                          color: Canopy.button,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: Canopy.buttonEdge, width: 1.5),
                        ),
                        child: Text(
                          t('Skip'),
                          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800, fontSize: 15),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
        SizedBox(height: tight ? 10 : 18),
        Text(
          title,
          textAlign: TextAlign.center,
          maxLines: 2,
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w900, fontSize: tight ? 24 : 28, height: 1.2),
        ),
        SizedBox(height: tight ? 6 : 10),
        Text(
          line,
          textAlign: TextAlign.center,
          maxLines: 3,
          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 16.5, height: 1.35),
        ),
      ],
    );
  }
}

/// A sprout in its soil, with a small picture of the card's job above it (no image files: drawn, so it's sharp at
/// every size and costs nothing to ship).
class SproutPainter extends CustomPainter {
  SproutPainter(this.job, {required this.dark});
  final IntroJob job;
  final bool dark;

  @override
  void paint(Canvas canvas, Size size) {
    final s = (min(size.width, size.height * 0.75) / 280).clamp(0.6, 1.6);
    final cx = size.width / 2;
    final ground = size.height / 2 + 75 * s; // sprout + picture centred in the card
    final leaf = Paint()..color = dark ? const Color(0xFF5FDD97) : const Color(0xFF2E8B57);
    final leafEdge = Paint()
      ..color = const Color(0xFF1E6B45)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3 * s;
    final stem = Paint()
      ..color = dark ? const Color(0xFF3FB574) : const Color(0xFF1E6B45)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 7 * s
      ..strokeCap = StrokeCap.round;

    // soil
    canvas.drawOval(
      Rect.fromCenter(center: Offset(cx, ground), width: 200 * s, height: 38 * s),
      Paint()..color = dark ? const Color(0xFF3A2C22) : const Color(0xFFB89A6A),
    );
    final tuft = Paint()
      ..color = dark ? const Color(0xFF3FB574) : const Color(0xFF1E6B45)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3 * s
      ..strokeCap = StrokeCap.round;
    for (final dx in [-78.0, 70.0]) {
      canvas.drawArc(
        Rect.fromCenter(center: Offset(cx + dx * s, ground + 6 * s), width: 14 * s, height: 10 * s),
        3.4,
        2.6,
        false,
        tuft,
      );
    }
    // stem, then two leaves
    final top = ground - 120 * s;
    canvas.drawPath(
      Path()
        ..moveTo(cx, ground)
        ..quadraticBezierTo(cx - 2 * s, (ground + top) / 2, cx, top + (job == IntroJob.chat ? 6 : 32) * s),
      stem,
    );
    Path leafPath(double dir) => Path()
      ..moveTo(cx, top + 34 * s)
      ..quadraticBezierTo(cx + dir * 30 * s, top - 24 * s, cx + dir * 80 * s, top - 10 * s)
      ..quadraticBezierTo(cx + dir * 66 * s, top + 44 * s, cx, top + 34 * s)
      ..close();
    for (final dir in [-1.0, 1.0]) {
      final p = leafPath(dir);
      canvas.drawPath(p, leaf);
      canvas.drawPath(p, leafEdge);
    }
    if (job == IntroJob.chat) {
      canvas.drawCircle(Offset(cx, top + 6 * s), 8 * s, Paint()..color = const Color(0xFFF2577E)); // pink bud
    }

    // the job's picture, above the sprout
    final pic = Offset(cx, top - 70 * s);
    switch (job) {
      case IntroJob.live:
        _box(canvas, Rect.fromCenter(center: pic, width: 74 * s, height: 50 * s), s);
        _icon(canvas, Icons.sensors_rounded, pic, 32 * s, const Color(0xFFE8445A));
      case IntroJob.phone:
        final phone = pic.translate(-50 * s, 0);
        _box(canvas, Rect.fromCenter(center: phone, width: 40 * s, height: 70 * s), s);
        canvas.drawRRect(
          RRect.fromRectAndRadius(
            Rect.fromCenter(center: phone, width: 28 * s, height: 50 * s),
            Radius.circular(4 * s),
          ),
          Paint()..color = const Color(0xFF155A3C),
        );
        _icon(canvas, Icons.arrow_forward_rounded, pic.translate(4 * s, 0), 34 * s, const Color(0xFF2E9A5E));
        final pc = pic.translate(62 * s, 0);
        _box(canvas, Rect.fromCenter(center: pc, width: 62 * s, height: 40 * s), s);
        canvas.drawRRect(
          RRect.fromRectAndRadius(Rect.fromCenter(center: pc, width: 48 * s, height: 26 * s), Radius.circular(3 * s)),
          Paint()..color = const Color(0xFF155A3C),
        );
      case IntroJob.chat:
        _icon(canvas, Icons.chat_bubble_rounded, pic.translate(-24 * s, -10 * s), 52 * s, const Color(0xFF8CBF26));
        _box(
          canvas,
          Rect.fromCenter(center: pic.translate(26 * s, 10 * s), width: 58 * s, height: 36 * s),
          s,
          round: 18,
        );
        _icon(canvas, Icons.more_horiz_rounded, pic.translate(26 * s, 10 * s), 34 * s, const Color(0xFF2A3630));
    }
  }

  void _box(Canvas canvas, Rect r, double s, {double round = 8}) {
    final rr = RRect.fromRectAndRadius(r, Radius.circular(round * s));
    canvas.drawRRect(rr, Paint()..color = const Color(0xFFF4F7F5));
    canvas.drawRRect(
      rr,
      Paint()
        ..color = const Color(0xFFB9C5BE)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2 * s,
    );
  }

  void _icon(Canvas canvas, IconData icon, Offset at, double size, Color color) {
    final text = TextPainter(
      text: TextSpan(
        text: String.fromCharCode(icon.codePoint),
        style: TextStyle(fontFamily: icon.fontFamily, package: icon.fontPackage, fontSize: size, color: color),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    text.paint(canvas, at - Offset(text.width / 2, text.height / 2));
  }

  @override
  bool shouldRepaint(SproutPainter old) => old.job != job || old.dark != dark;
}
