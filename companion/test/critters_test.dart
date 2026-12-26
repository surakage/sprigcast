// Critter Catch in the app: what it asks the PC, when it asks again, the pictures it keeps, and the page's buttons.
import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/critters.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/critters_page.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'critter_pc.dart';
import 'fake_sprigcast.dart';

/// Answers straight from the pretend PC's tables, without a link.
class Desk {
  Desk() {
    addCritters(pc);
  }
  final pc = FakeSprigCast();
  final asked = <String>[];
  Completer<void>? hold;
  int most = 0, now = 0;

  int times(String action) => asked.where((a) => a == action).length;

  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}]) async {
    asked.add(action);
    final error = pc.errors[action];
    if (error != null) throw ApiError('${error['code']}', '${error['message']}');
    if (action == 'crittercatch.picture') {
      most = ++now > most ? now : most;
      await hold?.future;
      await Future<void>.delayed(Duration.zero);
      now--;
    }
    return pc.replies[action]?.call(data) ?? pc.answers[action] ?? {};
  }
}

void main() {
  late Directory folder;
  setUp(() => folder = Directory.systemTemp.createTempSync('critters'));
  tearDown(() => folder.deleteSync(recursive: true));

  test('a PC without Critter Catch, or from before the phone page, has no row', () async {
    final desk = Desk();
    final c = CritterCatch(desk.ask, folder: () async => folder);
    desk.pc.errors['crittercatch.get'] = {'code': 'plugin_missing', 'message': 'Add it first'};
    await c.look();
    expect(c.here, isFalse);
    desk.pc.errors.clear();
    desk.pc.answers['crittercatch.get'] = {'critter': null, 'paused': false, 'top': [], 'keepers': 3};
    await c.look();
    expect(c.here, isFalse);
    desk.pc.answers['crittercatch.get'] = critterVisit();
    await c.look();
    expect(c.here, isTrue);
    expect(desk.asked.toSet(), {'crittercatch.get'}, reason: 'nothing else is asked until the page opens');
  });

  test('only an open page reads again when something changes', () async {
    final desk = Desk();
    final c = CritterCatch(desk.ask, folder: () async => folder);
    await c.look();
    c.changed(['game', 'keepers']);
    expect(desk.asked.length, 1);
    c.open();
    await pumpEventQueue();
    expect(c.guide.length, 151);
    expect(c.top.first.name, 'acornqueen');
    final before = desk.asked.length;
    c.changed(['game']);
    await pumpEventQueue();
    expect(desk.asked.skip(before), ['crittercatch.get']);
    final people = c.people.value;
    c.changed(['keepers']);
    await pumpEventQueue();
    expect(c.people.value, people + 1);
    expect(desk.times('crittercatch.guide'), 1);
    c.shut();
    final shut = desk.asked.length;
    c.changed(['game', 'keepers']);
    await pumpEventQueue();
    expect(desk.asked.length, shut);
  });

  test('a picture is asked once, four at a time, and kept until the art changes', () async {
    final desk = Desk();
    final c = CritterCatch(desk.ask, folder: () async => folder);
    await c.look();
    final all = await Future.wait([for (var n = 1; n <= 20; n++) c.picture(n, false), c.picture(1, false)]);
    expect(all.every((b) => b != null && b.length > 100), isTrue);
    expect(desk.times('crittercatch.picture'), 20);
    expect(desk.most, lessThanOrEqualTo(4));
    expect(c.kept(1, false), isNotNull);
    expect(c.kept(1, true), isNull);

    // the app opened again: from the phone's own copy
    final later = Desk();
    final again = CritterCatch(later.ask, folder: () async => folder);
    await again.look();
    expect(await again.picture(7, false), all[6]);
    expect(later.times('crittercatch.picture'), 0);

    // new art: asked again, and the old copies go
    later.pc.answers['crittercatch.guide'] = {'critters': critterGuide, 'pictures': 'b2'};
    await again.look();
    expect(await again.picture(7, false), isNotNull);
    expect(later.times('crittercatch.picture'), 1);
    expect(Directory('${folder.path}/critters').listSync().map((d) => d.path.split('/').last), ['b2']);
  });

  test('pictures saved at the same time all stay on the phone', () async {
    for (var i = 0; i < 40; i++) {
      final mine = Directory('${folder.path}/$i')..createSync();
      final c = CritterCatch(Desk().ask, folder: () async => mine);
      await c.look();
      await Future.wait([for (var n = 1; n <= 20; n++) c.picture(n, false)]);
      expect(Directory('${mine.path}/critters').listSync(recursive: true).whereType<File>().length, 20);
    }
  });

  test('a picture that fails is asked again the next time, and the line moves on', () async {
    final desk = Desk();
    final c = CritterCatch(desk.ask, folder: () async => folder);
    await c.look();
    desk.pc.errors['crittercatch.picture'] = {'code': 'failed', 'message': 'busy'};
    expect(await Future.wait([for (var n = 1; n <= 9; n++) c.picture(n, false)]), everyElement(isNull));
    desk.pc.errors.clear();
    expect(await c.picture(3, false), isNotNull);
  });

  Future<(FakeSprigCast, CompanionModel)> open(WidgetTester tester, {Map<String, dynamic>? game}) async {
    tester.view.physicalSize = const Size(412, 892) * 2;
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final pc = FakeSprigCast();
    addCritters(pc);
    if (game != null) pc.answers['crittercatch.get'] = game;
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: CrittersPage(model: model),
      ),
    );
    model.client.connect();
    await settle(tester);
    addTearDown(() => model.client.close());
    return (pc, model);
  }

  Future<void> close(WidgetTester tester, CompanionModel model) async {
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 25));
  }

  Iterable<String> asked(FakeSprigCast pc) =>
      pc.got.map((m) => '${m['do']}').where((a) => a.startsWith('crittercatch.'));

  testWidgets('Now: the critter, and End Visit turns into Send A Critter', (tester) async {
    final (pc, model) = await open(tester);
    expect(find.text('Bellowhound'), findsOneWidget);
    expect(find.text('62%'), findsOneWidget);
    expect(find.byKey(const Key('critterSend')), findsNothing);
    pc.answers['crittercatch.end'] = critterVisit(out: false);
    await tester.tap(find.byKey(const Key('critterEnd')));
    await settle(tester);
    expect(asked(pc), contains('crittercatch.end'));
    expect(find.text('No Critter Out'), findsOneWidget);
    expect(find.byKey(const Key('critterSend')), findsOneWidget);
    // it couldn't come: the PC's own words are shown
    pc.errors['crittercatch.spawn'] = {'code': 'not_allowed', 'message': 'Bellowhound is still here.'};
    await tester.tap(find.byKey(const Key('critterSend')));
    await settle(tester);
    expect(find.text('Bellowhound is still here.'), findsOneWidget);
    await close(tester, model);
  });

  testWidgets('a change on the PC shows by itself', (tester) async {
    final (pc, model) = await open(tester);
    pc.answers['crittercatch.get'] = critterVisit(out: false, paused: true);
    pc.event('crittercatch.changed', {
      'what': ['game'],
    });
    await settle(tester);
    expect(find.text('Visits Are Paused'), findsOneWidget);
    expect(find.text('Resume'), findsOneWidget);
    await close(tester, model);
  });

  testWidgets('the shop: prices to look at, nothing to press; an older SprigCast has no row', (tester) async {
    final (pc, model) = await open(tester);
    await tester.tap(find.byKey(const Key('shopPrices')));
    await settle(tester);
    expect(find.text('The shop is open'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('price-moon')), matching: find.text('400')), findsOneWidget);
    expect(find.text('Buy'), findsNothing);
    pc.answers['crittercatch.shop'] = {'open': false, 'items': critterItems};
    pc.event('crittercatch.changed', {
      'what': ['keepers'],
    });
    await settle(tester);
    expect(find.text('The shop is closed'), findsOneWidget);
    await close(tester, model);
  });

  test('an older SprigCast has no shop', () async {
    final desk = Desk();
    desk.pc.errors['crittercatch.shop'] = {'code': 'unknown_action', 'message': 'no'};
    final c = CritterCatch(desk.ask, folder: () async => folder);
    await c.look();
    c.open();
    await pumpEventQueue();
    expect(c.shop, isNull);
    expect(c.top, isNotEmpty);
  });

  testWidgets('viewers: found by name, more on scrolling, and one opens', (tester) async {
    final (pc, model) = await open(tester);
    await tester.tap(find.text('Viewers'));
    await settle(tester);
    int pages() => pc.got.where((m) => m['do'] == 'crittercatch.keepers' && (m['data'] as Map)['offset'] == 50).length;
    expect(pages(), 0);
    await tester.drag(find.byType(Scrollable).last, const Offset(0, -6000));
    await settle(tester);
    expect(pages(), 1);
    await tester.drag(find.byType(Scrollable).last, const Offset(0, -6000));
    await settle(tester);
    expect(find.text('JustJoined'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('findKeeper')), 'mossy');
    await tester.pump(const Duration(milliseconds: 350));
    await settle(tester);
    expect(find.text('JustJoined'), findsNothing);
    await tester.tap(find.text('MossyMika'));
    await settle(tester);
    expect(find.text('Grows At Lv 36'), findsOneWidget);
    expect(find.text('97 of 156'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('has-jar')), matching: find.text('× 12')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('journal')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('journal')));
    await settle(tester);
    expect(find.text('67 of 151'), findsOneWidget);
    await tester.tap(find.text('Missing'));
    await settle(tester);
    expect(find.text('Not Yet'), findsWidgets);
    await close(tester, model);
  });

  testWidgets('the guide: by name, number, type and rarity; a form opens its own page', (tester) async {
    final (_, model) = await open(tester);
    await tester.tap(find.text('Guide'));
    await settle(tester);
    final box = find.byKey(const Key('findCritter'));
    await tester.enterText(box, '#5');
    await settle(tester);
    expect(find.text('Bellowhound'), findsOneWidget);
    await tester.enterText(box, 'zzz');
    await settle(tester);
    expect(find.text('No critter matches.'), findsOneWidget);
    await tester.enterText(box, '');
    await tester.tap(find.byKey(const Key('guideRarity')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('rarity-guardian')));
    await settle(tester);
    expect(
      find
          .byType(CritterArt)
          .evaluate()
          .map((e) => critterGuide[(e.widget as CritterArt).number - 1]['rarity'])
          .toSet(),
      {'guardian'},
    );
    await tester.enterText(box, 'bellow');
    await tester.tap(find.byKey(const Key('guideRarity')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('rarity-')));
    await settle(tester);
    await tester.tap(find.text('Bellowhound'));
    await settle(tester);
    expect(find.text('#005 Bellowhound'), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('form-4')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('form-4')));
    await settle(tester);
    expect(find.text('#004 ${critterGuide[3]['name']}'), findsOneWidget);
    await close(tester, model);
  });
}

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 5; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 15)));
    await tester.pump(const Duration(milliseconds: 250));
  }
}
