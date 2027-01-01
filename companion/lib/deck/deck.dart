// The Deck: pages of big keys that press SprigCast things, like a Stream Deck (user 2026-12-10, first version).
// Keys use the same Control API actions as the Stream Deck plugin (bloom.show, sound.toggle, stream.start/stop,
// record.start/stop, clip.save, stream.marker / record.chapter, item.toggle, hotkey.run, media.toggle/restart/stop),
// so nothing new on the PC. Light keys (user 2026-12-20, SprigCast 0.7) use lights.set and lights.color, there once
// a light is added in the PC's Tools > Lights.
// The layout is kept on the phone.
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../api/model.dart';
import '../i18n.dart';

/// What a key does. [id] names the bloom, sound, item, action or video/sound file; [bloom] is the bloom an item
/// sits in. [media] keys (user 2026-12-19: "play and pause" audio files from the Deck) do [op]. [light] keys turn
/// a light ([id], or "*" for every light) on or off, brighter or dimmer, or to [color] (a color or warm / cool).
enum KeyKind { live, record, clip, mark, bloom, sound, item, action, media, light, garden, path, place, job }

/// What a video or sound file key does: Play / Pause, Play From Start, or Stop (media.toggle / restart / stop).
const mediaOps = ['toggle', 'restart', 'stop'];

/// What a Sound key does: Mute / Unmute, Louder or Quieter (sound.toggle, sound.volume by [soundStepDb]).
const soundOps = ['toggle', 'louder', 'quieter'];
const soundStepDb = 3;

/// What a Place key does: Start / Stop that place while live (the others carry on), Start or Stop.
const placeOps = ['toggle', 'start', 'stop'];

/// What a Light key does: On / Off, On, Off, Brighter, Dimmer, or Color (its [DeckKey.color]).
const lightOps = ['toggle', 'on', 'off', 'brighter', 'dimmer', 'color'];

/// A Light key's choices for Color: a white for any light, a color for a light that shows colors.
const lightWhites = ['warm', 'white', 'cool'];
const lightColors = ['#ff0000', '#ff8000', '#ffff00', '#00ff00', '#00ffff', '#0000ff', '#8000ff', '#ff6eb4'];

/// A key that runs one SprigCast job with no picking (user 2026-12-27: "update the stream deck, api and mobile deck
/// options"): the same jobs and words as the Stream Deck plugin's keys, so the two decks match. [needs] is the
/// Control API action the PC must have (from app.actions), so a plugin's keys only show once it's added.
class DeckJob {
  const DeckJob(this.id, this.does, this.label, this.group, [this.data = const {}]);
  final String id, does, label, group;
  final Map<String, Object> data;
}

/// The groups the jobs come in (Add a Button headings).
const jobRecording = 'Recording',
    jobCounters = 'Counters & Timers',
    jobChat = 'Chat',
    jobPlugins = 'Plugins',
    jobGames = 'Games';

/// Every job key, in the Add a Button panel's order. Words are t() keys.
const deckJobs = [
  DeckJob('record-pause', 'record.toggle_pause', 'Pause Recording', jobRecording),
  DeckJob('chapter', 'record.chapter', 'Add Chapter', jobRecording),
  DeckJob('screenshot', 'screenshot.take', 'Screenshot', jobRecording, {'shape': 'both'}),
  DeckJob('camera', 'camera.set', 'SprigCast Camera', jobRecording),
  DeckJob('replay', 'replay.play', 'Instant Replay', jobRecording),
  DeckJob('replay-stop', 'replay.stop', 'Stop Replay', jobRecording),
  DeckJob('deaths-add', 'deaths.add', 'Death +1', jobCounters),
  DeckJob('deaths-remove', 'deaths.remove', 'Death -1', jobCounters),
  DeckJob('deaths-reset', 'deaths.reset', 'Reset Deaths', jobCounters),
  DeckJob('deaths-show', 'deaths.show', 'Show Deaths', jobCounters),
  DeckJob('timer', 'timer.toggle', 'Stream Timer', jobCounters),
  DeckJob('timer-reset', 'timer.reset', 'Reset Timer', jobCounters),
  DeckJob('timer-add', 'timer.add', 'Timer +1 Min', jobCounters, {'seconds': 60}),
  DeckJob('countdown', 'countdown.toggle', 'Countdown', jobCounters),
  DeckJob('countdown-reset', 'countdown.reset', 'Reset Countdown', jobCounters),
  DeckJob('countdown-add', 'countdown.add', 'Countdown +1 Min', jobCounters, {'seconds': 60}),
  // one poll everywhere and Twitch predictions (SprigCast 0.7 test build 7): the ending ones, which need no picking
  DeckJob('poll-end', 'poll.end', 'End Poll', jobChat),
  DeckJob('prediction-lock', 'prediction.settle', 'Lock Prediction', jobChat, {'settle': 'lock'}),
  DeckJob('prediction-cancel', 'prediction.settle', 'Cancel Prediction', jobChat, {'settle': 'cancel'}),
  DeckJob('break', 'break.start', 'Start Break', jobPlugins),
  DeckJob('break-end', 'break.end', 'End Break', jobPlugins),
  DeckJob('end-stop', 'end.stop', 'Stay Live', jobPlugins),
  DeckJob('end-later', 'end.later', 'End Later', jobPlugins),
  // Away Mode (link board 2): one key for Away and Back, lit while away
  DeckJob('away', 'away.toggle', 'Away and Back', jobPlugins),
  DeckJob('alerts-pause', 'alerts.pause', 'Hold Alerts', jobPlugins),
  DeckJob('alerts-resume', 'alerts.resume', 'Alerts On', jobPlugins),
  DeckJob('alerts-skip', 'alerts.skip', 'Skip Alert', jobPlugins),
  DeckJob('tts-skip', 'tts.skip', 'Skip Speech', jobPlugins),
  DeckJob('tts-clear', 'tts.clear', 'Clear Speech', jobPlugins),
  DeckJob('hydrate', 'hydrate.show', 'Hydrate', jobPlugins),
  DeckJob('hydrate-snooze', 'hydrate.snooze', 'Hydrate Later', jobPlugins),
  DeckJob('clip-next', 'clips.next', 'Next Clip', jobPlugins),
  DeckJob('nametag', 'nametag.show', 'Name Tag', jobPlugins),
  DeckJob('emotes-clear', 'emotes.clear', 'Clear Emotes', jobPlugins),
  DeckJob('pngtuber-next', 'pngtuber.next', 'Next Expression', jobPlugins),
  DeckJob('pngtuber-reset', 'pngtuber.reset', 'Reset Expression', jobPlugins),
  DeckJob('points-games', 'points.games', 'Points Games', jobGames),
  DeckJob('battles-test', 'battles.test', 'Test Battle', jobGames),
  DeckJob('battles-clear', 'battles.clear', 'End Battles', jobGames),
  DeckJob('acorns-pause', 'acorns.togglePause', 'Pause Throws', jobGames),
  DeckJob('acorns-clear', 'acorns.clear', 'Clear Splats', jobGames),
  DeckJob('critter-send', 'crittercatch.spawn', 'Send a Critter', jobGames),
  DeckJob('critter-leave', 'crittercatch.end', 'Critter Leaves', jobGames),
  DeckJob('critter-pause', 'crittercatch.pause', 'Pause Visits', jobGames),
  DeckJob('critter-resume', 'crittercatch.resume', 'Resume Visits', jobGames),
  DeckJob('quiz-start', 'quiz.start', 'Start Quiz', jobGames),
  DeckJob('quiz-skip', 'quiz.skip', 'Skip Question', jobGames),
  DeckJob('quiz-pause', 'quiz.pause', 'Pause Quiz', jobGames),
  DeckJob('quiz-resume', 'quiz.resume', 'Resume Quiz', jobGames),
  DeckJob('quiz-end', 'quiz.end', 'End Quiz', jobGames),
  DeckJob('wordbloom-start', 'wordbloom.start', 'Start Word Bloom', jobGames),
  DeckJob('wordbloom-next', 'wordbloom.next', 'Next Word', jobGames),
  DeckJob('wordbloom-pause', 'wordbloom.pause', 'Pause Word Bloom', jobGames),
  DeckJob('wordbloom-resume', 'wordbloom.resume', 'Resume Word Bloom', jobGames),
  DeckJob('wordbloom-end', 'wordbloom.end', 'End Word Bloom', jobGames),
  DeckJob('bingo-start', 'bingo.start', 'Start Bingo', jobGames),
  DeckJob('bingo-call', 'bingo.call', 'Call a Critter', jobGames),
  DeckJob('bingo-stop', 'bingo.stop', 'Stop Bingo', jobGames),
  DeckJob('letterrace-start', 'letterrace.start', 'Start Letter Race', jobGames),
  DeckJob('letterrace-next', 'letterrace.next', 'Next Letter Race', jobGames),
  DeckJob('letterrace-stop', 'letterrace.stop', 'Stop Letter Race', jobGames),
  DeckJob('picturepeek-start', 'picturepeek.start', 'Start Picture Peek', jobGames),
  DeckJob('picturepeek-reveal', 'picturepeek.reveal', 'Reveal Picture', jobGames),
  DeckJob('picturepeek-next', 'picturepeek.next', 'Next Picture', jobGames),
  DeckJob('picturepeek-stop', 'picturepeek.stop', 'Stop Picture Peek', jobGames),
  DeckJob('tiervote-next', 'tiervote.next', 'Next Tier Item', jobGames),
  DeckJob('tiervote-stop', 'tiervote.stop', 'Stop Tier Vote', jobGames),
  DeckJob('walkers-royale', 'walkers.royale', 'Battle Royale', jobGames),
  DeckJob('walkers-clear', 'walkers.clear', 'Walkers Leave', jobGames),
  DeckJob('pondcast-skip', 'pondcast.skip', 'Skip Fish', jobGames),
  DeckJob('pondcast-pause', 'pondcast.pause', 'Pause Pond Cast', jobGames),
  DeckJob('pondcast-resume', 'pondcast.resume', 'Resume Pond Cast', jobGames),
  DeckJob('vr-skip', 'vr.skip', 'Skip Video', jobPlugins),
  DeckJob('vr-pause', 'vr.pause', 'Pause Videos', jobPlugins),
  DeckJob('vr-resume', 'vr.resume', 'Play Videos', jobPlugins),
  DeckJob('memes-skip', 'memes.skip', 'Skip Meme', jobPlugins),
];

/// The game each Games key belongs to, by its action's first word: small headings in Add a Button (Petal), named
/// as on the PC.
const gameNames = {
  'points': 'Points Games',
  'battles': 'Critter Battles',
  'acorns': 'Acorn Toss',
  'crittercatch': 'Critter Catch',
  'quiz': 'Canopy Quiz',
  'wordbloom': 'Word Bloom',
  'bingo': 'Critter Bingo',
  'letterrace': 'Letter Race',
  'picturepeek': 'Picture Peek',
  'tiervote': 'Tier Vote',
  'walkers': 'Chat Walkers',
  'pondcast': 'Pond Cast',
};

DeckJob? deckJob(String id) => deckJobs.where((j) => j.id == id).firstOrNull;

class DeckKey {
  const DeckKey(
    this.kind, {
    this.id = '',
    this.label = '',
    this.bloom,
    this.hold = false,
    this.op = 'toggle',
    this.color = '',
  });
  final KeyKind kind;
  final String id, label;

  /// A Light key's color for its Color press: a color's #hex or a white's word (warm, white, cool).
  final String color;

  /// A media key's press ([mediaOps]); other keys ignore it.
  final String op;
  final String? bloom;

  /// Hold for a second to press (Go Live and End Stream always do).
  final bool hold;

  bool get holds => hold || kind == KeyKind.live;

  DeckKey copy({String? label, bool? hold, String? op, String? color}) => DeckKey(
    kind,
    id: id,
    label: label ?? this.label,
    bloom: bloom,
    hold: hold ?? this.hold,
    op: op ?? this.op,
    color: color ?? this.color,
  );

  Map<String, String> toJson() => {
    'kind': kind.name,
    if (id.isNotEmpty) 'id': id,
    if (label.isNotEmpty) 'label': label,
    'bloom': ?bloom,
    if (hold) 'hold': 'yes',
    if (_ops(kind).isNotEmpty && op != 'toggle') 'op': op,
    if (kind == KeyKind.light && color.isNotEmpty) 'color': color,
  };

  static DeckKey? fromJson(Object? j) {
    if (j is! Map) return null;
    final kind = KeyKind.values.where((k) => k.name == j['kind']).firstOrNull;
    if (kind == null) return null;
    final ops = _ops(kind);
    return DeckKey(
      kind,
      id: '${j['id'] ?? ''}',
      label: '${j['label'] ?? ''}',
      bloom: j['bloom'] as String?,
      hold: j['hold'] == 'yes',
      op: ops.contains(j['op']) ? '${j['op']}' : 'toggle',
      color: '${j['color'] ?? ''}',
    );
  }

  /// The words on the key.
  String get title => switch (kind) {
    KeyKind.live => t('Go Live'),
    KeyKind.record => t('Record'),
    KeyKind.clip => t('Clip'),
    KeyKind.mark => t('Mark'),
    KeyKind.job when label.isEmpty => t(deckJob(id)?.label ?? id),
    _ => label.isEmpty ? id : label,
  };
}

/// The presses a key kind can be set to (none: it does one thing).
List<String> _ops(KeyKind kind) => switch (kind) {
  KeyKind.media => mediaOps,
  KeyKind.light => lightOps,
  KeyKind.sound => soundOps,
  KeyKind.place => placeOps,
  _ => const [],
};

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
