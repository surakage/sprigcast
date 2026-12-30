// The two logos when the app opens (user 2026-12-22): SlothBloom for 3 seconds, then SprigCast for 3. The app loads and
// links to the PC behind them, so they add no loading time. A tap skips them. They step aside at once when this phone
// itself is live, so Mute and End Stream never wait. A live PC doesn't cut them off: the phone links in a tenth of a
// second, so with a 24/7 stream they only flashed by (user 2026-12-30: "it does not wait the few seconds for each").
// The update check runs behind them too, and a newer copy found by then is a third page (user 2026-12-30: "run the
// update check during the splash screen first two page and then another 3rd if there is an update").
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../update_check.dart';
import 'theme.dart';

class Splash extends StatefulWidget {
  const Splash({super.key, required this.child, this.each = const Duration(seconds: 3)});
  final Widget child;
  final Duration each;

  /// This phone is live: no logos now.
  static final aside = ValueNotifier<bool>(false);

  static const _slothbloom = AssetImage('assets/brand/splash-slothbloom.webp');
  static const _onDark = AssetImage('assets/brand/splash-sprigcast.webp');
  static const _onLight = AssetImage('assets/brand/splash-sprigcast-light.webp');

  /// Loads the logos before the first frame, so no page ever shows its words without its picture.
  static Future<void> ready() => Future.wait([
    for (final picture in const [_slothbloom, _onDark, _onLight]) _load(picture),
  ]);

  static Future<void> _load(AssetImage picture) {
    final done = Completer<void>();
    final stream = picture.resolve(ImageConfiguration.empty);
    late final ImageStreamListener listener;
    void end() {
      if (!done.isCompleted) done.complete();
      stream.removeListener(listener);
    }

    listener = ImageStreamListener((image, _) {
      image.dispose(); // the picture cache keeps its own
      end();
    }, onError: (_, _) => end());
    stream.addListener(listener);
    return done.future;
  }

  static _SplashState? _open;

  /// A newer copy, for the third page. Answers 'updating' or 'later', or null when the pages are gone or had to go.
  static Future<String?> update(UpdateOffer offer) async => _open?._take(offer);

  @override
  State<Splash> createState() => _SplashState();
}

enum _Page { slothbloom, sprigcast, update }

class _SplashState extends State<Splash> {
  _Page page = _Page.slothbloom;
  bool leaving = false, gone = false;
  Timer? _next;
  UpdateOffer? _offer;
  Completer<String?>? _said;

  @override
  void initState() {
    super.initState();
    Splash._open = this;
    Splash.aside.addListener(_aside);
    if (Splash.aside.value) {
      gone = true;
      return;
    }
    _next = Timer(widget.each, () {
      setState(() => page = _Page.sprigcast);
      _next = Timer(widget.each, _done);
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!gone) precacheImage(_sprigcast, context); // the second logo is ready when its turn comes
  }

  static AssetImage get _sprigcast => Canopy.dark ? Splash._onDark : Splash._onLight;

  void _aside() {
    if (Splash.aside.value) _leave();
  }

  Future<String?>? _take(UpdateOffer offer) {
    if (leaving || gone) return null;
    _offer = offer;
    return (_said = Completer()).future;
  }

  /// The logos had their time, or a tap skipped them: the update page if there's one, else the app.
  void _done() {
    if (_offer == null) return _leave();
    _next?.cancel();
    if (!mounted || leaving || gone || page == _Page.update) return;
    setState(() => page = _Page.update);
  }

  void _leave([String? said]) {
    _next?.cancel();
    if (!mounted || leaving || gone) return;
    _answer(said);
    // Calmer Motion: no fade
    setState(() => MediaQuery.maybeDisableAnimationsOf(context) == true ? gone = true : leaving = true);
  }

  void _answer(String? said) {
    if (_said?.isCompleted == false) _said!.complete(said);
  }

  @override
  void dispose() {
    _next?.cancel();
    _answer(null);
    if (Splash._open == this) Splash._open = null;
    Splash.aside.removeListener(_aside);
    super.dispose();
  }

  Widget _logo(BuildContext context, AssetImage picture, String name, String line) {
    final most = MediaQuery.sizeOf(context).shortestSide;
    final size = (most * 0.5).clamp(120.0, 260.0);
    return Center(
      key: ValueKey(name),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Image(image: picture, height: size, width: size, fit: BoxFit.contain, excludeFromSemantics: true),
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

  Widget _update() => SafeArea(
    key: const Key('updatePage'),
    child: Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 360),
          child: Material(
            type: MaterialType.transparency,
            child: UpdateAsk(offer: _offer!, page: true, onDone: _leave),
          ),
        ),
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final fade = Duration(milliseconds: MediaQuery.disableAnimationsOf(context) ? 0 : 300);
    return Stack(
      children: [
        // screen readers and focus wait too, so nothing behind the logos is read or pressed
        ExcludeSemantics(excluding: !leaving && !gone, child: widget.child),
        if (!gone)
          Positioned.fill(
            child: IgnorePointer(
              ignoring: leaving,
              child: AnimatedOpacity(
                opacity: leaving ? 0 : 1,
                duration: fade,
                onEnd: () => setState(() => gone = true),
                child: GestureDetector(
                  key: const Key('splash'),
                  behavior: HitTestBehavior.opaque,
                  onTap: page == _Page.update ? null : _done,
                  child: ColoredBox(
                    color: Canopy.bg,
                    child: AnimatedSwitcher(
                      duration: fade,
                      child: switch (page) {
                        _Page.slothbloom => _logo(
                          context,
                          Splash._slothbloom,
                          'SlothBloom',
                          t('Thoughtful software that grows with you.'),
                        ),
                        _Page.sprigcast => _logo(context, _sprigcast, 'SprigCast', t('One show, every shape.')),
                        _Page.update => _update(),
                      },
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
