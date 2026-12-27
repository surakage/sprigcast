// A pretend helper for the viewer's side of the app: who the viewer is, the streamers who share, and the channel's room.
// Answers have the helper's own shapes (integrations/twitch-extension/worker, integrations/signin-helper).
import 'dart:async';
import 'dart:convert';

import 'package:sprigcast_companion/golive/sign_in.dart';
import 'package:sprigcast_companion/viewer/viewer.dart';
import 'package:stream_channel/stream_channel.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

String mask(Iterable<int> numbers) =>
    numbers.fold(BigInt.zero, (BigInt all, n) => all | (BigInt.one << n)).toRadixString(16);

class FakeHelper {
  final asked = <String>[];
  final sent = <Map<String, dynamic>>[];
  final rooms = <FakeRoom>[];
  Map<String, dynamic> state = viewerState();

  /// What a tap is told; null: it went in.
  String? refuse;

  /// False: a tap gets no answer.
  bool answers = true;
  bool ranOut = false, sharing = true;
  String name = 'MossyMika';
  int passes = 0;

  Viewer viewer() => Viewer(signIn: () => _SignIn(this), room: (uri, headers) => _open(uri, headers));

  WebSocketChannel _open(Uri uri, Map<String, String> headers) {
    asked.add('room ${uri.queryParameters['channel']} ${headers['Authorization']}');
    final room = FakeRoom(this);
    rooms.add(room);
    return room;
  }

  FakeRoom get room => rooms.last;
}

class _SignIn extends KeySignIn {
  _SignIn(this.helper);
  final FakeHelper helper;

  @override
  Future<({String access, String? refresh})> viewer(String place) async => (access: 'a-$place', refresh: 'r1');

  @override
  Future<String> access(String place, String refresh, {void Function(String refresh)? rotated}) async {
    if (helper.ranOut) throw SignInRanOut('ran out');
    rotated?.call('$refresh+');
    return 'a-$place';
  }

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
    helper.asked.add('${url.path} ${url.queryParameters.values.join()}'.trim());
    if (url.path == '/v1/viewer') {
      helper.passes++;
      return {'_status': 200, 'pass': 'p${helper.passes}', 'expires_in': 86400, 'name': helper.name};
    }
    if (url.path == '/v1/find') {
      final words = url.queryParameters['name']!.toLowerCase();
      return {
        '_status': 200,
        'streamers': [
          for (final (i, n) in ['SlothBloom', 'SlothTown', 'WWWWWWWWWWWWWWWWWWWWWWWWW'].indexed)
            if (n.toLowerCase().contains(words))
              {
                'channel': '10$i',
                'name': n,
                'places': {'twitch': n},
              },
        ],
      };
    }
    if (!helper.sharing) return {'_status': 404, 'error': "this streamer isn't sharing with the app"};
    return {'_status': 200, ...helper.state};
  }
}

class FakeRoom with StreamChannelMixin<Object?> implements WebSocketChannel {
  FakeRoom(this.helper) {
    say({'type': 'hello', 'viewer': '9'});
    say({'type': 'state', ...helper.state});
  }
  final FakeHelper helper;
  final _in = StreamController<Object?>();
  int? _code;
  bool left = false;

  void say(Map<String, Object?> m) => _in.add(jsonEncode(m));

  Future<void> close(int code) {
    _code = code;
    return _in.close();
  }

  void _got(String text) {
    final m = jsonDecode(text) as Map<String, dynamic>;
    helper.sent.add(m);
    if (!helper.answers) return;
    say(
      helper.refuse == null
          ? {'type': 'done', 'id': m['id'], 'ok': true}
          : {'type': 'done', 'id': m['id'], 'error': helper.refuse},
    );
  }

  @override
  Stream<Object?> get stream => _in.stream;
  @override
  late final WebSocketSink sink = _Sink(this);
  @override
  Future<void> get ready async {}
  @override
  int? get closeCode => _code;
  @override
  String? get closeReason => null;
  @override
  String? get protocol => null;
}

class _Sink implements WebSocketSink {
  _Sink(this.room);
  final FakeRoom room;
  @override
  void add(Object? data) => room._got('$data');
  @override
  Future<void> close([int? code, String? reason]) async => room.left = true;
  @override
  void addError(Object error, [StackTrace? stackTrace]) {}
  @override
  Future<void> addStream(Stream<Object?> stream) async {}
  @override
  Future<void> get done async {}
}

/// Some of the 151, spread over the guide.
final caughtNumbers = [
  for (var n = 1; n <= 151; n++)
    if ((n * 7 + 3) % 16 < 7 || n == 2) n,
];

const viewerPartner = {
  'key': 'x',
  'num': 2,
  'name': 'Mosslow',
  'glimmer': false,
  'level': 24,
  'xp': [310, 800],
  'at': 36,
  'type': 'Moss',
  'stats': [158, 61, 73, 53],
  'moves': [
    ['Quick Step', 'Plain', 'swift', 0],
    ['Root Hold', 'Moss', 'guard', 0],
    ['Northern Lights Glide', 'Night', 'strike', 80],
    ['Headbutt', 'Plain', 'strike', 60],
  ],
  'learned': [
    ['Scratch', 'Plain', 'strike', 40],
    ['Leaf Swipe', 'Moss', 'strike', 45],
    ['Quick Step', 'Plain', 'swift', 0],
    ['Root Hold', 'Moss', 'guard', 0],
    ['Northern Lights Glide', 'Night', 'strike', 80],
    ['Headbutt', 'Plain', 'strike', 60],
  ],
  'bond': 12,
};

Map<String, dynamic> wildCritter({int left = 58, String name = 'Bellowhound', int until = 95}) => {
  'name': name,
  'art': name.toLowerCase(),
  'glimmer': false,
  'level': 21,
  'types': ['Ember'],
  'until': DateTime.now().millisecondsSinceEpoch ~/ 1000 + until,
  'health': [left, 120],
};

/// What the shop sells, in points (Critter Catch's extension_shop).
const viewerPrices = {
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

int get nowSeconds => DateTime.now().millisecondsSinceEpoch ~/ 1000;

/// A partner that was hit: 62% of its health, one move used up, one half, and Singed.
Map<String, dynamic> hurtPartner({int missing = 380, String effect = 'Singed'}) => {
  ...viewerPartner,
  'hurt': [missing, nowSeconds],
  'used': [
    ['Northern Lights Glide', 500, nowSeconds, 10],
    ['Headbutt', 1000, nowSeconds, 20],
  ],
  if (effect.isNotEmpty) 'effect': effect,
};

Map<String, dynamic> viewerState({
  bool live = true,
  bool out = true,
  bool partner = true,
  bool on = true,
  Map<String, int> bag = const {'jar': 10},
  Map<String, int> items = const {},
  Map<String, int>? prices = viewerPrices,
  Map<String, dynamic>? hurt,
  int points = 1250,
  List<int>? caught,
}) {
  final some = caught ?? caughtNumbers;
  return {
    'live': live,
    'streamer': {'name': 'SlothBloom', 'places': <String, String>{}},
    'snapshot': {
      'on': [if (on) 'critter_catch', 'chat_walkers'],
      'starters': [1, 4, 7],
      if (out)
        'catch': {...wildCritter(), if (prices != null) 'shop': _shop(prices)}
      else if (prices != null)
        'shop': _shop(prices),
    },
    'journal': {
      'v': mask(some),
      'g': mask(some.skip(3).take(2)),
      'title': 'Grove Keeper',
      'lv': [for (final n in some) (n % 4 == 0 ? 0 : 5 + n % 30).toRadixString(16).padLeft(2, '0')].join(),
    },
    if (partner) 'partner': hurt ?? viewerPartner,
    'points': {'points': points},
    'acorn': {
      'p': [
        ['bag-given', 1],
        for (final b in bag.entries) ['bag-${b.key}', b.value],
        for (final b in items.entries) ['item-${b.key}', b.value],
      ],
    },
  };
}

Map<String, dynamic> _shop(Map<String, int> prices) => {
  'open': true,
  'prices': prices,
  'packs': [
    [100, 'jar', 5],
  ],
};
