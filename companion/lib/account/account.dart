// The SprigCast account on the phone (user 2027-01-01, Petal's boards phone-07/v3/account, Myrtle's service
// integrations/account/README.md "Sign In a Phone"). Optional: the app works the same without one.
//
// The phone has no account sign-in of its own: the signed-in PC shows a one-time code, the phone claims it, and the
// PC's Allow lets it in. The session is kept in the Keystore / Keychain on this device only (never in a phone backup
// or Android's own backup), and dropped when the app was deleted and put back.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart' show WidgetsBinding;
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';

import '../golive/phone_live.dart' show goSetup, goSetupChanged, phoneLive;
import '../i18n.dart';
import '../log.dart';
import '../ui/me_tab.dart' show goForget;

const accountBase = 'https://account.slothbloom.com';

/// The code's letters (the service's: no 0, O, 1, I, L or U).
const codeLetters = 'ABCDEFGHJKMNPQRSTVWXYZ23456789';

/// A typed or scanned code, as the service wants it (8 letters), or null when it isn't one.
String? readCode(String raw) {
  var s = raw.trim();
  final hash = s.indexOf('#');
  if (s.startsWith('http') && hash >= 0) s = s.substring(hash + 1); // https://account.slothbloom.com/p#<code>
  s = s.toUpperCase().replaceAll(RegExp(r'[\s-]'), '');
  if (s.length != 8 || s.split('').any((c) => !codeLetters.contains(c))) return null;
  return s;
}

/// What this device is, for the service's device list: the kind only, never a model or a name.
String deviceKind() {
  if (Platform.isIOS) return _ipad ? 'ipad' : 'iphone';
  return 'android';
}

bool _ipad = false;

/// Set by the app once it knows the screen (an iPad is an iPhone app on a big screen).
void setIpad(bool on) => _ipad = on;

// The storage: this device only, and gone with the app --------------------------------------------------------------

const _iosOnly = IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device);

/// Where the session lives. Tests swap it.
class AccountKeep {
  AccountKeep({FlutterSecureStorage? store}) : _s = store ?? const FlutterSecureStorage();
  final FlutterSecureStorage _s;

  Future<String?> read(String key) => _s.read(key: 'account.$key', iOptions: _iosOnly);

  Future<void> write(String key, String? value) => value == null
      ? _s.delete(key: 'account.$key', iOptions: _iosOnly)
      : _s.write(key: 'account.$key', value: value, iOptions: _iosOnly);

  /// A file in the app's own folder: gone when the app is deleted, where an iPhone's Keychain stays (Hawthorn).
  Future<File> _mark() async => File('${(await getApplicationSupportDirectory()).path}/account.installed');
  Future<bool> installed() async => (await _mark()).exists();
  Future<void> markInstalled() async => (await _mark()).writeAsString('yes');
}

/// One call's answer: its status, and its JSON (or bytes).
class Answer {
  Answer(this.status, this.json, [this.bytes]);
  final int status;
  final Map<String, dynamic> json;
  final List<int>? bytes;
  String get error => '${json['error'] ?? ''}';
  bool get ok => status >= 200 && status < 300;
}

/// A call that never reached the service (no connection, no answer).
class Unreached implements Exception {
  @override
  String toString() => 'unreached';
}

typedef Send = Future<Answer> Function(
  String method,
  String path, {
  Object? json,
  List<int>? bytes,
  Map<String, String> headers,
  String? session,
  bool raw,
});

Future<Answer> httpSend(
  String method,
  String path, {
  Object? json,
  List<int>? bytes,
  Map<String, String> headers = const {},
  String? session,
  bool raw = false,
}) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 10);
  try {
    final req = await client.openUrl(method, Uri.parse('$accountBase$path')).timeout(const Duration(seconds: 15));
    req.headers.set('Accept', raw ? 'application/octet-stream' : 'application/json');
    if (session != null) req.headers.set('Authorization', 'Bearer $session');
    headers.forEach(req.headers.set);
    List<int>? body = bytes;
    if (json != null) {
      req.headers.contentType = ContentType.json;
      body = utf8.encode(jsonEncode(json));
    } else if (bytes != null) {
      req.headers.contentType = ContentType('application', 'gzip');
    }
    req.contentLength = body?.length ?? 0;
    if (body != null) req.add(body);
    final res = await req.close().timeout(const Duration(seconds: 20));
    final data = await res.fold<List<int>>([], (a, b) => a..addAll(b)).timeout(const Duration(seconds: 30));
    if (raw && res.statusCode == 200) return Answer(200, const {}, data);
    Map<String, dynamic> j = {};
    try {
      final d = jsonDecode(utf8.decode(data));
      if (d is Map<String, dynamic>) j = d;
    } catch (_) {}
    return Answer(res.statusCode, j);
  } on TimeoutException {
    throw Unreached();
  } on SocketException {
    throw Unreached();
  } on HandshakeException {
    throw Unreached();
  } finally {
    client.close(force: true);
  }
}

// The phone's own setup, for its backup --------------------------------------------------------------------------

/// What a phone backup holds: Go Live's places (names, which are on, chat channels), cards, title and stream details,
/// and the app's language. Only these keys: a new setting is never backed up by accident. Never stream keys or
/// servers (a server can hold a key), channel sign-ins, the PC pairing, the cameras, pictures or videos.
bool backedUp(String key) {
  if (key == 'app.lang') return true;
  if (!key.startsWith('golive.')) return false;
  const never = ['golive.key.', 'golive.server.', 'golive.signin.', 'golive.youtube.', 'golive.kick.last'];
  if (never.any(key.startsWith)) return false;
  if (key.endsWith('.pictures')) return false; // the streamer's own pictures stay on the phone
  const exact = {
    'golive.mode', 'golive.source', 'golive.quality', 'golive.same', 'golive.cards.same', 'golive.long', //
    'golive.keepDeadZones', 'golive.title', 'golive.own.name',
  };
  if (exact.contains(key)) return true;
  if (key.startsWith('golive.on.') || key.startsWith('golive.chat.') || key.startsWith('golive.yt.')) return true;
  const effects = {'golive.fx.voice', 'golive.fx.face', 'golive.fx.smooth', 'golive.fx.brighten'};
  if (effects.contains(key)) return true;
  // a card's look: golive.<card>.style / line / own / every
  return RegExp(r'^golive\.[a-z]+\.(style|line|own|every)$').hasMatch(key);
}

/// How much a backup holds, for "Bring Back Your Phone Setup?".
typedef SetupCount = ({int places, int cards, int titles, int effects});

SetupCount countSetup(Map<String, String> keys) {
  final places = {
    for (final k in keys.keys)
      if (k.startsWith('golive.on.') && keys[k] == 'on' || k.startsWith('golive.chat.')) k.split('.').last,
  };
  if ((keys['golive.own.name'] ?? '').isNotEmpty) places.add('own');
  final cards = {
    for (final k in keys.keys)
      if (RegExp(r'^golive\.[a-z]+\.(style|line|own|every)$').hasMatch(k) && !k.startsWith('golive.yt.'))
        k.split('.')[1],
  };
  final titles = ['golive.title', 'golive.yt.description'].where((k) => (keys[k] ?? '').isNotEmpty).length;
  final effects = keys.keys.where((k) => k.startsWith('golive.fx.')).length;
  return (places: places.length, cards: cards.length, titles: titles, effects: effects);
}

List<int> packSetup(Map<String, String> all, {required String kind}) {
  final keys = {
    for (final e in all.entries)
      if (backedUp(e.key)) e.key: e.value,
  };
  return gzip.encode(utf8.encode(jsonEncode({'v': 1, 'kind': kind, 'keys': keys})));
}

/// The backup's keys (only those a backup may hold, whatever the file says).
Map<String, String> unpackSetup(List<int> bytes) {
  final j = jsonDecode(utf8.decode(gzip.decode(bytes)));
  final keys = j is Map ? j['keys'] : null;
  if (keys is! Map) return {};
  return {
    for (final e in keys.entries)
      if (e.key is String && e.value is String && backedUp(e.key as String)) e.key as String: e.value as String,
  };
}

// The account --------------------------------------------------------------------------------------------------

/// Signed out, waiting on the PC, signed in; and why it ended when it did.
enum Ended { no, ranOut, elsewhere, deleted }

class Account extends ChangeNotifier {
  Account({AccountKeep? keep, Send? send, FlutterSecureStorage? setup, this.onElsewhere})
    : _keep = keep ?? AccountKeep(),
      _send = send ?? httpSend,
      _setup = setup ?? const FlutterSecureStorage();
  final AccountKeep _keep;
  final Send _send;
  final FlutterSecureStorage _setup;

  /// Signed out from another device: the phone's own channel sign-ins and PC pairing go too.
  final Future<void> Function()? onElsewhere;

  String? _session;
  Map<String, dynamic>? view;
  bool loaded = false;
  final _ready = Completer<void>();

  /// Done once [load] has read what this phone keeps.
  Future<void> get ready => _ready.future;
  Ended ended = Ended.no;

  /// "Your Account Was Deleted", shown once at the next open.
  bool deletedNotice = false;
  bool auto = true;
  DateTime? backupFailed;

  bool get signedIn => _session != null;
  String get name => '${view?['name'] ?? ''}';
  Map<String, dynamic>? get phoneBackup => view?['phone_backup'] as Map<String, dynamic>?;
  List<Map<String, dynamic>> get devices => [
    for (final d in (view?['devices'] as List? ?? const []))
      if (d is Map<String, dynamic>) d,
  ];
  List<Map<String, dynamic>> get pcBackups => [
    for (final d in (view?['backups'] as List? ?? const []))
      if (d is Map<String, dynamic>) d,
  ];
  List<Map<String, dynamic>> get links => [
    for (final d in (view?['links'] as List? ?? const []))
      if (d is Map<String, dynamic>) d,
  ];
  bool get twoStep => view?['two_step'] == true;
  int get deletingAt => (view?['deleting_at'] as num?)?.toInt() ?? 0;

  /// The picture's address (a linked sign-in's), or null.
  String? get pictureUrl {
    final p = view?['picture'];
    return p is Map && p['kind'] == 'link' && '${p['url'] ?? ''}'.startsWith('https://') ? '${p['url']}' : null;
  }

  /// At the app's start (after the phone is unlocked).
  Future<void> load() async {
    try {
      final mark = await _keep.installed();
      _session = await _keep.read('session');
      if (!mark) {
        // the Keychain outlives a deleted app: a fresh install starts signed out
        if (_session != null) PhoneLog.add('account: a session from before the app was put back, dropped');
        _session = null;
        await _keep.write('session', null);
        await _keep.markInstalled();
      }
      final v = await _keep.read('view');
      if (_session != null && v != null) view = jsonDecode(v) as Map<String, dynamic>;
      deletedNotice = await _keep.read('deletedNotice') == 'yes';
      auto = await _keep.read('auto') != 'off';
      final lost = await _keep.read('ended');
      ended = Ended.values.firstWhere((e) => e.name == lost, orElse: () => Ended.no);
    } catch (e) {
      PhoneLog.add('account: not read ($e)');
    }
    loaded = true;
    if (!_ready.isCompleted) _ready.complete();
    notifyListeners();
    if (signedIn) unawaited(refresh());
  }

  Future<void> _keepView() async {
    await _keep.write('view', view == null ? null : jsonEncode(view));
  }

  void _take(Map<String, dynamic> j) {
    final s = j['session'];
    if (s is String && s.isNotEmpty) {
      _session = s;
      unawaited(_keep.write('session', s));
    }
    final a = j['account'] ?? (j.containsKey('id') ? j : null);
    if (a is Map<String, dynamic>) {
      view = a;
      unawaited(_keepView());
    }
  }

  /// A call with the session; a signed-out answer signs this phone out.
  Future<Answer> _call(
    String method,
    String path, {
    Object? json,
    List<int>? bytes,
    Map<String, String> headers = const {},
    bool raw = false,
  }) async {
    final s = _session;
    if (s == null) return Answer(401, {'error': 'signed_out'});
    final a = await _send(
      method,
      path,
      json: json,
      bytes: bytes,
      headers: {'x-device-kind': deviceKind(), ...headers},
      session: s,
      raw: raw,
    );
    if (a.status == 401 && (a.error == 'signed_out' || a.error == 'signed_out_elsewhere')) await _gone(a.error);
    return a;
  }

  Future<void> _gone(String why) async {
    final deleted = deletingAt > 0 && DateTime.now().millisecondsSinceEpoch ~/ 1000 >= deletingAt;
    final elsewhere = why == 'signed_out_elsewhere' && !deleted;
    PhoneLog.add(
      'account: signed out (${deleted
          ? 'the account was deleted'
          : elsewhere
          ? 'from another device'
          : 'the sign-in ran out'})',
    );
    await _signedOut(
      deleted
          ? Ended.deleted
          : elsewhere
          ? Ended.elsewhere
          : Ended.ranOut,
    );
    if (elsewhere) {
      // a lost phone: it keeps nothing that opens a channel or the PC
      await onElsewhere?.call();
    }
  }

  Future<void> _signedOut(Ended why) async {
    _soon?.cancel();
    _soon = null;
    _session = null;
    view = null;
    ended = why;
    if (why == Ended.deleted) deletedNotice = true;
    await _keep.write('session', null);
    await _keep.write('view', null);
    await _keep.write('ended', why == Ended.no ? null : why.name);
    if (why == Ended.deleted) await _keep.write('deletedNotice', 'yes');
    notifyListeners();
  }

  Future<void> noticeSeen() async {
    deletedNotice = false;
    ended = Ended.no;
    await _keep.write('deletedNotice', null);
    await _keep.write('ended', null);
    notifyListeners();
  }

  /// The account as the service has it now (and a fresh session near its end).
  Future<bool> refresh() async {
    try {
      final a = await _call('GET', '/v1/me');
      if (a.ok) {
        _take(a.json);
        notifyListeners();
      }
      return a.ok;
    } on Unreached {
      return false;
    }
  }

  // Signing in: claim the PC's code, then wait for its Allow ----------------------------------------------------

  /// The claim, or the refusal's word: wrong_code, ran_out, used, slow_down, unreached.
  Future<({String? claim, String? error})> claim(String code) async {
    try {
      final a = await _send('POST', '/v1/phone/claim', json: {'code': code, 'device': deviceKind()});
      if (a.ok && a.json['claim'] is String) {
        PhoneLog.add('account: code claimed, waiting for the PC'); // (never the code)
        return (claim: a.json['claim'] as String, error: null);
      }
      PhoneLog.add('account: code refused (${a.status} ${a.error})');
      return (claim: null, error: a.error.isEmpty ? 'wrong_code' : a.error);
    } on Unreached {
      return (claim: null, error: 'unreached');
    }
  }

  /// Asks until the PC answers: every 2 s for the first 30 s, then every 4 s (Cypress's rule). allowed, denied,
  /// ran_out, used, or stopped when [open] says the screen closed.
  Future<String> wait(String claim, {required bool Function() open, Duration? first, Duration? later}) async {
    final start = DateTime.now();
    var slow = false;
    while (open()) {
      final age = DateTime.now().difference(start);
      // the code lives 5 minutes: past that, no answer means it ran out
      if (age > const Duration(minutes: 5, seconds: 10)) return 'ran_out';
      try {
        final a = await _send('POST', '/v1/phone/wait', json: {'claim': claim});
        if (a.status == 200 && a.json['state'] == 'allowed') {
          _take(a.json);
          ended = Ended.no;
          await _keep.write('ended', null);
          PhoneLog.add('account: signed in on this phone');
          notifyListeners();
          return 'allowed';
        }
        if (a.status == 403 || a.error == 'denied') return 'denied';
        if (a.status == 410 || a.error == 'ran_out') return 'ran_out';
        if (a.status == 409 || a.error == 'used') return 'used';
        // too many asks: not the end, only slower
        slow = a.status == 429 || a.error == 'slow_down';
        if (!slow && !(a.status == 202 || a.json['state'] == 'asking' || a.json['state'] == 'waiting')) {
          PhoneLog.add('account: waiting for the PC got ${a.status} ${a.error}');
          return 'ran_out';
        }
      } on Unreached {
        // no network: keep asking at the slower pace until the code's time is up
        slow = true;
      }
      final soon = !slow && DateTime.now().difference(start) < const Duration(seconds: 30);
      await Future<void>.delayed(soon ? (first ?? const Duration(seconds: 2)) : (later ?? const Duration(seconds: 4)));
    }
    return 'stopped';
  }

  // Signing out -----------------------------------------------------------------------------------------------

  String? get thisDevice => devices.where((d) => d['this'] == true).map((d) => '${d['id']}').firstOrNull;

  /// This phone only: its channel sign-ins and PC pairing stay.
  Future<void> signOut() async {
    final id = thisDevice;
    try {
      if (id != null) await _call('DELETE', '/v1/me/devices/$id');
    } on Unreached {
      // signed out here all the same; the service ends the session by itself
    }
    PhoneLog.add('account: signed out on this phone');
    await _signedOut(Ended.no);
  }

  Future<bool> signOutDevice(String id) async {
    try {
      final a = await _call('DELETE', '/v1/me/devices/$id');
      if (a.ok) {
        _take(a.json);
        PhoneLog.add('account: signed out another device');
        notifyListeners();
      }
      return a.ok;
    } on Unreached {
      return false;
    }
  }

  Future<bool> signOutEverywhere() async {
    try {
      final a = await _call('POST', '/v1/me/sign-out-everywhere');
      if (!a.ok) return false;
    } on Unreached {
      return false;
    }
    PhoneLog.add('account: signed out everywhere');
    await _signedOut(Ended.no);
    return true;
  }

  // Deleting ------------------------------------------------------------------------------------------------

  /// 'deleted', 'waiting' (deleted in 24 hours), or the refusal's word (wrong_code, locked, sign_in_again, unreached).
  Future<String> delete({String? code, bool typed = false}) async {
    try {
      final a = await _call('DELETE', '/v1/me', json: {'code': ?code, if (typed) 'confirm': 'DELETE'});
      if (a.status == 202) {
        view = {...?view, 'deleting_at': a.json['deleting_at']};
        unawaited(_keepView());
        PhoneLog.add('account: delete asked, runs in 24 hours');
        notifyListeners();
        return 'waiting';
      }
      if (a.ok) {
        PhoneLog.add('account: deleted');
        await _signedOut(Ended.deleted);
        return 'deleted';
      }
      return a.error.isEmpty ? 'failed' : a.error;
    } on Unreached {
      return 'unreached';
    }
  }

  Future<bool> keepAccount() async {
    try {
      final a = await _call('POST', '/v1/me/keep');
      if (a.ok) {
        _take(a.json);
        PhoneLog.add('account: kept, the delete is off');
        notifyListeners();
      }
      return a.ok;
    } on Unreached {
      return false;
    }
  }

  /// Download My Data: the service's JSON, as text.
  Future<String?> export() async {
    try {
      final a = await _call('GET', '/v1/me/export');
      return a.ok ? const JsonEncoder.withIndent(' ').convert(a.json) : null;
    } on Unreached {
      return null;
    }
  }

  // The phone backup -------------------------------------------------------------------------------------------

  Future<Map<String, String>> _mine() async {
    try {
      return await _setup.readAll();
    } catch (_) {
      return {};
    }
  }

  /// Nothing set up yet on this phone (a new phone): Bring Back is offered.
  Future<bool> bare() async {
    final c = countSetup(await _mine());
    return c.places == 0 && c.cards == 0 && c.titles == 0 && c.effects == 0;
  }

  /// 'ok', 'too_soon', 'storage_full', 'unreached', or the refusal's word.
  Future<String> backUp({bool byItself = false}) async {
    final bytes = packSetup(await _mine(), kind: deviceKind());
    if (byItself) {
      final was = await _keep.read('backupMark');
      final mark = '${bytes.length}:${Object.hashAll(bytes)}';
      if (was == mark) return 'ok'; // nothing changed since the last one
    }
    try {
      final a = await _call('PUT', '/v1/me/phone-backup', bytes: bytes, headers: {'x-backup-label': deviceKind()});
      if (a.ok) {
        view = {...?view, 'phone_backup': a.json};
        backupFailed = null;
        await _keep.write('backupMark', '${bytes.length}:${Object.hashAll(bytes)}');
        unawaited(_keepView());
        PhoneLog.add('account: phone backed up (${bytes.length} bytes${byItself ? ', by itself' : ''})');
        notifyListeners();
        return 'ok';
      }
      if (a.error != 'too_soon') backupFailed = DateTime.now();
      PhoneLog.add('account: phone backup refused (${a.status} ${a.error})');
      notifyListeners();
      return a.error.isEmpty ? 'failed' : a.error;
    } on Unreached {
      backupFailed = DateTime.now();
      PhoneLog.add('account: phone backup didn\'t reach the service');
      notifyListeners();
      return 'unreached';
    }
  }

  /// After a change to what a backup holds: one backup a little later, at most every 10 minutes (the service refuses
  /// sooner ones), never while live (it waits for the stream's end).
  Timer? _soon;
  DateTime? _last;
  bool Function() isLive = () => false;

  void changed(String key) {
    if (!signedIn || !auto || !backedUp(key) || _soon != null) return;
    final since = _last == null ? const Duration(hours: 1) : DateTime.now().difference(_last!);
    final wait = since >= const Duration(minutes: 10)
        ? const Duration(seconds: 30)
        : const Duration(minutes: 10) - since;
    _soon = Timer(wait, _byItself);
  }

  Future<void> _byItself() async {
    _soon = null;
    if (!signedIn || !auto) return;
    if (isLive()) {
      _soon = Timer(const Duration(minutes: 5), _byItself);
      return;
    }
    _last = DateTime.now();
    final r = await backUp(byItself: true);
    if (r == 'unreached' || r == 'failed' || r == 'too_soon') _soon ??= Timer(const Duration(minutes: 10), _byItself);
  }

  Future<void> setAuto(bool on) async {
    auto = on;
    await _keep.write('auto', on ? null : 'off');
    notifyListeners();
  }

  /// The backup's keys, to show what it holds before bringing it back; null when there's none or it can't be read.
  Future<Map<String, String>?> fetchBackup() async {
    try {
      final a = await _call('GET', '/v1/me/phone-backup', raw: true);
      if (a.status != 200 || a.bytes == null) return null;
      return unpackSetup(a.bytes!);
    } on Unreached {
      return null;
    } catch (e) {
      PhoneLog.add('account: phone backup not read ($e)');
      return null;
    }
  }

  /// Puts the backup's setup on this phone. Only what a backup may hold; the rest of the phone stays as it is.
  Future<void> bringBack(Map<String, String> keys) async {
    for (final e in keys.entries) {
      if (backedUp(e.key)) await _setup.write(key: e.key, value: e.value);
    }
    await goSetup.load();
    final lang = keys['app.lang'];
    if (lang != null) await pickLanguage(lang);
    PhoneLog.add('account: phone setup brought back (${keys.length} settings)');
  }
}

/// Signed out from another device: this phone's channel sign-ins and PC pairing go (a lost phone keeps nothing).
Future<void> forgetChannels() async {
  final s = goSetup;
  for (final p in [...s.signIns.keys]) {
    s.keepSignIn(p, null);
  }
  s.keepYoutubeSignIn(null);
  goForget?.call();
  PhoneLog.add('account: signed out from another device, so its channel sign-ins and PC pairing were cleared');
}

/// The phone's one account (tests put in their own).
Account account = Account(onElsewhere: forgetChannels);

/// At the app's start, once the phone is unlocked: reads the account and follows Go Live's settings for its backup.
void startAccount() {
  final view = WidgetsBinding.instance.platformDispatcher.views.firstOrNull;
  if (view != null) setIpad(view.physicalSize.shortestSide / view.devicePixelRatio >= 600);
  account.isLive = () => phoneLive.live || phoneLive.starting;
  goSetupChanged = account.changed;
  unawaited(account.load());
}
