// The critter guide a viewer's phone carries: a viewer has no SprigCast to ask. assets/critters is made from SprigCast's
// own files by tool/critter_pack.py.
import 'dart:convert';

import 'package:flutter/foundation.dart' show Uint8List;
import 'package:flutter/services.dart' show rootBundle;

import '../api/critters.dart';
import 'items.dart';

/// A move: its type ('Plain' has none), what it does (strike, guard, boost, swift, heal, weaken) and a strike's power.
typedef Move = ({String name, String type, String kind, int power});

Move? moveFrom(Object? m) => m is List && m.length >= 4 && m[3] is num
    ? (name: '${m[0]}', type: '${m[1]}', kind: '${m[2]}', power: (m[3] as num).toInt())
    : null;

class CritterGuide implements CritterPictures {
  List<Critter> all = [];

  /// Every item this app knows, in the order to show.
  List<Item> items = [];
  final Map<int, (List<int>, List<(int, String)>)> _battle = {};
  final Map<String, Move> _moves = {};
  Future<void>? _loading;

  Future<void> load() => _loading ??= _load();

  Future<void> _load() async {
    final got = jsonDecode(await rootBundle.loadString('assets/critters/guide.json', cache: false)) as Map;
    for (final MapEntry(:key, :value) in (got['moves'] as Map).entries) {
      if (moveFrom([key, ...value as List]) case final m?) _moves[m.name] = m;
    }
    final rows = (got['critters'] as List).cast<Map>();
    for (final r in rows) {
      _battle[r['number'] as int] = (
        (r['stats'] as List).cast<int>(),
        [for (final l in (r['learns'] as List).cast<List>()) (l[0] as int, '${l[1]}')],
      );
    }
    items = [for (final m in ((got['items'] as List?) ?? const []).whereType<Map>()) Item.from(m)];
    all = [for (final r in rows) Critter.from(r)];
  }

  Critter? critter(int n) => n >= 1 && n <= all.length ? all[n - 1] : null;

  /// Health, Power, Guard and Speed at a level (SprigCast's critter_battle.stats_at).
  List<int> statsAt(int num, int level) {
    final base = _battle[num]?.$1;
    if (base == null) return const [];
    final lv = level.clamp(1, 100), grow = 1 + lv / 40;
    return [_round(40 + base[0] * (1 + lv / 50)), for (final b in base.skip(1)) _round(b * grow / 2 + 5)];
  }

  /// Python's round(): a half goes to the even number.
  static int _round(double v) {
    final low = v.floor(), part = v - low;
    return part == 0.5 ? (low.isEven ? low : low + 1) : v.round();
  }

  /// The four moves it knows at a level, always with a strike (critter_battle.moves_at).
  List<Move> movesAt(int num, int level) {
    final reached = [
      for (final (at, name) in _battle[num]?.$2 ?? const <(int, String)>[])
        if (at <= (level < 1 ? 1 : level)) ?_moves[name],
    ];
    final known = reached.length > 4 ? reached.sublist(reached.length - 4) : reached;
    if (known.isEmpty || known.any((m) => m.kind == 'strike')) return known;
    final strikes = reached.where((m) => m.kind == 'strike');
    return strikes.isEmpty ? known : [strikes.last, ...known.skip(1)];
  }

  /// The next move it learns after [level]: (level, name).
  (int, String)? nextMove(int num, int level) =>
      (_battle[num]?.$2 ?? const <(int, String)>[]).where((l) => l.$1 > level).firstOrNull;

  // Pictures ---------------------------------------------------------------------------------------------------------

  final Map<String, Uint8List> _kept = {};

  static String _name(int num, bool glimmer) => '$num${glimmer ? 'g' : ''}';

  @override
  Uint8List? kept(int num, bool glimmer) => _kept[_name(num, glimmer)];

  @override
  Future<Uint8List?> picture(int num, bool glimmer) async {
    final name = _name(num, glimmer);
    try {
      return _kept[name] ??= Uint8List.sublistView(await rootBundle.load('assets/critters/$name.webp'));
    } catch (_) {
      return null; // a critter newer than this app
    }
  }

  /// Out of sight: the files are small and right here, so none has to stay in memory.
  void lighter() => _kept.clear();
}

final critterGuide = CritterGuide();
