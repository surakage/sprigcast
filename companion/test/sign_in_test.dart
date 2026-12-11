// Getting a stream key on the phone with no PC: sign-in pieces (PKCE, the one-shot loopback), the key sheet's
// Sign In and Get My Key, and which copied text counts as a key. SHOTS=dir saves a picture.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/phone_details.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/golive/sign_in.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

class FakeSignIn extends KeySignIn {
  FakeSignIn(this.answer);
  final Future<Fetched> Function(String place) answer;
  @override
  Future<Fetched> fetch(String place, {String? saved}) => answer(place);
}

/// YouTube for youtubeReady: answers each call from [reply] and keeps what was asked.
class FakeYoutube extends KeySignIn {
  FakeYoutube(this.reply);
  final Map<String, dynamic> Function(String method, String url, Object? json) reply;
  final asked = <String>[];
  final sent = <Object?>[];
  @override
  Future<Map<String, dynamic>> send(
    String method,
    Uri url, {
    Map<String, String>? form,
    Object? json,
    String? token,
    Map<String, String> headers = const {},
    required String who,
  }) async {
    asked.add('$method ${url.path.split('/').last}${url.query.isEmpty ? '' : '?${url.query}'}');
    sent.add(json ?? form);
    return {'_status': 200, ...reply(method, '$url', json)};
  }
}

Map<String, dynamic> ytStream(String id, String key) => {
  'id': id,
  'cdn': {
    'ingestionInfo': {'streamName': key},
  },
};

void main() {
  setUpAll(loadFonts);

  group('Go Live sets up YouTube', () {
    Map<String, dynamic> channel(String method, String url, Object? json, {List bound = const []}) {
      if (url.contains('sign') || url.endsWith('/token')) return {'access_token': 'at'};
      if (url.contains('liveStreams')) {
        return {
          'items': [ytStream('s1', 'aaaa-bbbb-cccc-dddd'), ytStream('s2', 'k2')],
        };
      }
      if (url.contains('broadcastStatus=completed')) {
        return {
          'items': [
            {
              'snippet': {'title': 'Old', 'actualEndTime': '2026-12-01T00:00:00Z'},
            },
            {
              'snippet': {'title': 'Cozy Sloth Night', 'actualEndTime': '2026-12-09T00:00:00Z'},
            },
          ],
        };
      }
      if (url.contains('liveBroadcasts?') && method == 'GET') {
        return {
          'items': [
            for (final b in bound)
              {
                'id': 'w1',
                'status': {'privacyStatus': 'unlisted', 'selfDeclaredMadeForKids': false, 'lifeCycleStatus': 'ready'},
                'contentDetails': {
                  'boundStreamId': b,
                  'latencyPreference': 'normal',
                  'enableDvr': true,
                  'monitorStream': {'enableMonitorStream': true, 'broadcastStreamDelayMs': 0},
                },
              },
          ],
        };
      }
      if (url.contains('bind')) return {};
      if (method == 'POST') return {'id': 'b9'};
      return {};
    }

    test('a stream already waiting on the key: nothing made', () async {
      final yt = FakeYoutube((m, u, j) => channel(m, u, j, bound: ['s1']));
      expect(await yt.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd'), 'waiting');
      expect(yt.asked.where((a) => a.startsWith('POST liveBroadcasts')), isEmpty);
    });

    test('nothing waiting: makes one with the last title, auto start, bound to the key', () async {
      final yt = FakeYoutube((m, u, j) => channel(m, u, j, bound: ['s2']));
      expect(await yt.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd'), 'made');
      final made = yt.sent[yt.asked.indexWhere((a) => a.startsWith('POST liveBroadcasts?part'))] as Map;
      expect((made['snippet'] as Map)['title'], 'Cozy Sloth Night');
      expect((made['status'] as Map)['privacyStatus'], 'public');
      expect((made['status'] as Map)['selfDeclaredMadeForKids'], false);
      expect(made['contentDetails'], {
        'enableAutoStart': true,
        'enableAutoStop': true,
        'enableDvr': true,
        'latencyPreference': 'normal',
      });
      expect(yt.asked.last, 'POST bind?id=b9&part=id&streamId=s1');
      expect((yt.sent.first as Map)['grant_type'], 'refresh_token');
    });

    test('a waiting stream keeps its own settings unless picked in Stream Details', () async {
      final yt = FakeYoutube((m, u, j) => channel(m, u, j, bound: ['s1']));
      await yt.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd');
      expect(yt.asked.where((a) => a.startsWith('PUT liveBroadcasts')), isEmpty, reason: 'unlisted stays unlisted');
      final picked = FakeYoutube((m, u, j) => channel(m, u, j, bound: ['s1']));
      await picked.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd', madeForKids: true, latency: 'ultraLow');
      final status = picked.sent[picked.asked.indexOf('PUT liveBroadcasts?part=status')] as Map;
      expect(status['status'], {'privacyStatus': 'unlisted', 'selfDeclaredMadeForKids': true});
      final cd = picked.sent[picked.asked.indexOf('PUT liveBroadcasts?part=contentDetails')] as Map;
      expect((cd['contentDetails'] as Map)['latencyPreference'], 'ultraLow');
      expect((cd['contentDetails'] as Map)['enableDvr'], true);
      expect((cd['contentDetails'] as Map)['monitorStream'], {
        'enableMonitorStream': true,
        'broadcastStreamDelayMs': 0,
      });
    });

    test('a new stream takes the picked audience, delay and rewind', () async {
      final yt = FakeYoutube(channel);
      await yt.youtubeReady(
        refresh: 'r',
        key: 'aaaa-bbbb-cccc-dddd',
        privacy: 'unlisted',
        madeForKids: true,
        latency: 'low',
        dvr: false,
      );
      final made = yt.sent[yt.asked.indexWhere((a) => a.startsWith('POST liveBroadcasts?part'))] as Map;
      expect(made['status'], {'privacyStatus': 'unlisted', 'selfDeclaredMadeForKids': true});
      expect((made['contentDetails'] as Map)['latencyPreference'], 'low');
      expect((made['contentDetails'] as Map)['enableDvr'], false);
    });

    test('Stream Details: opens with what YouTube has, Save goes to YouTube at once', () async {
      FlutterSecureStorage.setMockInitialValues({});
      for (final bound in [
        ['s1'],
        <String>[],
      ]) {
        final yt = FakeYoutube((m, u, j) {
          if (u.contains('videos?part=snippet') && m == 'GET') {
            return {
              'items': [
                {
                  'snippet': {
                    'categoryId': '22',
                    'tags': ['cozy'],
                  },
                },
              ],
            };
          }
          return channel(m, u, j, bound: bound);
        });
        final setup = GoSetup()..saveKey('youtube', 'aaaa-bbbb-cccc-dddd', null);
        setup.keepYoutubeSignIn('r');
        final d = PhoneDetails(setup, signIn: () => yt);
        final got = await d.ask('details.get', {'platform': 'youtube'});
        expect(got['waiting'], bound.isNotEmpty);
        expect(got['videoCategoryId'], '22');
        expect(got['tags'], ['cozy']);
        if (bound.isEmpty) expect(got['title'], 'Cozy Sloth Night', reason: 'nothing waiting: the last stream');
        if (bound.isNotEmpty) expect(got['privacy'], 'unlisted', reason: "the waiting stream's own");
        await d.ask('details.set', {'platform': 'youtube', 'title': 'From my phone'});
        expect(
          yt.asked.any(
            (a) => a.startsWith(bound.isEmpty ? 'POST liveBroadcasts?part' : 'PUT liveBroadcasts?part=snippet'),
          ),
          isTrue,
          reason: bound.isEmpty ? 'Save makes the stream, like the PC' : 'Save changes the waiting stream',
        );
      }
    });

    test('a typed title wins', () async {
      final yt = FakeYoutube(channel);
      await yt.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd', title: '  Phone Stream ');
      final made = yt.sent[yt.asked.indexWhere((a) => a.startsWith('POST liveBroadcasts?part'))] as Map;
      expect((made['snippet'] as Map)['title'], 'Phone Stream');
    });

    test('a key that is not on the channel, or a sign-in that ran out, says so', () async {
      final other = FakeYoutube(channel);
      await expectLater(other.youtubeReady(refresh: 'r', key: 'zzzz'), throwsA(isA<SignInProblem>()));
      final out = FakeYoutube((m, u, j) => u.endsWith('/token') ? {'error': 'invalid_grant'} : channel(m, u, j));
      await expectLater(
        out.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd'),
        throwsA(predicate((e) => '$e'.contains('Sign in to YouTube again'))),
      );
    });

    test('a new key forgets the YouTube sign-in', () {
      FlutterSecureStorage.setMockInitialValues({});
      final s = GoSetup()..saveKey('youtube', 'aaaa-bbbb-cccc-dddd', null);
      s.keepYoutubeSignIn('r');
      s.saveKey('youtube', 'aaaa-bbbb-cccc-dddd', null);
      expect(s.youtubeSignIn, 'r');
      s.saveKey('youtube', 'eeee-ffff-gggg-hhhh', null);
      expect(s.youtubeSignIn, isNull);
    });
  });

  test('PKCE challenge is the S256 of the verifier, like the PC', () {
    final (verifier, challenge) = pkcePair();
    expect(verifier.length, greaterThanOrEqualTo(43));
    expect(challenge, base64Url.encode(sha256.convert(utf8.encode(verifier)).bytes).replaceAll('=', ''));
    expect(verifier.contains('='), isFalse);
  });

  test('the loopback takes the code only with the right state', () async {
    final run = KeySignIn(open: (_) async {});
    final done = run.loopbackForTest((redirect, challenge, state) {
      // the "browser": first a stranger with the wrong state, then the real answer
      Timer.run(() async {
        // a raw socket: the test binding answers every HttpClient call with 400
        final u = Uri.parse(redirect);
        for (final s in ['wrong', state]) {
          final sock = await Socket.connect(u.host, u.port);
          sock.write('GET ${u.path}?code=abc&state=$s HTTP/1.1\r\nHost: ${u.host}\r\nConnection: close\r\n\r\n');
          await sock.flush();
          await sock.drain<void>();
          sock.destroy();
        }
      });
      return Uri.parse('https://example.invalid/auth');
    });
    final (code, redirect, verifier) = await done;
    expect(code, 'abc');
    expect(redirect, startsWith('http://127.0.0.1:'));
    expect(redirect, endsWith('/callback'));
    expect(verifier, isNotEmpty);
  });

  test('a sign-in can be stopped while it waits', () async {
    final run = KeySignIn(open: (_) async {});
    final done = run.loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth'));
    await Future<void>.delayed(const Duration(milliseconds: 50));
    run.cancel();
    await expectLater(done, throwsA(isA<SignInProblem>()));
  });

  test('YouTube takes the key a stream waits on, like the PC', () {
    Map s(String id, String key) => {
      'id': id,
      'cdn': {
        'ingestionInfo': {'streamName': key},
      },
    };
    final streams = [s('a', 'old-key'), s('b', 'studio-key'), s('c', 'saved-key')];
    expect(pickYoutubeKey(streams, waiting: ['b']), 'studio-key');
    expect(pickYoutubeKey(streams, saved: 'saved-key', waiting: ['b', 'c']), 'saved-key');
    expect(pickYoutubeKey(streams, saved: 'saved-key', waiting: ['b']), 'studio-key');
    expect(pickYoutubeKey(streams, saved: 'saved-key'), 'saved-key');
    expect(pickYoutubeKey(streams, saved: 'gone'), 'old-key');
    expect(pickYoutubeKey(const []), '');
  });

  test('copied text counts as a key only when it looks like one', () {
    expect(looksLikeKey('twitch', 'live_123456789_AbCdEfGhIjKlMn'), isTrue);
    expect(looksLikeKey('twitch', 'hello there'), isFalse);
    expect(looksLikeKey('youtube', 'abcd-efgh-ijkl-mnop-qrst'), isTrue);
    expect(looksLikeKey('youtube', 'https://youtube.com'), isFalse);
    expect(looksLikeKey('kick', 'sk_us-west-2_AbC123xyz'), isTrue);
    expect(looksLikeKey('kick', 'live_123'), isFalse);
  });

  for (final dark in [true, false]) {
    testWidgets('Sign In and Get My Key fills in the key, ${dark ? 'dark' : 'light'}', (tester) async {
      tester.view.physicalSize = const Size(412, 915) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      Canopy.use(dark);
      FlutterSecureStorage.setMockInitialValues({});
      final s = GoSetup();
      await tester.runAsync(s.load);
      final waiting = Completer<Fetched>();
      await tester.pumpWidget(
        RepaintBoundary(
          key: const ValueKey('shot'),
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            home: Scaffold(
              backgroundColor: Canopy.card,
              body: SingleChildScrollView(
                child: KeySheet(setup: s, place: 'kick', signIn: () => FakeSignIn((_) => waiting.future)),
              ),
            ),
          ),
        ),
      );
      expect(find.text('Sign In and Get My Key'), findsOneWidget);
      expect(find.text('Or open the Kick key page and copy it'), findsOneWidget);
      await tester.tap(find.byKey(const Key('signInKey')));
      await tester.pump();
      expect(find.text('Waiting for Kick…'), findsOneWidget);
      waiting.complete((
        key: 'sk_us-west-2_AbC123xyz',
        server: 'rtmps://example.kick/app',
        account: 'cozysloth',
        refresh: null,
        chat: 'cozysloth',
      ));
      await tester.pump();
      await tester.pump();
      expect(find.text('Signed In As cozysloth. Key Saved.'), findsOneWidget);
      expect(s.keys['kick'], 'sk_us-west-2_AbC123xyz', reason: 'saved at once, even if the sheet is never saved');
      expect(tester.widget<TextField>(find.byKey(const Key('chatName'))).controller!.text, 'cozysloth');
      final field = tester.widget<TextField>(find.byKey(const Key('keyField')));
      expect(field.controller!.text, 'sk_us-west-2_AbC123xyz');
      expect(tester.takeException(), isNull);
      final shots = Platform.environment['SHOTS'];
      if (shots != null) {
        await tester.runAsync(() async {
          final png =
              await (await tester
                      .renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')))
                      .toImage(pixelRatio: 2))
                  .toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/golkey-signin-${dark ? 'dark' : 'light'}-412.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }
      expect(goPlace('kick').server, isNot('rtmps://example.kick/app'));
    });
  }
}
