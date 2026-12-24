// Stream Details sheet: Twitch/YouTube/Kick title, category and tags through the PC (details.*). SHOTS=dir saves
// pictures.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/golive/phone_details.dart';
import 'package:sprigcast_companion/golive/phone_live.dart' show GoSetup;
import 'package:sprigcast_companion/golive/sign_in.dart' show SignInProblem;
import 'package:sprigcast_companion/ui/details_sheet.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'sign_in_test.dart' show FakeYoutube;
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
    }
  }

  // User 2026-12-23: "let it fill in the last data like how the pc version does it instead of it being blank each time"
  group('Kick on the phone fills in its last title and category', () {
    late Map<String, dynamic> channel;
    late List<Object?> saved;
    PhoneDetails phone(GoSetup setup) => PhoneDetails(
      setup,
      signIn: () => FakeYoutube((method, url, json) {
        if (url.contains('token')) return {'access_token': 'at'};
        if (url.contains('categories')) {
          return {
            'data': [
              {'id': 15, 'name': 'Just Chatting'},
            ],
          };
        }
        if (method == 'PATCH') saved.add(json);
        return {
          'data': [channel],
        };
      }),
    );
    // what Kick says while the channel is offline: no title, and a category with no name
    Map<String, dynamic> offline(String slug) => {
      'slug': slug,
      'stream_title': '',
      'category': {'id': 0, 'name': ''},
    };
    Future<GoSetup> opened() async {
      final s = GoSetup();
      await s.load();
      return s..keepSignIn('kick', 'refresh');
    }

    setUp(() {
      FlutterSecureStorage.setMockInitialValues({});
      channel = offline('sloth');
      saved = [];
    });

    test('saved while offline: there again after the app was closed', () async {
      final d = phone(await opened());
      expect((await d.ask('details.get', {'platform': 'kick'}))['title'], '', reason: 'nothing saved yet');
      await d.ask('details.categories', {'platform': 'kick', 'query': 'just'});
      final now = await d.ask('details.set', {'platform': 'kick', 'title': 'Cozy night', 'categoryId': '15'});
      expect(saved.single, {'stream_title': 'Cozy night', 'category_id': 15});
      expect(now['title'], 'Cozy night');

      final next = phone(await opened());
      var got = await next.ask('details.get', {'platform': 'kick'});
      expect(got['title'], 'Cozy night');
      expect(got['category'], {'id': '15', 'name': 'Just Chatting'});
      expect(got['note'], isNotNull, reason: 'it says these are the last ones');
      // a new title alone keeps the category
      got = await next.ask('details.set', {'platform': 'kick', 'title': 'Late night'});
      expect((got['title'], (got['category'] as Map)['name']), ('Late night', 'Just Chatting'));
      // the category taken away stays away
      got = await next.ask('details.set', {'platform': 'kick', 'categoryId': ''});
      expect((got['title'], got['category']), ('Late night', null));
    });

    test("what Kick says while live wins and is remembered; another account doesn't get it", () async {
      final setup = await opened();
      setup.keepKickLast('sloth', title: 'Old', id: '1', name: 'Old game');
      channel = {
        'slug': 'sloth',
        'stream_title': 'Live now',
        'category': {'id': 7, 'name': 'Minecraft'},
      };
      var got = await phone(setup).ask('details.get', {'platform': 'kick'});
      expect((got['title'], got['note']), ('Live now', null));
      channel = offline('sloth');
      got = await phone(await opened()).ask('details.get', {'platform': 'kick'});
      expect((got['title'], (got['category'] as Map)['name']), ('Live now', 'Minecraft'));
      channel = offline('someone-else');
      got = await phone(await opened()).ask('details.get', {'platform': 'kick'});
      expect((got['title'], got['category'], got['note']), ('', null, null));
    });
  });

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
