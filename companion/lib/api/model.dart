// What the phone shows, kept up to date from SprigCast's answers and events. Light on purpose: one connection,
// events instead of polling, and a single slow health check (every 5 s) only while live.
import 'dart:async';
import 'dart:convert';
import 'dart:math' show ln10, log, pow;

import 'package:flutter/foundation.dart' show mapEquals;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../camera/camera_link.dart' show CameraLink, isHomeAddress;
import '../camera/camera_slot.dart';
import '../camera/camera_sender.dart' show Sending;
import '../golive/extra_emotes.dart' show withExtras;
import '../guest/away.dart';
import '../log.dart';
import 'anywhere.dart';
import 'anywhere_rules.dart';
import 'client.dart';
import 'critters.dart';
import 'finder.dart';
import '../i18n.dart';
import '../ui/form.dart' show deviceCalls;

/// One piece of a chat line: words, or an emote picture (chat.parts, Linden PR 1654; sized at [h] tall).
class ChatPart {
  const ChatPart.words(this.text) : url = null, w = 0, h = 0;
  const ChatPart.emote(this.text, this.url, this.w, this.h);
  final String text;
  final String? url;
  final double w, h;
  bool get isEmote => url != null && url!.isNotEmpty;

  static ChatPart? from(Object? raw) {
    if (raw is! Map) return null;
    if (raw['emote'] is String) {
      final h = (raw['h'] as num?)?.toDouble() ?? 28;
      return ChatPart.emote(raw['emote'] as String, '${raw['url'] ?? ''}', (raw['w'] as num?)?.toDouble() ?? h, h);
    }
    return raw['text'] is String ? ChatPart.words(raw['text'] as String) : null;
  }
}

/// A chatter's badge: its id (moderator, vip, subscriber...), the words for it, and a picture once the PC has them.
class ChatBadge {
  const ChatBadge(this.id, this.title, [this.url = '']);
  final String id, title, url;
}

class ChatLine {
  ChatLine({
    required this.platform,
    required this.id,
    required this.user,
    required this.userId,
    required this.text,
    this.color,
    this.action = false,
    this.notice = false,
    this.first = false,
    this.parts = const [],
    this.badges = const [],
    this.alert,
    this.amount = 0,
    this.tier = '',
    this.money = '',
    this.reward = '',
    this.who = '',
  });

  factory ChatLine.from(Map<String, dynamic> d) {
    final names = ((d['badges'] as List?) ?? const []).map((b) => '$b').toList();
    final info = ((d['badgeInfo'] as List?) ?? const []).whereType<Map>().toList();
    return ChatLine(
      platform: d['platform'] as String? ?? '',
      id: '${d['id'] ?? ''}',
      user: d['user'] as String? ?? '',
      userId: '${d['userId'] ?? ''}',
      text: d['text'] as String? ?? '',
      color: _color(d['color']),
      action: d['action'] == true,
      notice: d['notice'] == true,
      first: d['first'] == true || names.contains('first'),
      // a Twitch cheer from the PC: "Cheer100" gets its animated cheer picture (the PC sends the word only)
      parts: _cheerParts(d, ((d['parts'] as List?) ?? const []).map(ChatPart.from).whereType<ChatPart>().toList()),
      badges: info.isNotEmpty
          ? [for (final b in info) ChatBadge('${b['id'] ?? ''}', '${b['title'] ?? b['id'] ?? ''}', '${b['url'] ?? ''}')]
          : [for (final n in names) ChatBadge(n, n)],
      who: '${d['who'] ?? ''}',
    );
  }

  /// A stream event from the "alert" group (alert.follow, sub, resub, gift, cheer, raid, redeem), shown in the feed
  /// as a card. Null for anything that isn't one the feed shows.
  static ChatLine? fromAlert(String name, Map<String, dynamic> d) {
    final kind = name.startsWith('alert.') ? name.substring(6) : '';
    if (!const {'follow', 'sub', 'resub', 'gift', 'cheer', 'raid', 'redeem'}.contains(kind)) return null;
    return ChatLine(
      platform: d['platform'] as String? ?? '',
      id: '${d['id'] ?? d['ref'] ?? ''}',
      user: d['user'] as String? ?? '',
      userId: '${d['user_id'] ?? ''}',
      text: d['text'] as String? ?? '',
      alert: kind,
      amount: (d['amount'] as num?) ?? 0,
      tier: '${d['tier'] ?? ''}',
      money: '${d['money'] ?? ''}',
      reward: '${d['reward'] ?? ''}',
    );
  }

  final String platform, id, user, userId, text;

  /// Whose line it is, from the PC: you, bot, listed (its Ignore List) or viewer; empty from an older PC and for a
  /// phone's own chat.
  final String who;

  /// A viewer's own words: what Home's chat peek shows (user 2026-12-22), never yours, a bot's or an Ignore List one's.
  bool get fromViewer {
    if (isEvent || notice || text.trim().isEmpty) return false;
    if (who.isNotEmpty) return who == 'viewer';
    return !badges.any((b) => b.id == 'broadcaster' || b.id == 'owner') &&
        !knownBots.contains(user.toLowerCase().replaceFirst('@', ''));
  }

  final Color? color;
  final bool action, notice, first;
  final List<ChatPart> parts;
  final List<ChatBadge> badges;

  /// follow, sub, resub, gift, cheer, raid or redeem for a stream event card; null for a chat line.
  final String? alert;
  final num amount;
  final String tier, money, reward;

  bool get isEvent => alert != null;

  /// The same line with other pieces (extra emotes and cheer pictures marked).
  ChatLine withParts(List<ChatPart> next) => ChatLine(
    platform: platform,
    id: id,
    user: user,
    userId: userId,
    text: text,
    color: color,
    action: action,
    notice: notice,
    first: first,
    parts: next,
    badges: badges,
    alert: alert,
    amount: amount,
    tier: tier,
    money: money,
    reward: reward,
    who: who,
  );

  static List<ChatPart> _cheerParts(Map<String, dynamic> d, List<ChatPart> parts) {
    if (d['platform'] != 'twitch' || '${d['kind'] ?? ''}'.toLowerCase() != 'cheer') return parts;
    return withExtras(d['text'] as String? ?? '', parts, const {}, bits: true);
  }

  static Color? _color(Object? hex) {
    if (hex is! String) return null;
    final m = RegExp(r'^#?([0-9a-fA-F]{6})$').firstMatch(hex.trim());
    return m == null ? null : Color(0xFF000000 | int.parse(m.group(1)!, radix: 16));
  }
}

/// Well-known chat bots (the PC's ignored.py KNOWN_BOTS), for a PC that doesn't mark lines and for phone streams.
const knownBots = {
  'nightbot',
  'streamelements',
  'streamlabs',
  'moobot',
  'fossabot',
  'sery_bot',
  'wizebot',
  'botrix',
  'kickbot',
  'soundalerts',
  'kofistreambot',
  'pokemoncommunitygame',
  'commanderroot',
  'streamer.bot',
  'blerp',
  'streamstickers',
  'frostytoolsdotcom',
  'own3d',
  'lumiastream',
  'tangiabot',
  'creatisbot',
};

/// The chat line pinned on stream now (chat.pinned), and when it comes down by itself (null: until unpinned).
class PinnedLine {
  const PinnedLine(this.platform, this.id, this.line, this.until);
  final String platform, id;
  final ChatLine? line;
  final DateTime? until;
}

class Bloom {
  Bloom(this.id, this.name, this.shapes, this.onAir, this.live);
  final String id, name;
  final Set<String> shapes; // horizontal, vertical
  final Set<String> onAir; // the shapes it's on air in
  final bool live; // in a Live folder
}

class Sound {
  Sound(this.id, this.name, this.muted, {this.kind = '', this.type = '', this.volumeDb = 0});
  final String id, name;

  /// audio_input (a mic), audio_output (the PC's own sound), app_audio, media...; its Sound type (Voice, Music...).
  final String kind, type;
  bool muted;
  double volumeDb;

  /// The slider's percent: 100 is the sound as it comes (0 dB), 50 half as strong (-6 dB).
  int get percent => volumeDb <= -60 ? 0 : (100 * pow(10, volumeDb / 20)).round();
  static double dbOf(num percent) => percent <= 0 ? -100 : (20 * log(percent / 100) / ln10).clamp(-60.0, 26.0);

  bool get mic => kind == 'audio_input';
}

/// A video or sound file on the PC (media.list): what it's doing now (playing, paused, stopped, ended, unloaded).
class MediaFile {
  MediaFile(this.id, this.name, this.state, {this.video = false});
  final String id, name;
  String state;
  final bool video;
  bool get playing => state == 'playing';
}

/// A Wi-Fi light from the PC's Tools > Lights (lights.list, SprigCast 0.7): on or off, and its color ("" = white).
/// [colors]: it shows colors (an Elgato Key Light is white only).
class LightInfo {
  LightInfo(this.id, this.name, {this.on = false, this.color = '', this.colors = false});
  final String id, name;
  bool on;
  String color;
  final bool colors;

  static LightInfo? from(Object? j) => j is Map && j['id'] != null
      ? LightInfo(
          '${j['id']}',
          '${j['name'] ?? j['id']}',
          on: j['on'] == true,
          color: '${j['color'] ?? ''}',
          colors: j['colors'] == true,
        )
      : null;
}

class Health {
  const Health({this.places = const [], this.droppedPercent = 0, this.reconnecting = false});
  final List<Map<String, dynamic>> places;
  final double droppedPercent;
  final bool reconnecting;
}

class CompanionModel extends ChangeNotifier {
  CompanionModel(this.client, {String pcId = ''}) {
    _subs.add(client.links.listen(_onLink));
    _subs.add(client.stream.listen(_onEvent));
    client.onMoved = _moved;
    client.outOfSight = () => PhoneLog.away.value;
    client.keepTrying = () => _slots.values.any((s) {
      final st = s.sender?.state;
      return st != null && st != Sending.off && st != Sending.failed;
    });
    PhoneLog.away.addListener(_sightChanged);
    PcFinder.watch(this, _networkChanged);
    client.note = PhoneLog.add;
    client.blocked = (host, port) => finder.blocked(host, port);
    client.onAnywhereOff = _anywhereTurnedOff;
    client.onPcHere = (_) => _gone ? null : notifyListeners();
    client.awayReading = true; // (Needs Wi-Fi waits for this, so it isn't said for the moment it takes)
    unawaited(_anywhereFromStore());
    // a PC id kept from before: the PC can be found again even if its address changed while the app was closed
    if (pcId.isNotEmpty) {
      this.pcId = pcId;
      client.refind = () => finder.find(this.pcId);
    }
  }

  final SprigCastClient client;

  /// SprigCast isn't answering though this phone is on the PC's home network: it isn't open there. (The streamer can
  /// say they aren't home: another place can use the same addresses.)
  bool get pcClosed => link == Link.reconnecting && (client.why == Why.closed || client.why == Why.refused) && !notHome;
  bool notHome = false;

  void sayNotHome() {
    notHome = true;
    notifyListeners();
  }

  late final logs = LogSender(client.ask, () => features);
  final Map<bool, CameraSlot> _slots = {};

  /// The Camera (screen false) or Screen tab's leaf and sender, kept while this PC stays paired.
  CameraSlot cameraSlot({required bool screen, CameraKeeper? keeper}) =>
      _slots[screen] ??= CameraSlot(screen: screen, keeper: keeper, overUsb: () => client.viaUsb)
        ..addListener(() {
          if (sharing != _wasSharing) {
            _wasSharing = !_wasSharing;
            notifyListeners(); // the Stream tab's dot and Share To My PC's On
          }
          _sendPaused();
          _sendBattery(newOnly: true);
          _wantSecret(_codeOf(_slots[screen]?.link)); // linked (again) after phone.cameras said its switch is on
        });

  bool _wasSharing = false;

  /// The camera or the screen goes to the PC now (the Stream tab's dot and its Share To My PC button).
  bool get sharing => _slots.values.any((slot) {
    final st = slot.sender?.state;
    return st != null && st != Sending.off && st != Sending.failed;
  });

  /// Privacy Pause on a leaf this phone feeds (Root PR 1736: the leaf shows the Stand By card): phone.update
  /// {code, paused} on each change, and every leaf's value again whenever the link (re)starts, so a card never sticks.
  final Map<String, bool> _pausedSent = {};
  void _sendPaused({bool all = false}) {
    if (link != Link.connected || !features.contains('source.standBy')) return; // PCs that know `paused` (1736)
    for (final slot in _slots.values) {
      final code = slot.link?.url.pathSegments.lastOrNull;
      if (code == null || code.isEmpty) continue;
      final s = slot.sender;
      final paused = s != null && s.paused && s.state != Sending.off && s.state != Sending.failed;
      if (!all && _pausedSent[code] == paused) continue;
      _pausedSent[code] = paused;
      client.ask('phone.update', {'code': code, 'paused': paused}).catchError((_) => <String, dynamic>{});
    }
  }

  /// Critter Catch on the PC, for its page in Me.
  late final critters = CritterCatch(client.ask);

  final List<StreamSubscription> _subs = [];
  static const keep = 200;

  // phone.keyframe / phone.health (Root 2026-12-10, by name) for the leaves this phone sends to; older PCs skip them
  // "alert": follows, subs, raids and cheers as cards in the chat feed
  static const wanted = [
    'chat',
    'output',
    'bloom',
    'sound',
    'media',
    'alert',
    'phone.keyframe',
    'phone.health',
    'phone.usb',
    'phone.tally',
    'phone.away',
    'crittercatch.changed',
    'plugins.changed',
    'garden.changed',
    'away',
  ];

  Link link = Link.connecting;
  DateTime? liveSince;
  DateTime? recordSince;
  bool recordPaused = false;
  Health health = const Health();
  List<Bloom> blooms = [];
  List<Sound> sounds = [];

  /// Videos and sound files the Deck can play and pause (media.list; Root 2026-12-19).
  List<MediaFile> media = [];

  /// The PC's lights (none until one is added in Tools > Lights there).
  List<LightInfo> lights = [];
  final List<ChatLine> chat = [];

  /// Every line and event since the app opened, also those no longer kept.
  int chatTotal = 0;
  Map<String, dynamic> reading = {};

  /// The chat line pinned on stream (chat.pin), and everyone watching now across places (viewers.counts; null: none
  /// known yet).
  PinnedLine? pinned;
  int? viewers;
  Set<String> features = {};
  Timer? _healthTimer;

  bool get live => liveSince != null;

  /// The PC hasn't answered for [unsureAfter]: the phone no longer knows whether it's live, recording or muted, so
  /// screens drop the LIVE pill, On Air and On/Muted (Petal 2027-01-01: "no timer keeps counting"). Shorter gaps
  /// (an app switch) change nothing, so nothing flickers. [live] itself stays as last heard, for the hand-off.
  bool pcUnsure = false;
  static const unsureAfter = Duration(seconds: 10);
  Timer? _unsureTimer;
  bool get recording => recordSince != null;

  void _onLink(Link next) {
    if (next != link) {
      PhoneLog.add('link: ${next.name}${client.held ? ' (waits until the app is back on screen)' : ''}');
    }
    if (link == Link.connected && next != Link.connected && live) lastLiveAt = DateTime.now();
    if (next == Link.connected) lastLiveAt = null;
    if (next == Link.connected) {
      _unsureTimer?.cancel();
      _unsureTimer = null;
      pcUnsure = false;
    } else if (link == Link.connected || (_unsureTimer == null && !pcUnsure)) {
      _unsureTimer?.cancel();
      _unsureTimer = Timer(unsureAfter, () {
        _unsureTimer = null;
        if (_gone || link == Link.connected) return;
        pcUnsure = true;
        if (live || recording) PhoneLog.add('link: no answer for 10 s, live and sound states no longer shown');
        notifyListeners();
      });
    }
    link = next;
    if (next == Link.connected || next == Link.needsWifi) notHome = false;
    if (next == Link.unpaired) {
      unawaited(awayChannels.forget()); // its channel names go with the pairing
      unawaited(_anywhereForget());
      // the PC forgot this phone: its rooms' secrets are no use any more, so the Send From Anywhere button goes too
      final known = {...away.keys};
      away.clear();
      _ownCodes().then((own) async {
        for (final code in {...known, ...own}) {
          await awayKeeper.forget(code).catchError((_) {});
        }
      });
    }
    if (next == Link.connected) {
      _loadAll().then((_) {
        logs.connected(link == Link.connected);
        if (link == Link.connected && !client.viaAnywhere) unawaited(_anywhereAsk());
      });
    }
    if (next != Link.connected) {
      _healthTimer?.cancel();
      _watchBattery(false);
      logs.connected(false);
    }
    notifyListeners();
  }

  Future<void> _loadAll() async {
    // what this PC can do comes first; the rest is asked at the same time, and nothing waits for a slow list
    final info = _loadInfo().catchError((_) {});
    await Future.wait(
      [
        info,
        _loadStream(),
        _loadRecord(),
        loadBlooms(),
        _loadChat(),
        loadSounds(),
        loadMedia(),
        loadLights(),
        info.then((_) => _refreshPins()),
        info.then((_) => loadChatBot()),
        info.then((_) => loadAwayMode()),
        critters.look(),
      ].map((f) => f.catchError((_) {})),
    );
    _watchBattery(link == Link.connected);
    _sendPaused(all: true);
  }

  static const _device = MethodChannel('sprigcast/device');
  int? _batteryPct;
  bool _batteryCharging = false;
  DateTime _batterySent = DateTime(2000);
  Timer? _batteryLater;
  bool _batteryOn = false;

  /// Battery news for SprigCast (phone.update, Root PR 1605: shown on the phone leaves; feature "phone.status"), while connected to a PC that takes
  /// it. Android tells the app when it changes (no polling); sent at most every 30 s, at once when charging changes.
  void _watchBattery(bool on) {
    // the PC lists the action itself ("phone.update"); "phone.status" kept for older test builds
    final want = on && (features.contains('phone.update') || features.contains('phone.status'));
    if (want == _batteryOn) return; // nothing to change (and older PCs never touch the channel)
    _batteryOn = want;
    if (!want) {
      _batteryLater?.cancel();
      _batteryTold.clear();
    }
    _device.setMethodCallHandler(want ? _onDevice : deviceCalls);
    _device.invokeMethod('battery', {'on': want}).catchError((_) => null);
  }

  Future<void> _onDevice(MethodCall call) async {
    if (call.method != 'battery') return deviceCalls(call);
    final args = (call.arguments as Map).cast<String, dynamic>();
    final pct = (args['pct'] as num?)?.toInt();
    final charging = args['charging'] == true;
    final chargingChanged = charging != _batteryCharging;
    _batteryPct = pct;
    _batteryCharging = charging;
    final wait = const Duration(seconds: 30) - DateTime.now().difference(_batterySent);
    _batteryLater?.cancel();
    if (chargingChanged || wait <= Duration.zero) {
      _sendBattery();
    } else {
      _batteryLater = Timer(wait, _sendBattery);
    }
  }

  /// The leaves that have a reading since the link came up.
  final Set<String> _batteryTold = {};

  /// [newOnly]: a leaf linked after the last reading gets that one now. A full or slow battery may not change for an
  /// hour, and its leaf showed none until then.
  void _sendBattery({bool newOnly = false}) {
    final pct = _batteryPct;
    if (pct == null || link != Link.connected || !_batteryOn) return;
    final battery = {'pct': pct, 'charging': _batteryCharging};
    final codes = {
      for (final slot in _slots.values)
        if (slot.link?.url.pathSegments.lastOrNull case final String code)
          if (!newOnly || !_batteryTold.contains(code)) code,
    };
    if (!newOnly) _batterySent = DateTime.now();
    _batteryTold.addAll(codes);
    for (final code in codes) {
      client.ask('phone.update', {'code': code, 'battery': battery}).catchError((_) => <String, dynamic>{});
    }
  }

  /// The PC's own id (newer PCs): kept with the pairing, so the phone can find the PC again by it.
  String pcId = '';

  /// A new or changed [pcId] to keep.
  void Function(String pcId)? onPcId;

  /// Look for this PC by [pcId] when its address fails (set up once the id is known).
  void _learnPcId(String id) {
    if (id.isEmpty) return;
    if (id != pcId) {
      pcId = id;
      onPcId?.call(id);
    }
    client.refind ??= () => finder.find(pcId);
  }

  PcFinder finder = const PcFinder();

  /// The PC moved to a new address: saved phone leaf links move with it (same key and certificate pin).
  void _moved(String host, int port, int? phonePort) {
    PhoneLog.add('link: found SprigCast again at a new address');
    for (final slot in _slots.values) {
      slot.moveTo(host, phonePort);
    }
  }

  /// Newer PCs list their id and each phone leaf's certificate fingerprint; a renewed one is pinned for the links.
  /// Phone leaves on air now, by leaf code (phone.cameras onAir + phone.tally): the On Air tally on the tabs.
  final Map<String, bool> onAir = {};

  /// Small pictures of phone leaves as they are now on the PC (phone.thumb), kept 10 s so lists don't ask again.
  final Map<String, ({Uint8List jpeg, DateTime at})> _thumbs = {};

  /// What each phone leaf is called and the bloom it's in, by leaf code: the Share tab says where it sends.
  final Map<String, String> leafNames = {}, leafBlooms = {};

  void readNames(Map<String, dynamic> cameras) {
    for (final c in ((cameras['cameras'] as List?) ?? const []).whereType<Map>()) {
      final code = '${c['code'] ?? ''}';
      if (code.isEmpty) continue;
      leafNames[code] = '${c['name'] ?? ''}';
      leafBlooms[code] = '${c['bloom'] ?? ''}';
    }
    notifyListeners();
  }

  void _readTally(Map<String, dynamic> cameras) {
    if (!features.contains('phone.tally')) return;
    for (final c in ((cameras['cameras'] as List?) ?? const []).whereType<Map>()) {
      final code = '${c['code'] ?? ''}';
      if (code.isNotEmpty) onAir[code] = c['onAir'] == true;
    }
    notifyListeners();
  }

  /// Camera From Anywhere per phone leaf, by leaf code (phone.cameras "away": {on, room, state}; Root's state words:
  /// off, connecting, watching, in use, no internet, taken over, pair again). Only from PCs with phone.away.
  final Map<String, ({bool on, String state})> away = {};
  AwayKeeper awayKeeper = AwayKeeper();

  bool get canAway => features.contains('phone.away');

  /// Learns each leaf's switch from phone.cameras, and keeps this phone's secret in step: a switch that's on with no
  /// secret here (a reinstall) asks for it again at home (the PC hands back the same one); a switch the PC turned
  /// off forgets it.
  Future<void> readAway(Map<String, dynamic> cameras) async {
    if (!canAway) return;
    final own = await _ownCodes();
    for (final c in ((cameras['cameras'] as List?) ?? const []).whereType<Map>()) {
      final code = '${c['code'] ?? ''}';
      final a = c['away'];
      if (code.isEmpty || a is! Map) continue;
      final on = a['on'] == true;
      away[code] = (on: on, state: '${a['state'] ?? (on ? 'connecting' : 'off')}');
      final have = await awayKeeper.secret(code) != null;
      // only this phone's own leaf: every paired phone hears every leaf, and another phone's secret isn't ours to keep
      if (on && !have && own.contains(code)) {
        await _wantSecret(code);
      } else if (!on && have) {
        await awayKeeper.forget(code);
        PhoneLog.add('away: SprigCast turned Camera From Anywhere off for a leaf');
      }
    }
    notifyListeners();
  }

  static String _codeOf(CameraLink? link) => link?.url.pathSegments.lastOrNull ?? '';

  /// The leaves this phone feeds: its Camera and Screen tabs' links, or the saved ones when a tab isn't open yet.
  Future<Set<String>> _ownCodes() async {
    final own = <String>{};
    for (final screen in const [false, true]) {
      final slot = _slots[screen];
      try {
        final saved = slot == null || slot.loading
            ? await (slot?.keeper ?? CameraKeeper(screen ? 'screen' : 'camera')).load()
            : slot.link;
        own.add(_codeOf(saved));
      } catch (_) {} // storage not answering: only the leaves already open count
    }
    return own..remove('');
  }

  /// Asks SprigCast for a leaf's secret when its switch is on and this phone has none (at home only).
  final Set<String> _asking = {};
  Future<void> _wantSecret(String code) async {
    if (link != Link.connected || !canAway || away[code]?.on != true || !_asking.add(code)) return;
    try {
      if (await awayKeeper.secret(code) == null) await setAway(code, true);
    } catch (_) {
      // asked again with the next phone.cameras
    } finally {
      _asking.remove(code);
    }
  }

  /// Turns Camera From Anywhere on or off for a leaf (home link only: the PC refuses it from anywhere else).
  Future<void> setAway(String code, bool on) async {
    final got = await client.ask('phone.away', {'code': code, 'on': on});
    final isOn = got['on'] == true;
    final secret = '${got['secret'] ?? ''}';
    if (isOn && AwayRoom.fromSecret(secret) != null) {
      await awayKeeper.save(code, secret, leaf: leafNames[code] ?? '');
    } else if (!isOn) {
      await awayKeeper.forget(code);
    }
    away[code] = (on: isOn, state: '${got['state'] ?? (isOn ? 'connecting' : 'off')}');
    PhoneLog.add('away: Camera From Anywhere ${isOn ? 'on' : 'off'} for a leaf');
    notifyListeners();
  }

  /// The leaf's picture from the PC (null: not drawing, or an older PC). Never more often than every 10 s per leaf.
  Future<Uint8List?> thumb(String code, {int maxSide = 160}) async {
    if (code.isEmpty || !features.contains('phone.thumb')) return null;
    final kept = _thumbs[code];
    if (kept != null && DateTime.now().difference(kept.at) < const Duration(seconds: 10)) return kept.jpeg;
    try {
      final got = await client.ask('phone.thumb', {'code': code, 'maxSide': maxSide});
      final jpeg = base64Decode('${got['jpeg']}');
      _thumbs[code] = (jpeg: jpeg, at: DateTime.now());
      return jpeg;
    } catch (_) {
      return null;
    }
  }

  /// The kept picture, if any, so a list shows it at once instead of blinking while it asks again.
  Uint8List? cachedThumb(String code) => _thumbs[code]?.jpeg;

  /// The leaf a slot sends to is on air now.
  bool slotOnAir(CameraSlot slot) => onAir[slot.link?.url.pathSegments.lastOrNull ?? ''] == true;

  Future<void> _refreshPins() async {
    if (!features.contains('phone.cameras')) return;
    final got = await client.ask('phone.cameras');
    _learnPcId('${got['pcId'] ?? ''}');
    _readTally(got);
    readNames(got);
    await readAway(got);
    // a phone is on the USB cable (Root PR 1617): move this link over to it (Android; a quick try, Wi-Fi if not)
    if (got['usb'] == true) client.preferUsb();
    for (final c in ((got['cameras'] as List?) ?? const []).whereType<Map>()) {
      final code = '${c['code'] ?? ''}';
      _follow(code, Uri.tryParse('${c['url'] ?? ''}'));
      final fp = '${c['fingerprint'] ?? ''}'.toLowerCase();
      if (code.isEmpty || !RegExp(r'^[0-9a-f]{64}$').hasMatch(fp)) continue;
      for (final slot in _slots.values) {
        if (slot.link?.url.pathSegments.lastOrNull == code) slot.repin(fp);
      }
    }
  }

  /// The leaf's link goes where the PC is now: the address this link works at, and the phone page's port from the PC
  /// (another program can take the old one while SprigCast is closed).
  void _follow(String code, Uri? url) {
    if (code.isEmpty || url == null || !url.hasPort || !isHomeAddress(client.host)) return;
    for (final slot in _slots.values) {
      if (_codeOf(slot.link) == code) slot.moveTo(client.host, url.port);
    }
  }

  Future<void> _loadInfo() async {
    final info = await client.ask('app.info');
    features = ((info['features'] as List?) ?? const []).map((f) => '$f').toSet();
    pcVersion = '${info['version'] ?? ''}';
    pcBuild = '${info['build'] ?? ''}';
    shapes = ((info['shapes'] as List?) ?? const []).map((s) => '$s').toSet();
    notifyListeners();
  }

  /// The PC's SprigCast: its version ("0.7.0") and the name people see ("Beta 0.7"); the canvases that are on.
  String pcVersion = '', pcBuild = '';
  Set<String> shapes = {};

  /// How long the PC takes to answer now, there and back; null when it doesn't. (Me > My PC asks while it's open.)
  Future<Duration?> ping() async {
    if (link != Link.connected) return null;
    final from = Stopwatch()..start();
    try {
      await client.ask('record.status').timeout(const Duration(seconds: 3));
      return from.elapsed;
    } catch (_) {
      return null;
    }
  }

  /// The phone camera's own leaf code ('' when no camera leaf is set up yet).
  Future<String> cameraCode() async {
    final slot = _slots[false];
    try {
      return _codeOf(slot == null || slot.loading ? await (slot?.keeper ?? CameraKeeper('camera')).load() : slot.link);
    } catch (_) {
      return '';
    }
  }

  /// Reads stream.status now (a hand-off reads where the PC is live at the moment it asks).
  Future<void> loadStreamNow() => _loadStream();

  Future<void> _loadStream() async {
    final Map<String, dynamic> s;
    try {
      s = await client.ask('stream.status');
    } catch (_) {
      // one slow answer (a weak moment on Wi-Fi) must not stop the health reading for the rest of the stream
      if (live && link == Link.connected && !client.closed) _healthSoon();
      rethrow;
    }
    final on = s['on'] == true;
    final seconds = (s['seconds'] as num?)?.toDouble() ?? 0;
    liveSince = on ? DateTime.now().subtract(Duration(milliseconds: (seconds * 1000).round())) : null;
    final frames = (s['frames'] as num?)?.toDouble() ?? 0;
    final skipped = (s['skipped'] as num?)?.toDouble() ?? 0;
    health = Health(
      // the PC lists every place, switched off or not: only those it sends to now are this stream's (the pill said
      // "4 Places" with one live, Dew's test 2027-01-01). An older PC without "on" keeps them all.
      places: ((s['places'] as List?) ?? const [])
          .whereType<Map>()
          .map((m) => m.cast<String, dynamic>())
          .where((p) => p['on'] != false)
          .toList(),
      droppedPercent: frames + skipped > 0 ? 100 * skipped / (frames + skipped) : 0,
      reconnecting: s['reconnecting'] == true,
    );
    _healthTimer?.cancel();
    if (on) _healthSoon();
    notifyListeners();
  }

  void _healthSoon() {
    _healthTimer?.cancel();
    // out of sight only the lock screen card reads it, twice a minute
    _healthTimer = Timer(Duration(seconds: PhoneLog.away.value ? 30 : 5), () => _loadStream().catchError((_) {}));
  }

  // Away Mode (Honeysuckle's link board 2; PC away_mode.py): one tap steps away as set on the PC, Back puts it all
  // back. Shown only on a PC that lists "away.mode".

  /// Since when Away is on, or null.
  DateTime? awaySince;
  bool get awayMode => awaySince != null;

  /// What Away changed on the PC: counts only ({hidden, muted, guard, bloom}).
  Map<String, dynamic> awayDid = const {};
  bool get canAwayMode => features.contains('away.mode');

  Future<void> loadAwayMode() async {
    if (!canAwayMode) return;
    _awayFrom(await client.ask('away.status'));
    // the names under each row: at home from Away's settings (never asked from anywhere) until the PC sends them
    if (awayNames.isEmpty && !viaAnywhere) {
      try {
        final set = await client.ask('away.settings');
        awayNames = {
          'hide': [
            for (final h in (set['hide'] as List? ?? const []))
              if (h is Map) '${h['item'] ?? ''}',
          ],
          'mute': [for (final n in (set['mute'] as List? ?? const [])) '$n'],
          'bloom': '${set['bloom'] ?? ''}',
        };
        if (!_gone) notifyListeners();
      } catch (_) {} // an older PC: no names
    }
  }

  /// Parts switched off while away (away.set), and what Away works on by name (shown under each row).
  Set<String> awayOff = const {};
  Map<String, dynamic> awayNames = const {};

  /// A mic Away muted is on again (the PC says so, or a mic is on while Away mutes mics): the bar warns.
  bool get awayMicOn {
    if (!awayMode || awayOff.contains('mute')) return false;
    if (_awayMicOn != null) return _awayMicOn!;
    final muted = awayDid['muted'] is num ? (awayDid['muted'] as num).toInt() : 0;
    final names = awayNames['mute'] is List ? {for (final n in awayNames['mute'] as List) '$n'} : null;
    return muted > 0 &&
        sounds.any((s) => s.kind == 'audio_input' && !s.muted && (names == null || names.contains(s.name)));
  }

  bool? _awayMicOn;

  Future<void> goAway() async => _awayFrom(await client.ask('away.start'));

  /// One part on or off while away (Honeysuckle's away.set): off puts back what it changed, on does it again.
  Future<void> setAwayPart(String part, bool on) async {
    PhoneLog.add('away: $part ${on ? 'on' : 'off'} for this time (phone switch)');
    _awayFrom(await client.ask('away.set', {'part': part, 'on': on}));
  }

  Future<void> comeBack() async => _awayFrom(await client.ask('away.back'));

  bool _micWarned = false;

  void _awayFrom(Map<String, dynamic> r) {
    final was = awayMode;
    awaySince = r['away'] == true
        ? r['since'] is num
              ? DateTime.fromMillisecondsSinceEpoch((r['since'] as num).toInt() * 1000)
              : (awaySince ?? DateTime.now())
        : null;
    awayDid = r['did'] is Map ? Map<String, dynamic>.from(r['did'] as Map) : const {};
    awayOff = r['off'] is List ? {for (final p in r['off'] as List) '$p'} : const {};
    if (r['names'] is Map) awayNames = Map<String, dynamic>.from(r['names'] as Map);
    _awayMicOn = r['micOn'] is bool ? r['micOn'] as bool : null;
    if (was != awayMode) PhoneLog.add(awayMode ? 'away: on (from the PC\'s answer)' : 'away: back');
    final micWas = _micWarned;
    _micWarned = awayMode && awayMicOn;
    if (_micWarned && !micWas) {
      PhoneLog.add('away: mic on while away (${_awayMicOn == null ? 'guessed from sounds' : 'PC says'})');
    }
    if (!_gone) notifyListeners();
  }

  Future<void> _loadRecord() async {
    final r = await client.ask('record.status');
    final on = r['on'] == true;
    final seconds = (r['seconds'] as num?)?.toDouble() ?? 0;
    recordSince = on ? DateTime.now().subtract(Duration(milliseconds: (seconds * 1000).round())) : null;
    recordPaused = on && r['paused'] == true;
    notifyListeners();
  }

  Future<void> loadBlooms() async {
    final b = await client.ask('blooms.list');
    blooms = ((b['blooms'] as List?) ?? const []).whereType<Map>().map((m) {
      final shapes = (m['shapes'] as Map?)?.keys.map((k) => '$k').toSet() ?? <String>{};
      final onAir = ((m['onAir'] as List?) ?? const []).map((s) => '$s').toSet();
      return Bloom('${m['id']}', '${m['name']}', shapes, onAir, m['live'] == true);
    }).toList();
    notifyListeners();
  }

  Future<void> loadSounds() async {
    final s = await client.ask('sounds.list');
    sounds = ((s['sounds'] as List?) ?? const [])
        .whereType<Map>()
        .map(
          (m) => Sound(
            '${m['id']}',
            '${m['name']}',
            m['muted'] == true,
            kind: '${m['kind'] ?? ''}',
            type: '${m['type'] ?? ''}',
            volumeDb: (m['volumeDb'] as num?)?.toDouble() ?? 0,
          ),
        )
        .toList();
    notifyListeners();
  }

  /// Each sound's level right now (peak 0 to 1), only while a sheet asks (watchLevels).
  final levels = ValueNotifier<Map<String, double>>(const {});
  int _levelWatchers = 0;

  void watchLevels(bool on) {
    _levelWatchers += on ? 1 : -1;
    client.also('meters', _levelWatchers > 0);
    if (_levelWatchers <= 0) levels.value = const {};
  }

  /// What viewers see now: a small picture of a canvas from the PC (screenshot.take, nothing saved there). Null when
  /// it isn't drawing. Home asks every few seconds, only while it's on screen.
  Future<Uint8List?> preview({String shape = 'horizontal', int width = 480}) async {
    if (link != Link.connected) return null;
    try {
      final r = await client.ask('screenshot.take', {'shape': shape, 'width': width, 'save': false, 'data': true});
      for (final s in ((r['shots'] as List?) ?? const []).whereType<Map>()) {
        if (s['png'] is String) return base64Decode((s['png'] as String).split(',').last);
      }
    } catch (_) {}
    return null;
  }

  Sound? sound(String id) => sounds.where((s) => s.id == id).firstOrNull;

  Future<void> loadMedia() async {
    final r = await client.ask('media.list');
    media = ((r['media'] as List?) ?? const [])
        .whereType<Map>()
        .map((m) => MediaFile('${m['id']}', '${m['media']}', '${m['state'] ?? 'unloaded'}', video: m['video'] == true))
        .toList();
    notifyListeners();
  }

  MediaFile? mediaFile(String id) => media.where((f) => f.id == id).firstOrNull;

  /// lights.list (SprigCast 0.7, and only once a light is added there): none on an older PC or with no lights.
  Future<void> loadLights() async {
    try {
      final r = await client.ask('lights.list');
      lights = ((r['lights'] as List?) ?? const []).map(LightInfo.from).whereType<LightInfo>().toList();
    } on ApiError {
      lights = [];
    }
    notifyListeners();
  }

  /// A lights.* answer's states: those lights as they are now.
  void setLights(Object? states) {
    if (states is! List) return;
    for (final s in states.map(LightInfo.from).whereType<LightInfo>()) {
      final known = light(s.id);
      if (known == null) {
        lights = [...lights, s];
      } else {
        known
          ..on = s.on
          ..color = s.color;
      }
    }
    notifyListeners();
  }

  LightInfo? light(String id) => lights.where((l) => l.id == id).firstOrNull;

  /// A Light key's light is on: that one, or (All Lights, "*") any of them.
  bool lightOn(String id) => id == '*' ? lights.any((l) => l.on) : (light(id)?.on ?? false);

  /// The PC's Chat Bot as the phone's Chat Bot card shows it (chatbot.list; null: this PC has no "chatbot.phone").
  ChatBot? chatBot;

  Future<void> loadChatBot() async {
    if (!features.contains('chatbot.phone')) {
      chatBot = null;
      return;
    }
    botLayout = await BotLayout.load();
    chatBot = ChatBot.from(await client.ask('chatbot.list'));
    notifyListeners();
  }

  /// How the phone lays out the Bot tab (order, hidden, colors, up to 5 shown on the Chat page); kept on the phone.
  BotLayout botLayout = BotLayout();

  void saveBotLayout(BotLayout layout) {
    botLayout = layout;
    layout.save();
    notifyListeners();
  }

  /// Send one Chat Bot command as the bot would (its Also Does runs too). Answers what to tell the streamer.
  Future<String> runBot(BotCommand c, {String? args}) async {
    try {
      final r = await client.ask('chatbot.run', {'command': c.name, if (args != null && args.isNotEmpty) 'args': args});
      return r['sent'] == false ? '${r['why'] ?? t('{0} was not sent.', [c.name])}' : t('Sent {0}', [c.name]);
    } on ApiError catch (e) {
      return e.message;
    }
  }

  /// Twitch Unfollows (chatbot.unfollows; null until the Mod side's Unfollows part first reads it).
  Unfollows? unfollows;

  Future<void> loadUnfollows([Map<String, dynamic> change = const {}]) async {
    if (!features.contains('chatbot.unfollows')) return;
    unfollows = Unfollows.from(await client.ask('chatbot.unfollows', change));
    notifyListeners();
  }

  /// The chat's modes by place (chat.modes.get; empty: this PC can't say).
  Map<String, Map<String, dynamic>> chatModes = {};

  Future<void> loadChatModes() async {
    if (!features.contains('chat.modes')) return;
    final r = await client.ask('chat.modes.get');
    chatModes = {
      for (final e in ((r['places'] as Map?) ?? const {}).entries)
        if (e.value is Map) '${e.key}': (e.value as Map).cast<String, dynamic>(),
    };
    notifyListeners();
  }

  Future<void> _loadChat() async {
    final c = await client.ask('chat.recent');
    final before = List.of(chat);
    chat
      ..clear()
      ..addAll(((c['lines'] as List?) ?? const []).whereType<Map>().map((m) => ChatLine.from(m.cast())));
    _putEventsBack(before);
    reading = (c['reading'] as Map?)?.cast<String, dynamic>() ?? {};
    notifyListeners();
    if (features.contains('chat.status')) await refreshReading();
  }

  /// The PC answers with chat lines only, so follows, subs and raids left the feed each time the phone came back to
  /// it: each one goes back after the line it followed.
  void _putEventsBack(List<ChatLine> before) {
    var at = 0; // events older than every line the PC still has go first
    for (final l in before) {
      if (l.isEvent) {
        chat.insert(at++, l);
      } else if (l.id.isNotEmpty) {
        final found = chat.indexWhere((o) => !o.isEvent && o.platform == l.platform && o.id == l.id, at);
        if (found >= 0) at = found + 1;
      }
    }
    if (chat.length > keep) chat.removeRange(0, chat.length - keep);
  }

  /// chat.status places (connected, connecting, failed, off + why) in chat.recent's reading words, so one status line
  /// reads both.
  static Map<String, dynamic> readingFrom(List places) => {
    for (final p in places.whereType<Map>())
      if ((p['state'] != 'off' || p['why'] is String) && p['platform'] is String)
        p['platform'] as String: switch (p['state']) {
          // read, but the PC has no channel name for this place (Root 1729): say where to set it
          'off' => 'unset: ${p['why']}',
          'connected' => 'live',
          'connecting' => p['why'] is String ? 'waiting: ${p['why']}' : 'connecting',
          _ => 'offline: ${p['why'] ?? 'lost the connection'}',
        },
  };

  /// Go Live On Phone started: the PC's chat readers look for the new stream at once (chat.checkNow, Root 1729), and
  /// again 30 s later as the place's page catches up, like the PC's own Go Live. The PC never goes live itself here.
  void checkChatNow() {
    if (!features.contains('chat.checkNow')) return;
    Future<void> ask() => client.ask('chat.checkNow').then((_) {}, onError: (_) {});
    ask();
    _checkAgain?.cancel();
    _checkAgain = Timer(const Duration(seconds: 30), ask);
  }

  Timer? _checkAgain;

  /// Everyone watching now, added up across the places that say (viewers.counts, about once a minute while live).
  Future<void> refreshViewers() async {
    if (!features.contains('viewers.counts') || !live) {
      if (viewers != null) {
        viewers = null;
        notifyListeners();
      }
      return;
    }
    try {
      final c = await client.ask('viewers.counts');
      int? sum;
      for (final p in ((c['platforms'] as Map?) ?? const {}).values.whereType<Map>()) {
        final n = p['viewers'];
        if (p['live'] == true && n is num) sum = (sum ?? 0) + n.toInt();
      }
      viewers = sum;
      notifyListeners();
    } catch (_) {}
  }

  ChatLine? _find(String platform, String id) {
    for (final l in chat.reversed) {
      if (!l.isEvent && l.platform == platform && l.id == id) return l;
    }
    return null;
  }

  void _pinned(Map<String, dynamic> d) {
    final platform = '${d['platform'] ?? ''}', id = '${d['id'] ?? ''}';
    final until = d['until'] is num ? DateTime.fromMillisecondsSinceEpoch(((d['until'] as num) * 1000).round()) : null;
    pinned = PinnedLine(platform, id, _find(platform, id), until);
    _pinTimer?.cancel();
    if (until != null) {
      _pinTimer = Timer(until.difference(DateTime.now()) + const Duration(milliseconds: 500), () {
        if (pinned?.id == id) {
          pinned = null;
          notifyListeners();
        }
      });
    }
  }

  Timer? _pinTimer;

  /// How each place's chat is doing now (live, connecting, waiting: why, offline: why), for the Chat tab's status
  /// line. Asks for one line only; the lines already here stay.
  Future<void> refreshReading() async {
    try {
      if (features.contains('chat.status')) {
        final c = await client.ask('chat.status');
        reading = _places((c['places'] as List?) ?? const []);
        notifyListeners();
        return;
      }
      final c = await client.ask('chat.recent', {'count': 1});
      final now = (c['reading'] as Map?)?.cast<String, dynamic>();
      if (now != null) {
        reading = now;
        notifyListeners();
      }
    } catch (_) {}
  }

  void _onEvent(ApiEvent e) {
    if (e.name == 'meters') {
      if (_levelWatchers <= 0) return;
      levels.value = {
        for (final l in ((e.data['levels'] as Map?) ?? const {}).entries)
          if (l.value is Map && (l.value as Map)['peakDb'] is num)
            '${l.key}': pow(10, ((l.value as Map)['peakDb'] as num) / 20).toDouble().clamp(0.0, 1.0),
      };
      return;
    }
    switch (e.name) {
      case 'chat.received':
        chat.add(ChatLine.from(e.data));
        chatTotal++;
        if (chat.length > keep) chat.removeRange(0, chat.length - keep);
      case 'chat.deleted':
        chat.removeWhere((l) => !l.isEvent && l.platform == e.data['platform'] && l.id == '${e.data['id']}');
      case 'chat.cleared':
        final user = '${e.data['userId'] ?? ''}';
        chat.removeWhere((l) => !l.isEvent && l.platform == e.data['platform'] && (user.isEmpty || l.userId == user));
      case 'chat.status':
        reading = _places((e.data['places'] as List?) ?? const []);
      case 'chat.pinned':
        _pinned(e.data);
      case 'chat.unpinned':
        if (pinned == null || pinned!.id == '${e.data['id'] ?? pinned!.id}') pinned = null;
      case final name when name.startsWith('alert.'):
        final card = ChatLine.fromAlert(name, e.data);
        if (card == null) return;
        chat.add(card);
        chatTotal++;
        if (chat.length > keep) chat.removeRange(0, chat.length - keep);
      case 'stream.changed' || 'place.changed':
        _loadStream().catchError((_) {});
        return;
      case 'away.changed':
        loadAwayMode().catchError((_) {});
        return;
      case 'record.changed' || 'record.paused':
        _loadRecord().catchError((_) {});
        return;
      case 'sound.changed':
        // a mic Away muted, on again: the PC's away.status says so (micOn), and the bar warns
        if (awayMode) loadAwayMode().catchError((_) {});
        final known = sound('${e.data['id']}');
        if (known == null) {
          loadSounds().catchError((_) {});
          return;
        }
        if (e.data.containsKey('muted')) known.muted = e.data['muted'] == true;
        if (e.data['volumeDb'] case final num db) known.volumeDb = db.toDouble();
      case 'media.changed':
        final known = mediaFile('${e.data['id']}');
        if (known == null) {
          loadMedia().catchError((_) {});
          return;
        }
        if (e.data['state'] != null) known.state = '${e.data['state']}';
      case 'bloom.shown' || 'blooms.changed':
        loadBlooms().catchError((_) {});
        return;
      case 'garden.changed':
        // another garden on the PC: its sounds, media, Phone leaves and commands are other ones, not only its blooms
        // (live try against the PC 2027-01-01: after a switch only the blooms came back)
        PhoneLog.add('link: the PC switched gardens, loading its lists again');
        _loadAll().catchError((_) {});
        return;
      case 'crittercatch.changed':
        critters.changed(e.data['what']);
        return;
      case 'plugins.changed':
        critters.look().catchError((_) {});
        return;
      case 'chat.modes.changed':
        loadChatModes().catchError((_) {});
        return;
      case 'chatbot.unfollows.changed':
        if (unfollows != null) loadUnfollows().catchError((_) {});
        return;
      case 'chatbot.changed':
        // timers paused or Auto Mod flipped, on the PC or from another phone; anything else: read the list again
        final bot = chatBot;
        if (bot == null) return;
        final paused = e.data['timersPaused'], automod = e.data['automod'];
        if (paused is bool) bot.timersPaused = paused;
        if (automod is Map && automod['on'] is bool) bot.automodOn = automod['on'] == true;
        if (automod is bool) bot.automodOn = automod;
        if (paused == null && automod == null) {
          loadChatBot().catchError((_) {});
          return;
        }
      case 'phone.tally':
        // a phone leaf went on or off air (Root PR 1636: checked once a second, sent on change only)
        final code = '${e.data['code'] ?? ''}';
        if (code.isEmpty) return;
        final on = e.data['onAir'] == true;
        final was = onAir[code] == true;
        onAir[code] = on;
        // this phone's own leaf just went on air: one light buzz, like a camera's red tally light
        if (on && !was && _slots.values.any((s) => s.link?.url.pathSegments.lastOrNull == code)) {
          Buzz.mediumImpact();
        }
        notifyListeners();
        return;
      case 'phone.away':
        // Camera From Anywhere changed for a leaf (Root PR 2163): its state, or the switch turned in SprigCast
        final code = '${e.data['code'] ?? ''}';
        if (code.isEmpty) return;
        readAway({
          'cameras': [
            {'code': code, 'name': leafNames[code] ?? '', 'away': e.data},
          ],
        }).catchError((_) {});
        return;
      case 'phone.usb':
        // a phone was just plugged in and linked by cable (Root PR 1617; the PC looks every 5 s): try moving over.
        // It may be another phone; then the quick try misses and Wi-Fi stays (at most once a minute).
        if (e.data['usb'] == true) client.preferUsb();
        return;
      case 'phone.keyframe' || 'phone.health':
        // for whichever of this phone's shares goes to that leaf (the leaf's code ends its link address)
        final code = '${e.data['code'] ?? ''}';
        for (final slot in _slots.values) {
          final sender = slot.sender;
          if (sender == null || code.isEmpty || slot.link?.url.pathSegments.lastOrNull != code) continue;
          if (e.name == 'phone.keyframe') {
            sender.keyframe();
          } else {
            sender.health(((e.data['behindMs'] as num?) ?? 0).toInt());
          }
        }
        return;
      default:
        return;
    }
    notifyListeners();
  }

  /// Platforms chat is read from now, for the reply picker.
  List<String> get chatPlatforms {
    final from = reading.keys.where((p) => reading[p] != null).toList();
    return from.isEmpty ? const ['twitch', 'youtube', 'kick'] : from;
  }

  /// TikTok's own word in chat.status: whether Send TikTok Chat is on there (null: a PC that doesn't say).
  bool? _tiktokSend;

  Map<String, dynamic> _places(List places) {
    _tiktokSend = null;
    final named = <String, String>{};
    for (final p in places.whereType<Map>()) {
      if (p['platform'] == 'tiktok') _tiktokSend = p['send'] == true;
      if (p['platform'] is String && p['channel'] is String && '${p['channel']}'.trim().isNotEmpty) {
        named[p['platform'] as String] = '${p['channel']}'.trim();
      }
    }
    if (named.isNotEmpty) unawaited(awayChannels.keep(named));
    return readingFrom(places);
  }

  // Control From Anywhere (user 2027-01-01, Honeysuckle's link boards) ------------------------------------------

  /// The link secret for Control From Anywhere, kept in secure storage (never in the backup, never logged).
  AnywhereKeeper anywhereKeeper = AnywhereKeeper();

  /// Control From Anywhere is on for this phone (the switch lives on the PC).
  bool get anywhereOn => client.away != null;

  /// The link runs through the room now: the Anywhere mark shows, and home-only keys leave their slot empty.
  bool get viaAnywhere => link == Link.connected && client.viaAnywhere;

  /// Through the room, the PC isn't in it: PC Offline (the stream may have ended).
  bool get pcOffline => anywhereOn && link != Link.connected && client.pcInRoom == false;

  /// When the link went while the PC was live (PC Offline says "It was live at …"); null otherwise.
  DateTime? lastLiveAt;

  /// The PC turned Control From Anywhere off while this phone was away: Switched Off.
  bool anywhereSwitchedOff = false;

  /// How the PC takes [action] from here now: everything at home; through the room, its away rules (home-only keys
  /// leave an empty slot, Go Live, End and Stop Recording open the hold sheet).
  AwayRule ruleFor(String action, {String? hotkey}) =>
      viaAnywhere ? awayRule(action, hotkey: hotkey) : AwayRule.allowed;

  Future<void> _anywhereFromStore() async {
    final kept = await anywhereKeeper.read().catchError((_) => null);
    if (kept == null || client.closed || _gone) return client.awayRead();
    client.away = AwayNames(kept.secret);
    client.awayServer = kept.server;
    alertsKeep?.call(kept.secret);
    client.awayRead();
    notifyListeners();
  }

  /// On the home link: the PC says whether Control From Anywhere is on for this phone, with its secret.
  Future<void> _anywhereAsk() async {
    // (a PC that has Control From Anywhere says so in app.info's features; an older one isn't asked)
    if (!features.contains('phone.anywhere') || _gone) return;
    try {
      await _anywhereTake(await client.ask('phone.anywhere'));
    } catch (_) {}
  }

  /// Get Ready's Turn On (home link only): the PC asks "Control From Anywhere?" and answers waiting until the
  /// streamer picks (Honeysuckle's PR 3228: ask again every 2 s; Not Now or 60 s = declined). True once it's on.
  Future<bool> askAnywhereOn() async {
    PhoneLog.add('link: asked the PC to turn on Control From Anywhere');
    var a = await client.ask('phone.anywhere', {'on': true});
    final until = DateTime.now().add(const Duration(seconds: 75));
    while (a['waiting'] == true && !_gone) {
      if (DateTime.now().isAfter(until)) throw ApiError('declined', t('Not Sent'));
      await Future<void>.delayed(const Duration(seconds: 2));
      a = await client.ask('phone.anywhere', {'on': true});
    }
    if (_gone) return false;
    await _anywhereTake(a);
    // an older PC just says off: the same as Not Now
    if (!anywhereOn) throw ApiError('declined', t('Not Sent'));
    return true;
  }

  Future<void> _anywhereTake(Map<String, dynamic> a) async {
    {
      final secret = a['on'] == true && a['secret'] is String ? AwayNames.secretFrom('${a['secret']}') : null;
      if (secret == null) {
        if (anywhereOn) PhoneLog.add('link: Control From Anywhere is off on the PC');
        return await _anywhereForget();
      }
      final server =
          a['server'] is String &&
              ('${a['server']}'.startsWith('https://') || '${a['server']}'.startsWith('http://127.0.0.1:'))
          ? '${a['server']}'
          : 'https://away.slothbloom.com';
      anywhereSwitchedOff = false;
      final fresh = await anywhereKeeper.keep(secret, server);
      client.away = AwayNames(secret);
      client.awayServer = server;
      if (fresh) {
        PhoneLog.add('link: Control From Anywhere is on for this phone'); // never the secret or the room
        alertsKeep?.call(secret);
      }
      if (!_gone) notifyListeners();
    }
  }

  Future<void> _anywhereForget() async {
    final had = client.away != null;
    client.away = null;
    await anywhereKeeper.forget();
    if (had) alertsForget?.call();
    if (!_gone) notifyListeners();
  }

  bool _gone = false; // disposed: late answers change nothing

  void _anywhereTurnedOff() {
    anywhereSwitchedOff = true;
    unawaited(_anywhereForget());
  }

  /// The phone's own alerts keep what they need (the alert key: Keychain on iPhone, sealed by the Keystore on Android),
  /// and forget it with the link (lib/phone_alerts.dart AlertsLink).
  void Function(List<int> secret)? alertsKeep;
  void Function()? alertsForget;

  /// The PC's public channel names, kept from chat.status on home Wi-Fi, so the Chat tab can read chat itself when the
  /// PC can't be reached (user 2027-01-01: chat on mobile data while the PC is live).
  AwayChannels awayChannels = AwayChannels();

  /// This phone is away from the PC's network (mobile data, or another Wi-Fi), not just waiting for SprigCast to open.
  bool get awayFromPc =>
      link == Link.needsWifi ||
      (link == Link.reconnecting && (client.why == Why.elsewhere || client.why == Why.offWifi || notHome));

  /// Whether chat.send takes this place: TikTok only while the PC writes there (Tools, TikFinity, Send TikTok Chat).
  bool canSendTo(String platform) =>
      platform != 'tiktok' || (features.contains('chat.send.tiktok') && (_tiktokSend ?? true));

  /// Places Send To offers.
  List<String> get sendPlatforms => chatPlatforms.where(canSendTo).toList();

  /// TikTok takes 150 letters a message (TikFinity); the rest 500.
  static int sendMax(String platform) => platform == 'tiktok' ? 150 : 500;

  void _sightChanged() {
    _restTimer?.cancel();
    if (PhoneLog.away.value) return _restLater();
    if (live && link == Link.connected) _loadStream().catchError((_) {}); // asked less often while away
    if (client.held) PhoneLog.add('link: back in sight, trying now');
    client.backInSight();
  }

  /// Out of sight this long with nothing running, the link to the PC rests (the battery): not while live or recording,
  /// and not while the phone streams, shares or is in a friend's call.
  static const restAfter = Duration(minutes: 5);
  Timer? _restTimer;

  void _restLater() {
    _restTimer = Timer(restAfter, () {
      if (!live && !recording && !KeepAwake.busy) client.rest();
      if (link == Link.connected) _restLater(); // busy: looked at again later
    });
  }

  /// The phone joined or switched networks: a lost link tries now, and one that looks up is asked. Out of sight it
  /// waits as before, unless a share needs it.
  void _networkChanged(bool online) {
    if (!online || PhoneLog.away.value && !client.keepTrying()) return;
    if (client.viaAnywhere) {
      unawaited(client.tryHome()); // back on the home Wi-Fi: the home link takes over from the room
      return;
    }
    if (client.state != Link.connected) PhoneLog.add('link: the network changed, trying now');
    client.backInSight();
  }

  @override
  void dispose() {
    _gone = true;
    PhoneLog.away.removeListener(_sightChanged);
    PcFinder.unwatch(this);
    _restTimer?.cancel();
    _healthTimer?.cancel();
    _unsureTimer?.cancel();
    _batteryLater?.cancel();
    _watchBattery(false); // the phone stops telling a model that's gone
    _pinTimer?.cancel();
    _checkAgain?.cancel();
    logs.dispose();
    critters.dispose();
    for (final slot in _slots.values) {
      slot.dispose();
    }
    for (final s in _subs) {
      s.cancel();
    }
    client.close();
    super.dispose();
  }
}

/// One Chat Bot command as chatbot.list names it ("!discord"), who may use it, and what else it does.
class BotCommand {
  const BotCommand(
    this.name, {
    this.about = '',
    this.level = 'everyone',
    this.alsoDoes = const [],
    this.on = true,
    this.group = '',
    this.asks = '',
    this.places = const [],
  });
  final String name, about, level, group;

  /// Where its reply is said (twitch, youtube, kick, tiktok); empty on PCs that don't say.
  final List<String> places;

  /// "user" or "words" when the reply needs them ({target}, {args}, {1}..{9}): the phone asks before sending.
  final String asks;
  final List<String> alsoDoes;
  final bool on;

  /// Saves a clip too: a Clip key, not a Chat key.
  bool get clips => alsoDoes.any((a) => a == 'clip' || a.toLowerCase().startsWith('saves a clip'));
}

/// One timed message (chatbot.list timers).
class BotTimer {
  const BotTimer(this.id, this.name, {this.everyMin = 0, this.on = true, this.places = const []});
  final String id, name;
  final int everyMin;
  final bool on;
  final List<String> places;
}

/// chatbot.unfollows (Twitch only): tracking on, the account, the last look and who left.
class Unfollows {
  Unfollows({
    this.on = false,
    this.login = '',
    this.checked = 0,
    this.followers = 0,
    this.problem = '',
    this.lines = const [],
  });
  final bool on;
  final String login, problem;
  final int checked, followers;
  final List<({String id, String name, int left, int back})> lines;

  factory Unfollows.from(Map<String, dynamic> r) => Unfollows(
    on: r['on'] == true,
    login: '${r['login'] ?? ''}',
    checked: (r['checked'] as num?)?.toInt() ?? 0,
    followers: (r['followers'] as num?)?.toInt() ?? 0,
    problem: '${r['problem'] ?? ''}',
    lines: [
      for (final u in ((r['unfollows'] as List?) ?? const []).whereType<Map>())
        (
          id: '${u['id'] ?? ''}',
          name: '${u['name'] ?? ''}',
          left: (u['left'] as num?)?.toInt() ?? 0,
          back: (u['back'] as num?)?.toInt() ?? 0,
        ),
    ],
  );
}

/// A list of words from the PC: a list, or one string joined with ", " (chatbot.list's alsoDoes).
List<String> _words(Object? v) => switch (v) {
  List l => [for (final a in l) '$a'],
  String s when s.trim().isNotEmpty => s.split(', ').map((a) => a.trim()).where((a) => a.isNotEmpty).toList(),
  _ => const [],
};

/// chatbot.list: the commands, how many timers there are, whether they are paused, and Auto Mod on or off.
class ChatBot {
  ChatBot({
    required this.commands,
    required this.timers,
    required this.timersPaused,
    required this.automodOn,
    this.timerList = const [],
  });
  final List<BotCommand> commands;

  /// How many timed messages are on.
  final int timers;
  final List<BotTimer> timerList;
  bool timersPaused, automodOn;

  factory ChatBot.from(Map<String, dynamic> r) => ChatBot(
    commands: [
      for (final c in ((r['commands'] as List?) ?? const []).whereType<Map>())
        BotCommand(
          '${c['name']}',
          about: '${c['about'] ?? ''}',
          level: '${c['level'] ?? 'everyone'}',
          alsoDoes: _words(c['alsoDoes']),
          on: c['on'] != false,
          group: '${c['group'] ?? ''}',
          asks: '${c['asks'] ?? ''}',
          places: _words(c['places']),
        ),
    ],
    timers: ((r['timers'] as List?) ?? const []).whereType<Map>().where((t) => t['on'] != false).length,
    timerList: [
      for (final t in ((r['timers'] as List?) ?? const []).whereType<Map>())
        BotTimer(
          '${t['id'] ?? ''}',
          '${t['name'] ?? ''}',
          everyMin: (t['everyMin'] as num?)?.toInt() ?? 0,
          on: t['on'] != false,
          places: _words(t['places']),
        ),
    ],
    timersPaused: r['timersPaused'] == true,
    automodOn: (r['automod'] as Map?)?['on'] == true,
  );
}

/// The phone's own layout of the Bot tab: key order (by command name; new commands go at the end), hidden keys,
/// a color per key, and up to [mostQuick] commands shown above the chat box.
class BotLayout {
  BotLayout({List<String>? order, Set<String>? hidden, List<String>? quick, Map<String, int>? colors})
    : order = order ?? [],
      hidden = hidden ?? {},
      quick = quick ?? [],
      colors = colors ?? {};
  final List<String> order;
  final Set<String> hidden;
  final List<String> quick;
  final Map<String, int> colors;

  static const mostQuick = 5;
  static const _key = 'bot.layout';
  static const _s = FlutterSecureStorage();

  /// The commands in the phone's order: known ones as placed, then any new ones in the PC's order.
  List<BotCommand> sorted(List<BotCommand> commands) {
    final at = {for (final (i, n) in order.indexed) n: i};
    final known = [
      for (final c in commands)
        if (at.containsKey(c.name)) c,
    ]..sort((a, b) => at[a.name]!.compareTo(at[b.name]!));
    return [
      ...known,
      for (final c in commands)
        if (!at.containsKey(c.name)) c,
    ];
  }

  /// The starred commands that still exist and are on, in the order picked.
  List<BotCommand> quickOf(List<BotCommand> commands) => [
    for (final n in quick) ?commands.where((c) => c.on && c.name == n).firstOrNull,
  ];

  BotLayout copy() => BotLayout(order: [...order], hidden: {...hidden}, quick: [...quick], colors: {...colors});

  static Future<BotLayout> load() async {
    try {
      final raw = await _s.read(key: _key);
      if (raw == null) return BotLayout();
      final j = jsonDecode(raw) as Map;
      List<String> list(Object? v) => ((v as List?) ?? const []).map((e) => '$e').toList();
      return BotLayout(
        order: list(j['order']),
        hidden: list(j['hidden']).toSet(),
        quick: list(j['quick']).take(mostQuick).toList(),
        colors: {for (final e in ((j['colors'] as Map?) ?? const {}).entries) '${e.key}': (e.value as num).toInt()},
      );
    } catch (_) {
      return BotLayout();
    }
  }

  Future<void> save() => _s
      .write(
        key: _key,
        value: jsonEncode({
          'order': order,
          'hidden': [...hidden],
          'quick': quick,
          'colors': colors,
        }),
      )
      .catchError((_) {});
}

/// The channels the PC reads, by place ({'twitch': login, 'kick': slug, 'youtube': '@name'}): public names only,
/// kept in the phone's secure storage with the pairing, gone when the PC forgets this phone.
class AwayChannels {
  AwayChannels({FlutterSecureStorage? store}) : _store = store ?? const FlutterSecureStorage();
  final FlutterSecureStorage _store;
  static const key = 'chat.channels';
  Map<String, String>? _known;

  Future<Map<String, String>> read() async {
    if (_known case final k?) return k;
    try {
      final raw = await _store.read(key: key);
      final m = raw == null ? const {} : jsonDecode(raw);
      return _known = {
        for (final e in (m is Map ? m : const {}).entries)
          if (e.value is String && '${e.value}'.isNotEmpty) '${e.key}': '${e.value}',
      };
    } catch (_) {
      return _known = {};
    }
  }

  Future<void> keep(Map<String, String> names) async {
    final had = await read();
    if (mapEquals(had, names)) return;
    _known = Map.of(names);
    PhoneLog.add('chat: channels for away from home kept (${names.keys.join(', ')})'); // places only, never names
    try {
      await _store.write(key: key, value: jsonEncode(names));
    } catch (_) {}
  }

  Future<void> forget() async {
    _known = {};
    try {
      await _store.delete(key: key);
    } catch (_) {}
  }
}

/// The Control From Anywhere secret and server, in the phone's secure storage (Keystore / Keychain, this device only),
/// gone when the PC forgets this phone or turns the switch off.
class AnywhereKeeper {
  AnywhereKeeper({FlutterSecureStorage? store}) : _store = store ?? const FlutterSecureStorage();
  final FlutterSecureStorage _store;
  static const secretKey = 'anywhere.secret', serverKey = 'anywhere.server';
  String? _had;

  Future<({List<int> secret, String server})?> read() async {
    try {
      final raw = await _store.read(key: secretKey);
      final secret = raw == null ? null : AwayNames.secretFrom(raw);
      if (secret == null) return null;
      _had = raw;
      return (secret: secret, server: await _store.read(key: serverKey) ?? 'https://away.slothbloom.com');
    } catch (_) {
      return null;
    }
  }

  /// Keeps the secret; true when it is new (the first time, or the PC made a fresh one).
  Future<bool> keep(List<int> secret, String server) async {
    final text = base64Url.encode(secret).replaceAll('=', '');
    if (text == _had) return false;
    _had = text;
    try {
      await _store.write(key: secretKey, value: text);
      await _store.write(key: serverKey, value: server);
    } catch (_) {}
    return true;
  }

  Future<void> forget() async {
    _had = null;
    try {
      await _store.delete(key: secretKey);
      await _store.delete(key: serverKey);
    } catch (_) {}
  }
}
