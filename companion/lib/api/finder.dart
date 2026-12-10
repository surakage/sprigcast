// Finds this phone's PC again on the home network when its saved address stops answering (a router gave the PC a
// new address): SprigCast advertises _sprigcast._tcp with its own id (Root PR 1601). Android NsdManager, iPhone
// NWBrowser (Hawthorn), both behind the "sprigcast/find" channel. Older PCs don't advertise: nothing is found.
import 'package:flutter/services.dart';

import 'pairing.dart';

typedef Found = ({String host, int port, int? phonePort});

class PcFinder {
  const PcFinder([this.browse = _browse]);

  /// [{name, host, port, txt: {id, v, phone, fp}}] seen within [timeoutMs].
  final Future<List<Map>> Function(int timeoutMs) browse;

  static const _channel = MethodChannel('sprigcast/find');

  static Future<List<Map>> _browse(int timeoutMs) async =>
      (await _channel.invokeMethod<List>('browse', {'timeoutMs': timeoutMs}))?.whereType<Map>().toList() ?? const [];

  /// The PC with this id (from phone.cameras' pcId), or null.
  Future<Found?> find(String pcId, {int timeoutMs = 3000}) async {
    if (pcId.isEmpty) return null;
    try {
      for (final entry in await browse(timeoutMs)) {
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
