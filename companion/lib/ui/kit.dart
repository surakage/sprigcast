// The phone's shared pieces (Petal phone v2, user 2026-12-22): one job per screen, evenly spaced, nothing clipped and
// no empty space. Flat panes split by thin lines, and raised buttons (Petal phone v3, user 2026-12-24).
import 'dart:math';

import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import 'panes.dart';
import 'raised.dart';
import 'theme.dart';

/// A 320 x 568 phone (or bigger text): smaller tiles, one-line rows, sub-lines left out.
bool small(BuildContext context) {
  final size = MediaQuery.sizeOf(context);
  // one side of an open iPhone Duo is narrow but tall: room enough for every line at the usual text size
  final tall = size.height >= 760 && size.width >= 326 && MediaQuery.textScalerOf(context).scale(1) <= 1.07;
  return size.height < 640 || snug(context) && !tall;
}

/// The coloured square with an icon in front of a row: one colour per job, with a darker edge like every tile.
class KitTile extends StatelessWidget {
  const KitTile(this.icon, this.color, {super.key, this.size = 38});
  final IconData icon;
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      gradient: LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [Color.lerp(color, Colors.white, 0.14)!, color],
      ),
      borderRadius: BorderRadius.circular(size * 0.29),
      border: Border.all(color: Color.lerp(color, Colors.black, 0.35)!, width: 1.5),
    ),
    child: Icon(
      icon,
      size: size * 0.56,
      color: ThemeData.estimateBrightnessForColor(color) == Brightness.light && color.computeLuminance() > 0.42
          ? const Color(0xFF14201A)
          : Colors.white,
    ),
  );
}

/// A place's own logo, square with round corners.
class PlaceLogo extends StatelessWidget {
  const PlaceLogo(this.place, {super.key, this.size = 38});
  final String place;
  final double size;

  @override
  Widget build(BuildContext context) => const {'twitch', 'youtube', 'kick', 'tiktok'}.contains(place)
      ? ClipRRect(
          borderRadius: BorderRadius.circular(size * 0.26),
          child: Image.asset('assets/brand/$place.png', width: size, height: size),
        )
      : KitTile(Icons.link_rounded, Canopy.apply.edge, size: size);
}

/// How far a page's or a sheet's content stands in from its edges; [Bleed] goes back out over it.
class PaneSide extends InheritedWidget {
  const PaneSide({super.key, required this.side, required super.child});
  final double side;

  static double of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<PaneSide>()?.side ?? 0;

  @override
  bool updateShouldNotify(PaneSide old) => old.side != side;
}

/// Reaches from edge to edge of its page or sheet: rows, title bars, the line under a header.
class Bleed extends StatelessWidget {
  const Bleed({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => _Bleed(side: PaneSide.of(context), child: child);
}

class _Bleed extends SingleChildRenderObjectWidget {
  const _Bleed({required this.side, required super.child});
  final double side;

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderBleed(side);

  @override
  void updateRenderObject(BuildContext context, _RenderBleed renderObject) => renderObject.side = side;
}

class _RenderBleed extends RenderShiftedBox {
  _RenderBleed(this._side) : super(null);
  double _side;
  set side(double v) {
    if (v == _side) return;
    _side = v;
    markNeedsLayout();
  }

  BoxConstraints _wider(BoxConstraints c) => c.hasBoundedWidth
      ? BoxConstraints(
          minWidth: c.maxWidth + _side * 2,
          maxWidth: c.maxWidth + _side * 2,
          minHeight: c.minHeight,
          maxHeight: c.maxHeight,
        )
      : c;

  @override
  double computeMinIntrinsicHeight(double width) => child?.getMinIntrinsicHeight(width + _side * 2) ?? 0;

  @override
  double computeMaxIntrinsicHeight(double width) => child?.getMaxIntrinsicHeight(width + _side * 2) ?? 0;

  @override
  Size computeDryLayout(BoxConstraints constraints) {
    final size = child?.getDryLayout(_wider(constraints)) ?? Size.zero;
    return Size(constraints.hasBoundedWidth ? constraints.maxWidth : size.width, size.height);
  }

  @override
  void performLayout() {
    child!.layout(_wider(constraints), parentUsesSize: true);
    size = Size(constraints.hasBoundedWidth ? constraints.maxWidth : child!.size.width, child!.size.height);
    (child!.parentData! as BoxParentData).offset = Offset(constraints.hasBoundedWidth ? -_side : 0, 0);
  }
}

/// How tall every page's header is at least, so the lines under two of them side by side meet (small phones: as low
/// as their words).
BoxConstraints headHigh(BuildContext context) => BoxConstraints(minHeight: small(context) ? 0 : 70);

/// A page: its content spread evenly over the height; when it doesn't fit (bigger text) it scrolls instead.
class EvenPage extends StatelessWidget {
  const EvenPage({
    super.key,
    required this.children,
    this.head,
    this.padding,
    this.spread,
    this.bottom,
    this.rows,
    this.gap = 12,
    this.fromTop = false,
  });
  final List<Widget> children;

  /// The page's own header: stays at the top, a line from edge to edge under it.
  final Widget? head;

  /// The page's main button: always in thumb reach, whatever scrolls above it.
  final Widget? bottom;
  final EdgeInsets? padding;

  /// How the space left over is shared out: the same everywhere, or between the parts on small phones.
  final MainAxisAlignment? spread;

  /// The least height of the rows on this page, where the usual one leaves holes (or doesn't fit).
  final double? rows;

  /// The least space between the parts (small phones: 8).
  final double gap;

  /// On a tablet, either way up: the parts start at the top, 32 apart, the button right after them, and what's left stays
  /// at the bottom (Petal, 3247 on the iPad: the gaps had grown bigger than the parts).
  final bool fromTop;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final screen = MediaQuery.sizeOf(context);
    final top = fromTop && onTablet(context);
    final bottom = top ? null : this.bottom;
    final children = [...this.children, if (top && this.bottom != null) this.bottom!];
    final side = screen.height >= upright && screen.width < 600;
    final pad = padding ?? EdgeInsets.fromLTRB(tight ? 14 : 18, tight ? 10 : 14, tight ? 14 : 18, 16);
    final page = PaneSide(
      side: pad.left,
      child: RowsAtLeast(
        least: rows,
        child: LayoutBuilder(
          builder: (context, box) => SingleChildScrollView(
            padding: bottom == null ? pad : pad.copyWith(bottom: tight ? 6 : 10),
            child: Center(
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  maxWidth: widest,
                  minHeight: box.maxHeight.isFinite
                      ? (box.maxHeight - pad.top - (bottom == null ? pad.bottom : (tight ? 6 : 10))).clamp(
                          0,
                          double.infinity,
                        )
                      : 0,
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  mainAxisAlignment:
                      (top ? MainAxisAlignment.start : spread) ??
                      (side
                          ? MainAxisAlignment.start
                          : tight
                          ? MainAxisAlignment.spaceBetween
                          : MainAxisAlignment.spaceEvenly),
                  children: [
                    for (final (i, c) in children.indexed) ...[
                      if (i > 0)
                        SizedBox(
                          height: top
                              ? 32
                              : side
                              ? 24
                              : (tight ? (gap < 8 ? gap : 8) : gap),
                        ),
                      c,
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
    if (bottom == null && head == null) return _Grown(child: page);
    return _Grown(
      child: Column(
        children: [
          if (head != null)
            Container(
              constraints: headHigh(context),
              alignment: small(context) ? null : Alignment.center,
              padding: EdgeInsets.fromLTRB(pad.left, tight ? 6 : 10, pad.right, tight ? 6 : 10),
              decoration: BoxDecoration(
                border: Border(bottom: BorderSide(color: Canopy.edge)),
              ),
              child: head,
            ),
          Expanded(child: bottom == null ? page : MoreBelow(child: page)),
          if (bottom != null)
            Padding(
              padding: EdgeInsets.fromLTRB(pad.left, 0, pad.right, pad.bottom),
              child: Center(
                heightFactor: 1,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: widest),
                  child: bottom,
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// A list that goes on under what is pinned below it: its last row fades out there, and only while there is more.
/// Scrolled down, its top edge fades too, so a row never looks cut under what is pinned above (Petal).
class MoreBelow extends StatefulWidget {
  const MoreBelow({super.key, required this.child});
  final Widget child;

  @override
  State<MoreBelow> createState() => _MoreBelowState();
}

class _MoreBelowState extends State<MoreBelow> {
  bool _more = false, _above = false;

  bool _look(ScrollMetrics m) {
    final more = m.axis == Axis.vertical && m.extentAfter > 2, above = m.axis == Axis.vertical && m.extentBefore > 2;
    // (told while the list is being laid out: drawn with the next frame)
    if (more != _more || above != _above) {
      _more = more;
      _above = above;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) setState(() {});
      });
    }
    return false;
  }

  @override
  Widget build(BuildContext context) => NotificationListener<ScrollMetricsNotification>(
    onNotification: (n) => n.depth == 0 && _look(n.metrics),
    child: NotificationListener<ScrollUpdateNotification>(
      onNotification: (n) => n.depth == 0 && _look(n.metrics),
      child: Stack(
        children: [
          Positioned.fill(child: widget.child),
          if (_above)
            Positioned(
              left: 0,
              right: 0,
              top: 0,
              height: small(context) ? 18 : 28,
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topCenter,
                      end: Alignment.bottomCenter,
                      colors: [Canopy.bg, Canopy.bg.withValues(alpha: 0)],
                    ),
                  ),
                ),
              ),
            ),
          if (_more)
            Positioned(
              left: 0,
              right: 0,
              bottom: 0,
              height: small(context) ? 32 : 54, // (a group's title alone at the edge fades out too)
              child: IgnorePointer(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.bottomCenter,
                      end: Alignment.topCenter,
                      colors: [Canopy.bg, Canopy.bg.withValues(alpha: 0.9), Canopy.bg.withValues(alpha: 0)],
                      stops: const [0, 0.55, 1],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}

/// The row height an [EvenPage] asks for.
class RowsAtLeast extends InheritedWidget {
  const RowsAtLeast({super.key, required this.least, required super.child});
  final double? least;

  static double? of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<RowsAtLeast>()?.least;

  @override
  bool updateShouldNotify(RowsAtLeast old) => old.least != least;
}

/// How wide a page's rows and a sheet get: one side of a sideways tablet, filled.
const widest = 660.0;

/// Taller rows where there's room for them: tall phones, sideways tablets, and taller still on an upright tablet.
double? roomyRows(BuildContext context) => switch (MediaQuery.sizeOf(context).height) {
  final tall when tall >= upright => (tall * 0.075).clamp(80, 96),
  >= 780 => 64,
  // a sideways tablet's side: wide, so nothing wraps
  >= 720 when MediaQuery.sizeOf(context).width >= 480 => 64,
  _ => null,
};

/// The screen's height less its bars (pages under a SafeArea no longer see them).
double clearHeight(BuildContext context) {
  final v = View.of(context);
  return (v.physicalSize.height - v.padding.top - v.padding.bottom) / v.devicePixelRatio;
}

/// From this height a page is one side of an upright tablet: its parts start at the top, evenly apart.
const upright = 1040.0;

/// A tablet's page or one side of it, either way up. Phones and the sides of a fold are narrower or shorter.
bool onTablet(BuildContext context) {
  final page = MediaQuery.sizeOf(context);
  return page.height >= upright || page.width >= 480 && page.height >= 700;
}

/// A tablet gets the phone's page bigger, instead of the same rows with wide gaps around them.
class _Grown extends StatelessWidget {
  const _Grown({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      if (!box.hasBoundedHeight || !box.hasBoundedWidth) return child;
      final by = min(box.maxWidth / 560, box.maxHeight / 860).clamp(1.0, 1.4);
      if (by < 1.05) return child;
      // (expand: a page straight in a Scaffold has loose room, and the box would shrink to the page instead)
      return SizedBox.expand(
        child: FittedBox(
          child: SizedBox(width: box.maxWidth / by, height: box.maxHeight / by, child: child),
        ),
      );
    },
  );
}

/// The tinted bar over a group of rows, from edge to edge, with a thin line over and under it.
class GroupLabel extends StatelessWidget {
  const GroupLabel(this.text, {super.key, this.trailing, this.icon});
  final String text;
  final Widget? trailing;

  /// A small picture before the words (Places: On My PC or On This Phone).
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final side = PaneSide.of(context);
    return Bleed(
      child: Container(
        padding: EdgeInsets.symmetric(horizontal: side == 0 ? 14 : side, vertical: tight ? 3 : 7),
        decoration: BoxDecoration(
          color: Canopy.band,
          border: Border.symmetric(horizontal: BorderSide(color: Canopy.edge)),
        ),
        child: Row(
          children: [
            if (icon != null) ...[Icon(icon, size: tight ? 14 : 17, color: Canopy.text), const SizedBox(width: 7)],
            Expanded(
              child: Text(
                text.toUpperCase(),
                semanticsLabel: text,
                style: TextStyle(
                  fontSize: tight ? 11 : 13,
                  height: 1.25,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 0.6,
                  color: Canopy.text,
                ),
              ),
            ),
            ?trailing,
          ],
        ),
      ),
    );
  }
}

/// Rows, picks or a box under their title bar. On small phones without the bar, unless [keep] says the words matter.
class Group extends StatelessWidget {
  const Group({super.key, this.label, this.icon, this.trailing, this.keep = false, this.rows, required this.child});
  final String? label;
  final IconData? icon;

  /// At the right end of the bar: a small button.
  final Widget? trailing;
  final bool keep;

  /// [child] starts with rows, which begin right under the bar (known by itself for a plain [ListCard]).
  final bool? rows;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    if (label == null || !keep && tight) return child;
    final rows = this.rows ?? (child is ListCard || child is RowsAtLeast);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        GroupLabel(label!, trailing: trailing, icon: icon),
        // rows start right under the bar, whose line is theirs too; anything else stands off it
        if (!rows) SizedBox(height: tight ? 7 : 11),
        _UnderBar(on: rows, child: child),
      ],
    );
  }
}

class _UnderBar extends InheritedWidget {
  const _UnderBar({required this.on, required super.child});
  final bool on;

  static bool of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<_UnderBar>()?.on ?? false;

  @override
  bool updateShouldNotify(_UnderBar old) => old.on != on;
}

/// Rows on the pane itself, from edge to edge: a thin line over, between and under them.
class ListCard extends StatelessWidget {
  const ListCard({super.key, required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final side = PaneSide.of(context);
    final line = BorderSide(color: Canopy.edge);
    return Bleed(
      child: Material(
        type: MaterialType.transparency,
        child: DecoratedBox(
          decoration: BoxDecoration(
            border: Border(top: _UnderBar.of(context) ? BorderSide.none : line, bottom: line),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (i, c) in children.indexed) ...[
                if (i > 0)
                  Container(
                    height: 1,
                    margin: EdgeInsets.symmetric(horizontal: side == 0 ? 14 : side),
                    color: Canopy.edge,
                  ),
                c,
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// One row: tile, title, a short line under it, a value and "›" (or [trailing]) at the end.
class KitRow extends StatelessWidget {
  const KitRow({
    super.key,
    this.leading,
    required this.title,
    this.sub,
    this.subColor,
    this.value,
    this.trailing,
    this.onTap,
    this.big = false,
    this.keepSub = false,
    this.subFit = false,
    this.toggled,
    this.titleColor,
    this.picked = false,
    this.titleLines,
  });
  final Widget? leading;
  final String title;
  final String? sub, value;
  final Color? subColor, titleColor;
  final Widget? trailing;
  final VoidCallback? onTap;

  /// A taller row (the first card of a page).
  final bool big;

  /// Show [sub] on small phones too.
  final bool keepSub;

  /// [sub] on one line, shrunk to fit rather than wrapped (a page that must fit above its button).
  final bool subFit;

  /// Its page is the one on the other side of an open fold.
  final bool picked;

  /// The most lines the title gets (a viewer's name can be one long word); null: as many as it needs.
  final int? titleLines;

  /// A switch row: what screen readers say.
  final bool? toggled;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final line = sub != null && (!tight || keepSub || big) ? sub : null;
    final side = PaneSide.of(context);
    // its page is open on the other side: a flat raised fill with a thin edge, a little in from the pane's edges
    final inset = picked ? min(side, 8.0) : 0.0;
    return Semantics(
      button: onTap != null && toggled == null,
      toggled: toggled,
      child: Ink(
        padding: EdgeInsets.symmetric(horizontal: inset),
        child: Ink(
          decoration: !picked
              ? null
              : BoxDecoration(
                  color: Canopy.button,
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: Canopy.buttonEdge),
                ),
          child: InkWell(
            borderRadius: picked ? BorderRadius.circular(10) : null,
            onTap: onTap,
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: big ? (tight ? 58 : 70) : (RowsAtLeast.of(context) ?? (tight ? 42 : 56)),
              ),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: (side == 0 ? 14 : side) - inset, vertical: tight ? 6 : 7),
                child: Row(
                  children: [
                    if (leading != null) ...[leading!, SizedBox(width: tight ? 12 : 14)],
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(
                            title,
                            maxLines: titleLines,
                            overflow: titleLines == null ? null : TextOverflow.ellipsis,
                            style: TextStyle(
                              fontWeight: FontWeight.w800,
                              fontSize: big ? 18 : (tight ? 15 : 16.5),
                              height: 1.2,
                              color: titleColor ?? Canopy.bright,
                            ),
                          ),
                          if (line != null && subFit)
                            FittedBox(
                              fit: BoxFit.scaleDown,
                              alignment: AlignmentDirectional.centerStart,
                              child: Text(
                                line,
                                maxLines: 1,
                                softWrap: false,
                                style: TextStyle(
                                  fontWeight: FontWeight.w700,
                                  fontSize: 13.5,
                                  height: 1.25,
                                  color: subColor ?? Canopy.muted,
                                ),
                              ),
                            )
                          else if (line != null)
                            Text(
                              line,
                              maxLines: keepSub ? null : 3,
                              overflow: keepSub ? null : TextOverflow.ellipsis,
                              style: TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13.5,
                                height: 1.25,
                                color: subColor ?? Canopy.muted,
                              ),
                            ),
                        ],
                      ),
                    ),
                    if (value != null) ...[
                      const SizedBox(width: 8),
                      ConstrainedBox(
                        constraints: BoxConstraints(maxWidth: (MediaQuery.sizeOf(context).width * 0.4).clamp(90, 260)),
                        child: Text(
                          value!,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          textAlign: TextAlign.end,
                          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: Canopy.muted),
                        ),
                      ),
                    ],
                    if (trailing != null) ...[
                      const SizedBox(width: 8),
                      trailing!,
                    ] else if (onTap != null) ...[
                      const SizedBox(width: 4),
                      Icon(Icons.chevron_right_rounded, color: Canopy.muted, size: 24),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A row with the app's own switch at the end; the whole row flips it.
class SwitchRow extends StatelessWidget {
  const SwitchRow({
    super.key,
    this.leading,
    required this.title,
    this.sub,
    this.subColor,
    required this.value,
    required this.onChanged,
    this.keepSub = false,
  });
  final Widget? leading;
  final String title;
  final String? sub;
  final Color? subColor;
  final bool value, keepSub;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) => Opacity(
    opacity: onChanged == null ? 0.55 : 1,
    child: KitRow(
      leading: leading,
      title: title,
      sub: sub,
      subColor: subColor,
      keepSub: keepSub,
      toggled: value,
      trailing: CanopyToggle(value: value),
      onTap: onChanged == null
          ? null
          : () {
              Buzz.selectionClick();
              onChanged!(!value);
            },
    ),
  );
}

/// The page's main button, full width at the bottom.
class BigButton extends StatelessWidget {
  const BigButton({
    super.key,
    required this.label,
    this.icon,
    this.iconColor,
    required this.onTap,
    this.job,
    this.sub,
    this.twoLines = false,
    this.narrow = false,
  });
  final String label;
  final IconData? icon;
  final Color? iconColor;
  final VoidCallback? onTap;
  final String? sub;

  /// A third of a small phone's row: one fixed, smaller size, so buttons side by side never shrink apart (Petal).
  final bool narrow;

  /// Its job's colour; null = the quiet raised button.
  final Job? job;

  /// Half a row wide: words too long for one line take two at a normal size, instead of shrinking.
  final bool twoLines;

  @override
  Widget build(BuildContext context) => _BigFace(
    label: label,
    icon: icon,
    iconColor: iconColor,
    job: job,
    sub: sub,
    twoLines: twoLines,
    narrow: narrow,
    off: onTap == null,
    onTap: onTap,
  );
}

class _BigFace extends StatelessWidget {
  const _BigFace({
    required this.label,
    this.icon,
    this.iconColor,
    this.job,
    this.sub,
    this.twoLines = false,
    this.narrow = false,
    this.off = false,
    this.fill,
    this.onTap,
  });
  final String label;
  final IconData? icon;
  final Color? iconColor;
  final Job? job;
  final String? sub;
  final bool off, twoLines, narrow;

  /// How far a held button has filled up; null: a button that is just pressed.
  final double? fill;
  final VoidCallback? onTap;

  Widget _lines(BuildContext context, Color ink, bool tight) => LayoutBuilder(
    builder: (context, box) {
      final style = TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 17 : 18.5, height: 1.1, color: ink);
      final painter = TextPainter(
        text: TextSpan(text: label, style: DefaultTextStyle.of(context).style.merge(style)),
        textDirection: Directionality.of(context),
        textScaler: MediaQuery.textScalerOf(context),
      )..layout();
      final wide = painter.width;
      painter.dispose();
      final one = wide <= box.maxWidth;
      return Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          // (the picture goes before the words do)
          if (icon != null && wide + 30 <= box.maxWidth) ...[
            Icon(icon, size: 22, color: iconColor ?? ink),
            const SizedBox(width: 8),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: one ? 1 : 2,
              textAlign: TextAlign.center,
              style: one ? style : style.copyWith(fontSize: 15.5),
            ),
          ),
        ],
      );
    },
  );

  @override
  Widget build(BuildContext context) {
    final job = this.job ?? Canopy.plain, ink = job.ink;
    final tight = small(context);
    final held = fill ?? 0;
    final face = SizedBox(
      height: (tight ? 50 : 58) * MediaQuery.textScalerOf(context).scale(1).clamp(1.0, 1.4),
      child: Stack(
        children: [
          if (held > 0)
            FractionallySizedBox(
              widthFactor: held.clamp(0, 1),
              heightFactor: 1,
              child: ColoredBox(color: job.edge.withValues(alpha: 0.6)),
            ),
          Center(
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: twoLines || narrow ? 8 : 16),
              child: twoLines
                  ? _lines(context, ink, tight)
                  : FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              if (icon != null) ...[
                                Icon(icon, size: 22, color: iconColor ?? ink),
                                const SizedBox(width: 8),
                              ],
                              Text(
                                label,
                                style: TextStyle(
                                  fontWeight: FontWeight.w800,
                                  fontSize: narrow ? 14.5 : (tight ? 17 : 18.5),
                                  color: ink,
                                ),
                              ),
                            ],
                          ),
                          if (sub != null)
                            Text(
                              sub!,
                              style: TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 13,
                                color: ink.withValues(alpha: 0.8),
                              ),
                            ),
                        ],
                      ),
                    ),
            ),
          ),
        ],
      ),
    );
    return Opacity(
      opacity: off ? 0.5 : 1,
      child: fill == null
          ? Raised(job: job, onTap: onTap, child: face)
          : Container(
              clipBehavior: Clip.antiAlias,
              decoration: RaisedLook(job, pressed: held > 0),
              child: face,
            ),
    );
  }
}

/// A button that must be held ([hold], shown filling up) so nobody goes live by accident. Screen readers press it.
class HoldButton extends StatefulWidget {
  const HoldButton({
    super.key,
    required this.label,
    this.icon,
    required this.job,
    required this.onHeld,
    this.hold = const Duration(milliseconds: 800),
  });
  final String label;
  final IconData? icon;
  final Job job;
  final VoidCallback? onHeld;
  final Duration hold;

  @override
  State<HoldButton> createState() => _HoldButtonState();
}

class _HoldButtonState extends State<HoldButton> with SingleTickerProviderStateMixin {
  late final AnimationController c = AnimationController(vsync: this, duration: widget.hold)
    ..addStatusListener((s) {
      if (s != AnimationStatus.completed) return;
      Buzz.heavyImpact();
      c.reset();
      widget.onHeld?.call();
    });

  @override
  void dispose() {
    c.dispose();
    super.dispose();
  }

  void _down(_) {
    if (widget.onHeld == null) return;
    Buzz.selectionClick();
    c.forward();
  }

  void _up([_]) {
    if (c.isAnimating) c.reverse();
  }

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: widget.label,
    excludeSemantics: true,
    onTap: widget.onHeld,
    onLongPress: widget.onHeld,
    child: Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: _down,
      onPointerUp: _up,
      onPointerCancel: _up,
      child: AnimatedBuilder(
        animation: c,
        builder: (context, _) => _BigFace(
          label: widget.label,
          icon: widget.icon,
          job: widget.job,
          fill: c.value,
          off: widget.onHeld == null,
        ),
      ),
    ),
  );
}

/// A small round-ended button: a quick pick or a row's own action.
class SmallButton extends StatelessWidget {
  const SmallButton({
    super.key,
    required this.label,
    this.icon,
    this.iconColor,
    this.iconAfter = false,
    this.job,
    this.flat = false,
    this.picked = false,
    required this.onTap,
  });
  final String label;
  final IconData? icon;
  final Color? iconColor;
  final bool iconAfter;

  /// A picker, a chip or a status: flat, because it only shows or opens a choice. [picked]: the choice made.
  final bool flat, picked;
  final Job? job;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ink = picked ? Canopy.pickText : job?.ink ?? Canopy.bright;
    final mark = icon == null ? null : Icon(icon, size: 19, color: iconColor ?? ink);
    final face = Container(
      constraints: const BoxConstraints(minHeight: 40, minWidth: 48),
      padding: const EdgeInsets.symmetric(horizontal: 12),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (mark != null && !iconAfter) ...[mark, const SizedBox(width: 6)],
            Text(
              label,
              maxLines: 1,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: ink),
            ),
            if (mark != null && iconAfter) ...[const SizedBox(width: 5), mark],
          ],
        ),
      ),
    );
    return Opacity(
      opacity: onTap == null ? 0.55 : 1,
      child: flat
          ? Material(
              color: picked ? Canopy.pick : Canopy.button,
              shape: StadiumBorder(side: BorderSide(color: picked ? Canopy.pickEdge : Canopy.buttonEdge)),
              child: InkWell(customBorder: const StadiumBorder(), onTap: onTap, child: face),
            )
          : Raised(job: job ?? Canopy.plain, onTap: onTap, child: face),
    );
  }
}

/// Page dots: the page shown is a wider pill.
class Dots extends StatelessWidget {
  const Dots({super.key, required this.count, required this.at});
  final int count, at;

  @override
  Widget build(BuildContext context) => count < 2
      ? const SizedBox.shrink()
      : Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            for (var i = 0; i < count; i++)
              AnimatedContainer(
                duration: const Duration(milliseconds: 160),
                margin: const EdgeInsets.symmetric(horizontal: 3),
                width: i == at ? 20 : 7,
                height: 7,
                decoration: BoxDecoration(
                  color: i == at ? Canopy.pick : Canopy.buttonEdge,
                  borderRadius: BorderRadius.circular(4),
                ),
              ),
          ],
        );
}

/// A page opened from Me: back arrow, its name, then the page.
class KitPage extends StatelessWidget {
  const KitPage({super.key, required this.title, required this.child, this.action, this.bottom});
  final String title;
  final Widget child;
  final Widget? action, bottom;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            Container(
              constraints: headHigh(context),
              padding: EdgeInsets.fromLTRB(6, tight ? 0 : 6, 12, tight ? 0 : 4),
              decoration: BoxDecoration(
                border: Border(bottom: BorderSide(color: Canopy.edge)),
              ),
              child: Row(
                children: [
                  // beside Me on an open fold the page is just there: nothing to go back to
                  if (!Navigator.canPop(context))
                    const SizedBox(width: 12, height: 48)
                  else
                    IconButton(
                      key: const Key('pageBack'),
                      tooltip: MaterialLocalizations.of(context).backButtonTooltip,
                      icon: Icon(Icons.arrow_back_rounded, color: Canopy.bright),
                      onPressed: () => Navigator.maybePop(context),
                    ),
                  Expanded(
                    child: OneLine(
                      title,
                      least: 0.7,
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 21 : 25, color: Canopy.bright),
                    ),
                  ),
                  ?action,
                ],
              ),
            ),
            Expanded(child: child),
            if (bottom != null)
              Center(
                heightFactor: 1,
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: widest),
                  child: Padding(padding: EdgeInsets.fromLTRB(18, 4, 18, tight ? 10 : 16), child: bottom),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Opens a page over the tabs, or on the other side of an open fold.
Future<T?> openPage<T>(BuildContext context, Widget page) {
  if (OtherSide.of(context) case final side?) {
    side.show(page);
    return Future.value();
  }
  return Navigator.of(context).push<T>(MaterialPageRoute(builder: (_) => page));
}

/// A choice, from the bottom of the screen: grab bar, title, Cancel or Done at the top right, then its content.
Future<T?> showKitSheet<T>(BuildContext context, WidgetBuilder builder) => showModalBottomSheet<T>(
  context: context,
  isScrollControlled: true,
  backgroundColor: Colors.transparent,
  shape: const RoundedRectangleBorder(), // (the sheet draws its own top)
  builder: (context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: builder(context),
  ),
);

class KitSheet extends StatelessWidget {
  const KitSheet({
    super.key,
    required this.title,
    this.sub,
    required this.children,
    this.closeLabel,
    this.leading,
    this.bottom,
    this.onClose,
    this.head,
  });
  final String title;
  final String? sub, closeLabel;
  final Widget? leading, bottom;

  /// In place of the Cancel / Done word at the top right (swiping down still closes the sheet).
  final Widget? head;
  final List<Widget> children;
  final VoidCallback? onClose;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final side = tight ? 14.0 : 18.0;
    // the panel reaches the screen's edge; only what's on it stays clear of an iPhone's home bar
    return Container(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.92, maxWidth: widest),
      decoration: ShapeDecoration(color: Canopy.panel, shape: sheetShape),
      child: PaneSide(
        side: side,
        child: SafeArea(
          top: false,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  width: 40,
                  height: 5,
                  margin: const EdgeInsets.only(top: 10, bottom: 4),
                  decoration: BoxDecoration(color: Canopy.buttonEdge, borderRadius: BorderRadius.circular(3)),
                ),
              ),
              Padding(
                padding: EdgeInsets.fromLTRB(side, 2, 6, 2),
                child: Row(
                  children: [
                    if (leading != null) ...[leading!, const SizedBox(width: 12)],
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          // a long title wraps at full size, never shrinks (Petal's round 1: "Replace Kick's Own Title?")
                          Text(
                            title,
                            style: TextStyle(
                              fontWeight: FontWeight.w800,
                              fontSize: tight ? 19 : 22,
                              height: 1.15,
                              color: Canopy.bright,
                            ),
                          ),
                          if (sub != null)
                            Text(
                              sub!,
                              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                            ),
                        ],
                      ),
                    ),
                    if (head != null)
                      Padding(padding: const EdgeInsets.only(left: 10, right: 12, top: 4, bottom: 4), child: head)
                    else
                      TextButton(
                        key: const Key('sheetClose'),
                        onPressed: onClose ?? () => Navigator.maybePop(context),
                        child: Text(
                          closeLabel ?? t('Cancel'),
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.muted),
                        ),
                      ),
                  ],
                ),
              ),
              Flexible(
                child: SingleChildScrollView(
                  padding: EdgeInsets.fromLTRB(side, 6, side, bottom == null ? (tight ? 12 : 18) : 6),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      for (final (i, c) in children.indexed) ...[if (i > 0) SizedBox(height: tight ? 9 : 13), c],
                    ],
                  ),
                ),
              ),
              if (bottom != null) Padding(padding: EdgeInsets.fromLTRB(side, 8, side, tight ? 12 : 18), child: bottom),
            ],
          ),
        ),
      ),
    );
  }
}

/// Two to four picks side by side, all the same size ("Light | Balanced | Sharp"): the picked one is silver.
class Picks<T> extends StatelessWidget {
  const Picks({
    super.key,
    required this.items,
    required this.value,
    required this.onPick,
    this.dense = false,
    this.least,
  });
  final List<(T, String)> items;
  final T value;
  final ValueChanged<T>? onPick;

  /// Shorter, where a whole page has to fit above its button (the Stream tab on a short phone).
  final bool dense;

  /// The picks' least height, where there's room for bigger ones.
  final double? least;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(3),
    decoration: BoxDecoration(
      color: Canopy.button,
      borderRadius: BorderRadius.circular(12),
      border: Border.all(color: Canopy.buttonEdge),
    ),
    child: IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch, // every pick as tall as the tallest
        children: [
          for (final (v, label) in items)
            Expanded(
              child: Semantics(
                button: true,
                selected: v == value,
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTap: onPick == null
                      ? null
                      : () {
                          Buzz.selectionClick();
                          onPick!(v);
                        },
                  // a long pick ("Non répertorié") wraps onto two lines at full size, never shrinks (Petal's round 1)
                  child: Container(
                    constraints: BoxConstraints(
                      minHeight: least ?? (dense ? (small(context) ? 30 : 34) : (small(context) ? 38 : 44)),
                    ),
                    alignment: Alignment.center,
                    padding: EdgeInsets.symmetric(horizontal: small(context) ? 7 : 6, vertical: 4),
                    decoration: BoxDecoration(
                      color: v == value ? Canopy.pick : Colors.transparent,
                      borderRadius: BorderRadius.circular(9),
                    ),
                    child: Text(
                      label,
                      textAlign: TextAlign.center,
                      maxLines: 2,
                      style: TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: dense ? 14.5 : 15.5,
                        height: 1.1,
                        color: v == value ? Canopy.pickText : Canopy.text,
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}

/// The on/off pill: green (the "keep" job colour) with the knob right when on, the button colour when off.
class CanopyToggle extends StatelessWidget {
  const CanopyToggle({super.key, required this.value});
  final bool value;

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: const Duration(milliseconds: 180),
      curve: Curves.easeOut,
      width: 54,
      height: 32,
      padding: EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: value ? Canopy.save.fill : Canopy.field,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: value ? Canopy.save.fill : Canopy.fieldEdge, width: 1.5),
      ),
      child: AnimatedAlign(
        duration: const Duration(milliseconds: 180),
        curve: Curves.easeOut,
        alignment: value ? Alignment.centerRight : Alignment.centerLeft,
        child: Container(
          width: 23,
          height: 23,
          decoration: BoxDecoration(color: value ? Canopy.save.ink : Canopy.muted, shape: BoxShape.circle),
        ),
      ),
    );
  }
}

/// The dot at the end of a choice: filled when it's the one.
class RadioDot extends StatelessWidget {
  const RadioDot({super.key, required this.on});
  final bool on;

  @override
  Widget build(BuildContext context) => Icon(
    on ? Icons.radio_button_checked_rounded : Icons.radio_button_unchecked_rounded,
    size: 26,
    color: on ? Canopy.accent : Canopy.muted,
  );
}

/// A tick box for picks that aren't one-of.
class TickBox extends StatelessWidget {
  const TickBox({super.key, required this.on});
  final bool on;

  @override
  Widget build(BuildContext context) => Icon(
    on ? Icons.check_box_rounded : Icons.check_box_outline_blank_rounded,
    size: 26,
    color: on ? Canopy.accent : Canopy.muted,
  );
}

/// A big choice: tile, title, what it does and how it is now. The picked one has the silver ring.
class PickCard extends StatelessWidget {
  const PickCard({
    super.key,
    this.leading,
    required this.title,
    this.badge,
    required this.text,
    this.note,
    this.noteColor,
    required this.picked,
    required this.onTap,
    this.many = false,
    this.compact = false,
  });
  final Widget? leading;
  final String title, text;

  /// Several cards and a row must fit one sheet (Stream Mode): smaller words, the title and the note on one line
  /// each (shrunk to fit, never cut or split), Petal's board 8.
  final bool compact;
  final String? badge, note;
  final Color? noteColor;
  final bool picked;
  final VoidCallback? onTap;

  /// One of several that can all be picked: a tick box, not a round dot (Petal's review 14).
  final bool many;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: picked,
    child: Material(
      color: Canopy.card,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: picked ? Canopy.pickRing : Canopy.sectionEdge, width: picked ? 2.5 : 1),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: Padding(
          padding: EdgeInsets.symmetric(
            horizontal: compact ? 12 : 14,
            vertical: compact ? (small(context) ? 7 : 10) : (small(context) ? 9 : 14),
          ),
          child: Row(
            children: [
              if (leading != null) ...[leading!, SizedBox(width: compact ? 12 : 14)],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: compact
                              ? FittedBox(
                                  fit: BoxFit.scaleDown,
                                  alignment: AlignmentDirectional.centerStart,
                                  child: Text(
                                    title,
                                    maxLines: 1,
                                    softWrap: false,
                                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: Canopy.bright),
                                  ),
                                )
                              : Text(
                                  title,
                                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17.5, color: Canopy.bright),
                                ),
                        ),
                        if (badge != null) ...[
                          const SizedBox(width: 8),
                          Container(
                            padding: EdgeInsets.symmetric(horizontal: compact ? 7 : 9, vertical: compact ? 1 : 2),
                            decoration: BoxDecoration(
                              color: Canopy.save.fill,
                              borderRadius: BorderRadius.circular(999),
                            ),
                            child: Text(
                              badge!,
                              maxLines: 1,
                              softWrap: false,
                              style: TextStyle(
                                fontWeight: FontWeight.w800,
                                fontSize: compact ? 11.5 : 12.5,
                                color: Canopy.save.ink,
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    Text(
                      text,
                      style: TextStyle(
                        fontWeight: FontWeight.w700,
                        fontSize: compact ? 12.5 : 13.5,
                        height: compact ? 1.2 : 1.3,
                        color: Canopy.muted,
                      ),
                    ),
                    if (note != null)
                      compact
                          ? FittedBox(
                              fit: BoxFit.scaleDown,
                              alignment: AlignmentDirectional.centerStart,
                              child: Text(
                                note!,
                                maxLines: 1,
                                softWrap: false,
                                style: TextStyle(
                                  fontWeight: FontWeight.w800,
                                  fontSize: 12.5,
                                  height: 1.4,
                                  color: noteColor ?? Canopy.accent,
                                ),
                              ),
                            )
                          : Text(
                              note!,
                              style: TextStyle(
                                fontWeight: FontWeight.w800,
                                fontSize: 13.5,
                                height: 1.4,
                                color: noteColor ?? Canopy.accent,
                              ),
                            ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              many ? TickBox(on: picked) : RadioDot(on: picked),
            ],
          ),
        ),
      ),
    ),
  );
}

/// A text box in the app's look; [bad] gives it the red edge.
InputDecoration kitBox({Widget? suffix, Widget? prefix, String? hint, String? counter, bool bad = false}) {
  OutlineInputBorder edge(Color c, double w) => OutlineInputBorder(
    borderRadius: BorderRadius.circular(10),
    borderSide: BorderSide(color: c, width: w),
  );
  return InputDecoration(
    filled: true,
    fillColor: Canopy.field,
    hintText: hint,
    hintStyle: TextStyle(color: Canopy.muted),
    prefixIcon: prefix,
    suffixIcon: suffix,
    counterText: counter,
    counterStyle: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
    enabledBorder: edge(bad ? Canopy.bad : Canopy.fieldEdge, bad ? 2 : 1),
    focusedBorder: edge(bad ? Canopy.bad : Canopy.accent, 2),
  );
}

/// Pip with a few words, where a page has nothing to list.
class PipNote extends StatelessWidget {
  const PipNote({super.key, required this.pip, required this.title, this.text, this.action});
  final String pip, title;
  final String? text;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Center(
    child: SingleChildScrollView(
      padding: const EdgeInsets.all(24),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 380),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Image.asset('assets/pip/$pip.png', height: small(context) ? 90 : 150),
            const SizedBox(height: 16),
            Text(
              title,
              textAlign: TextAlign.center,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
            ),
            if (text != null) ...[
              const SizedBox(height: 6),
              Text(
                text!,
                textAlign: TextAlign.center,
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, height: 1.35, color: Canopy.muted),
              ),
            ],
            if (action != null) ...[const SizedBox(height: 18), action!],
          ],
        ),
      ),
    ),
  );
}

/// A short note at the bottom with one small raised button (Send Log, Undo): the words wrap, the button's stay on one
/// line. It leaves after [time]; Flutter keeps one with its own kind of button up until it's tapped.
SnackBar noteWithButton(
  ScaffoldMessengerState messenger,
  String words, {
  required String label,
  required VoidCallback onTap,
  required Duration time,
  Color? color,
  Color? background,
}) {
  final tight = small(messenger.context), side = tight ? 14.0 : 18.0; // (level with a page's main button)
  final said = Text(words, style: color == null ? null : TextStyle(color: color));
  final button = SmallButton(
    label: label,
    onTap: () {
      messenger.hideCurrentSnackBar();
      onTap();
    },
  );
  return SnackBar(
    margin: EdgeInsets.fromLTRB(side, 0, side, 88),
    duration: time,
    backgroundColor: background,
    content: tight
        // beside the words, "Envoyer le journal" left them a six-line column
        ? Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              said,
              const SizedBox(height: 8),
              Align(alignment: Alignment.centerRight, child: button),
            ],
          )
        : Row(
            children: [
              Expanded(child: said),
              const SizedBox(width: 12),
              button,
            ],
          ),
  );
}
