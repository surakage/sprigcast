// A viewer's side of the app: the pass, the room, taps that play once, and what the pages do with SprigCast's answers.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/ui/viewer_home.dart';
import 'package:sprigcast_companion/ui/viewer_start.dart';
import 'package:sprigcast_companion/viewer/guide.dart';
import 'package:sprigcast_companion/viewer/viewer.dart';

import 'viewer_fake.dart';

const sloth = Streamer('100', 'SlothBloom');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({'firstRunSeenViewer': 'yes'}));

  Future<Viewer> ready(FakeHelper h, {bool room = true}) async {
    final v = h.viewer();
    await v.signIn('twitch');
    if (room) v.enter();
    await v.watch(sloth);
    await pumpEventQueue();
    addTearDown(v.dispose);
    return v;
  }

  test('the guide the phone carries is made from the critters SprigCast has now', () {
    final r = Process.runSync('python3', ['tool/critter_pack.py', 'check']);
    expect(r.exitCode, 0, reason: '${r.stdout}${r.stderr}');
  });

  test('stats and moves come out as in SprigCast', () async {
    await critterGuide.load();
    expect(critterGuide.all.length, 151);
    // (critter_battle.stats_at and moves_at gave these)
    for (final (n, level, stats, moves) in [
      (1, 5, [100, 33, 39, 30], ['Scratch', 'Leaf Swipe']),
      (2, 24, [158, 61, 73, 53], ['Root Hold', 'Vine Whip', 'Headbutt', 'Fern Ear Fan']),
      (5, 33, [156, 96, 64, 60], ['Flame Burst', 'Headbutt', 'Deep Breath Bark', 'Smoke Screen']),
      (100, 50, [130, 78, 50, 61], ['Headbutt', 'Smoke Screen', 'Fire Slam', 'Inferno Roar']),
      (151, 50, [220, 146, 118, 146], ['Old Charm', 'Haunt', 'Spirit Storm', 'Foxfire Tails']),
    ]) {
      expect(critterGuide.statsAt(n, level), stats, reason: '#$n');
      expect([for (final m in critterGuide.movesAt(n, level)) m.name], moves, reason: '#$n');
    }
    for (final c in critterGuide.all) {
      expect(await critterGuide.picture(c.number, false), isNotNull, reason: c.name);
    }
  });

  test('signing in keeps who they are; signing out forgets it all', () async {
    final h = FakeHelper();
    final v = await ready(h, room: false);
    await v.setWatching(true);
    final again = h.viewer();
    await again.load();
    expect((again.place, again.name, again.signedIn, again.watching), ('twitch', 'MossyMika', true, true));
    expect((again.now!.name, again.now!.num, again.now!.level), ('SlothBloom', 2, 24));
    await v.signOut();
    final after = h.viewer();
    await after.load();
    expect(after.signedIn, isFalse);
    expect(after.streamers, isEmpty);
  });

  test('a journal reads as numbers, Glimmers and levels', () async {
    final v = await ready(FakeHelper()..state = viewerState(caught: [1, 2, 3, 4, 151]), room: false);
    final s = v.state!;
    expect(s.numbers, {1, 2, 3, 4, 151});
    expect(s.glimmers, {4, 151});
    expect(s.levels, {1: 6, 2: 7, 3: 8, 151: 6}, reason: 'a level that is not known is left out');
    expect(s.baskets, {'jar': 10});
    expect([for (final m in s.partner!.spare) m.name], isNot(contains('Headbutt')));
  });

  test('one connection, only while On Stream is open', () async {
    final h = FakeHelper();
    final v = await ready(h, room: false);
    expect(h.rooms, isEmpty);
    v.enter();
    await pumpEventQueue();
    expect(h.rooms.length, 1);
    expect(h.asked.last, 'room 100 Bearer p1');
    v.setAway(true);
    expect(h.room.left, isTrue);
    v.setAway(false);
    await pumpEventQueue();
    expect(h.rooms.length, 2);
    v.leave();
    expect(h.room.left, isTrue);
  });

  test('a tap goes once, and a refusal is said in our own words', () async {
    final h = FakeHelper();
    final v = await ready(h);
    expect(await v.sendPartner(), isNull);
    expect(h.sent.single['act'], {'kind': 'catch', 'partner': true});
    expect('${h.sent.single['id']}', matches(r'^[A-Za-z0-9_-]{8,32}$'));
    h.refuse = 'one moment: try again in a couple of seconds';
    expect(await v.throwBasket('jar', 5), 'One moment. Try again in a couple of seconds.');
    h.refuse = 'some words the app has never seen';
    expect(await v.sendPartner(), "That didn't work. Try again in a moment.");
    expect(h.sent.any((m) => jsonEncode(m).contains('bits')), isFalse, reason: 'never Bits from the app');
  });

  test('a tap whose answer was lost goes again under the same id', () async {
    final h = FakeHelper()..answers = false;
    final v = await ready(h);
    final tap = v.throwBasket('jar', 5);
    await pumpEventQueue();
    await h.room.close(1006);
    h.answers = true;
    expect(await tap, isNull);
    expect(h.sent.length, 2);
    expect(h.sent[0], h.sent[1]);
  });

  test('turned off by the streamer, or open on more phones: it stops trying', () async {
    for (final code in [4404, 4409]) {
      final h = FakeHelper();
      final v = await ready(h);
      await h.room.close(code);
      await Future<void>.delayed(const Duration(seconds: 3));
      expect(h.rooms.length, 1, reason: '$code');
      expect(v.problem, isNotNull);
    }
  });

  test('health and moves come back with time', () {
    MyPartner hit(int ago) => MyPartner.from({
      ...viewerPartner,
      'hurt': [500, nowSeconds - ago],
      'used': [
        ['Headbutt', 1000, nowSeconds - ago, 20],
      ],
    });
    expect(hit(0).health, closeTo(0.5, 0.01));
    expect(hit(0).left('Headbutt'), (0, 20));
    expect(hit(450).health, closeTo(0.75, 0.01));
    expect(hit(900).hurt, isFalse);
    expect(hit(900).left('Headbutt')!.$1, inInclusiveRange(9, 10));
    expect(hit(1800).tired, isFalse);
    expect(MyPartner.from(viewerPartner).health, 1);
  });

  test('deleting asks every streamer, then signs out', () async {
    final h = FakeHelper();
    final v = await ready(h, room: false);
    await v.watch(const Streamer('101', 'SlothTown'));
    h.asked.clear();
    await v.deleteMine();
    expect(h.asked.where((a) => a.startsWith('/v1/me')), ['/v1/me 101', '/v1/me 100']);
    expect(v.signedIn, isFalse);
    expect(v.streamers, isEmpty);
  });

  test('a pass that ended is made again; a sign-in that ended says so', () async {
    final h = FakeHelper();
    final v = await ready(h);
    await h.room.close(4401);
    await Future<void>.delayed(const Duration(seconds: 3));
    expect(h.rooms.length, 2);
    expect(h.asked.last, 'room 100 Bearer p2');
    h.ranOut = true;
    await h.room.close(4401);
    await Future<void>.delayed(const Duration(seconds: 3));
    expect(v.ranOut, isTrue);
    expect(h.rooms.length, 2);
  });

  test('a catch shows once SprigCast put it in the journal, and only one thrown from here', () async {
    final h = FakeHelper()..state = viewerState(caught: [1, 2]);
    final v = await ready(h);
    h.room.say({
      'type': 'state',
      ...viewerState(caught: [1, 2, 9]),
    });
    await pumpEventQueue();
    expect(v.caught, isNull, reason: 'that one came from chat');
    await v.throwBasket('jar', 5);
    h.room.say({
      'type': 'state',
      ...viewerState(caught: [1, 2, 9]),
    });
    await pumpEventQueue();
    expect(v.caught, isNull);
    h.room.say({
      'type': 'state',
      ...viewerState(caught: [1, 2, 5, 9]),
    });
    await pumpEventQueue();
    expect(v.caught, (num: 5, glimmer: false, level: 21, fresh: true));
  });

  group('the pages', () {
    Future<(FakeHelper, Viewer)> open(WidgetTester tester, Map<String, dynamic> state, {int tab = 0}) async {
      tester.view.physicalSize = const Size(412, 892);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      Canopy.use(true);
      final h = FakeHelper()..state = state;
      final v = h.viewer();
      await tester.runAsync(() async {
        await critterGuide.load();
        await v.signIn('twitch');
        await v.watch(sloth);
      });
      await tester.pumpWidget(
        MaterialApp(
          theme: Canopy.theme(),
          home: ViewerHome(viewer: v, onStream: () {}, tab: tab),
        ),
      );
      await settle(tester);
      return (h, v);
    }

    Future<void> close(WidgetTester tester, Viewer v) async {
      await tester.pumpWidget(const SizedBox());
      v.dispose();
      await tester.pump(const Duration(seconds: 30));
    }

    testWidgets('a tablet: the first screen fills it', (tester) async {
      tester.view.physicalSize = const Size(1024, 1366);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: WelcomePage(onStream: () {}, onWatch: () {}),
        ),
      );
      await settle(tester);
      expect(tester.getCenter(find.text('Welcome To SprigCast')).dx, closeTo(512, 2));
      expect(tester.getBottomLeft(find.text('I Watch')).dy, greaterThan(683));
    });

    testWidgets('no partner yet: pick a starter', (tester) async {
      final (h, v) = await open(tester, viewerState(partner: false, caught: []));
      expect(find.text('Pick Your Starter'), findsOneWidget);
      await tester.tap(find.byKey(const Key('starter-4')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('chooseStarter')));
      await settle(tester);
      expect(h.sent.single, containsPair('num', 4));
      expect(h.sent.single, containsPair('starter', true));
      await close(tester, v);
    });

    testWidgets('swap a move', (tester) async {
      final (h, v) = await open(tester, viewerState());
      await tester.tap(find.byKey(const Key('swapMoves')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('into-Scratch')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('out-Headbutt')));
      await settle(tester);
      expect(h.sent.single['act'], {'kind': 'swap', 'out': 'Headbutt', 'in': 'Scratch'});
      expect(find.byKey(const Key('out-Headbutt')), findsNothing, reason: 'the sheet closed');
      await close(tester, v);
    });

    testWidgets('any caught critter becomes the partner', (tester) async {
      final (h, v) = await open(tester, viewerState(caught: [1, 2, 5]), tab: 1);
      await tester.tap(find.text('Bellowhound'));
      await settle(tester);
      await tester.tap(find.byKey(const Key('makePartner')));
      await settle(tester);
      expect(h.sent.single, containsPair('num', 5));
      expect(h.sent.single, containsPair('type', 'pick'));
      await close(tester, v);
    });

    testWidgets('send the partner, throw, catch, make it the partner', (tester) async {
      final (h, v) = await open(tester, viewerState(caught: [1, 2]), tab: 2);
      expect(find.text('Send ${critterGuide.critter(2)!.name} In'), findsOneWidget);
      await tester.tap(find.byKey(const Key('sendPartner')));
      await settle(tester);
      h.room.say({'type': 'told', 'text': 'Your partner hit it.'});
      await settle(tester);
      expect(find.text('Your partner hit it.'), findsOneWidget);
      await tester.pump(const Duration(seconds: 6)); // the message goes
      await settle(tester);
      await tester.tap(find.byKey(const Key('throwBasket')));
      await settle(tester);
      expect(h.sent.last['act'], {'kind': 'catch', 'jar': 'jar'});
      h.room.say({
        'type': 'state',
        ...viewerState(caught: [1, 2, 5], bag: {'jar': 9}),
      });
      await settle(tester);
      expect(find.text('You Caught Bellowhound!'), findsOneWidget);
      await tester.tap(find.byKey(const Key('makePartner')));
      await settle(tester);
      expect(h.sent.last, containsPair('num', 5));
      expect(find.text('You Caught Bellowhound!'), findsNothing);
      await close(tester, v);
    });

    testWidgets('an empty bag throws nothing; one not filled yet does', (tester) async {
      final (h, v) = await open(tester, viewerState(bag: {}), tab: 2);
      expect(find.byKey(const Key('throwBasket')), findsNothing);
      expect(find.byKey(const Key('toShop')), findsOneWidget);
      h.room.say({'type': 'state', ...viewerState()..remove('acorn')});
      await settle(tester);
      await tester.tap(find.byKey(const Key('throwBasket')));
      await settle(tester);
      expect(h.sent.single['act'], {'kind': 'catch', 'jar': 'jar'});
      await close(tester, v);
    });

    testWidgets('the picked Basket is the one thrown', (tester) async {
      final (h, v) = await open(tester, viewerState(bag: {'jar': 2, 'honey': 1}), tab: 2);
      await tester.tap(find.byKey(const Key('basket-moon'))); // none left: not picked
      await tester.tap(find.byKey(const Key('basket-honey')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('throwBasket')));
      await settle(tester);
      expect(h.sent.single['act'], {'kind': 'catch', 'jar': 'honey'});
      await close(tester, v);
    });

    testWidgets('buy in the shop: no more than the points allow', (tester) async {
      final (h, v) = await open(tester, viewerState(bag: {'jar': 2}, points: 450), tab: 3);
      await tester.tap(find.text('Shop'));
      await settle(tester);
      await tester.tap(find.byKey(const Key('buy-honey')));
      await settle(tester);
      for (var i = 0; i < 3; i++) {
        await tester.tap(find.byKey(const Key('more')));
        await settle(tester);
      }
      await tester.tap(find.byKey(const Key('buyNow')), warnIfMissed: false); // 4 cost 600
      await settle(tester);
      expect(h.sent, isEmpty);
      await tester.tap(find.byKey(const Key('fewer')));
      await settle(tester);
      await tester.tap(find.byKey(const Key('buyNow')));
      await settle(tester);
      expect(h.sent.single['act'], {'kind': 'catch', 'buy': 'honey', 'n': 3});
      await close(tester, v);
    });

    testWidgets('what they have comes first in the Bag', (tester) async {
      final (_, v) = await open(tester, viewerState(bag: {'honey': 1}, items: {'dewberry': 2}), tab: 3);
      double y(String id) => tester.getTopLeft(find.byKey(Key('own-$id'))).dy;
      expect([y('honey'), y('dewberry'), y('jar')], [y('honey'), y('dewberry'), y('jar')]..sort());
      expect(
        find.text('Not In Your Bag Yet').evaluate().length + find.text('NOT IN YOUR BAG YET').evaluate().length,
        1,
      );
      await close(tester, v);
    });

    testWidgets('a healing item goes only where it helps', (tester) async {
      final items = {'dewberry': 2, 'coolmint': 1, 'warmstone': 1};
      final (h, v) = await open(tester, viewerState(items: items, hurt: hurtPartner()), tab: 3);
      final mint = find.byKey(const Key('use-coolmint')), list = find.byType(Scrollable).last;
      await tester.scrollUntilVisible(mint, 120, scrollable: list);
      await settle(tester);
      expect(v.state!.partner!.helps(critterGuide.items.firstWhere((i) => i.id == 'warmstone')), isFalse);
      await tester.tap(find.byKey(const Key('use-coolmint')));
      await settle(tester);
      expect(h.sent.single['act'], {'kind': 'catch', 'use': 'coolmint'});
      await close(tester, v);
    });

    testWidgets('another streamer, found by name', (tester) async {
      final (h, v) = await open(tester, viewerState());
      await tester.tap(find.byKey(const Key('watching')));
      await settle(tester);
      await tester.enterText(find.byKey(const Key('findStreamer')), 'slotht');
      await tester.pump(const Duration(milliseconds: 600));
      await settle(tester);
      await tester.tap(find.byKey(const Key('streamer-101')));
      await settle(tester);
      expect(v.now!.name, 'SlothTown');
      expect(h.asked.last, '/v1/state 101');
      expect(v.streamers.map((s) => s.name), ['SlothTown', 'SlothBloom']);
      await close(tester, v);
    });
  });
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
    await tester.pump(const Duration(milliseconds: 200));
  }
}
