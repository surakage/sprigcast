import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/home.dart';

MediaQueryData _screen(double w, double h, [List<DisplayFeature> f = const []]) =>
    MediaQueryData(size: Size(w, h), displayFeatures: f);

void main() {
  test('phones get tabs, wide screens two panes, cover screens a slim bar', () {
    expect(Shape.of(_screen(412, 892)).wide, isFalse); // Galaxy S25 Ultra
    expect(Shape.of(_screen(412, 892)).short, isFalse);
    expect(Shape.of(_screen(360, 380)).short, isTrue); // Z Flip cover screen
    expect(Shape.of(_screen(673, 841)).wide, isTrue); // Fold opened
    expect(Shape.of(_screen(892, 412)).wide, isTrue); // phone turned sideways
  });

  test('a Surface Duo across both screens splits at the hinge', () {
    const hinge = Rect.fromLTWH(540, 0, 34, 720);
    final s = Shape.of(
      _screen(1114, 720, const [
        DisplayFeature(bounds: hinge, type: DisplayFeatureType.hinge, state: DisplayFeatureState.postureFlat),
      ]),
    );
    expect(s.wide, isTrue);
    expect(s.hinge, hinge);
  });

  test('a flat fold line across the top of a Flip does not split sideways', () {
    final s = Shape.of(
      _screen(412, 892, const [
        DisplayFeature(
          bounds: Rect.fromLTWH(0, 446, 412, 0),
          type: DisplayFeatureType.fold,
          state: DisplayFeatureState.postureHalfOpened,
        ),
      ]),
    );
    expect(s.hinge, isNull);
    expect(s.wide, isFalse);
  });
}
