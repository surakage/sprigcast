// Go Live On Phone: stream straight from the phone to up to 3 places with the streamer's own keys. No PC and no
// relay: the phone's own encoder (Android: PhoneLive.kt) sends RTMP/RTMPS to each place.
import 'dart:async';
import 'dart:convert';
import 'dart:io' show HttpClient, Platform;
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show ChangeNotifier, ValueNotifier, kIsWeb, visibleForTesting;
import 'package:flutter/services.dart' show MethodCall, MethodChannel, MissingPluginException, PlatformException;
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../feel.dart';
import '../log.dart';
import 'card_picks.dart';
import 'fun.dart';
import 'my_pictures.dart';
import 'privacy_card.dart';
import 'sign_in.dart';
import 'stand_by.dart';
import '../i18n.dart';

/// A place the phone can stream to. The servers are the same ones the PC app uses.
class GoPlace {
  GoPlace(this.id, this.name, this.server);
  final String id, server;
  String name;
}

/// My Own Place (user 2026-12-22): one more server of the streamer's own, rtmp or rtmps, with its key. SprigCast only
/// sends there: no chat, title or category. Its name is the streamer's.
final ownPlace = GoPlace('own', ownPlaceName, '');
String get ownPlaceName => t('My Own Place');

/// A server link My Own Place can send to: rtmp:// or rtmps://, a host, and no sign-in inside the link.
bool goodServer(String link) {
  final u = Uri.tryParse(link.trim());
  return u != null &&
      (u.scheme == 'rtmp' || u.scheme == 'rtmps') &&
      u.host.isNotEmpty &&
      u.userInfo.isEmpty &&
      u.port < 65536 &&
      !link.trim().contains(RegExp(r'\s'));
}

final goPlaces = [
  // RTMPS (Twitch's global ingest, url_template_secure in ingest.twitch.tv/ingests): keys and video stay encrypted
  GoPlace('twitch', 'Twitch', 'rtmps://ingest.global-contribute.live-video.net:443/app'),
  GoPlace('youtube', 'YouTube', 'rtmps://a.rtmps.youtube.com:443/live2'),
  GoPlace('kick', 'Kick', 'rtmps://fa723fc1b171.global-contribute.live-video.net:443/app/'),
];

/// TikTok on the phone (Petal's board 9, user 2027-01-01 "its hard to type it on the phone so if we could carry it
/// over"): its own place with a server link and key, brought over from the PC by Get From My PC. TikTok has no fixed
/// address, so nothing is filled in; a phone stream stays one landscape box there too (user: "leave it the way it is").
final tiktokPlace = GoPlace('tiktok', 'TikTok', '');

/// Every place the phone can stream to, in the order they show.
List<GoPlace> get phonePlaces => [...goPlaces, tiktokPlace, ownPlace];

GoPlace goPlace(String id) => id == ownPlace.id
    ? ownPlace
    : id == tiktokPlace.id
    ? tiktokPlace
    : goPlaces.firstWhere((p) => p.id == id, orElse: () => goPlaces.first);

/// A stream size and speed. The long side follows how the phone is held when you go live.
class GoQuality {
  GoQuality(this.id, this.label, this.fps, this.long, this.short, this.kbps);
  final String id, label;
  final int fps, long, short, kbps;
}

/// Lightest first (bestFor keeps the last that fits). 480p and 360p (user 2026-12-15: "since its mobile is it a good
/// idea to add lower resolution options") match the network steps' own 480p 1.5 Mbps and 360p 0.8 Mbps.
final goQualities = [
  GoQuality('360p30', '360p', 30, 640, 360, 800),
  GoQuality('480p30', '480p', 30, 854, 480, 1500),
  GoQuality('720p30', '720p', 30, 1280, 720, 3000),
  GoQuality('720p60', '720p', 60, 1280, 720, 4500),
  GoQuality('1080p30', '1080p', 30, 1920, 1080, 6000),
];

/// New setups start at 720p 30 fps; a kept pick stays.
final goDefaultQuality = '720p30';

GoQuality goQuality(String id) =>
    goQualities.firstWhere((q) => q.id == id, orElse: () => goQualities.firstWhere((q) => q.id == goDefaultQuality));

/// The upload a stream needs: each place gets its own copy, plus room for the ups and downs of a phone network.
int needsMbps(int kbps, int places) => (kbps * (places < 1 ? 1 : places) * 1.3 / 1000).ceil();

/// What's picked, kept on the phone. Keys live in the Android Keystore / iOS Keychain (flutter_secure_storage).
class GoSetup extends ChangeNotifier {
  GoSetup({FlutterSecureStorage? store}) : _store = store ?? FlutterSecureStorage();
  final FlutterSecureStorage _store;

  /// 'pc' (the PC streams, the phone is a remote) or 'phone' (Go Live On Phone).
  String mode = 'pc';
  String source = 'camera'; // camera | screen | both
  String quality = goDefaultQuality;

  /// Long Stream (user 2026-12-15): steps down sooner (moderate heat, battery 20% and not charging) so a stream
  /// lasts for hours. Off by default.
  bool longStream = false;

  /// Dead zones (user 2026-12-18): the phone keeps the real picture while viewers see the Lost Signal card.
  bool keepDeadZones = true;
  final Map<String, String> keys = {};
  final Map<String, String> servers = {}; // only when the streamer set their own
  final Set<String> on = {};
  bool loaded = false;

  /// YouTube's sign-in from Get My Key (refresh token): Go Live sets up the YouTube stream with it. Null = pasted key.
  String? youtubeSignIn;

  /// The title a YouTube stream made at Go Live gets ('' = your last stream's).
  String title = '';

  /// Twitch's and Kick's kept sign-ins (refresh tokens): the Stream Details step reads and changes the channel's
  /// title, category and tags with them (user 2026-12-11). YouTube's is [youtubeSignIn].
  final Map<String, String> signIns = {};

  /// YouTube's details from the Stream Details step, sent when Go Live sets up the YouTube stream. Null description:
  /// leave YouTube's as it is.
  String? ytDescription;

  /// Null until picked in Stream Details: a new YouTube stream is Public, a waiting one keeps YouTube's own.
  String? ytPrivacy;

  /// Move to This Phone: the PC's live YouTube broadcast, kept open for this phone to carry on in (not saved).
  YoutubeJoin? youtubeJoin;
  String ytCategory = '';
  List<String> ytTags = [];

  /// YouTube's audience, stream delay and rewind (YouTube Studio's Details and Customization, user 2026-12-11).
  /// Made for kids turns off YouTube chat and comments for the stream. Null until picked: a new stream gets not for
  /// kids, normal delay and rewind on; a waiting one keeps what it has.
  bool? ytKids;
  String? ytLatency;
  bool? ytDvr;

  /// The kept sign-in for [place], or null.
  String? signInFor(String place) => place == 'youtube' ? youtubeSignIn : signIns[place];

  /// Picked places that are signed in on the phone: the ones the Stream Details step shows.
  List<String> get detailsPlaces => [
    for (final p in picked)
      if (signInFor(p.id) != null) p.id,
  ];

  /// Places that turned their kept sign-in down ([SignInRanOut]): Places offers Sign In Again. The key still works.
  final Set<String> ranOut = {};

  void setRanOut(String place) {
    if (ranOut.add(place)) notifyListeners();
  }

  /// Tokens made from the kept sign-ins, and the asks for them that are running. Kept here for every page together:
  /// Twitch's and Kick's sign-ins work once and come back new, so two pages asking at once made one of them run out.
  final Map<String, (String, DateTime)> tokens = {};
  final Map<String, Future<String>> asking = {};

  /// Sign In Again: the new sign-in and key, with the place's switch and own server left as they were.
  void keepAgain(String place, Fetched got) {
    final live = on.contains(place);
    saveKey(place, got.key, got.server ?? servers[place]);
    if (!live) setOn(place, false);
    if (got.chat != null) setChatName(place, got.chat!);
    keepSignIn(place, got.refresh);
  }

  /// Keep (or with null forget) a place's sign-in.
  void keepSignIn(String place, String? refresh) {
    ranOut.remove(place);
    tokens.remove(place);
    asking.remove(place);
    if (place == 'youtube') return keepYoutubeSignIn(refresh);
    if (refresh == null) {
      signIns.remove(place);
    } else {
      signIns[place] = refresh;
    }
    _keep('golive.signin.$place', refresh);
    notifyListeners();
  }

  /// Kick's title and category as last saved or read here, with the channel they belong to: Kick sends neither while
  /// the channel is offline, so Stream Details opened blank each time (user 2026-12-23). The PC keeps its own the
  /// same way (output/stream_details.py).
  ({String channel, String title, String id, String name})? kickLast;

  void keepKickLast(String channel, {required String title, String id = '', String name = ''}) {
    final next = (channel: channel, title: title, id: id, name: name);
    if (next == kickLast) return;
    kickLast = next;
    _keep('golive.kick.last', jsonEncode({'channel': channel, 'title': title, 'id': id, 'name': name}));
  }

  void _loadKickLast(String? kept) {
    try {
      if (jsonDecode(kept ?? '') case final Map m) {
        String of(String key) => '${m[key] ?? ''}';
        kickLast = (channel: of('channel'), title: of('title'), id: of('id'), name: of('name'));
      }
    } catch (_) {} // nothing kept yet
  }

  void setYoutubeDetails({
    required String title,
    String? description,
    String? privacy,
    String? category,
    List<String>? tags,
    bool? kids,
    String? latency,
    bool? dvr,
  }) {
    setTitle(title);
    ytDescription = description;
    _keep('golive.yt.description', description);
    if (privacy != null) _keep('golive.yt.privacy', ytPrivacy = privacy);
    if (category != null) _keep('golive.yt.category', ytCategory = category);
    if (tags != null) {
      ytTags = tags;
      _keep('golive.yt.tags', tags.isEmpty ? null : tags.join('\n'));
    }
    if (kids != null) _keep('golive.yt.kids', (ytKids = kids) ? 'yes' : 'no');
    if (latency != null && youtubeLatencies.contains(latency)) _keep('golive.yt.latency', ytLatency = latency);
    if (dvr != null) _keep('golive.yt.dvr', (ytDvr = dvr) ? 'on' : 'off');
    notifyListeners();
  }

  /// The cards viewers can see, each with its own look, words and pictures (card_picks.dart).
  late final standBy = CardPicks('standby', standByStyles, keep: _keep, changed: notifyListeners);
  late final privacyCard = CardPicks('privacy', privacyStyles, keep: _keep, changed: notifyListeners);
  late final deadCard = CardPicks('deadzone', deadZoneStyles, keep: _keep, changed: notifyListeners);

  /// The channel each place's chat is read from in a phone stream (own_chat.dart): filled by Sign In, or typed.
  final Map<String, String> chatNames = {};

  /// Both (screen with a face bubble) is Android only: an iPhone screen share can't open the camera.
  static bool get bothAllowed => testAndroid ?? (!kIsWeb && Platform.isAndroid);

  /// Two Cameras (user 2026-12-11): the back camera with the front one in the bubble, offered only where the phone
  /// says it can run both at once (Android 11+ concurrent cameras). Set by [checkTwoCameras].
  static bool twoCameras = false;

  static Future<void> checkTwoCameras() async {
    if (kIsWeb || !Platform.isAndroid) return;
    try {
      twoCameras = await MethodChannel('sprigcast/phoneLive').invokeMethod<bool>('twoCameras') ?? false;
    } catch (_) {
      twoCameras = false;
    }
  }

  /// A source drawn from the cameras only (no screen share).
  static bool camerasOnly(String source) => source == 'camera' || source == 'cameras';

  /// Tests: act as an Android phone (true) or an iPhone (false).
  @visibleForTesting
  static bool? testAndroid;

  /// Android and iPhone (the iPhone office's PhoneLive.swift); the iPhone has Camera and Screen only.
  static bool get supported => testAndroid != null || (!kIsWeb && (Platform.isAndroid || Platform.isIOS));

  /// iPhone: Screen goes through the system broadcast sheet, where the mic starts off.
  static bool get iPhone => testAndroid == false || (testAndroid == null && !kIsWeb && Platform.isIOS);

  Future<void> load() async {
    try {
      final all = await _store.readAll();
      mode = all['golive.mode'] ?? 'pc';
      source = all['golive.source'] ?? 'camera';
      if (source == 'both' && !bothAllowed) source = 'camera';
      await checkTwoCameras();
      if (source == 'cameras' && !twoCameras) source = 'camera';
      quality = all['golive.quality'] ?? goDefaultQuality;
      longStream = all['golive.long'] == 'on';
      keepDeadZones = all['golive.keepDeadZones'] != 'off';
      final own = (all['golive.own.name'] ?? '').trim();
      ownPlace.name = own.isEmpty ? ownPlaceName : own;
      sameTitle = all['golive.same'] != 'off';
      sameCards = all['golive.cards.same'] == 'on';
      for (final p in phonePlaces) {
        final k = all['golive.key.${p.id}'];
        if (k != null && k.isNotEmpty) keys[p.id] = k;
        final s = all['golive.server.${p.id}'];
        if (s != null && s.isNotEmpty) servers[p.id] = s;
        if (all['golive.on.${p.id}'] == 'on' && keys.containsKey(p.id)) on.add(p.id);
        if (all['golive.frompc.${p.id}'] == 'yes') fromPc.add(p.id);
        if (all['golive.refused.${p.id}'] == 'yes' && keys.containsKey(p.id)) refused.add(p.id);
        final c = all['golive.chat.${p.id}'];
        if (c != null && c.isNotEmpty) chatNames[p.id] = c;
      }
      youtubeSignIn = all['golive.youtube.signin'];
      for (final p in ['twitch', 'kick']) {
        final r = all['golive.signin.$p'];
        if (r != null && r.isNotEmpty && keys.containsKey(p)) signIns[p] = r;
      }
      _loadKickLast(all['golive.kick.last']);
      ytDescription = all['golive.yt.description'];
      ytPrivacy = all['golive.yt.privacy'];
      ytCategory = all['golive.yt.category'] ?? '';
      ytTags = (all['golive.yt.tags'] ?? '').split('\n').where((t) => t.isNotEmpty).toList();
      final kids = all['golive.yt.kids'], dvr = all['golive.yt.dvr'], latency = all['golive.yt.latency'];
      ytKids = kids == null ? null : kids == 'yes';
      ytLatency = youtubeLatencies.contains(latency) ? latency : null;
      ytDvr = dvr == null ? null : dvr == 'on';
      title = all['golive.title'] ?? '';
      for (final card in [standBy, privacyCard, deadCard]) {
        card.load(all);
      }
      screenWarned = all['golive.screen.warned'] == 'yes';
    } catch (_) {}
    loaded = true;
    notifyListeners();
  }

  void _keep(String key, String? value) {
    (value == null ? _store.delete(key: key) : _store.write(key: key, value: value)).catchError((_) {});
    goSetupChanged?.call(key);
  }

  /// Screen and Both show the "viewers see your whole screen" sheet before each start, until Don't Show Again.
  bool screenWarned = false;

  void setScreenWarned() {
    screenWarned = true;
    _keep('golive.screen.warned', 'yes');
  }

  void setMode(String m) {
    if (m != mode) PhoneLog.add('stream from: ${m == 'phone' ? 'this phone only' : 'my pc'}');
    mode = m;
    _keep('golive.mode', m);
    notifyListeners();
  }

  void setSource(String s) {
    source = s;
    _keep('golive.source', s);
    notifyListeners();
  }

  void setKeepDeadZones(bool on) {
    keepDeadZones = on;
    _keep('golive.keepDeadZones', on ? 'on' : 'off');
    notifyListeners();
  }

  void setLongStream(bool on) {
    longStream = on;
    _keep('golive.long', on ? 'on' : 'off');
    notifyListeners();
  }

  void setQuality(String q) {
    quality = q;
    _keep('golive.quality', q);
    notifyListeners();
  }

  /// Stream Mode (user 2027-01-01 "add modes for perfomance, battery saver, and optimized", Petal's layout 1): one
  /// pick in place of Light / Balanced / Sharp and Long Stream. Each mode is a size plus Long Stream, so what was
  /// saved before keeps working; any other mix is a size from More Picture Settings ([streamMode] is null).
  static const streamModes = [
    ('performance', '1080p30', false),
    ('optimized', '720p30', false),
    ('saver', '480p30', true),
  ];

  String? get streamMode {
    for (final (id, q, long) in streamModes) {
      if (q == quality && long == longStream) return id;
    }
    return null;
  }

  void setStreamMode(String id) {
    final (_, q, long) = streamModes.firstWhere((m) => m.$1 == id);
    if (id != streamMode) PhoneLog.add('stream mode: $id ($q${long ? ', long stream' : ''})');
    quality = q;
    longStream = long;
    _keep('golive.quality', q);
    _keep('golive.long', long ? 'on' : 'off');
    notifyListeners();
  }

  void setOn(String place, bool yes) {
    if (yes && !keys.containsKey(place)) return;
    yes ? on.add(place) : on.remove(place);
    _keep('golive.on.$place', yes ? 'on' : 'off');
    notifyListeners();
  }

  void setTitle(String t) {
    title = t.trim();
    _keep('golive.title', title.isEmpty ? null : title);
  }

  /// The channel to read [place]'s chat from in a phone stream ('' forgets it).
  void setChatName(String place, String name) {
    final n = name.trim();
    n.isEmpty ? chatNames.remove(place) : chatNames[place] = n;
    _keep('golive.chat.$place', n.isEmpty ? null : n);
    notifyListeners();
  }

  /// The places whose chat a phone stream reads: picked, with a channel (YouTube: signed in, its own live chat).
  Map<String, String> get chatToRead => {
    for (final p in picked)
      if ((chatNames[p.id] ?? '').isNotEmpty)
        p.id: chatNames[p.id]!
      else if (p.id == 'youtube' && youtubeSignIn != null)
        p.id: 'mine',
  };

  /// Keep (or with null forget) YouTube's sign-in for Go Live.
  void keepYoutubeSignIn(String? refresh) {
    youtubeSignIn = refresh;
    _keep('golive.youtube.signin', refresh);
    notifyListeners();
  }

  /// Save a key (and the server, null = the place's own). A new key turns the place on.
  void saveKey(String place, String key, String? server) {
    final k = key.trim();
    // a new key or link gets a fresh try; the same ones again are still refused
    if (k != keys[place] || (server?.trim() ?? '') != (servers[place] ?? '')) setRefused(place, false);
    // another key: the sign-in went with the old one
    if (k != keys[place] && signInFor(place) != null) keepSignIn(place, null);
    if (k.isEmpty) {
      keys.remove(place);
      on.remove(place);
      _keep('golive.key.$place', null);
    } else {
      keys[place] = k;
      on.add(place);
      _keep('golive.key.$place', k);
      _keep('golive.on.$place', 'on');
    }
    final s = server?.trim();
    if (s == null || s.isEmpty || s == goPlace(place).server) {
      servers.remove(place);
      _keep('golive.server.$place', null);
    } else {
      servers[place] = s;
      _keep('golive.server.$place', s);
    }
    notifyListeners();
  }

  /// Keys sent from the PC (phone.streamKeys: places [{service, server, key}]). Twitch, YouTube and Kick only;
  /// a key already saved here is replaced. Answers how many were saved.
  int takeFromPc(List<dynamic> places) {
    var got = 0;
    final taken = <String>{};
    // a PC can have a horizontal and a vertical place for one service: the horizontal one wins
    final sorted = [...places]
      ..sort(
        (a, b) =>
            (a is Map && a['shape'] == 'vertical' ? 1 : 0).compareTo(b is Map && b['shape'] == 'vertical' ? 1 : 0),
      );
    for (final p in sorted) {
      if (p is! Map) continue;
      final id = '${p['service'] ?? ''}'.toLowerCase();
      final key = '${p['key'] ?? ''}'.trim();
      if (key.isEmpty || !goPlaces.any((g) => g.id == id) && id != tiktokPlace.id || !taken.add(id)) continue;
      var server = '${p['server'] ?? ''}'.trim();
      // TikTok gives its link with the key: without one there's nowhere to send it
      if (id == tiktokPlace.id && server.isEmpty) continue;
      // the PC's plain Twitch default: use the phone's encrypted one instead
      if (server.startsWith('rtmp://live.twitch.tv')) server = '';
      saveKey(id, key, server.isEmpty ? null : server);
      if (id == tiktokPlace.id) setFromPc(id);
      got++;
    }
    return got;
  }

  List<GoPlace> get picked => [
    for (final p in phonePlaces)
      if (on.contains(p.id) && keys.containsKey(p.id) && serverFor(p.id).isNotEmpty && (only?.contains(p.id) ?? true))
        p,
  ];

  /// Places whose link and key came from the PC (Get From My PC), so TikTok's sheet can say so. Kept.
  final Set<String> fromPc = {};

  void setFromPc(String place, [bool yes = true]) {
    yes ? fromPc.add(place) : fromPc.remove(place);
    _keep('golive.frompc.$place', yes ? 'yes' : null);
    notifyListeners();
  }

  /// Places that turned their key away the last time it was tried (New Key Needed), until another key or a good start.
  final Set<String> refused = {};

  void setRefused(String place, [bool yes = true]) {
    if (!(yes ? refused.add(place) : refused.remove(place))) return;
    _keep('golive.refused.$place', yes ? 'yes' : null);
    PhoneLog.add('go live: $place ${yes ? 'refused its key, a new one is needed' : 'key trouble over'}');
    notifyListeners();
  }

  /// A hand-off's stream goes only where the PC was live (handoff.dart): never a new stream somewhere else. Not
  /// kept; the next Go Live from the phone's own sheet clears it.
  Set<String>? only;

  /// The stream running now came from the PC (Move to This Phone): Stream From goes back to My PC when it ends.
  bool handedOff = false;

  /// One title and category for every place, or each place its own (Places > Same On Every Place).
  bool sameTitle = true;
  void setSameTitle(bool on) {
    _keep('golive.same', (sameTitle = on) ? null : 'off');
    notifyListeners();
  }

  /// My Cards > Same On All Three: Privacy and Dead Zone use Stand By's own pictures and words.
  bool sameCards = false;
  void setSameCards(bool on) {
    _keep('golive.cards.same', (sameCards = on) ? 'on' : null);
    notifyListeners();
  }

  /// What a card really shows: its own picks, or Stand By's with Same On All Three.
  CardPicks cardFor(CardPicks card) => sameCards && card != standBy ? card.following(standBy) : card;

  /// My Own Place: its name, server link and key. An empty key takes it away.
  void saveOwn({required String name, required String server, required String key}) {
    final n = name.trim();
    final taken = goPlaces.any((p) => p.name.toLowerCase() == n.toLowerCase());
    ownPlace.name = n.isEmpty || taken ? ownPlaceName : n;
    _keep('golive.own.name', n.isEmpty || taken ? null : n);
    saveKey(ownPlace.id, key, server);
  }

  String serverFor(String place) => servers[place] ?? goPlace(place).server;

  /// Twitch's own test mode (?bandwidthtest=true on the key): Twitch takes the stream but shows it to nobody. Like
  /// the PC's hidden "Test Only" place; offered in trial builds only (the hand-off test, 2027-01-01). Never kept.
  bool twitchTest = false;
  void setTwitchTest(bool on) {
    twitchTest = on;
    notifyListeners();
  }

  /// The key a place is sent, with Twitch's test mark when [twitchTest] is on.
  String keyToSend(String place) {
    final key = keys[place]!;
    if (place != 'twitch' || !twitchTest || key.contains('bandwidthtest')) return key;
    return '$key${key.contains('?') ? '&' : '?'}bandwidthtest=true';
  }
}

/// A trial build (flutter build ... --dart-define=SPRIGCAST_TRIAL=true): shows the hand-off's test run and Twitch's
/// test mode, for Dew's private tests.
const trialBuild = bool.fromEnvironment('SPRIGCAST_TRIAL');

/// One place while live: its state from the phone's sender.
class PlaceNow {
  PlaceNow(this.name, {this.state = 'connecting', String? words}) : words = words ?? t('Connecting');
  final String name;
  String state; // connecting | live | retrying | failed | stopped
  String words;
  int dropped = 0;

  /// It was live at some point in this stream (the end screen says "Ended Cleanly" only then).
  bool wasLive = false;
}

/// The phone's own battery, heat and saver, for the Ready Check.
class PhoneStatus {
  const PhoneStatus({this.battery = -1, this.charging = false, this.heatC = 0, this.saver = false, this.screenLive});
  final int battery;
  final bool charging, saver;
  final double heatC;

  /// iPhone/iPad: a Screen stream still running in the broadcast extension after iOS closed and reopened the app
  /// (its last stats: seconds, fps, kbps, places...); null when nothing is live (Hawthorn PR 1894).
  final Map<String, dynamic>? screenLive;

  /// Battery heat the phone itself starts slowing down at is ~40 °C; past 43 °C it gets hot to hold.
  String get heatWord => heatC <= 0
      ? t('Unknown')
      : heatC >= 43
      ? t('Hot')
      : heatC >= 40
      ? t('Warm')
      : t('Normal');
}

/// The live stream: talks to the phone's encoder, keeps the numbers the live screen shows.
class PhoneLive extends ChangeNotifier {
  PhoneLive({MethodChannel? channel, MethodChannel? direct, MethodChannel? device, KeySignIn Function()? signIn})
    : _signIn = signIn ?? KeySignIn.new,
      _ch = channel ?? const MethodChannel('sprigcast/phoneLive'),
      _direct = direct ?? const MethodChannel('sprigcast/direct'),
      _device = device ?? const MethodChannel('sprigcast/device'),
      _bubble = const MethodChannel('sprigcast/bubble') {
    _ch.setMethodCallHandler(_onCall);
  }
  final MethodChannel _ch, _direct, _device, _bubble;

  /// Effects on the live screen (voice, sounds; beauty and face filters later).
  late final GoFun fun = GoFun(_ch);
  final KeySignIn Function() _signIn;

  bool live = false;
  bool starting = false;
  bool paused = false;
  int textureId = -1;

  /// The Stand By card that's ready for the next pause (style, line), drawn ahead so pausing never waits.
  String cardStyle = '', cardLine = '';
  GoSetup? _setup;
  int _cardW = 1280, _cardH = 720;
  Future<void>? _carding;
  String source = 'camera';
  bool muted = false, bubbleOn = true, popupsHidden = false;

  /// Both on Android: the face bubble floats over every app (FaceBubble.kt) and is dragged there, not in this app.
  bool faceOverlay = false;
  bool _askedFace = false;

  /// The mic's loudest sample over the last 0.1 s (0-1), for the Mic button's ring; 0 while muted. Its own
  /// notifier so 10 updates a second don't rebuild the whole live screen.
  final micLevel = ValueNotifier<double>(0);

  /// Which camera is on (Flip has no picture of its own, so the live screen names it after each tap).
  bool front = true;

  /// A short answer to a button tap ("Mic Off", "Back Camera"), shown for a moment in the middle of the screen.
  String? note;
  int noteId = 0;
  Timer? _noteTimer;
  int seconds = 0, kbps = 0, targetKbps = 0, dropped = 0, battery = -1, startKbps = 0;
  double heatC = 0;
  String health = 'good';

  /// Why the stream runs lighter right now: 'saver' (Battery Saver), 'hot' (the phone is warm), 'battery' (Long
  /// Stream: battery low), or '' (full quality).
  String lighter = '';

  /// Warm: the pictures a second the phone eased to (0 when it didn't say).
  int lighterFps = 0;

  /// 30 when a 60 fps camera stream runs at 30 (no 60 fps camera mode on this phone), else null.
  int? cameraFps;
  final Map<String, PlaceNow> places = {};

  /// A step-down note ("Upload is slow: quality lowered to 3.4 Mbps."), shown for a few seconds.
  String? toast;
  Timer? _toastTimer;

  /// Set when the stream ends (by the streamer or by the phone): what the Stream Ended screen shows.
  Map<String, dynamic>? summary;
  String? endedWhy;

  /// Dead zones (user 2026-12-18): the upload is stuck, viewers see the Lost Signal card; [deadZoneMain] is the
  /// place that gets the upload first (the others get sound only until it's over).
  bool deadZone = false;
  String deadZoneMain = '';

  /// The iPhone's broadcast sheet was closed without starting: nothing went live.
  bool cancelled = false;
  final _ended = StreamController<void>.broadcast();
  Stream<void> get ended => _ended.stream;

  Future<dynamic> _onCall(MethodCall call) async {
    if (call.method != 'event') return null;
    final e = Map<String, dynamic>.from(call.arguments as Map);
    onEvent(e);
    return null;
  }

  @visibleForTesting
  void onEvent(Map<String, dynamic> e) {
    if (e['type'] == 'level') {
      micLevel.value = muted ? 0 : ((e['level'] as num?)?.toDouble() ?? 0).clamp(0.0, 1.0);
      return;
    }
    switch (e['type']) {
      case 'locked': // Privacy Lock from the notification (or the answer to the app's own tap)
        final on = e['on'] == true;
        if (on != locked) {
          if (on) {
            _lockOn();
          } else {
            _lockOff();
          }
          PhoneLog.add('go live: privacy lock ${on ? 'on' : 'off'} (from the ${e['from'] ?? 'phone'})');
        }
      case 'place':
        final name = '${e['name']}';
        final p = places.putIfAbsent(name, () => PlaceNow(name));
        if (p.state != '${e['state']}') PhoneLog.add('go live: $name ${e['state']} (${e['words'] ?? ''})');
        p.state = '${e['state']}';
        p.words = '${e['words'] ?? p.state}';
        if (p.state == 'live') p.wasLive = true;
        // TikTok's keys run out: its place asks for a new one (Petal's board 9)
        if (name == tiktokPlace.name) {
          if (e['refused'] == true) goSetup.setRefused(tiktokPlace.id);
          if (p.state == 'live') goSetup.setRefused(tiktokPlace.id, false);
        }
      case 'stats':
        seconds = (e['seconds'] as num?)?.toInt() ?? seconds;
        kbps = (e['kbps'] as num?)?.toInt() ?? kbps;
        targetKbps = (e['targetKbps'] as num?)?.toInt() ?? targetKbps;
        dropped = (e['dropped'] as num?)?.toInt() ?? dropped;
        health = '${e['health'] ?? health}';
        heatC = (e['heat'] as num?)?.toDouble() ?? heatC;
        battery = (e['battery'] as num?)?.toInt() ?? battery;
        for (final raw in (e['places'] as List?) ?? const []) {
          final m = Map<String, dynamic>.from(raw as Map);
          final p = places.putIfAbsent('${m['name']}', () => PlaceNow('${m['name']}'));
          p.dropped = (m['dropped'] as num?)?.toInt() ?? p.dropped;
        }
      case 'stepdown':
        targetKbps = (e['kbps'] as num?)?.toInt() ?? targetKbps;
        final up = e['up'] == true;
        final label = '${e['label'] ?? '${decimal(targetKbps / 1000)} Mbps'}';
        PhoneLog.add('go live: stepped ${up ? 'up' : 'down'} to $label (${e['why'] ?? 'slow upload'})');
        // user 2026-12-11: on mobile data it lowers the picture until the network settles, then climbs back
        _say(up ? t('Network Better · Back Up To {0}', [label]) : t('Network Slow · {0} Until It Recovers', [label]));
      case 'deadZone':
        final on = e['on'] == true;
        if (on != deadZone) {
          deadZone = on;
          if (on) {
            deadZoneMain = '${e['main'] ?? ''}';
            final others = places.length > 1 && deadZoneMain.isNotEmpty;
            PhoneLog.add('go live: dead zone, lost signal card shown${others ? ', $deadZoneMain first' : ''}');
            _say(
              others
                  ? t('Lost Signal · Viewers See Back Soon · {0} First', [deadZoneMain])
                  : t('Lost Signal · Viewers See Back Soon'),
            );
          } else {
            final secs = (e['seconds'] as num?)?.toInt() ?? 0;
            PhoneLog.add('go live: dead zone over after $secs s');
            _say(t('Signal Back · Live Picture Again'));
            unawaited(_readyDeadZoneCard()); // a fresh joke for the next one
          }
        }
      case 'kept':
        // the dead zone copy is filed a moment after the zone ends (or after the stream does)
        final secs = (e['seconds'] as num?)?.toInt() ?? 0;
        PhoneLog.add('go live: dead zone copy saved ($secs s)');
        final s = summary;
        if (s != null) {
          s['keptCopies'] = ((s['keptCopies'] as num?)?.toInt() ?? 0) + 1;
        } else {
          _say(t('Dead Zone Saved To {0}', [e['where'] ?? 'Movies/SprigCast']));
        }
      case 'cameraFps':
        // a 60 fps pick on a camera without a 60 fps mode runs at 30, at the 30 fps rate (S26 2026-12-13)
        cameraFps = (e['fps'] as num?)?.toInt();
        PhoneLog.add('go live: camera runs at ${cameraFps ?? '?'} fps');
        _say(t('This Camera Runs At 30 fps'));
      case 'lighter':
        final next = e['on'] == true ? '${e['why'] ?? 'saver'}' : '';
        if (next != lighter) PhoneLog.add('go live: ${next.isEmpty ? 'full quality again' : 'lighter ($next)'}');
        lighter = next;
        lighterFps = next == 'hot' ? (e['fps'] as num?)?.toInt() ?? 0 : 0;
      case 'face':
        fun.onFace(e);
        return;
      case 'sound':
        fun.onSound(e);
        return;
      case 'ended':
        endedWhy = e['why'] as String?;
        cancelled = e['cancelled'] == true;
        PhoneLog.add('go live: ended by the phone: ${endedWhy ?? 'no reason given'}${cancelled ? ' (cancelled)' : ''}');
        _finish(Map<String, dynamic>.from(e)..remove('type'));
    }
    notifyListeners();
  }

  /// Shows [words] as the tap answer for 1.2 s; a new tap replaces it at once.
  void tell(String words) {
    note = words;
    noteId++;
    _noteTimer?.cancel();
    _noteTimer = Timer(const Duration(milliseconds: 1200), () {
      note = null;
      notifyListeners();
    });
    notifyListeners();
  }

  void _say(String words) {
    toast = words;
    _toastTimer?.cancel();
    _toastTimer = Timer(const Duration(seconds: 6), () {
      toast = null;
      notifyListeners();
    });
  }

  /// Camera and mic (and on Android 13+ the notification). Returns null when allowed, else what's missing.
  Future<String?> allow(String source) async {
    try {
      final r = await _ch.invokeMapMethod<String, dynamic>('allow', {'camera': source != 'screen'});
      if (source != 'screen' && r?['camera'] != true) return t('The camera isn\'t allowed for SprigCast Companion.');
      if (r?['mic'] != true) return t('The microphone isn\'t allowed, so the stream would have no voice.');
      return null;
    } on PlatformException catch (e) {
      return e.message ?? t('Couldn\'t ask for the camera and microphone.');
    }
  }

  Future<PhoneStatus> status() async {
    try {
      final r = await _ch.invokeMapMethod<String, dynamic>('status');
      return PhoneStatus(
        battery: (r?['battery'] as num?)?.toInt() ?? -1,
        charging: r?['charging'] == true,
        heatC: (r?['heat'] as num?)?.toDouble() ?? 0,
        saver: r?['saver'] == true,
        screenLive: r?['screenLive'] is Map ? Map<String, dynamic>.from(r!['screenLive'] as Map) : null,
      );
    } catch (_) {
      return const PhoneStatus();
    }
  }

  /// The app reopened while the iPhone's Screen stream kept going (iOS closed the app in the background, iPad
  /// 2026-12-15, 16 minutes in): pick the stream back up from its last numbers, so the live page shows it and
  /// Hold to End stops it. The channel has already taken the stream back, so its events come here again.
  void resumeScreen(Map<String, dynamic> stats) {
    if (live) return;
    live = true;
    starting = false;
    source = 'screen';
    summary = null;
    endedWhy = null;
    for (final raw in (stats['places'] as List?) ?? const []) {
      final m = Map<String, dynamic>.from(raw as Map);
      final p = places.putIfAbsent('${m['name']}', () => PlaceNow('${m['name']}'));
      p.state = '${m['state'] ?? 'live'}';
      p.words = '${m['words'] ?? p.state}';
      if (p.state == 'live') p.wasLive = true;
    }
    onEvent({...stats, 'type': 'stats'});
    PhoneLog.add('go live: picked the screen stream back up after the app reopened ($seconds s in)');
    notifyListeners();
  }

  /// Start the stream. Throws a plain-words message when it can't.
  Future<void> start(GoSetup setup, {required bool upright, bool hidePopups = false}) async {
    if (live || starting) return;
    starting = true;
    notifyListeners();
    try {
      final q = goQuality(setup.quality);
      source = setup.source;
      if (source == 'both' && !_askedFace && !kIsWeb && Platform.isAndroid) {
        // the floating face bubble needs "Display over other apps"; asked once, else the in-app drag is used
        final st = await _bubble.invokeMapMethod<String, dynamic>('state').catchError((_) => null);
        if (st != null && st['allowed'] == false) {
          _askedFace = true;
          await _bubble.invokeMethod('allow').catchError((_) => null);
          throw t(
            'Allow "Display over other apps" so your face bubble floats over your games, then tap Go Live again.',
          );
        }
      }
      if (!GoSetup.camerasOnly(source) && !GoSetup.iPhone) {
        // the camera/mic part of the stream's service first, while the app is in front: "A single app" leaves the
        // app at once, and Android refuses a mic service started from behind
        await _ch.invokeMethod('prestart', {'source': source}).catchError((_) => null);
        // Android's own "Start now" for the screen; the phone's sound comes with it
        final yes = await _direct.invokeMethod<bool>('consent', {'sound': true});
        if (yes != true) throw t('The screen share wasn\'t allowed, so nothing went live.');
      }
      PhoneLog.add(
        'go live: start ${setup.source} ${setup.quality} ${upright ? 'upright' : 'sideways'}, '
        'places ${setup.picked.map((p) => p.id).join(', ')}, mic ${muted ? 'off' : 'on'}, '
        'cards ${[
          for (final c in [setup.standBy, setup.privacyCard, setup.deadCard]) '${c.id} ${c.style} line ${c.line}',
        ].join(', ')}',
      );
      final youtube = await _youtubeReady(setup);
      // a private or unlisted YouTube stream that couldn't be set up stays off: its bare key would go live on the
      // channel's default stream, maybe public (Dew, 2027-01-01)
      final ytOff = _ytHidden && setup.picked.any((p) => p.id == 'youtube');
      if (ytOff) PhoneLog.add('go live: youtube left off, it is ${setup.ytPrivacy} and couldn\'t be set up');
      places
        ..clear()
        ..addAll({for (final p in setup.picked) p.name: PlaceNow(p.name)});
      final r = await _ch.invokeMapMethod<String, dynamic>('start', {
        'source': source,
        'width': upright ? q.short : q.long,
        'height': upright ? q.long : q.short,
        'fps': q.fps,
        'kbps': q.kbps,
        'front': front = true,
        'mic': !muted,
        'longStream': setup.longStream,
        'keepDeadZones': setup.keepDeadZones,
        'line': t('Live on {0}', [setup.picked.map((p) => p.name).join(', ')]),
        'places': [
          for (final p in setup.picked)
            if (!(ytOff && p.id == 'youtube'))
              if (p.id == 'youtube' && _ytKey != null && _ytKey != setup.keys['youtube'])
                // a move on the PC's own key: YouTube's usual server, not one typed for this phone's key
                {'name': p.name, 'server': goPlace(p.id).server, 'key': _ytKey}
              else
                {'name': p.name, 'server': setup.serverFor(p.id), 'key': setup.keyToSend(p.id)},
        ],
      });
      textureId = (r?['textureId'] as num?)?.toInt() ?? -1;
      _setup = setup;
      paused = false;
      // drawn for the last stream: another shape, and maybe another mic state
      _awayCard = null;
      _lockCard = null;
      // the card fits the stream's shape, at most 1280 on its long side (the stream scales it)
      final w = upright ? q.short : q.long, h = upright ? q.long : q.short;
      final scale = (w > h ? w : h) > 1280 ? 1280 / (w > h ? w : h) : 1.0;
      _cardW = (w * scale).round();
      _cardH = (h * scale).round();
      unawaited(readyStandBy());
      unawaited(_readyLockCard());
      unawaited(_readyDeadZoneCard());
      if (GoSetup.camerasOnly(source)) unawaited(_readyAwayCard());
      deadZone = false;
      deadZoneMain = '';
      faceOverlay = r?['faceOverlay'] == true;
      live = true;
      unawaited(fun.load(source).then((_) => fun.send()));
      awayPaused = false;
      _away?.dispose();
      _away = AppLifecycleListener(onHide: () => appAway(true), onShow: () => appAway(false));
      // the phone never sleeps while live (user 2026-12-11: "The phone sleeps when live")
      KeepAwake.want(
        KeepAwake.phoneLive,
        true,
        screen: !GoSetup.camerasOnly(setup.source),
        saver: setup.streamMode == 'saver',
      );
      seconds = 0;
      dropped = 0;
      lighter = '';
      cameraFps = null;
      startKbps = q.kbps;
      targetKbps = q.kbps;
      summary = null;
      endedWhy = null;
      cancelled = false;
      bubbleOn = true;
      if (youtube != null) _say(youtube);
      if (hidePopups && !kIsWeb && Platform.isAndroid) {
        popupsHidden = await _device.invokeMethod<bool>('popups', {'hide': true}).catchError((_) => false) == true;
      }
    } on PlatformException catch (e) {
      // iPhone: the screen still streams from before iOS closed the app (Hawthorn PR 1894 refuses a second start):
      // pick that stream up, so the live page opens with its End instead of a dead Go Live
      if (e.code == 'live' && e.details is Map) {
        starting = false;
        resumeScreen(Map<String, dynamic>.from(e.details as Map));
        return;
      }
      throw e.message ?? t('The stream didn\'t start.');
    } finally {
      starting = false;
      notifyListeners();
    }
  }

  bool _ytHidden = false;

  /// YouTube's key for this stream: this phone's, or the PC's own on a move. Never logged or kept.
  String? _ytKey;

  /// YouTube on and signed in on the phone: a YouTube stream waits on the key before the video starts, so YouTube
  /// goes live without Studio open (user 2026-12-10). Never stops Go Live: answers a note for the live screen, or null.
  Future<String?> _youtubeReady(GoSetup setup) async {
    _ytHidden = false;
    _ytKey = null;
    final signIn = setup.youtubeSignIn;
    final own = setup.keys['youtube'];
    if (signIn == null || own == null || !setup.picked.any((p) => p.id == 'youtube')) return null;
    final join = setup.youtubeJoin;
    setup.youtubeJoin = null;
    // a move goes to the key the PC's broadcast is fed by, for this stream only; everything below is set up on it
    final key = _ytKey = join?.key ?? own;
    if (key != own) PhoneLog.add('go live: youtube sends to the PC\'s key for this move');
    try {
      final did = await _signIn()
          .youtubeReady(
            join: join?.id,
            refresh: signIn,
            key: key,
            title: setup.title,
            privacy: setup.ytPrivacy,
            description: setup.ytDescription,
            tags: setup.ytTags,
            category: setup.ytCategory,
            madeForKids: setup.ytKids,
            latency: setup.ytLatency,
            dvr: setup.ytDvr,
          )
          .timeout(const Duration(seconds: 20));
      PhoneLog.add('go live: youtube $did');
      if (did == 'joined' && join != null) {
        // once this phone's picture is arriving, the broadcast ends by itself again when this phone stops
        unawaited(
          Future<void>.delayed(const Duration(seconds: 30), () async {
            try {
              await _signIn().youtubeAutoStopOn(refresh: signIn, id: join.id);
            } catch (e) {
              PhoneLog.add('go live: youtube auto-stop not turned back on: $e');
            }
          }),
        );
      }
      return did == 'made' ? t('YouTube Stream Set Up') : null;
    } catch (e) {
      PhoneLog.add('go live: youtube not set up: $e');
      final hidden = setup.ytPrivacy != null && setup.ytPrivacy != 'public';
      if (hidden) {
        _ytHidden = true;
        return t('YouTube Stayed Off: It Couldn\'t Be Kept {0}', [
          (setup.ytPrivacy == 'private' ? t('Private') : t('Unlisted')).replaceAll(
            ' ',
            '\u00a0',
          ), // the setting's name stays on one line
        ]);
      }
      if (e is SignInRanOut && setup.youtubeSignIn == signIn) setup.setRanOut('youtube');
      return e is SignInProblem ? t('YouTube: {0}', [e]) : t('YouTube Didn\'t Answer: Check Studio If It Stays Off');
    }
  }

  /// End the stream (Hold to End).
  Future<void> stop() async {
    if (!live) return;
    PhoneLog.add('go live: Hold to End after $seconds s');
    Map<String, dynamic> s = {};
    try {
      s = await _ch.invokeMapMethod<String, dynamic>('stop') ?? {};
    } catch (_) {}
    _finish(s);
  }

  void _finish(Map<String, dynamic> s) {
    if (!live) return;
    fun.ended();
    PhoneLog.add('go live: ended after $seconds s, dropped $dropped, ${s.isEmpty ? 'no summary' : s}');
    live = false;
    // a stream moved here from the PC: once it ends the phone is the PC's remote again (Honeysuckle, 2027-01-01)
    final moved = _setup;
    if (moved != null && moved.handedOff) {
      moved.handedOff = false;
      moved.only = null;
      moved.setMode('pc');
      PhoneLog.add('hand-off: the moved stream ended, Stream From is My PC again');
    }
    // the places' own goodbyes can come after this (or never, when the phone stops first): the stream is over, so
    // none is left showing live (iPhone + S25 2026-12-11: places still said live after Hold to End)
    for (final p in places.values) {
      if (p.state == 'stopped' || p.state == 'failed') continue;
      if (p.wasLive) {
        p.state = 'stopped';
        p.words = 'stopped';
      } else {
        // never reached live (iPhone build 19: Twitch retried the whole stream, yet ended "cleanly")
        PhoneLog.add('go live: ${p.name} never went live (${p.words})');
        p.words = t('Never Went Live: {0}', [p.words]);
        p.state = 'failed';
      }
    }
    KeepAwake.want(KeepAwake.phoneLive, false);
    paused = false;
    locked = false;
    awayPaused = false;
    deadZone = false;
    _away?.dispose();
    _away = null;
    textureId = -1;
    summary = {'seconds': seconds, ...s};
    if (popupsHidden) {
      popupsHidden = false;
      _device.invokeMethod('popups', {'hide': false}).catchError((_) => null);
    }
    notifyListeners();
    _ended.add(null);
  }

  Future<void> setMuted(bool on) async {
    muted = on;
    PhoneLog.add('go live: mic ${on ? 'off' : 'on'}');
    if (on) micLevel.value = 0;
    tell(on ? t('Mic Off') : t('Mic On'));
    if (live) {
      // the cards say whether viewers hear the mic: they follow, also the one viewers see right now
      if (GoSetup.camerasOnly(source)) unawaited(_readyAwayCard().then((_) => _showAwayCard()));
      unawaited(_readyDeadZoneCard());
    }
    // a phone without its own lock is held silent by a mute: Mic On waits for the unlock
    if (locked && !_nativeLock) return;
    await _ch.invokeMethod('mute', {'on': on}).catchError((_) => null);
  }

  /// Privacy Lock (user 2026-12-15: "one button that locks everything instantly"): one tap, no question. Viewers
  /// get the Stand By card (a plain picture if it isn't drawn yet) and silence, mic and phone sound alike, while
  /// every place stays connected. Nothing but [unlock] ends it: leaving the app, coming back, a camera loss or a
  /// reconnect keep it on. Unlocking puts back what was on before (a Stand By stays, a muted mic stays muted).
  /// What viewers already saw stays seen: the lock only covers what comes after it.
  bool locked = false;
  bool _pausedBeforeLock = false;

  /// The phone locks the picture and the sound itself ('lock'); false on an older build, where pause + mute do it.
  bool _nativeLock = true;

  Future<void> lock() async {
    if (!live || locked) return;
    _lockOn();
    PhoneLog.add('go live: privacy lock on');
    tell(t('Privacy Lock On'));
    try {
      await _ch.invokeMethod('lock', {'on': true});
      _nativeLock = true;
    } on MissingPluginException {
      await _lockByHand(true);
    } on PlatformException {
      await _lockByHand(true);
    }
  }

  /// The deliberate way back (Hold To Unlock on the live screen).
  Future<void> unlock() async {
    if (!live || !locked) return;
    final restorePause = _pausedBeforeLock;
    _lockOff();
    PhoneLog.add('go live: privacy lock off${restorePause ? ', still on stand by' : ''}');
    tell(restorePause ? t('Unlocked · Still On Stand By') : t('Unlocked'));
    if (_nativeLock) {
      await _ch.invokeMethod('lock', {'on': false}).catchError((_) => null);
    } else {
      await _lockByHand(false);
    }
    if (!restorePause || !_nativeLock) unawaited(readyStandBy());
    unawaited(_readyLockCard()); // a fresh card and joke for the next lock
  }

  void _lockOn() {
    _pausedBeforeLock = paused && !awayPaused; // a leave-the-app pause was never the streamer's own
    locked = true;
    paused = true;
    awayPaused = false;
    backIn = 0;
    _backRun++;
    micLevel.value = 0;
    notifyListeners();
  }

  void _lockOff() {
    locked = false;
    if (!_pausedBeforeLock) paused = false;
    notifyListeners();
  }

  Future<void> _lockByHand(bool on) async {
    _nativeLock = false;
    final card = _lockCard;
    if (on && card != null) {
      await _ch
          .invokeMethod('standBy', {'rgba': card.rgba, 'width': card.width, 'height': card.height})
          .catchError((_) => null);
    }
    if (on || !_pausedBeforeLock) await _ch.invokeMethod('pause', {'on': on}).catchError((_) => null);
    await _ch.invokeMethod('mute', {'on': on || muted}).catchError((_) => null);
  }

  /// Camera off for a moment: viewers see the Stand By card, the mic keeps going (user 2026-12-11: "pause the
  /// camera so they do not show something private but still can talk"). Coming back draws the next card ahead.
  Future<void> pause(bool on) async {
    if (locked) return; // Privacy Lock holds the card: only Hold To Unlock brings the picture back
    paused = on;
    if (!on) {
      awayPaused = false;
      backIn = 0;
      _backRun++;
    }
    notifyListeners();
    // log 2026-12-17: leaving the app hands over the Privacy Break card first, so "not drawn yet" there was wrong
    PhoneLog.add(
      !on
          ? 'go live: camera back, stand by card hidden'
          : awayPaused
          ? 'go live: camera paused, privacy break card shown'
          : 'go live: camera paused, stand by card shown (${cardStyle.isEmpty ? 'drawing it first' : cardStyle})',
    );
    if (on && _carding != null) await _carding; // the card is drawn at start; only a just-changed pick waits
    // no card of its own yet (the last one was the Privacy Break's): draw one, so viewers never see a stale card
    if (on && !awayPaused && cardStyle.isEmpty) await readyStandBy();
    await _ch.invokeMethod('pause', {'on': on}).catchError((_) => null);
    _turnMyPictures(on && !awayPaused);
    if (!on) unawaited(readyStandBy());
  }

  /// Draws the next Stand By card from the setup's picks (Surprise Me: a new style; joke: a new joke) and hands
  /// it to the stream, so the next pause swaps in a finished picture.
  Future<void> readyStandBy() {
    final setup = _setup;
    if (setup == null) return Future.value();
    final picks = setup.standBy;
    final line = picks.words(() => nextStandByJoke(last: cardLine));
    if (!picks.mine) return _drawCard(pickStandByStyle(picks.style, last: cardStyle), line);
    const style = myPicturesStyle;
    _myLast = nextMyPicture(picks.pictures, last: _myLast);
    return _drawCard(style, line, picture: _myLast);
  }

  /// The streamer's own picture on the card now (a file name; '' = none yet), so a set never repeats in a row.
  String _myLast = '';
  Timer? _myTurn;
  @visibleForTesting
  static Duration Function(int seconds) myTurnTime = (s) => Duration(seconds: s);

  /// A set of own pictures changing every N seconds while the camera stays paused (not the Privacy Break or the
  /// lock: those keep their own cards). Each change draws only the next picture.
  void _turnMyPictures(bool on) {
    _myTurn?.cancel();
    _myTurn = null;
    final setup = _setup;
    if (!on || setup == null || !setup.standBy.mine || setup.standBy.pictures.length < 2) return;
    final every = int.tryParse(setup.standBy.every);
    if (every == null) return;
    _myTurn = Timer.periodic(myTurnTime(every), (t) {
      if (!live || !paused || awayPaused || locked) {
        t.cancel();
        if (identical(_myTurn, t)) _myTurn = null;
        return;
      }
      unawaited(readyStandBy());
    });
  }

  Future<void> _drawCard(String style, String line, {String picture = ''}) {
    Future<void> go() async {
      try {
        final card = picture.isEmpty
            ? await standByRgba(style, line, _cardW, _cardH)
            : await myPictureRgba(await myPicturePath(picture), line, _cardW, _cardH);
        await _ch.invokeMethod('standBy', {'rgba': card.rgba, 'width': card.width, 'height': card.height});
        cardStyle = style;
        cardLine = line;
        PhoneLog.add('go live: stand by card ready ($style)');
      } catch (e) {
        PhoneLog.add('go live: stand by card not drawn: $e');
      }
    }

    final previous = _carding ?? Future.value();
    final next = _carding = previous.then((_) => go());
    next.whenComplete(() {
      if (identical(_carding, next)) _carding = null;
    });
    return next;
  }

  /// Set by itself because the streamer left the app (user 2026-12-12: "when you leave pause it and show the
  /// technical difficulty"), so coming back resumes it; a Stand By they tapped themselves stays on.
  bool awayPaused = false;
  AppLifecycleListener? _away;

  /// The Privacy Break card ("Stream Is Fine · Back Soon", and whether viewers still hear the mic), drawn ahead at
  /// start and again when the mic changes, so leaving the app swaps it in at once. iPhone takes it as "standByAway"
  /// too, so its own leave-the-app pause (Hawthorn PR 1792) shows it even when iOS suspends this side first.
  /// User 2026-12-15: viewers should see a privacy break, not a broken stream ("Technical Difficulties" is gone).
  ({Uint8List rgba, int width, int height})? _awayCard;
  String _awayStyle = '', _lockStyle = '', _awayJoke = '', _lockJoke = '';

  /// A Privacy or Dead Zone card from the streamer's picks. Their own picture carries the same true words as the drawn
  /// cards (title and mic) unless they picked None; a picture that can't be read gives the drawn card instead, so
  /// these never go out blank.
  final Map<String, String> _pictureLast = {};
  Future<({Uint8List rgba, int width, int height})> _pickedCard(
    CardPicks? picks,
    String style,
    String line, {
    required bool locked,
    required bool micOn,
    bool deadZone = false,
  }) async {
    if (picks != null && picks.mine) {
      final name = _pictureLast[picks.id] = nextMyPicture(picks.pictures, last: _pictureLast[picks.id] ?? '');
      final (title, _, mic) = privacyWords(locked: locked, micOn: micOn, deadZone: deadZone);
      try {
        return await myPictureRgba(
          await myPicturePath(name),
          line,
          _cardW,
          _cardH,
          title: picks.bare ? '' : '$title · $mic',
          mustRead: true,
        );
      } catch (_) {
        PhoneLog.add('go live: own ${picks.id} picture not read, the drawn card shows instead');
      }
    }
    return privacyRgba(style, line, _cardW, _cardH, locked: locked, micOn: micOn, deadZone: deadZone);
  }

  static String _privacyStyle(CardPicks? picks, String last) =>
      picks != null && picks.styles.contains(picks.style) ? picks.style : pickPrivacyStyle(last: last);

  Future<void> _readyAwayCard() async {
    try {
      final picks = _setup?.cardFor(_setup!.privacyCard);
      _awayStyle = _privacyStyle(picks, _awayStyle);
      _awayJoke = picks?.words(() => nextPrivacyJoke(last: _awayJoke)) ?? nextPrivacyJoke(last: _awayJoke);
      final card = await _pickedCard(picks, _awayStyle, _awayJoke, locked: false, micOn: !muted);
      _awayCard = card;
      if (GoSetup.iPhone) {
        await _ch.invokeMethod('standByAway', {'rgba': card.rgba, 'width': card.width, 'height': card.height});
      }
      PhoneLog.add('go live: away card ready ($_awayStyle, mic ${muted ? 'off' : 'on'})');
    } catch (e) {
      PhoneLog.add('go live: away card not handed over: $e');
    }
  }

  /// The Privacy Break card is up while the mic changed: viewers get the one that says so.
  Future<void> _showAwayCard() async {
    final card = _awayCard;
    if (!live || !awayPaused || locked || card == null) return;
    await _ch
        .invokeMethod('standBy', {'rgba': card.rgba, 'width': card.width, 'height': card.height})
        .catchError((_) => null);
  }

  /// The Lost Signal card (user 2026-12-18, dead zones), handed to the phone ahead: the phone swaps it in by itself
  /// the moment its upload gets stuck, with no round trip through here.
  String _deadJoke = '', _deadStyle = '';

  Future<void> _readyDeadZoneCard() async {
    if (GoSetup.iPhone) return; // no Dead Zone card there
    try {
      final picks = _setup?.cardFor(_setup!.deadCard);
      _deadJoke = picks?.words(() => nextDeadZoneJoke(last: _deadJoke)) ?? nextDeadZoneJoke(last: _deadJoke);
      final card = await _pickedCard(
        picks,
        _deadStyle = pickDeadZoneStyle(picks?.style ?? surprise, last: _deadStyle),
        _deadJoke,
        locked: false,
        micOn: !muted,
        deadZone: true,
      );
      await _ch.invokeMethod('deadZoneCard', {'rgba': card.rgba, 'width': card.width, 'height': card.height});
    } catch (e) {
      PhoneLog.add('go live: dead zone card not handed over: $e'); // an older phone build
    }
  }

  /// The Privacy Lock card, handed to the phone ahead ("lockCard") so a lock from the notification shows it too.
  ({Uint8List rgba, int width, int height})? _lockCard;

  Future<void> _readyLockCard() async {
    try {
      final picks = _setup?.cardFor(_setup!.privacyCard);
      _lockStyle = _privacyStyle(picks, _lockStyle);
      _lockJoke = picks?.words(() => nextPrivacyJoke(last: _lockJoke)) ?? nextPrivacyJoke(last: _lockJoke);
      final card = await _pickedCard(picks, _lockStyle, _lockJoke, locked: true, micOn: false);
      _lockCard = card;
      await _ch.invokeMethod('lockCard', {'rgba': card.rgba, 'width': card.width, 'height': card.height});
      PhoneLog.add('go live: lock card ready ($_lockStyle)');
    } catch (e) {
      PhoneLog.add('go live: lock card not handed over: $e'); // an older phone build: [_lockByHand] sends it
    }
  }

  /// Camera streams only: leaving the app (another app takes the camera, like a delivery app's receipt scan)
  /// shows the Privacy Break card with the mic still on. Screen streams show other apps on purpose, so
  /// they never pause. The notification shade only makes the app "inactive", which doesn't count.
  @visibleForTesting
  Future<void> appAway(bool away) async {
    if (!live || locked || !GoSetup.camerasOnly(source)) return;
    if (away) {
      _backRun++; // left again mid-countdown: stays paused
      if (backIn > 0) {
        backIn = 0;
        notifyListeners();
      }
      if (paused) return; // already on the card (the streamer's own Stand By stays theirs)
      awayPaused = true;
      PhoneLog.add('go live: left the app, privacy break card shown');
      if (_carding != null) await _carding;
      if (_awayCard == null) await _readyAwayCard();
      final card = _awayCard;
      if (card != null) {
        await _ch
            .invokeMethod('standBy', {'rgba': card.rgba, 'width': card.width, 'height': card.height})
            .catchError((_) => null);
        cardStyle = ''; // the next Stand By draws its own card again
      }
      if (!awayPaused || !live) return; // came back while it was handing it over
      await pause(true);
    } else if (awayPaused) {
      // a few seconds to move a receipt or an address out of view first (or tap Stay Paused)
      PhoneLog.add('go live: back in the app, camera on in ${backInSeconds.inSeconds} s');
      final mine = ++_backRun;
      for (var n = backInSeconds.inSeconds; n > 0; n--) {
        backIn = n;
        notifyListeners();
        await Future<void>.delayed(const Duration(seconds: 1));
        if (mine != _backRun || !awayPaused || !live) return; // Stay Paused, Resume, left again, or ended
      }
      backIn = 0;
      PhoneLog.add('go live: camera on again');
      await pause(false);
    }
  }

  /// How long the card stays after coming back.
  static Duration backInSeconds = const Duration(seconds: 3);

  /// Seconds left before the camera comes back (0: no countdown).
  int backIn = 0;
  int _backRun = 0;

  /// Keeps the card on after coming back: it becomes the streamer's own Stand By (Resume brings the camera back).
  void stayPaused() {
    if (!awayPaused) return;
    awayPaused = false;
    backIn = 0;
    _backRun++;
    PhoneLog.add('go live: Stay Paused');
    tell(t('Still Paused'));
    notifyListeners();
  }

  Future<void> flip() async {
    front = !front;
    PhoneLog.add('go live: ${front ? 'front' : 'back'} camera');
    tell(front ? t('Front Camera') : t('Back Camera'));
    await _ch.invokeMethod('flip').catchError((_) => null);
  }

  /// Both: move the face bubble (x, y = its centre, 0-1 of the picture) or show/hide it.
  Future<void> bubble({double? x, double? y, bool? show}) async {
    if (show != null) {
      bubbleOn = show;
      notifyListeners();
    }
    await _ch.invokeMethod('bubble', {'x': x, 'y': y, 'show': show}).catchError((_) => null);
  }

  @override
  void dispose() {
    _toastTimer?.cancel();
    _noteTimer?.cancel();
    _away?.dispose();
    micLevel.dispose();
    _ended.close();
    super.dispose();
  }
}

/// A quick upload check: time sending a few MB to Cloudflare's public speed test. Null when it couldn't check.
Future<double?> uploadMbps({Duration limit = const Duration(seconds: 8)}) async {
  if (kIsWeb) return null;
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
  try {
    final body = Uint8List(3 * 1024 * 1024);
    final watch = Stopwatch()..start();
    final req = await client.postUrl(Uri.parse('https://speed.cloudflare.com/__up')).timeout(limit);
    req.contentLength = body.length;
    req.add(body);
    final res = await req.close().timeout(limit);
    await res.drain<void>().timeout(limit);
    watch.stop();
    if (res.statusCode >= 400 || watch.elapsedMilliseconds < 50) return null;
    return body.length * 8 / watch.elapsedMicroseconds; // bits per microsecond = Mbps
  } catch (_) {
    return null;
  } finally {
    client.close(force: true);
  }
}

GoSetup? _setup;

/// Told of each saved Go Live setting (the account's phone backup follows them).
void Function(String key)? goSetupChanged;

PhoneLive? _live;

/// The one setup and the one live stream the app has (the screens share them).
GoSetup get goSetup => _setup ??= (GoSetup()..load());
PhoneLive get phoneLive => _live ??= PhoneLive();
