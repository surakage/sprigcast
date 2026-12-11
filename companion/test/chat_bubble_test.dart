// The chat bubble feed: off by default, remembers being on, sends the last lines, and the Screen tab row says why it
// is hidden while the entire screen is shared.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/chat_bubble.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';
import 'fit_test.dart' show loadFonts;

void main() {
  setUpAll(loadFonts);
  const ch = MethodChannel('sprigcast/bubble');
  final calls = <MethodCall>[];
  var phone = <String, Object>{'possible': true, 'allowed': true, 'sharing': true, 'oneApp': false};

  setUp(() {
    calls.clear();
    FlutterSecureStorage.setMockInitialValues({});
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (c) async {
      calls.add(c);
      return c.method == 'state' ? phone : null;
    });
  });

  testWidgets('on: lines go to the bubble; entire screen says why it hides', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    tester.view.physicalSize = const Size(412, 300) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final pc = FakeSprigCast();
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    final feed = ChatBubbleFeed(model);
    await tester.runAsync(feed.start);
    expect(feed.wanted, isFalse);
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(body: BubbleRow(feed: feed)),
      ),
    );
    await tester.pump();
    expect(find.textContaining('Only you see it'), findsOneWidget);

    await tester.runAsync(() => feed.setWanted(true));
    await tester.pump();
    expect(find.textContaining('Hidden: the entire screen is shared'), findsOneWidget);
    expect(calls.where((c) => c.method == 'want').last.arguments, {'on': true});
    expect(await const FlutterSecureStorage().read(key: 'chatBubble'), 'on');

    model.chat.add(ChatLine(platform: 'twitch', id: '1', user: 'mossy', userId: 'u1', text: 'gg'));
    model.notifyListeners();
    await tester.pump(const Duration(milliseconds: 400));
    final sent = calls.where((c) => c.method == 'lines').last.arguments as Map;
    expect(sent['added'], 1);
    expect((sent['lines'] as List).single['text'], 'gg');

    phone = {...phone, 'oneApp': true};
    await tester.runAsync(feed.look);
    await tester.pump();
    expect(find.textContaining('Viewers never see it'), findsOneWidget);

    feed.dispose();
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 5));
  });

  test('the bubble gets where each emote sits in the words', () {
    final l = ChatLine(
      platform: 'twitch',
      id: '1',
      user: 'a',
      userId: '1',
      text: 'hi 😀 Kappa yo',
      parts: const [ChatPart.words('hi 😀 '), ChatPart.emote('Kappa', 'https://e/1', 28, 28), ChatPart.words(' yo')],
    );
    expect(emoteSpots(l), [
      {'from': 6, 'to': 11, 'url': 'https://e/1'},
    ]);
    final older = ChatLine(platform: 'twitch', id: '2', user: 'a', userId: '1', text: 'Kappa');
    expect(emoteSpots(older), isEmpty);
  });
}
