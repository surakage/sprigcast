// Two phone screens side by side, for an open fold or iPhone Duo (user 2026-12-22: "folds and duo adjust"). Each side
// is a phone of its own: pages and pop-ups open inside it, sized for it, while the other side stays in use. In Me, a
// row opens its page on the other side.
import 'package:material_ui/material_ui.dart';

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

/// The two sides, half each: nothing sits on the fold.
class SideBySide extends StatelessWidget {
  const SideBySide({super.key, this.hinge, required this.left, required this.right});

  /// A real gap or a half-open fold between the sides, in screen points.
  final Rect? hinge;
  final Widget left, right;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final gap = hinge?.width ?? 1;
      return Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(width: hinge?.left ?? (box.maxWidth - gap) / 2, child: left),
          Container(width: gap, color: hinge == null ? Canopy.edge : Canopy.chrome),
          Expanded(child: right),
        ],
      );
    },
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
