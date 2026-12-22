import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/form.dart';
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

  test("an open iPhone Duo is a fold, not an iPad, and its band splits the screen only while half closed", () {
    addTearDown(() => duoFold.value = null);
    final flat = readFold({'x': 455.5, 'y': 0, 'width': 40, 'height': 669, 'active': false})!;
    var s = Shape.of(_screen(951, 669, [flat]));
    expect(s.form.kind, FormFactor.foldOpen);
    expect(s.hinge, isNull, reason: 'flat: the sides meet in the middle');
    final half = readFold({'x': 455.5, 'y': 0, 'width': 40, 'height': 669, 'active': true})!;
    s = Shape.of(_screen(951, 669, [half]));
    expect(s.hinge, const Rect.fromLTWH(455.5, 0, 40, 669));
    // upright and half closed: picture above, controls below
    final across = readFold({'x': 0, 'y': 455.5, 'width': 669, 'height': 40, 'active': true})!;
    expect(Shape.of(_screen(669, 951, [across])).form.kind, FormFactor.tabletop);
    expect(readFold(null), isNull);
    expect(Shape.of(_screen(669, 951, [])).form.kind, FormFactor.tablet, reason: 'a small tablet that big stays one');
  });
}
