// Icon-first buttons for the phone app (user 2026-12-12: "icons instead of text, button style follow SprigCast
// color code"). One colour, one job, from Canopy's job colours; pink only for On Air.
//
// ActionDisc: a round raised button with its icon and a short label under it. Depth comes from a lit middle that
// darkens toward the edge and one soft shadow under it (cheap: no blur layers, no animation).
import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// The fill for a raised disc: lit in the middle, a little darker toward every edge (the main app's pearl_fill).
Gradient raisedFill(Color c) => RadialGradient(
  center: const Alignment(-0.25, -0.35),
  radius: 0.95,
  colors: [Color.lerp(c, Colors.white, 0.18)!, c, Color.lerp(c, Colors.black, 0.18)!],
  stops: const [0, 0.6, 1],
);

class ActionDisc extends StatelessWidget {
  const ActionDisc({
    super.key,
    required this.icon,
    required this.label,
    required this.color,
    required this.onTap,
    this.iconColor,
    this.size = 58,
    this.on = false,
    this.picked = false,
    this.showLabel = true,
    this.labelColor,
    this.ring,
  });

  /// A pearl disc with a dark icon (Go Live, Record: like the main app's header bubbles).
  const ActionDisc.pearl({
    super.key,
    required this.icon,
    required this.label,
    required this.onTap,
    this.iconColor = Canopy.pearlText,
    this.size = 58,
    this.on = false,
    this.picked = false,
    this.showLabel = true,
    this.labelColor,
    this.ring,
  }) : color = Canopy.pearl;

  final IconData icon;
  final String label;
  final Color color;
  final Color? iconColor;
  final VoidCallback? onTap;
  final double size;

  /// On air / switched on: a pink ring (only On Air is pink).
  final bool on;

  /// Picked from a set (what the stream shows): the silver "where you are" ring, never pink.
  final bool picked;
  final bool showLabel;

  /// Words under the disc (white over a camera picture; else the look's text colour).
  final Color? labelColor;

  /// The disc's edge: red on a muted mic, like Home's mutes.
  final Color? ring;

  @override
  Widget build(BuildContext context) {
    final off = onTap == null;
    final ink = iconColor ?? Colors.white;
    final disc = Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: raisedFill(color),
        border: Border.all(
          color: on
              ? Canopy.live
              : picked
              ? Canopy.pickRing
              : ring ?? Color.lerp(color, Colors.black, 0.32)!,
          width: on || picked
              ? 3.5
              : ring != null
              ? 2.5
              : 1.5,
        ),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: Canopy.dark ? 0.45 : 0.22),
            blurRadius: 4,
            offset: const Offset(0, 2),
          ),
        ],
      ),
      child: Icon(icon, size: size * 0.46, color: ink),
    );
    return Semantics(
      button: true,
      selected: picked,
      enabled: !off,
      label: label,
      excludeSemantics: true,
      child: Tooltip(
        message: label,
        child: Opacity(
          opacity: off ? 0.5 : 1,
          child: InkWell(
            customBorder: const StadiumBorder(),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 4),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  disc,
                  if (showLabel) ...[
                    const SizedBox(height: 6),
                    ConstrainedBox(
                      constraints: BoxConstraints(maxWidth: size + 30),
                      // a longer word (Spanish, French) gets a little smaller on a small phone, never cut
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          label,
                          maxLines: 1,
                          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: labelColor ?? Canopy.text),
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
    );
  }
}

/// A picker made of icons (Both / Horizontal / Vertical, Camera / Screen): the picked one is the silver "where you
/// are", each with a tooltip and a screen-reader name.
class IconPick<T> extends StatelessWidget {
  const IconPick({super.key, required this.items, required this.value, required this.onPick, this.words = true});
  final List<(T, IconData, String)> items;
  final T value;
  final ValueChanged<T> onPick;

  /// Short words beside each icon (off = icons only). When they don't all fit, only the picked one keeps its word:
  /// an icon says more than half a word.
  final bool words;

  static const _word = TextStyle(fontWeight: FontWeight.w800, fontSize: 14);

  bool _fits(BuildContext context, double width) {
    final each = (width - 11) / items.length - 3 - 21 - 6; // the edges, then the pick's own edge, icon and gap
    final style = DefaultTextStyle.of(context).style.merge(_word);
    for (final (_, _, name) in items) {
      final text = TextPainter(
        text: TextSpan(text: name, style: style),
        textDirection: TextDirection.ltr,
        textScaler: MediaQuery.textScalerOf(context),
        maxLines: 1,
      )..layout();
      final fits = text.width <= each;
      text.dispose();
      if (!fits) return false;
    }
    return true;
  }

  @override
  Widget build(BuildContext context) => words
      ? LayoutBuilder(builder: (context, box) => _row(context, all: _fits(context, box.maxWidth)))
      : _row(context, all: false);

  Widget _row(BuildContext context, {required bool all}) {
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: Canopy.dark ? Canopy.bg : Canopy.panel,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Row(
        children: [
          for (final (v, icon, name) in items)
            Expanded(
              flex: words && !all && v == value ? 3 : 1,
              child: Semantics(
                button: true,
                selected: v == value,
                label: name,
                excludeSemantics: true,
                child: Tooltip(
                  message: name,
                  child: GestureDetector(
                    onTap: () => onPick(v),
                    child: Container(
                      height: 42,
                      decoration: v == value
                          ? BoxDecoration(
                              color: Canopy.pick,
                              borderRadius: BorderRadius.circular(999),
                              border: Border.all(color: Canopy.pickEdge, width: 1.5),
                            )
                          : null,
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(icon, size: 21, color: v == value ? Canopy.pickText : Canopy.bright),
                          if (all || (words && v == value)) ...[
                            const SizedBox(width: 6),
                            Flexible(
                              child: Text(
                                name,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: _word.copyWith(color: v == value ? Canopy.pickText : Canopy.bright),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// A row of discs sharing the width evenly, so five fit on a 320-wide phone.
class DiscRow extends StatelessWidget {
  const DiscRow({super.key, required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [for (final c in children) Expanded(child: Center(child: c))],
  );
}
