import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/read_aloud.dart';

ChatLine line(String id, String text, {String user = 'viewer', List<ChatPart> parts = const []}) =>
    ChatLine(platform: 'twitch', id: id, user: user, userId: user, text: text, parts: parts);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  FlutterSecureStorage.setMockInitialValues({'chat.readAloud': 'on'});
  const ch = MethodChannel('sprigcast/readAloud');
  final said = <String>[];
  var phones = true;

  setUp(() {
    said.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      if (call.method == 'headphones') return phones;
      if (call.method == 'say') said.add((call.arguments as Map)['text'] as String);
      return null;
    });
  });

  test('skips commands, links and emote-only lines; says who', () {
    expect(ReadAloud.spoken(line('1', '!discord')), isNull);
    expect(ReadAloud.spoken(line('2', 'https://x.y/z')), isNull);
    expect(ReadAloud.spoken(line('3', 'Kappa', parts: [const ChatPart.emote('Kappa', 'u', 28, 28)])), isNull);
    expect(ReadAloud.spoken(line('4', 'hello there', user: 'Bo')), 'Bo: hello there');
  });

  test('reads only new lines, only with headphones, one at a time', () async {
    phones = true;
    final r = ReadAloud(channel: ch);
    await r.load();
    expect(r.on, isTrue);
    r.start([line('a', 'old line')]);
    r.feed([line('a', 'old line'), line('b', 'new one'), line('c', 'and another')]);
    expect(said, ['viewer: new one']); // the next waits for done
    expect(r.waiting, ['viewer: and another']);

    phones = false;
    final r2 = ReadAloud(channel: ch);
    await r2.load();
    r2.start(const []);
    said.clear();
    r2.feed([line('x', 'hi')]);
    expect(said, isEmpty);
  });

  test('a line the phone never finishes does not stop reading for good', () async {
    phones = true;
    ReadAloud.stuckAfter = const Duration(milliseconds: 50);
    final r = ReadAloud(channel: ch);
    await r.load();
    r.start(const []);
    r.feed([line('s1', 'first'), line('s2', 'second')]);
    expect(said, ['viewer: first']);
    await Future<void>.delayed(const Duration(milliseconds: 120)); // no "done" came back
    expect(said, ['viewer: first', 'viewer: second']);
    ReadAloud.stuckAfter = const Duration(seconds: 20);
  });
}
