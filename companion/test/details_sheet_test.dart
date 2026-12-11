// Stream Details sheet: Twitch/YouTube/Kick title, category and tags through the PC (details.*). SHOTS=dir saves
// pictures.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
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
}
