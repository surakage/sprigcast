// Reading what the phone is given to pair: the QR code from SprigCast (Tools → Phone Companion or Settings →
// Connections → Pair A Device) is http://<PC on the home network>:<port>/phone#pair=123456.
import 'dart:convert';

import 'package:crypto/crypto.dart';

const defaultPort = 4455;

class PairLink {
  const PairLink(this.host, this.port, this.code);
  final String host;
  final int port;
  final String code; // six digits, used once

  /// The QR's link, or null when it isn't SprigCast's.
  static PairLink? fromQr(String text) {
    final uri = Uri.tryParse(text.trim());
    if (uri == null || uri.host.isEmpty || !(uri.scheme == 'http' || uri.scheme == 'https')) return null;
    final code = RegExp(r'(?:^|[&])pair=(\d{6})(?:&|$)').firstMatch(uri.fragment)?.group(1);
    if (code == null) return null;
    return PairLink(uri.host, uri.hasPort ? uri.port : defaultPort, code);
  }
}

/// "192.168.1.20" or "192.168.1.20:4455" as typed; null when it can't be an address.
({String host, int port})? parseAddress(String typed) {
  final text = typed.trim();
  if (text.isEmpty) return null;
  final uri = Uri.tryParse(text.contains('://') ? text : 'http://$text');
  if (uri == null || uri.host.isEmpty) return null;
  return (host: uri.host, port: uri.hasPort ? uri.port : defaultPort);
}

bool isCode(String text) => RegExp(r'^\d{6}$').hasMatch(text);

/// The answer SprigCast asks for (the same as obs-websocket's):
/// base64(sha256(base64(sha256(key + salt)) + challenge)).
String authAnswer(String key, String salt, String challenge) {
  final secret = base64.encode(sha256.convert(utf8.encode(key + salt)).bytes);
  return base64.encode(sha256.convert(utf8.encode(secret + challenge)).bytes);
}
