// The two logos when the app opens (user 2026-12-22): SlothBloom for 3 seconds, then SprigCast for 3. The app loads and
// links to the PC behind them, so they add no loading time. A tap skips them, and they step aside at once when
// something is live, so Mute and End Stream never wait.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import 'theme.dart';

class Splash extends StatefulWidget {
  const Splash({super.key, required this.child, this.each = const Duration(seconds: 3)});
  final Widget child;
  final Duration each;

  /// Something is live (this phone's stream or the PC's): no logos now.
  static final aside = ValueNotifier<bool>(false);

  @override
  State<Splash> createState() => _SplashState();
}

class _SplashState extends State<Splash> {
  int step = 0; // 0 SlothBloom, 1 SprigCast, 2 fading away, 3 gone
  Timer? _next;

  @override
  void initState() {
    super.initState();
    Splash.aside.addListener(_aside);
    _next = Timer(widget.each, () {
      setState(() => step = 1);
      _next = Timer(widget.each, _leave);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (step == 0) precacheImage(AssetImage(_sprigcast), context); // the second logo is ready when its turn comes
  }

  static String get _sprigcast =>
      Canopy.dark ? 'assets/brand/splash-sprigcast.webp' : 'assets/brand/splash-sprigcast-light.webp';

  void _aside() {
    if (Splash.aside.value) _leave();
  }

  void _leave() {
    _next?.cancel();
    if (!mounted || step >= 2) return;
    setState(() => step = MediaQuery.maybeDisableAnimationsOf(context) == true ? 3 : 2); // Calmer Motion: no fade
  }

  @override
  void dispose() {
    _next?.cancel();
    Splash.aside.removeListener(_aside);
    super.dispose();
  }

  Widget _logo(BuildContext context, String picture, String name, String line) {
    final most = MediaQuery.sizeOf(context).shortestSide;
    final size = (most * 0.5).clamp(120.0, 260.0);
    return Center(
      key: ValueKey(name),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Image.asset(picture, height: size, width: size, fit: BoxFit.contain, excludeFromSemantics: true),
          SizedBox(height: size * 0.12),
          Text(
            name,
            textScaler: TextScaler.noScaling, // a logo, not reading text
            style: TextStyle(
              fontFamily: 'Nunito',
              fontWeight: FontWeight.w800,
              fontSize: size * 0.17,
              color: Canopy.bright,
              decoration: TextDecoration.none,
            ),
          ),
          // each brand's own line, as on slothbloom.com (user 2026-12-22: "add a catch phrase below them")
          Padding(
            padding: EdgeInsets.fromLTRB(24, size * 0.04, 24, 0),
            child: FittedBox(
              fit: BoxFit.scaleDown, // always one line: a lone last word looks lost
              child: Text(
                line,
                textScaler: TextScaler.noScaling,
                style: TextStyle(
                  fontFamily: 'Nunito',
                  fontWeight: FontWeight.w700,
                  fontSize: (size * 0.08).clamp(14.0, 20.0),
                  height: 1.35,
                  color: Canopy.muted,
                  decoration: TextDecoration.none,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final fade = Duration(milliseconds: MediaQuery.disableAnimationsOf(context) ? 0 : 300);
    return Stack(
      children: [
        // screen readers and focus wait too, so nothing behind the logos is read or pressed
        ExcludeSemantics(excluding: step < 2, child: widget.child),
        if (step < 3)
          Positioned.fill(
            child: IgnorePointer(
              ignoring: step == 2,
              child: AnimatedOpacity(
                opacity: step == 2 ? 0 : 1,
                duration: fade,
                onEnd: () => setState(() => step = 3),
                child: GestureDetector(
                  key: const Key('splash'),
                  behavior: HitTestBehavior.opaque,
                  onTap: _leave,
                  child: ColoredBox(
                    color: Canopy.bg,
                    child: AnimatedSwitcher(
                      duration: fade,
                      child: step == 0
                          ? _logo(
                              context,
                              'assets/brand/splash-slothbloom.webp',
                              'SlothBloom',
                              t('Thoughtful software that grows with you.'),
                            )
                          : _logo(context, _sprigcast, 'SprigCast', t('One show, every shape.')),
                    ),
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}
