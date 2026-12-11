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

void main() {
  setUpAll(loadFonts);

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
      waiting.complete((key: 'sk_us-west-2_AbC123xyz', server: 'rtmps://example.kick/app', account: 'cozysloth'));
      await tester.pump();
      await tester.pump();
      expect(find.text('Key Added From cozysloth. Tap Save.'), findsOneWidget);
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
