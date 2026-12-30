// iOS starting the app while the phone is locked: nothing is read until it's unlocked.
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/phone_unlocked.dart';

void main() {
  final locked = PlatformException(
    code: 'Unexpected security result code',
    message: 'Code: -25308, Message: User interaction is not allowed.',
    details: -25308,
  );

  /// Starts it with a phone that answers [read]; whether it's done yet, and how often it asked.
  (bool Function(), int Function()) start(Future<void> Function() read) {
    var done = false, asked = 0;
    phoneUnlocked(
      read: () {
        asked++;
        return read();
      },
    ).then((_) => done = true);
    return (() => done, () => asked);
  }

  void state(WidgetTester tester, AppLifecycleState s) {
    tester.binding.handleAppLifecycleStateChanged(s);
    addTearDown(() => tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed));
  }

  final iPhone = TargetPlatformVariant.only(TargetPlatform.iOS);

  testWidgets('waits as long as the phone is locked, then goes on', (tester) async {
    state(tester, AppLifecycleState.inactive);
    var shut = true;
    final (done, _) = start(() async => shut ? throw locked : null);
    await tester.pump(const Duration(minutes: 10));
    await tester.pump();
    expect(done(), isFalse);
    shut = false;
    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(done(), isTrue);
  }, variant: iPhone);

  testWidgets('unlocked, or another problem: no wait', (tester) async {
    final (open, _) = start(() async {});
    final (broken, _) = start(() async => throw PlatformException(code: 'other'));
    await tester.pump();
    expect((open(), broken()), (true, true));
  }, variant: iPhone);

  testWidgets('on screen it never waits for good', (tester) async {
    state(tester, AppLifecycleState.resumed);
    final (done, asked) = start(() async => throw locked);
    for (var i = 0; i < 8; i++) {
      await tester.pump(const Duration(milliseconds: 500));
    }
    expect(done(), isTrue);
    expect(asked(), 7);
  }, variant: iPhone);

  testWidgets('Android never asks', (tester) async {
    final (done, asked) = start(() async => throw locked);
    await tester.pump();
    expect((done(), asked()), (true, 0));
  });
}
