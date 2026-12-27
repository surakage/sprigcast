// I Watch's demo (Apple's review, 2026-12-26): the viewers' pages with a pretend streamer, so anyone can see them
// without a Twitch or Kick account and without a live SprigCast. Nothing leaves the phone and nothing is kept: the
// streamer, critters, points and Bag live in this file, and every tap plays out here the way SprigCast would answer it.
import 'dart:async';
import 'dart:convert';

import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../golive/sign_in.dart';

const demoName = 'Demo Viewer';
const demoStreamer = ('demo', 'SlothBloom');

int get _now => DateTime.now().millisecondsSinceEpoch ~/ 1000;

String _mask(Iterable<int> numbers) =>
    numbers.fold(BigInt.zero, (BigInt all, n) => all | (BigInt.one << n)).toRadixString(16);

/// The critters that come out on the demo stream, one after another: (number, name, type, level).
const _wilds = [(4, 'Cinderpup', 'Ember', 9), (8, 'Rillnewt', 'Brook', 12), (13, 'Mushmop', 'Moss', 15)];

/// What the demo shop sells, in points.
const _prices = {
  'jar': 50,
  'honey': 150,
  'moon': 400,
  'frost': 220,
  'ember': 220,
  'star': 300,
  'dewdrop': 40,
  'dewberry': 70,
  'honeyberry': 120,
  'sunpetal': 200,
  'zestseed': 30,
  'zestsprig': 55,
  'zestroot': 80,
  'zestbloom': 150,
  'coolmint': 80,
  'warmstone': 80,
  'drymoss': 80,
  'shears': 80,
  'clearbell': 80,
  'wakepepper': 80,
  'bravenut': 80,
  'balm': 200,
};

/// What the demo items do (the real ones come from SprigCast): healing, energy (used up moves) or a cure.
const _does = {
  'dewdrop': 'healing',
  'dewberry': 'healing',
  'honeyberry': 'healing',
  'sunpetal': 'healing',
  'balm': 'healing',
  'zestseed': 'energy',
  'zestsprig': 'energy',
  'zestroot': 'energy',
  'zestbloom': 'energy',
  'coolmint': 'cure',
  'warmstone': 'cure',
  'drymoss': 'cure',
  'shears': 'cure',
  'clearbell': 'cure',
  'wakepepper': 'cure',
  'bravenut': 'cure',
};

const _moves = [
  ['Quick Step', 'Plain', 'swift', 0],
  ['Root Hold', 'Moss', 'guard', 0],
  ['Northern Lights Glide', 'Night', 'strike', 80],
  ['Headbutt', 'Plain', 'strike', 60],
];
const _learned = [
  ['Scratch', 'Plain', 'strike', 40],
  ['Leaf Swipe', 'Moss', 'strike', 45],
  ..._moves,
];

/// The pretend stream: what a viewer has there, changed by their taps.
class DemoStream {
  DemoStream() {
    caught = {
      for (var n = 1; n <= 151; n++)
        if ((n * 7 + 3) % 16 < 7 || n == 2) n,
    };
    levels = {for (final n in caught) n: 5 + n % 30};
  }

  late final Set<int> caught;
  late final Map<int, int> levels;
  int points = 1250, _wild = 0, _wildHealth = 58;
  final bag = <String, int>{'jar': 10, 'honey': 2};
  final items = <String, int>{'dewberry': 2, 'coolmint': 1};
  Map<String, Object?> partner = {
    'key': 'demo',
    'num': 2,
    'name': 'Mosslow',
    'glimmer': false,
    'level': 24,
    'xp': [310, 800],
    'at': 36,
    'type': 'Moss',
    'stats': [158, 61, 73, 53],
    'moves': [for (final m in _moves) List.of(m)],
    'learned': _learned,
    'bond': 12,
    // a fight earlier on: some health and two moves used up, and Singed, so the Bag has something to do
    'hurt': [380, _now],
    'used': [
      ['Northern Lights Glide', 500, _now, 10],
      ['Headbutt', 1000, _now, 20],
    ],
    'effect': 'Singed',
  };

  Map<String, Object?> get _shop => {'open': true, 'prices': _prices};

  Map<String, Object?> get wild {
    final (num, name, type, level) = _wilds[_wild % _wilds.length];
    return {
      'name': name,
      'art': name.toLowerCase(),
      'num': num,
      'glimmer': false,
      'level': level,
      'types': [type],
      'until': _now + 600,
      'health': [_wildHealth, 120],
      'shop': _shop,
    };
  }

  Map<String, Object?> state() {
    final sorted = caught.toList()..sort();
    return {
      'live': true,
      'streamer': {'name': demoStreamer.$2, 'places': <String, String>{}},
      'snapshot': {
        'on': ['critter_catch', 'chat_walkers'],
        'starters': [1, 4, 7],
        'catch': wild,
      },
      'journal': {
        'v': _mask(caught),
        'g': _mask(sorted.skip(3).take(2)),
        'title': 'Grove Keeper',
        'lv': [for (final n in sorted) (levels[n] ?? 0).toRadixString(16).padLeft(2, '0')].join(),
      },
      'partner': partner,
      'points': {'points': points},
      'acorn': {
        'p': [
          ['bag-given', 1],
          for (final b in bag.entries) ['bag-${b.key}', b.value],
          for (final i in items.entries) ['item-${i.key}', i.value],
        ],
      },
    };
  }

  /// Plays one tap: null when it went in, else SprigCast's words for why not (in the helper's English, which the
  /// app puts in its own words).
  String? play(Map act) {
    switch (act) {
      case {'kind': 'catch', 'jar': final String kind}:
        if ((bag[kind] ?? 0) <= 0) return 'refused';
        bag[kind] = bag[kind]! - 1;
        final (num, _, _, level) = _wilds[_wild % _wilds.length];
        caught.add(num);
        levels[num] = level;
        _wild++;
        _wildHealth = 120;
      case {'kind': 'catch', 'partner': true}:
        _wildHealth = (_wildHealth - 30).clamp(10, 120);
      case {'kind': 'catch', 'buy': final String id, 'n': final num n}:
        final cost = (_prices[id] ?? 0) * n.toInt();
        if (cost <= 0 || cost > points) return 'refused';
        points -= cost;
        final into = _does.containsKey(id) ? items : bag;
        into[id] = (into[id] ?? 0) + n.toInt();
      case {'kind': 'catch', 'use': final String id}:
        if ((items[id] ?? 0) <= 0) return 'refused';
        items[id] = items[id]! - 1;
        partner = {...partner};
        switch (_does[id]) {
          case 'healing':
            partner.remove('hurt');
          case 'energy':
            partner.remove('used');
          default:
            partner.remove('effect');
        }
      case {'kind': 'swap', 'out': final String out, 'in': final String into}:
        final next = _learned.where((m) => m[0] == into).firstOrNull;
        if (next == null) return 'refused';
        partner = {
          ...partner,
          'moves': [
            for (final m in partner['moves'] as List)
              if ((m as List)[0] == out) List.of(next) else m,
          ],
        };
      default:
        return 'refused';
    }
    return null;
  }

  void pick(int num) {
    partner = {...partner, 'num': num, 'level': levels[num] ?? 5}
      ..remove('hurt')
      ..remove('used')
      ..remove('effect');
  }
}

/// Signing in and the helper's pages, answered by the demo.
class DemoSignIn extends KeySignIn {
  DemoSignIn(this.stream);
  final DemoStream stream;

  @override
  Future<({String access, String? refresh})> viewer(String place) async => (access: 'demo', refresh: '');

  @override
  Future<String> access(String place, String refresh, {void Function(String refresh)? rotated}) async => 'demo';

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
    switch (url.path) {
      case '/v1/viewer':
        return {'_status': 200, 'pass': 'demo', 'expires_in': 86400 * 365, 'name': demoName};
      case '/v1/find':
        final words = (url.queryParameters['name'] ?? '').toLowerCase();
        return {
          '_status': 200,
          'streamers': [
            if (demoStreamer.$2.toLowerCase().contains(words)) {'channel': demoStreamer.$1, 'name': demoStreamer.$2},
          ],
        };
      case '/v1/me':
        return {'_status': 200};
    }
    return {'_status': 200, ...stream.state()};
  }
}

/// The streamer's channel, answered by the demo.
class DemoRoom with StreamChannelMixin<Object?> implements WebSocketChannel {
  DemoRoom(this.demo) {
    _say({'type': 'hello', 'viewer': 'demo'});
    _say({'type': 'state', ...demo.state()});
  }
  final DemoStream demo;
  final _in = StreamController<Object?>();
  int? _code;

  void _say(Map<String, Object?> m) {
    if (!_in.isClosed) _in.add(jsonEncode(m));
  }

  void _got(String text) {
    final m = jsonDecode(text) as Map<String, dynamic>;
    String? why;
    switch (m) {
      case {'type': 'act', 'act': final Map act}:
        why = demo.play(act);
      case {'type': 'pick', 'num': final int num}:
        demo.pick(num);
      default:
        why = 'refused';
    }
    // a short wait, the way a real stream answers
    Timer(const Duration(milliseconds: 500), () {
      _say(why == null ? {'type': 'done', 'id': m['id'], 'ok': true} : {'type': 'done', 'id': m['id'], 'error': why});
      if (why == null) _say({'type': 'state', ...demo.state()});
    });
  }

  @override
  Stream<Object?> get stream => _in.stream;
  @override
  late final WebSocketSink sink = _DemoSink(this);
  @override
  Future<void> get ready async {}
  @override
  int? get closeCode => _code;
  @override
  String? get closeReason => null;
  @override
  String? get protocol => null;
}

class _DemoSink implements WebSocketSink {
  _DemoSink(this.room);
  final DemoRoom room;
  @override
  void add(Object? data) => room._got('$data');
  @override
  Future<void> close([int? code, String? reason]) async {
    room._code = code ?? 1000;
    await room._in.close();
  }

  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future<void> addStream(Stream<Object?> stream) async {}
  @override
  Future<void> get done async {}
}
