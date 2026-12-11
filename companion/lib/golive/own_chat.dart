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
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../api/model.dart' show ChatLine, ChatPart;
import '../log.dart';

const twitchEmote = 'https://static-cdn.jtvnw.net/emoticons/v2/{id}/default/dark/2.0';
const kickEmote = 'https://files.kick.com/emotes/{id}/fullsize';
const kickRelay = 'wss://kickchat.slothbloom.com/v1/chat';
const youtubeBase = 'https://www.youtube.com';
const _agent =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36';

typedef OpenSocket = WebSocketChannel Function(Uri url);

/// The app's one phone-stream chat (read only while a Go Live On Phone stream is live).
final ownChat = OwnChat();

/// The chat of a phone-only stream: Twitch, Kick and YouTube lines in one list, newest last.
class OwnChat extends ChangeNotifier {
  OwnChat({OpenSocket? socket, HttpClient Function()? http})
    : _socket = socket ?? ((u) => IOWebSocketChannel.connect(u, pingInterval: const Duration(minutes: 4))),
      _http = http ?? HttpClient.new;

  final OpenSocket _socket;
  final HttpClient Function() _http;
  final List<ChatLine> lines = [];
  static const keep = 100;

  /// Each place's state for the status line, in chat.recent's words (live, connecting, waiting: why, offline: why).
  final Map<String, String> reading = {};
  final List<_Reader> _readers = [];
  bool get on => _readers.isNotEmpty;

  /// Messages per place since the last minute's log line (counts only, never names or words).
  final Map<String, int> _count = {};
  Timer? _minute;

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
    }
    if (_readers.isNotEmpty) {
      PhoneLog.add('own chat: reading ${_readers.map((r) => r.place).join(', ')}');
      _count.clear();
      _minute = Timer.periodic(const Duration(minutes: 1), (_) {
        PhoneLog.add('own chat: last minute ${_readers.map((r) => '${r.place} ${_count[r.place] ?? 0}').join(', ')}');
        _count.clear();
      });
    }
    notifyListeners();
  }

  void stop() {
    _minute?.cancel();
    _minute = null;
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
    notifyListeners();
  }

  void _add(ChatLine l) {
    if (l.id.isNotEmpty && lines.any((o) => o.platform == l.platform && o.id == l.id)) return;
    lines.add(l);
    _count[l.platform] = (_count[l.platform] ?? 0) + 1;
    if (lines.length > keep) lines.removeRange(0, lines.length - keep);
    notifyListeners();
  }

  void _remove(String place, String id) {
    lines.removeWhere((o) => o.platform == place && o.id == id);
    notifyListeners();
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
  final OwnChat chat;
  final String place, name;
  bool _wanted = true;
  int _tries = 0;
  Timer? _timer;
  static const backoff = [5, 15, 30, 60, 120, 300];

  void go();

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
    _timer = Timer(Duration(seconds: wait), () {
      if (_wanted) go();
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
  Uri get url => Uri.parse('wss://irc-ws.chat.twitch.tv:443');

  @override
  void opened(WebSocketChannel ws) {
    ws.sink.add('CAP REQ :twitch.tv/tags twitch.tv/commands');
    ws.sink.add('NICK justinfan${10000 + Random().nextInt(80000)}');
    ws.sink.add('JOIN #$name');
  }

  @override
  void frame(String text) {
    for (final raw in text.split('\r\n')) {
      if (raw.isEmpty) continue;
      if (raw.startsWith('PING')) {
        _ws?.sink.add(raw.replaceFirst('PING', 'PONG'));
        continue;
      }
      final l = twitchLine(raw);
      if (l != null) {
        _tries = 0;
        chat._add(l);
      } else if (raw.contains(' JOIN #') || raw.contains(' ROOMSTATE ')) {
        _tries = 0;
        chat._state('twitch', 'live');
      } else if (raw.contains(' CLEARMSG ')) {
        final id = _tags(raw)['target-msg-id'] ?? '';
        chat._remove('twitch', id);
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
  return ChatLine(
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

// Kick -------------------------------------------------------------------------------------------------------------

class _Kick extends _SocketReader {
  _Kick(OwnChat chat, String slug) : super(chat, 'kick', slug);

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
        final l = kickLine('${d['event']}', d['data']);
        if (l != null) chat._add(l);
    }
  }
}

/// A Kick chat webhook (via the relay) -> a chat line; "[emote:123:name]" becomes the picture.
@visibleForTesting
ChatLine? kickLine(String event, Object? data) {
  if (event != 'chat.message.sent' || data is! Map) return null;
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
    final body = item?['liveChatTextMessageRenderer'] ?? item?['liveChatPaidMessageRenderer'];
    if (body is! Map) continue;
    var text = '';
    final emotes = <(int, int, String)>[];
    for (final run in ((body['message'] as Map?)?['runs'] as List? ?? const []).whereType<Map>()) {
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
    final paid = body['purchaseAmountText'];
    final money = paid is Map ? '${paid['simpleText'] ?? ''}' : '';
    final author = body['authorName'];
    final user = (author is Map ? '${author['simpleText'] ?? ''}' : '').replaceFirst('@', '');
    if (text.isEmpty && money.isEmpty) continue;
    lines.add(
      ChatLine(
        platform: 'youtube',
        id: '${body['id'] ?? ''}',
        user: user.isEmpty ? 'someone' : user,
        userId: '${body['authorExternalChannelId'] ?? ''}',
        text: money.isEmpty ? text : '$user sent $money${text.isEmpty ? '' : ': $text'}',
        notice: money.isNotEmpty,
        parts: money.isEmpty ? partsAt(text, emotes) : const [],
      ),
    );
  }
  return (lines, next, min(10, max(2, wait.round())));
}
