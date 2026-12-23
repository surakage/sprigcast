// Finds this phone's PC again on the home network when its saved address stops answering (a router gave the PC a
// new address): SprigCast advertises _sprigcast._tcp with its own id (Root PR 1601). Android NsdManager, iPhone
// NWBrowser (Hawthorn), both behind the "sprigcast/find" channel. Older PCs don't advertise: nothing is found.
import 'package:flutter/services.dart';

import 'pairing.dart';

typedef Found = ({String host, int port, int? phonePort});

class PcFinder {
  const PcFinder([this.browse]);

  /// [{name, host, port, txt: {id, v, phone, fp}}] seen within [timeoutMs] (tests answer for the phone).
  final Future<List<Map>> Function(int timeoutMs)? browse;

  static const _channel = MethodChannel('sprigcast/find');

  /// With [id] the phone answers as soon as that PC is seen, not after the whole time.
  static Future<List<Map>> _browse(int timeoutMs, String id) async =>
      (await _channel.invokeMethod<List>('browse', {'timeoutMs': timeoutMs, 'id': id}))?.whereType<Map>().toList() ??
      const [];

  static Object? _watcher;

  /// Tells [changed] each time the phone joins, leaves or switches networks, so a lost link tries again at once. One
  /// [owner] at a time: the last to ask.
  static void watch(Object owner, void Function(bool online) changed) {
    _watcher = owner;
    try {
      _channel.setMethodCallHandler((call) async {
        if (call.method != 'network' || !identical(_watcher, owner)) return;
        changed((call.arguments as Map?)?['online'] == true);
      });
      _channel.invokeMethod<void>('watch', {'on': true}).catchError((_) {});
    } catch (_) {} // no phone underneath (tests)
  }

  static void unwatch(Object owner) {
    if (!identical(_watcher, owner)) return;
    _watcher = null;
    try {
      _channel.setMethodCallHandler(null);
      _channel.invokeMethod<void>('watch', {'on': false}).catchError((_) {});
    } catch (_) {}
  }

  /// iPhone: whether iOS keeps this app off the home network (Settings, Local Network), asked at the PC's address.
  /// False on Android (it has no such switch) and with an older iPhone part.
  Future<bool> blocked(String host, int port) async {
    try {
      return await _channel.invokeMethod<String>('check', {'host': host, 'port': port, 'timeoutMs': 2000}) == 'denied';
    } catch (_) {
      return false;
    }
  }

  /// iPhone: this app's page in Settings, where Local Network is.
  static Future<void> openSettings() async {
    try {
      await _channel.invokeMethod('openSettings');
    } catch (_) {}
  }

  /// The PC with this id (from phone.cameras' pcId), or null.
  Future<Found?> find(String pcId, {int timeoutMs = 3000}) async {
    if (pcId.isEmpty) return null;
    try {
      for (final entry in await (browse?.call(timeoutMs) ?? _browse(timeoutMs, pcId))) {
        final txt = (entry['txt'] as Map?)?.cast<String, dynamic>() ?? const {};
        final host = '${entry['host'] ?? ''}';
        if ('${txt['id'] ?? ''}' != pcId || host.isEmpty) continue;
        return (
          host: host,
          port: (entry['port'] as num?)?.toInt() ?? defaultPort,
          phonePort: int.tryParse('${txt['phone'] ?? ''}'),
        );
      }
    } on MissingPluginException {
      return null;
    } catch (_) {
      return null;
    }
    return null;
  }
}
