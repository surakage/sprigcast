// What a viewer carries for the critter games: Baskets, healing items, move refills and remedies (user 2026-12-26 "need
// an inventory to track items along with healing ones"). The names come with the app (assets/critters/guide.json, from
// SprigCast's critter_items.py); what is on sale, the prices and the counts come from the streamer. A kind this app
// doesn't know yet isn't shown. Points only: no Bits, gifts or money anywhere in the app.
import '../i18n.dart';

/// Used up health and moves are all back after this long (critter_items.HEAL_FULL_S and MOVES_FULL_S).
const healSeconds = 1800;

/// Below this share of its health a partner sits out (critter_items.SPENT).
const spent = 0.2;

/// How many of one thing in one go (critter_catch.BUY_MOST).
const buyMost = 25;

class Item {
  Item.from(Map m)
    : id = '${m['id']}',
      kind = '${m['kind']}',
      _name = '${m['name']}',
      _does = '${m['does']}',
      cures = [for (final c in (m['cures'] as List?) ?? const []) '$c'];

  /// kind: basket, healing (health), energy (used up moves) or cure (a status effect).
  final String id, kind, _name, _does;

  /// The effects a remedy takes away; none named: any.
  final List<String> cures;

  String get name => t(_name);
  String get does => t(_does);
  bool get basket => kind == 'basket';
}

/// A status effect in the app's words, and what it does (Hickory's effects.json); null: not known here.
(String, String)? effectWords(String name) => switch (name) {
  'Singed' => (t('Singed'), t('It loses a little health each turn.')),
  'Chilled' => (t('Chilled'), t('Its hits are weaker.')),
  'Soaked' => (t('Soaked'), t('It moves slower.')),
  'Tangled' => (t('Tangled'), t('It may lose its turn.')),
  'Dazed' => (t('Dazed'), t('It may miss.')),
  'Drowsy' => (t('Drowsy'), t('It skips turns until it wakes.')),
  'Spooked' => (t('Spooked'), t('It takes more damage.')),
  _ => null,
};
