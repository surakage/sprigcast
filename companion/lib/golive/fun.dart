import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:path_provider/path_provider.dart';

import '../i18n.dart';
import '../log.dart';
import 'phone_live.dart' show goSetupChanged;

/// One of the PC's voices (core/voices.py) that the phone can run (assets/fun/voices.json, tool/fun_pack.py).
class FunVoice {
  FunVoice(this.id, this.name, this.group, this.blurb, this.recipe, {this.icon = ''});
  final String id, name, group, blurb;

  /// The PC's picture name for it (the phone draws a plain icon instead).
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

/// One of the Face tab's pictures on the face (assets/face/faces.json, tool/face_pack.py): a face paint or something
/// worn from the PC's Critter Faces, or one of its beauty looks' makeup. [tile]: the PC's Preview person wearing it.
class FunFace {
  FunFace(this.id, this.name, this.group, this.paint, this.deep, {this.makeup = false, this.fruit, this.critter});
  final String id, name, group, paint;

  /// A fruit to become (its pictures and layout, as faces.json has them; the phone reads it whole).
  final Map<String, dynamic>? fruit;

  /// A critter's ears and mane, drawn under its paint (as faces.json has them; the phone reads it whole).
  final Map<String, dynamic>? critter;

  /// The copy for deep skin, if it has one (picked on the phone from the face's own brightness).
  final String? deep;

  /// A beauty look's makeup: goes under any touch-up, as the PC's.
  final bool makeup;
  String get tile => 'assets/face/tiles/$id.webp';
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
  List<FunFace> faces = const [];
  String? voiceId;

  /// The Face tab: the picked filter (null: Off), and the touch-up sliders (0 = off; Petal's board: Smooth Skin,
  /// Brighten). They go together.
  String? faceId;
  double smooth = 0, brighten = 0;

  /// Whether the phone sees a face now (null: not looked yet, or nothing on). Petal: never let a filter go quietly,
  /// some people wear one to hide their face, so a lost face is said on the chip too.
  bool? faceSeen;

  /// Something on the face is on, and the face isn't seen: the stream shows the plain camera until it's back.
  bool get faceLost => _faceShows && faceSeen == false && (face != null || smooth > 0 || brighten > 0);
  final Set<String> playing = {};

  /// A playing sound's start and length, for its pad's progress bar.
  final Map<String, (DateTime, int)> lengths = {};

  /// The panel's tab, kept for next time ('face', 'voice', 'sounds'), and the sound board's level (0-1).
  String tab = 'face';
  double volume = 0.8;
  bool _loaded = false;

  /// The picks are kept (user 2027-01-01, with Petal: Effects go in the account's phone backup), so the next Go Live
  /// starts with them. Tests swap the store.
  static FlutterSecureStorage store = const FlutterSecureStorage();
  bool _read = false;

  void _keep(String key, String? value) {
    final k = 'golive.fx.$key';
    (value == null ? store.delete(key: k) : store.write(key: k, value: value)).catchError((_) {});
    goSetupChanged?.call(k);
  }

  /// Whether the next stream starts with a face filter on (Stream Mode says Battery Saver leaves it on).
  Future<bool> keepsFace() async {
    if (_read) return faceId != null;
    try {
      return (await store.read(key: 'golive.fx.face'))?.isNotEmpty ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> _readPicks() async {
    if (_read) return;
    _read = true;
    try {
      final all = await store.readAll();
      final v = all['golive.fx.voice'], f = all['golive.fx.face'];
      if (v != null && voices.any((x) => x.id == v)) voiceId = v;
      if (f != null && faces.any((x) => x.id == f)) faceId = f;
      smooth = (double.tryParse(all['golive.fx.smooth'] ?? '') ?? 0).clamp(0.0, 1.0);
      brighten = (double.tryParse(all['golive.fx.brighten'] ?? '') ?? 0).clamp(0.0, 1.0);
      if (voiceId != null || faceId != null || smooth > 0 || brighten > 0) {
        PhoneLog.add('go live: last effects back (voice ${voiceId ?? 'off'}, face ${faceId ?? 'off'})');
      }
    } catch (e) {
      PhoneLog.add('go live: last effects not read ($e)');
    }
  }

  /// Moods in the order they show (the sound board's, user 2026-12-24 "funny, scary etc").
  List<String> get moods => {for (final s in sounds) s.mood}.toList();

  /// What's on, for the chip at the top ("Deep"); empty when nothing is.
  String get onWords {
    final f = face;
    final look = f != null ? t(f.name) : (smooth > 0 || brighten > 0 ? t('Beauty') : '');
    return [if (look.isNotEmpty && _faceShows) look, if (voice != null) t(voice!.name)].join(' · ');
  }

  /// The chip's words while the face is lost ("No face seen · Sugar Skull"): viewers see the plain camera, so it
  /// says only that and what's waiting (Petal: nothing else, so nothing is cut).
  String get lostWords => [t('No face seen'), face != null ? t(face!.name) : t('Beauty')].join(' · ');

  FunVoice? get voice => voices.where((v) => v.id == voiceId).firstOrNull;
  FunFace? get face => faces.where((f) => f.id == faceId).firstOrNull;
  bool get _faceShows => can['face'] ?? false;
  bool get any => (can['voice'] ?? false) || (can['sounds'] ?? false) || _faceShows;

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
      try {
        final f = jsonDecode(await b.loadString('assets/face/faces.json')) as Map<String, dynamic>;
        faces = [
          for (final j in (f['filters'] as List).cast<Map>())
            FunFace(
              '${j['id']}',
              '${j['name']}',
              '${j['group']}',
              '${j['paint'] ?? ''}',
              j['deep'] as String?,
              fruit: j['fruit'] == null ? null : Map<String, dynamic>.from(j['fruit'] as Map),
              critter: j['critter'] == null ? null : Map<String, dynamic>.from(j['critter'] as Map),
            ),
          for (final j in (f['beauty'] as List).cast<Map>())
            if (j['makeup'] != null)
              FunFace(
                '${j['id']}',
                '${j['name']}',
                'Beauty',
                '${j['makeup']}',
                j['makeupDeep'] as String?,
                makeup: true,
              ),
        ];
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
    await _readPicks();
    notifyListeners();
    if (voiceId != null || faceId != null || smooth > 0 || brighten > 0) await send();
  }

  /// Puts on a voice (null: the streamer's own).
  Future<void> setVoice(String? id) async {
    if (id == voiceId) return;
    voiceId = id;
    _keep('voice', id);
    PhoneLog.add('go live: voice ${id ?? 'off'}');
    notifyListeners();
    await send();
  }

  /// Puts on a face filter or makeup (null: Off).
  Future<void> setFace(String? id) async {
    if (id == faceId) return;
    faceId = id;
    _keep('face', id);
    PhoneLog.add('go live: face ${id ?? 'off'}');
    notifyListeners();
    await send();
  }

  /// The touch-up sliders (0 to 1). [done]: the finger let go (said in the log once, not on every step).
  Future<void> setBeauty({double? smooth, double? brighten, bool done = false}) async {
    this.smooth = (smooth ?? this.smooth).clamp(0.0, 1.0);
    this.brighten = (brighten ?? this.brighten).clamp(0.0, 1.0);
    if (done) {
      _keep('smooth', this.smooth > 0 ? this.smooth.toStringAsFixed(2) : null);
      _keep('brighten', this.brighten > 0 ? this.brighten.toStringAsFixed(2) : null);
      PhoneLog.add('go live: smooth ${(this.smooth * 100).round()}%, brighten ${(this.brighten * 100).round()}%');
    }
    notifyListeners();
    await send();
  }

  /// What goes to the phone for the Face tab: {beauty, face} (null when off). Brighten is the PC's fresh look's
  /// eyes, under-eyes and glow together; makeup rides with the touch-up, a filter's paint on its own.
  @visibleForTesting
  Map<String, dynamic> get faceState {
    final f = face;
    final touch = smooth > 0 || brighten > 0;
    final makeup = f != null && f.makeup;
    return {
      'beauty': touch || makeup
          ? {
              'smooth': smooth,
              'eyes': brighten,
              'under': brighten,
              'glow': brighten,
              if (makeup) 'makeup': f.paint,
              if (makeup && f.deep != null) 'makeupDeep': f.deep,
              if (makeup) 'makeupOpacity': 1.0,
            }
          : null,
      'face': f == null || makeup
          ? null
          : f.fruit != null
          ? {'fruit': f.fruit}
          : {
              'paint': f.paint,
              if (f.deep != null) 'deep': f.deep,
              'opacity': 1.0,
              'light': 0.4,
              if (f.critter != null) 'critter': f.critter,
            },
    };
  }

  /// The whole state to the phone (after Go Live starts, and whenever it changes).
  Future<void> send() async {
    await _ch.invokeMethod('fx', {'voice': voice?.recipe, ...faceState}).catchError((_) => null);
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

  /// The phone's answer: the face was found or lost (said once a change has held a moment).
  void onFace(Map<String, dynamic> e) {
    final seen = e['seen'] == true;
    if (seen == faceSeen) return;
    faceSeen = seen;
    PhoneLog.add('go live: face ${seen ? 'found' : 'lost'}');
    notifyListeners();
  }

  /// After a stream: the voice stays picked for the next one, nothing keeps playing.
  void ended() {
    faceSeen = null;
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
