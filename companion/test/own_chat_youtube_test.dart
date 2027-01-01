// YouTube chat on a phone-only stream (user 2027-01-01 "Yes get it started"): YouTube's official API with the
// phone's own Go Live sign-in, at the PC's pace. A stand-in YouTube on this machine answers liveBroadcasts and
// streamList the way Google does (a JSON array sent a piece at a time).
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/golive/own_chat.dart';
import 'package:sprigcast_companion/log.dart';

void main() {
  test('a streamed answer is read as each object is complete', () {
    var (got, rest) = youtubeObjects('[{"items":[{"id":"a","s":"br}ace"}]},{"nextPage');
    expect(got.single['items'], [
      {'id': 'a', 's': 'br}ace'},
    ]);
    (got, rest) = youtubeObjects(
      '$rest'
      'Token":"p2"}]',
    );
    expect(got.single['nextPageToken'], 'p2');
    expect(rest, ''); // (the closing bracket is nothing to keep)
  });

  test('messages, Super Chats, members and gifts read as on the PC', () {
    final who = {'displayName': '@Sloth', 'channelId': 'UC1', 'isChatModerator': true};
    final text = youtubeLine({
      'id': 'm1',
      'snippet': {
        'type': 'textMessageEvent',
        'textMessageDetails': {'messageText': 'hi'},
      },
      'authorDetails': who,
    })!;
    expect((text.user, text.userId, text.text, text.alert), ('Sloth', 'UC1', 'hi', null));
    expect(text.badges.map((b) => b.id), ['moderator']);
    final superChat = youtubeLine({
      'id': 'm2',
      'snippet': {
        'type': 'superChatEvent',
        'superChatDetails': {'amountMicros': '5000000', 'amountDisplayString': r'$5.00', 'userComment': 'yay'},
      },
      'authorDetails': who,
    })!;
    expect((superChat.alert, superChat.amount, superChat.money, superChat.text), ('cheer', 5.0, r'$5.00', 'yay'));
    expect(
      youtubeLine({
        'id': 'm3',
        'snippet': {
          'type': 'memberMilestoneChatEvent',
          'memberMilestoneChatDetails': {'memberMonth': 6},
        },
        'authorDetails': who,
      })!.amount,
      6,
    );
    expect(
      youtubeLine({
        'id': 'm4',
        'snippet': {
          'type': 'membershipGiftingEvent',
          'membershipGiftingDetails': {'giftMembershipsCount': 3},
        },
        'authorDetails': who,
      })!.alert,
      'gift',
    );
    expect(
      youtubeLine({
        'id': 'm5',
        'snippet': {'type': 'pollEvent'},
      }),
      isNull,
    );
  });

  test("YouTube's day starts at midnight Pacific, summer and winter", () {
    expect(nextYoutubeDay(DateTime.utc(2027, 1, 1, 12)), DateTime.utc(2027, 1, 2, 8));
    expect(nextYoutubeDay(DateTime.utc(2027, 7, 1, 12)), DateTime.utc(2027, 7, 2, 7));
    expect(nextYoutubeDay(DateTime.utc(2027, 7, 2, 6, 59)), DateTime.utc(2027, 7, 2, 7)); // still the 1st there
  });

  group('reading against a stand-in YouTube', () {
    late HttpServer yt;
    final asked = <String>[];
    final tokens = <String>[];
    var expired = false, quota = false, live = true;

    setUp(() async {
      asked.clear();
      tokens.clear();
      expired = quota = false;
      live = true;
      yt = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      yt.listen((req) async {
        asked.add('${req.uri.path}?${req.uri.query}');
        final auth = req.headers.value('authorization') ?? '';
        tokens.add(auth);
        final res = req.response;
        if (expired && auth == 'Bearer old') {
          res.statusCode = 401;
          await res.close();
          return;
        }
        if (req.uri.path.endsWith('/liveBroadcasts')) {
          res.write(
            jsonEncode({
              'items': [
                if (live)
                  {
                    'id': 'vid1',
                    'snippet': {'liveChatId': 'chat1'},
                  },
              ],
            }),
          );
        } else if (req.uri.path.endsWith('/stream')) {
          if (quota) {
            res.statusCode = 403;
            res.write('{"error":{"errors":[{"reason":"quotaExceeded"}]}}');
            await res.close();
            return;
          }
          final page = req.uri.queryParameters['pageToken'];
          res.write('[{"items":[{"id":"${page ?? 'first'}","snippet":{"type":"textMessageEvent",');
          await res.flush();
          res.write('"textMessageDetails":{"messageText":"line ${page ?? 'first'}"}},');
          res.write('"authorDetails":{"displayName":"Sloth","channelId":"UC1"}}],"nextPageToken":"p${asked.length}"}]');
        } else if (req.uri.path.endsWith('/videos')) {
          res.write('{"items":[{"liveStreamingDetails":{"concurrentViewers":"42"}}]}');
        }
        await res.close();
      });
    });
    tearDown(() => yt.close(force: true));

    OwnChat make() => OwnChat()
      ..youtubeApiAt = 'http://127.0.0.1:${yt.port}/youtube/v3'
      ..youtubeStreamAt = 'http://127.0.0.1:${yt.port}/youtube/v3/liveChat/messages/stream';

    Future<void> until(bool Function() ok) async {
      for (var i = 0; i < 100 && !ok(); i++) {
        await Future<void>.delayed(const Duration(milliseconds: 30));
      }
    }

    test('finds the live chat, reads stream after stream and follows the page', () async {
      final chat = make()..start({'youtube': 'mine'}, youtube: ({bool fresh = false}) async => 'tok');
      await until(() => chat.lines.length >= 3);
      expect(chat.reading['youtube'], 'live');
      expect(chat.lines.map((l) => l.text).take(2), ['line first', 'line p2']);
      expect(asked.first, startsWith('/youtube/v3/liveBroadcasts?part=snippet&broadcastStatus=active'));
      expect(asked.where((a) => a.contains('liveChatId=chat1')).length, greaterThanOrEqualTo(3));
      expect(tokens.toSet(), {'Bearer tok'});
      expect(await chat.lookViewers().then((_) => chat.viewers['youtube']), 42);
      chat.stop();
      expect(PhoneLog.recent.any((l) => l.contains('own chat: youtube used about')), isTrue);
      expect(PhoneLog.recent.any((l) => l.contains('tok')), isFalse); // never the token
    });

    test('a turned-down token is swapped for a fresh one once', () async {
      expired = true;
      var turned = 0;
      final chat = make()
        ..start(
          {'youtube': 'mine'},
          youtube: ({bool fresh = false}) async {
            if (fresh) turned++;
            return turned > 0 ? 'new' : 'old';
          },
        );
      await until(() => chat.lines.isNotEmpty);
      expect(chat.lines.first.text, 'line first');
      expect(turned, 1);
      chat.stop();
    });

    test('no sign-in: it says so and reads nothing', () async {
      final chat = make()..start({'youtube': 'mine'}, youtube: ({bool fresh = false}) async => null);
      await until(() => (chat.reading['youtube'] ?? '').startsWith('offline'));
      expect(chat.reading['youtube'], 'offline: Sign in to YouTube under Places first.');
      expect(asked, isEmpty);
      chat.stop();
    });

    test('away chat (no phone sign-in handed in) leaves YouTube to the PC', () {
      final chat = make()..start({'youtube': '@sloth'});
      expect(chat.reading['youtube'], pcOnly);
      chat.stop();
    });

    test("the daily limit pauses YouTube chat until YouTube's next day", () async {
      quota = true;
      final chat = make()..start({'youtube': 'mine'}, youtube: ({bool fresh = false}) async => 'tok');
      await until(() => (chat.reading['youtube'] ?? '').contains('daily limit'));
      expect(
        chat.reading['youtube'],
        startsWith("offline: YouTube's daily limit is used up. YouTube chat is paused until"),
      );
      final streams = asked.where((a) => a.contains('/stream')).length;
      await Future<void>.delayed(const Duration(milliseconds: 300));
      expect(asked.where((a) => a.contains('/stream')).length, streams); // nothing more asked
      chat.stop();
    });
  });
}
