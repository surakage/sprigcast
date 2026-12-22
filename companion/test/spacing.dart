// Looks over the screen on show for words that are cut off, overlap, or sit too close to an icon or to other words
// (user 2026-12-22: "no clipping, proper spacing from everything else, like a title and icon sitting too close or
// messages overlapping").
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/kit.dart';
import 'package:sprigcast_companion/ui/theme.dart';

class _Part {
  _Part(this.element, this.name, this.rect, {required this.words});
  final Element element;
  final String name;
  final Rect rect;
  final bool words;
}

/// The least room between words and what's beside them, in points.
const leastGap = 4.0;

/// What's wrong on the page or pop-up in front, in plain words; empty when all is well.
List<String> crowded(WidgetTester tester) {
  final screen = Offset.zero & (tester.view.physicalSize / tester.view.devicePixelRatio);
  final out = <String>[];
  final parts = <_Part>[];

  bool inFront(Element e) => ModalRoute.of(e)?.isCurrent ?? true;

  /// Only what is really seen: inside every clip above it (a list scrolls the rest away).
  (Rect, bool)? seen(RenderObject box, Rect local) {
    var rect = MatrixUtils.transformRect(box.getTransformTo(null), local);
    final whole = rect;
    for (RenderObject? child = box, up = box.parent; up != null; child = up, up = up.parent) {
      if (up is RenderOpacity && up.opacity == 0 || up is RenderAnimatedOpacity && up.opacity.value == 0) return null;
      if (up is RenderOffstage && up.offstage) return null;
      if (up is RenderIndexedStack && child != null) {
        var i = 0, mine = -1;
        up.visitChildren((c) {
          if (identical(c, child)) mine = i;
          i++;
        });
        if (mine != up.index) return null;
      }
      final clip = up.describeApproximatePaintClip(child!);
      if (clip != null) rect = rect.intersect(MatrixUtils.transformRect(up.getTransformTo(null), clip));
      if (rect.width <= 0 || rect.height <= 0) return null;
    }
    final onScreen = rect.intersect(screen);
    if (onScreen.width <= 0 || onScreen.height <= 0) return null;
    return (onScreen, onScreen.width < whole.width - 1);
  }

  for (final e in find.byType(RichText).evaluate()) {
    if (!inFront(e)) continue;
    final p = e.renderObject;
    if (p is! RenderParagraph || !p.hasSize) continue;
    final plain = p.text.toPlainText(includePlaceholders: false);
    if (plain.trim().isEmpty) continue;
    final icon = p.text.style?.fontFamily?.contains('Icons') ?? false;
    final boxes = p.getBoxesForSelection(TextSelection(baseOffset: 0, extentOffset: p.text.toPlainText().length));
    final local = icon || boxes.isEmpty
        ? Offset.zero & p.size
        : boxes.map((b) => b.toRect()).reduce((a, b) => a.expandToInclude(b)).intersect(Offset.zero & p.size);
    final shown = seen(p, local);
    if (shown == null) continue;
    final (rect, cut) = shown;
    final name = icon ? 'icon' : '"${plain.length > 40 ? '${plain.substring(0, 40)}…' : plain}"';
    if (!icon) {
      if (p.didExceedMaxLines) out.add('cut short: $name');
      final sideways = Scrollable.maybeOf(e, axis: Axis.horizontal) != null;
      if (cut && !sideways) out.add('cut at the side: $name');
      final scale = p.getTransformTo(null).getMaxScaleOnAxis();
      final size = (p.text.style?.fontSize ?? 14) * p.textScaler.scale(1) * scale;
      if (size < 9.5) out.add('tiny (${size.toStringAsFixed(1)}): $name');
    }
    parts.add(_Part(e, name, rect, words: !icon));
  }
  for (final type in [KitTile, HeaderDisc, Image]) {
    for (final e in find.byType(type).evaluate()) {
      final box = e.renderObject;
      if (!inFront(e) || box is! RenderBox || !box.hasSize) continue;
      if (seen(box, Offset.zero & box.size) case (final rect, _)?) {
        if (rect.width < 90) parts.add(_Part(e, '$type', rect, words: false));
      }
    }
  }

  /// A logo or emote inside the words themselves.
  bool within(Element inner, Element outer) {
    var yes = false;
    inner.visitAncestorElements((up) => !(yes = identical(up, outer)));
    return yes;
  }

  for (final a in parts.where((p) => p.words)) {
    for (final b in parts) {
      if (identical(a, b) || b.words && a.hashCode > b.hashCode) continue;
      if (within(b.element, a.element) || within(a.element, b.element)) continue;
      final over = a.rect.intersect(b.rect);
      if (over.width > 1.5 && over.height > 2.5) {
        out.add('overlap: ${a.name} and ${b.name} by ${over.width.round()}x${over.height.round()}');
        continue;
      }
      // side by side: on the same line
      if (over.height > a.rect.height * 0.4 || over.height > b.rect.height * 0.4) {
        final gap = -over.width;
        if (gap >= 0 && gap < (b.words ? leastGap + 2 : leastGap) - 0.3) {
          out.add('tight (${gap.toStringAsFixed(1)}): ${a.name} beside ${b.name}');
        }
      }
    }
  }
  return out;
}

/// A picture of what's on show, in English, Spanish and French: [path].png, [path]-es.png and [path]-fr.png. Prints
/// what [crowded] finds in each.
Future<void> shotEveryLanguage(WidgetTester tester, String path) async {
  Future<void> redraw(String lang) async {
    appLang.value = lang;
    tester.binding.buildOwner!.reassemble(tester.binding.rootElement!);
    await tester.pump();
  }

  final was = appLang.value;
  for (final lang in ['en', 'es', 'fr']) {
    await redraw(lang);
    final name = '$path${lang == 'en' ? '' : '-$lang'}';
    for (final c in crowded(tester)) {
      debugPrint('SPACING ${name.split('/').last} | $c');
    }
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final image = await boundary.toImage(pixelRatio: 2);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }
  await redraw(was);
}
