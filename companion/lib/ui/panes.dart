// Two phone screens side by side, for tablets, open folds and iPhone Duo (user 2026-12-22). Each side
// is a phone of its own: pages and pop-ups open inside it, sized for it, while the other side stays in use. In Me, a
// row opens its page on the other side.
import 'dart:math' show min;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import 'theme.dart';

/// One side: its own pages and pop-ups, and its own size, so everything in it lays out as on a phone.
class Pane extends StatefulWidget {
  const Pane({super.key, required this.name, required this.child});

  /// What it shows. Another name closes whatever was open over the old one.
  final String name;
  final Widget child;

  @override
  State<Pane> createState() => _PaneState();
}

class _PaneState extends State<Pane> {
  final _nav = GlobalKey<NavigatorState>();

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final media = MediaQuery.of(context);
      return MediaQuery(
        data: media.copyWith(
          // the keyboard takes room from the page, it doesn't make this a smaller phone
          size: Size(box.maxWidth, box.maxHeight + MediaQueryData.fromView(View.of(context)).viewInsets.bottom),
          displayFeatures: const [],
        ),
        // Android's Back closes what's open in here first
        child: NavigatorPopHandler(
          onPopWithResult: (_) => _nav.currentState?.maybePop(),
          child: ClipRect(
            child: Navigator(
              key: _nav,
              pages: [_Still(key: ValueKey(widget.name), name: widget.name, child: widget.child)],
              onDidRemovePage: (_) {},
            ),
          ),
        ),
      );
    },
  );
}

/// A tab's page: it is just there, without sliding in.
class _Still extends Page<void> {
  const _Still({super.key, super.name, required this.child});
  final Widget child;

  @override
  Route<void> createRoute(BuildContext context) => PageRouteBuilder<void>(
    settings: this,
    transitionDuration: Duration.zero,
    reverseTransitionDuration: Duration.zero,
    // the settings are the newest page, so what's inside follows every change
    pageBuilder: (context, _, _) => (ModalRoute.of(context)!.settings as _Still).child,
  );
}

/// Where the streamer dragged the line between a tablet's two sides (user 2026-12-15: "can that side be resized to be
/// smaller so that chat can have more space?"): the left side's share of the width, kept on this device. Null = the
/// usual split; a double tap on the line puts it back.
class PaneSplit {
  PaneSplit._();
  static const _store = FlutterSecureStorage(), _key = 'split.tablet';
  static final left = ValueNotifier<double?>(null);

  static Future<void> load() async {
    final v = double.tryParse(await _store.read(key: _key).catchError((_) => null) ?? '');
    if (v != null && v > 0.1 && v < 0.9) left.value = v;
  }

  static void save() {
    final v = left.value;
    (v == null ? _store.delete(key: _key) : _store.write(key: _key, value: v.toStringAsFixed(3))).catchError((_) {});
  }
}

/// The two sides. An open fold has half each, so nothing sits on the fold; a tablet's line between them [drags], and
/// sideways its left side starts a little wider.
class SideBySide extends StatelessWidget {
  const SideBySide({super.key, this.hinge, this.drags = false, required this.left, required this.right});

  /// A real gap or a half-open fold between the sides, in screen points.
  final Rect? hinge;
  final bool drags;
  final Widget left, right;

  /// The narrowest a side gets, at the usual text size: a small phone.
  static const least = 320.0;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<double?>(
    valueListenable: PaneSplit.left,
    builder: (context, picked, _) => LayoutBuilder(
      builder: (context, box) {
        final gap = hinge?.width ?? 1;
        final all = box.maxWidth - gap;
        var wide = hinge?.left ?? all / 2;
        if (drags) {
          final edge = min(least * MediaQuery.textScalerOf(context).scale(1), all / 2);
          wide = (all * (picked ?? (box.maxWidth > box.maxHeight ? 0.54 : 0.5))).clamp(edge, all - edge);
        }
        return Stack(
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SizedBox(width: wide, child: left),
                Container(width: gap, color: hinge == null ? Canopy.edge : Canopy.chrome),
                Expanded(child: right),
              ],
            ),
            if (drags)
              Positioned(
                left: wide - _Grip.wide / 2,
                top: 0,
                bottom: 0,
                child: _Grip(
                  onDrag: (dx) => PaneSplit.left.value = ((wide + dx) / all).clamp(0.1, 0.9),
                  onDone: PaneSplit.save,
                  onReset: () {
                    PaneSplit.left.value = null;
                    PaneSplit.save();
                  },
                ),
              ),
          ],
        );
      },
    ),
  );
}

/// The line between the sides: drag it, double tap it to put it back; screen readers move it by steps.
class _Grip extends StatelessWidget {
  const _Grip({required this.onDrag, required this.onDone, required this.onReset});
  final void Function(double dx) onDrag;
  final VoidCallback onDone, onReset;

  /// Wide enough to catch a finger, within the sides' own margins.
  static const wide = 20.0;

  @override
  Widget build(BuildContext context) => Semantics(
    label: t('Resize Chat'),
    hint: t('Drag, or double tap to reset'),
    onIncrease: () {
      onDrag(-40);
      onDone();
    },
    onDecrease: () {
      onDrag(40);
      onDone();
    },
    child: MouseRegion(
      cursor: SystemMouseCursors.resizeColumn,
      child: GestureDetector(
        key: const Key('paneGrip'),
        behavior: HitTestBehavior.opaque,
        onHorizontalDragUpdate: (d) => onDrag(d.delta.dx),
        onHorizontalDragEnd: (_) => onDone(),
        onDoubleTap: onReset,
        child: SizedBox(
          width: wide,
          child: Center(
            child: Container(
              width: 6,
              height: 44,
              decoration: BoxDecoration(color: Canopy.muted, borderRadius: BorderRadius.circular(3)),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Over a list whose rows open their page on the other side (Me).
class OtherSide extends InheritedWidget {
  const OtherSide({super.key, required this.show, required this.showing, required super.child});
  final void Function(Widget page) show;

  /// The kind of page there now, so its row is lit.
  final Type showing;

  static OtherSide? of(BuildContext context) => context.getInheritedWidgetOfExactType<OtherSide>();

  /// Whether [page] is the one on the other side.
  static bool shows(BuildContext context, Type page) =>
      context.dependOnInheritedWidgetOfExactType<OtherSide>()?.showing == page;

  @override
  bool updateShouldNotify(OtherSide old) => old.showing != showing;
}
