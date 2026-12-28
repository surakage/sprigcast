// The phone's link to one Phone Camera leaf in SprigCast (app/phone_server.py): its page address
// https://<PC>:<port>/phone/<code>, the key this phone got for it, and the PC's certificate fingerprint.
//
// SprigCast's phone server uses its own self-signed certificate (phones only give the camera to a secure page). Newer
// PCs give its fingerprint with the link (QR #fp=, phone.cameraKey), and only that certificate is trusted; with an
// older PC this trusts the first certificate seen, only for a home-network address, and refuses any other after.
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart' show debugPrint;

import '../i18n.dart';

class CameraLink {
  CameraLink({required this.url, this.key = '', this.fingerprint});

  /// `https://<PC>:<port>/phone/<code>`; moves with the PC (CameraSlot.moveTo), so a share's next try goes there too
  Uri url;
  String key;
  String? fingerprint; // sha256 of the PC's certificate, kept after the first connection

  static CameraLink? fromQr(String text) {
    final uri = Uri.tryParse(text.trim());
    if (uri == null || uri.host.isEmpty || !uri.hasPort) return null;
    if (uri.scheme != 'https' && uri.scheme != 'http') return null;
    final parts = uri.pathSegments.where((p) => p.isNotEmpty).toList();
    if (parts.length != 2 || parts[0] != 'phone' || !RegExp(r'^[A-Za-z0-9_-]{6,}$').hasMatch(parts[1])) return null;
    if (!isHomeAddress(uri.host)) return null;
    // newer PCs put their certificate's SHA-256 in the QR (#fp=<hex>, Root 2026-12-10): pinned from the start,
    // instead of trusting whichever certificate answers first
    final fp = Uri.splitQueryString(uri.fragment)['fp']?.toLowerCase();
    return CameraLink(
      url: uri.replace(query: '', fragment: ''),
      fingerprint: fp != null && RegExp(r'^[0-9a-f]{64}$').hasMatch(fp) ? fp : null,
    );
  }

  Map<String, String> toMap() => {'url': '$url', 'key': key, 'fingerprint': fingerprint ?? ''};

  static CameraLink? fromMap(Map<String, String?> m) {
    final url = Uri.tryParse(m['url'] ?? '');
    if (url == null || url.host.isEmpty) return null;
    final print = m['fingerprint'];
    return CameraLink(url: url, key: m['key'] ?? '', fingerprint: print == null || print.isEmpty ? null : print);
  }
}

/// Private (home network) addresses only, like the PC side's is_home().
bool isHomeAddress(String host) {
  if (host.endsWith('.local')) return true;
  final ip = InternetAddress.tryParse(host);
  if (ip == null) return false;
  if (ip.isLoopback || ip.isLinkLocal) return true;
  final b = ip.rawAddress;
  if (ip.type == InternetAddressType.IPv4) {
    return b[0] == 10 || (b[0] == 172 && b[1] >= 16 && b[1] <= 31) || (b[0] == 192 && b[1] == 168);
  }
  return (b[0] & 0xfe) == 0xfc; // fc00::/7
}

class CameraError implements Exception {
  CameraError(this.kind, this.message);

  /// unpaired (key refused), wrongPin, paused (too many tries), unreachable, changedCertificate
  final String kind;
  final String message;
  @override
  String toString() => message;
}

/// Talks to the leaf's phone server: pair, send the offer, wait for SprigCast's answer, say live/ended.
class CameraSignal {
  CameraSignal(this.link, {HttpClient? client, this.usb}) : _client = client ?? HttpClient() {
    _client
      ..connectionTimeout = const Duration(seconds: 5)
      ..badCertificateCallback = _trust;
  }

  final CameraLink link;
  final HttpClient _client;

  /// True while the phone reaches SprigCast over the USB cable (adb reverse): the leaf is then at 127.0.0.1, same
  /// port, same pinned certificate. The kept link keeps the home address.
  final bool Function()? usb;

  Uri get url => usb?.call() == true ? link.url.replace(host: '127.0.0.1') : link.url;
  bool _certificateChanged = false;

  bool _trust(X509Certificate cert, String host, int port) {
    final at = url;
    if (host != at.host || port != at.port || !isHomeAddress(host)) return false;
    final seen = sha256.convert(cert.der).toString();
    if (link.fingerprint == null) {
      link.fingerprint = seen; // first use: remember this PC's certificate
      return true;
    }
    if (link.fingerprint == seen) return true;
    _certificateChanged = true;
    return false;
  }

  Uri _at(String what, [Map<String, String>? query]) =>
      url.replace(path: '${link.url.path}/$what', queryParameters: query);

  Future<(int, String)> _call(String method, String what, {String? body, Map<String, String>? query}) async {
    try {
      final request = await _client.openUrl(method, _at(what, query));
      if (link.key.isNotEmpty) request.headers.set('X-Key', link.key);
      if (body != null) {
        // Content-Length, never chunked: phone_server.py reads only Content-Length, so a chunked offer arrived
        // empty and its leftover bytes broke the next request (Hawthorn, 2026-12-09).
        final bytes = utf8.encode(body);
        request.contentLength = bytes.length;
        request.add(bytes);
      }
      final response = await request.close().timeout(const Duration(seconds: 8));
      final text = await response.transform(utf8.decoder).join().timeout(const Duration(seconds: 8));
      if (response.statusCode != 200) debugPrint('CameraSignal: $method $what -> ${response.statusCode}');
      if (response.statusCode == 401) throw CameraError('unpaired', t('SprigCast forgot this phone. Connect again.'));
      // the leaf (or the whole SprigCast setup) is gone: reset, deleted, or a new install
      if (response.statusCode == 404 && what != 'caps') {
        throw CameraError('gone', t("This sprig isn't in SprigCast anymore. Link it again."));
      }
      return (response.statusCode, text);
    } on CameraError {
      rethrow;
    } catch (e) {
      // the system's error number tells refused, no route and a dropped connection apart (never the address)
      final code = e is SocketException ? e.osError?.errorCode : null;
      debugPrint('CameraSignal: $method $what failed: ${e.runtimeType}${code == null ? '' : ' $code'}');
      if (_certificateChanged) {
        throw CameraError(
          'changedCertificate',
          t("This PC's camera link changed since you connected. Connect the sprig again."),
        );
      }
      throw CameraError('unreachable', t("SprigCast didn't answer. Is it open, on the same Wi-Fi?"));
    }
  }

  /// Trade the leaf's 6-digit code for this phone's key.
  Future<void> pair(String digits) async {
    final (status, text) = await _call('POST', 'pair', body: digits);
    if (status == 200) {
      link.key = (jsonDecode(text) as Map)['key'] as String;
      return;
    }
    if (status == 429) throw CameraError('paused', t('Too many tries. Wait half a minute, then use the new code.'));
    throw CameraError('wrongPin', t("That code isn't right. Check it in SprigCast and try again."));
  }

  /// Send the phone's whole offer; answers its id.
  Future<int> offer(String sdp) async {
    final (status, text) = await _call('POST', 'offer', body: sdp);
    if (status != 200) throw CameraError('unreachable', t("SprigCast didn't take the camera."));
    return (jsonDecode(text) as Map)['id'] as int;
  }

  /// SprigCast's answer once it's in, else null.
  Future<String?> answer(int id) async {
    final (status, text) = await _call('GET', 'answer', query: {'id': '$id'});
    return status == 200 ? (jsonDecode(text) as Map)['sdp'] as String : null;
  }

  /// What the leaf can take besides WebRTC (Oak's direct stream: {"stream": ["mpegts-h264"], ...}); null on an older
  /// PC (404) or when it doesn't answer.
  Future<Map<String, dynamic>?> caps() async {
    try {
      final (status, text) = await _call('GET', 'caps');
      return status == 200 ? (jsonDecode(text) as Map).cast<String, dynamic>() : null;
    } catch (_) {
      return null;
    }
  }

  /// Before capturing anything: is the leaf still there and does it know this phone? Throws [CameraError] ('gone',
  /// 'unpaired', 'changedCertificate', 'unreachable'). Every SprigCast with phone leaves takes /state.
  ///
  /// The first connection after the app opens can fail at once and the next one work (an iPhone's log, 2026-12-24),
  /// so a quick failure is tried twice more while [wanted]. A PC that never answers isn't: that wait is long already.
  Future<void> check({bool Function()? wanted}) async {
    for (final pause in const [Duration(milliseconds: 500), Duration(milliseconds: 1500), null]) {
      final took = Stopwatch()..start();
      try {
        await _call('POST', 'state', body: 'starting');
        return;
      } on CameraError catch (e) {
        if (e.kind != 'unreachable' || pause == null || took.elapsed > const Duration(seconds: 2)) rethrow;
        await Future<void>.delayed(pause);
        if (wanted?.call() == false) rethrow;
      }
    }
  }

  Future<void> state(String state) => _call('POST', 'state', body: state).then((_) {}, onError: (_) {});

  void close() => _client.close(force: true);
}
