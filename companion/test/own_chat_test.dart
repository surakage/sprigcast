// Go Live On Phone reads its own chat (no PC): Twitch IRC lines, Kick relay events and YouTube's chat answers become
// chat lines with emote pictures; GoSetup keeps each place's chat channel.
import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/golive/extra_emotes.dart';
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
    final chat = OwnChat(
      socket: (_) => sock,
      extras: ExtraEmotes(fetch: (_) async => null),
    )..start({'twitch': 'Sloth'});
    await Future<void>.delayed(Duration.zero);
    expect(sent.last, 'JOIN #sloth');
    expect(sent.any((s) => s.startsWith('NICK justinfan')), isTrue);
    sock.incoming.add(':leafy!leafy@leafy.tmi.twitch.tv PRIVMSG #sloth :hi');
    await Future<void>.delayed(Duration.zero);
    expect(chat.lines.single.text, 'hi');
    chat.stop();
    expect(chat.on, isFalse);
  });

  test('user 2026-12-15: watching now per place; a place that never says is left out, not a 0', () async {
    var twitch = 42;
    final chat =
        OwnChat(
            socket: (_) => FakeSocket(),
            extras: ExtraEmotes(fetch: (_) async => null),
          )
          ..twitchCount = ((login) async => login == 'sloth' ? twitch : null)
          ..start({'twitch': 'sloth'});
    expect(chat.viewerTotal, isNull);
    await chat.lookViewers();
    expect(chat.viewers, {'twitch': 42});
    expect(chat.viewerTotal, 42);
    twitch = 1300;
    await chat.lookViewers();
    expect(chat.viewerTotal, 1300);
    chat.stop();
    expect(chat.viewerTotal, isNull);
  });

  test('YouTube watching now: the plain number, else the digits of the words', () {
    expect(youtubeWatching('{"viewCount":{"videoViewCountRenderer":{"originalViewCount":"1234"}}}'), 1234);
    expect(youtubeWatching('{"runs":[{"text":"1,234"},{"text":" watching now"}]}'), 1234);
    expect(youtubeWatching('{}'), isNull);
  });

  test('back in the app after a while, the readers connect again; a short look away changes nothing', () async {
    var opened = 0;
    final chat = OwnChat(
      socket: (_) {
        opened++;
        return FakeSocket();
      },
      extras: ExtraEmotes(fetch: (_) async => null),
    )..start({'twitch': 'sloth'});
    expect(opened, 1);
    final now = DateTime.now();
    chat
      ..wentAway(now.subtract(const Duration(seconds: 5)))
      ..back(now: now);
    expect(opened, 1);
    chat
      ..wentAway(now.subtract(const Duration(minutes: 16)))
      ..back(now: now);
    expect(opened, 2, reason: 'iOS kept the app asleep: the socket may be dead without saying so');
    chat.back(now: now);
    expect(opened, 2, reason: 'one wake per time away');
    chat.stop();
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

  test('Twitch subs, gifts, raids and bits become events (user 2026-12-11)', () {
    ChatLine? t(String tags, [String rest = '']) => twitchEvent('@$tags :tmi.twitch.tv USERNOTICE #sloth$rest');
    final sub = t('display-name=Fern;id=a;msg-id=sub;msg-param-sub-plan=1000')!;
    expect((sub.alert, sub.user, sub.tier), ('sub', 'Fern', '1'));
    final resub = t(
      'display-name=Fern;id=b;msg-id=resub;msg-param-cumulative-months=7;msg-param-sub-plan=Prime',
      ' :still here',
    )!;
    expect((resub.alert, resub.amount, resub.tier, resub.text), ('resub', 7, 'Prime', 'still here'));
    final gift = t('display-name=Moss;id=c;msg-id=submysterygift;msg-param-mass-gift-count=5')!;
    expect((gift.alert, gift.amount), ('gift', 5));
    expect(t('display-name=Moss;id=d;msg-id=subgift;msg-param-community-gift-id=99'), isNull, reason: 'part of the 5');
    expect(t('display-name=Moss;id=e;msg-id=subgift')!.amount, 1);
    final raid = t('display-name=Big;id=f;msg-id=raid;msg-param-viewerCount=42')!;
    expect((raid.alert, raid.amount), ('raid', 42));
    expect(t('id=g;msg-id=announcement'), isNull);
    final cheer = twitchLine(
      '@bits=100;display-name=Leaf;id=h :leaf!leaf@leaf.tmi.twitch.tv PRIVMSG #sloth :Cheer100 gg',
    )!;
    expect((cheer.alert, cheer.amount, cheer.text), ('cheer', 100, 'Cheer100 gg'));
    expect(twitchLine(':leaf!leaf@leaf.tmi.twitch.tv PRIVMSG #sloth :hi')!.isEvent, isFalse);
  });

  test('Kick and YouTube events become events', () {
    final follow = kickLine('channel.followed', {
      'follower': {'username': 'Fern', 'user_id': 5},
    }, 'k1')!;
    expect((follow.alert, follow.user, follow.id), ('follow', 'Fern', 'k1'));
    expect(
      kickLine('channel.subscription.renewal', {
        'subscriber': {'username': 'Fern'},
        'duration': 7,
      })!.amount,
      7,
    );
    final gifts = kickLine('channel.subscription.gifts', {
      'gifter': {'is_anonymous': true},
      'giftees': [{}, {}],
    })!;
    expect((gifts.alert, gifts.user, gifts.amount), ('gift', '', 2));
    final kicks = kickLine('kicks.gifted', {
      'sender': {'username': 'Moss'},
      'gift': {'amount': 100, 'name': 'Full Send', 'message': 'gg'},
    })!;
    expect((kicks.alert, kicks.amount, kicks.money, kicks.text), ('cheer', 100, '', 'gg'));
    expect(kickLine('kicks.gifted', {'gift': {}}), isNull);

    final (lines, _, _) = youtubeChat(
      jsonEncode({
        'continuationContents': {
          'liveChatContinuation': {
            'actions': [
              for (final item in [
                {
                  'liveChatMembershipItemRenderer': {
                    'id': 'm1',
                    'authorName': {'simpleText': '@Fern'},
                    'headerPrimaryText': {
                      'runs': [
                        {'text': 'Member for 2 years'},
                      ],
                    },
                  },
                },
                {
                  'liveChatSponsorshipsGiftPurchaseAnnouncementRenderer': {
                    'id': 'g1',
                    'header': {
                      'liveChatSponsorshipsHeaderRenderer': {
                        'authorName': {'simpleText': '@Moss'},
                        'primaryText': {
                          'runs': [
                            {'text': 'Gifted '},
                            {'text': '5'},
                            {'text': ' memberships'},
                          ],
                        },
                      },
                    },
                  },
                },
                {
                  'liveChatPaidMessageRenderer': {
                    'id': 'p1',
                    'authorName': {'simpleText': 'Moss'},
                    'purchaseAmountText': {'simpleText': r'$1,234.50'},
                    'message': {
                      'runs': [
                        {'text': 'love it'},
                      ],
                    },
                  },
                },
              ])
                {
                  'addChatItemAction': {'item': item},
                },
            ],
          },
        },
      }),
    );
    expect(
      [for (final l in lines) (l.alert, l.user, l.amount.toInt())],
      [('resub', 'Fern', 24), ('gift', 'Moss', 5), ('cheer', 'Moss', 1234)],
    );
    expect(lines.last.money, r'$1,234.50');
  });

  test('7TV, BetterTTV and FrankerFaceZ emotes and cheers become pictures', () {
    final seven = parse7tv({
      'emote_set': {
        'emotes': [
          {
            'name': 'catJAM',
            'data': {
              'host': {
                'url': '//cdn.7tv.app/emote/01',
                'files': [
                  {'name': '2x.webp', 'width': 64, 'height': 32},
                ],
              },
            },
          },
        ],
      },
    });
    expect(seven['catJAM']!.url, 'https://cdn.7tv.app/emote/01/2x.webp');
    expect(seven['catJAM']!.ratio, 2);
    final bttv = parseBttv({
      'channelEmotes': [
        {'id': 'b1', 'code': 'monkaS'},
      ],
      'sharedEmotes': [
        {'id': 'b2', 'code': 'w!', 'modifier': true},
      ],
    });
    expect(bttv.keys, ['monkaS']);
    final ffz = parseFfz({
      'room': {'set': 7},
      'sets': {
        '7': {
          'emoticons': [
            {
              'id': 1,
              'name': 'OMEGALUL',
              'urls': {'2': 'https://cdn.frankerfacez.com/emote/1/2'},
            },
          ],
        },
        '8': {
          'emoticons': [
            {
              'id': 2,
              'name': 'Other',
              'urls': {'2': 'https://cdn.frankerfacez.com/emote/2/2'},
            },
          ],
        },
      },
    });
    expect(ffz.keys, ['OMEGALUL']);
    final parts = withExtras('hi catJAM and Kappa', const [], {...seven, ...bttv, ...ffz});
    expect([for (final p in parts) p.isEmote ? '[${p.text}]' : p.text].join(), 'hi [catJAM] and Kappa');
    expect(cheerPicture('Cheer250'), 'https://d3aqoihi2n8ty8.cloudfront.net/actions/cheer/dark/animated/100/2.gif');
    expect(cheerPicture('hello5'), isNull);
    final cheer = withExtras('Cheer100 gg', const [], const {}, bits: true);
    expect([for (final p in cheer) p.isEmote ? '[${p.text}]' : p.text].join(), '[Cheer100]100 gg');
  });

  test('extra emotes land on new lines once loaded', () async {
    final sock = FakeSocket();
    final chat = OwnChat(
      socket: (_) => sock,
      extras: ExtraEmotes(
        fetch: (url) async => url.contains('7tv.io/v3/users/twitch/123')
            ? {
                'emote_set': {
                  'emotes': [
                    {
                      'name': 'catJAM',
                      'data': {
                        'host': {'url': 'https://cdn.7tv.app/emote/01', 'files': []},
                      },
                    },
                  ],
                },
              }
            : null,
      ),
    )..start({'twitch': 'sloth'});
    await Future<void>.delayed(Duration.zero);
    sock.incoming.add('@room-id=123 :tmi.twitch.tv ROOMSTATE #sloth');
    await Future<void>.delayed(const Duration(milliseconds: 20));
    sock.incoming.add(':leafy!leafy@leafy.tmi.twitch.tv PRIVMSG #sloth :catJAM');
    await Future<void>.delayed(Duration.zero);
    expect(chat.lines.single.parts.single.url, 'https://cdn.7tv.app/emote/01/2x.webp');
    chat.stop();
  });

  test('a list that fails once is fetched again a moment later', () async {
    ExtraEmotes.retryAfter = Duration.zero;
    addTearDown(() => ExtraEmotes.retryAfter = const Duration(seconds: 3));
    var ffz = 0;
    final extras = ExtraEmotes(
      fetch: (url) async {
        if (!url.contains('frankerfacez')) return null;
        if (++ffz == 1) throw StateError('network not back yet');
        return {
          'sets': {
            '3': {
              'emoticons': [
                {
                  'name': 'ZreknarF',
                  'urls': {'1': 'https://cdn.frankerfacez.com/emote/1/1'},
                },
              ],
            },
          },
        };
      },
    );
    await extras.want('twitch');
    expect(ffz, 2);
    expect(extras.of('twitch').keys, contains('ZreknarF'));
  });

  test('a cheer from the PC gets its cheer picture', () {
    final l = ChatLine.from({'platform': 'twitch', 'id': 'c', 'user': 'Leaf', 'text': 'Cheer100 gg', 'kind': 'Cheer'});
    expect(l.parts.first.url, contains('/cheer/dark/animated/100/'));
    final plain = ChatLine.from({'platform': 'twitch', 'id': 'p', 'user': 'Leaf', 'text': 'Cheer100 gg'});
    expect(plain.parts, isEmpty);
  });
}
