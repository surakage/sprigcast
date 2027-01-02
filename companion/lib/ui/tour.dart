// Pip's tour (user 2026-12-22): a hello and up to ten stops over the real app, one light on each part. Shown once after the
// first pairing, and again from Me > Help And Logs. Nothing behind it can be pressed while it runs.
import 'dart:async';
import 'dart:math' show max, min;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../golive/phone_live.dart' show GoSetup;
import '../i18n.dart';
import '../log.dart';
import 'kit.dart';
import 'theme.dart';

/// Whether the tour was shown on this phone (or the first-run cards it replaced).
class FirstRunSeen {
  const FirstRunSeen() : _key = 'firstRunSeen';

  /// The phone on its own, no PC linked: its own short tour (linking a PC later still brings the full one).
  const FirstRunSeen.phone() : _key = 'firstRunSeenPhone';

  /// The viewer's side, My Critters.
  const FirstRunSeen.viewer() : _key = 'firstRunSeenViewer';
  final String _key;
  static const _s = FlutterSecureStorage();

  Future<bool> unseen() async {
    try {
      return await _s.read(key: _key) != 'yes';
    } catch (_) {
      return false;
    }
  }

  Future<void> seen() async {
    try {
      await _s.write(key: _key, value: 'yes');
    } catch (_) {}
  }
}

/// Goes up by one each time someone asks for the tour (Home shows it).
final tourWanted = ValueNotifier<int>(0);

/// Pages that can show the tour now (Home, or a phone's own page with no PC linked).
int tourHosts = 0;

/// The parts of the app the tour points at.
final tourKeys = <String, GlobalKey>{
  for (final k in const [
    'air', 'blooms', 'mutes', 'places', 'go', 'nav', 'chat', 'deck', 'share', 'mypc', 'streaming', //
    'source', 'check', 'me', 'change', // the phone on its own
    'watching', 'partner', 'critters', 'stream', 'bag', 'switch', // a viewer's side
  ])
    k: GlobalKey(debugLabel: 'tour-$k'),
};

class TourStop {
  const TourStop(this.tab, this.at, this.pip, this.title, this.text);

  /// The tab to open for this stop, and the part to light up.
  final int tab;
  final String at, pip, title, text;
}

/// The stops for how this phone is used: [phone] streams by itself (its Home has a source, places and a check instead of
/// blooms and mutes); without [tabs] there's no PC linked, so only that Home and Me are there.
List<TourStop> tourStops({
  bool live = false,
  bool phone = false,
  bool tabs = true,
  bool bot = false,
  bool critters = false,
}) => [
  if (phone) ...[
    TourStop(
      0,
      'source',
      'hello',
      t('Pick What Viewers See'),
      GoSetup.bothAllowed ? t('Your camera, your screen, or both at once.') : t('Your camera or your screen.'),
    ),
    TourStop(
      0,
      'places',
      'live',
      t('Pick Your Places'),
      t('Tap one to add it or turn it on. The last one is for a place of your own.'),
    ),
    TourStop(
      0,
      'check',
      'garden-check',
      t('Make It Yours'),
      // (layout 1) upload, battery and heat show only as one line over Hold To Go Live when one needs a look
      t("Mode, Cards and While Live each show what they're set to. Tap one to change it."),
    ),
    TourStop(
      0,
      'go',
      'with-sloth',
      t('Hold To Go Live'),
      t(
        'A line above it warns you about your upload, battery or heat. While live, Mute, Stand By, Privacy and Effects, with face looks, voices and sounds, are one tap away.',
      ),
    ),
  ] else ...[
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
    else ...[
      TourStop(
        0,
        'places',
        'idle',
        t('Places And Title'),
        t('Tap here for where you go live, your title and your category.'),
      ),
      TourStop(
        0,
        'go',
        'with-sloth',
        t('Hold To Go Live'),
        t('Pick your places first. Mute and Clip also wait on your lock screen.'),
      ),
    ],
  ],
  if (tabs) ...[
    TourStop(
      1,
      'chat',
      'hello',
      t('Every Chat In One Place'),
      '${bot ? t('Twitch, YouTube and Kick together. Tap All to pick where you reply, or Bot for your commands.') : t('Twitch, YouTube and Kick together. Tap All to pick where you reply.')} '
          // Chat's gear (layout 1): Chat Look, Read Chat Aloud where this phone can read aloud, Critter Catch once the PC
          // has the plugin
          '${switch ((GoSetup.supported, critters)) {
            (true, true) => t('The gear has Chat Look, Read Chat Aloud and Critter Catch.'),
            (true, false) => t('The gear has Chat Look and Read Chat Aloud.'),
            (false, true) => t('The gear has Chat Look and Critter Catch.'),
            (false, false) => t('The gear has Chat Look.'),
          }}',
    ),
    TourStop(4, 'deck', 'idle', t('Your Deck'), t('Buttons for blooms, sounds and clips. Hold one to change it.')),
    TourStop(
      2,
      'share',
      'live',
      // (layout 1) the Stream tab: My PC or this phone, Go Live On, Record, Share To My PC, Join A Friend
      t('Go Live Or Share'),
      t('Pick your places and go live, Record, or send your camera to your PC with Share To My PC.'),
    ),
    TourStop(
      6,
      'mypc',
      'garden-check',
      t('Away From Home?'),
      t('My PC has From Anywhere, to control your stream and send your camera from outside your Wi-Fi too.'),
    ),
    // Me's second card (layout 1): Look, Language, Updates, Help And Logs
    TourStop(
      6,
      'streaming',
      'with-sloth',
      t('Need Me Again?'),
      t('Replay the tour any time from Help And Logs. Look, Language and Updates are here too.'),
    ),
  ] else ...[
    TourStop(
      6,
      'me',
      'hello',
      t('Everything Else Is Here'),
      t('Your PC link, Look, Language, Updates, and Help And Logs to replay this tour.'),
    ),
    TourStop(0, 'change', 'idle', t('Got A PC Too?'), t('Tap My PC to link SprigCast. This phone becomes its remote.')),
  ],
];

/// A viewer's stops (tabs as in ViewerHome).
List<TourStop> viewerStops() => [
  TourStop(0, 'watching', 'hello', t('Whose Stream'), t('Each streamer has their own critters. Tap here to change.')),
  TourStop(0, 'partner', 'idle', t('Your Partner'), t('It levels up as you chat. Swap its moves or change it here.')),
  TourStop(1, 'critters', 'garden-check', t('Your Critters'), t('Tap any you caught to make it your partner.')),
  TourStop(
    2,
    'stream',
    'live',
    t('Catch From Here'),
    t('When a critter shows up on stream, send your partner in, then throw a Basket.'),
  ),
  TourStop(
    3,
    'bag',
    'idle',
    t('Your Bag'),
    t(
      'Your Baskets and healing items, and your partner\'s health when it\'s hurt. Shop, at the top, buys more with your points.',
    ),
  ),
  TourStop(
    0,
    'switch',
    'with-sloth',
    t('Do You Stream Too?'),
    t('Tap your name to switch to your own stream. This App, there too, has Help, this tour and Delete My Data.'),
  ),
];

/// The tour over the tabs: [onTab] opens each stop's tab.
class Tour extends StatefulWidget {
  const Tour({
    super.key,
    this.live = false,
    this.phone = false,
    this.tabs = true,
    this.bot = false,
    this.critters = false,
    this.viewer = false,
    required this.onTab,
    required this.onDone,
  });

  /// The PC is live as the tour starts: there's no Go Live button to point at then.
  final bool live;

  /// How this phone is used (see [tourStops]).
  final bool phone, tabs, bot;

  /// The PC has Critter Catch: Me shows its row.
  final bool critters;

  /// A viewer's side of the app: its own stops.
  final bool viewer;
  final ValueChanged<int> onTab;
  final VoidCallback onDone;

  @override
  State<Tour> createState() => TourState();
}

class TourState extends State<Tour> {
  /// -1: the hello.
  int at = -1;
  Rect? _spot;
  late final List<TourStop> _stops = widget.viewer
      ? viewerStops()
      : tourStops(
          live: widget.live,
          phone: widget.phone,
          tabs: widget.tabs,
          bot: widget.bot,
          critters: widget.critters,
        );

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

  final _unlit = <int>{};

  /// Where the part is now, in this layer's points.
  void _find() {
    if (!mounted || at < 0) return;
    final box = tourKeys[_stops[at].at]?.currentContext?.findRenderObject();
    final mine = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize || mine is! RenderBox) {
      // a part that moved or lost its key shows as a card with nothing lit (Briar, log-every-fix rule): logged once
      // per stop, if it's still missing a second later (a tab that just opened needs a frame or two)
      final stop = at;
      if (_unlit.add(stop)) {
        Timer(const Duration(seconds: 1), () {
          if (mounted && at == stop && _spot == null) {
            PhoneLog.add('tour: stop ${stop + 1} "${_stops[stop].at}" has nothing on screen to point at');
          } else {
            _unlit.remove(stop);
          }
        });
      }
      return setState(() => _spot = null);
    }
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
      // a wide screen lights one side of it: the words sit beside a tall part, else in line with it
      const gap = 14.0;
      final wide = min(440.0, size.width - gap * 2);
      var left = (size.width - wide) / 2;
      if (spot != null) {
        final before = spot.left - gap * 2, after = size.width - spot.right - gap * 2;
        left = !big || max(before, after) < wide
            ? spot.center.dx - wide / 2
            : after >= before
            ? spot.right + gap
            : spot.left - gap - wide;
        left = left.clamp(gap, size.width - wide - gap);
      }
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
              child: _Hello(stops: _stops.length, onStart: () => _go(0), onSkip: widget.onDone),
            )
          else
            Positioned(
              left: left,
              width: wide,
              top: spot == null || big || above ? null : spot.bottom + 12,
              bottom: spot == null || big
                  ? 24 + edge.bottom
                  : above
                  ? size.height - spot.top + 12
                  : null,
              child: _Bubble(
                stop: _stops[at],
                at: at,
                count: _stops.length,
                onNext: () => _go(at + 1),
                onSkip: widget.onDone,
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
  border: Border.all(color: Canopy.sectionEdge),
);

class _Hello extends StatelessWidget {
  const _Hello({required this.stops, required this.onStart, required this.onSkip});
  final int stops;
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
            t('Let me show you around. {0} quick stops, about a minute.', [stops]),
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
                // longer Skip and Next words (Spanish Siguiente) can leave too little room for the dots
                child: LayoutBuilder(
                  builder: (context, room) => tight || room.maxWidth < 13.0 * count + 13
                      ? Text(
                          t('{0} of {1}', [at + 1, count]),
                          textAlign: TextAlign.center,
                          maxLines: 1,
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: Canopy.muted),
                        )
                      : Dots(count: count, at: at),
                ),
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
