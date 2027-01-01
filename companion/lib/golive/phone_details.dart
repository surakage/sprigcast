// Stream Details for Go Live On Phone (user 2026-12-11): the step between Next and the Ready Check. It answers the
// same three asks the linked PC answers for the Live tab's sheet (details.get / details.set / details.categories,
// ui/details_sheet.dart), but with the phone's own kept sign-ins, so the one sheet serves both:
// - Twitch: helix channels (title, category, tags), with channel:manage:broadcast from Sign In and Get My Key.
// - Kick: public/v1/channels (stream_title, category_id), with channel:write. Offline, Kick sends neither back, so the
//   last ones are filled in (GoSetup.kickLast). No tags: Kick has none (as on the PC).
// - YouTube: kept on the phone and sent when Go Live sets up the YouTube stream (KeySignIn.youtubeReady), since a
//   phone stream may not have a YouTube stream waiting yet.
// Limits as on the PC's card (output/stream_details.py): titles Twitch 140, YouTube 100, Kick 100; Twitch 10 tags of
// 25 letters; YouTube 500 letters of tags.
import 'dart:async';

import '../log.dart';
import 'phone_live.dart';
import 'sign_in.dart';
import '../i18n.dart';

Map<String, String> get youtubeVideoCategories => {
  '1': t('Film & Animation'),
  '2': t('Autos & Vehicles'),
  '10': t('Music'),
  '15': t('Pets & Animals'),
  '17': t('Sports'), //
  '19': t('Travel & Events'),
  '20': t('Gaming'),
  '22': t('People & Blogs'),
  '23': t('Comedy'),
  '24': t('Entertainment'), //
  '25': t('News & Politics'), '26': t('Howto & Style'), '27': t('Education'), '28': t('Science & Technology'), //
  '29': t('Nonprofits & Activism'),
};

class PhoneDetails {
  PhoneDetails(this.setup, {KeySignIn Function()? signIn}) : _signIn = signIn ?? KeySignIn.new;
  final GoSetup setup;
  final KeySignIn Function() _signIn;
  String? _twitchId;

  /// A YouTube stream waits on the key (Studio's upcoming or Stream now one), as last read or made by Save.
  bool _youtubeWaiting = false;

  /// Once per page: YouTube's own details fill the phone's (Save then re-reads them).
  bool _youtubePulled = false;

  Future<void> _pullYoutube() async {
    if (_youtubePulled) return;
    final refresh = setup.youtubeSignIn, key = setup.keys['youtube'];
    if (refresh == null || key == null) return;
    _youtubePulled = true;
    try {
      final d = await _youtube(refresh, () => _signIn().youtubeDetails(refresh: refresh, key: key));
      if (d.isEmpty) return;
      _youtubeWaiting = d['waiting'] == true;
      setup.setYoutubeDetails(
        title: '${d['title'] ?? setup.title}',
        description: d['description'] as String? ?? setup.ytDescription,
        privacy: d['privacy'] as String?,
        category: d['videoCategoryId'] as String?,
        tags: d['tags'] is List && (d['tags'] as List).isNotEmpty ? [for (final t in d['tags'] as List) '$t'] : null,
        kids: d['madeForKids'] as bool?,
        latency: d['latency'] as String?,
        dvr: d['dvr'] as bool?,
      );
      PhoneLog.add('details: youtube read (${_youtubeWaiting ? 'stream waiting' : 'last stream'})');
    } catch (e) {
      _youtubePulled = false; // the next look asks again
      PhoneLog.add('details: youtube not read: $e');
    }
  }

  static const _helix = 'https://api.twitch.tv/helix';
  static const _kick = 'https://api.kick.com/public/v1';

  /// The same shape as the PC's Control API asks, for DetailsSheet's [Ask].
  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}]) async {
    final place = '${data['platform'] ?? ''}';
    switch (action) {
      case 'details.get':
        return _get(place);
      case 'details.set':
        await _set(place, data);
        PhoneLog.add('details: saved on $place from the phone (${data.keys.where((k) => k != 'platform').join(', ')})');
        final now = await _get(place);
        // read back: a change the place said yes to but didn't keep shows in the log
        for (final k in const ['title', 'tags']) {
          if (!data.containsKey(k) || place == 'youtube') continue;
          if ('${now[k]}' != '${data[k]}') PhoneLog.add('details: $place kept a different $k than was sent');
        }
        return now;
      case 'details.categories':
        return {'categories': await _search(place, '${data['query'] ?? ''}')};
    }
    throw SignInProblem(t('Not on the phone: {0}', [action]));
  }

  /// Watching now on a Twitch channel (Helix Get Streams, with the phone's own Twitch sign-in); null when the phone
  /// has no Twitch sign-in, the channel is offline, or Twitch didn't answer.
  Future<int?> twitchViewers(String login) async {
    if (setup.signInFor('twitch') == null) return null;
    try {
      final r = await _call(
        'twitch',
        'GET',
        'https://api.twitch.tv/helix/streams?user_login=${Uri.encodeQueryComponent(login)}',
      );
      final data = r['data'];
      if (data is! List || data.isEmpty) return null;
      final n = (data.first as Map)['viewer_count'];
      return n is num ? n.toInt() : null;
    } catch (_) {
      return null;
    }
  }

  /// YouTube's access token for reading a phone stream's chat (OwnChat), from the Go Live sign-in; null when there is
  /// none or it ran out. [fresh]: YouTube turned the last one down, so a new one is asked for.
  Future<String?> youtubeChatToken({bool fresh = false}) async {
    if (setup.youtubeSignIn == null) return null;
    if (fresh) setup.tokens.remove('youtube');
    try {
      return await _token('youtube');
    } on SignInRanOut {
      return null;
    }
  }

  Future<String> _token(String place) async {
    final kept = setup.tokens[place];
    if (kept != null && DateTime.now().isBefore(kept.$2)) return kept.$1;
    final refresh = setup.signInFor(place);
    if (refresh == null) throw SignInProblem(t('Sign in to {0} under Places first.', [_name(place)]));
    if (setup.asking[place] case final running?) return running;
    final ask = _askToken(place, refresh);
    setup.asking[place] = ask;
    try {
      return await ask;
    } finally {
      if (setup.asking[place] == ask) setup.asking.remove(place);
    }
  }

  Future<String> _askToken(String place, String refresh) async {
    var mine = refresh;
    bool still() => setup.signInFor(place) == mine; // not signed in anew, or out, meanwhile
    try {
      final token = await _signIn().access(
        place,
        refresh,
        rotated: (next) {
          if (!still()) return;
          mine = next;
          setup.keepSignIn(place, next);
        },
      );
      if (still()) {
        setup.tokens[place] = (token, DateTime.now().add(const Duration(minutes: 30)));
        setup.ranOut.remove(place);
      }
      _twitchId = null; // may be another account now
      return token;
    } on SignInRanOut {
      if (still()) setup.setRanOut(place);
      rethrow;
    }
  }

  /// YouTube's own calls, which take the sign-in itself.
  Future<T> _youtube<T>(String refresh, Future<T> Function() call) async {
    try {
      return await call();
    } on SignInRanOut {
      if (setup.youtubeSignIn == refresh) setup.setRanOut('youtube');
      rethrow;
    }
  }

  static String _name(String place) => switch (place) {
    'twitch' => 'Twitch',
    'kick' => 'Kick',
    _ => 'YouTube',
  };

  /// One call to the place; a refused one says what to do.
  Future<Map<String, dynamic>> _call(String place, String method, String url, {Object? json}) async {
    final token = await _token(place);
    final r = await _signIn().send(
      method,
      Uri.parse(url),
      token: token,
      json: json,
      headers: place == 'twitch' ? const {'Client-Id': twitchClientId} : const {},
      who: _name(place),
    );
    final status = r['_status'] as int? ?? 200;
    if (method != 'GET') PhoneLog.add('details: ${_name(place)} answered $status to $method');
    if (status == 401 || status == 403) {
      setup.tokens.remove(place);
      throw SignInProblem(
        t('{0} needs one more permission to change these. Tap {1} under Places, Sign In again and allow it.', [
          _name(place),
          _name(place),
        ]),
      );
    }
    if (status >= 300) {
      final e = r['message'] ?? r['error'] ?? 'error $status';
      throw SignInProblem(t('{0} said: {1}', [_name(place), e]));
    }
    return r;
  }

  Future<String> _twitchUser() async {
    if (_twitchId != null) return _twitchId!;
    final me = ((await _call('twitch', 'GET', '$_helix/users'))['data'] as List?)?.whereType<Map>().firstOrNull;
    final id = '${me?['id'] ?? ''}';
    if (id.isEmpty) throw SignInProblem(t("Twitch didn't return your account."));
    return _twitchId = id;
  }

  Future<Map> _kickChannel() async {
    final r = await _call('kick', 'GET', '$_kick/channels');
    final c = (r['data'] as List?)?.whereType<Map>().firstOrNull;
    if (c == null) throw SignInProblem(t("Kick didn't return your channel."));
    final slug = '${c['slug'] ?? ''}';
    if (slug.isEmpty || '${c['stream_title'] ?? ''}'.isNotEmpty || _kickCategory(c) != null) return c;
    // asked by name, Kick may say more (as on the PC)
    try {
      final r = await _call('kick', 'GET', '$_kick/channels?slug=${Uri.encodeQueryComponent(slug)}');
      final named = (r['data'] as List?)?.whereType<Map>().firstOrNull;
      if (named != null && ('${named['stream_title'] ?? ''}'.isNotEmpty || _kickCategory(named) != null)) return named;
    } on SignInProblem catch (_) {} // the first answer will do
    return c;
  }

  /// Kick's category, or null: it sends an id with no name while the channel is offline.
  static Map<String, String>? _kickCategory(Map c) {
    final cat = c['category'];
    if (cat is! Map || '${cat['name'] ?? ''}'.isEmpty) return null;
    return {'id': '${cat['id']}', 'name': '${cat['name']}'};
  }

  /// Names of the categories searched here: a save sends only the id, and offline Kick doesn't name it back.
  final _kickNames = <String, String>{};

  Future<Map<String, dynamic>> _get(String place) async {
    switch (place) {
      case 'twitch':
        final id = await _twitchUser();
        final c =
            ((await _call('twitch', 'GET', '$_helix/channels?broadcaster_id=$id'))['data'] as List?)
                ?.whereType<Map>()
                .firstOrNull ??
            const {};
        final game = '${c['game_id'] ?? ''}';
        return {
          'title': '${c['title'] ?? ''}',
          'category': game.isEmpty || game == '0' ? null : {'id': game, 'name': '${c['game_name'] ?? ''}'},
          'tags': [for (final t in (c['tags'] as List? ?? const [])) '$t'],
          'limits': {'title': 140, 'tags': 10, 'tagLength': 25},
          'canTags': true,
        };
      case 'kick':
        final c = await _kickChannel();
        final slug = '${c['slug'] ?? ''}';
        final last = setup.kickLast?.channel == slug ? setup.kickLast : null; // another account's stay out
        final said = '${c['stream_title'] ?? ''}', cat = _kickCategory(c);
        final title = said.isNotEmpty ? said : last?.title ?? '';
        final category = cat ?? (last == null || last.name.isEmpty ? null : {'id': last.id, 'name': last.name});
        if (title.isNotEmpty || category != null) {
          setup.keepKickLast(slug, title: title, id: category?['id'] ?? '', name: category?['name'] ?? '');
        }
        return {
          'title': title,
          'category': category,
          'limits': {'title': 100},
          'canTags': false,
          if (said.isEmpty && title.isNotEmpty || cat == null && category != null) 'note': t('Last used on Kick'),
        };
      default:
        await _pullYoutube();
        return {
          'title': setup.title,
          'description': setup.ytDescription ?? '',
          'privacy': setup.ytPrivacy ?? 'public',
          'videoCategoryId': setup.ytCategory.isEmpty ? '20' : setup.ytCategory,
          'videoCategories': [
            for (final e in youtubeVideoCategories.entries) {'id': e.key, 'name': e.value},
          ],
          'tags': setup.ytTags,
          'madeForKids': setup.ytKids ?? false,
          'latency': setup.ytLatency ?? 'normal',
          'dvr': setup.ytDvr ?? true,
          'limits': {'title': 100, 'tagLetters': 500},
          'canTags': true,
          'waiting': _youtubeWaiting,
        };
    }
  }

  Future<void> _set(String place, Map<String, dynamic> d) async {
    List<String>? tags() => d['tags'] is List ? [for (final t in d['tags'] as List) '$t'] : null;
    switch (place) {
      case 'twitch':
        final id = await _twitchUser();
        await _call(
          'twitch',
          'PATCH',
          '$_helix/channels?broadcaster_id=$id',
          json: {
            if (d['title'] != null) 'title': '${d['title']}',
            if (d.containsKey('categoryId')) 'game_id': '${d['categoryId']}'.isEmpty ? '0' : '${d['categoryId']}',
            'tags': ?tags(),
          },
        );
      case 'kick':
        final cat = '${d['categoryId'] ?? ''}';
        final slug = '${(await _kickChannel())['slug'] ?? ''}';
        final last = setup.kickLast?.channel == slug ? setup.kickLast : null;
        await _call(
          'kick',
          'PATCH',
          '$_kick/channels',
          json: {
            if (d['title'] != null) 'stream_title': '${d['title']}',
            if (cat.isNotEmpty && int.tryParse(cat) != null) 'category_id': int.parse(cat),
          },
        );
        final same = !d.containsKey('categoryId') || cat == last?.id;
        setup.keepKickLast(
          slug,
          title: d['title'] != null ? '${d['title']}' : last?.title ?? '',
          id: same ? last?.id ?? '' : cat,
          name: same ? last?.name ?? '' : _kickNames[cat] ?? '',
        );
      default:
        setup.setYoutubeDetails(
          title: d['title'] != null ? '${d['title']}' : setup.title,
          description: d['description'] != null ? '${d['description']}' : setup.ytDescription,
          privacy: d['privacy'] as String?,
          category: d['videoCategoryId'] as String?,
          tags: tags(),
          kids: d['madeForKids'] as bool?,
          latency: d['latency'] as String?,
          dvr: d['dvr'] as bool?,
        );
        // Save sends them to YouTube now (user 2026-12-11 "update right away and not when live"): the stream waiting
        // on the key takes them, or Save makes one, like the PC's Stream Details Save
        final refresh = setup.youtubeSignIn, key = setup.keys['youtube'];
        if (refresh == null || key == null) return;
        final did = await _youtube(
          refresh,
          () => _signIn().youtubeReady(
            refresh: refresh,
            key: key,
            title: setup.title,
            privacy: setup.ytPrivacy,
            description: setup.ytDescription,
            tags: setup.ytTags,
            category: setup.ytCategory,
            madeForKids: setup.ytKids,
            latency: setup.ytLatency,
            dvr: setup.ytDvr,
          ),
        );
        _youtubeWaiting = true;
        PhoneLog.add('details: youtube stream $did');
    }
  }

  Future<List<Map<String, dynamic>>> _search(String place, String query) async {
    final q = Uri.encodeQueryComponent(query.trim());
    if (q.isEmpty) return const [];
    if (place == 'twitch') {
      final r = await _call('twitch', 'GET', '$_helix/search/categories?query=$q&first=12');
      return [
        for (final c in (r['data'] as List? ?? const []).whereType<Map>()) {'id': '${c['id']}', 'name': '${c['name']}'},
      ];
    }
    if (place == 'kick') {
      Map<String, dynamic> r;
      try {
        r = await _call('kick', 'GET', '$_kick/categories?q=$q');
      } on SignInProblem {
        r = await _call('kick', 'GET', 'https://api.kick.com/public/v2/categories?name=$q&limit=12');
      }
      var found = r['data'];
      if (found is Map) found = found['categories'] ?? found['data'];
      final all = [
        for (final c in (found is List ? found : const []).whereType<Map>())
          if (c['id'] != null && c['name'] != null) {'id': '${c['id']}', 'name': '${c['name']}'},
      ].take(12).toList();
      for (final c in all) {
        _kickNames[c['id']!] = c['name']!;
      }
      return all;
    }
    return const [];
  }
}
