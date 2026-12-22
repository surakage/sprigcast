// Send Logs to the report inbox: the zip is a real zip the inbox takes, and the headers match the PC's.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/report_upload.dart';

int u16(Uint8List b, int at) => b[at] | (b[at + 1] << 8);
int u32(Uint8List b, int at) => u16(b, at) | (u16(b, at + 2) << 16);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  FlutterSecureStorage.setMockInitialValues({});
  tearDown(() => reportPosterForTests = null);

  test('zipOne writes one deflated file that unpacks to the same bytes', () {
    final data = utf8.encode('2026-12-19 10:19:36.666 app started: android ünïcode\n' * 200);
    final zip = zipOne(reportLogName, data);
    expect(u32(zip, 0), 0x04034b50);
    expect(u16(zip, 8), 8); // deflate
    final packed = u32(zip, 18), size = u32(zip, 22), nameLength = u16(zip, 26);
    expect(size, data.length);
    expect(utf8.decode(zip.sublist(30, 30 + nameLength)), reportLogName);
    final body = zip.sublist(30 + nameLength, 30 + nameLength + packed);
    expect(ZLibCodec(raw: true).decode(body), data);
    // the end record points at the one central entry
    final end = zip.length - 22;
    expect(u32(zip, end), 0x06054b50);
    expect(u16(zip, end + 10), 1);
    expect(u32(zip, u32(zip, end + 16)), 0x02014b50);
    expect(packed, lessThan(data.length)); // 200 like lines pack small
  });

  test('uploadPhoneLog sends the lines with the inbox headers and answers the number', () async {
    late Uint8List sent;
    late Map<String, String> headers;
    reportPosterForTests = (z, h) async {
      sent = z;
      headers = h;
      return 'SC-7F3K2M';
    };
    final id = await uploadPhoneLog(['line one', 'line two'], platform: 'android');
    expect(id, 'SC-7F3K2M');
    expect(headers['X-SprigCast-Kind'], 'problem');
    expect(headers['X-SprigCast-Cause'], 'phone app logs (android)');
    expect(headers['X-SprigCast-Version'], startsWith('Companion '));
    expect(headers['X-SprigCast-Version']!.length, lessThanOrEqualTo(60)); // the inbox keeps 60
    expect(headers['X-SprigCast-Key'], isNotEmpty); // this phone's own made-up key, so My Reports can show replies
    final nameLength = u16(sent, 26);
    final text = utf8.decode(
      ZLibCodec(raw: true).decode(sent.sublist(30 + nameLength, 30 + nameLength + u32(sent, 18))),
    );
    expect(text, endsWith('line one\nline two'));
    expect(text, startsWith('SprigCast Companion'));
  });

  test('report numbers have the inbox shape', () {
    expect(reportIdShape.hasMatch('SC-7F3K2M'), isTrue);
    expect(reportIdShape.hasMatch('SC-0OI1AA'), isFalse);
    expect(reportIdShape.hasMatch('<b>SC-7F3K2M</b>'), isFalse);
  });
}
