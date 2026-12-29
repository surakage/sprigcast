import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

import '../i18n.dart';
import '../log.dart';

/// One of the PC's voices (core/voices.py) that the phone can run (assets/fun/voices.json, tool/fun_pack.py).
class FunVoice {
  FunVoice(this.id, this.name, this.group, this.blurb, this.recipe, {this.icon = ''});
  final String id, name, group, blurb;

  /// Its drawn picture: assets/fun/voices/(icon).webp (the PC's Voices art).
  final String icon;

  /// What goes to the phone: {pitch, formant, mix, level, blocks}.
  final Map<String, dynamic> recipe;

  static FunVoice from(Map<String, dynamic> j) =>
      FunVoice('${j['id']}', '${j['name']}', '${j['group']}', '${j['blurb'] ?? ''}', {
        for (final k in const ['pitch', 'formant', 'mix', 'level', 'blocks']) k: j[k],
      }, icon: '${j['icon'] ?? ''}');
}

/// One of the sound board's own sounds (assets/fun/sounds/), made from waves, no recordings.
class FunSound {
  FunSound(this.id, this.name, this.mood);
  final String id, name, mood;
}

/// Go Live's Fun sheet (user 2026-12-29: "beauty filters, and other face filters along with a voice changer n a
/// sound board for the go live side of the app"): the voice the mic goes out in, sounds tapped into the stream, and
/// (later) beauty and face filters on the camera. The phone gets the whole state each time ([send]), so a restart,
/// a flip or coming back to the app puts it all back. Sounds go into the stream only, never out of the speaker.
class GoFun extends ChangeNotifier {
  GoFun(this._ch);
  final MethodChannel _ch;

  /// What this phone can do ({voice, sounds, beauty, face}); anything missing is hidden.
  Map<String, bool> can = const {};
  List<FunVoice> voices = const [];
  List<String> voiceGroups = const [];
  List<FunSound> sounds = const [];
  String? voiceId;
  final Set<String> playing = {};

  /// A playing sound's start and length, for its pad's progress bar.
  final Map<String, (DateTime, int)> lengths = {};

  /// The panel's tab, kept for next time ('face', 'voice', 'sounds'), and the sound board's level (0-1).
  String tab = 'face';
  double volume = 0.8;
  bool _loaded = false;

  /// Moods in the order they show (the sound board's, user 2026-12-24 "funny, scary etc").
  List<String> get moods => {for (final s in sounds) s.mood}.toList();

  /// What's on, for the chip at the top ("Deep"); empty when nothing is.
  String get onWords => voice == null ? '' : t(voice!.name);

  FunVoice? get voice => voices.where((v) => v.id == voiceId).firstOrNull;
  bool get any => (can['voice'] ?? false) || (can['sounds'] ?? false);

  /// Reads the voices and sounds once, and asks the phone what it can do for this stream's [source] (an iPhone
  /// sharing its screen can do none of it).
  Future<void> load(String source, {AssetBundle? bundle}) async {
    final b = bundle ?? rootBundle;
    if (!_loaded) {
      try {
        final v = jsonDecode(await b.loadString('assets/fun/voices.json')) as Map<String, dynamic>;
        voices = [for (final j in v['voices'] as List) FunVoice.from(Map<String, dynamic>.from(j as Map))];
        voiceGroups = [for (final g in (v['groups'] as List? ?? const [])) '$g'];
        final s = jsonDecode(await b.loadString('assets/fun/sounds.json')) as Map<String, dynamic>;
        sounds = [for (final j in s['sounds'] as List) FunSound('${(j as Map)['id']}', '${j['name']}', '${j['mood']}')];
      } catch (e) {
        PhoneLog.add('go live: fun sheet not read ($e)');
      }
    }
    try {
      final r = await _ch.invokeMapMethod<String, dynamic>('effects', {'source': source});
      can = {
        for (final e in (r ?? const {}).entries)
          if (e.value is bool) e.key: e.value == true,
      };
    } catch (_) {
      can = const {}; // an older phone side: nothing to offer
    }
    _loaded = true;
    notifyListeners();
  }

  /// Puts on a voice (null: the streamer's own).
  Future<void> setVoice(String? id) async {
    if (id == voiceId) return;
    voiceId = id;
    PhoneLog.add('go live: voice ${id ?? 'off'}');
    notifyListeners();
    await send();
  }

  /// The whole state to the phone (after Go Live starts, and whenever it changes).
  Future<void> send() async {
    await _ch.invokeMethod('fx', {'voice': voice?.recipe, 'beauty': null, 'face': null}).catchError((_) => null);
  }

  /// Taps a sound: plays it from the start (again if it was playing).
  Future<void> play(FunSound s) async {
    final path = await _file(s.id);
    if (path == null) return;
    playing.add(s.id);
    notifyListeners();
    await _ch.invokeMethod('soundPlay', {'id': s.id, 'path': path, 'volume': volume}).catchError((_) => null);
  }

  Future<void> stop([String? id]) async {
    if (id == null) {
      playing.clear();
      lengths.clear();
    } else {
      playing.remove(id);
      lengths.remove(id);
    }
    notifyListeners();
    await _ch.invokeMethod('soundStop', {'id': id}).catchError((_) => null);
  }

  /// The phone's answer: a sound started or ended.
  void onSound(Map<String, dynamic> e) {
    final id = '${e['id']}';
    final on = e['playing'] == true;
    if (on) {
      playing.add(id);
      lengths[id] = (DateTime.now(), (e['ms'] as num?)?.toInt() ?? 0);
    } else {
      playing.remove(id);
      lengths.remove(id);
    }
    notifyListeners();
  }

  /// After a stream: the voice stays picked for the next one, nothing keeps playing.
  void ended() {
    if (playing.isEmpty) return;
    playing.clear();
    lengths.clear();
    notifyListeners();
  }

  // The phone reads sounds from files: each one copied out of the app once.
  final Map<String, String> _files = {};
  @visibleForTesting
  static Future<Directory> Function() folder = () async => Directory('${(await getTemporaryDirectory()).path}/fun');

  Future<String?> _file(String id) async {
    final have = _files[id];
    if (have != null) return have;
    try {
      final dir = await folder();
      await dir.create(recursive: true);
      final f = File('${dir.path}/$id.m4a');
      if (!await f.exists()) {
        final data = await rootBundle.load('assets/fun/sounds/$id.m4a');
        await f.writeAsBytes(data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes), flush: true);
      }
      return _files[id] = f.path;
    } catch (e) {
      PhoneLog.add('go live: sound $id not ready ($e)');
      return null;
    }
  }
}

/// A voice group's or mood's name on screen.
String funGroupName(String g) => t(g);
