// Chat tab part 2: emotes and badges, First Chat and highlight words, stream event cards, the pinned card, viewers
// and uptime, quick replies, the long-press sheet (Ban asks first) and Chat Look.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/chat_more_test.dart
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/chat_look.dart';
import 'package:sprigcast_companion/ui/chat_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

// a 2x2 orange picture standing in for an emote
final _emote = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4v8oGjhiI4wAAILEeUcRqSzIAAAAASUVORK5CYII=',
);

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    ChatTab.emotePicture = (_) => MemoryImage(_emote);
  });

  test('a line reads its parts, badges and first chat; alerts become cards', () {
    final l = ChatLine.from({
      'platform': 'twitch',
      'id': '1',
      'user': 'mossy',
      'text': 'gg Kappa',
      'badges': ['moderator', 'first'],
      'badgeInfo': [
        {'id': 'moderator', 'title': 'Moderator', 'url': ''},
      ],
      'parts': [
        {'text': 'gg '},
        {'emote': 'Kappa', 'url': 'u', 'w': 28, 'h': 28},
      ],
    });
    expect(l.first, isTrue);
    expect(l.badges.single.title, 'Moderator');
    expect(l.parts.last.isEmote, isTrue);
    expect(ChatLine.fromAlert('alert.raid', {'platform': 'twitch', 'user': 'Leafy', 'amount': 42})!.alert, 'raid');
    expect(ChatLine.fromAlert('alert.online', {}), isNull);
    expect(
      CompanionModel.readingFrom([
        {'platform': 'twitch', 'state': 'connected'},
        {'platform': 'youtube', 'state': 'failed', 'why': 'lost the connection'},
        {'platform': 'kick', 'state': 'off'},
      ]),
      {'twitch': 'live', 'youtube': 'offline: lost the connection'},
    );
    // Root 1729: read, but no channel named on the PC
    final unset = CompanionModel.readingFrom([
      {'platform': 'kick', 'state': 'off', 'why': 'no channel named (Chat panel, Names)'},
    ]);
    expect(unset, {'kick': 'unset: no channel named (Chat panel, Names)'});
    expect(chatHealth(unset).words, 'Kick: Add Your Channel On The PC (Chat, Names)');
    expect(chatHealth(unset).other.single.$3, isFalse);
    const look = ChatLook(words: ['giveaway']);
    expect(look.marks('when is the Giveaway?'), [(12, 20)]);
    expect(look.marks('giveaways'), isEmpty);
  });

  Map<String, dynamic> chat(String id, String user, String text, {String p = 'twitch', Object? extra}) => {
    'platform': p,
    'id': id,
    'user': user,
    'userId': 'u$id',
    'text': text,
    'color': '#C79BFF',
    ...?(extra as Map<String, dynamic>?),
  };

  for (final (w, h) in [(412.0, 915.0), (320.0, 568.0)]) {
    for (final dark in [true, false]) {
      final name = '${dark ? 'dark' : 'light'}-${w.round()}';
      testWidgets('the chat feed, $name', (tester) async {
        tester.view.physicalSize = Size(w, h) * 3;
        tester.view.devicePixelRatio = 3;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        FlutterSecureStorage.setMockInitialValues({
          'chatLook': jsonEncode(const ChatLook(words: ['giveaway'], quick: ['!discord', 'BRB', '!socials']).toJson()),
        });
        final pc = FakeSprigCast()
          ..answers['app.info'] = {
            'features': ['chat.parts', 'chat.moderate', 'chat.pin', 'chat.status', 'viewers.counts', 'chat.unban'],
          }
          ..answers['stream.status'] = {'on': true, 'seconds': 5051}
          ..answers['viewers.counts'] = {
            'platforms': {
              'twitch': {'live': true, 'viewers': 1100},
              'kick': {'live': true, 'viewers': 104},
            },
          }
          ..answers['chat.status'] = {
            'places': [
              {'platform': 'twitch', 'state': 'connected'},
              {'platform': 'kick', 'state': 'connected'},
              {'platform': 'youtube', 'state': 'failed', 'why': 'Lost'},
            ],
          }
          ..answers['chat.recent'] = {
            'lines': [
              chat(
                '1',
                'mossy_fern',
                'gg that boss was rough Kappa',
                extra: {
                  'badges': ['moderator'],
                  'parts': [
                    {'text': 'gg that boss was rough '},
                    {'emote': 'Kappa', 'url': 'e', 'w': 28, 'h': 28},
                  ],
                },
              ),
              chat('2', 'yt_lumen', 'hi from YouTube!', p: 'youtube'),
              chat(
                '3',
                'cozy_newbie',
                'hi! found you from the raid',
                extra: {
                  'first': true,
                  'badges': ['first'],
                },
              ),
              chat(
                '4',
                'kick_otter',
                'sloth base tour later?',
                p: 'kick',
                extra: {
                  'badges': ['vip'],
                },
              ),
              chat('5', 'river_stone', 'when is the giveaway?', p: 'youtube'),
              chat('6', 'pip_fan', 'love the cozy vibes'),
            ],
            'reading': {'twitch': 'live'},
          };
        final model = CompanionModel(
          SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
        );
        await tester.runAsync(() async => model.client.connect());
        Future<void> settle(bool Function() done) async {
          for (var i = 0; i < 40 && !done(); i++) {
            await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
            await tester.pump(const Duration(milliseconds: 20));
          }
        }

        await tester.pumpWidget(
          RepaintBoundary(
            key: const ValueKey('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: Scaffold(
                body: SafeArea(child: ChatTab(model: model)),
              ),
            ),
          ),
        );
        await settle(() => model.chat.isNotEmpty && model.features.isNotEmpty && model.live);
        await tester.runAsync(() async {
          pc.event('alert.follow', {'platform': 'twitch', 'user': 'night_owl'});
          pc.event('alert.resub', {
            'platform': 'twitch',
            'user': 'pip_fan',
            'amount': 6,
            'tier': '1',
            'text': 'love the cozy vibes',
          });
          pc.event('alert.raid', {'platform': 'twitch', 'user': 'LeafyLuna', 'amount': 42});
          pc.event('alert.cheer', {'platform': 'twitch', 'user': 'bramble', 'amount': 500});
          pc.event('alert.cheer', {'platform': 'youtube', 'user': 'Sam', 'money': r'$5.00', 'text': 'for the snacks'});
          pc.event('chat.pinned', {'platform': 'twitch', 'id': '6', 'until': null});
        });
        model.refreshViewers();
        model.refreshReading();
        await settle(() => model.viewers != null && model.pinned != null && model.reading.containsKey('youtube'));
        expect(model.viewers, 1204); // shown in the app's header, on every page
        expect(find.text('Pinned to Stream'), findsOneWidget);
        if (w > 400) expect(find.text('First Chat'), findsOneWidget);
        expect(find.bySemanticsLabel(RegExp('LeafyLuna raided with 42')), findsOneWidget);
        expect(find.bySemanticsLabel(RegExp(r'Sam tipped \$5.00')), findsOneWidget);
        expect(find.bySemanticsLabel(RegExp('YouTube: Lost')), findsOneWidget);
        expect(find.text('BRB'), findsOneWidget);
        expect(tester.takeException(), isNull);
        Future<void> shot(String what) async {
          if (shots == null) return;
          final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
          await tester.runAsync(() async {
            final image = await boundary.toImage(pixelRatio: 2);
            final png = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('$shots/$what-$name.png').writeAsBytes(png!.buffer.asUint8List());
          });
        }

        await shot('chat2');

        // a quick reply sends at once
        await tester.runAsync(() async {
          await tester.tap(find.text('BRB'));
          await Future.delayed(const Duration(milliseconds: 40));
        });
        expect(pc.got.where((m) => m['do'] == 'chat.send').map((m) => (m['data'] as Map)['text']), ['BRB']);

        // long press: the sheet, then Ban asks first
        await tester.dragUntilVisible(
          find.textContaining('found you from the raid'),
          find.byKey(const ValueKey('feed')),
          const Offset(0, 120),
        );
        await tester.pump();
        await tester.longPress(find.textContaining('found you from the raid'));
        await tester.pumpAndSettle();
        expect(find.text('Read Aloud'), findsOneWidget);
        expect(find.text('Pin to Stream'), findsOneWidget);
        await shot('chatpress');
        await tester.ensureVisible(find.text('Ban'));
        await tester.tap(find.text('Ban'));
        await tester.pumpAndSettle();
        expect(find.text('Ban cozy_newbie?'), findsOneWidget);
        await shot('chatban');
        await tester.tap(find.text('Ban').last);
        await settle(() => pc.got.any((m) => m['do'] == 'chat.ban'));
        await tester.pumpAndSettle();
        final ban = pc.got.where((m) => m['do'] == 'chat.ban').single['data'] as Map;
        expect(ban, {'platform': 'twitch', 'userId': 'u3'});
        // Petal's review 16: Undo for 8 seconds, where the PC can unban
        await settle(() => find.text('cozy_newbie Banned').evaluate().isNotEmpty);
        await tester.pump(const Duration(milliseconds: 400));
        expect(find.text('cozy_newbie Banned'), findsOneWidget);
        expect(find.byKey(const Key('banNote')), findsOneWidget, reason: 'its own row above the quick replies');
        expect(find.byKey(const Key('banUndo')), findsOneWidget, reason: 'Undo is a raised button');
        await shot('chatbanundo');
        await tester.tap(find.byKey(const Key('banUndo')));
        await settle(() => find.text('cozy_newbie Unbanned').evaluate().isNotEmpty);
        await tester.pump(const Duration(milliseconds: 400));
        expect(pc.got.where((m) => m['do'] == 'chat.unban').single['data'], {'platform': 'twitch', 'userId': 'u3'});
        expect(find.text('cozy_newbie Unbanned'), findsOneWidget);
        await tester.pump(const Duration(seconds: 5));
        expect(find.byKey(const Key('banNote')), findsNothing, reason: 'gone after its few seconds');

        // Events Only
        await tester.tap(find.bySemanticsLabel('Events Only'));
        await tester.pump();
        expect(find.textContaining('found you from the raid'), findsNothing);
        await tester.tap(find.bySemanticsLabel('Events Only'));
        await tester.pump();

        // Chat Look: Big Text, Done keeps it
        await tester.tap(find.bySemanticsLabel('Chat Look'));
        await tester.pumpAndSettle();
        await shot('chatlook');
        await tester.tap(find.bySemanticsLabel('Big Text'));
        await tester.pump();
        await tester.ensureVisible(find.text('Done'));
        await tester.runAsync(() async {
          await tester.tap(find.text('Done'));
          await Future.delayed(const Duration(milliseconds: 40));
        });
        await tester.pumpAndSettle();
        expect((await const ChatLookKeeper().load()).style, ChatStyle.big);
        await shot('chatbig');

        model.client.close();
        await tester.pumpWidget(const SizedBox());
        await tester.pump(const Duration(seconds: 40));
      });
    }
  }
}
