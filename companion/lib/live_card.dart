// The lock screen card while live (Petal phone v2, lock-v3): how long, where, who's watching, and Mute, Clip and
// Stand By without unlocking. Android: a notification (LiveCard.kt, or the stream's own one from ShareService.kt when
// this phone is the one streaming). iPhone: a Live Activity (LiveCardChannel.swift). Both speak the same channel.
//
// Only real readings go on it. A sleeping app can't change it, so each card carries [staleLine], shown by the phone
// itself once the card is older than its [_every] beats.
import 'dart:async';

import 'package:flutter/foundation.dart' show defaultTargetPlatform, mapEquals, TargetPlatform, visibleForTesting;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api/client.dart' show Link;
import 'api/model.dart';
import 'feel.dart';
import 'golive/phone_live.dart';
import 'i18n.dart';
import 'log.dart';

/// A bloom made for stepping away: what Stand By shows when the PC streams.
final _breakName = RegExp(
  r'\b(brb|be right back|stand ?by|break|away|pausa|vuelvo|pause|retour)\b',
  caseSensitive: false,
);

class LiveCard {
  LiveCard({MethodChannel? channel, PhoneLive? phone})
    : _ch = channel ?? const MethodChannel('sprigcast/liveCard'),
      _phone = phone ?? phoneLive {
    _phone.addListener(look);
    feel.addListener(look);
    PhoneLog.away.addListener(_sight);
  }
  final MethodChannel _ch;
  final PhoneLive _phone;
  CompanionModel? _pc;

  static const _every = Duration(seconds: 30);
  Timer? _beat;
  Map<String, Object?>? _up;
  bool _asked = false, _asking = false;

  /// The bloom on air before Stand By, to go back to.
  String _before = '';

  /// The PC this phone is the remote of; null when unpaired.
  void follow(CompanionModel? model) {
    if (identical(model, _pc)) return;
    _pc?.removeListener(look);
    _pc = model;
    model?.addListener(look);
    look();
  }

  /// [model]'s Home closed. After Pair Another PC the new Home is up first, and its PC keeps the card.
  void leave(CompanionModel model) {
    if (identical(model, _pc)) follow(null);
  }

  void _sight() {
    if (!PhoneLog.away.value) look(again: true);
  }

  /// What the card says now; null when nothing is live.
  @visibleForTesting
  Map<String, Object?>? now() {
    if (!feel.lockCard) return null;
    final stale = t('Open SprigCast to refresh');
    final p = _phone;
    if (p.live) {
      final on = p.places.values.where((x) => x.state == 'live').length;
      return {
        'title': on == 1 ? t('Live On 1') : t('Live On {0}', [on]),
        'line': p.deadZone
            ? t('Lost signal · Viewers see back soon')
            : p.health == 'good'
            ? t('Signal good')
            : t('Signal weak'),
        'staleLine': stale,
        'startedAt': DateTime.now().subtract(Duration(seconds: p.seconds)).millisecondsSinceEpoch,
        'muted': p.muted,
        'standBy': p.paused,
        'muteWord': p.muted ? t('Unmute') : t('Mute'),
        'clipWord': '', // the phone's own stream makes no clips
        'standByWord': p.paused ? t('Come Back') : t('Stand By'),
      };
    }
    final m = _pc;
    final since = m?.liveSince;
    if (m == null || since == null) return null;
    final states = m.health.places;
    final on = states.where((x) => x['state'] == 'live').length;
    final bloom = m.blooms.where((b) => b.onAir.isNotEmpty).firstOrNull;
    final mic = _mic(m);
    final away = bloom != null && _breakName.hasMatch(bloom.name);
    final watching = m.viewers;
    return {
      'title': [
        if (on > 0) on == 1 ? t('Live On 1') : t('Live On {0}', [on]) else t('Live'),
        if (bloom != null) bloom.name,
      ].join(' · '),
      'line': [
        if (watching != null) t('{0} watching', [watching]),
        if (m.link == Link.connected)
          m.health.reconnecting || on < states.length ? t('Reconnecting') : t('Signal good'),
      ].join(' · '),
      'staleLine': stale,
      'startedAt': since.millisecondsSinceEpoch,
      'muted': mic?.muted ?? false,
      'standBy': away,
      'muteWord': mic == null
          ? ''
          : mic.muted
          ? t('Unmute')
          : t('Mute'),
      'clipWord': t('Clip'),
      'standByWord': away
          ? (_before.isEmpty ? '' : t('Come Back'))
          : m.blooms.any((b) => _breakName.hasMatch(b.name))
          ? t('Stand By')
          : '', // no bloom to stand by with
    };
  }

  static Sound? _mic(CompanionModel m) => m.sounds.where((s) => s.mic).firstOrNull;

  /// Shows, changes or takes down the card. [again]: send it even when nothing changed (it goes stale otherwise).
  void look({bool again = false}) {
    if (defaultTargetPlatform != TargetPlatform.android && defaultTargetPlatform != TargetPlatform.iOS) return;
    final want = now();
    if (want == null) {
      _beat?.cancel();
      _beat = null;
      if (_up != null) {
        _up = null;
        _before = '';
        _ch.invokeMethod<void>('end').catchError((_) {});
      }
      return;
    }
    // the first one needs the app on screen (iPhone), and so does asking to show it (Android 13+)
    if (_up == null && PhoneLog.away.value) return;
    if (!again && mapEquals(_still(want), _still(_up))) return;
    if (_up == null) {
      _ch.setMethodCallHandler((call) async {
        if (call.method == 'press') await press('${(call.arguments as Map?)?['name']}');
      });
      if (!_asked && !_asking) unawaited(_ask());
    }
    _up = want;
    _beat ??= Timer.periodic(_every, (_) => look(again: true));
    _ch.invokeMethod<bool>('show', want).then((_) {}, onError: (_) {});
  }

  /// The start time is worked out from "live for N seconds", so it moves a little: that alone is no change.
  static Map<String, Object?>? _still(Map<String, Object?>? card) =>
      card == null ? null : ({...card}..['startedAt'] = ((card['startedAt']! as int) / 4000).round());

  /// Android 13 and newer: asks once, the first time something is live, whether the card may show.
  Future<void> _ask() async {
    if (defaultTargetPlatform != TargetPlatform.android || _phone.live) return; // (Go Live asks for itself)
    _asking = true;
    const keep = FlutterSecureStorage();
    try {
      if (await keep.read(key: 'lockCard.asked') == null) {
        await keep.write(key: 'lockCard.asked', value: 'yes');
        await _ch.invokeMethod<bool>('allow');
        look(again: true);
      }
      _asked = true;
    } catch (_) {} // an older copy of the app's Android side
    _asking = false;
  }

  /// A button on the card. The app may just have woken: it waits a moment for the PC before giving up.
  @visibleForTesting
  Future<void> press(String name) async {
    PhoneLog.add('lock screen: $name');
    final p = _phone;
    if (p.live) {
      if (name == 'mute') await p.setMuted(!p.muted);
      if (name == 'standBy') await p.pause(!p.paused);
      return look(again: true);
    }
    final m = _pc;
    if (m == null) return look(again: true);
    for (var i = 0; i < 16 && m.link != Link.connected; i++) {
      if (i == 0) m.client.backInSight();
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    if (m.link != Link.connected || !m.live) {
      if (!m.live) {
        _up = null;
        await _ch.invokeMethod<void>('end').catchError((_) {});
      }
      return;
    }
    try {
      switch (name) {
        case 'mute':
          final mic = _mic(m);
          if (mic != null) await m.client.ask('sound.toggle', {'sound': mic.id});
        case 'clip':
          await m.client.ask('clip.save');
        case 'standBy':
          final now = m.blooms.where((b) => b.onAir.isNotEmpty).firstOrNull;
          if (now != null && _breakName.hasMatch(now.name)) {
            if (_before.isNotEmpty) await m.client.ask('bloom.show', {'bloom': _before, 'shape': 'both'});
          } else {
            final rest = m.blooms.where((b) => _breakName.hasMatch(b.name)).firstOrNull;
            if (rest != null) {
              _before = now?.id ?? '';
              await m.client.ask('bloom.show', {'bloom': rest.id, 'shape': 'both'});
            }
          }
      }
    } catch (e) {
      PhoneLog.add("lock screen: $name didn't work: $e");
    }
    look(again: true);
  }

  void dispose() {
    follow(null);
    _phone.removeListener(look);
    feel.removeListener(look);
    PhoneLog.away.removeListener(_sight);
    _beat?.cancel();
  }
}

final liveCard = LiveCard();
