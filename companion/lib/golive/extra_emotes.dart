// The emotes chat add-ons bring (7TV, BetterTTV, FrankerFaceZ) and Twitch cheer pictures, for the phone's own chat
// reading (Go Live On Phone). The same lists and order as the PC's chat/extra_emotes.py: a channel's own emote wins
// over a global one with the same name, and 7TV over BetterTTV over FrankerFaceZ. Pictures are WebP/GIF and play
// as they are (Flutter animates both).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../api/model.dart' show ChatPart;
import '../log.dart';
import '../i18n.dart';

class Emote {
  const Emote(this.url, [this.ratio = 1]);
  final String url;
  final double ratio; // width / height (many 7TV emotes are wide)
}

double _ratio(Object? w, Object? h) {
  final a = (w is num) ? w.toDouble() : double.tryParse('$w');
  final b = (h is num) ? h.toDouble() : double.tryParse('$h');
  if (a == null || b == null || b == 0) return 1;
  return (a / b).clamp(0.5, 4.0);
}

const _seventvGlobal = 'https://7tv.io/v3/emote-sets/global';
const _seventvChannel = 'https://7tv.io/v3/users/{platform}/{room}';
const _bttvGlobal = 'https://api.betterttv.net/3/cached/emotes/global';
const _bttvChannel = 'https://api.betterttv.net/3/cached/users/twitch/{room}';
const _ffzGlobal = 'https://api.frankerfacez.com/v1/set/global';
const _ffzChannel = 'https://api.frankerfacez.com/v1/room/id/{room}';

/// A 7TV emote set (or a user with one) -> name -> Emote.
@visibleForTesting
Map<String, Emote> parse7tv(Object? data) {
  if (data is Map && data['emote_set'] is Map) data = data['emote_set'];
  final found = <String, Emote>{};
  for (final e in (data is Map ? data['emotes'] as List? ?? const [] : const []).whereType<Map>()) {
    final name = '${e['name'] ?? ''}';
    final host = (e['data'] as Map?)?['host'] as Map?;
    var base = '${host?['url'] ?? ''}';
    if (base.startsWith('//')) base = 'https:$base';
    if (name.isEmpty || !base.startsWith('https://cdn.7tv.app/')) continue;
    final files = (host?['files'] as List? ?? const []).whereType<Map>();
    final two = files.where((f) => f['name'] == '2x.webp').firstOrNull ?? files.firstOrNull ?? const {};
    found[name] = Emote('$base/2x.webp', _ratio(two['width'], two['height']));
  }
  return found;
}

/// BetterTTV's global list (a bare list) or a channel's (channelEmotes + sharedEmotes).
@visibleForTesting
Map<String, Emote> parseBttv(Object? data) {
  final list = data is Map
      ? [...(data['channelEmotes'] as List? ?? const []), ...(data['sharedEmotes'] as List? ?? const [])]
      : data is List
      ? data
      : const [];
  final found = <String, Emote>{};
  for (final e in list.whereType<Map>()) {
    if (e['modifier'] == true) continue; // "w!" and friends change the emote before them: left as words
    final name = '${e['code'] ?? ''}';
    final id = '${e['id'] ?? ''}';
    if (name.isEmpty || !RegExp(r'^[A-Za-z0-9_-]{1,64}$').hasMatch(id)) continue;
    found[name] = Emote('https://cdn.betterttv.net/emote/$id/2x', _ratio(e['width'] ?? 1, e['height'] ?? 1));
  }
  return found;
}

/// FrankerFaceZ sets -> name -> Emote: the global answer's default_sets, or a room's own set.
@visibleForTesting
Map<String, Emote> parseFfz(Object? data) {
  if (data is! Map || data['sets'] is! Map) return const {};
  var only = (data['default_sets'] as List?)?.map((v) => '$v').toSet();
  if (only == null && data['room'] is Map) only = {'${(data['room'] as Map)['set']}'};
  final found = <String, Emote>{};
  for (final MapEntry(:key, :value) in (data['sets'] as Map).entries) {
    if (only != null && !only.contains('$key')) continue;
    for (final e in (value is Map ? value['emoticons'] as List? ?? const [] : const []).whereType<Map>()) {
      if (e['modifier'] == true) continue;
      final moving = e['animated'] is Map ? e['animated'] as Map : const {};
      final urls = e['urls'] is Map ? e['urls'] as Map : const {};
      var url = '${moving['2'] ?? moving['1'] ?? urls['2'] ?? urls['1'] ?? ''}';
      if (url.startsWith('//')) url = 'https:$url';
      final name = '${e['name'] ?? ''}';
      if (name.isEmpty || !url.startsWith('https://cdn.frankerfacez.com/')) continue;
      found[name] = Emote(url, _ratio(e['width'], e['height']));
    }
  }
  return found;
}

/// Twitch's cheer prefixes (lower case) that have pictures at the public cheer address.
const cheerPrefixes = {
  'cheer', 'doodlecheer', 'biblethump', 'cheerwhal', 'corgo', 'uni', 'showlove', 'party', 'seemsgood', 'pride', //
  'kappa', 'frankerz', 'heyguys', 'dansgame', 'elegiggle', 'trihard', 'kreygasm', '4head', 'swiftrage', //
  'notlikethis', 'failfish', 'vohiyo', 'pjsalt', 'mrdestructoid', 'bday', 'ripcheer', 'shamrock', 'scoops', //
  'streamlabs', 'muxy', 'holidaycheer', 'goal', 'anon', 'charity',
};

/// "Cheer100" -> its animated picture (the biggest tier at or under the amount), else null.
@visibleForTesting
String? cheerPicture(String word) {
  final m = RegExp(r'^([A-Za-z0-9]*?[A-Za-z])(\d+)$').firstMatch(word);
  if (m == null || !cheerPrefixes.contains(m.group(1)!.toLowerCase())) return null;
  final n = int.parse(m.group(2)!);
  if (n <= 0) return null;
  final tier = [10000, 5000, 1000, 100, 1].firstWhere((t) => n >= t);
  return 'https://d3aqoihi2n8ty8.cloudfront.net/actions/${m.group(1)!.toLowerCase()}/dark/animated/$tier/2.gif';
}

/// [parts] (or [text] when it has none) with whole words that are extra emotes (and, with [bits], cheers) as
/// pictures. Emotes the platform already marked stay as they are.
List<ChatPart> withExtras(String text, List<ChatPart> parts, Map<String, Emote> extra, {bool bits = false}) {
  if (extra.isEmpty && !bits) return parts;
  final pieces = parts.isEmpty ? [ChatPart.words(text)] : parts;
  final out = <ChatPart>[];
  var changed = false;
  var words = '';
  void flush() {
    if (words.isNotEmpty) out.add(ChatPart.words(words));
    words = '';
  }

  for (final p in pieces) {
    if (p.isEmote) {
      flush();
      out.add(p);
      continue;
    }
    for (final w in p.text.split(RegExp(r'(?<= )|(?= )'))) {
      final e = extra[w];
      final cheer = bits && e == null ? cheerPicture(w) : null;
      if (e != null) {
        flush();
        out.add(ChatPart.emote(w, e.url, 28 * e.ratio, 28));
        changed = true;
      } else if (cheer != null) {
        flush();
        out.add(ChatPart.emote(w, cheer, 28, 28));
        words = RegExp(r'\d+$').firstMatch(w)!.group(0)!; // the amount beside the picture, like Twitch shows it
        changed = true;
      } else {
        words += w;
      }
    }
  }
  flush();
  return changed ? out : parts;
}

/// Loads each chat's lists once (again after 10 minutes on a failure) and keeps them by platform.
class ExtraEmotes {
  ExtraEmotes({Future<Object?> Function(String url)? fetch}) : _fetch = fetch ?? _get;
  final Future<Object?> Function(String url) _fetch;

  /// How long to wait before a failed list is fetched once more.
  static Duration retryAfter = const Duration(seconds: 3);
  final _sets = <String, Map<String, Emote>>{}; // platform -> name -> Emote
  final _rooms = <String, String>{};
  final _tried = <String, DateTime>{};

  Map<String, Emote> of(String platform) => _sets[platform] ?? const {};

  /// [platform]'s chat is [room] (its id there; '' while unknown: the global lists only).
  Future<void> want(String platform, [String room = '']) async {
    final key = '$platform/$room';
    final last = _tried[key];
    if (_rooms[platform] == room && last != null && DateTime.now().difference(last) < const Duration(minutes: 10)) {
      return;
    }
    _rooms[platform] = room;
    _tried[key] = DateTime.now();
    final ok = RegExp(r'^[A-Za-z0-9_-]{1,64}$').hasMatch(room);
    final lists = <(String, Map<String, Emote> Function(Object?), String)>[
      if (platform == 'twitch') ...[(t('FFZ'), parseFfz, _ffzGlobal), (t('BTTV'), parseBttv, _bttvGlobal)],
      (t('7TV'), parse7tv, _seventvGlobal),
      if (ok && platform == 'twitch') ...[
        (t('FFZ channel'), parseFfz, _ffzChannel.replaceAll('{room}', room)),
        (t('BTTV channel'), parseBttv, _bttvChannel.replaceAll('{room}', room)),
      ],
      if (ok)
        (t('7TV channel'), parse7tv, _seventvChannel.replaceAll('{platform}', platform).replaceAll('{room}', room)),
    ];
    final all = <String, Emote>{};
    final counts = <String>[];
    for (final (what, parse, url) in lists) {
      try {
        Object? got;
        try {
          got = await _fetch(url);
        } catch (_) {
          // one more try a moment later (S25/iPhone 2026-12-11: FFZ failed right after coming back to the app,
          // before the network was up again)
          await Future<void>.delayed(retryAfter);
          got = await _fetch(url);
        }
        final found = parse(got);
        all.addAll(found); // later lists win
        counts.add('$what ${found.length}');
      } catch (_) {
        counts.add('$what failed');
        _tried[key] = DateTime.now().subtract(const Duration(minutes: 9)); // try again in a minute
      }
    }
    if (_rooms[platform] != room) return; // a newer room came while these loaded
    _sets[platform] = all;
    PhoneLog.add('own chat: $platform extra emotes ${all.length} (${counts.join(', ')})');
  }

  static Future<Object?> _get(String url) async {
    final c = HttpClient()..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await c.getUrl(Uri.parse(url)).timeout(const Duration(seconds: 15));
      req.headers.set('Accept', 'application/json');
      final res = await req.close().timeout(const Duration(seconds: 20));
      final text = await res.transform(utf8.decoder).join().timeout(const Duration(seconds: 20));
      if (res.statusCode == 404) return null; // that chat has no list there
      if (res.statusCode >= 300) throw HttpException('${res.statusCode}');
      return jsonDecode(text);
    } finally {
      c.close(force: true);
    }
  }
}
