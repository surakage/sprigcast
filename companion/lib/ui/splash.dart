import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../i18n.dart';

/// User 2026-12-22: "a splash screen showing the slothbloom logo for 3 secs then the sprigcast logo for 3 secs",
/// each with a catch phrase under it. The app loads behind it (pairing, the PC link), so the wait costs little,
/// and a tap skips it.
class Splash extends StatefulWidget {
  const Splash({super.key, required this.child, this.each = const Duration(seconds: 3)});
  final Widget child;

  /// How long each logo shows (tests: zero).
  final Duration each;

  @override
  State<Splash> createState() => _SplashState();
}

class _SplashState extends State<Splash> {
  /// 0: SlothBloom, 1: SprigCast, 2: gone.
  int step = 0;
  Timer? _timer;
  static const _fade = Duration(milliseconds: 450);

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(widget.each, (_) => _next());
  }

  void _next() {
    if (!mounted) return;
    setState(() => step++);
    if (step >= 2) _timer?.cancel();
  }

  void _skip() {
    _timer?.cancel();
    setState(() => step = 2);
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(
    fit: StackFit.expand,
    children: [
      widget.child,
      IgnorePointer(
        ignoring: step >= 2,
        child: AnimatedOpacity(
          opacity: step >= 2 ? 0 : 1,
          duration: _fade,
          child: GestureDetector(
            key: const Key('splash'),
            behavior: HitTestBehavior.opaque,
            onTap: _skip,
            child: ColoredBox(
              color: const Color(0xFF0B0F0D),
              child: SafeArea(
                child: Center(
                  child: AnimatedSwitcher(
                    duration: _fade,
                    child: step == 0
                        ? _Mark(
                            key: const ValueKey('slothbloom'),
                            picture: 'assets/brand/slothbloom.png',
                            name: 'SlothBloom',
                            phrase: t('Slow and steady, always growing.'),
                          )
                        : _Mark(
                            key: const ValueKey('sprigcast'),
                            picture: 'assets/brand/logo.png',
                            name: 'SprigCast',
                            phrase: t('One show, every shape.'),
                          ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    ],
  );
}

/// A logo, its name, and its catch phrase, centred.
class _Mark extends StatelessWidget {
  const _Mark({super.key, required this.picture, required this.name, required this.phrase});
  final String picture, name, phrase;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final side = (box.maxWidth * 0.5).clamp(120.0, 220.0);
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Image.asset(picture, width: side, height: side, fit: BoxFit.contain, filterQuality: FilterQuality.medium),
            const SizedBox(height: 22),
            Text(
              name,
              style: const TextStyle(
                fontFamily: 'Nunito',
                fontSize: 32,
                fontWeight: FontWeight.w800,
                color: Color(0xFFF4F1E8),
                decoration: TextDecoration.none,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              phrase,
              key: const Key('splashPhrase'),
              textAlign: TextAlign.center,
              style: const TextStyle(
                fontFamily: 'Nunito',
                fontSize: 16.5,
                fontWeight: FontWeight.w700,
                color: Color(0xFF4FD88F),
                decoration: TextDecoration.none,
              ),
            ),
          ],
        ),
      );
    },
  );
}
