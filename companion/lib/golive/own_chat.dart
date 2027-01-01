// Go Live On Phone with no PC linked: the phone reads the chat itself, the same three ways SprigCast does on the PC
// (src/sprigcast/chat/twitch.py, kick.py, youtube.py), so a phone-only stream still has chat (user 2026-12-10).
// - Twitch: IRC over a WebSocket as Twitch's read-only guest (justinfan), tags for colours and emotes.
// - Kick: SprigCast's own Kick relay (kickchat.slothbloom.com), like the PC; the phone never talks to kick.com.
// - YouTube: YouTube's official API only (user 2027-01-01 "Yes get it started"; Cedar: the pop-out chat's youtubei
//   calls broke YouTube's developer policies III.D.7 and III.E.6, so they are gone). It uses the YouTube sign-in the
//   phone already keeps for Go Live (the same client and verified youtube scope as the PC, no key in the app):
//   liveBroadcasts.list (1 unit) finds the live broadcast's chat, then liveChatMessages.streamList reads it, 5 units a
//   ~10 s stream, with the PC's quiet pause. Pasted keys with no sign-in get no YouTube chat.
// It runs only while a phone stream is live and no PC is linked. A failure is a quiet line and a slow retry.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'dart:ui' show Color;

import 'package:flutter/foundation.dart' show ChangeNotifier, visibleForTesting;
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../api/model.dart' show ChatBadge, ChatLine, ChatPart;
import '../i18n.dart';
import '../log.dart';
import 'extra_emotes.dart';

const twitchEmote = 'https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0';
const kickEmote = 'https://files.kick.com/emotes/{id}/fullsize';
const kickRelay = 'wss://kickchat.slothbloom.com/v1/chat';

/// Kick's watching-now count, from the same Worker (it holds SprigCast's Kick app sign-in).
const kickViewers = 'https://kickchat.slothbloom.com/v1/viewers';

typedef OpenSocket = WebSocketChannel Function(Uri url);

/// A YouTube access token ([fresh]: not the one just turned down), or null when the phone isn't signed in.
typedef YouTubeToken = Future<String?> Function({bool fresh});

/// The app's one phone-stream chat (read only while a Go Live On Phone stream is live).
final ownChat = OwnChat();

/// A place's reading state when only SprigCast on the PC can read it (YouTube with no sign-in on the phone).
const pcOnly = 'pc only';

/// The chat of a phone-only stream: Twitch, Kick and YouTube lines in one list, newest last.
class OwnChat extends ChangeNotifier {
  OwnChat({OpenSocket? socket, HttpClient Function()? http, ExtraEmotes? extras})
    : _socket = socket ?? ((u) => IOWebSocketChannel.connect(u, pingInterval: const Duration(seconds: 60))),
      _http = http ?? HttpClient.new,
      extras = extras ?? ExtraEmotes();

  /// 7TV, BetterTTV and FrankerFaceZ emotes for each chat (user 2026-12-11: they showed as plain words).
  final ExtraEmotes extras;

  final OpenSocket _socket;
  final HttpClient Function() _http;
  final List<ChatLine> lines = [];
  static const keep = 100;

  /// YouTube's addresses (tests point them at a stand-in).
  @visibleForTesting
  String youtubeApiAt = youtubeApi, youtubeStreamAt = youtubeStream;

  /// Every line since the stream began, also those no longer kept (Stream Ended's Chat Lines).
  int total = 0;

  /// Each place's state for the status line, in chat.recent's words (live, connecting, waiting: why, offline: why).
  final Map<String, String> reading = {};
  final List<_Reader> _readers = [];
  bool get on => _readers.isNotEmpty;

  /// Messages per place since the last minute's log line (counts only, never names or words).
  final Map<String, int> _count = {};
  Timer? _minute;

  /// Watching now on each place the phone streams to, as the place says (user 2026-12-15: "a small viewer icon for
  /// both live on device and live from main sprigcast"). Kick from its public channel data, YouTube from the stream's
  /// own "watching now". Twitch gives no count without a sign-in, so it is left out (the PC's count covers it when
  /// linked). A place with no number is missing here, never a made-up 0.
  final Map<String, int> viewers = {};

  /// Twitch's count needs a sign-in: Go Live hands in the phone's own (PhoneDetails.twitchViewers).
  Future<int?> Function(String login)? twitchCount;
  Timer? _viewTimer;
  final Map<String, DateTime> _viewAt = {};

  /// Everyone watching on the places that say, or null when none do.
  int? get viewerTotal => viewers.isEmpty ? null : viewers.values.fold<int>(0, (a, b) => a + b);

  /// iPhone Screen Go Live: iOS suspends the app while the streamer is in a game (only the share extension runs), and a
  /// socket that died meanwhile says nothing (Hawthorn 2026-12-11: Twitch chat stayed quiet after 16 minutes away).
  /// Back in the app after [wakeAfter], every reader starts again.
  AppLifecycleListener? _life;
  DateTime? _away;
  static const wakeAfter = Duration(seconds: 20);

  /// Read these places ({'twitch': login, 'kick': slug, 'youtube': anything}). YouTube is read only with [youtube],
  /// the access token from the phone's own Go Live sign-in (PhoneDetails.youtubeChatToken; fresh: after YouTube
  /// turned one down), so only a phone stream reads it; without it YouTube's chat needs the PC (away chat too).
  void start(Map<String, String> names, {YouTubeToken? youtube}) {
    stop();
    for (final e in names.entries) {
      if (e.value.trim().isEmpty) continue;
      if (e.key == 'youtube' && youtube == null) {
        reading['youtube'] = pcOnly;
        continue;
      }
      final r = switch (e.key) {
        'twitch' => _Twitch(this, e.value.trim().toLowerCase().replaceFirst('#', '')),
        'kick' => _Kick(this, e.value.trim().toLowerCase()),
        'youtube' => _YouTube(this, youtube!),
        _ => null,
      };
      if (r == null) continue;
      _readers.add(r);
      reading[e.key] = 'connecting';
      r.go();
      extras.want(e.key); // the global lists now; a channel's own once its id shows up
    }
    if (reading['youtube'] == pcOnly) {
      PhoneLog.add('own chat: YouTube left to the PC (no YouTube sign-in on the phone)');
    }
    if (_readers.isNotEmpty) {
      try {
        _life = AppLifecycleListener(onHide: () => _away = DateTime.now(), onShow: () => back());
      } catch (_) {
        // no Flutter binding (plain tests): nothing to listen to
      }
      PhoneLog.add('own chat: reading ${_readers.map((r) => r.place).join(', ')}');
      _count.clear();
      _viewTimer = Timer(const Duration(seconds: 15), () {
        lookViewers();
        _viewTimer = Timer.periodic(const Duration(minutes: 1), (_) => lookViewers());
      });
      _minute = Timer.periodic(const Duration(minutes: 1), (_) {
        PhoneLog.add('own chat: last minute ${_readers.map((r) => '${r.place} ${_count[r.place] ?? 0}').join(', ')}');
        _count.clear();
      });
    }
    notifyListeners();
  }

  /// Back in the app: after [wakeAfter] away, each reader connects again (what it already showed stays).
  @visibleForTesting
  void back({DateTime? now}) {
    final away = _away;
    _away = null;
    if (away == null || _readers.isEmpty) return;
    final gone = (now ?? DateTime.now()).difference(away);
    if (gone < wakeAfter) return;
    PhoneLog.add('own chat: back after ${gone.inSeconds} s, reading again');
    for (final r in _readers) {
      r.wake();
    }
  }

  @visibleForTesting
  void wentAway(DateTime at) => _away = at;

  void stop() {
    _minute?.cancel();
    _minute = null;
    _viewTimer?.cancel();
    _viewTimer = null;
    viewers.clear();
    _viewAt.clear();
    _life?.dispose();
    _life = null;
    _away = null;
    for (final r in _readers) {
      r.stop();
    }
    _readers.clear();
    reading.clear();
    notifyListeners();
  }

  /// Hard to miss: a fresh stream starts with an empty list.
  void clear() {
    lines.clear();
    total = 0;
    notifyListeners();
  }

  void _add(ChatLine l) {
    if (l.id.isNotEmpty && lines.any((o) => o.platform == l.platform && o.id == l.id)) return;
    // cheers: an event card for the pop-up, and the chat line with the cheer pictures (user 2026-12-11)
    final bits = l.platform == 'twitch' && l.alert == 'cheer';
    final parts = withExtras(l.text, l.parts, extras.of(l.platform), bits: bits);
    if (!identical(parts, l.parts)) l = l.withParts(parts);
    lines.add(l);
    total++;
    _count[l.platform] = (_count[l.platform] ?? 0) + 1;
    if (lines.length > keep) lines.removeRange(0, lines.length - keep);
    notifyListeners();
  }

  /// A chatter was banned or timed out (or, with no [user], a place's whole chat was cleared): their lines go, as on
  /// the PC. Events stay.
  void _clear(String place, [String user = '']) {
    lines.removeWhere((o) => o.platform == place && !o.isEvent && (user.isEmpty || o.userId == user));
    notifyListeners();
  }

  void _remove(String place, String id) {
    if (id.isEmpty) return;
    lines.removeWhere((o) => o.platform == place && o.id == id);
    notifyListeners();
  }

  /// Asks each place how many are watching (about once a minute while streaming; out of sight it waits).
  @visibleForTesting
  Future<void> lookViewers() async {
    if (PhoneLog.away.value) return;
    var changed = false;
    for (final r in List.of(_readers)) {
      final n = await r.viewers();
      if (!_readers.contains(r)) return; // stopped meanwhile
      if (n != null) {
        changed |= viewers[r.place] != n;
        viewers[r.place] = n;
        _viewAt[r.place] = DateTime.now();
      } else if (viewers.containsKey(r.place) &&
          DateTime.now().difference(_viewAt[r.place]!) > const Duration(minutes: 3)) {
        // a few failed looks in a row: the old number would mislead
        viewers.remove(r.place);
        changed = true;
      }
    }
    if (changed) {
      final counts = viewers.entries.map((e) => '${e.key} ${e.value}').join(', ');
      PhoneLog.add('own chat: watching ${counts.isEmpty ? 'not known now' : counts}');
      notifyListeners();
    }
  }

  void _state(String place, String words) {
    if (reading[place] == words) return;
    PhoneLog.add('own chat: $place $words');
    reading[place] = words;
    notifyListeners();
  }

  @override
  void dispose() {
    stop();
    super.dispose();
  }
}

/// Pieces of [text] with emote pictures at (start, end inclusive, url) in code points (Twitch and Kick count those).
@visibleForTesting
List<ChatPart> partsAt(String text, List<(int, int, String)> emotes) {
  if (emotes.isEmpty) return const [];
  final points = text.runes.toList();
  final out = <ChatPart>[];
  var at = 0;
  for (final (s, e, url) in [...emotes]..sort((a, b) => a.$1.compareTo(b.$1))) {
    if (s < at || e >= points.length || e < s) continue;
    if (s > at) out.add(ChatPart.words(String.fromCharCodes(points.sublist(at, s))));
    out.add(ChatPart.emote(String.fromCharCodes(points.sublist(s, e + 1)), url, 28, 28));
    at = e + 1;
  }
  if (at < points.length) out.add(ChatPart.words(String.fromCharCodes(points.sublist(at))));
  return out;
}

abstract class _Reader {
  _Reader(this.chat, this.place, this.name);

  /// Watching now, or null when this place doesn't say.
  Future<int?> viewers() async => null;
  final OwnChat chat;
  final String place, name;
  bool _wanted = true;
  int _tries = 0;
  Timer? _timer;
  static const backoff = [5, 15, 30, 60, 120, 300];

  void go();

  /// Start again now (back in the app), as if fresh.
  void wake() {
    if (!_wanted) return;
    _timer?.cancel();
    _tries = 0;
    chat._state(place, 'connecting');
    go();
  }

  void stop() {
    _wanted = false;
    _timer?.cancel();
  }

  void _retry(String why) {
    if (!_wanted) return;
    final wait = backoff[min(_tries, backoff.length - 1)];
    _tries++;
    chat._state(place, 'offline: $why');
    PhoneLog.add('own chat: $place $why, again in $wait s');
    _timer?.cancel(); // a socket's error and done both land here: one try, not two
    _timer = Timer(Duration(seconds: wait), () {
      if (!_wanted) return;
      PhoneLog.add('own chat: $place trying again (try $_tries)');
      go();
    });
  }
}

abstract class _SocketReader extends _Reader {
  _SocketReader(super.chat, super.place, super.name);
  WebSocketChannel? _ws;
  StreamSubscription? _sub;

  Uri get url;
  void opened(WebSocketChannel ws) {}
  void frame(String text);

  @override
  void go() {
    _close();
    try {
      final ws = _ws = chat._socket(url);
      _sub = ws.stream.listen(
        (m) => frame('$m'),
        onError: (_) => _retry('lost the connection'),
        onDone: () => _retry('lost the connection'),
        cancelOnError: true,
      );
      opened(ws);
    } catch (e) {
      _retry("couldn't connect");
    }
  }

  void _close() {
    _sub?.cancel();
    _sub = null;
    _ws?.sink.close();
    _ws = null;
  }

  @override
  void stop() {
    super.stop();
    _close();
  }
}

// Twitch -----------------------------------------------------------------------------------------------------------

class _Twitch extends _SocketReader {
  _Twitch(OwnChat chat, String login) : super(chat, 'twitch', login);

  @override
  Future<int?> viewers() async => chat.twitchCount?.call(name);

  @override
  Uri get url => Uri.parse('wss://irc-ws.chat.twitch.tv:443');

  Timer? _quiet;
  DateTime _heard = DateTime.now();

  @override
  void opened(WebSocketChannel ws) {
    // Twitch says PING about every 5 minutes: nothing at all for 7 means the socket died without telling us (the
    // phone slept, Wi-Fi changed), so start again instead of waiting forever
    _heard = DateTime.now();
    _quiet?.cancel();
    _quiet = Timer.periodic(const Duration(minutes: 1), (_) {
      if (DateTime.now().difference(_heard) > const Duration(minutes: 7)) _retry('went quiet');
    });
    ws.sink.add('CAP REQ :twitch.tv/tags twitch.tv/commands');
    ws.sink.add('NICK justinfan${10000 + Random().nextInt(80000)}');
    ws.sink.add('JOIN #$name');
  }

  @override
  void stop() {
    _quiet?.cancel();
    super.stop();
  }

  @override
  void _retry(String why) {
    _quiet?.cancel();
    _close();
    super._retry(why);
  }

  @override
  void frame(String text) {
    _heard = DateTime.now();
    for (final raw in text.split('\r\n')) {
      if (raw.isEmpty) continue;
      if (raw.contains(' ROOMSTATE ')) {
        final room = _tags(raw)['room-id'] ?? '';
        if (room.isNotEmpty) chat.extras.want('twitch', room);
      }
      if (raw.startsWith('PING')) {
        _ws?.sink.add(raw.replaceFirst('PING', 'PONG'));
        continue;
      }
      final l = twitchLine(raw) ?? twitchEvent(raw);
      if (l != null) {
        _tries = 0;
        chat._add(l);
      } else if (raw.contains(' JOIN #') || raw.contains(' ROOMSTATE ')) {
        _tries = 0;
        chat._state('twitch', 'live');
      } else if (raw.contains(' CLEARMSG ')) {
        final id = _tags(raw)['target-msg-id'] ?? '';
        chat._remove('twitch', id);
      } else if (raw.contains(' CLEARCHAT ')) {
        chat._clear('twitch', _tags(raw)['target-user-id'] ?? '');
      }
    }
  }
}

Map<String, String> _tags(String raw) {
  if (!raw.startsWith('@')) return const {};
  final end = raw.indexOf(' ');
  return {
    for (final t in raw.substring(1, end < 0 ? raw.length : end).split(';'))
      if (t.contains('='))
        t.substring(0, t.indexOf('=')): t
            .substring(t.indexOf('=') + 1)
            .replaceAll(r'\s', ' ')
            .replaceAll(r'\:', ';')
            .replaceAll(r'\\', r'\'),
  };
}

/// One IRC line -> a chat line (PRIVMSG only), with Twitch's own emotes as pictures.
@visibleForTesting
ChatLine? twitchLine(String raw) {
  final tags = _tags(raw);
  final m = RegExp(r'(?:^@\S+ )?:(\w+)!\S+ PRIVMSG #\S+ :(.*)$').firstMatch(raw);
  if (m == null) return null;
  var text = m.group(2)!;
  var action = false;
  if (text.startsWith('\u0001ACTION ') && text.endsWith('\u0001')) {
    text = text.substring(8, text.length - 1);
    action = true;
  }
  final emotes = <(int, int, String)>[];
  for (final e in (tags['emotes'] ?? '').split('/')) {
    final at = e.indexOf(':');
    if (at <= 0) continue;
    final id = e.substring(0, at);
    for (final r in e.substring(at + 1).split(',')) {
      final se = r.split('-');
      final s = int.tryParse(se.first), end = se.length > 1 ? int.tryParse(se[1]) : null;
      if (s != null && end != null) emotes.add((s, end, twitchEmote.replaceAll('{id}', id)));
    }
  }
  final colour = tags['color'] ?? '';
  final bits = int.tryParse(tags['bits'] ?? '') ?? 0;
  return ChatLine(
    alert: bits > 0 ? 'cheer' : null,
    amount: bits.toDouble(),
    platform: 'twitch',
    id: tags['id'] ?? '',
    user: (tags['display-name'] ?? '').isNotEmpty ? tags['display-name']! : m.group(1)!,
    userId: tags['user-id'] ?? '',
    text: text,
    color: colour.isEmpty ? null : colourOf(colour),
    action: action,
    first: tags['first-msg'] == '1',
    parts: partsAt(text, emotes),
  );
}

/// A Twitch USERNOTICE (sub, resub, gifted subs, raid) -> an event line. Follows aren't in Twitch chat at all.
@visibleForTesting
ChatLine? twitchEvent(String raw) {
  final m = RegExp(r'^@\S+ :\S+ USERNOTICE #\S+(?: :(.*))?$').firstMatch(raw);
  if (m == null) return null;
  final tags = _tags(raw);
  final plan = tags['msg-param-sub-plan'] ?? '';
  final tier = switch (plan) {
    'Prime' => 'Prime',
    '2000' => '2',
    '3000' => '3',
    _ => plan.isEmpty ? '' : '1',
  };
  int number(String key) => int.tryParse(tags[key] ?? '') ?? 0;
  final (String alert, int amount) = switch (tags['msg-id']) {
    'sub' => ('sub', 0),
    'resub' => ('resub', number('msg-param-cumulative-months')),
    'submysterygift' => ('gift', number('msg-param-mass-gift-count')),
    // the single gifts that follow a mystery gift carry its id: the one "gifted 5" line is enough
    'subgift' when (tags['msg-param-community-gift-id'] ?? '').isNotEmpty => ('', 0),
    'subgift' => ('gift', 1),
    'raid' => ('raid', number('msg-param-viewerCount')),
    _ => ('', 0),
  };
  if (alert.isEmpty) return null;
  final name = (tags['display-name'] ?? '').isNotEmpty ? tags['display-name']! : (tags['login'] ?? '');
  return ChatLine(
    platform: 'twitch',
    id: tags['id'] ?? '',
    user: name,
    userId: tags['user-id'] ?? '',
    text: m.group(1) ?? '',
    alert: alert,
    amount: amount.toDouble(),
    tier: tier,
  );
}

// Kick -------------------------------------------------------------------------------------------------------------

class _Kick extends _SocketReader {
  _Kick(OwnChat chat, String slug) : super(chat, 'kick', slug);

  @override
  Future<int?> viewers() async {
    final c = chat._http()..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await c
          .getUrl(Uri.parse('$kickViewers?channel=${Uri.encodeQueryComponent(name)}'))
          .timeout(const Duration(seconds: 15));
      final res = await req.close().timeout(const Duration(seconds: 15));
      final text = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 15));
      if (res.statusCode != 200) return null;
      final n = (jsonDecode(text) as Map)['viewers'];
      return n is num ? n.toInt() : null;
    } catch (_) {
      return null;
    } finally {
      c.close(force: true);
    }
  }

  @override
  Uri get url => Uri.parse('$kickRelay?channel=${Uri.encodeQueryComponent(name)}');

  @override
  void frame(String text) {
    Map d;
    try {
      final j = jsonDecode(text);
      if (j is! Map) return;
      d = j;
    } catch (_) {
      return;
    }
    switch (d['type']) {
      case 'ready':
        _tries = 0;
        chat._state('kick', 'live');
      case 'error':
        chat._state('kick', 'offline: ${d['why'] ?? 'Kick said no'}');
      case 'event':
        final room = ((d['data'] as Map?)?['broadcaster'] as Map?)?['user_id'];
        if (room != null) chat.extras.want('kick', '$room');
        if (d['event'] == 'moderation.banned') {
          final user = ((d['data'] as Map?)?['banned_user'] as Map?)?['user_id'];
          if (user != null) chat._clear('kick', '$user');
          return;
        }
        final l = kickLine('${d['event']}', d['data'], '${d['id'] ?? ''}');
        if (l != null) chat._add(l);
    }
  }
}

/// A Kick chat webhook (via the relay) -> a chat line; "[emote:123:name]" becomes the picture.
@visibleForTesting
ChatLine? kickLine(String event, Object? data, [String relayId = '']) {
  if (data is! Map) return null;
  if (event != 'chat.message.sent') return kickEvent(event, data, relayId);
  final sender = data['sender'] as Map? ?? const {};
  final identity = sender['identity'] as Map? ?? const {};
  var out = '';
  final emotes = <(int, int, String)>[];
  var at = 0;
  final content = '${data['content'] ?? ''}';
  for (final m in RegExp(r'\[emote:(\d+):([^\]]*)\]').allMatches(content)) {
    out += content.substring(at, m.start);
    final word = m.group(2)!.isEmpty ? 'emote' : m.group(2)!;
    final start = out.runes.length;
    emotes.add((start, start + word.runes.length - 1, kickEmote.replaceAll('{id}', m.group(1)!)));
    out += word;
    at = m.end;
  }
  out += content.substring(at);
  final colour = '${identity['username_color'] ?? ''}';
  return ChatLine(
    platform: 'kick',
    id: '${data['message_id'] ?? ''}',
    user: '${sender['username'] ?? 'someone'}',
    userId: '${sender['user_id'] ?? ''}',
    text: out,
    color: RegExp(r'^#[0-9A-Fa-f]{6}$').hasMatch(colour) ? colourOf(colour) : null,
    parts: partsAt(out, emotes),
  );
}

/// A Kick event webhook (follow, sub, renewal, gifted subs, Kicks) -> an event line; null for anything else.
@visibleForTesting
ChatLine? kickEvent(String event, Map data, [String relayId = '']) {
  (String, String) who(Object? person) {
    if (person is! Map || person['is_anonymous'] == true) return ('', '');
    return ('${person['username'] ?? ''}', '${person['user_id'] ?? ''}');
  }

  ChatLine line(String alert, (String, String) person, {num amount = 0, String text = '', String reward = ''}) =>
      ChatLine(
        platform: 'kick',
        id: relayId.isNotEmpty ? relayId : '${data['id'] ?? data['message_id'] ?? ''}',
        user: person.$1,
        userId: person.$2,
        text: text,
        alert: alert,
        amount: amount.toDouble(),
        tier: alert == 'cheer' ? '' : '1',
        reward: reward,
      );
  switch (event) {
    case 'channel.followed':
      final p = who(data['follower']);
      return p.$1.isEmpty ? null : line('follow', p);
    case 'channel.subscription.new':
      return line('sub', who(data['subscriber']));
    case 'channel.subscription.renewal':
      return line('resub', who(data['subscriber']), amount: max(1, (data['duration'] as num?) ?? 0));
    case 'channel.subscription.gifts':
      return line('gift', who(data['gifter']), amount: max(1, (data['giftees'] as List?)?.length ?? 0));
    case 'kicks.gifted':
      final gift = data['gift'] is Map ? data['gift'] as Map : const {};
      final n = (gift['amount'] as num?) ?? 0;
      if (n <= 0) return null;
      return line(
        'cheer',
        who(data['sender']),
        amount: n,
        text: '${gift['message'] ?? ''}',
        reward: '${gift['name'] ?? ''}',
      );
  }
  return null;
}

/// '#RRGGBB' -> the colour ChatLine keeps.
Color? colourOf(String hex) {
  final v = int.tryParse(hex.replaceFirst('#', ''), radix: 16);
  return v == null ? null : Color(0xFF000000 | v);
}

// YouTube ----------------------------------------------------------------------------------------------------------

const youtubeApi = 'https://www.googleapis.com/youtube/v3';
const youtubeStream = 'https://youtube.googleapis.com/youtube/v3/liveChat/messages/stream';

/// The PC's pace (src/sprigcast/chat/youtube.py): a broadcast looked for every minute until one is live, looked for
/// again every 5 minutes; each stream YouTube ends after ~10 s; a quiet chat (3 streams without a line) waits 20 s.
const youtubeFindEvery = Duration(seconds: 60), youtubeRefind = Duration(minutes: 5);
const youtubeQuietAfter = 3;
const youtubeQuietPause = Duration(seconds: 20);

/// When YouTube's daily limit was used up: until its next day (midnight Pacific), shared by every reading.
DateTime? _youtubePausedUntil;

/// The next midnight in YouTube's time zone (US Pacific: -7 from the second Sunday of March to the first Sunday of
/// November, else -8), as a UTC time.
@visibleForTesting
DateTime nextYoutubeDay(DateTime now) {
  DateTime sunday(int year, int month, int nth) {
    var d = DateTime.utc(year, month, 1);
    while (d.weekday != DateTime.sunday) {
      d = d.add(const Duration(days: 1));
    }
    return d.add(Duration(days: 7 * (nth - 1)));
  }

  final u = now.toUtc();
  final summer =
      !u.isBefore(sunday(u.year, 3, 2).add(const Duration(hours: 10))) &&
      u.isBefore(sunday(u.year, 11, 1).add(const Duration(hours: 9)));
  final offset = Duration(hours: summer ? 7 : 8);
  final here = u.subtract(offset);
  return DateTime.utc(here.year, here.month, here.day + 1).add(offset);
}

/// The answers in a streamed JSON array ('[{...},{...}]' a piece at a time): the complete ones, and what is left.
@visibleForTesting
(List<Map>, String) youtubeObjects(String buffer) {
  final out = <Map>[];
  var start = -1, depth = 0, inString = false, escaped = false, used = 0;
  for (var i = 0; i < buffer.length; i++) {
    final c = buffer.codeUnitAt(i);
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (c == 0x5C) {
        escaped = true;
      } else if (c == 0x22) {
        inString = false;
      }
      continue;
    }
    if (c == 0x22) {
      inString = true;
    } else if (c == 0x7B) {
      if (depth == 0) start = i;
      depth++;
    } else if (c == 0x7D && depth > 0) {
      depth--;
      if (depth == 0 && start >= 0) {
        try {
          final v = jsonDecode(buffer.substring(start, i + 1));
          if (v is Map) out.add(v);
        } catch (_) {}
        used = i + 1;
        start = -1;
      }
    }
  }
  return (out, buffer.substring(depth == 0 ? buffer.length : used));
}

/// One liveChatMessage -> a chat line (text) or an event line (Super Chat, Super Sticker, member, milestone, gifted
/// memberships), as the PC's message_from_api / event_from_api read them; null for the rest.
@visibleForTesting
ChatLine? youtubeLine(Map item) {
  final snippet = (item['snippet'] as Map?) ?? const {};
  final who = (item['authorDetails'] as Map?) ?? const {};
  final id = '${item['id'] ?? ''}';
  var user = '${who['displayName'] ?? ''}'.replaceFirst('@', '');
  if (user.isEmpty) user = 'someone';
  final userId = '${who['channelId'] ?? snippet['authorChannelId'] ?? ''}';
  final badges = [
    if (who['isChatOwner'] == true) const ChatBadge('broadcaster', 'Broadcaster'),
    if (who['isChatModerator'] == true) const ChatBadge('moderator', 'Moderator'),
    if (who['isVerified'] == true) const ChatBadge('verified', 'Verified'),
    if (who['isChatSponsor'] == true) const ChatBadge('member', 'Member'),
  ];
  ChatLine event(String alert, {num amount = 0, String text = '', String money = ''}) => ChatLine(
    platform: 'youtube',
    id: id,
    user: user,
    userId: userId,
    text: text,
    alert: alert,
    amount: amount.toDouble(),
    tier: alert == 'cheer' ? '' : '1',
    money: money,
    badges: badges,
  );
  switch (snippet['type']) {
    case 'textMessageEvent':
      final text = '${(snippet['textMessageDetails'] as Map?)?['messageText'] ?? snippet['displayMessage'] ?? ''}';
      if (text.isEmpty) return null;
      return ChatLine(platform: 'youtube', id: id, user: user, userId: userId, text: text, badges: badges);
    case 'superChatEvent' || 'superStickerEvent':
      final d = (snippet['superChatDetails'] ?? snippet['superStickerDetails']) as Map? ?? const {};
      final micros = num.tryParse('${d['amountMicros'] ?? ''}') ?? 0;
      return event(
        'cheer',
        amount: max(1, (micros / 1000000).round()),
        text: '${d['userComment'] ?? ''}',
        money: '${d['amountDisplayString'] ?? ''}',
      );
    case 'newSponsorEvent':
      return event('sub');
    case 'memberMilestoneChatEvent':
      final d = (snippet['memberMilestoneChatDetails'] as Map?) ?? const {};
      return event(
        'resub',
        amount: max(1, int.tryParse('${d['memberMonth'] ?? ''}') ?? 1),
        text: '${d['userComment'] ?? ''}',
      );
    case 'membershipGiftingEvent':
      final d = (snippet['membershipGiftingDetails'] as Map?) ?? const {};
      return event('gift', amount: max(1, int.tryParse('${d['giftMembershipsCount'] ?? ''}') ?? 1));
  }
  return null;
}

class _YouTubeSaid implements Exception {
  _YouTubeSaid(this.status, this.body);
  final int status;
  final String body;
  bool get quota {
    final low = body.toLowerCase().replaceAll(' ', '');
    return low.contains('quotaexceeded') || low.contains('dailylimit');
  }

  bool get ended {
    final low = body.toLowerCase();
    return status == 404 || low.contains('livechatended') || low.contains('livechatnotfound');
  }
}

class _YouTube extends _Reader {
  _YouTube(OwnChat chat, this.token) : super(chat, 'youtube', 'mine');
  final YouTubeToken token;
  String _chatId = '', _video = '';
  String? _page;
  HttpClient? _open;
  int _run = 0; // a stop or a new start makes the running loop's turn stale
  DateTime _found = DateTime(2000);

  /// Units this stream used (for the log line at the end; never names or words).
  int units = 0;

  @override
  void go() {
    final run = ++_run;
    _loop(run);
  }

  bool _stale(int run) => !_wanted || run != _run;

  @override
  void stop() {
    super.stop();
    _run++;
    _open?.close(force: true);
    _open = null;
    if (units > 0) PhoneLog.add('own chat: youtube used about $units units of the daily limit');
    units = 0;
  }

  Future<Map> _get(String url, {bool fresh = false}) async {
    final access = await token(fresh: fresh);
    if (access == null) throw const _SignedOut();
    final c = chat._http()..connectionTimeout = const Duration(seconds: 15);
    try {
      final req = await c.getUrl(Uri.parse(url)).timeout(const Duration(seconds: 20));
      req.headers.set('Authorization', 'Bearer $access');
      final res = await req.close().timeout(const Duration(seconds: 20));
      final body = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 20));
      if (res.statusCode == 401 && !fresh) return await _get(url, fresh: true);
      if (res.statusCode >= 300) throw _YouTubeSaid(res.statusCode, body);
      return jsonDecode(body) as Map;
    } finally {
      c.close(force: true);
    }
  }

  /// The live broadcast's chat, or '' while none is live yet (liveBroadcasts.list, 1 unit).
  Future<(String, String)> _find() async {
    units += 1;
    final a = await _get(
      '${chat.youtubeApiAt}/liveBroadcasts?part=snippet&broadcastStatus=active&broadcastType=all&maxResults=4',
    );
    for (final item in ((a['items'] as List?) ?? const []).whereType<Map>()) {
      final chatId = '${(item['snippet'] as Map?)?['liveChatId'] ?? ''}';
      if (chatId.isNotEmpty && item['id'] != null) return ('${item['id']}', chatId);
    }
    return ('', '');
  }

  Future<void> _loop(int run) async {
    var quiet = 0;
    var fresh = false;
    while (!_stale(run)) {
      final until = _youtubePausedUntil;
      if (until != null && DateTime.now().isBefore(until)) {
        chat._state(
          'youtube',
          'offline: ${t("YouTube's daily limit is used up. YouTube chat is paused until {0}.", [_clock(until)])}',
        );
        await Future<void>.delayed(until.difference(DateTime.now()) + const Duration(seconds: 5));
        continue;
      }
      try {
        if (_chatId.isEmpty || DateTime.now().difference(_found) > youtubeRefind) {
          final (video, chatId) = await _find();
          if (_stale(run)) return;
          _found = DateTime.now();
          if (chatId != _chatId) {
            _chatId = chatId;
            _video = video;
            _page = null;
            fresh = false;
          }
          if (chatId.isEmpty) {
            chat._state('youtube', 'waiting: ${t('Waiting for YouTube to go live')}');
            await Future<void>.delayed(youtubeFindEvery);
            continue;
          }
        }
        final lines = await _stream(run, fresh);
        if (_stale(run)) return;
        _tries = 0;
        fresh = true; // the first stream is what the chat already held: shown, no alerts
        quiet = lines == 0 ? quiet + 1 : 0;
        if (quiet >= youtubeQuietAfter) await Future<void>.delayed(youtubeQuietPause);
      } on _SignedOut {
        if (_stale(run)) return;
        chat._state('youtube', 'offline: ${t('Sign in to {0} under Places first.', ['YouTube'])}');
        PhoneLog.add('own chat: youtube has no sign-in now');
        return;
      } on _YouTubeSaid catch (e) {
        if (_stale(run)) return;
        if (e.quota) {
          _youtubePausedUntil = nextYoutubeDay(DateTime.now());
          PhoneLog.add('own chat: youtube daily limit used up, paused until its next day (about $units units here)');
          continue;
        }
        if (e.ended) {
          PhoneLog.add('own chat: youtube chat ended or not found (${e.status}), looking again');
          _chatId = '';
          await Future<void>.delayed(youtubeFindEvery);
          continue;
        }
        if (e.status == 401 || e.status == 403) {
          chat._state('youtube', 'offline: ${t('Sign in to {0} under Places first.', ['YouTube'])}');
          PhoneLog.add('own chat: youtube turned the sign-in down (${e.status})');
          return;
        }
        await _pause(run, 'YouTube said ${e.status}');
      } catch (e) {
        if (_stale(run)) return;
        await _pause(run, 'lost the connection');
      }
    }
  }

  Future<void> _pause(int run, String why) async {
    final wait = _Reader.backoff[min(_tries, _Reader.backoff.length - 1)];
    _tries++;
    chat._state('youtube', 'offline: $why');
    PhoneLog.add('own chat: youtube $why, again in $wait s');
    await Future<void>.delayed(Duration(seconds: wait));
  }

  /// One streamList read (5 units; YouTube ends it after ~10 s): its lines go to the chat as they come.
  Future<int> _stream(int run, bool fresh) async {
    final q = {'liveChatId': _chatId, 'part': 'id,snippet,authorDetails', 'maxResults': '500', 'pageToken': ?_page};
    final url = Uri.parse(chat.youtubeStreamAt).replace(queryParameters: q);
    var access = await token();
    if (access == null) throw const _SignedOut();
    units += 5;
    var c = _open = chat._http()..connectionTimeout = const Duration(seconds: 15);
    try {
      var req = await c.getUrl(url).timeout(const Duration(seconds: 20));
      req.headers.set('Authorization', 'Bearer $access');
      var res = await req.close().timeout(const Duration(seconds: 20));
      if (res.statusCode == 401) {
        await res.drain<void>();
        access = await token(fresh: true);
        if (access == null) throw const _SignedOut();
        units += 5;
        req = await c.getUrl(url).timeout(const Duration(seconds: 20));
        req.headers.set('Authorization', 'Bearer $access');
        res = await req.close().timeout(const Duration(seconds: 20));
      }
      if (res.statusCode >= 300) {
        throw _YouTubeSaid(res.statusCode, await res.transform(utf8.decoder).join());
      }
      if (_state != 'live') {
        chat._state('youtube', 'live');
        PhoneLog.add('own chat: youtube reading its live chat (official API)');
      }
      var lines = 0, rest = '';
      var ended = false;
      await for (final piece in res.transform(utf8.decoder).timeout(const Duration(seconds: 40))) {
        if (_stale(run)) break;
        final (answers, left) = youtubeObjects(rest + piece);
        rest = left;
        for (final a in answers) {
          final items = ((a['items'] as List?) ?? const []).whereType<Map>().toList();
          lines += items.length;
          for (final item in items) {
            _handle(item, fresh);
          }
          final next = '${a['nextPageToken'] ?? ''}';
          if (next.isNotEmpty) _page = next;
          if (a['offlineAt'] != null) ended = true;
        }
      }
      if (ended) throw _YouTubeSaid(404, 'liveChatEnded');
      return lines;
    } finally {
      c.close(force: true);
      if (identical(_open, c)) _open = null;
    }
  }

  String get _state => chat.reading['youtube'] ?? '';

  void _handle(Map item, bool fresh) {
    final snippet = (item['snippet'] as Map?) ?? const {};
    switch (snippet['type']) {
      case 'messageDeletedEvent':
        chat._remove('youtube', '${(snippet['messageDeletedDetails'] as Map?)?['deletedMessageId'] ?? ''}');
        return;
      case 'userBannedEvent':
        final banned = ((snippet['userBannedDetails'] as Map?)?['bannedUserDetails'] as Map?)?['channelId'];
        if (banned != null) chat._clear('youtube', '$banned');
        return;
    }
    final l = youtubeLine(item);
    if (l == null) return;
    // the first stream is what the chat already held: its old Super Chats and members aren't fresh alerts
    if (!fresh && l.alert != null) return;
    chat._add(l);
  }

  /// Watching now on the broadcast (videos.list, 1 unit), about once a minute while the app is on screen.
  @override
  Future<int?> viewers() async {
    if (_video.isEmpty) return null;
    try {
      units += 1;
      final a = await _get(
        '${chat.youtubeApiAt}/videos?part=liveStreamingDetails&id=${Uri.encodeQueryComponent(_video)}',
      );
      final items = (a['items'] as List?) ?? const [];
      if (items.isEmpty) return null;
      return int.tryParse('${((items.first as Map)['liveStreamingDetails'] as Map?)?['concurrentViewers'] ?? ''}');
    } catch (_) {
      return null;
    }
  }
}

class _SignedOut implements Exception {
  const _SignedOut();
}

/// 2:00 AM in English, 02:00 elsewhere (Spanish and French write the 24-hour clock).
String _clock(DateTime at) {
  final l = at.toLocal();
  if (appLang.value != 'en') return '${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
  final h = l.hour % 12 == 0 ? 12 : l.hour % 12;
  return '$h:${l.minute.toString().padLeft(2, '0')} ${l.hour < 12 ? 'AM' : 'PM'}';
}
