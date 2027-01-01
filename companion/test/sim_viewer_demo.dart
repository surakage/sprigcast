import 'package:flutter/gestures.dart';
import 'package:flutter/widgets.dart';

Element? _find(bool Function(Widget w) test) {
  Element? got;
  void look(Element e) {
    if (got != null) return;
    if (test(e.widget)) {
      got = e;
      return;
    }
    e.visitChildren(look);
  }

  WidgetsBinding.instance.rootElement!.visitChildren(look);
  return got;
}

Future<void> tap(bool Function(Widget w) test) async {
  final e = _find(test);
  if (e == null) return debugPrint('DEMO nothing to tap');
  await Scrollable.ensureVisible(e, alignment: 0.5);
  await Future<void>.delayed(const Duration(milliseconds: 300));
  final box = e.renderObject! as RenderBox;
  final at = box.localToGlobal(box.size.center(Offset.zero));
  debugPrint('DEMO tap at $at');
  GestureBinding.instance.handlePointerEvent(PointerDownEvent(pointer: 91, position: at));
  await Future<void>.delayed(const Duration(milliseconds: 60));
  GestureBinding.instance.handlePointerEvent(PointerUpEvent(pointer: 91, position: at));
  await Future<void>.delayed(const Duration(milliseconds: 600));
}


