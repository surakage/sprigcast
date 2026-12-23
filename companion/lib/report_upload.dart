// Send Logs straight to the SprigCast report inbox (user 2026-12-19), the same inbox the PC's Report A Problem uses:
// the phone's log lines go up as a small zip and the inbox answers with a report number like SC-7F3K2M, which the
// support team pulls by that number. Only the lines PhoneLog keeps (never chat text, names, keys, pairing codes or
// whole addresses); no account. A random key made on this phone (never shown, the inbox keeps only its hash) goes with
// it, so Me > Help > My Reports can read the answers back. When the upload fails, the menu falls back to the PC or Share.
import 'dart:convert';
import 'dart:io';
import 'dart:math' show Random;
import 'dart:typed_data';

import 'package:flutter/foundation.dart' show visibleForTesting;

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'whats_new.dart' show appVersion, buildNumber, buildSha;

/// The inbox the PC app sends to (src/sprigcast/app/problem_report.py REPORT_URL).
final reportUrl = Uri.parse('https://reports.slothbloom.com/v1/report');

/// The report number shape the inbox gives (SC- and six letters or digits, no 0/O/1/I).
final reportIdShape = RegExp(r'^SC-[2-9A-HJ-NP-Z]{6}$');

/// The file name inside the zip: the same name the PC's Export report zip gives the phone's log.
const reportLogName = 'logs/phone-sprigcast-companion.log';

/// "Companion 0.1.0 build 424 (4d2afdf)": English, so the inbox list reads the same for every phone.
String get reportVersion =>
    buildNumber == 0 ? 'Companion $appVersion (test copy)' : 'Companion $appVersion build $buildNumber ($buildSha)';

/// Sends the zip; answers the report number. Throws when it can't be sent or the inbox gives no number.
typedef ReportPoster = Future<String> Function(Uint8List zip, Map<String, String> headers);

@visibleForTesting
ReportPoster? reportPosterForTests;

/// Uploads [lines] (already clean) from a phone running [platform] ('android' or 'ios'); answers the report number.
/// [note]: what the streamer wrote in Report A Problem.
Future<String> uploadPhoneLog(List<String> lines, {required String platform, String note = ''}) async {
  final zip = zipOne(reportLogName, utf8.encode(['SprigCast $reportVersion, $platform', ...lines].join('\n')));
  final headers = {
    'Content-Type': 'application/zip',
    'User-Agent': 'SprigCastCompanion/$appVersion',
    'X-SprigCast-Version': reportVersion,
    'X-SprigCast-Kind': 'problem',
    'X-SprigCast-Cause': 'phone app logs ($platform)',
    'X-SprigCast-Key': await reportKey(),
    if (note.trim().isNotEmpty) ...{
      'X-SprigCast-Note': base64Encode(utf8.encode(note.trim())),
      'X-SprigCast-Title': base64Encode(utf8.encode(_firstLine(note))),
    },
  };
  return (reportPosterForTests ?? _post)(zip, headers);
}

Future<String> _post(Uint8List zip, Map<String, String> headers) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
  try {
    final request = await client.postUrl(reportUrl);
    headers.forEach(request.headers.set);
    request.contentLength = zip.length; // Content-Length, not chunked (the inbox checks the size first)
    request.add(zip);
    final response = await request.close().timeout(const Duration(seconds: 30));
    final body = await response.transform(utf8.decoder).join().timeout(const Duration(seconds: 30));
    // the inbox answers 201 Created for a new report (tester log 2026-12-21: sent, but the phone said it failed)
    if (response.statusCode < 200 || response.statusCode > 299) {
      throw HttpException('the report inbox said ${response.statusCode}');
    }
    final id = '${(jsonDecode(body) as Map)['id'] ?? ''}';
    if (!reportIdShape.hasMatch(id)) throw const HttpException('the report inbox gave no number');
    return id;
  } finally {
    client.close(force: true);
  }
}

String _firstLine(String note) {
  final line = note.trim().split('\n').first;
  return line.length <= 80 ? line : '${line.substring(0, 79)}…';
}

/// This phone's own report key: 32 random hex digits, made once.
Future<String> reportKey() async {
  const s = FlutterSecureStorage();
  const name = 'report.key';
  try {
    final kept = await s.read(key: name);
    if (kept != null && RegExp(r'^[0-9a-f]{32}$').hasMatch(kept)) return kept;
    final r = Random.secure();
    final made = [for (var i = 0; i < 16; i++) r.nextInt(256).toRadixString(16).padLeft(2, '0')].join();
    await s.write(key: name, value: made);
    return made;
  } catch (_) {
    return ''; // storage not answering: the report still goes, only without My Reports
  }
}

/// Asks the inbox about this phone's own reports; [text] writes back. Answers the decoded JSON. Swappable in tests.
typedef MyReportsAsk = Future<Object?> Function(String path, {String? text});

@visibleForTesting
MyReportsAsk? myReportsAskForTests;

Future<Object?> askMyReports(String path, {String? text}) => (myReportsAskForTests ?? _askMine)(path, text: text);

Future<Object?> _askMine(String path, {String? text}) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 15);
  try {
    final url = reportUrl.replace(path: '/v1/mine$path');
    final request = await (text == null ? client.getUrl(url) : client.postUrl(url));
    request.headers.set('User-Agent', 'SprigCastCompanion/$appVersion');
    request.headers.set('X-SprigCast-Key', await reportKey());
    if (text != null) {
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode({'text': text}));
    }
    final response = await request.close().timeout(const Duration(seconds: 20));
    final body = await response.transform(utf8.decoder).join().timeout(const Duration(seconds: 20));
    if (response.statusCode != 200) throw HttpException('the report inbox said ${response.statusCode}');
    return jsonDecode(body);
  } finally {
    client.close(force: true);
  }
}

/// A zip with one file, deflated: all the inbox needs (it checks for a zip and keeps it as is).
Uint8List zipOne(String name, List<int> data) {
  final packed = ZLibCodec(raw: true, level: 6).encode(data);
  final crc = _crc32(data);
  final nameBytes = utf8.encode(name);
  final now = DateTime.now();
  final time = (now.hour << 11) | (now.minute << 5) | (now.second ~/ 2);
  final date = ((now.year - 1980) << 9) | (now.month << 5) | now.day;
  final out = BytesBuilder();
  void u16(int v) => out.add([v & 0xff, (v >> 8) & 0xff]);
  void u32(int v) => out.add([v & 0xff, (v >> 8) & 0xff, (v >> 16) & 0xff, (v >> 24) & 0xff]);
  void common() {
    u16(20); // version needed
    u16(0x0800); // UTF-8 names
    u16(8); // deflate
    u16(time);
    u16(date);
    u32(crc);
    u32(packed.length);
    u32(data.length);
    u16(nameBytes.length);
    u16(0); // no extra field
  }

  u32(0x04034b50);
  common();
  out.add(nameBytes);
  out.add(packed);
  final central = out.length;
  u32(0x02014b50);
  u16(20); // made by
  common();
  u16(0); // no comment
  u16(0); // disk
  u16(0); // internal attributes
  u32(0); // external attributes
  u32(0); // local header at the start
  out.add(nameBytes);
  final centralSize = out.length - central;
  u32(0x06054b50);
  u16(0);
  u16(0);
  u16(1);
  u16(1);
  u32(centralSize);
  u32(central);
  u16(0);
  return out.toBytes();
}

final List<int> _crcTable = List<int>.generate(256, (n) {
  var c = n;
  for (var k = 0; k < 8; k++) {
    c = (c & 1) != 0 ? 0xEDB88320 ^ (c >> 1) : c >> 1;
  }
  return c;
});

int _crc32(List<int> data) {
  var c = 0xFFFFFFFF;
  for (final b in data) {
    c = _crcTable[(c ^ b) & 0xff] ^ (c >> 8);
  }
  return c ^ 0xFFFFFFFF;
}
