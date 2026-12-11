// Stream Details sheet: Twitch/YouTube/Kick title, category and tags through the PC (details.*). SHOTS=dir saves
// pictures.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/golive/live_screens.dart' show DetailsStep;
import 'package:sprigcast_companion/golive/phone_details.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup;
import 'package:sprigcast_companion/golive/sign_in.dart' show SignInProblem;
import 'package:sprigcast_companion/ui/details_sheet.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

class FakePc {
  final asked = <Map<String, dynamic>>[];
  final details = <String, Map<String, dynamic>>{
    'twitch': {
      'title': 'Cozy farming, chat picks the crops',
      'category': {'id': '509658', 'name': 'Just Chatting'},
      'tags': ['Cozy', 'English'],
      'canCategory': true,
      'canTags': true,
      'limits': {'title': 140, 'tags': 10, 'tagLength': 25},
    },
    'youtube': {
      'title': 'Cozy farming stream',
      'description': 'Chill farming with chat.',
      'privacy': 'public',
      'videoCategoryId': '20',
      'videoCategories': [
        {'id': '20', 'name': 'Gaming'},
        {'id': '22', 'name': 'People & Blogs'},
      ],
      'tags': ['farming'],
      'canCategory': true,
      'canTags': true,
      'waiting': true,
      'limits': {'title': 100, 'tagLetters': 500},
    },
  };

  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}]) async {
    asked.add({'do': action, ...data});
    final p = '${data['platform']}';
    switch (action) {
      case 'details.get':
        if (p == 'kick') throw ApiError('not_allowed', 'Not signed in.', {'reason': 'not_signed_in'});
        return details[p]!;
      case 'details.categories':
        return {
          'categories': [
            {'id': '1', 'name': 'Stardew Valley'},
            {'id': '2', 'name': 'Story Games'},
          ],
        };
      case 'details.set':
        final d = details[p]!;
        if (data.containsKey('title')) d['title'] = data['title'];
        if (data.containsKey('tags')) d['tags'] = data['tags'];
        if (data['categoryId'] == '1') d['category'] = {'id': '1', 'name': 'Stardew Valley'};
        return d;
    }
    return {};
  }
}

void main() {
  setUpAll(() async {
    FlutterSecureStorage.setMockInitialValues({});
    await loadFonts();
  });

  for (final (name, size) in [('320', const Size(320, 640)), ('412', const Size(412, 915))]) {
    for (final dark in [true, false]) {
      final tag = '${dark ? 'dark' : 'light'}-$name';
      Future<void> shot(WidgetTester tester, String what) async {
        final shots = Platform.environment['SHOTS'];
        if (shots == null) return;
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final png = await (await boundary.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/$what-$tag.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      testWidgets('details sheet edits and saves, $tag', (tester) async {
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        final pc = FakePc();
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: Scaffold(
                body: Builder(
                  builder: (context) => Center(
                    child: TextButton(onPressed: () => showDetailsSheet(context, pc.ask), child: const Text('open')),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.tap(find.text('open'));
        await tester.pumpAndSettle();
        expect(find.text('Stream Details'), findsOneWidget);
        expect(find.text('Just Chatting'), findsOneWidget);
        expect(find.text('Cozy'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await shot(tester, 'details-twitch');

        // change the title, swap the category, add a tag, save only what changed
        await tester.enterText(find.byKey(const Key('detailsTitle')), 'Stardew with chat');
        await tester.enterText(find.byKey(const Key('detailsSearch')), 'st');
        await tester.pump(const Duration(milliseconds: 400));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('category-1')));
        await tester.pump();
        await tester.ensureVisible(find.byKey(const Key('detailsTag')));
        await tester.enterText(find.byKey(const Key('detailsTag')), '#Farming');
        await tester.tap(find.byKey(const Key('detailsAddTag')));
        await tester.pump();
        expect(find.text('Farming'), findsOneWidget);
        await tester.ensureVisible(find.byKey(const Key('detailsSave')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('detailsSave')));
        await tester.pumpAndSettle();
        final set = pc.asked.lastWhere((a) => a['do'] == 'details.set');
        expect(set['platform'], 'twitch');
        expect(set['title'], 'Stardew with chat');
        expect(set['categoryId'], '1');
        expect(set['tags'], ['Cozy', 'English', 'Farming']);
        expect(find.text('Saved on Twitch'), findsOneWidget);
        await shot(tester, 'details-saved');

        // YouTube: description, who can watch, its own categories
        await tester.ensureVisible(find.byKey(const Key('pick-youtube')));
        await tester.tap(find.byKey(const Key('pick-youtube')));
        await tester.pumpAndSettle();
        expect(find.text('Gaming'), findsOneWidget);
        expect(find.text('Who Can Watch'), findsOneWidget);
        expect(find.text('Made for Kids'), findsNothing, reason: "the PC's details carry no audience or delay");
        await shot(tester, 'details-youtube');

        // Kick, not signed in on the PC: says where to sign in
        await tester.ensureVisible(find.byKey(const Key('pick-kick')));
        await tester.tap(find.byKey(const Key('pick-kick')));
        await tester.pumpAndSettle();
        expect(find.textContaining('Sign In to Kick on Your PC'), findsOneWidget);
        await shot(tester, 'details-kick');
        expect(tester.takeException(), isNull);
      });

      testWidgets('Go Live step: only signed-in places, Next saves then goes on, $tag', (tester) async {
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        final pc = FakePc();
        var next = 0;
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: DetailsStep(ask: pc.ask, places: const ['twitch', 'youtube'], onNext: () => next++),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Stream Details'), findsWidgets);
        expect(find.byKey(const Key('pick-kick')), findsNothing);
        expect(find.byTooltip('Close'), findsNothing);
        expect(tester.takeException(), isNull);
        await shot(tester, 'details-step');
        await tester.enterText(find.byKey(const Key('detailsTitle')), 'Phone stream with chat');
        await tester.ensureVisible(find.byKey(const Key('detailsNext')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('detailsNext')));
        await tester.pumpAndSettle();
        expect(pc.asked.lastWhere((a) => a['do'] == 'details.set')['title'], 'Phone stream with chat');
        expect(next, 1);
      });
      testWidgets('Go Live step, YouTube on the phone: audience, delay and rewind, $tag', (tester) async {
        tester.view.physicalSize = size * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        FlutterSecureStorage.setMockInitialValues({});
        final setup = GoSetup()..setTitle('Testing SprigCast Mobile');
        final phone = PhoneDetails(setup);
        var next = 0;
        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: DetailsStep(ask: phone.ask, places: const ['youtube'], onNext: () => next++),
            ),
          ),
        );
        await tester.pumpAndSettle();
        for (final t in ['Description', 'Category', 'Who Can Watch', 'Made for Kids', 'Stream Delay']) {
          expect(find.text(t), findsOneWidget, reason: t);
        }
        expect(tester.takeException(), isNull);
        await shot(tester, 'details-phone-youtube');
        await tester.ensureVisible(find.byKey(const Key('detailsKids')));
        await tester.tap(find.descendant(of: find.byKey(const Key('detailsKids')), matching: find.text('Yes')));
        await tester.pumpAndSettle();
        expect(find.textContaining('turns off chat and comments'), findsOneWidget);
        await tester.ensureVisible(find.byKey(const Key('detailsLatency')));
        await tester.tap(find.descendant(of: find.byKey(const Key('detailsLatency')), matching: find.text('Low')));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.byKey(const Key('detailsDvr')));
        await tester.tap(find.descendant(of: find.byKey(const Key('detailsDvr')), matching: find.text('Off')));
        await tester.pumpAndSettle();
        await shot(tester, 'details-phone-youtube-picked');
        await tester.ensureVisible(find.byKey(const Key('detailsNext')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('detailsNext')));
        await tester.pumpAndSettle();
        expect((setup.ytKids, setup.ytLatency, setup.ytDvr), (true, 'low', false));
        expect(setup.ytPrivacy, isNull, reason: 'Who Can Watch was not changed');
        expect(next, 1);
      });
    }
  }

  test('phone details: YouTube waits on the phone, a place with no sign-in says where to sign in', () async {
    FlutterSecureStorage.setMockInitialValues({});
    final setup = GoSetup();
    final d = PhoneDetails(setup);
    await d.ask('details.set', {
      'platform': 'youtube',
      'title': 'From my phone',
      'description': 'hi',
      'tags': ['cozy'],
      'videoCategoryId': '22',
    });
    final got = await d.ask('details.get', {'platform': 'youtube'});
    expect((got['title'], got['description'], got['videoCategoryId']), ('From my phone', 'hi', '22'));
    expect(got['tags'], ['cozy']);
    expect(setup.ytTags, ['cozy']);
    expect((got['madeForKids'], got['latency'], got['dvr']), (false, 'normal', true));
    expect((setup.ytKids, setup.ytLatency, setup.ytDvr), (null, null, null), reason: 'nothing picked yet');
    await d.ask('details.set', {'platform': 'youtube', 'madeForKids': true, 'latency': 'low', 'dvr': false});
    expect((setup.ytKids, setup.ytLatency, setup.ytDvr), (true, 'low', false));
    final again = GoSetup();
    await again.load();
    expect((again.ytKids, again.ytLatency, again.ytDvr), (true, 'low', false));
    expect(() => d.ask('details.get', {'platform': 'twitch'}), throwsA(isA<SignInProblem>()));
    setup
      ..saveKey('twitch', 'live_1', null)
      ..keepSignIn('twitch', 'refresh');
    expect(setup.detailsPlaces, ['twitch']);
    setup.saveKey('twitch', 'live_2', null);
    expect(setup.detailsPlaces, isEmpty, reason: 'a new key drops the old sign-in');
  });
}
