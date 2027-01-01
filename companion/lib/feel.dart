// How the app feels on this phone (Me > Look): text size, calmer motion, buzz on taps, and while live the screen
// kept on and dimmed after a minute. Kept on the phone.
import 'dart:async';

import 'package:flutter/services.dart' show HapticFeedback;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wakelock_plus/wakelock_plus.dart';

/// Every tap's buzz goes through here, so Buzz On Taps turns all of them off.
class Buzz {
  Buzz._();
  static Future<void> _go(Future<void> Function() f) => feel.buzz ? f() : Future.value();
  static Future<void> selectionClick() => _go(HapticFeedback.selectionClick);
  static Future<void> lightImpact() => _go(HapticFeedback.lightImpact);
  static Future<void> mediumImpact() => _go(HapticFeedback.mediumImpact);
  static Future<void> heavyImpact() => _go(HapticFeedback.heavyImpact);
}

class Feel extends ChangeNotifier {
  static const _s = FlutterSecureStorage();

  /// Null: the phone's own text size; else this many times the usual size.
  double? textSize;
  bool calm = false, buzz = true, keepOn = true, dim = false;

  /// Live controls on the lock screen (lib/live_card.dart).
  bool lockCard = true;

  /// Tell me when a new copy is out (Me > Updates).
  bool tellUpdates = true;

  Future<void> load() async {
    try {
      // all asked at once: the first screen waits for these
      final [text, calmer, buzzes, keeps, dims, card, updates] = await Future.wait([
        for (final k in const ['text', 'calm', 'buzz', 'keepOn', 'dim', 'lockCard', 'updates']) _s.read(key: 'feel.$k'),
      ]);
      textSize = double.tryParse(text ?? '');
      calm = calmer == 'on';
      buzz = buzzes != 'off';
      keepOn = keeps != 'off';
      // off unless asked for: the screen keeps the streamer's own brightness while live (user 2027-01-01, S26: "the
      // screen darkens on its own")
      dim = dims == 'on';
      lockCard = card != 'off';
      tellUpdates = updates != 'off';
    } catch (_) {} // storage not answering: the usual feel
    notifyListeners();
  }

  void set({
    double? Function()? textSize,
    bool? calm,
    bool? buzz,
    bool? keepOn,
    bool? dim,
    bool? lockCard,
    bool? tellUpdates,
  }) {
    if (textSize != null) _keep('text', (this.textSize = textSize())?.toString());
    if (calm != null) _keep('calm', (this.calm = calm) ? 'on' : null);
    if (buzz != null) _keep('buzz', (this.buzz = buzz) ? null : 'off');
    if (keepOn != null) _keep('keepOn', (this.keepOn = keepOn) ? null : 'off');
    if (dim != null) _keep('dim', (this.dim = dim) ? 'on' : null);
    if (lockCard != null) _keep('lockCard', (this.lockCard = lockCard) ? null : 'off');
    if (tellUpdates != null) _keep('updates', (this.tellUpdates = tellUpdates) ? null : 'off');
    KeepAwake.settle();
    notifyListeners();
  }

  static void _keep(String key, String? value) =>
      (value == null ? _s.delete(key: 'feel.$key') : _s.write(key: 'feel.$key', value: value)).catchError((_) {});
}

final feel = Feel();

/// Who needs the screen on. A camera or screen sent to the PC or a friend always does (a locked phone stops its
/// camera); going live, from the PC ([live]) or from this phone ([phoneLive]), follows Keep Screen On.
class KeepAwake {
  KeepAwake._();
  static final Set<String> _want = {};
  static bool _on = false;
  static const live = 'live', phoneLive = 'phoneLive', camera = 'slotfalse';

  /// Something runs that needs the phone: live, a share, or a friend's call.
  static bool get busy => _want.isNotEmpty;

  /// Live now, or the camera is shared (often for hours on a stand), so the app may dim after a minute. Never while the phone's own screen is what viewers see.
  static final dims = ValueNotifier(false);
  static bool _screen = false;

  static void want(String who, bool on, {bool screen = false}) {
    if (who == phoneLive || who == 'slottrue') _screen = on && (screen || who == 'slottrue');
    if (on ? _want.add(who) : _want.remove(who)) settle();
    dims.value = !_screen && (_want.contains(live) || _want.contains(phoneLive) || _want.contains(camera));
  }

  static void settle() {
    final on = _want.any((w) => feel.keepOn || (w != live && w != phoneLive));
    if (on == _on) return;
    _on = on;
    (on ? WakelockPlus.enable() : WakelockPlus.disable()).catchError((_) {});
  }

  @visibleForTesting
  static void reset() {
    _want.clear();
    _on = false;
    dims.value = _screen = false;
  }
}

/// Dims the app a minute after the last touch while [live] says so; the first tap only wakes it (it presses nothing).
/// Dark enough to save an OLED's battery, light enough to still read the timer and chat.
class DimWhenIdle extends StatefulWidget {
  const DimWhenIdle({super.key, required this.live, required this.child, this.after = const Duration(minutes: 1)});
  final bool live;
  final Duration after;
  final Widget child;

  @override
  State<DimWhenIdle> createState() => _DimWhenIdleState();
}

class _DimWhenIdleState extends State<DimWhenIdle> {
  Timer? _timer;
  bool _dim = false;

  bool get _wanted => widget.live && feel.dim;

  @override
  void initState() {
    super.initState();
    feel.addListener(_settle);
    _settle();
  }

  @override
  void didUpdateWidget(DimWhenIdle old) {
    super.didUpdateWidget(old);
    if (old.live != widget.live) _settle();
  }

  @override
  void dispose() {
    feel.removeListener(_settle);
    _timer?.cancel();
    super.dispose();
  }

  void _settle() {
    _timer?.cancel();
    _timer = _wanted
        ? Timer(widget.after, () {
            if (mounted) setState(() => _dim = true);
          })
        : null;
    if (_dim) {
      _dim = false;
      // also called while a parent builds: the change shows with the next frame, asked for here (nothing else may be
      // drawing, and the screen stayed dark until something did)
      WidgetsBinding.instance
        ..addPostFrameCallback((_) {
          if (mounted) setState(() {});
        })
        ..ensureVisualUpdate();
    }
  }

  @override
  Widget build(BuildContext context) => Listener(
    behavior: HitTestBehavior.translucent,
    onPointerDown: (_) {
      if (_wanted && !_dim) _settle();
    },
    child: Stack(
      children: [
        widget.child,
        if (_dim)
          Positioned.fill(
            // any touch wakes it: a swipe or a hold too, not only a tap
            child: Listener(
              key: const Key('dimmed'),
              behavior: HitTestBehavior.opaque,
              onPointerDown: (_) => _settle(),
              child: const ColoredBox(color: Color(0xB8000000)),
            ),
          ),
      ],
    ),
  );
}
