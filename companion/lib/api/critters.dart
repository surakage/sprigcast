// Critter Catch from the PC (user 2026-12-25): the game now, everyone's catches and the critter guide, for the page
// in Me. Nothing is asked until the page opens, except once per link whether this PC has Critter Catch added.
//
// The guide is asked once; each picture once, then kept on the phone until SprigCast's art changes. Viewers' names
// stay in memory and out of the log. (The pictures are in the cache folder: the phone may clear it, then they're asked
// again, and they stay out of an iPhone's backup.)
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

import '../viewer/items.dart';
import 'client.dart' show ApiError;

typedef Ask = Future<Map<String, dynamic>> Function(String action, [Map<String, dynamic> data]);

int _int(Object? v) => (v as num?)?.toInt() ?? 0;
List<String> _words(Object? v) => [for (final w in (v as List?) ?? const []) '$w'];
List<int> _numbers(Object? v) => [
  for (final n in (v as List?) ?? const [])
    if (n is num) n.toInt(),
];

/// One of the 151, as the guide has it.
class Critter {
  Critter.from(Map m)
    : number = _int(m['number']),
      name = '${m['name']}',
      rarity = '${m['rarity']}',
      types = _words(m['types']),
      stage = '${m['stage']}',
      entry = '${m['entry']}',
      kind = '${m['kind'] ?? ''}',
      home = '${m['home'] ?? ''}',
      snack = '${m['snack'] ?? ''}',
      strong = _words(m['strong']),
      weak = _words(m['weak']),
      growsFrom = (m['growsFrom'] as num?)?.toInt(),
      growsInto = (m['growsInto'] as num?)?.toInt(),
      growsAt = (m['growsAt'] as num?)?.toInt();
  final int number;
  final String name, rarity, stage, entry, kind, home, snack;
  final List<String> types, strong, weak;
  final int? growsFrom, growsInto, growsAt;

  String get no => '#${'$number'.padLeft(3, '0')}';
}

typedef Partner = ({
  int num,
  bool glimmer,
  int level,
  int xp,
  int need,
  int? growsAt,
  // 0 to 1; null: this PC doesn't say
  double? health,
  int fullHealth,
  String effect,
});

/// What viewers can buy with Chat Bot Points (crittercatch.shop): only for looking.
typedef Shop = ({bool open, List<(Item, int)> prices});

Partner? _partner(Object? m) => m is! Map
    ? null
    : (
        num: _int(m['number']),
        glimmer: m['glimmer'] == true,
        level: _int(m['level']),
        xp: _int(m['xp']),
        need: _int(m['xpNeeded']),
        growsAt: (m['growsAt'] as num?)?.toInt(),
        health: (m['health'] as num?)?.toDouble().clamp(0.0, 1.0),
        fullHealth: _int(m['fullHealth']),
        effect: '${m['effect'] ?? ''}',
      );

/// A viewer with a catch or a partner; [numbers] and the rest only on their own page.
class Keeper {
  Keeper.from(Map m)
    : id = '${m['keeperId']}',
      name = '${m['keeper']}',
      place = '${m['place'] ?? ''}',
      caught = _int(m['caught']),
      glimmers = _int(m['glimmers']),
      month = _int(m['month']),
      title = '${m['title'] ?? ''}',
      caughtLevel = _int(m['caughtLevel']),
      partner = _partner(m['partner']),
      numbers = _numbers(m['numbers']).toSet(),
      glimmerNumbers = _numbers(m['glimmerNumbers']).toSet(),
      items = m['items'] is List
          ? [for (final i in (m['items'] as List).whereType<Map>()) (Item.from(i), _int(i['count']))]
          : null,
      levels = {for (final e in ((m['levels'] as Map?) ?? const {}).entries) ?int.tryParse('${e.key}'): _int(e.value)};
  final String id, name, place, title;
  final int caught, glimmers, month, caughtLevel;
  final Partner? partner;
  final Set<int> numbers, glimmerNumbers;

  /// What they carry; null: only on their own page, and not from an older SprigCast.
  final List<(Item, int)>? items;
  final Map<int, int> levels;
}

/// The critter on stream.
typedef Visitor = ({int num, String name, String rarity, bool glimmer, int level, List<String> types, double health});

/// What the game is doing now (crittercatch.get).
class CatchGame {
  CatchGame.from(Map m, DateTime at)
    : visitor = _visitor(m['critter']),
      ends = m['critter'] is Map ? at.add(Duration(seconds: _int((m['critter'] as Map)['secondsLeft']))) : null,
      next = m['nextInSeconds'] is num ? at.add(Duration(seconds: _int(m['nextInSeconds']))) : null,
      paused = m['paused'] == true,
      live = m['live'] == true,
      visits = _int(m['visits']),
      caught = _int(m['caught']),
      glimmers = _int(m['glimmers']);
  final Visitor? visitor;

  /// When the critter leaves, and when the next one comes: the phone counts down by itself.
  final DateTime? ends, next;
  final bool paused, live;
  final int visits, caught, glimmers;

  static Visitor? _visitor(Object? m) => m is! Map
      ? null
      : (
          num: _int(m['number']),
          name: '${m['name']}',
          rarity: '${m['rarity']}',
          glimmer: m['glimmer'] == true,
          level: _int(m['level']),
          types: _words(m['types']),
          health: ((m['health'] as num?)?.toDouble() ?? 1).clamp(0.0, 1.0),
        );
}

/// Where a critter's picture comes from: the PC (a streamer's phone) or the app itself (a viewer's).
abstract interface class CritterPictures {
  /// Already in memory, so a list drawn again shows it at once.
  Uint8List? kept(int num, bool glimmer);

  /// Null when it can't be had.
  Future<Uint8List?> picture(int num, bool glimmer);
}

class CritterCatch extends ChangeNotifier implements CritterPictures {
  CritterCatch(this._ask, {Future<Directory> Function()? folder}) : _folder = folder ?? getApplicationCacheDirectory;
  final Ask _ask;
  final Future<Directory> Function() _folder;

  /// This PC has Critter Catch added, and is new enough to show it on the phone.
  bool here = false;
  CatchGame? game;
  List<Keeper> top = [];
  List<Critter> guide = [];

  /// Null: this SprigCast has no shop yet.
  Shop? shop;

  /// Goes up when somebody's catches or partner changed: open pages read their list again.
  final people = ValueNotifier<int>(0);

  int _open = 0;
  bool _gone = false;
  String _art = '';

  Critter? critter(int n) => n >= 1 && n <= guide.length ? guide[n - 1] : null;

  /// Once per link (and when the PC's plugins change): is it there?
  Future<void> look() async {
    bool found;
    try {
      final got = await _ask('crittercatch.get');
      found = got.containsKey('visits'); // SprigCasts from before the phone page don't say
      if (found) game = CatchGame.from(got, DateTime.now());
    } on ApiError {
      found = false;
    }
    if (_gone) return;
    // another PC, or a newer SprigCast: its guide and art may differ. An open page has it again at once.
    guide = [];
    _art = '';
    _kept.clear();
    here = found;
    notifyListeners();
    if (here && _open > 0) await _fill();
  }

  /// While a Critter Catch page is open.
  void open() {
    if (_open++ == 0) _fill();
  }

  void shut() => _open--;

  Future<void> _fill() async {
    await Future.wait([loadGuide(), loadGame(), loadTop(), loadShop()].map((f) => f.catchError((_) {})));
  }

  Future<void>? _guiding;
  Future<void> loadGuide() => _guiding ??= _loadGuide().whenComplete(() => _guiding = null);

  Future<void> _loadGuide() async {
    if (guide.isNotEmpty) return;
    final got = await _ask('crittercatch.guide');
    if (_gone) return;
    _art = '${got['pictures'] ?? ''}'.replaceAll(RegExp('[^a-zA-Z0-9]'), '');
    guide = [for (final m in ((got['critters'] as List?) ?? const []).whereType<Map>()) Critter.from(m)];
    notifyListeners();
  }

  Future<void> loadGame() async {
    final got = await _ask('crittercatch.get');
    if (_gone) return;
    game = CatchGame.from(got, DateTime.now());
    notifyListeners();
  }

  Future<void> loadShop() async {
    Shop? got;
    try {
      final m = await _ask('crittercatch.shop');
      if (m['items'] case final List items) {
        got = (
          open: m['open'] == true,
          prices: [for (final i in items.whereType<Map>()) (Item.from(i), _int(i['points']))],
        );
      }
    } on ApiError {
      // an older SprigCast: no row
    }
    if (_gone) return;
    shop = got;
    notifyListeners();
  }

  Future<void> loadTop() async {
    top = (await keepers(sort: 'month', limit: 5)).keepers;
    if (!_gone) notifyListeners();
  }

  Future<({List<Keeper> keepers, int total})> keepers({
    String search = '',
    int offset = 0,
    int limit = 50,
    String sort = 'caught',
  }) async {
    final got = await _ask('crittercatch.keepers', {
      if (search.isNotEmpty) 'search': search,
      'offset': offset,
      'limit': limit,
      'sort': sort,
    });
    return (
      keepers: [for (final m in ((got['keepers'] as List?) ?? const []).whereType<Map>()) Keeper.from(m)],
      total: _int(got['total']),
    );
  }

  Future<Keeper> keeper(String id) async => Keeper.from(await _ask('crittercatch.keeper', {'keeperId': id}));

  /// Who has a critter: how many, and the first few.
  Future<({int count, List<Keeper> keepers})> keepersOf(int num) async {
    final got = await _ask('crittercatch.critter', {'num': num});
    return (
      count: _int(got['count']),
      keepers: [for (final m in ((got['keepers'] as List?) ?? const []).whereType<Map>()) Keeper.from(m)],
    );
  }

  /// spawn, end, pause or resume: null when it worked, else what to tell the streamer.
  Future<String?> control(String what) async {
    try {
      final got = await _ask('crittercatch.$what');
      if (_gone) return null;
      game = CatchGame.from(got, DateTime.now());
      notifyListeners();
      return null;
    } on ApiError catch (e) {
      return e.message;
    }
  }

  /// crittercatch.changed: only an open page reads anything again.
  void changed(Object? what) {
    if (!here || _open == 0) return;
    final parts = _words(what is List ? what : const ['game', 'keepers']);
    if (parts.contains('game')) loadGame().catchError((_) {});
    if (parts.contains('keepers')) {
      loadTop().catchError((_) {});
      if (shop != null) loadShop().catchError((_) {});
      people.value++;
    }
  }

  // Pictures ---------------------------------------------------------------------------------------------------------

  final Map<String, Uint8List> _kept = {};
  final Map<String, Future<Uint8List?>> _coming = {};
  final List<Completer<void>> _line = [];
  int _asking = 0;

  static String _name(int num, bool glimmer) => '$num${glimmer ? 'g' : ''}';

  /// A picture already in memory, so a list drawn again shows it at once.
  @override
  Uint8List? kept(int num, bool glimmer) => _kept[_name(num, glimmer)];

  /// A critter's picture: from memory, the phone's own copy, or the PC (four at a time). Null when it can't be had.
  @override
  Future<Uint8List?> picture(int num, bool glimmer) {
    final name = _name(num, glimmer);
    final known = _kept[name];
    if (known != null) return Future.value(known);
    return _coming[name] ??= _fetch(num, glimmer, name).whenComplete(() {
      _coming.remove(name); // (not returned: it would wait for itself)
    });
  }

  Future<Uint8List?> _fetch(int num, bool glimmer, String name) async {
    try {
      await loadGuide(); // says which art this is
      final art = _art;
      final file = await _file(art, name);
      var bytes = file != null && await file.exists() ? await file.readAsBytes() : null;
      if (bytes == null || bytes.isEmpty) {
        await _turn();
        try {
          final got = await _ask('crittercatch.picture', {'num': num, if (glimmer) 'glimmer': true});
          bytes = base64Decode('${got['webp']}');
        } finally {
          _next();
        }
        if (file != null) await _keep(file, bytes, art);
      }
      if (art == _art) _kept[name] = bytes;
      return bytes;
    } catch (_) {
      return null; // shown as an empty spot; asked again the next time it's drawn
    }
  }

  /// Where the phone keeps it; null: nowhere (then it's in memory only).
  Future<File?> _file(String art, String name) async {
    if (art.isEmpty) return null;
    try {
      return File('${(await _folder()).path}/critters/$art/$name.webp');
    } catch (_) {
      return null;
    }
  }

  Future<void> _turn() async {
    if (_asking < 4) {
      _asking++;
      return;
    }
    final mine = Completer<void>();
    _line.add(mine);
    await mine.future;
  }

  void _next() {
    // the newest first: what's on screen now, not what was scrolled past
    if (_line.isNotEmpty) {
      _line.removeLast().complete();
    } else {
      _asking--;
    }
  }

  String _tidied = '';

  /// Saved beside the others of the same art; older art goes, once. (Four save at the same time: none may clear the
  /// folder another has just written in.)
  Future<void> _keep(File file, Uint8List bytes, String art) async {
    if (art != _art) return;
    try {
      final folder = file.parent;
      if (_tidied != art) {
        _tidied = art;
        final all = folder.parent;
        if (all.existsSync()) {
          for (final old in all.listSync()) {
            if (old.path != folder.path) old.deleteSync(recursive: true);
          }
        }
      }
      await folder.create(recursive: true); // each time: the phone may clear its cache while the app is open
      final part = File('${file.path}.part');
      await part.writeAsBytes(bytes);
      await part.rename(file.path); // never half a picture
    } on FileSystemException {
      // a full phone: it's in memory for now
    }
  }

  @override
  void dispose() {
    _gone = true;
    people.dispose();
    super.dispose();
  }
}
