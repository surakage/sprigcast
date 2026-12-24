// The buttons that stand up from the flat panes (user 2026-12-24, Petal phone v3, the PC's pc-08): a two-stop fill, a
// light line inside the top, a darker rim and one soft line under it. Only what you press to do something looks like
// this; picks, chips, pickers, pills, switches and rows stay flat.
import 'dart:math' show min;

import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// How a raised button is drawn. Pressed, it lies flat in its lower colour.
class RaisedLook extends Decoration {
  const RaisedLook(this.job, {this.radius = 999, this.pressed = false, this.ring, this.ringWidth = 3});
  final Job job;
  final double radius;
  final bool pressed;

  /// In place of the rim: on air, recording, muted.
  final Color? ring;
  final double ringWidth;

  @override
  BoxPainter createBoxPainter([VoidCallback? onChanged]) => _RaisedPainter(this);

  @override
  bool hitTest(Size size, Offset position, {TextDirection? textDirection}) =>
      _round(Offset.zero & size).contains(position);

  @override
  Path getClipPath(Rect rect, TextDirection textDirection) => Path()..addRRect(_round(rect));

  RRect _round(Rect r) => RRect.fromRectAndRadius(r, Radius.circular(min(radius, r.shortestSide / 2)));

  @override
  bool operator ==(Object other) =>
      other is RaisedLook &&
      other.job == job &&
      other.radius == radius &&
      other.pressed == pressed &&
      other.ring == ring &&
      other.ringWidth == ringWidth;

  @override
  int get hashCode => Object.hash(job, radius, pressed, ring, ringWidth);
}

class _RaisedPainter extends BoxPainter {
  _RaisedPainter(this.look);
  final RaisedLook look;

  @override
  void paint(Canvas canvas, Offset offset, ImageConfiguration configuration) {
    final out = look._round(offset & configuration.size!);
    final job = look.job;
    if (!look.pressed) {
      canvas.drawRRect(
        out.shift(const Offset(0, 1)),
        Paint()..color = Colors.black.withValues(alpha: Canopy.dark ? 0.45 : 0.18),
      );
    }
    canvas.drawRRect(out, Paint()..color = look.ring ?? job.edge);
    final face = out.deflate(look.ring == null ? 1 : look.ringWidth);
    if (look.pressed) {
      canvas.drawRRect(face, Paint()..color = job.low);
      return;
    }
    // the light line is the face's own top edge, showing over the fill that starts one pixel lower
    canvas.drawRRect(face, Paint()..color = Color.alphaBlend(Colors.white.withValues(alpha: job.light), job.top));
    final fill = RRect.fromLTRBAndCorners(
      face.left,
      face.top + 1,
      face.right,
      face.bottom,
      topLeft: face.tlRadius,
      topRight: face.trRadius,
      bottomLeft: face.blRadius,
      bottomRight: face.brRadius,
    );
    canvas.drawRRect(
      fill,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [job.top, job.low],
        ).createShader(fill.outerRect),
    );
  }
}

/// A raised button around [child]; it goes flat while a finger is on it.
class Raised extends StatefulWidget {
  const Raised({
    super.key,
    required this.job,
    this.radius = 999,
    this.ring,
    this.ringWidth = 3,
    required this.onTap,
    this.onLongPress,
    required this.child,
  });
  final Job job;
  final double radius, ringWidth;
  final Color? ring;
  final VoidCallback? onTap, onLongPress;
  final Widget child;

  @override
  State<Raised> createState() => _RaisedState();
}

class _RaisedState extends State<Raised> {
  bool down = false;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: RaisedLook(
      widget.job,
      radius: widget.radius,
      pressed: down,
      ring: widget.ring,
      ringWidth: widget.ringWidth,
    ),
    child: Material(
      type: MaterialType.transparency,
      child: InkWell(
        borderRadius: BorderRadius.circular(widget.radius),
        splashFactory: NoSplash.splashFactory,
        highlightColor: Colors.transparent,
        onHighlightChanged: (on) => setState(() => down = on),
        onTap: widget.onTap,
        onLongPress: widget.onLongPress,
        child: widget.child,
      ),
    ),
  );
}

/// A pop-up's top: round corners and one thin line along them.
ShapeBorder get sheetShape => _SheetTop(Canopy.sectionEdge);

class _SheetTop extends RoundedRectangleBorder {
  const _SheetTop(this.line) : super(borderRadius: const BorderRadius.vertical(top: Radius.circular(18)));
  final Color line;

  @override
  void paint(Canvas canvas, Rect rect, {TextDirection? textDirection}) {
    const r = Radius.circular(17.5);
    canvas.drawPath(
      Path()
        ..moveTo(rect.left + 0.5, rect.top + 18)
        ..arcToPoint(Offset(rect.left + 18, rect.top + 0.5), radius: r)
        ..lineTo(rect.right - 18, rect.top + 0.5)
        ..arcToPoint(Offset(rect.right - 0.5, rect.top + 18), radius: r),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1
        ..color = line,
    );
  }
}
