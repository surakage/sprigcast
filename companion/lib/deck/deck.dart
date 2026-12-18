// The Deck: pages of big keys that press SprigCast things, like a Stream Deck (user 2026-12-10, first version).
// Keys use the same Control API actions as the Stream Deck plugin (bloom.show, sound.toggle, stream.start/stop,
// record.start/stop, clip.save, stream.marker / record.chapter, item.toggle, hotkey.run), so nothing new on the PC.
// The layout is kept on the phone.
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../api/model.dart';
import '../i18n.dart';

/// What a key does. [id] names the bloom, sound, item or action; [bloom] is the bloom an item sits in.
enum KeyKind { live, record, clip, mark, bloom, sound, item, action }

class DeckKey {
  const DeckKey(this.kind, {this.id = '', this.label = '', this.bloom, this.hold = false});
  final KeyKind kind;
  final String id, label;
  final String? bloom;

  /// Hold for a second to press (Go Live and End Stream always do).
  final bool hold;

  bool get holds => hold || kind == KeyKind.live;

  DeckKey copy({String? label, bool? hold}) =>
      DeckKey(kind, id: id, label: label ?? this.label, bloom: bloom, hold: hold ?? this.hold);

  Map<String, String> toJson() => {
    'kind': kind.name,
    if (id.isNotEmpty) 'id': id,
    if (label.isNotEmpty) 'label': label,
    'bloom': ?bloom,
    if (hold) 'hold': 'yes',
  };

  static DeckKey? fromJson(Object? j) {
    if (j is! Map) return null;
    final kind = KeyKind.values.where((k) => k.name == j['kind']).firstOrNull;
    if (kind == null) return null;
    return DeckKey(
      kind,
      id: '${j['id'] ?? ''}',
      label: '${j['label'] ?? ''}',
      bloom: j['bloom'] as String?,
      hold: j['hold'] == 'yes',
    );
  }

  /// The words on the key.
  String get title => switch (kind) {
    KeyKind.live => t('Go Live'),
    KeyKind.record => t('Record'),
    KeyKind.clip => t('Clip'),
    KeyKind.mark => t('Mark'),
    _ => label.isEmpty ? id : label,
  };
}

/// One named page of slots, like a Stream Deck: each slot holds a key or nothing ("+" there to add one).
class DeckPage {
  DeckPage(this.name, List<DeckKey?> keys)
    : slots = List<DeckKey?>.generate(keysPerPage, (i) => i < keys.length ? keys[i] : null);
  String name;
  final List<DeckKey?> slots;

  bool get isEmpty => slots.every((k) => k == null);

  Map<String, Object> toJson() => {
    'name': name,
    'slots': [for (final k in slots) k?.toJson()],
  };

  static DeckPage? fromJson(Object? j) => j is Map && j['slots'] is List
      ? DeckPage('${j['name'] ?? 'Page'}', [for (final k in j['slots'] as List) DeckKey.fromJson(k)])
      : null;
}

/// Slots on one page: 5 across and 3 down like a Stream Deck, sideways on the phone (user 2026-12-10, Petal deck2).
const keysPerPage = 15;
const keysAcross = 5;

/// The first deck, made from the PC (Petal deck-pages): "Main" with Go Live, Record, Clip, the blooms and Mark, and
/// "Sounds" with a mute for each sound.
List<DeckPage> starterDeck(List<Bloom> blooms, List<Sound> sounds) => [
  DeckPage(t('Main'), [
    const DeckKey(KeyKind.live),
    const DeckKey(KeyKind.record),
    const DeckKey(KeyKind.clip),
    for (final b in blooms.take(keysPerPage - 4)) DeckKey(KeyKind.bloom, id: b.id, label: b.name),
    const DeckKey(KeyKind.mark),
  ]),
  if (sounds.isNotEmpty)
    DeckPage(t('Sounds'), [for (final s in sounds.take(keysPerPage)) DeckKey(KeyKind.sound, id: s.id, label: s.name)]),
];

/// A name for a new page that no page has yet: "Page 3".
String newPageName(List<DeckPage> pages) {
  for (var n = pages.length + 1; ; n++) {
    if (!pages.any((p) => p.name == t('Page {0}', [n]))) return t('Page {0}', [n]);
  }
}

/// Keeps the deck in the phone's storage. Null: never made (the starter deck is offered).
class DeckKeeper {
  const DeckKeeper();
  static const _s = FlutterSecureStorage();

  Future<List<DeckPage>?> load() async {
    try {
      final raw = await _s.read(key: 'deck');
      if (raw == null) return null;
      return (jsonDecode(raw) as List).map(DeckPage.fromJson).whereType<DeckPage>().toList();
    } catch (_) {
      return null;
    }
  }

  Future<void> save(List<DeckPage> pages) =>
      _s.write(key: 'deck', value: jsonEncode([for (final p in pages) p.toJson()]));
}
