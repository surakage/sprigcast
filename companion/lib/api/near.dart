// Whether this phone is on the same home network as the PC, by the phone's own addresses. Asked when SprigCast doesn't
// answer: on the PC's network that means it isn't open there; anywhere else the phone is away from home.
import 'dart:io';

/// Mobile data's own adapters (Android rmnet/ccmni/..., iPhone pdp_ip): never the home network.
final _cellular = RegExp(r'^(rmnet|r_rmnet|ccmni|pdp_ip|wwan|v4-rmnet|clat)');

/// The same first three numbers of an IPv4 address (192.168.1.x), the size of nearly every home network.
bool sameNetwork(String host, Iterable<({String name, String address})> own) {
  final pc = InternetAddress.tryParse(host);
  if (pc == null || pc.type != InternetAddressType.IPv4 || pc.isLoopback) return false;
  final start = host.substring(0, host.lastIndexOf('.') + 1);
  return own.any((a) => !_cellular.hasMatch(a.name) && a.address.startsWith(start));
}

Future<bool> onNetworkOf(String host) async {
  try {
    final adapters = await NetworkInterface.list(type: InternetAddressType.IPv4);
    return sameNetwork(host, [
      for (final a in adapters)
        for (final at in a.addresses) (name: a.name, address: at.address),
    ]);
  } catch (_) {
    return false;
  }
}
