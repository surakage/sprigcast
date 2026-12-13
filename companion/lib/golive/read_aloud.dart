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
      }
    });
    on = await _store.read(key: 'chat.readAloud').catchError((_) => null) == 'on';
    try {
      headphones = await _ch.invokeMethod<bool>('headphones') ?? false;
    } catch (_) {
      headphones = false; // a phone build without it: the switch says headphones are needed
    }
    notifyListeners();
  }

  /// Speaking right now (switch on and headphones in).
  bool get active => on && headphones;

  Future<void> toggle() async {
    on = !on;
    PhoneLog.add('read aloud: ${on ? 'on' : 'off'} (headphones ${headphones ? 'in' : 'out'})');
    if (!on) _hush();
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
    PhoneLog.add('read aloud: stream start, switch ${on ? 'on' : 'off'}, headphones ${headphones ? 'in' : 'out'}');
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
    if (_read++ == 0) PhoneLog.add('read aloud: first line handed to the speech engine');
    final mine = ++_line;
    _ch.invokeMethod('say', {'text': waiting.removeAt(0)}).catchError((_) {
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
