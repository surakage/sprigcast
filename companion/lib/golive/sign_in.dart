// Sign in on the phone to fetch a stream key, the same sign-ins SprigCast uses on the PC (Settings > Stream):
// - Twitch: the device-code sign-in with SprigCast's public Twitch app (no secret, no redirect), then Helix
//   streams/key.
// - YouTube and Kick: a browser sign-in back to a one-shot server on this phone (127.0.0.1, like the PC's loopback)
//   with PKCE; the code goes to SprigCast's sign-in helper (signin.slothbloom.com), which holds the secrets, for a
//   token; then the key is read (YouTube: a reusable key, made when there is none; Kick: key and server).
// Each place also keeps its sign-in (the refresh token, in the Keychain / Keystore with the keys): YouTube so Go Live
// can make the YouTube stream itself when nothing waits on the key, like the PC's Stream Details (user 2026-12-10),
// and all three for the Stream Details step before the Ready Check (title, category, tags; user 2026-12-11). The page opens inside the app (Custom Tab / Safari view), so the phone keeps listening.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter/services.dart' show MethodChannel;
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:url_launcher/url_launcher.dart';

import '../log.dart';
import '../i18n.dart';

/// SprigCast's public Client IDs, the same as the PC (src/sprigcast/output/twitch_auth.py, service_signin.py).
const twitchClientId = 'jsv3nwvolg6ph5e5s9tyzphwzcyvbp';
const youtubeClientId = '497399863565-mmjhhrvqkdqvhvucg38orn04sa0cnobp.apps.googleusercontent.com';
const kickClientId = '01M7JQPKVG11WQPN9YZDNZV8KW';
const signInHelper = 'https://signin.slothbloom.com/v1/token';
const kickPort = 51587; // Kick matches the redirect exactly: http://localhost:51587/callback

/// Calls [onResume] each time the app comes back to the front (null where there is no app, as in plain tests).
AppLifecycleListener? _lifecycle(void Function() onResume) {
  try {
    return AppLifecycleListener(onResume: onResume);
  } catch (_) {
    return null;
  }
}

class SignInProblem implements Exception {
  SignInProblem(this.message);
  final String message;
  @override
  String toString() => message;
}

/// The place turned a kept sign-in down: only signing in again helps. (A lost connection or a busy helper is a plain
/// [SignInProblem]: the sign-in is still good.)
class SignInRanOut extends SignInProblem {
  SignInRanOut(super.message);
}

/// What a sign-in found: the key, and Kick's server when it has its own.
/// refresh: the sign-in, kept for Stream Details and [KeySignIn.youtubeReady] (null when the place gave none).
/// chat: the channel the phone reads chat from in a phone stream (Twitch login, Kick slug, 'channel/UC…').
typedef Fetched = ({String key, String? server, String account, String? refresh, String? chat});

/// Opens a page inside the app (Custom Tab / Safari view). Tests swap it.
typedef OpenPage = Future<void> Function(Uri page);

/// The last page went to the phone's own browser instead of opening inside the app.
bool _outside = false;

Future<void> openInApp(Uri page) async {
  bool? ok;
  _outside = false;
  try {
    ok = await launchUrl(page, mode: LaunchMode.inAppBrowserView);
  } catch (_) {}
  // iPhone: false = the streamer closed the page before it loaded, so don't send them to Safari with it
  if (ok == false && Platform.isIOS) throw SignInProblem(t('Sign-in stopped.'));
  if (ok != true) {
    _outside = true;
    await launchUrl(page, mode: LaunchMode.externalApplication);
  }
}

/// iPhone: is the sign-in page still up over the app? null when that can't be told (Android, or the page is in Safari).
Future<bool?> pageOpenInApp() async {
  if (!Platform.isIOS || _outside) return null;
  try {
    return await KeySignIn._signInChannel.invokeMethod<bool>('pageOpen');
  } catch (_) {
    return null;
  }
}

Future<void> closeInApp() async {
  try {
    await closeInAppWebView();
  } catch (_) {}
}

String _b64(List<int> bytes) => base64Url.encode(bytes).replaceAll('=', '');

/// (verifier, S256 challenge), like the PC's pkce_pair.
(String, String) pkcePair([Random? random]) {
  final r = random ?? Random.secure();
  final verifier = _b64(List.generate(48, (_) => r.nextInt(256)));
  return (verifier, _b64(sha256.convert(utf8.encode(verifier)).bytes));
}

/// A fixed port on this phone that a sign-in page comes back to (Kick's). Opened once, then kept for the next try: on
/// an Android 10 phone the port stayed busy for minutes after a stopped sign-in (report SC-R844RF), so letting it go
/// and asking for it again left Kick failing until the app was restarted.
class SignInPort {
  SignInPort._(this.port);

  static final Map<int, SignInPort> _kept = {};

  final int port;
  final List<HttpServer> _servers = [];

  /// The sign-in that is waiting now. Nobody: a late page still gets an answer, and nothing else happens.
  Future<void> Function(HttpRequest)? _waiting;

  /// The kept port when it still answers (an iPhone closes it while the app sleeps), or a new one; null when it's busy.
  static Future<SignInPort?> open(int port, {Duration pause = const Duration(milliseconds: 500)}) async {
    final kept = _kept[port];
    if (kept != null) {
      if (await kept._answers()) return kept;
      await kept.close();
    }
    for (var left = 3; ; left--) {
      final fresh = SignInPort._(port);
      // "localhost" may be tried as ::1 first (Safari), so listen there too; either one alone is enough
      for (final at in [InternetAddress.loopbackIPv4, InternetAddress.loopbackIPv6]) {
        try {
          fresh._servers.add(await HttpServer.bind(at, port));
        } on SocketException catch (e) {
          if (at.type == InternetAddressType.IPv4) {
            PhoneLog.add('sign-in: port $port is taken (${e.osError?.errorCode}: ${e.osError?.message ?? e.message})');
          }
        }
      }
      if (fresh._servers.isNotEmpty) {
        for (final s in fresh._servers) {
          s.listen(fresh._answer, onError: (_) {});
        }
        return _kept[port] = fresh;
      }
      if (left == 0) return null;
      await Future<void>.delayed(pause);
    }
  }

  Future<void> _answer(HttpRequest req) async {
    final waiting = _waiting;
    if (waiting != null) return waiting(req);
    await _signInPage(req, false);
  }

  Future<bool> _answers() async {
    for (final s in _servers) {
      // a real page, not just a connection: after sleep a phone can take the call with nobody there to answer it
      Socket? call;
      try {
        call = await Socket.connect(s.address, port, timeout: const Duration(seconds: 1));
        call.write('GET /ready HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n');
        await call.first.timeout(const Duration(seconds: 1));
      } catch (_) {
        return false;
      } finally {
        call?.destroy();
      }
    }
    return true;
  }

  Future<void> close() async {
    if (_kept[port] == this) _kept.remove(port);
    for (final s in _servers) {
      // a server the phone already closed may never say it's done
      await Future.any<void>([
        s.close(force: true).then<void>((_) {}).catchError((_) {}),
        Future<void>.delayed(const Duration(seconds: 1)),
      ]);
    }
  }
}

/// The little page the browser shows when it comes back to this phone.
Future<void> _signInPage(HttpRequest req, bool ok) async {
  req.response
    ..statusCode = 200
    ..headers.contentType = ContentType.html;
  req.response.write(
    t(
      '<!doctype html><meta name=viewport content="width=device-width"><body style="font-family:sans-serif;background:#0A0E0C;color:#E3EBE6;text-align:center;padding:48px 20px"><h2>{0}</h2><p>Go back to SprigCast Companion.</p></body>',
      [ok ? t('Signed in') : t("Sign-in didn't finish")],
    ),
  );
  await req.response.close();
}

/// The PC's YouTube broadcast a move carries on in, and the stream key it's fed by (never logged or kept).
typedef YoutubeJoin = ({String id, String key});

class KeySignIn {
  KeySignIn({HttpClient Function()? client, OpenPage? open, Future<bool?> Function()? pageOpen})
    : _client = client ?? HttpClient.new,
      _open = open ?? openInApp,
      _pageOpen = pageOpen ?? pageOpenInApp;

  final HttpClient Function() _client;
  final OpenPage _open;
  final Future<bool?> Function() _pageOpen;
  bool _cancelled = false;
  HttpServer? _server;
  Completer<String>? _got;
  final _stop = Completer<void>();

  /// Stops a sign-in that is waiting (the sheet closed, or Cancel).
  void cancel() {
    if (!_cancelled) PhoneLog.add('sign-in: stopped here');
    _cancelled = true;
    if (!_stop.isCompleted) _stop.complete();
    _server?.close(force: true);
    if (_got?.isCompleted == false) _got!.completeError(SignInProblem(t('Sign-in stopped.')));
  }

  /// Signs in to [place] and fetches its key. While the browser is open the app is out of sight: on Android a short
  /// "Signing In" service keeps it awake, or the phone freezes it and the sign-in never finishes (S25, 2026-12-11).
  Future<Fetched> fetch(String place, {String? saved}) => _run(
    place,
    () => switch (place) {
      'twitch' => twitch(),
      'youtube' => youtube(saved: saved),
      _ => kick(),
    },
  );

  /// Signs a viewer in to [place] (I Watch): only who they are, so it asks for nothing else and fetches no key.
  Future<({String access, String? refresh})> viewer(String place) => _run(
    place,
    () => switch (place) {
      'twitch' => _twitchTokens(''),
      'youtube' => _youtubeTokens('https://www.googleapis.com/auth/youtube.readonly'),
      _ => _kickTokens('user:read'),
    },
  );

  Future<T> _run<T>(String place, Future<T> Function() work) async {
    final name = switch (place) {
      'twitch' => 'Twitch',
      'youtube' => 'YouTube',
      'kick' => 'Kick',
      _ => throw SignInProblem(t('No sign-in for this place. Paste the key instead.')),
    };
    PhoneLog.add('sign-in: $place started');
    await _keepAwake(true, name);
    try {
      // Cancel answers at once, whatever the sign-in is waiting for right then
      final got = await Future.any([work(), _stop.future.then<T>((_) => throw SignInProblem(t('Sign-in stopped.')))]);
      PhoneLog.add('sign-in: $place done');
      await _toFront(name);
      return got;
    } catch (e) {
      PhoneLog.add('sign-in: $place ended: $e');
      // iPhone: the place's page would stay up over the words that say why (Twitch's did). Here, not where the work
      // ends: that can come later than the next try, and would close the next try's page
      await closeInApp();
      rethrow;
    } finally {
      await _keepAwake(false, name);
    }
  }

  static const _signInChannel = MethodChannel('sprigcast/signIn');

  Future<void> _keepAwake(bool on, String name) async {
    if (!Platform.isAndroid) return;
    await _signInChannel.invokeMethod(on ? 'start' : 'stop', {'place': name}).catchError((_) => null);
  }

  /// Android: back over the sign-in page when it's done (a Custom Tab can't be closed from the app), and a "Signed In,
  /// tap to go back" note for when Android won't let the app come forward by itself.
  Future<void> _toFront(String place) async {
    if (!Platform.isAndroid) return;
    await _signInChannel.invokeMethod('front', {'place': place}).catchError((_) => null);
  }

  // HTTP ---------------------------------------------------------------------------------------------------------

  /// One HTTP call; the answer's JSON with its status under _status. Tests swap it.
  Future<Map<String, dynamic>> send(
    String method,
    Uri url, {
    Map<String, String>? form,
    Object? json,
    String? token,
    Map<String, String> headers = const {},
    required String who,
  }) async {
    final client = _client()..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await client.openUrl(method, url).timeout(const Duration(seconds: 15));
      req.headers.set('Accept', 'application/json');
      if (token != null) req.headers.set('Authorization', 'Bearer $token');
      headers.forEach(req.headers.set);
      List<int>? body;
      if (form != null) {
        req.headers.contentType = ContentType('application', 'x-www-form-urlencoded', charset: 'utf-8');
        body = utf8.encode(Uri(queryParameters: form).query);
      } else if (json != null) {
        req.headers.contentType = ContentType.json;
        body = utf8.encode(jsonEncode(json));
      }
      if (body != null) {
        req.contentLength = body.length; // not chunked
        req.add(body);
      } else if (method != 'GET') {
        req.contentLength = 0; // an empty POST (YouTube's bind)
      }
      final res = await req.close().timeout(const Duration(seconds: 20));
      final text = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 20));
      Map<String, dynamic> data;
      try {
        final d = jsonDecode(text.isEmpty ? '{}' : text);
        data = d is Map<String, dynamic> ? d : {'data': d};
      } catch (_) {
        data = {};
      }
      data['_status'] = res.statusCode;
      return data;
    } on TimeoutException {
      throw SignInProblem(t("{0} didn't answer. Check the connection and try again.", [who]));
    } on SocketException {
      throw SignInProblem(t("Couldn't reach {0}. Check the connection and try again.", [who]));
    } finally {
      client.close(force: true);
    }
  }

  static String _said(Map<String, dynamic> r) {
    final e = r['error'];
    final m = r['message'] ?? r['error_description'] ?? (e is Map ? e['message'] : e);
    // Google's reason says why (YouTube "Forbidden" alone didn't, iPhone 2026-12-11): e.g. insufficientPermissions
    final why = e is Map ? ((e['errors'] as List?)?.whereType<Map>().firstOrNull?['reason']) : null;
    if (m == null) return 'error ${r['_status']}';
    return why != null && '$why'.toLowerCase() != '$m'.toLowerCase() ? '$m ($why)' : '$m';
  }

  // Twitch: device code -------------------------------------------------------------------------------------------

  Future<({String access, String? refresh})> _twitchTokens(
    String scopes, {
    Duration every = const Duration(seconds: 5),
  }) async {
    final start = await send(
      'POST',
      Uri.parse('https://id.twitch.tv/oauth2/device'),
      form: {'client_id': twitchClientId, 'scopes': scopes},
      who: 'Twitch',
    );
    final device = start['device_code'] as String?;
    if (device == null) throw SignInProblem(t('Twitch refused to start sign-in: {0}.', [_said(start)]));
    final user = '${start['user_code'] ?? ''}';
    var page = '${start['verification_uri'] ?? 'https://www.twitch.tv/activate'}';
    if (!page.contains('device-code=') && user.isNotEmpty) {
      page += '${page.contains('?') ? '&' : '?'}device-code=${Uri.encodeQueryComponent(user)}';
    }
    final wait = Duration(seconds: (start['interval'] as num?)?.toInt() ?? every.inSeconds);
    final until = DateTime.now().add(Duration(seconds: (start['expires_in'] as num?)?.toInt() ?? 1800));
    if (_cancelled) throw SignInProblem(t('Sign-in stopped.'));
    // not waited for: an iPhone answers only once the page has loaded, and that answer may never come
    SignInProblem? closed;
    unawaited(
      _open(Uri.parse(page)).catchError((Object e) {
        closed = e is SignInProblem ? e : SignInProblem('$e');
      }),
    );
    String? token, refresh;
    var misses = 0;
    PhoneLog.add('twitch sign-in: code made, waiting for the streamer (every ${wait.inSeconds} s)');
    // Back from the browser: ask Twitch at once instead of waiting out the pause (Android may have cut the last ask)
    Completer<void>? back;
    final lifecycle = _lifecycle(() {
      PhoneLog.add('twitch sign-in: back in the app, asking Twitch now');
      if (back?.isCompleted == false) back!.complete();
    });
    try {
      while (token == null) {
        if (_cancelled) throw SignInProblem(t('Sign-in stopped.'));
        if (DateTime.now().isAfter(until)) throw SignInProblem(t('The Twitch code ran out. Try again.'));
        back = Completer<void>();
        await Future.any([Future<void>.delayed(wait < every ? wait : every), back.future, _stop.future]);
        if (closed case final e?) throw e;
        if (_cancelled) throw SignInProblem(t('Sign-in stopped.'));
        // One slow or missed answer while the streamer is busy in the browser (the app is in the background, the
        // phone may switch Wi-Fi/mobile) doesn't end the sign-in: keep asking until the code runs out.
        final Map<String, dynamic> r;
        try {
          r = await send(
            'POST',
            Uri.parse('https://id.twitch.tv/oauth2/token'),
            form: {
              'client_id': twitchClientId,
              'scopes': scopes,
              'device_code': device,
              'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
            },
            who: 'Twitch',
          );
        } on SignInProblem catch (e) {
          misses++;
          PhoneLog.add('twitch sign-in: no answer while waiting (${e.message}), asking again ($misses)');
          continue;
        }
        if (r['access_token'] is String) {
          token = r['access_token'] as String;
          refresh = r['refresh_token'] is String ? r['refresh_token'] as String : null;
          break;
        }
        final said = _said(r);
        if (said == 'authorization_pending' || said == 'slow_down') continue;
        PhoneLog.add('twitch sign-in: Twitch said $said');
        if (said == 'access_denied') throw SignInProblem(t('Sign-in was declined on Twitch.'));
        throw SignInProblem(t('Twitch sign-in failed: {0}.', [said]));
      }
    } finally {
      lifecycle?.dispose();
    }
    await closeInApp();
    return (access: token, refresh: refresh);
  }

  Future<Fetched> twitch({Duration every = const Duration(seconds: 5)}) async {
    // channel:manage:broadcast: the Stream Details step changes the title, category and tags (as on the PC)
    final (access: token, :refresh) = await _twitchTokens(
      'channel:read:stream_key channel:manage:broadcast',
      every: every,
    );
    final h = {'Client-Id': twitchClientId};
    final users = await send(
      'GET',
      Uri.parse('https://api.twitch.tv/helix/users'),
      token: token,
      headers: h,
      who: 'Twitch',
    );
    final me = (users['data'] as List?)?.cast<Map>().firstOrNull;
    if (me == null) throw SignInProblem(t("Twitch didn't return your account."));
    final keys = await send(
      'GET',
      Uri.parse('https://api.twitch.tv/helix/streams/key?broadcaster_id=${me['id']}'),
      token: token,
      headers: h,
      who: 'Twitch',
    );
    final key = (keys['data'] as List?)?.cast<Map>().firstOrNull?['stream_key'] as String?;
    if (key == null || key.isEmpty) throw SignInProblem(t("Twitch didn't return a stream key."));
    return (
      key: key,
      server: null,
      account: '${me['display_name'] ?? me['login'] ?? 'Twitch'}',
      refresh: refresh,
      chat: me['login'] is String ? me['login'] as String : null,
    );
  }

  // YouTube and Kick: browser sign-in back to this phone ---------------------------------------------------------

  @visibleForTesting
  Future<(String, String, String)> loopbackForTest(
    Uri Function(String redirect, String challenge, String state) page, {
    int port = 0,
    String host = '127.0.0.1',
  }) => _loopback(who: 'Test', page: page, port: port, host: host);

  static SignInProblem _busy(int port, String who) =>
      SignInProblem(t('Port {0} on this phone is busy, so {1} sign-in can\'t finish. Try again.', [port, who]));

  /// Waits for the sign-in page to come back to http://[host]:[port]/callback with the code.
  Future<(String code, String redirect, String verifier)> _loopback({
    required String who,
    required Uri Function(String redirect, String challenge, String state) page,
    int port = 0,
    String host = '127.0.0.1',
  }) async {
    final (verifier, challenge) = pkcePair();
    final state = _b64(List.generate(24, (_) => Random.secure().nextInt(256)));
    // Kick's port is always the same one and is kept between tries; YouTube takes any free one, just for this try.
    final SignInPort? kept;
    try {
      kept = port == 0 ? null : await SignInPort.open(port);
      if (port == 0) _server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    } on SocketException {
      throw _busy(port, who);
    }
    if (port != 0 && kept == null) throw _busy(port, who);
    final bound = kept?.port ?? _server!.port;
    final redirect = 'http://$host:$bound/callback';
    final got = _got = Completer<String>();
    Future<void> answer(HttpRequest req) async {
      final q = req.uri.queryParameters;
      final ok = req.uri.path == '/callback' && q['code'] != null && q['state'] == state;
      await _signInPage(req, ok);
      if (got.isCompleted) return;
      if (ok) {
        got.complete(q['code']!);
      } else if (q['error'] != null) {
        got.completeError(SignInProblem(t('{0} sign-in was declined ({1}).', [who, q['error']])));
      }
    }

    kept?._waiting = answer;
    _server?.listen(answer, onError: (_) {});
    // The page closed by its own X says nothing, so look when the app is back in front (that alone isn't enough: a
    // phone that was locked comes back with the page still up).
    final lifecycle = _lifecycle(() async {
      await Future<void>.delayed(const Duration(milliseconds: 500));
      if (await _pageOpen() != false || got.isCompleted) return;
      PhoneLog.add('sign-in: the page was closed before it finished');
      got.completeError(SignInProblem(t('Sign-in stopped.')));
    });
    try {
      if (_cancelled) throw SignInProblem(t('Sign-in stopped.')); // stopped while the port was opening
      // (in here: with no browser to open, this try lets go too)
      // Opening isn't waited for by itself: an iPhone answers only once the page has loaded, and when that answer never
      // came neither Cancel nor the 5 minutes could end the wait. A page that can't open still ends it.
      final code = await Future.any([got.future, _open(page(redirect, challenge, state)).then((_) => got.future)])
          .timeout(const Duration(minutes: 5));
      return (code, redirect, verifier);
    } on TimeoutException {
      throw SignInProblem(t('{0} sign-in took too long. Try again.', [who]));
    } finally {
      lifecycle?.dispose();
      if (kept?._waiting == answer) kept?._waiting = null; // a newer try may be waiting already
      await closeInApp(); // before anything slow: the next try may open its own page
      unawaited(_server?.close(force: true));
      _server = null;
    }
  }

  Future<({String access, String? refresh})> _swap(
    String service,
    String code,
    String verifier,
    String redirect,
    String who,
  ) async {
    final r = await send(
      'POST',
      Uri.parse(signInHelper),
      // keep: the helper hands back the refresh token too (Stream Details and YouTube's Go Live use it)
      form: {'service': service, 'code': code, 'code_verifier': verifier, 'redirect_uri': redirect, 'keep': '1'},
      who: t("SprigCast's sign-in helper"),
    );
    final token = r['access_token'];
    if (token is! String || token.isEmpty) throw SignInProblem(t('{0} sign-in failed: {1}.', [who, _said(r)]));
    final refresh = r['refresh_token'];
    return (access: token, refresh: refresh is String && refresh.isNotEmpty ? refresh : null);
  }

  Future<({String access, String? refresh})> _youtubeTokens(String scope) async {
    final (code, redirect, verifier) = await _loopback(
      who: 'Google',
      page: (redirect, challenge, state) => Uri.https('accounts.google.com', '/o/oauth2/v2/auth', {
        'client_id': youtubeClientId,
        'redirect_uri': redirect,
        'response_type': 'code',
        'scope': scope,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
        'state': state,
        // offline + consent: Google hands over a refresh token, so Go Live can set up the YouTube stream later
        // (the PC's Stream Details sign-in asks the same way)
        'access_type': 'offline',
        'prompt': 'consent select_account',
      }),
    );
    return _swap('youtube', code, verifier, redirect, 'Google');
  }

  Future<Fetched> youtube({String? saved}) async {
    final signIn = await _youtubeTokens('https://www.googleapis.com/auth/youtube');
    final token = signIn.access;
    const api = 'https://www.googleapis.com/youtube/v3';
    final list = await send(
      'GET',
      Uri.parse('$api/liveStreams?part=id,cdn,snippet,contentDetails&mine=true&maxResults=50'),
      token: token,
      who: 'YouTube',
    );
    if ('${list['error']}'.contains('liveStreamingNotEnabled') || '${list['error']}'.contains('not enabled')) {
      throw SignInProblem(
        t(
          "Live streaming isn't on for this YouTube channel yet. Turn it on at youtube.com/features (it can take up to a day), then try again.",
        ),
      );
    }
    final items = (list['items'] as List? ?? const []).whereType<Map>().where((s) {
      final reusable = (s['contentDetails'] as Map?)?['isReusable'] ?? true;
      final kind = (s['cdn'] as Map?)?['ingestionType'] ?? 'rtmp';
      final title = (s['snippet'] as Map?)?['title'];
      return reusable == true && kind == 'rtmp' && title != 'SprigCast Vertical';
    }).toList();
    // Only a key a YouTube stream is waiting on shows up (user 2026-12-10: the first key wasn't the one Studio uses,
    // so YouTube stayed off air). Same pick as the PC (output/service_signin.pick_youtube_key): the waiting streams'
    // keys come from the live, then upcoming, then the Stream-now broadcasts.
    final waiting = <String>[];
    for (final q in [
      'broadcastStatus=active&broadcastType=all',
      'broadcastStatus=upcoming&broadcastType=all',
      'broadcastType=persistent&mine=true',
    ]) {
      final r = await send(
        'GET',
        Uri.parse('$api/liveBroadcasts?part=id,snippet,contentDetails&$q&maxResults=50'),
        token: token,
        who: 'YouTube',
      );
      final bs = (r['items'] as List? ?? const []).whereType<Map>().toList()
        ..sort(
          (a, b) => '${(a['snippet'] as Map?)?['scheduledStartTime'] ?? '9999'}'.compareTo(
            '${(b['snippet'] as Map?)?['scheduledStartTime'] ?? '9999'}',
          ),
        );
      waiting.addAll(
        bs.map((b) => '${(b['contentDetails'] as Map?)?['boundStreamId'] ?? ''}').where((i) => i.isNotEmpty),
      );
    }
    // which channel this is (Google's account picker can hand over a brand channel instead of the personal one)
    final ch = await send('GET', Uri.parse('$api/channels?part=snippet&mine=true'), token: token, who: 'YouTube');
    final mine = (ch['items'] as List?)?.whereType<Map>().firstOrNull;
    final channel = '${(mine?['snippet'] as Map?)?['title'] ?? 'YouTube'}';
    final chatName = mine?['id'] is String ? 'channel/${mine!['id']}' : null;
    final all = (list['items'] as List? ?? const []).whereType<Map>().toList();
    final picked = pickYoutubeKey(items.isEmpty ? all : items, saved: saved, waiting: waiting);
    PhoneLog.add('youtube key: $youtubeKeyWhy');
    if (picked.isNotEmpty) {
      return (key: picked, server: null, account: channel, refresh: signIn.refresh, chat: chatName);
    }
    // never a new key behind the streamer's back (user 2026-12-10: the key it pulled was in none of their lists)
    throw SignInProblem(
      t(
        'The YouTube channel "{0}" has no stream key yet. Open YouTube Studio, tap Go Live once so it makes one, then try again. Signed in to the wrong channel? Sign in again and pick the other one.',
        [channel],
      ),
    );
  }

  Future<({String access, String? refresh})> _kickTokens(String scope) async {
    final (code, redirect, verifier) = await _loopback(
      who: 'Kick',
      port: kickPort,
      host: 'localhost',
      page: (redirect, challenge, state) => Uri.https('id.kick.com', '/oauth/authorize', {
        'response_type': 'code',
        'client_id': kickClientId,
        'redirect_uri': redirect,
        'scope': scope,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
        'state': state,
      }),
    );
    return _swap('kick', code, verifier, redirect, 'Kick');
  }

  Future<Fetched> kick() async {
    final signIn = await _kickTokens('user:read channel:read channel:write streamkey:read');
    final token = signIn.access;
    final r = await send('GET', Uri.parse('https://api.kick.com/public/v1/channels'), token: token, who: 'Kick');
    final channel = (r['data'] as List?)?.whereType<Map>().firstOrNull;
    if (channel == null) {
      throw SignInProblem(t("Kick didn't return your channel. Allow every permission Kick asks for."));
    }
    final stream = channel['stream'] as Map? ?? const {};
    final key = '${stream['key'] ?? ''}';
    if (key.isEmpty) throw SignInProblem(t("Kick didn't share the stream key. Sign in again and allow it."));
    final url = '${stream['url'] ?? ''}';
    final slug = '${channel['slug'] ?? ''}';
    return (
      key: key,
      server: url.isEmpty ? null : url,
      account: slug.isEmpty ? 'Kick' : slug,
      refresh: signIn.refresh,
      chat: slug.isEmpty ? null : slug,
    );
  }

  /// A fresh access token from a kept sign-in. Twitch's public app refreshes straight with Twitch; YouTube and Kick go
  /// through the sign-in helper (it holds their secrets). [rotated] gets a new refresh token when the place sends one.
  Future<String> access(String place, String refresh, {void Function(String refresh)? rotated}) async {
    final r = place == 'twitch'
        ? await send(
            'POST',
            Uri.parse('https://id.twitch.tv/oauth2/token'),
            form: {'client_id': twitchClientId, 'grant_type': 'refresh_token', 'refresh_token': refresh},
            who: 'Twitch',
          )
        : await send(
            'POST',
            Uri.parse(signInHelper),
            form: {'service': place, 'grant_type': 'refresh_token', 'refresh_token': refresh},
            who: t("SprigCast's sign-in helper"),
          );
    final token = r['access_token'];
    final name = place == 'twitch'
        ? 'Twitch'
        : place == 'kick'
        ? 'Kick'
        : 'YouTube';
    if (token is! String || token.isEmpty) {
      final status = r['_status'] as int? ?? 0, said = _said(r);
      PhoneLog.add('sign-in: $place gave no new token ($status: ${r['error'] ?? ''} $said)');
      final ours = const {'invalid_client', 'invalid_request', 'slow_down', 'not_set_up'}.contains(r['error']);
      if (r['error'] == 'invalid_grant' || (status == 400 || status == 401) && !ours) {
        throw SignInRanOut(t('The {0} sign-in ran out. Sign in to {1} again under Places.', [name, name]));
      }
      throw SignInProblem(t("{0} didn't answer. Check the connection and try again.", [name]));
    }
    final next = r['refresh_token'];
    if (next is String && next.isNotEmpty && next != refresh) rotated?.call(next);
    return token;
  }

  /// Move to This Phone, YouTube: while the PC is still live, finds the live broadcast on [key] and turns its auto-stop
  /// off, so the PC's end doesn't close it and the phone carries on in the same one, with the same viewers and link
  /// (Dew, trial 2679: the phone made a new broadcast and viewers were left on Be Right Back). Answers the broadcast's
  /// id and the key it takes, or null when none is live. Logs what it found, never a key. Throws [SignInProblem].
  ///
  /// [stream]: the liveStreams id the PC sends to (handoff.start "youtube"). A PC whose YouTube place is the vertical
  /// one has its own key ("SprigCast Vertical"), another than this phone's [key]: this one move goes to the PC's.
  /// (Dew, trial 2689: the phone looked on its own key, found nothing and made a new broadcast.)
  Future<YoutubeJoin?> youtubeHoldOpen({
    required String refresh,
    required String key,
    String? known,
    String? stream,
  }) async {
    final token = await access('youtube', refresh);
    const api = 'https://www.googleapis.com/youtube/v3';
    Future<Map<String, dynamic>> yt(String method, String path, [Object? body]) async {
      final a = await send(method, Uri.parse('$api/$path'), token: token, json: body, who: 'YouTube');
      if ((a['_status'] as int? ?? 0) >= 300) throw SignInProblem(t('YouTube said: {0}.', [_said(a)]));
      return a;
    }

    List<Map> items(Map<String, dynamic> a) => (a['items'] as List? ?? const []).whereType<Map>().toList();
    final streams = items(await yt('GET', 'liveStreams?part=id,cdn&mine=true&maxResults=50'));
    String keyOf(Map s) => '${((s['cdn'] as Map?)?['ingestionInfo'] as Map?)?['streamName'] ?? ''}';
    final own = streams.where((s) => keyOf(s) == key).firstOrNull;
    final pcs = stream == null ? null : streams.where((s) => '${s['id']}' == stream && keyOf(s).isNotEmpty).firstOrNull;
    if (stream != null && pcs == null) {
      PhoneLog.add(
        'hand-off: youtube the PC\'s key isn\'t on the signed-in channel (another channel?), trying this phone\'s',
      );
    } else if (pcs != null && '${pcs['id']}' != '${own?['id']}') {
      PhoneLog.add('hand-off: youtube the PC uses another key than this phone, this move goes to the PC\'s');
    }
    final on = pcs ?? own;
    final id = on == null ? null : '${on['id']}';
    if (on == null) {
      PhoneLog.add('hand-off: youtube key not on the signed-in channel, a new broadcast will be made');
      return null;
    }
    final bs = items(
      await yt(
        'GET',
        // the PC names its live broadcast in handoff.start ("youtube": {"broadcastId"}, PR 3241); else look for it
        known != null
            ? 'liveBroadcasts?part=id,status,contentDetails&id=$known'
            : 'liveBroadcasts?part=id,status,contentDetails&broadcastStatus=active&broadcastType=all&maxResults=50',
      ),
    );
    final b = bs.where((b) => '${(b['contentDetails'] as Map?)?['boundStreamId'] ?? ''}' == id).firstOrNull;
    if (b == null) {
      PhoneLog.add('hand-off: youtube no live broadcast on the key while the PC is live, a new one will be made');
      return null;
    }
    final status = (b['status'] as Map?) ?? const {}, cd = (b['contentDetails'] as Map?) ?? const {};
    final auto = cd['enableAutoStop'] == true;
    PhoneLog.add(
      'hand-off: youtube broadcast found while the PC is live (${status['lifeCycleStatus']}, '
      '${status['privacyStatus']}, auto-stop ${auto ? 'on' : 'off'})',
    );
    if (auto) {
      try {
        await yt('PUT', 'liveBroadcasts?part=contentDetails', {
          'id': b['id'],
          'contentDetails': {
            'monitorStream': Map<String, dynamic>.from(
              cd['monitorStream'] as Map? ?? const {'enableMonitorStream': false},
            ),
            'enableAutoStart': cd['enableAutoStart'] ?? true,
            'enableAutoStop': false,
            if (cd['enableDvr'] != null) 'enableDvr': cd['enableDvr'],
            if (cd['latencyPreference'] != null) 'latencyPreference': cd['latencyPreference'],
            if (cd['enableEmbed'] != null) 'enableEmbed': cd['enableEmbed'],
            if (cd['recordFromStart'] != null) 'recordFromStart': cd['recordFromStart'],
          },
        });
        PhoneLog.add('hand-off: youtube auto-stop off for the move');
      } on SignInProblem catch (e) {
        PhoneLog.add('hand-off: youtube auto-stop not turned off: $e');
      }
    }
    return (id: '${b['id']}', key: keyOf(on));
  }

  /// After a move: the joined broadcast ends by itself again when this phone stops sending.
  Future<void> youtubeAutoStopOn({required String refresh, required String id}) async {
    final token = await access('youtube', refresh);
    const api = 'https://www.googleapis.com/youtube/v3';
    final got = await send(
      'GET',
      Uri.parse('$api/liveBroadcasts?part=id,contentDetails&id=$id'),
      token: token,
      who: 'YouTube',
    );
    final b = (got['items'] as List? ?? const []).whereType<Map>().firstOrNull;
    final cd = (b?['contentDetails'] as Map?) ?? const {};
    if (b == null || cd['enableAutoStop'] == true) return;
    final a = await send(
      'PUT',
      Uri.parse('$api/liveBroadcasts?part=contentDetails'),
      token: token,
      who: 'YouTube',
      json: {
        'id': id,
        'contentDetails': {
          'monitorStream': Map<String, dynamic>.from(
            cd['monitorStream'] as Map? ?? const {'enableMonitorStream': false},
          ),
          'enableAutoStart': cd['enableAutoStart'] ?? true,
          'enableAutoStop': true,
          if (cd['enableDvr'] != null) 'enableDvr': cd['enableDvr'],
          if (cd['latencyPreference'] != null) 'latencyPreference': cd['latencyPreference'],
          if (cd['enableEmbed'] != null) 'enableEmbed': cd['enableEmbed'],
          if (cd['recordFromStart'] != null) 'recordFromStart': cd['recordFromStart'],
        },
      },
    );
    PhoneLog.add('go live: youtube auto-stop back on (${a['_status']})');
  }

  /// Go Live, YouTube: makes sure a YouTube stream waits on [key], so YouTube goes live without Studio open. A live,
  /// upcoming or Stream-now broadcast already on the key: 'waiting'. Else, like the PC's Stream Details save
  /// (output/stream_details._youtube_save): a new broadcast (title: [title], else your last stream's, else "Live";
  /// [privacy]; auto start and stop) bound to the key's stream: 'made'. With [make] false (Stream Details Save) a
  /// waiting stream takes the details and nothing is made: 'none'. Throws [SignInProblem].
  Future<String> youtubeReady({
    required String refresh,
    required String key,
    String title = '',
    String? privacy,
    String? description,
    List<String> tags = const [],
    String category = '',
    bool? madeForKids,
    String? latency,
    bool? dvr,
    bool make = true,
    String? join,
  }) async {
    final token = await access('youtube', refresh);
    const api = 'https://www.googleapis.com/youtube/v3';
    Future<Map<String, dynamic>> yt(String method, String path, [Object? body]) async {
      final a = await send(method, Uri.parse('$api/$path'), token: token, json: body, who: 'YouTube');
      final status = a['_status'] as int? ?? 0;
      if (status >= 300) throw SignInProblem(t('YouTube said: {0}.', [_said(a)]));
      return a;
    }

    List<Map> items(Map<String, dynamic> a) => (a['items'] as List? ?? const []).whereType<Map>().toList();
    final streams = items(await yt('GET', 'liveStreams?part=id,cdn&mine=true&maxResults=50'));
    final stream = streams
        .where((s) => '${((s['cdn'] as Map?)?['ingestionInfo'] as Map?)?['streamName'] ?? ''}' == key)
        .firstOrNull;
    if (stream == null) {
      throw SignInProblem(
        t("This YouTube key isn't on the signed-in channel. Tap YouTube under Places and Sign In again."),
      );
    }
    final id = '${stream['id']}';
    // Stream Details set on the phone (user 2026-12-11): a waiting stream takes them too; never stops Go Live
    final details = title.trim().isNotEmpty || description != null;
    Future<void> video(String videoId) async {
      if (tags.isEmpty && category.isEmpty && !details) return;
      try {
        final v = items(await yt('GET', 'videos?part=snippet&id=$videoId')).firstOrNull;
        final old = (v?['snippet'] as Map?) ?? const {};
        await yt('PUT', 'videos?part=snippet', {
          'id': videoId,
          'snippet': {
            for (final k in const ['defaultLanguage', 'defaultAudioLanguage'])
              if (old[k] != null) k: old[k],
            'title': title.trim().isNotEmpty ? title.trim() : '${old['title'] ?? 'Live'}',
            'description': description ?? '${old['description'] ?? ''}',
            'categoryId': category.isNotEmpty ? category : '${old['categoryId'] ?? '20'}',
            'tags': tags.isNotEmpty ? tags : (old['tags'] as List? ?? const []),
          },
        });
      } catch (e) {
        PhoneLog.add('go live: youtube category or tags not saved on video $videoId: $e');
      }
    }

    final picked = const ['public', 'unlisted', 'private'].contains(privacy) ? privacy : null;
    final lat = youtubeLatencies.contains(latency) ? latency : null;
    // A waiting stream takes what was picked in Stream Details (Who Can Watch, Made for Kids, delay, rewind) and keeps
    // the rest. YouTube keeps the delay and rewind once a stream is live, and some streams (Stream now) refuse
    // changes: logged, never stops Go Live.
    Future<void> settings(Map b) async {
      final status = (b['status'] as Map?) ?? const {};
      final kidsWas = status['selfDeclaredMadeForKids'] ?? status['madeForKids'];
      final seenNow = picked ?? '${status['privacyStatus'] ?? 'public'}';
      if ((picked != null && status['privacyStatus'] != picked) || (madeForKids != null && kidsWas != madeForKids)) {
        try {
          await yt('PUT', 'liveBroadcasts?part=status', {
            'id': b['id'],
            'status': {'privacyStatus': seenNow, 'selfDeclaredMadeForKids': madeForKids ?? kidsWas ?? false},
          });
        } on SignInProblem catch (e) {
          PhoneLog.add('go live: youtube who can watch / made for kids not saved: $e');
        }
      }
      final cd = (b['contentDetails'] as Map?) ?? const {};
      final latNow = lat ?? cd['latencyPreference'] ?? 'normal';
      final dvrNow = dvr ?? cd['enableDvr'] ?? true;
      if (status['lifeCycleStatus'] == 'live' || (latNow == cd['latencyPreference'] && dvrNow == cd['enableDvr'])) {
        return;
      }
      try {
        final monitor = Map<String, dynamic>.from(cd['monitorStream'] as Map? ?? const {'enableMonitorStream': false});
        await yt('PUT', 'liveBroadcasts?part=contentDetails', {
          'id': b['id'],
          'contentDetails': {
            'monitorStream': monitor,
            'enableAutoStart': cd['enableAutoStart'] ?? true,
            'enableAutoStop': cd['enableAutoStop'] ?? true,
            'enableDvr': dvrNow,
            'latencyPreference': latNow,
            if (cd['enableEmbed'] != null) 'enableEmbed': cd['enableEmbed'],
            if (cd['recordFromStart'] != null) 'recordFromStart': cd['recordFromStart'],
          },
        });
      } on SignInProblem catch (e) {
        PhoneLog.add('go live: youtube delay / rewind not saved: $e');
      }
    }

    // a move: the broadcast the PC was live in, kept open by youtubeHoldOpen, is the one to carry on in
    if (join != null) {
      final b = items(await yt('GET', 'liveBroadcasts?part=id,status,contentDetails&id=$join')).firstOrNull;
      final st = (b?['status'] as Map?) ?? const {};
      final bound = '${(b?['contentDetails'] as Map?)?['boundStreamId'] ?? ''}' == id;
      final state = '${st['lifeCycleStatus'] ?? 'gone'}';
      if (b != null && bound && const {'live', 'liveStarting', 'ready', 'testing', 'testStarting'}.contains(state)) {
        PhoneLog.add('go live: youtube carries on in the PC\'s broadcast ($state, ${st['privacyStatus']})');
        return 'joined';
      }
      PhoneLog.add(
        'go live: youtube the PC\'s broadcast is $state${bound ? '' : ', not on this key'}, making a new one',
      );
    }
    for (final q in [
      'broadcastStatus=active&broadcastType=all',
      'broadcastStatus=upcoming&broadcastType=all',
      'broadcastType=persistent&mine=true',
    ]) {
      final bs = items(await yt('GET', 'liveBroadcasts?part=id,snippet,status,contentDetails&$q&maxResults=50'));
      final waiting = bs.where((b) => '${(b['contentDetails'] as Map?)?['boundStreamId'] ?? ''}' == id).firstOrNull;
      if (waiting == null) continue;
      if (details) {
        final old = (waiting['snippet'] as Map?) ?? const {};
        final snippet = {
          'title': title.trim().isNotEmpty ? title.trim() : '${old['title'] ?? 'Live'}',
          'description': description ?? '${old['description'] ?? ''}',
          if (old['scheduledStartTime'] != null) 'scheduledStartTime': old['scheduledStartTime'],
        };
        try {
          await yt('PUT', 'liveBroadcasts?part=snippet', {'id': waiting['id'], 'snippet': snippet});
        } on SignInProblem {
          // a stream that started, or whose start passed, takes no start time at all: send none
          try {
            await yt('PUT', 'liveBroadcasts?part=snippet', {
              'id': waiting['id'],
              'snippet': {...snippet}..remove('scheduledStartTime'),
            });
          } on SignInProblem catch (e) {
            PhoneLog.add('go live: youtube title not saved on the waiting stream: $e');
          }
        }
      }
      await settings(waiting);
      await video('${waiting['id']}');
      return 'waiting';
    }
    if (!make) return 'none'; // Stream Details Save: change a waiting stream only, never make one
    var name = title.trim();
    if (name.isEmpty) {
      try {
        final done = items(
          await yt('GET', 'liveBroadcasts?part=id,snippet&broadcastStatus=completed&broadcastType=all&maxResults=10'),
        )..sort((a, b) => _ended(b).compareTo(_ended(a)));
        name = '${(done.firstOrNull?['snippet'] as Map?)?['title'] ?? ''}'.trim();
      } on SignInProblem {
        name = '';
      }
    }
    if (name.isEmpty) name = 'Live';
    if (name.length > 100) name = name.substring(0, 100);
    final soon = DateTime.now().toUtc().add(const Duration(minutes: 1)).toIso8601String();
    final made = await yt('POST', 'liveBroadcasts?part=snippet,status,contentDetails', {
      'snippet': {'title': name, 'scheduledStartTime': soon, 'description': ?description},
      'status': {'privacyStatus': picked ?? 'public', 'selfDeclaredMadeForKids': madeForKids ?? false},
      'contentDetails': {
        'enableAutoStart': true,
        'enableAutoStop': true,
        'enableDvr': dvr ?? true,
        'latencyPreference': lat ?? 'normal',
      },
    });
    final newId = '${made['id'] ?? ''}';
    if (newId.isEmpty) throw SignInProblem(t("YouTube didn't make the stream."));
    await yt('POST', 'liveBroadcasts/bind?id=$newId&part=id&streamId=$id');
    await video(newId);
    PhoneLog.add('go live: youtube made a new broadcast (${picked ?? 'public'})');
    return 'made';
  }

  /// Stream Details, YouTube: what the stream waiting on [key] has now (title, description, who can watch, made for
  /// kids, delay, rewind, tags, category), so the page opens filled in (user 2026-12-11 "pull the last info"). No
  /// stream waiting: your last stream's title, description, tags and category. Empty map when YouTube has nothing.
  Future<Map<String, dynamic>> youtubeDetails({required String refresh, required String key}) async {
    final token = await access('youtube', refresh);
    const api = 'https://www.googleapis.com/youtube/v3';
    Future<List<Map>> items(String path) async {
      final a = await send('GET', Uri.parse('$api/$path'), token: token, who: 'YouTube');
      if ((a['_status'] as int? ?? 0) >= 300) throw SignInProblem(t('YouTube said: {0}.', [_said(a)]));
      return (a['items'] as List? ?? const []).whereType<Map>().toList();
    }

    final stream = (await items('liveStreams?part=id,cdn&mine=true&maxResults=50'))
        .where((s) => '${((s['cdn'] as Map?)?['ingestionInfo'] as Map?)?['streamName'] ?? ''}' == key)
        .firstOrNull;
    Map? found;
    var waiting = false;
    if (stream != null) {
      for (final q in [
        'broadcastStatus=active&broadcastType=all',
        'broadcastStatus=upcoming&broadcastType=all',
        'broadcastType=persistent&mine=true',
      ]) {
        found = (await items('liveBroadcasts?part=id,snippet,status,contentDetails&$q&maxResults=50'))
            .where((b) => '${(b['contentDetails'] as Map?)?['boundStreamId'] ?? ''}' == '${stream['id']}')
            .firstOrNull;
        if (found != null) {
          waiting = true;
          break;
        }
      }
    }
    if (found == null) {
      final done =
          await items('liveBroadcasts?part=id,snippet&broadcastStatus=completed&broadcastType=all&maxResults=10')
            ..sort((a, b) => _ended(b).compareTo(_ended(a)));
      found = done.firstOrNull;
    }
    if (found == null) return {};
    final snippet = (found['snippet'] as Map?) ?? const {};
    final status = (found['status'] as Map?) ?? const {};
    final cd = (found['contentDetails'] as Map?) ?? const {};
    Map video = const {};
    try {
      video = ((await items('videos?part=snippet&id=${found['id']}')).firstOrNull?['snippet'] as Map?) ?? const {};
    } on SignInProblem {
      // tags and category are extras: the page still opens with the rest
    }
    final kids = status['selfDeclaredMadeForKids'] ?? status['madeForKids'];
    return {
      'waiting': waiting,
      'title': '${snippet['title'] ?? ''}',
      'description': '${snippet['description'] ?? ''}',
      if (waiting && status['privacyStatus'] != null) 'privacy': '${status['privacyStatus']}',
      if (waiting && kids is bool) 'madeForKids': kids,
      if (waiting && youtubeLatencies.contains(cd['latencyPreference'])) 'latency': cd['latencyPreference'],
      if (waiting && cd['enableDvr'] is bool) 'dvr': cd['enableDvr'],
      if (video['categoryId'] != null) 'videoCategoryId': '${video['categoryId']}',
      'tags': [for (final t in (video['tags'] as List? ?? const [])) '$t'],
    };
  }

  static String _ended(Map b) {
    final s = b['snippet'] as Map? ?? const {};
    return '${s['actualEndTime'] ?? s['scheduledStartTime'] ?? ''}';
  }
}

/// YouTube's stream delay picks (liveBroadcast contentDetails.latencyPreference).
const youtubeLatencies = ['normal', 'low', 'ultraLow'];

/// Which of the channel's YouTube stream keys to send to (the PC's pick_youtube_key): the saved key while a stream
/// waits on it; else the first key a stream waits on ([waiting]: bound stream ids, live and soonest first); else the
/// saved key while the channel still has it; else the first. '' when the channel has none.
/// Why [pickYoutubeKey] took the key it did, for the phone log (never the key itself).
String youtubeKeyWhy = '';

String pickYoutubeKey(List<Map> streams, {String? saved, List<String> waiting = const []}) {
  String key(Map s) => '${((s['cdn'] as Map?)?['ingestionInfo'] as Map?)?['streamName'] ?? ''}';
  final keys = streams.where((s) => key(s).isNotEmpty).toList();
  final mine = keys.where((s) => saved != null && saved.isNotEmpty && key(s) == saved).firstOrNull;
  if (mine != null && waiting.contains('${mine['id']}')) {
    youtubeKeyWhy = 'saved key, a broadcast waits on it';
    return saved!;
  }
  for (final id in waiting) {
    final bound = keys.where((s) => '${s['id']}' == id).firstOrNull;
    if (bound != null) {
      youtubeKeyWhy = 'bound to a waiting broadcast';
      return key(bound);
    }
  }
  if (mine != null) {
    youtubeKeyWhy = 'saved key';
    return saved!;
  }
  youtubeKeyWhy = keys.isEmpty ? 'channel has no key' : 'first key (${keys.length} on the channel)';
  return keys.isEmpty ? '' : key(keys.first);
}
