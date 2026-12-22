// The splash (user 2026-12-22): the SlothBloom logo, then SprigCast's, each with its catch phrase; a tap skips it.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/splash.dart';

void main() {
  Widget app() => const MaterialApp(
    home: Splash(child: Scaffold(body: Text('home', key: Key('home')))),
  );

  testWidgets('SlothBloom for 3 s, SprigCast for 3 s, then the app', (tester) async {
    await tester.pumpWidget(app());
    expect(find.text('SlothBloom'), findsOneWidget);
    expect(find.text('Slow and steady, always growing.'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('SprigCast'), findsOneWidget);
    expect(find.text('One show, every shape.'), findsOneWidget);
    await tester.pump(const Duration(seconds: 2));
    await tester.pump(const Duration(seconds: 1));
    final fade = tester.widget<AnimatedOpacity>(find.ancestor(of: find.byKey(const Key('splash')), matching: find.byType(AnimatedOpacity)));
    expect(fade.opacity, 0);
    await tester.tap(find.byKey(const Key('home')));
  });

  testWidgets('a tap skips it', (tester) async {
    await tester.pumpWidget(app());
    await tester.tap(find.byKey(const Key('splash')));
    await tester.pump(const Duration(milliseconds: 600));
    final fade = tester.widget<AnimatedOpacity>(find.ancestor(of: find.byKey(const Key('splash')), matching: find.byType(AnimatedOpacity)));
    expect(fade.opacity, 0);
  });
}
