// Go Live On Phone with no PC linked: the phone reads the chat itself, the same three ways SprigCast does on the PC
// (src/sprigcast/chat/twitch.py, kick.py, youtube.py), so a phone-only stream still has chat (user 2026-12-10).
// Nobody signs in for reading:
// - Twitch: IRC over a WebSocket as Twitch's read-only guest (justinfan), tags for colours and emotes.
// - Kick: SprigCast's own Kick relay (kickchat.slothbloom.com), like the PC; the phone never talks to kick.com.
// - YouTube: the channel's /live page -> the stream's pop-out chat -> get_live_chat, again and again.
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

import '../api/model.dart' show ChatLine, ChatPart;
import '../log.dart';
import 'extra_emotes.dart';

const twitchEmote = 'https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0';
const kickEmote = 'https://files.kick.com/emotes/{id}/fullsize';
const kickRelay = 'wss://kickchat.slothbloom.com/v1/chat';

/// Kick's watching-now count, from the same Worker (it holds SprigCast's Kick app sign-in).
const kickViewers = 'https://kickchat.slothbloom.com/v1/viewers';
const youtubeBase = 'https://www.youtube.com';
const _agent =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36';

typedef OpenSocket = WebSocketChannel Function(Uri url);

/// The app's one phone-stream chat (read only while a Go Live On Phone stream is live).
final ownChat = OwnChat();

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

  /// Read these places ({'twitch': login, 'kick': slug, 'youtube': 'channel/UC…' or '@handle'}).
  void start(Map<String, String> names) {
    stop();
    for (final e in names.entries) {
      if (e.value.trim().isEmpty) continue;
      final r = switch (e.key) {
        'twitch' => _Twitch(this, e.value.trim().toLowerCase().replaceFirst('#', '')),
        'kick' => _Kick(this, e.value.trim().toLowerCase()),
        'youtube' => _YouTube(this, e.value.trim()),
        _ => null,
      };
      if (r == null) continue;
      _readers.add(r);
      reading[e.key] = 'connecting';
      r.go();
      extras.want(e.key); // the global lists now; a channel's own once its id shows up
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

class _YouTube extends _Reader {
  _YouTube(OwnChat chat, String channel) : super(chat, 'youtube', channel);
  String _key = '', _version = '2.20251101.00.00';
  String? _continuation, _video;
  final _seen = <String>[];

  @override
  void go() => _find();

  /// The stream's own "watching now" (the count YouTube shows under a live video).
  @override
  Future<int?> viewers() async {
    final video = _video;
    if (video == null || _key.isEmpty) return null;
    final text = await _get(
      '$youtubeBase/youtubei/v1/updated_metadata?key=$_key&prettyPrint=false',
      json: {
        'context': {
          'client': {'clientName': 'WEB', 'clientVersion': _version, 'hl': 'en'},
        },
        'videoId': video,
      },
    );
    return text == null ? null : youtubeWatching(text);
  }

  Future<String?> _get(String url, {Object? json}) async {
    final c = chat._http()..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await c.openUrl(json == null ? 'GET' : 'POST', Uri.parse(url)).timeout(const Duration(seconds: 15));
      req.headers
        ..set('User-Agent', _agent)
        ..set('Accept-Language', 'en-US,en;q=0.9')
        ..set('Cookie', 'CONSENT=YES+1; SOCS=CAI');
      if (json != null) {
        final body = utf8.encode(jsonEncode(json));
        req.headers.contentType = ContentType.json;
        req.contentLength = body.length;
        req.add(body);
      }
      final res = await req.close().timeout(const Duration(seconds: 20));
      final text = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 20));
      return res.statusCode < 300 ? text : null;
    } catch (_) {
      return null;
    } finally {
      c.close(force: true);
    }
  }

  void _later(int seconds, void Function() next) {
    _timer?.cancel();
    _timer = Timer(Duration(seconds: seconds), () {
      if (_wanted) next();
    });
  }

  Future<void> _find() async {
    final handle = name.startsWith('@') || name.startsWith('channel/') ? name : 'channel/$name';
    final page = await _get('$youtubeBase/$handle/live');
    if (!_wanted) return;
    if (page == null) return _retry("couldn't reach YouTube");
    _video = youtubeVideo(page);
    if (_video == null) {
      chat._state('youtube', 'waiting: not live yet');
      return _later(20, _find); // a phone stream just started: look often
    }
    final pop = await _get('$youtubeBase/live_chat?is_popout=1&v=$_video');
    if (!_wanted) return;
    if (pop == null) return _retry("couldn't open the chat");
    _key = RegExp(r'"INNERTUBE_API_KEY"\s*:\s*"([^"]+)"').firstMatch(pop)?.group(1) ?? '';
    _version = RegExp(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"]+)"').firstMatch(pop)?.group(1) ?? _version;
    _continuation = youtubeFirstContinuation(pop);
    if (_continuation == null) {
      chat._state('youtube', 'waiting: no live chat on this stream');
      return _later(60, _find);
    }
    _tries = 0;
    chat._state('youtube', 'live');
    _later(2, _poll);
  }

  Future<void> _poll() async {
    final url = '$youtubeBase/youtubei/v1/live_chat/get_live_chat?prettyPrint=false${_key.isEmpty ? '' : '&key=$_key'}';
    final text = await _get(
      url,
      json: {
        'context': {
          'client': {'clientName': 'WEB', 'clientVersion': _version, 'hl': 'en'},
        },
        'continuation': _continuation,
      },
    );
    if (!_wanted) return;
    if (text == null) {
      if (_tries > 3) return _retry('lost the chat'); // start over at the stream's page
      _tries++;
      return _later(5, _poll);
    }
    final (lines, next, wait) = youtubeChat(text);
    for (final l in lines) {
      if (_seen.contains(l.id)) continue;
      _seen.add(l.id);
      if (_seen.length > 500) _seen.removeAt(0);
      chat._add(l);
    }
    final (gone, banned) = youtubeRemoved(text);
    for (final id in gone) {
      chat._remove('youtube', id);
    }
    for (final user in banned) {
      chat._clear('youtube', user);
    }
    if (next == null) {
      chat._state('youtube', 'waiting: stream ended');
      return _later(60, _find);
    }
    _continuation = next;
    _tries = 0;
    _later(wait, _poll);
  }

  @override
  void _retry(String why) {
    _video = null;
    _timer?.cancel();
    super._retry(why);
  }
}

/// The live (or waiting) stream's video id from a channel's /live page, or null when it isn't live.
@visibleForTesting
String? youtubeVideo(String page) {
  const id = r'([A-Za-z0-9_-]{11})';
  final c = RegExp('<link rel="canonical" href="https://www\\.youtube\\.com/watch\\?v=$id"').firstMatch(page);
  if (c != null) return c.group(1);
  final at = page.indexOf('"currentVideoEndpoint"');
  if (at >= 0) {
    final w = RegExp('"watchEndpoint":\\{"videoId":"$id"').firstMatch(page.substring(at, min(page.length, at + 1500)));
    if (w != null) return w.group(1);
  }
  return RegExp('"liveStreamabilityRenderer":\\{"videoId":"$id"').firstMatch(page)?.group(1);
}

/// The pop-out chat page's first continuation, the "Live chat" view (every message) when it's there.
@visibleForTesting
String? youtubeFirstContinuation(String page) {
  final all = RegExp(r'"reloadContinuationData":\{"continuation":"([^"]{20,})"').allMatches(page).toList();
  if (all.isNotEmpty) return all.last.group(1); // the menu lists Top chat first, Live chat last
  return RegExp(r'"continuation"\s*:\s*"([^"]{20,})"').firstMatch(page)?.group(1);
}

/// get_live_chat's answer -> (new lines, the next continuation or null when chat ended, seconds to wait).
@visibleForTesting
(List<ChatLine>, String?, int) youtubeChat(String body) {
  Map data;
  try {
    final d = jsonDecode(body);
    data = d is Map ? d : const {};
  } catch (_) {
    return (const [], null, 5);
  }
  final chat = (data['continuationContents'] as Map?)?['liveChatContinuation'] as Map? ?? const {};
  String? next;
  var wait = 5.0;
  for (final c in (chat['continuations'] as List? ?? const []).whereType<Map>()) {
    for (final kind in const ['invalidationContinuationData', 'timedContinuationData', 'reloadContinuationData']) {
      final d = c[kind];
      if (d is Map && d['continuation'] is String) {
        next ??= d['continuation'] as String;
        wait = ((d['timeoutMs'] as num?) ?? 5000) / 1000;
      }
    }
  }
  final lines = <ChatLine>[];
  for (final a in (chat['actions'] as List? ?? const []).whereType<Map>()) {
    final item = (a['addChatItemAction'] as Map?)?['item'] as Map?;
    if (item == null) continue;
    final event = youtubeEvent(item);
    if (event != null) {
      lines.add(event);
      continue;
    }
    final body = item['liveChatTextMessageRenderer'];
    if (body is! Map) continue;
    final (text, emotes) = _youtubeRuns(body['message']);
    final user = _simple(body['authorName']).replaceFirst('@', '');
    if (text.isEmpty) continue;
    lines.add(
      ChatLine(
        platform: 'youtube',
        id: '${body['id'] ?? ''}',
        user: user.isEmpty ? 'someone' : user,
        userId: '${body['authorExternalChannelId'] ?? ''}',
        text: text,
        parts: partsAt(text, emotes),
      ),
    );
  }
  return (lines, next, min(10, max(2, wait.round())));
}

/// get_live_chat's answer -> the ids of lines taken down, and the channels whose lines all go (as the PC reads them).
@visibleForTesting
(List<String>, List<String>) youtubeRemoved(String body) {
  final ids = <String>[], users = <String>[];
  try {
    final chat = ((jsonDecode(body) as Map)['continuationContents'] as Map?)?['liveChatContinuation'] as Map?;
    for (final a in (chat?['actions'] as List? ?? const []).whereType<Map>()) {
      if ((a['markChatItemAsDeletedAction'] as Map?)?['targetItemId'] case final String id) ids.add(id);
      if ((a['markChatItemsByAuthorAsDeletedAction'] as Map?)?['externalChannelId'] case final String user) {
        if (user.isNotEmpty) users.add(user);
      }
    }
  } catch (_) {}
  return (ids, users);
}

/// A message's runs -> its words, and where custom emotes sit (start, end, url) in code points.
(String, List<(int, int, String)>) _youtubeRuns(Object? message) {
  var text = '';
  final emotes = <(int, int, String)>[];
  final runs = message is Map ? message['runs'] as List? ?? const [] : const [];
  for (final run in runs.whereType<Map>()) {
    if (run['text'] is String) {
      text += run['text'] as String;
      continue;
    }
    final emoji = run['emoji'];
    if (emoji is! Map) continue;
    if (emoji['isCustomEmoji'] == true) {
      final word = ((emoji['shortcuts'] as List?)?.firstOrNull ?? ':emoji:').toString();
      final thumbs = (emoji['image'] as Map?)?['thumbnails'] as List? ?? const [];
      final url = thumbs.isEmpty ? '' : '${(thumbs.first as Map?)?['url'] ?? ''}';
      if (url.isNotEmpty) {
        final s = text.runes.length;
        emotes.add((s, s + word.runes.length - 1, url));
      }
      text += word;
    } else {
      text += '${emoji['emojiId'] ?? ''}'; // a normal emoji is just the character
    }
  }
  return (text, emotes);
}

/// {"simpleText": ...} or {"runs": [...]} -> plain words.
String _simple(Object? v) {
  if (v is! Map) return '';
  if (v['simpleText'] is String) return v['simpleText'] as String;
  return [for (final r in (v['runs'] as List? ?? const []).whereType<Map>()) '${r['text'] ?? ''}'].join();
}

/// A chat item that is a stream event (new member, member milestone, gifted memberships, Super Chat, Super Sticker)
/// -> an event line; null for plain chat. Same reading as the PC's chat/youtube.py event_from_item.
@visibleForTesting
ChatLine? youtubeEvent(Map item) {
  for (final MapEntry(:key, :value) in item.entries) {
    if (value is! Map || value['id'] == null) continue;
    final body = value;
    final user = _simple(body['authorName']).replaceFirst('@', '');
    ChatLine line(String alert, {String who = '', num amount = 0, String text = '', String money = ''}) => ChatLine(
      platform: 'youtube',
      id: '${body['id']}',
      user: who.isNotEmpty ? who : user,
      userId: '${body['authorExternalChannelId'] ?? ''}',
      text: text,
      alert: alert,
      amount: amount.toDouble(),
      tier: alert == 'cheer' ? '' : '1',
      money: money,
    );
    num numberIn(String words) =>
        num.tryParse(RegExp(r'[\d,]+(?:\.\d+)?').firstMatch(words)?.group(0)?.replaceAll(',', '') ?? '') ?? 0;
    switch (key) {
      case 'liveChatMembershipItemRenderer':
        final milestone = _simple(body['headerPrimaryText']); // "Member for 6 months"
        final (message, _) = _youtubeRuns(body['message']);
        if (milestone.isEmpty) return line('sub', text: message);
        final months = numberIn(milestone).round() * (milestone.toLowerCase().contains('year') ? 12 : 1);
        return line('resub', amount: max(1, months), text: message);
      case 'liveChatSponsorshipsGiftPurchaseAnnouncementRenderer':
        final header = ((body['header'] as Map?)?['liveChatSponsorshipsHeaderRenderer'] as Map?) ?? const {};
        final gifter = _simple(header['authorName']).replaceFirst('@', '');
        return line('gift', who: gifter, amount: max(1, numberIn(_simple(header['primaryText'])).round()));
      case 'liveChatPaidMessageRenderer' || 'liveChatPaidStickerRenderer':
        final money = _simple(body['purchaseAmountText']);
        final (message, _) = _youtubeRuns(body['message']);
        return line('cheer', amount: max(1, numberIn(money).floor()), text: message, money: money);
    }
  }
  return null;
}

/// "watching now" from YouTube's updated metadata: the plain number when it gives one, else the words' digits.
@visibleForTesting
int? youtubeWatching(String text) {
  final plain = RegExp(r'"originalViewCount"\s*:\s*"(\d+)"').firstMatch(text)?.group(1);
  if (plain != null) return int.tryParse(plain);
  final words = RegExp(r'"text"\s*:\s*"([\d,.\s]+)"\s*\}\s*,\s*\{\s*"text"\s*:\s*"\s*watching').firstMatch(text);
  final digits = words?.group(1)?.replaceAll(RegExp(r'[^0-9]'), '');
  return digits == null || digits.isEmpty ? null : int.tryParse(digits);
}
