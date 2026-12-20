// Camera From Anywhere (user 2026-12-20 "lets use guest link to send the camera"): away from home Wi-Fi, a paired
// phone sends its camera to its own Phone Camera leaf through a private guest room on guest.slothbloom.com.
//
// At home, over the pinned link, SprigCast hands this phone a random 32-byte secret for that leaf (phone.away). Both
// ends work out the same room from it, so nothing is sent or typed when the phone is out:
//   room = first 16 characters of b64u(HMAC-SHA256(secret, "room"))
//   pass = b64u(HMAC-SHA256(secret, "pass"))      (the guest server keeps only its SHA-256)
// The host key (HMAC "host") stays with the PC. b64u = base64url without padding. The secret lives in the phone's
// secure storage only, never in the log.
import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

String _b64u(List<int> bytes) => base64Url.encode(bytes).replaceAll('=', '');

List<int>? _bytes(String b64) {
  try {
    final s = b64.trim();
    return base64Url.decode(s.padRight((s.length + 3) ~/ 4 * 4, '='));
  } catch (_) {
    return null;
  }
}

/// The private room and pass for one phone leaf, worked out from its secret.
class AwayRoom {
  const AwayRoom(this.room, this.pass, {this.leaf = ''});
  final String room, pass;

  /// The leaf's name in SprigCast when it was turned on (shown while away).
  final String leaf;

  /// Null for a secret that isn't 32 bytes of base64url.
  static AwayRoom? fromSecret(String secret) {
    final key = _bytes(secret);
    if (key == null || key.length != 32) return null;
    final h = Hmac(sha256, key);
    return AwayRoom(
      _b64u(h.convert(utf8.encode('room')).bytes).substring(0, 16),
      _b64u(h.convert(utf8.encode('pass')).bytes),
    );
  }
}

/// Keeps each leaf's away secret in secure storage, by the leaf's code (the last part of its link).
class AwayKeeper {
  AwayKeeper();
  static const _s = FlutterSecureStorage();

  /// Tests keep secrets here instead of the phone's secure storage.
  @visibleForTesting
  static Map<String, String>? memory;

  String _key(String code) => 'away.$code';

  Future<String?> secret(String code) async {
    if (code.isEmpty) return null;
    if (memory != null) return memory![_key(code)];
    try {
      return await _s.read(key: _key(code));
    } catch (_) {
      return null;
    }
  }

  Future<AwayRoom?> room(String code) async {
    final s = await secret(code);
    final r = s == null ? null : AwayRoom.fromSecret(s);
    if (r == null) return null;
    final name = memory != null
        ? memory!['${_key(code)}.name']
        : await _s.read(key: '${_key(code)}.name').catchError((_) => null);
    return AwayRoom(r.room, r.pass, leaf: name ?? '');
  }

  Future<void> save(String code, String secret, {String leaf = ''}) async {
    if (code.isEmpty || AwayRoom.fromSecret(secret) == null) return;
    if (memory != null) {
      memory![_key(code)] = secret;
      if (leaf.isNotEmpty) memory!['${_key(code)}.name'] = leaf;
      return;
    }
    try {
      await _s.write(key: _key(code), value: secret);
      if (leaf.isNotEmpty) await _s.write(key: '${_key(code)}.name', value: leaf);
    } catch (_) {}
  }

  Future<void> forget(String code) async {
    if (memory != null) {
      memory!.remove(_key(code));
      memory!.remove('${_key(code)}.name');
      return;
    }
    try {
      await _s.delete(key: _key(code));
      await _s.delete(key: '${_key(code)}.name');
    } catch (_) {}
  }
}
