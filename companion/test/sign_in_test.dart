// Getting a stream key on the phone with no PC: sign-in pieces (PKCE, the one-shot loopback), the key sheet's
// Sign In and Get My Key, and which copied text counts as a key. SHOTS=dir saves a picture.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/phone_details.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/golive/sign_in.dart';
import 'package:sprigcast_companion/golive/sign_in_again.dart';
import 'package:sprigcast_companion/log.dart';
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

    test('a move: the PC\'s live broadcast is kept open, then carried on in, auto-stop back after', () async {
      Map<String, dynamic> live(String m, String u, Object? j, {bool auto = true, String state = 'live'}) {
        if (u.contains('liveBroadcasts?') && m == 'GET') {
          return {
            'items': [
              {
                'id': 'pc1',
                'status': {'privacyStatus': 'private', 'lifeCycleStatus': state},
                'contentDetails': {
                  'boundStreamId': 's1',
                  'enableAutoStop': auto,
                  'enableAutoStart': true,
                  'monitorStream': {'enableMonitorStream': false},
                },
              },
            ],
          };
        }
        return channel(m, u, j);
      }

      final hold = FakeYoutube((m, u, j) => live(m, u, j));
      expect(await hold.youtubeHoldOpen(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd'), (
        id: 'pc1',
        key: 'aaaa-bbbb-cccc-dddd',
      ));
      final off = hold.sent[hold.asked.indexWhere((a) => a.startsWith('PUT liveBroadcasts'))] as Map;
      expect((off['contentDetails'] as Map)['enableAutoStop'], false);

      final join = FakeYoutube((m, u, j) => live(m, u, j, auto: false));
      expect(await join.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd', join: 'pc1'), 'joined');
      expect(join.asked.where((a) => a.startsWith('POST liveBroadcasts')), isEmpty, reason: 'no new broadcast');

      final gone = FakeYoutube(
        (m, u, j) => u.contains('liveBroadcasts?') && m == 'GET' && !u.contains('id=pc1')
            ? {'items': []}
            : live(m, u, j, state: 'complete'),
      );
      expect(await gone.youtubeReady(refresh: 'r', key: 'aaaa-bbbb-cccc-dddd', join: 'pc1'), 'made');

      final back = FakeYoutube((m, u, j) => live(m, u, j, auto: false));
      await back.youtubeAutoStopOn(refresh: 'r', id: 'pc1');
      final on = back.sent[back.asked.indexWhere((a) => a.startsWith('PUT liveBroadcasts'))] as Map;
      expect((on['contentDetails'] as Map)['enableAutoStop'], true);
    });

    test(
      'a move with the PC on another key (its vertical place): the PC\'s broadcast is found and its key answered',
      () async {
        // Dew, trial 2689: the phone looked on its own key only and made a new broadcast
        Map<String, dynamic> live(String m, String u, Object? j) => u.contains('liveBroadcasts?') && m == 'GET'
            ? {
                'items': [
                  for (final (id, stream) in [('wide1', 's1'), ('tall2', 's2')])
                    if (!u.contains('&id=') || u.contains('&id=$id'))
                      {
                        'id': id,
                        'status': {'privacyStatus': 'private', 'lifeCycleStatus': 'live'},
                        'contentDetails': {'boundStreamId': stream, 'enableAutoStop': true},
                      },
                ],
              }
            : channel(m, u, j);
        const mine = 'aaaa-bbbb-cccc-dddd';
        PhoneLog.recent.clear();
        final tall = FakeYoutube(live);
        expect(await tall.youtubeHoldOpen(refresh: 'r', key: mine, known: 'tall2', stream: 's2'), (
          id: 'tall2',
          key: 'k2',
        ));
        expect(PhoneLog.recent.join('\n'), contains('the PC uses another key than this phone'));
        expect(PhoneLog.recent.join('\n'), isNot(contains(mine)));
        expect(PhoneLog.recent.join('\n'), isNot(contains('k2')));
        final join = FakeYoutube(live);
        expect(await join.youtubeReady(refresh: 'r', key: 'k2', join: 'tall2'), 'joined');
        expect(join.asked.where((a) => a.startsWith('POST liveBroadcasts')), isEmpty);

        // both shapes live: the one the PC names is taken, the other is left alone
        final both = FakeYoutube(live);
        expect(await both.youtubeHoldOpen(refresh: 'r', key: 'k2', known: 'wide1', stream: 's1'), (
          id: 'wide1',
          key: mine,
        ));
        expect(both.sent.whereType<Map>().where((s) => s['id'] == 'tall2'), isEmpty);

        // the PC on another channel's key: this phone's key as before, and that broadcast isn't on it
        final other = FakeYoutube(live);
        expect(await other.youtubeHoldOpen(refresh: 'r', key: mine, known: 'zz', stream: 's9'), isNull);
      },
    );

    testWidgets('a move sends to the PC\'s key that one time; the phone\'s own key and server stay', (tester) async {
      FlutterSecureStorage.setMockInitialValues({});
      final places = <List<Object?>>[];
      const ch = MethodChannel('sprigcast/phoneLive');
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
        if (call.method == 'start') {
          places.add((call.arguments as Map)['places'] as List);
          throw PlatformException(code: 'x', message: 'only the keys are looked at');
        }
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(ch, null));
      final setup = GoSetup()
        ..saveKey('youtube', 'mine-key', 'rtmps://my.own/live2')
        ..setOn('youtube', true)
        ..youtubeSignIn = 'r'
        ..youtubeJoin = (id: 'tall2', key: 'k2');
      final live = PhoneLive(signIn: () => FakeYoutube(channel));
      for (var i = 0; i < 2; i++) {
        await expectLater(live.start(setup, upright: true), throwsA(anything));
      }
      expect(places, [
        [
          {'name': 'YouTube', 'server': goPlace('youtube').server, 'key': 'k2'},
        ],
        [
          {'name': 'YouTube', 'server': 'rtmps://my.own/live2', 'key': 'mine-key'},
        ],
      ]);
      expect(setup.keys['youtube'], 'mine-key');
    });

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

  // iPhone: Twitch's page stayed up over the app after Cancel
  test('a sign-in that ends without success closes its page', () async {
    var closed = 0;
    const channel = MethodChannel('plugins.flutter.io/url_launcher');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'closeWebView') closed++;
      return null;
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    final run = KeySignIn(open: (_) async {});
    final done = expectLater(run.viewer('twitch'), throwsA(anything));
    run.cancel();
    await done;
    expect(closed, 1);
  });

  // iPhone, user 2026-12-23: "says waiting for kick", "i cant press the button anymore"
  test('Cancel ends the wait at once even when the page never says it opened', () async {
    final never = Completer<void>();
    final run = KeySignIn(open: (_) => never.future);
    final done = expectLater(
      run.loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth')),
      throwsA(isA<SignInProblem>()),
    );
    await Future<void>.delayed(const Duration(milliseconds: 50));
    run.cancel();
    await done.timeout(const Duration(seconds: 2));
  });

  testWidgets('back in the app: a closed page ends the wait, one still up does not', (tester) async {
    await tester.runAsync(() async {
      bool? up = true;
      final run = KeySignIn(open: (_) async {}, pageOpen: () async => up);
      var ended = false;
      final done = run
          .loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth'))
          .then<void>((_) {}, onError: (_) => ended = true);
      Future<void> back() async {
        await Future<void>.delayed(const Duration(milliseconds: 100));
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
        tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
        await Future<void>.delayed(const Duration(milliseconds: 700));
      }

      await back();
      expect(ended, isFalse);
      up = null; // can't be told: keep waiting
      await back();
      expect(ended, isFalse);
      up = false;
      await back();
      expect(ended, isTrue);
      await done;
    });
  });

  test('a page that cannot open ends the wait', () async {
    final run = KeySignIn(open: (_) async => throw SignInProblem('no browser'));
    await expectLater(
      run.loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth')),
      throwsA(isA<SignInProblem>()),
    );
  });

  testWidgets('while it waits, the button starts a new try, and the old one cannot end it', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    final s = GoSetup();
    await tester.runAsync(s.load);
    final tries = <Completer<Fetched>>[];
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(
          body: SingleChildScrollView(
            child: KeySheet(
              setup: s,
              place: 'kick',
              signIn: () => FakeSignIn((_) => (tries..add(Completer<Fetched>())).last.future),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.byKey(const Key('signInKey')));
    await tester.pump();
    expect(find.text('Waiting for Kick…'), findsOneWidget);
    await tester.tap(find.text('Try Again'));
    await tester.pump();
    expect(tries, hasLength(2));
    tries[0].completeError(SignInProblem('Sign-in stopped.'));
    await tester.pump();
    await tester.pump();
    expect(find.text('Waiting for Kick…'), findsOneWidget);
    expect(find.text('Sign-in stopped.'), findsNothing);
    tries[1].complete((key: 'sk_us-west-2_AbC123xyz', server: null, account: 'cozysloth', refresh: null, chat: null));
    await tester.pump();
    await tester.pump();
    expect(find.text('Signed In As cozysloth. Key Saved.'), findsOneWidget);
    expect(find.text('Sign In and Get My Key'), findsOneWidget);
  });

  // User 2026-12-23: "need a refresh to sign in back if timed out right now i have to sign out and sign back in"
  group('a sign-in that ran out', () {
    Future<GoSetup> signedIn(WidgetTester? tester) async {
      FlutterSecureStorage.setMockInitialValues({});
      final s = GoSetup();
      tester == null ? await s.load() : await tester.runAsync(s.load);
      s.saveKey('kick', 'sk_us-west-2_AbC123xyz', null);
      s.keepSignIn('kick', 'old');
      return s;
    }

    Map<String, dynamic> kick(String url) => url.contains('/categories')
        ? {'data': <Object>[]}
        : {
            'data': [
              {'slug': 'cozysloth', 'stream_title': 'Cozy'},
            ],
          };

    test('only the place saying no counts, not a busy helper', () async {
      final s = await signedIn(null);
      var answer = <String, dynamic>{'_status': 502, 'error': 'bad_reply'};
      final d = PhoneDetails(
        s,
        signIn: () => FakeYoutube((m, url, json) => url.contains('token') ? answer : kick(url)),
      );
      await expectLater(d.ask('details.get', {'platform': 'kick'}), throwsA(isA<SignInProblem>()));
      expect(s.ranOut, isEmpty);
      answer = {'_status': 429, 'error': 'slow_down'};
      await expectLater(d.ask('details.get', {'platform': 'kick'}), throwsA(isA<SignInProblem>()));
      expect(s.ranOut, isEmpty);
      answer = {'_status': 400, 'error': 'invalid_grant'};
      await expectLater(d.ask('details.get', {'platform': 'kick'}), throwsA(isA<SignInRanOut>()));
      expect(s.ranOut, {'kick'});
      expect(s.signInFor('kick'), 'old', reason: 'kept: signing in again replaces it');
      answer = {'_status': 200, 'access_token': 'at', 'refresh_token': 'new'};
      await d.ask('details.get', {'platform': 'kick'});
      expect(s.ranOut, isEmpty);
      expect(s.signInFor('kick'), 'new');
    });

    test('pages asking together use the sign-in once', () async {
      final s = await signedIn(null);
      var swaps = 0;
      PhoneDetails page() => PhoneDetails(
        s,
        signIn: () => FakeYoutube((m, url, json) {
          if (!url.contains('token')) return kick(url);
          return {'_status': 200, 'access_token': 'at', 'refresh_token': 'new${++swaps}'};
        }),
      );
      await Future.wait([
        for (var i = 0; i < 3; i++) page().ask('details.get', {'platform': 'kick'}),
      ]);
      expect(swaps, 1);
      expect(s.signInFor('kick'), 'new1');
    });

    testWidgets('Sign In Again keeps the switch as it was', (tester) async {
      final s = await signedIn(tester);
      s
        ..setOn('kick', false)
        ..setRanOut('kick');
      var done = 0;
      await tester.pumpWidget(
        MaterialApp(
          theme: Canopy.theme(),
          home: Scaffold(
            body: SignInAgain(
              setup: s,
              place: 'kick',
              done: () => done++,
              signIn: () => FakeSignIn(
                (_) async =>
                    (key: 'sk_us-west-2_AbC123xyz', server: null, account: 'c', refresh: 'fresh', chat: 'cozysloth'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Sign In Again'));
      await tester.pump();
      await tester.pump();
      expect(done, 1);
      expect(s.ranOut, isEmpty);
      expect(s.signInFor('kick'), 'fresh');
      expect(s.on, isNot(contains('kick')));
      expect(s.keys['kick'], 'sk_us-west-2_AbC123xyz');
    });
  });

  group("Kick's fixed port", () {
    late int port;
    late SignInPort? held;
    setUp(() async {
      final s = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
      port = s.port;
      await s.close();
    });
    tearDown(() async => (await SignInPort.open(port, pause: Duration.zero))?.close());

    Future<void> visit(String path) async {
      final sock = await Socket.connect('127.0.0.1', port);
      sock.write('GET $path HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n');
      await sock.flush();
      await sock.drain<void>();
      sock.destroy();
    }

    // Report SC-R844RF: after a stopped try the phone called the port busy for minutes, so every next try failed.
    test('a stopped try keeps the port, and the next try uses it', () async {
      final states = <String>[];
      Future<(String, String, String)> start(KeySignIn run) => run.loopbackForTest(
        (r, c, state) {
          states.add(state);
          return Uri.parse('https://example.invalid/auth');
        },
        port: port,
        host: 'localhost',
      );
      final first = KeySignIn(open: (_) async {});
      final stopped = expectLater(start(first), throwsA(isA<SignInProblem>()));
      await Future<void>.delayed(const Duration(milliseconds: 100));
      held = await SignInPort.open(port);
      first.cancel();
      await stopped;
      // still ours: nothing asks the phone for it a second time
      await expectLater(HttpServer.bind(InternetAddress.loopbackIPv4, port), throwsA(isA<SocketException>()));
      await visit('/callback?code=late&state=${states[0]}'); // nobody waits: only answered

      final second = start(KeySignIn(open: (_) async {}));
      await Future<void>.delayed(const Duration(milliseconds: 100));
      expect(await SignInPort.open(port), same(held));
      await visit('/callback?code=late&state=${states[0]}'); // the first try's page can't finish the second
      await visit('/callback?code=abc&state=${states[1]}');
      final (code, redirect, _) = await second;
      expect(code, 'abc');
      expect(redirect, 'http://localhost:$port/callback');
    });

    test('a port the phone closed is opened again', () async {
      held = await SignInPort.open(port);
      await held!.close();
      final again = await SignInPort.open(port);
      expect(again, isNot(same(held)));
      await visit('/');
    });

    test('a port that is busy for a moment is waited for; one that stays busy says so', () async {
      final other = await ServerSocket.bind(InternetAddress.loopbackIPv4, port);
      // the phone's IPv6 half may be free, and is enough by itself: this machine may have none
      if (await SignInPort.open(port, pause: Duration.zero) case final half?) {
        await half.close();
        await other.close();
        return;
      }
      Timer(const Duration(milliseconds: 60), other.close);
      expect(await SignInPort.open(port, pause: const Duration(milliseconds: 50)), isNotNull);
    });
  });

  test('stopped while the port was opening: no page opens', () async {
    var pages = 0;
    final run = KeySignIn(open: (_) async => pages++);
    final done = expectLater(
      run.loopbackForTest((r, c, s) => Uri.parse('https://example.invalid/auth')),
      throwsA(isA<SignInProblem>()),
    );
    run.cancel();
    await done;
    expect(pages, 0);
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
