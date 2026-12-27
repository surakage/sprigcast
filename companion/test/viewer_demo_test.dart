// I Watch's demo: everything plays on the phone, nothing is kept, and signing out goes back to the real helper.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/viewer/viewer.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('the demo signs in, shows a streamer and keeps nothing', () async {
    final v = Viewer();
    await v.startDemo();
    expect(v.demo, isTrue);
    expect(v.signedIn, isTrue);
    expect(v.name, 'Demo Viewer');
    expect(v.now?.name, 'SlothBloom');
    final s = v.state!;
    expect(s.live, isTrue);
    expect(s.plays, isTrue);
    expect(s.shopOpen, isTrue);
    expect(s.wild?.name, 'Cinderpup');
    expect(s.partner?.hurt, isTrue);
    expect(s.points, 1250);
    expect(await const FlutterSecureStorage().readAll(), isEmpty);
    v.dispose();
  });

  test('taps play out: buy, heal, catch, swap moves', () async {
    final v = Viewer();
    await v.startDemo();
    v.enter();

    expect(await v.buy('dewberry', 2), isNull);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(v.state!.points, 1250 - 140);
    expect(v.state!.items['dewberry'], 4);

    expect(await v.useItem('dewberry'), isNull);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(v.state!.partner!.hurt, isFalse);
    expect(v.state!.items['dewberry'], 3);

    expect(await v.throwBasket('jar', 4), isNull);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(v.state!.numbers, contains(4));
    expect(v.caught?.num, 4);
    expect(v.state!.baskets['jar'], 9);
    expect(v.state!.wild?.name, 'Rillnewt');

    expect(await v.swapMoves('Headbutt', 'Leaf Swipe'), isNull);
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(v.state!.partner!.moves.map((m) => m.name), contains('Leaf Swipe'));

    expect(await v.buy('moon', 99), isNotNull, reason: 'not enough points');
    v.leave();
    v.dispose();
  });

  test('signing out ends the demo', () async {
    final v = Viewer();
    await v.startDemo();
    await v.signOut();
    expect(v.demo, isFalse);
    expect(v.signedIn, isFalse);
    expect(v.now, isNull);
    v.dispose();
  });

  test('Delete My Data in the demo just ends it', () async {
    final v = Viewer();
    await v.startDemo();
    await v.deleteMine();
    expect(v.demo, isFalse);
    expect(v.signedIn, isFalse);
    v.dispose();
  });
}
