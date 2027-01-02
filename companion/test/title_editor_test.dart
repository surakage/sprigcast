// One title editor (Petal's review 6, user "looks good" 2027-01-01): All Places first, then a tab per place. The letter
// limit is the lowest of the places in use; saving under All Places asks first if it would replace a place's own
// title, and makes it the same everywhere; saving on a place's tab gives that place its own.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/place_sheets.dart';
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  (Titles, List<Map<String, dynamic>>) make() {
    final asked = <Map<String, dynamic>>[];
    final saved = <String, Map<String, dynamic>>{
      'twitch': {
        'title': 'Walk With The Sloths',
        'category': {'id': '1', 'name': 'Just Chatting'},
        'limits': {'title': 140},
      },
      'youtube': {
        'title': 'Walk With The Sloths',
        'description': 'Cozy sloths.',
        'privacy': 'public',
        'limits': {'title': 100},
      },
      'kick': {
        'title': 'Kick Only Title',
        'category': {'id': '9', 'name': 'Just Chatting'},
        'limits': {'title': 100},
      },
    };
    final titles = Titles((action, [data = const {}]) async {
      final p = '${data['platform']}';
      asked.add({'do': action, ...data});
      if (action == 'details.set') saved[p] = {...?saved[p], ...data..remove('platform')};
      if (action == 'details.categories') return {'categories': []};
      return {...?saved[p]};
    });
    return (titles, asked);
  }

  Future<void> shot(WidgetTester tester, String name) async {
    if (shots == null) return;
    final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
    await tester.runAsync(() async {
      final png = await (await box.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/titles-$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  for (final (name, size, lang, dark) in [
    ('412-dark-en', const Size(412, 892), 'en', true),
    ('412-light-en', const Size(412, 892), 'en', false),
    ('320-dark-es', const Size(320, 640), 'es', true),
    ('320-dark-fr', const Size(320, 640), 'fr', true),
  ]) {
    testWidgets('one title editor ($name)', (tester) async {
      appLang.value = lang;
      addTearDown(() => appLang.value = 'en');
      Canopy.use(dark);
      addTearDown(() => Canopy.use(true));
      tester.view.physicalSize = size * 2;
      tester.view.devicePixelRatio = 2;
      addTearDown(tester.view.reset);
      goSetup.setSameTitle(false); // Kick has its own title
      final (titles, asked) = make();
      await tester.runAsync(() => titles.load(['twitch', 'youtube', 'kick']));
      await tester.pumpWidget(
        RepaintBoundary(
          key: const Key('shot'),
          child: MaterialApp(
            theme: Canopy.theme(),
            home: Builder(
              builder: (c) => Scaffold(
                body: Center(
                  child: TextButton(
                    onPressed: () => showTitleSheet(c, titles, const ['twitch', 'youtube', 'kick']),
                    child: const Text('open'),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100))); // the logos
      await tester.pump();
      // All Places: the lowest limit (YouTube and Kick: 100)
      expect(find.byKey(const Key('titleTab-all')), findsOneWidget);
      expect(find.text('20 / 100'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'all-$name');
      // YouTube's tab: its own words, description and who can watch
      await tester.tap(find.byKey(const Key('titleTab-youtube')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('titleAbout')), findsOneWidget);
      expect(find.text(t('Save To {0}', ['YouTube'])), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'youtube-$name');
      // Kick keeps its own until All Places is saved, and that save asks first
      await tester.tap(find.byKey(const Key('titleTab-kick')));
      await tester.pumpAndSettle();
      expect(find.text('Kick Only Title'), findsOneWidget);
      await tester.tap(find.byKey(const Key('titleTab-all')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('titleField')), 'Sloths All Day');
      await tester.pump();
      await tester.tap(find.byKey(const Key('titleSave')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('titleReplace')), findsOneWidget);
      expect(find.text(t("Replace {0}'s Own Title?", ['Kick'])), findsOneWidget, reason: 'only Kick has its own');
      expect(tester.takeException(), isNull);
      await shot(tester, 'replace-$name');
      await tester.tap(find.byKey(const Key('titleReplace')));
      for (var i = 0; i < 10; i++) {
        await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 10)));
        await tester.pump(const Duration(milliseconds: 100));
      }
      await tester.pumpAndSettle();
      expect(asked.where((a) => a['do'] == 'details.set').map((a) => a['platform']).toSet(), {
        'twitch',
        'youtube',
        'kick',
      });
      expect(titles.titleOf('kick'), 'Sloths All Day');
      expect(goSetup.sameTitle, isTrue, reason: 'saved under All Places: the same everywhere');
      expect(find.byKey(const Key('titleField')), findsNothing, reason: 'closed');
      await tester.pumpWidget(const SizedBox());
      titles.dispose();
    });
  }
}
