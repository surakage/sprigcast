// The tabs: a bar along the bottom, or down the left side on a tablet and beside the sideways Deck. Home has all five;
// a phone with no PC has Home and Me.
import 'dart:math' show max;

import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// A tab: its number, its name and its icon.
typedef TabItem = (int, String, IconData);

/// The tabs down the left side.
class TabRail extends StatelessWidget {
  const TabRail({
    super.key,
    required this.tabs,
    required this.at,
    required this.onPick,
    this.big = false,
    this.keys = const {},
    this.dots = const {},
  });
  final List<TabItem> tabs;
  final int at;
  final ValueChanged<int> onPick;

  /// A tablet's: wider, with bigger icons.
  final bool big;
  static const bigWide = 92.0;

  /// Pip's tour points at one tab with these.
  final Map<int, Key> keys;

  /// Tabs with a pink dot: something is on there now.
  final Set<int> dots;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: big ? bigWide : 76,
      decoration: BoxDecoration(
        color: Canopy.chrome,
        border: Border(right: BorderSide(color: Canopy.edge)),
      ),
      child: SafeArea(
        right: false,
        top: false,
        // a tablet's sit in the middle, in reach of the thumb holding it
        child: Align(
          alignment: big ? Alignment.center : Alignment.topCenter,
          child: SingleChildScrollView(
            padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 6),
            child: Column(
              children: [
                for (final (i, name, icon) in tabs)
                  Semantics(
                    button: true,
                    selected: i == at,
                    label: name,
                    excludeSemantics: true,
                    child: GestureDetector(
                      key: keys[i],
                      behavior: HitTestBehavior.opaque,
                      onTap: () => onPick(i),
                      child: Container(
                        width: double.infinity,
                        margin: const EdgeInsets.symmetric(vertical: 2),
                        padding: EdgeInsets.symmetric(vertical: big ? 10 : 5),
                        decoration: BoxDecoration(
                          color: i == at ? Canopy.pick : Colors.transparent,
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Column(
                          children: [
                            _Dotted(
                              on: dots.contains(i),
                              picked: i == at,
                              child: Icon(icon, size: big ? 26 : 20, color: i == at ? Canopy.pickText : Canopy.text),
                            ),
                            if (big) const SizedBox(height: 3),
                            FittedBox(
                              fit: BoxFit.scaleDown,
                              child: Text(
                                name,
                                maxLines: 1,
                                style: TextStyle(
                                  fontSize: big ? 13 : 11,
                                  fontWeight: FontWeight.w800,
                                  color: i == at ? Canopy.pickText : Canopy.text,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The tabs along the bottom: under the whole screen on a phone, under the left pane when wide.
class BottomTabs extends StatelessWidget {
  const BottomTabs({
    super.key,
    required this.tabs,
    required this.at,
    required this.onPick,
    this.short = false,
    this.keys = const {},
    this.dots = const {},
  });
  final List<TabItem> tabs;
  final int at;
  final ValueChanged<int> onPick;

  /// A very short screen: icons only.
  final bool short;

  /// Pip's tour points at one tab with these.
  final Map<int, Key> keys;

  /// Tabs with a pink dot: something is on there now.
  final Set<int> dots;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: Canopy.chrome,
        border: Border(top: BorderSide(color: Canopy.edge)),
      ),
      // No SafeArea here: its full home-indicator inset (34 pt on Face ID iPhones) left a big gap under the labels.
      // Tab bars sit partly in that inset, like iOS's own; phones without one keep the usual padding.
      child: Builder(
        builder: (context) {
          final inset = MediaQuery.viewPaddingOf(context).bottom;
          final apple = Theme.of(context).platform == TargetPlatform.iOS;
          // iPhone: into the home-indicator inset like iOS's own tab bars. Android: just above the gesture bar.
          final below = inset <= 0 ? (short ? 4.0 : 8.0) : (apple ? max(inset - 18, 6.0) : inset + 4);
          return Padding(
            padding: short ? EdgeInsets.fromLTRB(6, 4, 6, below) : EdgeInsets.fromLTRB(8, 8, 8, below),
            child: Center(
              heightFactor: 1,
              child: ConstrainedBox(
                // two tabs on a wide screen stay tab-sized
                constraints: BoxConstraints(maxWidth: tabs.length * 180),
                child: Row(
                  children: [
                    for (final (i, name, icon) in tabs)
                      Expanded(
                        child: Semantics(
                          button: true,
                          selected: i == at,
                          child: GestureDetector(
                            key: keys[i],
                            behavior: HitTestBehavior.opaque,
                            onTap: () => onPick(i),
                            child: Container(
                              padding: EdgeInsets.symmetric(vertical: short ? 4 : 6),
                              decoration: BoxDecoration(
                                color: i == at ? Canopy.pick : Colors.transparent,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  _Dotted(
                                    on: dots.contains(i),
                                    picked: i == at,
                                    child: Icon(
                                      icon,
                                      size: short ? 22 : 24,
                                      color: i == at ? Canopy.pickText : Canopy.text,
                                      semanticLabel: short ? name : null,
                                    ),
                                  ),
                                  if (!short) ...[
                                    SizedBox(height: 2),
                                    Padding(
                                      padding: const EdgeInsets.symmetric(horizontal: 4), // off the picked tab's edges
                                      child: FittedBox(
                                        fit: BoxFit.scaleDown, // a long word (Compartir) gets smaller, never two lines
                                        child: Text(
                                          name,
                                          maxLines: 1,
                                          style: TextStyle(
                                            fontSize: 13,
                                            fontWeight: FontWeight.w800,
                                            color: i == at ? Canopy.pickText : Canopy.text,
                                          ),
                                        ),
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }
}

/// A tab's icon, with a pink dot when something is on there now.
class _Dotted extends StatelessWidget {
  const _Dotted({required this.on, required this.picked, required this.child});
  final bool on, picked;
  final Widget child;

  @override
  Widget build(BuildContext context) => !on
      ? child
      : Stack(
          clipBehavior: Clip.none,
          children: [
            child,
            Positioned(
              top: -2,
              right: -6,
              child: Container(
                width: 11,
                height: 11,
                decoration: BoxDecoration(
                  color: Canopy.live,
                  shape: BoxShape.circle,
                  border: Border.all(color: picked ? Canopy.pick : Canopy.chrome, width: 1.5),
                ),
              ),
            ),
          ],
        );
}
