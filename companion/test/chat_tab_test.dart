// Chat tab: the status line, scrolling up holds the list with a "N new" pill, and the send guard.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/chat_tab_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/chat_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('the status line names what reads and what does not', () {
    expect(chatHealth({}).isEmpty, isTrue);
    expect(chatHealth({'twitch': 'live', 'kick': 'live'}).words, 'Chat Connected · Twitch, Kick');
    final h = chatHealth({'twitch': 'live', 'youtube': 'offline: lost the connection', 'kick': 'connecting'});
    expect(h.words, 'Chat Connected · Twitch · YouTube: lost the connection · Kick Connecting…');
    expect(h.short, 'Chat Off On YouTube');
    expect(chatHealth({'twitch': 'live', 'kick': 'connecting'}).short, 'Connecting…');
    expect(chatHealth({'twitch': 'live', 'kick': 'unset: x'}).short, isNull);
    expect(h.other.map((o) => o.$3), [true, false]);
    expect(chatHealth({'youtube': 'waiting: not live yet'}).other.single.$3, isFalse);
  });

  Map<String, dynamic> line(int i) => {
    'platform': i.isEven ? 'twitch' : 'kick',
    'id': '$i',
    'user': 'Chatter$i',
    'userId': 'u$i',
    'text': 'line number $i, a little longer so it takes some room',
    'time': i,
  };

  for (final dark in [true, false]) {
    testWidgets('scrolling up holds the list, ${dark ? 'Dark' : 'Light'}', (tester) async {
      tester.view.physicalSize = const Size(412, 700) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      final pc = FakeSprigCast()
        ..answers['chat.recent'] = {
          'lines': [for (var i = 0; i < 40; i++) line(i)],
          'reading': {'twitch': 'live', 'kick': 'live', 'youtube': 'offline: lost the connection'},
        };
      final model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      await tester.runAsync(() async {
        model.client.connect();
        for (var i = 0; i < 40 && model.chat.isEmpty; i++) {
          await Future.delayed(const Duration(milliseconds: 25));
        }
      });
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            builder: fitTextToScreen,
            home: Scaffold(body: ChatTab(model: model)),
          ),
        ),
      );
      for (var i = 0; i < 20 && model.chat.isEmpty; i++) {
        await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
        await tester.pump(const Duration(milliseconds: 20));
      }
      expect(find.bySemanticsLabel('Chat Connected · Twitch, Kick · YouTube: lost the connection'), findsOneWidget);
      // the line shows logos and a few words only (user 2026-12-15: the long line was clipped on the iPad)
      expect(find.textContaining('Chat Connected'), findsNothing);
      expect(find.textContaining('Chat Off On YouTube'), findsOneWidget);
      await tester.tap(find.byKey(const Key('chatHealthLine')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('chatHealthSheet')), findsOneWidget);
      expect(find.text('YouTube: lost the connection'), findsOneWidget);
      expect(find.text('Twitch: Chat Connected'), findsOneWidget);
      await tester.tapAt(const Offset(20, 20));
      await tester.pumpAndSettle();

      await tester.drag(find.byKey(const ValueKey('feed')), const Offset(0, 300));
      await tester.pump();
      await tester.runAsync(() async {
        pc.event('chat.received', line(40));
        pc.event('chat.received', line(41));
        await Future.delayed(const Duration(milliseconds: 50));
      });
      await tester.pump();
      expect(find.text('2 New'), findsOneWidget);
      expect(find.text('Paused · Scroll Down to Resume'), findsOneWidget);
      expect(find.text('line number 41, a little longer so it takes some room'), findsNothing);
      expect(tester.takeException(), isNull);
      if (shots != null) {
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/chat-held-${dark ? 'dark' : 'light'}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await tester.tap(find.text('2 New'));
      await tester.pumpAndSettle();
      expect(find.text('2 New'), findsNothing);
      expect(find.textContaining('line number 41'), findsOneWidget);

      // the same line twice in a row is held back
      int sends() => pc.got.where((m) => m['do'] == 'chat.send').length;
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.runAsync(() async {
        await tester.testTextInput.receiveAction(TextInputAction.send);
        await Future.delayed(const Duration(milliseconds: 50));
      });
      await tester.pump();
      expect(sends(), 1);
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.testTextInput.receiveAction(TextInputAction.send);
      await tester.pump();
      expect(sends(), 1);
      expect(find.text('Already Sent'), findsOneWidget);
      expect(find.text('Paused · Scroll Down to Resume'), findsNothing);

      model.client.close();
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 40));
    });
  }
}
