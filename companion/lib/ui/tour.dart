// Pip's tour (user 2026-12-22): a hello and eight stops over the real app, one light on each part. Shown once after the
// first pairing, and again from Me > Help And Logs. Nothing behind it can be pressed while it runs.
import 'dart:async';
import 'dart:math' show max;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import 'kit.dart';
import 'theme.dart';

/// Whether the tour was shown on this phone (or the first-run cards it replaced).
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

/// Goes up by one each time someone asks for the tour (Home shows it).
final tourWanted = ValueNotifier<int>(0);

/// The parts of the app the tour points at.
final tourKeys = <String, GlobalKey>{
  for (final k in const ['air', 'preview', 'blooms', 'mutes', 'go', 'nav', 'chat', 'deck', 'share', 'me'])
    k: GlobalKey(debugLabel: 'tour-$k'),
};

class TourStop {
  const TourStop(this.tab, this.at, this.pip, this.title, this.text);

  /// The tab to open for this stop, and the part to light up.
  final int tab;
  final String at, pip, title, text;
}

List<TourStop> tourStops({bool live = false}) => [
  TourStop(0, 'blooms', 'hello', t('Your Blooms'), t('Tap one to switch what viewers see. Swipe for more.')),
  TourStop(0, 'mutes', 'live', t('Mute In One Tap'), t('Hold a button to change its volume.')),
  if (live)
    TourStop(
      0,
      'air',
      'with-sloth',
      t("You're Live"),
      t('Tap the time for your title, your places and Hold To End Stream.'),
    )
  else
    TourStop(
      0,
      'go',
      'with-sloth',
      t('Hold To Go Live'),
      t('Pick your places first. Mute and Clip also wait on your lock screen.'),
    ),
  TourStop(
    1,
    'chat',
    'hello',
    t('Every Chat In One Place'),
    t('Twitch, YouTube and Kick together. Tap All to pick where you reply.'),
  ),
  TourStop(4, 'deck', 'idle', t('Your Deck'), t('Buttons for blooms, sounds and clips. Hold one to change it.')),
  TourStop(
    2,
    'share',
    'live',
    t('Share Your Camera'),
    t('Send your camera or screen to your PC. Tap Goes To to pick the bloom.'),
  ),
  TourStop(
    6,
    'me',
    'garden-check',
    t('Settings Live In Me'),
    t('Your places, cards and picture. Your PC is at the top.'),
  ),
  TourStop(6, 'nav', 'with-sloth', t('Need Me Again?'), t('Replay the tour any time from Me, then Help And Logs.')),
];

/// The tour over the tabs: [onTab] opens each stop's tab.
class Tour extends StatefulWidget {
  const Tour({super.key, this.live = false, required this.onTab, required this.onDone});

  /// The PC is live as the tour starts: there's no Go Live button to point at then.
  final bool live;
  final ValueChanged<int> onTab;
  final VoidCallback onDone;

  @override
  State<Tour> createState() => TourState();
}

class TourState extends State<Tour> {
  /// -1: the hello.
  int at = -1;
  Rect? _spot;
  late final List<TourStop> _stops = tourStops(live: widget.live);

  /// Tests: where the light is.
  @visibleForTesting
  Rect? get spot => _spot;

  /// A page can still load after its tab opened (Share looks up its leaf): the light keeps following it.
  late final Timer _follow = Timer.periodic(const Duration(milliseconds: 250), (_) => _settle());

  @override
  void initState() {
    super.initState();
    _follow;
  }

  @override
  void dispose() {
    _follow.cancel();
    super.dispose();
  }

  void _go(int i) {
    Buzz.selectionClick();
    if (i >= _stops.length) return widget.onDone();
    setState(() {
      at = i;
      _spot = null;
    });
    if (i >= 0) widget.onTab(_stops[i].tab);
    WidgetsBinding.instance.addPostFrameCallback((_) => _find());
  }

  /// Where the part is now, in this layer's points.
  void _find() {
    if (!mounted || at < 0) return;
    final box = tourKeys[_stops[at].at]?.currentContext?.findRenderObject();
    final mine = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize || mine is! RenderBox) return setState(() => _spot = null);
    final r = MatrixUtils.transformRect(box.getTransformTo(mine), Offset.zero & box.size);
    setState(() => _spot = r.inflate(6).intersect(Offset.zero & mine.size));
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      if (at >= 0) WidgetsBinding.instance.addPostFrameCallback((_) => _settle());
      final spot = _spot;
      final size = box.biggest;
      // the words go where there's more room: over or under the light
      final above = spot != null && spot.top > size.height - spot.bottom;
      // a part as tall as the screen: the words sit over its lower half
      final big = spot != null && max(spot.top, size.height - spot.bottom) < 190;
      final edge = MediaQuery.paddingOf(context);
      return Stack(
        children: [
          Positioned.fill(
            child: GestureDetector(
              key: const Key('tourShade'),
              behavior: HitTestBehavior.opaque,
              onTap: at < 0 ? null : () => _go(at + 1),
              child: CustomPaint(painter: _Shade(spot)),
            ),
          ),
          if (at < 0)
            Center(
              child: _Hello(onStart: () => _go(0), onSkip: widget.onDone),
            )
          else
            Positioned(
              left: 14,
              right: 14,
              top: spot == null || big || above ? null : spot.bottom + 12,
              bottom: spot == null || big
                  ? 24 + edge.bottom
                  : above
                  ? size.height - spot.top + 12
                  : null,
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 440),
                  child: _Bubble(
                    stop: _stops[at],
                    at: at,
                    count: _stops.length,
                    onNext: () => _go(at + 1),
                    onSkip: widget.onDone,
                  ),
                ),
              ),
            ),
        ],
      );
    },
  );

  /// The part may still be moving into place (a new tab, a turned phone): follow it.
  void _settle() {
    if (!mounted || at < 0) return;
    final box = tourKeys[_stops[at].at]?.currentContext?.findRenderObject();
    final mine = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize || mine is! RenderBox) return;
    final r = MatrixUtils.transformRect(
      box.getTransformTo(mine),
      Offset.zero & box.size,
    ).inflate(6).intersect(Offset.zero & mine.size);
    if (_spot == null ||
        (r.topLeft - _spot!.topLeft).distance > 1 ||
        (r.bottomRight - _spot!.bottomRight).distance > 1) {
      _find();
    }
  }
}

class _Shade extends CustomPainter {
  const _Shade(this.spot);
  final Rect? spot;

  @override
  void paint(Canvas canvas, Size size) {
    final all = Path()..addRect(Offset.zero & size);
    final paint = Paint()..color = const Color(0xC7000000);
    if (spot == null) return canvas.drawPath(all, paint);
    final hole = RRect.fromRectAndRadius(spot!, const Radius.circular(22));
    canvas.drawPath(Path.combine(PathOperation.difference, all, Path()..addRRect(hole)), paint);
    canvas.drawRRect(
      hole,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3
        ..color = Canopy.save.fill,
    );
  }

  @override
  bool shouldRepaint(_Shade old) => old.spot != spot;
}

BoxDecoration _card() => BoxDecoration(
  color: Canopy.panel,
  borderRadius: BorderRadius.circular(24),
  border: Border.all(color: Canopy.sectionEdge, width: 1.5),
);

class _Hello extends StatelessWidget {
  const _Hello({required this.onStart, required this.onSkip});
  final VoidCallback onStart, onSkip;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    padding: const EdgeInsets.all(18),
    child: Container(
      constraints: const BoxConstraints(maxWidth: 380),
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 10),
      decoration: _card(),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Image.asset('assets/pip/hello.png', height: small(context) ? 130 : 190),
          const SizedBox(height: 12),
          Text(
            t("Hi, I'm Pip!"),
            textAlign: TextAlign.center,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 25, color: Canopy.bright),
          ),
          const SizedBox(height: 6),
          Text(
            t('Let me show you around. Eight quick stops, about a minute.'),
            textAlign: TextAlign.center,
            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15.5, height: 1.35, color: Canopy.text),
          ),
          const SizedBox(height: 16),
          BigButton(key: const Key('tourStart'), label: t('Show Me'), job: Canopy.save, onTap: onStart),
          TextButton(
            key: const Key('tourSkip'),
            onPressed: onSkip,
            child: Text(
              t('Not Now'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: Canopy.muted),
            ),
          ),
        ],
      ),
    ),
  );
}

class _Bubble extends StatelessWidget {
  const _Bubble({
    required this.stop,
    required this.at,
    required this.count,
    required this.onNext,
    required this.onSkip,
  });
  final TourStop stop;
  final int at, count;
  final VoidCallback onNext, onSkip;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final last = at == count - 1;
    return Container(
      key: const Key('tourBubble'),
      padding: EdgeInsets.fromLTRB(14, tight ? 10 : 14, 14, tight ? 8 : 12),
      decoration: _card(),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Image.asset('assets/pip/${stop.pip}.png', height: tight ? 56 : 88),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      stop.title,
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 16.5 : 19, color: Canopy.bright),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      stop.text,
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: tight ? 13.5 : 15,
                        height: 1.3,
                        color: Canopy.text,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              if (!last)
                TextButton(
                  key: const Key('tourSkip'),
                  onPressed: onSkip,
                  child: Text(
                    t('Skip'),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.muted),
                  ),
                ),
              Expanded(
                child: tight
                    ? Text(
                        t('{0} of {1}', [at + 1, count]),
                        textAlign: TextAlign.center,
                        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: Canopy.muted),
                      )
                    : Dots(count: count, at: at),
              ),
              SmallButton(
                key: const Key('tourNext'),
                label: last ? t('Done') : t('Next'),
                job: Canopy.save,
                onTap: onNext,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
