import 'dart:ui' show DisplayFeature, DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/services.dart' show DeviceOrientation, MethodCall, MethodChannel, SystemChrome;
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform;
import 'package:flutter/widgets.dart';

import '../i18n.dart';

/// What kind of screen the app has right now (user 2026-12-15: "make sure they pick up what formfactor and adjust to
/// that seamlessly so tablet looks like it was built for that, phone, foldables etc"). Worked out live from the
/// window, never from a model list or the platform: a foldable that opens, a tablet in split screen or an iPad in
/// Slide Over gets the layout for the room it really has, and every page rebuilds on the change.
enum FormFactor {
  /// A phone, a closed foldable's cover screen, or a narrow split-screen window: one page, tabs at the bottom.
  phone,

  /// An open book-style foldable, an open iPhone Duo included. Half open, its hinge splits left from right (two panes,
  /// one each side); flat, it is the phone's page with more room (user 2026-12-22: "folds and duo adjust").
  foldOpen,

  /// A flip or foldable half open on a table: the fold splits top from bottom (picture above, controls below).
  tabletop,

  /// An iPad or an Android tablet (shortest side 600 points or more, and no fold): side rail, panes side by side, readable line widths.
  tablet,
}

/// Points on the shortest side from which a screen counts as a tablet (Material's medium window class).
const tabletFrom = 600.0;

/// The kind of screen [media] is, and where a fold splits it.
class FormOf {
  const FormOf(this.kind, {this.hinge, this.fold});
  final FormFactor kind;

  /// A vertical hinge or fold (left | right), in screen points.
  final Rect? hinge;

  /// A horizontal fold (top / bottom) while half open, in screen points.
  final Rect? fold;

  bool get tablet => kind == FormFactor.tablet;
  bool get tabletop => kind == FormFactor.tabletop;
  bool get foldOpen => kind == FormFactor.foldOpen;

  /// Room enough for panes side by side.
  bool get roomy => kind == FormFactor.tablet || kind == FormFactor.foldOpen;

  static FormOf of(MediaQueryData media) {
    final size = media.size;
    Rect? hinge, fold;
    for (final f in media.displayFeatures) {
      if (f.type == DisplayFeatureType.cutout) continue;
      final b = f.bounds;
      final real =
          f.type == DisplayFeatureType.hinge || f.state == DisplayFeatureState.postureHalfOpened || b.width > 0;
      if (!real) continue;
      if (b.height >= size.height * 0.9 && b.left > size.width * 0.2 && b.right < size.width * 0.8) hinge = b;
      // a fold across the screen counts only while half open (flat open is one big screen)
      if (b.width >= size.width * 0.9 &&
          b.top > size.height * 0.25 &&
          b.bottom < size.height * 0.75 &&
          f.state == DisplayFeatureState.postureHalfOpened) {
        fold = b;
      }
    }
    if (fold != null) return FormOf(FormFactor.tabletop, fold: fold);
    if (hinge != null) return FormOf(FormFactor.foldOpen, hinge: hinge);
    if (size.shortestSide >= tabletFrom) {
      return FormOf(folds(media.displayFeatures) ? FormFactor.foldOpen : FormFactor.tablet);
    }
    return const FormOf(FormFactor.phone);
  }
}

/// iPhone and iPad only: whether this is an iPad, as iOS says (an open iPhone Duo is as big as a small tablet). Null:
/// not known, so a screen that big counts as an iPad.
bool? isPad;

/// The fold of an open iPhone Duo, which Flutter doesn't tell about; null on every other iPhone and iPad.
final duoFold = ValueNotifier<DisplayFeature?>(null);

bool _listening = false;

/// What iOS says by itself. The PC link listens on the same channel for the battery, and passes the rest on here.
Future<void> deviceCalls(MethodCall call) async {
  if (call.method == 'fold') duoFold.value = readFold(call.arguments);
}

/// Asks iOS, before the first page and each time the app comes back (its window may not be there yet the first time).
Future<void> loadDevice() async {
  if (defaultTargetPlatform != TargetPlatform.iOS) return;
  const device = MethodChannel('sprigcast/device');
  if (!_listening) device.setMethodCallHandler(deviceCalls);
  _listening = true;
  try {
    isPad = await device.invokeMethod<bool>('isPad');
    duoFold.value = readFold(await device.invokeMethod<Object?>('fold'));
  } catch (_) {} // an app without these: a big screen counts as an iPad
}

/// iOS's {x, y, width, height, active}. While flat only the middle line counts, so both sides meet there; half
/// closed, nothing goes in the whole band.
@visibleForTesting
DisplayFeature? readFold(Object? said) {
  if (said is! Map) return null;
  double at(String k) => (said[k] as num?)?.toDouble() ?? 0;
  final band = Rect.fromLTWH(at('x'), at('y'), at('width'), at('height'));
  if (band.isEmpty) return null;
  final half = said['active'] == true;
  final line = band.width > band.height
      ? Rect.fromLTWH(band.left, band.center.dy, band.width, 0)
      : Rect.fromLTWH(band.center.dx, band.top, 0, band.height);
  return DisplayFeature(
    bounds: half ? band : line,
    type: DisplayFeatureType.fold,
    state: half ? DisplayFeatureState.postureHalfOpened : DisplayFeatureState.postureFlat,
  );
}

/// Puts [duoFold] where every layout looks for a fold.
class WithDuoFold extends StatelessWidget {
  const WithDuoFold({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
    valueListenable: duoFold,
    builder: (context, fold, child) {
      if (fold == null) return child!;
      final media = MediaQuery.of(context);
      return MediaQuery(
        data: media.copyWith(displayFeatures: [...media.displayFeatures, fold]),
        child: child!,
      );
    },
    child: child,
  );
}

/// A device that folds, however flat it lies now: Android names the fold; on iOS it is any big screen but an iPad's.
bool folds(Iterable<DisplayFeature> features) =>
    duoFold.value != null ||
    defaultTargetPlatform == TargetPlatform.iOS && isPad == false ||
    features.any((f) => f.type == DisplayFeatureType.fold || f.type == DisplayFeatureType.hinge);

/// Whether this is an iPad or an Android tablet, and not an open foldable.
bool tabletScreen() => bigScreen() && !folds(WidgetsBinding.instance.platformDispatcher.views.first.displayFeatures);

/// Whether the whole screen (not just this window) is tablet-sized right now.
bool bigScreen() {
  final views = WidgetsBinding.instance.platformDispatcher.views;
  if (views.isEmpty) return false;
  final v = views.first;
  final size = v.physicalSize / v.devicePixelRatio;
  return size.shortestSide >= tabletFrom;
}

/// What the app calls the device it runs on: "This iPad" on an iPad, "This Tablet" on an Android tablet, else
/// "This Phone" (Hawthorn 2026-12-15: an iPad said "This Phone").
String thisDevice() {
  if (!tabletScreen()) return t('This Phone');
  return defaultTargetPlatform == TargetPlatform.iOS ? t('This iPad') : t('This Tablet');
}

/// The same words for what the app runs on: a phone, an iPad or an Android tablet.
String onDevice(String phone, {required String ipad, required String tablet}) {
  if (!tabletScreen()) return phone;
  return defaultTargetPlatform == TargetPlatform.iOS ? ipad : tablet;
}

/// "This Phone Only": the stream runs on this device with no PC.
String thisDeviceOnly() {
  if (!tabletScreen()) return t('This Phone Only');
  return defaultTargetPlatform == TargetPlatform.iOS ? t('This iPad Only') : t('This Tablet Only');
}

/// The app's resting turns: upright only on a phone (user 2026-12-10: only the Deck turns), every way on a tablet
/// or an open foldable (user 2026-12-15: "we will do both landscape and portrait but in portrait make nothing
/// overlap"). Pages that turn on their own (Deck, Go Live) call this when they let go.
void restOrientation() {
  SystemChrome.setPreferredOrientations(
    bigScreen() ? const <DeviceOrientation>[] : const [DeviceOrientation.portraitUp],
  );
}

/// Keeps [restOrientation] right while the screen changes (a foldable opens or closes) unless a page holds its own.
class FormWatcher extends StatefulWidget {
  const FormWatcher({super.key, required this.child});
  final Widget child;

  /// Pages that set their own turns (Deck, Go Live) count themselves here while they are open.
  static int holds = 0;

  @override
  State<FormWatcher> createState() => _FormWatcherState();
}

class _FormWatcherState extends State<FormWatcher> with WidgetsBindingObserver {
  bool? _big;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _check();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeMetrics() => _check();

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) loadDevice();
  }

  void _check() {
    final big = bigScreen();
    if (big == _big) return;
    _big = big;
    if (FormWatcher.holds == 0) restOrientation();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

/// [child] no wider than [most] points, centred: lines of text and forms keep a readable width on a tablet.
class Readable extends StatelessWidget {
  const Readable({super.key, required this.child, this.most = 640});
  final Widget child;
  final double most;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.topCenter,
    child: ConstrainedBox(
      constraints: BoxConstraints(maxWidth: most),
      child: child,
    ),
  );
}

/// [base] with more room at the sides on a wide screen, so a list's cards keep a readable width ([most] points).
EdgeInsets readablePadding(BuildContext context, EdgeInsets base, {double most = 680, double? width}) {
  width ??= MediaQuery.sizeOf(context).width;
  final extra = (width - most - base.horizontal) / 2;
  return extra <= 0 ? base : base.copyWith(left: base.left + extra, right: base.right + extra);
}
