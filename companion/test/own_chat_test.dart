// Go Live On Phone reads its own chat (no PC): Twitch IRC lines, Kick relay events and YouTube's chat answers become
// chat lines with emote pictures; GoSetup keeps each place's chat channel.
import 'dart:async';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/golive/own_chat.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class FakeSocket extends StreamChannelMixin implements WebSocketChannel {
  final incoming = StreamController<dynamic>();
  final outgoing = StreamController<dynamic>();
  @override
  Stream get stream => incoming.stream;
  @override
  WebSocketSink get sink => _Sink(outgoing);
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

class _Sink implements WebSocketSink {
  _Sink(this.c);
  final StreamController c;
  @override
  void add(data) => c.add(data);
  @override
  Future close([int? code, String? reason]) async {}
  @override
  dynamic noSuchMethod(Invocation i) => null;
}

void main() {
  test('a Twitch line with tags, colour and an emote', () {
    final l = twitchLine(
      '@badge-info=;color=#1E90FF;display-name=LeafyGal;emotes=25:6-10;first-msg=1;id=abc;user-id=42 '
      ':leafygal!leafygal@leafygal.tmi.twitch.tv PRIVMSG #sloth :hello Kappa 😀',
    )!;
    expect(l.user, 'LeafyGal');
    expect(l.id, 'abc');
    expect(l.first, isTrue);
    expect(l.color!.toARGB32(), 0xFF1E90FF);
    expect(l.parts.map((p) => p.isEmote ? '[${p.text}]' : p.text).join(), 'hello [Kappa] 😀');
    expect(l.parts[1].url, contains('/25/'));
    expect(twitchLine(':tmi.twitch.tv 001 justinfan :Welcome'), isNull);
  });

  test('a Kick relay event with an emote', () {
    final l = kickLine('chat.message.sent', {
      'message_id': 'k1',
      'content': 'gg [emote:37226:KEKW] nice',
      'sender': {
        'username': 'cozysloth',
        'user_id': 9,
        'identity': {'username_color': '#FF00AA'},
      },
    })!;
    expect(l.text, 'gg KEKW nice');
    expect(l.parts[1].isEmote, isTrue);
    expect(l.parts[1].url, 'https://files.kick.com/emotes/37226/fullsize');
    expect(kickLine('channel.followed', {}), isNull);
  });

  test("YouTube's live page, pop-out continuation and chat answer", () {
    expect(youtubeVideo('<link rel="canonical" href="https://www.youtube.com/watch?v=abcdefghijk">'), 'abcdefghijk');
    expect(youtubeVideo('<html>not live</html>'), isNull);
    expect(
      youtubeFirstContinuation(
        '"reloadContinuationData":{"continuation":"TOPCHAT00000000000000000"} '
        '"reloadContinuationData":{"continuation":"LIVECHAT0000000000000000"}',
      ),
      'LIVECHAT0000000000000000',
    );
    final (lines, next, wait) = youtubeChat('''
{"continuationContents":{"liveChatContinuation":{
 "continuations":[{"invalidationContinuationData":{"continuation":"NEXT","timeoutMs":3000}}],
 "actions":[{"addChatItemAction":{"item":{"liveChatTextMessageRenderer":{"id":"y1","authorName":{"simpleText":"@Moss"},
   "authorExternalChannelId":"UC1","message":{"runs":[{"text":"hi "},{"emoji":{"emojiId":"😀"}},{"text":" "},
   {"emoji":{"isCustomEmoji":true,"shortcuts":[":wave:"],"image":{"thumbnails":[{"url":"https://yt/wave.png"}]}}}]}}}}}]
}}}''');
    expect(next, 'NEXT');
    expect(wait, 3);
    expect(lines.single.user, 'Moss');
    expect(lines.single.text, 'hi 😀 :wave:');
    expect(lines.single.parts.last.url, 'https://yt/wave.png');
  });

  test('the Twitch reader joins as a guest and adds lines', () async {
    final sock = FakeSocket();
    final sent = <String>[];
    sock.outgoing.stream.listen((m) => sent.add('$m'));
    final chat = OwnChat(socket: (_) => sock)..start({'twitch': 'Sloth'});
    await Future<void>.delayed(Duration.zero);
    expect(sent.last, 'JOIN #sloth');
    expect(sent.any((s) => s.startsWith('NICK justinfan')), isTrue);
    sock.incoming.add(':leafy!leafy@leafy.tmi.twitch.tv PRIVMSG #sloth :hi');
    await Future<void>.delayed(Duration.zero);
    expect(chat.lines.single.text, 'hi');
    chat.stop();
    expect(chat.on, isFalse);
  });

  test('GoSetup keeps each place\'s chat channel for picked places', () {
    FlutterSecureStorage.setMockInitialValues({});
    final s = GoSetup()
      ..saveKey('twitch', 'live_123', null)
      ..saveKey('kick', 'sk_1', null)
      ..setChatName('twitch', ' sloth ');
    expect(s.chatToRead, {'twitch': 'sloth'});
    s.setOn('twitch', false);
    expect(s.chatToRead, isEmpty);
  });
}
