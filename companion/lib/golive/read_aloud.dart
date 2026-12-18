// Read Chat Aloud (user 2026-12-11): new chat lines spoken into the streamer's headphones while streaming from the
// phone. Only with headphones: the phone's speaker would reach the mic and the stream would hear it ("in the headsets
// its hard to pick up audio from the headphones to the mic compared to the phone that picks everything up").
// The phone does the speaking (Android ReadAloud.kt, iPhone the same channel): channel sprigcast/readAloud,
// headphones -> bool, say {text}, stop; the phone calls headphones {on} on every change and done after each line.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart' show ChangeNotifier, visibleForTesting;

import '../api/model.dart' show ChatLine;
import '../log.dart';
import '../i18n.dart';

class ReadAloud extends ChangeNotifier {
  ReadAloud({MethodChannel? channel, FlutterSecureStorage? store})
    : _ch = channel ?? const MethodChannel('sprigcast/readAloud'),
      _store = store ?? const FlutterSecureStorage();

  final MethodChannel _ch;
  final FlutterSecureStorage _store;

  /// The streamer's switch (kept), off until turned on.
  bool on = false;

  /// Headphones connected now; nothing is spoken without them.
  bool headphones = false;

  /// Lines waiting to be spoken; a fast chat keeps only the newest few so the voice never falls far behind.
  final List<String> waiting = [];
  static const most = 3;
  bool _speaking = false;
  bool _loaded = false;
  final Set<String> _seen = {};
  bool _primed = false;

  Future<void> load() async {
    if (_loaded) return;
    _loaded = true;
    _ch.setMethodCallHandler((call) async {
      if (call.method == 'headphones') {
        _setHeadphones((call.arguments as Map?)?['on'] == true);
      } else if (call.method == 'done') {
        _speaking = false;
        _next();
      } else if (call.method == 'volume') {
        _setVolume((call.arguments as Map?)?['pct'] as int?);
      }
    });
    on = await _store.read(key: 'chat.readAloud').catchError((_) => null) == 'on';
    route = await _store.read(key: 'chat.readAloud.route').catchError((_) => null) == 'engine' ? 'engine' : 'direct';
    _ch.invokeMethod('route', {'mode': route}).catchError((_) {});
    try {
      headphones = await _ch.invokeMethod<bool>('headphones') ?? false;
    } catch (_) {
      headphones = false; // a phone build without it: the switch says headphones are needed
    }
    await checkVolume();
    notifyListeners();
  }

  /// The phone's media volume in percent (what the speech plays at), or null where the phone can't say.
  /// S26 2026-12-13: nothing heard all stream; a volume left at 0 is silent with no other sign, so the switch says so.
  int? volume;

  bool get silent => volume == 0;

  Future<void> checkVolume() async {
    try {
      _setVolume(await _ch.invokeMethod<int>('volume'));
    } catch (_) {
      // iPhone builds without it: no volume line
    }
  }

  void _setVolume(int? pct) {
    if (pct == volume) return;
    final had = volume;
    volume = pct;
    if (had != null && on) PhoneLog.add('read aloud: phone volume ${pct ?? '?'}%');
    notifyListeners();
  }

  /// Where the voice plays (user 2026-12-15, S26 + Bluetooth earbuds: the engine said it played, nothing heard):
  /// 'direct' = the phone plays it on the headphones themselves, 'engine' = the speech engine plays it.
  String route = 'direct';

  /// Test Voice's "Did You Hear It?": No tries the other way and says the test line again; the pick is kept.
  Future<String> heard(bool yes) async {
    if (yes) {
      PhoneLog.add('read aloud: test heard ($route)');
      return t('Good. Chat Will Sound Like That');
    }
    route = route == 'direct' ? 'engine' : 'direct';
    PhoneLog.add('read aloud: test not heard; trying $route');
    await _store.write(key: 'chat.readAloud.route', value: route).catchError((_) {});
    await _ch.invokeMethod('route', {'mode': route}).catchError((_) {});
    notifyListeners();
    final words = await test();
    return words == t('Playing A Test Line') ? t('Trying Another Way. Listen Again') : words;
  }

  /// "Test Voice" on the switch: one line said now, so the streamer knows it works before going live.
  Future<String> test() async {
    await checkVolume();
    if (!headphones) return t('Connect Headphones First');
    if (silent) return t('Phone Volume Is At 0. Turn It Up');
    PhoneLog.add('read aloud: test line (volume ${volume ?? '?'}%, $route)');
    _hush();
    _speaking = true;
    final mine = ++_line;
    try {
      await _ch.invokeMethod('say', {'text': t('Read Chat Aloud is on. Chat sounds like this.'), 'log': true});
    } catch (_) {
      _speaking = false;
      return t('This Phone Could Not Speak');
    }
    Future<void>.delayed(stuckAfter, () {
      if (_speaking && mine == _line) _speaking = false;
    });
    return t('Playing A Test Line');
  }

  /// Speaking right now (switch on and headphones in).
  bool get active => on && headphones;

  Future<void> toggle() async {
    on = !on;
    PhoneLog.add('read aloud: ${on ? 'on' : 'off'} (headphones ${headphones ? 'in' : 'out'})');
    if (!on) _hush();
    if (on) checkVolume();
    notifyListeners();
    await _store.write(key: 'chat.readAloud', value: on ? 'on' : 'off').catchError((_) {});
  }

  void _setHeadphones(bool now) {
    if (now == headphones) return;
    headphones = now;
    PhoneLog.add('read aloud: headphones ${now ? 'in' : 'out'}');
    if (!now) _hush();
    notifyListeners();
  }

  void _hush() {
    waiting.clear();
    _speaking = false;
    _ch.invokeMethod('stop').catchError((_) {});
  }

  /// A stream starts: what's already in the chat stays unread.
  void start(List<ChatLine> lines) {
    PhoneLog.add(
      'read aloud: stream start, switch ${on ? 'on' : 'off'}, headphones ${headphones ? 'in' : 'out'}, '
      'volume ${volume ?? '?'}%',
    );
    checkVolume();
    _seen.clear();
    _primed = false;
    feed(lines);
  }

  /// The stream ended: stop mid-line and forget the queue.
  void stopReading() {
    if (_read > 0 || _skipped > 0) PhoneLog.add('read aloud: read $_read lines, skipped $_skipped this stream');
    _read = 0;
    _skipped = 0;
    _hush();
  }

  int _read = 0;
  int _skipped = 0;

  /// The chat as it is now: lines not seen before are spoken. The first look only marks what's already there.
  void feed(List<ChatLine> lines) {
    final fresh = <ChatLine>[];
    for (final l in lines) {
      if (_seen.add('${l.platform}|${l.id}|${l.user}|${l.text}')) fresh.add(l);
    }
    if (!_primed) {
      _primed = true;
      return;
    }
    if (!active) return;
    for (final l in fresh) {
      final words = spoken(l);
      if (words != null) {
        waiting.add(words);
      } else {
        _skipped++;
      }
    }
    if (waiting.length > most) waiting.removeRange(0, waiting.length - most);
    _next();
  }

  void _next() {
    if (_speaking || waiting.isEmpty || !active) return;
    _speaking = true;
    final first = _read++ == 0;
    if (first) PhoneLog.add('read aloud: first line handed to the speech engine (volume ${volume ?? '?'}%)');
    final mine = ++_line;
    // the phone logs how the first line of each stream went (started, finished, error code, where it played)
    _ch.invokeMethod('say', {'text': waiting.removeAt(0), 'log': first}).catchError((_) {
      _speaking = false;
    });
    // never stuck on a line the phone never finished (a speech engine that didn't start kept reading off for good)
    Future<void>.delayed(stuckAfter, () {
      if (_speaking && mine == _line) {
        PhoneLog.add('read aloud: no "done" after ${stuckAfter.inSeconds} s, moving on');
        _speaking = false;
        _next();
      }
    });
  }

  int _line = 0;
  @visibleForTesting
  static Duration stuckAfter = const Duration(seconds: 20);

  /// What is said for [l], or null to skip it: events, commands, links and emote-only lines are skipped; long ones
  /// are cut.
  @visibleForTesting
  static String? spoken(ChatLine l) {
    if (l.isEvent || l.notice) return null;
    if (l.text.trim().isEmpty || l.text.trim().startsWith('!')) return null;
    // emotes by name read as noise: only the word pieces are spoken
    var text = l.parts.isEmpty ? l.text : l.parts.where((p) => !p.isEmote).map((p) => p.text).join();
    text = text.replaceAll(RegExp(r'https?://\S+|www\.\S+'), ' ').replaceAll(RegExp(r'\s+'), ' ').trim();
    if (!RegExp(r'\p{L}', unicode: true).hasMatch(text)) return null;
    if (text.length > 160) text = '${text.substring(0, 157)}…';
    return '${l.user}: $text';
  }
}

ReadAloud? _readAloud;
ReadAloud get readAloud => _readAloud ??= (ReadAloud()..load());
