// Chat away from home (user 2027-01-01: chat on mobile data while the PC is live): the PC names its channels in
// chat.status on home Wi-Fi, the phone keeps them, and off Wi-Fi the Chat tab reads Twitch and Kick itself. YouTube's
// chat only comes through the PC (official API), so it says so.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/away_chat_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/own_chat.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/chat_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

class _Sock with StreamChannelMixin<dynamic> implements WebSocketChannel {
  _Sock(this.url);
  final Uri url;
  final incoming = StreamController<dynamic>();
  @override
  Stream<dynamic> get stream => incoming.stream;
  @override
  WebSocketSink get sink => _Quiet();
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class _Quiet implements WebSocketSink {
  @override
  void add(dynamic data) {}
  @override
  Future<void> close([int? code, String? reason]) async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('the channels the PC names are kept, and only when they change', () async {
    final keep = AwayChannels();
    expect(await keep.read(), isEmpty);
    await keep.keep({'twitch': 'suraruisuh', 'kick': 'slothbloom'});
    expect(await AwayChannels().read(), {'twitch': 'suraruisuh', 'kick': 'slothbloom'});
    await keep.forget();
    expect(await AwayChannels().read(), isEmpty);
  });

  test('YouTube is never read on the phone: it says it needs the PC', () {
    final socks = <_Sock>[];
    final chat = OwnChat(
      socket: (u) {
        socks.add(_Sock(u));
        return socks.last;
      },
    )..start({'twitch': 'sloth', 'youtube': '@sloth'});
    expect(socks.length, 1); // Twitch only
    expect(chat.reading['youtube'], pcOnly);
    expect(chatHealth(chat.reading).words, contains('YouTube chat needs SprigCast running on your PC'));
    chat.stop();
  });

  Future<(CompanionModel, OwnChat, List<_Sock>)> away(
    WidgetTester tester, {
    required Size size,
    required String lang,
    required bool dark,
    required Map<String, String> names,
  }) async {
    tester.view.physicalSize = size * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    Canopy.use(dark);
    appLang.value = lang;
    addTearDown(() => appLang.value = 'en');
    FlutterSecureStorage.setMockInitialValues({AwayChannels.key: jsonEncode(names)});
    final pc = FakeSprigCast();
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    final socks = <_Sock>[];
    final own = OwnChat(
      socket: (u) {
        socks.add(_Sock(u));
        return socks.last;
      },
    );
    model.link = Link.needsWifi;
    await tester.pumpWidget(
      RepaintBoundary(
        key: const ValueKey('shot'),
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          locale: Locale(lang),
          supportedLocales: const [Locale('en'), Locale('es'), Locale('fr')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          builder: fitTextToScreen,
          home: Scaffold(
            body: ChatTab(model: model, own: own),
          ),
        ),
      ),
    );
    for (var i = 0; i < 25; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
      await tester.pump();
    }
    return (model, own, socks);
  }

  Future<void> shot(WidgetTester tester, String name) async {
    // the place logos are pictures: let them land before the shot
    for (var i = 0; i < 5; i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 60)));
      await tester.pump();
    }
    if (shots == null) return;
    final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
    await tester.runAsync(() async {
      final image = await boundary.toImage(pixelRatio: 2);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      await File('$shots/$name.png').writeAsBytes(png!.buffer.asUint8List());
    });
  }

  Future<void> done(WidgetTester tester, CompanionModel model, OwnChat own) async {
    await tester.pumpWidget(const SizedBox());
    own.stop();
    model.dispose();
    await tester.pump(const Duration(minutes: 2));
  }

  const everyone = {'twitch': 'suraruisuh', 'kick': 'slothbloom', 'youtube': '@slothbloom'};
  const words = [
    'hi from the road',
    'is the stream still up?',
    'that last round was wild',
    'sloth gang 🦥',
    'brb grabbing snacks',
    'who else is on mobile',
    'lets gooo',
  ];

  for (final (name, size, lang, dark) in [
    ('phone-dark-en', const Size(412, 860), 'en', true),
    ('small-dark-fr', const Size(320, 640), 'fr', true),
    ('small-light-es', const Size(320, 640), 'es', false),
    ('tablet-dark-en', const Size(800, 1200), 'en', true),
  ]) {
    testWidgets('off Wi-Fi the Chat tab reads the kept channels itself ($name)', (tester) async {
      final (model, own, socks) = await away(tester, size: size, lang: lang, dark: dark, names: everyone);
      expect(socks.length, 2); // Twitch and Kick, no YouTube socket
      expect(own.reading['youtube'], pcOnly);
      final [twitch, kick] = socks;
      twitch.incoming.add(':tmi.twitch.tv ROOMSTATE #suraruisuh');
      kick.incoming.add(jsonEncode({'type': 'ready'}));
      for (final (i, w) in words.indexed) {
        if (i.isEven) {
          twitch.incoming.add(
            '@display-name=Fern$i;id=t$i;user-id=$i;color=#7FD18B :f!f@f.tmi.twitch.tv PRIVMSG #suraruisuh :$w',
          );
        } else {
          kick.incoming.add(
            jsonEncode({
              'type': 'event',
              'event': 'chat.message.sent',
              'data': {
                'message_id': 'k$i',
                'content': w,
                'sender': {'username': 'Moss$i', 'user_id': i},
              },
            }),
          );
        }
      }
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 40)));
      await tester.pump();
      expect(own.reading['twitch'], 'live');
      expect(own.reading['kick'], 'live');
      expect(find.byKey(const Key('chatAway')), findsOneWidget);
      expect(find.textContaining(t('Away from your PC'), findRichText: true), findsOneWidget);
      expect(find.text("Send on your PC's Wi-Fi", skipOffstage: false), lang == 'en' ? findsOneWidget : findsNothing);
      expect(find.textContaining('hi from the road'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await shot(tester, 'chat-away-$name');
      // home again: the PC's chat takes over and the phone's own readers stop
      model.link = Link.connected;
      model.notifyListeners();
      await tester.pump();
      expect(own.on, isFalse);
      expect(find.byKey(const Key('chatAway')), findsNothing);
      await done(tester, model, own);
    });
  }

  testWidgets('only YouTube named: the empty list says it needs the PC', (tester) async {
    final (model, own, socks) = await away(
      tester,
      size: const Size(412, 860),
      lang: 'en',
      dark: true,
      names: {'youtube': '@slothbloom'},
    );
    expect(socks, isEmpty);
    expect(find.text('YouTube chat needs SprigCast running on your PC'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await shot(tester, 'chat-away-youtube-only-dark-en');
    await done(tester, model, own);
  });
}
