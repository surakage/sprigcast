// A viewer's side of the app (user 2026-12-25: "allow viewers to download the app as well"): sign in with the account
// they chat with, then their partner, their critters and the critter on stream, one streamer at a time.
//
// The sign-in only says who they are. SprigCast's helper turns it into a pass for a day, and the streamer's channel at
// the helper hands their critters over and passes what they tap to the streamer's SprigCast, which decides everything.
// The sign-in stays on this phone. One connection, open only while On Stream is on screen or a tap waits for its
// answer: nothing is asked on a timer. No names go in the log.
import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../golive/sign_in.dart';
import '../i18n.dart';
import '../log.dart';
import 'demo.dart';
import 'guide.dart' show Move, moveFrom;
import 'items.dart';

const passHelper = 'https://signin.slothbloom.com/v1/viewer';
const channelHelper = 'extension.slothbloom.com';

/// Where viewers can sign in. YouTube waits until Google has approved reading who a viewer is (youtube.readonly): before
/// that they'd get a warning page, and only the first 100 could go on. Everything else here knows YouTube already.
/// (With it, its Terms and Google's Privacy Policy go beside the button.)
const viewerPlaces = [('twitch', 'Twitch'), ('kick', 'Kick')];

int _int(Object? v) => v is num ? v.toInt() : 0;
String _text(Object? v, [int most = 60]) {
  final s = v is String ? v.trim() : '';
  return s.length > most ? s.substring(0, most) : s;
}

/// The critters in a journal's hex mask: bit n is number n.
Set<int> _numbers(Object? mask) {
  final bits = BigInt.tryParse(_text(mask, 64), radix: 16) ?? BigInt.zero;
  return {
    for (var n = 1; n < bits.bitLength; n++)
      if ((bits >> n).isOdd) n,
  };
}

typedef _Number = num; // (a partner has a num of its own)

/// Their partner on this stream (SprigCast's partners.view).
class MyPartner {
  MyPartner.from(Map m)
    : num = _int(m['num']),
      glimmer = m['glimmer'] == true,
      level = _int(m['level']),
      xp = _pair(m['xp']).$1,
      need = _pair(m['xp']).$2,
      growsAt = m['at'] is int ? m['at'] as int : null,
      types = [
        for (final w in _text(m['type']).split(' / '))
          if (w.isNotEmpty) w,
      ],
      stats = [for (final n in m['stats'] is List ? m['stats'] as List : const []) _int(n)],
      moves = _moves(m['moves']),
      learned = _moves(m['learned']),
      bond = _int(m['bond']),
      effect = _text(m['effect'], 30),
      _hurt = switch (m['hurt']) {
        [final _Number missing, final _Number at] => (missing / 1000, at.toInt()),
        _ => null,
      },
      _used = {
        for (final u in m['used'] is List ? m['used'] as List : const [])
          if (u case [final String name, final _Number missing, final _Number at, final _Number most])
            name: (missing / 1000, at.toInt(), most.toInt()),
      };
  final int num, level, xp, need, bond;

  /// The one status effect it has, by SprigCast's name for it; empty: none.
  final String effect;

  /// The share missing when that was true: the rest is time (it heals by itself, so nobody has to send it again).
  final (double, int)? _hurt;
  final Map<String, (double, int, int)> _used;

  static double _missing(double was, int at) =>
      max(0, was - max(0, DateTime.now().millisecondsSinceEpoch / 1000 - at) / healSeconds);

  /// 0 to 1, now.
  double get health => switch (_hurt) {
    (final was, final at) => (1 - _missing(was, at)).clamp(0.0, 1.0),
    null => 1,
  };
  bool get hurt => health < 1;
  bool get spentNow => health < spent;

  /// Minutes until it's whole again by itself.
  int get healsIn => ((1 - health) * healSeconds / 60).ceil();

  /// (left, full) for a move that isn't at its full count.
  (int, int)? left(String move) {
    final u = _used[move];
    if (u == null) return null;
    final now = ((1 - _missing(u.$1, u.$2)) * u.$3 + 1e-6).floor();
    return now >= u.$3 ? null : (now, u.$3);
  }

  bool get tired => _used.keys.any((m) => left(m) != null);

  /// Whether an item would do anything for it now: none is ever used up for nothing.
  bool helps(Item i) => switch (i.kind) {
    'healing' => hurt,
    'energy' => tired,
    'cure' => effect.isNotEmpty && (i.cures.isEmpty || i.cures.contains(effect)),
    _ => false,
  };

  final bool glimmer;
  final int? growsAt;
  final List<String> types;
  final List<int> stats;
  final List<Move> moves, learned;

  /// Unlocked, but not one of its four.
  List<Move> get spare => [
    for (final m in learned)
      if (!moves.any((x) => x.name == m.name)) m,
  ];

  static (int, int) _pair(Object? v) => v is List && v.length == 2 ? (_int(v[0]), _int(v[1])) : (0, 0);
  static List<Move> _moves(Object? v) => [for (final m in v is List ? v : const []) ?moveFrom(m)];
}

/// The critter on stream now.
class Wild {
  Wild.from(Map m)
    : art = _text(m['art']).toLowerCase(),
      name = _text(m['name']),
      glimmer = m['glimmer'] == true,
      level = _int(m['level']),
      types = [for (final w in m['types'] is List ? m['types'] as List : const []) _text(w)],
      until = DateTime.fromMillisecondsSinceEpoch(_int(m['until']) * 1000),
      health = MyPartner._pair(m['health']);
  final String art, name;
  final bool glimmer;
  final int level;
  final List<String> types;
  final DateTime until;

  /// (left, full); (0, 0) where partners don't help.
  final (int, int) health;

  double get share => health.$2 > 0 ? (health.$1 / health.$2).clamp(0.0, 1.0) : 1;
  bool get here => DateTime.now().isBefore(until);

  @override
  bool operator ==(Object other) =>
      other is Wild && other.name == name && other.glimmer == glimmer && other.level == level;
  @override
  int get hashCode => Object.hash(name, glimmer, level);
}

/// What a viewer sees of one streamer.
class ViewerState {
  ViewerState.from(Map m) : _all = {...m}, live = m['live'] == true {
    final snap = m['snapshot'] is Map ? m['snapshot'] as Map : const {};
    final j = m['journal'] is Map ? m['journal'] as Map : const {};
    numbers = _numbers(j['v']);
    glimmers = _numbers(j['g']);
    title = _text(j['title']);
    // two hex digits for each caught critter, lowest number first ("00": not known)
    final lv = _text(j['lv'], 400);
    levels = {
      for (final (i, n) in (numbers.toList()..sort()).indexed)
        if (lv.length >= 2 * i + 2)
          if (int.tryParse(lv.substring(2 * i, 2 * i + 2), radix: 16) case final at? when at > 0) n: at,
    };
    partner = m['partner'] is Map ? MyPartner.from(m['partner'] as Map) : null;
    wild = live && snap['catch'] is Map ? Wild.from(snap['catch'] as Map) : null;
    starters = [for (final n in snap['starters'] is List ? snap['starters'] as List : const []) _int(n)];
    plays = (snap['on'] is List ? snap['on'] as List : const []).contains('critter_catch');
    points = m['points'] is Map ? _int((m['points'] as Map)['points']) : 0;
    final rows = m['acorn'] is Map ? (m['acorn'] as Map)['p'] : null;
    // the first Baskets are handed out at the first throw: until then there's nothing to count
    counted = (rows is List ? rows : const []).whereType<List>().any((r) => r.isNotEmpty && r[0] == 'bag-given');
    final shop = snap['catch'] is Map ? (snap['catch'] as Map)['shop'] ?? snap['shop'] : snap['shop'];
    prices = {
      if (live && shop is Map && shop['open'] == true && shop['prices'] is Map)
        for (final e in (shop['prices'] as Map).entries)
          if (e.value is num && (e.value as num) > 0) '${e.key}': (e.value as num).toInt(),
    };
    items = {
      for (final r in (rows is List ? rows : const []).whereType<List>())
        if (r.length >= 2 && '${r[0]}'.startsWith('item-')) '${r[0]}'.substring(5): _int(r[1]),
    };
    baskets = {
      for (final r in (rows is List ? rows : const []).whereType<List>())
        // (bag-given and bag-day are SprigCast's own marks)
        if (r.length >= 2 && '${r[0]}'.startsWith('bag-') && r[0] != 'bag-given' && r[0] != 'bag-day')
          '${r[0]}'.substring(4): _int(r[1]),
    };
  }
  final Map _all;
  final bool live;
  late final Set<int> numbers, glimmers;
  late final String title;

  /// The level each was caught at, where it's known.
  late final Map<int, int> levels;
  late final MyPartner? partner;
  late final Wild? wild;
  late final List<int> starters;

  /// Critter Catch is on this stream.
  late final bool plays;
  late final int points;

  /// How many of each kind of Basket: whatever kinds SprigCast has.
  late final Map<String, int> baskets;

  /// The same for everything else they carry.
  late final Map<String, int> items;

  /// What is on sale now, and its points. Empty: the shop is closed.
  late final Map<String, int> prices;
  bool get shopOpen => prices.isNotEmpty;

  int have(Item i) => (i.basket ? baskets : items)[i.id] ?? 0;

  /// Whether SprigCast has filled their bag yet.
  late final bool counted;

  /// The kind the next throw takes; null: the bag is empty.
  String? get basket => baskets.entries.where((b) => b.value > 0).firstOrNull?.key ?? (counted ? null : 'jar');

  ViewerState with_(Map change) => ViewerState.from({..._all, ...change});
}

/// A streamer they watch. The rest is how it was last time, for the picker.
class Streamer {
  const Streamer(this.channel, this.name, {this.num = 0, this.glimmer = false, this.level = 0, this.caught = 0});
  Streamer.from(Map m)
    : this(
        _text(m['channel'], 40),
        _text(m['name'], 40),
        num: _int(m['num']),
        glimmer: m['glimmer'] == true,
        level: _int(m['level']),
        caught: _int(m['caught']),
      );
  final String channel, name;
  final int num, level, caught;
  final bool glimmer;

  Map<String, Object> toJson() => {
    'channel': channel,
    'name': name,
    'num': num,
    'glimmer': glimmer,
    'level': level,
    'caught': caught,
  };
}

typedef OpenRoom = WebSocketChannel Function(Uri uri, Map<String, String> headers);

/// A catch just made from this phone.
typedef Caught = ({int num, bool glimmer, int level, bool fresh});

class Viewer extends ChangeNotifier {
  Viewer({KeySignIn Function()? signIn, OpenRoom? room})
    : _realSignIn = signIn ?? KeySignIn.new,
      _realConnect =
          room ??
          ((uri, headers) =>
              IOWebSocketChannel.connect(uri, headers: headers, pingInterval: const Duration(seconds: 60))) {
    _signIn = _realSignIn;
    _connect = _realConnect;
  }
  final KeySignIn Function() _realSignIn;
  final OpenRoom _realConnect;
  late KeySignIn Function() _signIn;
  late OpenRoom _connect;
  static const _s = FlutterSecureStorage();

  /// The demo is on: a pretend streamer on this phone only (demo.dart), and nothing is kept.
  bool demo = false;

  /// Opens I Watch's demo, signed in as [demoName] and watching [demoStreamer].
  Future<void> startDemo() async {
    final stream = DemoStream();
    _drop();
    demo = true;
    _signIn = () => DemoSignIn(stream);
    _connect = (uri, headers) => DemoRoom(stream);
    place = 'demo';
    name = t('Demo Viewer');
    _refresh = '';
    _pass = 'demo';
    _passEnds = DateTime.now().add(const Duration(days: 365));
    ranOut = false;
    problem = null;
    caught = null;
    streamers = [];
    now = null;
    state = null;
    PhoneLog.add('viewer: demo on');
    notifyListeners();
    await watch(Streamer(demoStreamer.$1, demoStreamer.$2));
  }

  // Who they are -----------------------------------------------------------------------------------------------------

  String place = '', name = '';
  String? _refresh, _pass;
  DateTime _passEnds = DateTime(0);
  bool get signedIn => _refresh != null;

  /// The side the app opens on: true once I Watch was picked, until I Stream is.
  bool watching = false;

  List<Streamer> streamers = [];
  Streamer? now;
  ViewerState? state;

  /// Why nothing could be read, in words for the page; null: all fine.
  String? problem;

  /// The sign-in ran out: they sign in once more, and nothing else is lost.
  bool ranOut = false;

  Future<void> load() async {
    try {
      watching = await _s.read(key: 'viewer.side') == 'watch';
      final me = jsonDecode(await _s.read(key: 'viewer.me') ?? '{}') as Map;
      place = _text(me['place']);
      name = _text(me['name']);
      _refresh = me['refresh'] is String ? me['refresh'] as String : null;
      final kept = jsonDecode(await _s.read(key: 'viewer.streamers') ?? '[]') as List;
      streamers = [for (final m in kept.whereType<Map>()) Streamer.from(m)];
      now = streamers.firstOrNull;
    } catch (e) {
      PhoneLog.add('viewer: saved sign-in not read: ${e.runtimeType}'); // starts as signed out
    }
    notifyListeners();
  }

  Future<void> setWatching(bool on) async {
    watching = on;
    notifyListeners();
    await _s.write(key: 'viewer.side', value: on ? 'watch' : 'stream');
  }

  KeySignIn? _signing;
  void cancelSignIn() => _signing?.cancel();

  /// Signs in with [service]. Throws [SignInProblem].
  Future<void> signIn(String service) async {
    final work = _signing = _signIn();
    try {
      final got = await work.viewer(service);
      final made = await _makePass(work, service, got.access);
      final other = service != place || '${made['name']}' != name;
      place = service;
      name = _text(made['name'], 40);
      // a place that gives no refresh token: signed in until the pass ends
      _refresh = got.refresh ?? '';
      ranOut = false;
      problem = null;
      if (other) {
        streamers = [];
        now = null;
        state = null;
        await _keepStreamers();
      }
      await _keepMe();
      PhoneLog.add('viewer: signed in with $service');
      notifyListeners();
    } finally {
      _signing = null;
    }
  }

  Future<void> signOut() async {
    _drop();
    place = name = '';
    _refresh = _pass = null;
    streamers = [];
    now = null;
    state = null;
    caught = null;
    ranOut = false;
    problem = null;
    if (demo) {
      demo = false;
      _signIn = _realSignIn;
      _connect = _realConnect;
      PhoneLog.add('viewer: demo off');
      notifyListeners();
      return;
    }
    for (final k in ['viewer.me', 'viewer.streamers']) {
      await _s.delete(key: k);
    }
    PhoneLog.add('viewer: signed out');
    notifyListeners();
  }

  /// Has every streamer they watched forget them (critters, partner, items, points), then signs out. Throws
  /// [SignInProblem]; whoever already forgot them is off the list, so trying again goes on from there.
  Future<void> deleteMine() async {
    _drop();
    for (final s in [...streamers]) {
      for (var again = false; ; again = true) {
        final r = await _signIn().send(
          'DELETE',
          _at('/v1/me', {'channel': s.channel}),
          token: await _passNow(),
          who: 'SprigCast',
        );
        if (r['_status'] == 200) break;
        if (r['_status'] == 401 && !again) {
          _pass = null;
          continue;
        }
        PhoneLog.add('viewer: /v1/me answered ${r['_status']}');
        throw SignInProblem(t("{0} didn't answer. Check the connection and try again.", ['SprigCast']));
      }
      await forget(s);
    }
    PhoneLog.add('viewer: their data was deleted');
    await signOut();
  }

  Future<void> _keepMe() async {
    if (!demo) await _s.write(key: 'viewer.me', value: jsonEncode({'place': place, 'name': name, 'refresh': _refresh}));
  }

  Future<void> _keepStreamers() async {
    if (!demo) await _s.write(key: 'viewer.streamers', value: jsonEncode([for (final s in streamers) s.toJson()]));
  }

  Future<Map<String, dynamic>> _makePass(KeySignIn work, String service, String access) async {
    final r = await work.send(
      'POST',
      Uri.parse(passHelper),
      json: {'service': service, 'access_token': access},
      who: t("SprigCast's sign-in helper"),
    );
    final pass = r['pass'];
    if (pass is! String || pass.isEmpty) {
      PhoneLog.add('viewer: no pass (${r['_status']}, ${_text(r['error'])})');
      throw r['error'] == 'signed_out'
          ? SignInRanOut(t('Your sign-in ran out. Sign in again.'))
          : SignInProblem(
              t("{0} didn't answer. Check the connection and try again.", [t("SprigCast's sign-in helper")]),
            );
    }
    _pass = pass;
    _passEnds = DateTime.now().add(Duration(seconds: max(60, _int(r['expires_in']) - 300)));
    return r;
  }

  Future<String>? _passing;

  /// The day's pass, made again when it's near its end (once, however many ask).
  Future<String> _passNow() {
    if (_pass != null && DateTime.now().isBefore(_passEnds)) return Future.value(_pass);
    return _passing ??= _again().whenComplete(() => _passing = null);
  }

  Future<String> _again() async {
    final kept = _refresh;
    if (kept == null || kept.isEmpty) throw SignInRanOut(t('Your sign-in ran out. Sign in again.'));
    final work = _signIn();
    final access = await work.access(
      place,
      kept,
      rotated: (next) {
        _refresh = next;
        _keepMe();
      },
    );
    await _makePass(work, place, access);
    return _pass!;
  }

  // Streamers --------------------------------------------------------------------------------------------------------

  Uri _at(String path, [Map<String, String>? ask]) => Uri.https(channelHelper, path, ask);

  Future<Map<String, dynamic>> _get(String path, Map<String, String> ask) async {
    for (var again = false; ; again = true) {
      final r = await _signIn().send('GET', _at(path, ask), token: await _passNow(), who: 'SprigCast');
      if (r['_status'] == 200) return r;
      if (r['_status'] == 401 && !again) {
        _pass = null;
        continue;
      }
      PhoneLog.add('viewer: $path answered ${r['_status']}');
      if (r['_status'] == 404 && path == '/v1/state') throw SignInProblem(_unshared);
      throw SignInProblem(t("{0} didn't answer. Check the connection and try again.", ['SprigCast']));
    }
  }

  String get _unshared => t("{0} isn't letting viewers play from the app right now.", [now?.name ?? 'SprigCast']);

  /// The helper's own answers, in the app's words and language.
  String _why(String said) {
    if (said.contains('one moment')) return t('One moment. Try again in a couple of seconds.');
    if (said.contains('needs an update')) {
      return t("{0}'s SprigCast needs an update before YouTube and Kick viewers can play.", [now?.name ?? '']);
    }
    if (said.contains("isn't sharing")) return _unshared;
    if (said.contains('turned this off')) return t('The streamer turned this off.');
    if (said.contains('already picked')) return t('You already picked your starter.');
    if (said.contains('not caught yet')) return t("You haven't caught that one on this stream yet.");
    PhoneLog.add('viewer: a tap was refused: $said');
    return t("That didn't work. Try again in a moment.");
  }

  /// Streamers by that name who let viewers play from the app.
  Future<List<Streamer>> find(String words) async {
    final got = (await _get('/v1/find', {'name': words}))['streamers'];
    return [
      for (final m in (got is List ? got : const []).whereType<Map>())
        if (_text(m['channel'], 40).isNotEmpty) Streamer.from(m),
    ];
  }

  Future<void> watch(Streamer s) async {
    if (s.channel == now?.channel) return;
    _drop();
    streamers = [s, ...streamers.where((x) => x.channel != s.channel)];
    now = s;
    state = null;
    caught = null;
    problem = null;
    notifyListeners();
    await _keepStreamers();
    if (_open > 0) {
      _join();
    } else {
      await read();
    }
  }

  Future<void> forget(Streamer s) async {
    streamers = [
      for (final x in streamers)
        if (x.channel != s.channel) x,
    ];
    if (now?.channel == s.channel) {
      _drop();
      state = null;
      now = streamers.firstOrNull;
      if (now != null) unawaited(read());
    }
    notifyListeners();
    await _keepStreamers();
  }

  /// Everything once: when a tab opens and on a pull down.
  Future<void> read() async {
    final channel = now?.channel;
    if (!signedIn || channel == null) return;
    try {
      final got = await _get('/v1/state', {'channel': channel});
      if (channel == now?.channel) _take(ViewerState.from(got));
    } on SignInProblem catch (e) {
      if (channel == now?.channel) _failed(e);
    }
  }

  void _failed(SignInProblem e) {
    ranOut = e is SignInRanOut;
    problem = ranOut ? t('Your sign-in ran out. Sign in again.') : e.message;
    notifyListeners();
  }

  void _take(ViewerState next) {
    final before = state;
    final threw = _threw;
    if (threw != null && before != null) {
      final fresh = next.numbers.difference(before.numbers).contains(threw.num);
      if (fresh || threw.glimmer && next.glimmers.difference(before.glimmers).contains(threw.num)) {
        caught = (num: threw.num, glimmer: threw.glimmer, level: threw.level, fresh: fresh);
        _threw = null;
      }
    }
    state = next;
    problem = null;
    ranOut = false;
    final s = now;
    if (s != null) {
      final p = next.partner;
      final as = Streamer(
        s.channel,
        s.name,
        num: p?.num ?? 0,
        glimmer: p?.glimmer ?? false,
        level: p?.level ?? 0,
        caught: next.numbers.length,
      );
      if (jsonEncode(as) != jsonEncode(s)) {
        now = as;
        streamers = [for (final x in streamers) x.channel == as.channel ? as : x];
        unawaited(_keepStreamers());
      }
    }
    notifyListeners();
  }

  // The room: live news and taps -------------------------------------------------------------------------------------

  int _open = 0;
  bool _away = false;
  WebSocketChannel? _room;
  StreamSubscription<Object?>? _listen;
  Completer<void>? _in;
  Timer? _retry, _linger;
  int _tries = 0;
  final Map<String, ({Completer<String?> answer, String message})> _asked = {};
  final _dice = Random.secure();

  /// What SprigCast answered to their last tap, for the page to say once.
  final said = ValueNotifier<({String text, int n})?>(null);

  Caught? caught;
  ({int num, bool glimmer, int level})? _threw;

  /// While On Stream is on screen.
  void enter() {
    if (_open++ == 0 && !_away) _join();
  }

  void leave() {
    if (--_open == 0) _drop();
  }

  /// The app went out of sight, or came back.
  void setAway(bool away) {
    if (away == _away) return;
    _away = away;
    if (away) {
      _drop();
    } else if (_open > 0) {
      _join();
    }
  }

  void _join() {
    _retry?.cancel();
    if (_room != null || _joining || !signedIn || now == null) return;
    _joining = true;
    _in ??= Completer<void>()..future.ignore();
    unawaited(_joinNow().whenComplete(() => _joining = false));
  }

  bool _joining = false;

  Future<void> _joinNow() async {
    final channel = now!.channel, waiting = _in;
    final String pass;
    try {
      pass = await _passNow();
    } on SignInProblem catch (e) {
      if (waiting != _in) return;
      _failed(e);
      if (e is SignInRanOut) {
        _lost(e);
      } else {
        _later();
      }
      return;
    }
    // left, or another streamer, while the pass was on its way
    if (waiting != _in || channel != now?.channel) return;
    final room = _room = _connect(
      Uri(scheme: 'wss', host: channelHelper, path: '/v1/room', queryParameters: {'channel': channel}),
      {'Authorization': 'Bearer $pass'},
    );
    room.ready.catchError((_) {}); // (the stream says it too)
    _listen = room.stream.listen(
      (m) {
        if (room == _room) _heard(m);
      },
      onError: (Object _) {},
      onDone: () {
        if (room == _room) _closed(room.closeCode);
      },
    );
  }

  void _heard(Object? raw) {
    if (raw is! String || raw == 'pong') return;
    final Object? m;
    try {
      m = jsonDecode(raw);
    } catch (_) {
      return;
    }
    if (m is! Map) return;
    switch (m['type']) {
      case 'hello':
        _tries = 0;
        if (_in?.isCompleted == false) _in!.complete();
        // the connection dropped before their answer: sent again under the same id, which plays only once
        for (final a in _asked.values) {
          _room?.sink.add(a.message);
        }
      case 'state':
        _take(ViewerState.from({...m}..remove('type')));
      case 'snapshot':
        if (state case final s?) _take(s.with_({'snapshot': m['snapshot']}));
      case 'live':
        if (state case final s?) _take(s.with_({'live': m['live'] == true}));
      case 'told':
        final text = _text(m['text'], 200);
        if (text.isNotEmpty) said.value = (text: text, n: (said.value?.n ?? 0) + 1);
      case 'done':
        _asked.remove(m['id'])?.answer.complete(m['ok'] == true ? null : _why(_text(m['error'], 200)));
    }
  }

  void _closed(int? code) {
    PhoneLog.add('viewer: the channel closed ($code)');
    _room = null;
    _listen?.cancel();
    if (code == 4401) _pass = null; // the pass ended: a new one on the next try
    if (code == 4410) return _drop(); // they deleted their data, here or on another phone
    if (code == 4404 || code == 4409) {
      // turned off by the streamer, or the same viewer opened it on more phones: trying again would only fight it
      final why = code == 4404 ? _unshared : t('Your critters are open on another phone.');
      _lost(SignInProblem(why));
      _fail(why);
      problem = why;
      if (code == 4404) state = null;
      notifyListeners();
      return;
    }
    if (_in?.isCompleted ?? true) _in = Completer<void>()..future.ignore();
    if (state == null) unawaited(read()); // the page says why
    _later();
  }

  /// Waits longer each time, never the same as other phones, up to five minutes.
  void _later() {
    if (_open == 0 && _asked.isEmpty || _away) return;
    final wait = min(300, 2 << min(_tries++, 8)) * (0.7 + 0.6 * _dice.nextDouble());
    _retry?.cancel();
    _retry = Timer(Duration(milliseconds: (wait * 1000).round()), _join);
  }

  void _fail(String why) {
    final all = [..._asked.values];
    _asked.clear();
    for (final a in all) {
      a.answer.complete(why);
    }
  }

  void _lost(Object e) {
    if (_in?.isCompleted == false) _in!.completeError(e);
    _in = null;
  }

  void _drop() {
    _retry?.cancel();
    _linger?.cancel();
    _listen?.cancel();
    _room?.sink.close();
    _room = null;
    _tries = 0;
    _lost(SignInProblem(t('The connection dropped. Try again.')));
    _fail(t('The connection dropped. Try again.'));
  }

  /// A tap, sent once: null when it's on its way to SprigCast, else what to say.
  Future<String?> _send(Map<String, Object?> message) async {
    if (now == null) return t('Pick a streamer first.');
    // from another tab the room opens for this tap and stays a moment for its answer
    _linger?.cancel();
    if (_open == 0) _linger = Timer(const Duration(seconds: 25), _drop);
    _join();
    try {
      await _in!.future.timeout(const Duration(seconds: 12));
    } on SignInProblem catch (e) {
      return e.message;
    } on TimeoutException {
      return t("{0} didn't answer. Check the connection and try again.", ['SprigCast']);
    }
    final room = _room;
    if (room == null) return t('The connection dropped. Try again.');
    final id = List.generate(16, (_) => _dice.nextInt(16).toRadixString(16)).join();
    final answer = Completer<String?>(), text = jsonEncode({...message, 'id': id});
    _asked[id] = (answer: answer, message: text);
    room.sink.add(text);
    return answer.future.timeout(
      const Duration(seconds: 12),
      onTimeout: () {
        _asked.remove(id);
        return t("{0} didn't answer. Check the connection and try again.", ['SprigCast']);
      },
    );
  }

  Future<String?> _act(Map<String, Object?> act) => _send({'type': 'act', 'act': act});

  Future<String?> sendPartner() => _act({'kind': 'catch', 'partner': true});

  /// Throws one Basket from their bag at [number], the critter on stream.
  Future<String?> throwBasket(String kind, int number) async {
    final w = state?.wild;
    if (w == null) return t('No critter is out right now.');
    caught = null;
    _threw = (num: number, glimmer: w.glimmer, level: w.level);
    final why = await _act({'kind': 'catch', 'jar': kind});
    if (why != null) _threw = null;
    return why;
  }

  /// Buys [count] of an item with Chat Bot Points.
  Future<String?> buy(String id, int count) => _act({'kind': 'catch', 'buy': id, 'n': count.clamp(1, buyMost)});

  /// Gives their partner one item they carry.
  Future<String?> useItem(String id) => _act({'kind': 'catch', 'use': id});

  Future<String?> swapMoves(String out, String into) => _act({'kind': 'swap', 'out': out, 'in': into});

  Future<String?> pickStarter(int num) => _send({'type': 'pick', 'num': num, 'glimmer': false, 'starter': true});

  Future<String?> makePartner(int num, {bool glimmer = false}) =>
      _send({'type': 'pick', 'num': num, 'glimmer': glimmer, 'starter': false});

  void doneCaught() {
    caught = null;
    notifyListeners();
  }

  @override
  void dispose() {
    _drop();
    said.dispose();
    super.dispose();
  }
}

final viewer = Viewer();
