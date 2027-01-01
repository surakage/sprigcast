// The phone's half of the Control From Anywhere seal matches the PC's (src/sprigcast/control/anywhere.py): these
// frames were made by the PC's code with the same secret, randoms and nonce.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/anywhere.dart';

List<int> hex(String s) => [for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)];
String toHex(List<int> b) => b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();

void main() {
  final secret = List<int>.generate(32, (i) => i);
  final n = AwayNames(secret);

  test('the names match the PC', () {
    expect(n.room, '6b33102a26377c2c79db0dc13f700c6be594a3dfbbaf90b3fcde7d07f63bfb4e');
    expect(n.pcToken, 'L_-R6UisralzaEut8cSVYwfdiBgva5w4ie5DOP9PZzg');
    expect(n.phoneToken, '3pbSmVTuZTzwvprkmt2qHXFFlVdPikP7IU3VZpfsEYY');
    expect(toHex(n.sealKey), 'd532dfd7d9315e1d65eb0e80773c7d204767602433170922e31bc8f62e3acb09');
    expect(AwayNames.secretFrom(base64Url.encode(secret).replaceAll('=', '')), secret);
    expect(AwayNames.secretFrom('short'), isNull);
  });

  test('the PC hello opens, and the phone hello is made the same way', () async {
    final pcHello = hex(
      '534341324850000102030405060708090a0bfee0e701542236c9ac226197edb09977021cbf6f1a24343ab83a868c91c99306',
    );
    expect(await openHello(n.sealKey, fromPc, pcHello), List.filled(16, 7));
    expect(await openHello(n.sealKey, fromPhone, pcHello), isNull);
    final mine = await helloFrame(n.sealKey, fromPc, List.filled(16, 7), nonce: List<int>.generate(12, (i) => i));
    expect(toHex(mine), toHex(pcHello));
  });

  test("a PC frame opens once with this connection's key; sealing matches", () async {
    final session = sessionKey(n.sealKey, List.filled(16, 0), List.filled(16, 1));
    expect(toHex(session), '9edf28cb4780d11ff80b7153d15a3f7dd04ab93f9f4bee42924dad5af4485319');
    final frame = hex('5343413244500000000000000001116dc3a8f8d3a6442c9436ff3dd1dd089a322f4c4e84889c5eb7bf');
    expect(toHex(await sealFrame(session, fromPc, 1, '{"hello":1}')), toHex(frame));
    final opener = FrameOpener(session, fromPc);
    expect(await opener.open(frame), '{"hello":1}');
    expect(await opener.open(frame), isNull); // played again
    expect(await FrameOpener(session, fromPhone).open(frame), isNull); // the wrong side
    final changed = [...frame]..[20] ^= 1;
    expect(await FrameOpener(session, fromPc).open(changed), isNull);
    expect(await opener.open(await sealFrame(session, fromPc, 200, 'new')), 'new');
    expect(await opener.open(await sealFrame(session, fromPc, 100, 'too old')), isNull);
    expect(await opener.open(await sealFrame(session, fromPc, 199, 'late')), 'late');
  });

  test('an alert note from the PC opens with the secret only', () async {
    const note =
        'AAECAwQFBgcICQoL763YhJToRc3CrQOzam9GzILvJIrA9OAzFOAKdNOQF5wgN9jDUO-wKPKqtOrKCT-KMfJpvX5eUF8r-6zQECMQSRO14SE';
    expect(await openAlert(n.alertKey, note), {
      'k': 'frames',
      'd': {'what': 'stream'},
      'at': 1798779600,
    });
    expect(await openAlert(AwayNames(List.filled(32, 9)).alertKey, note), isNull);
  });
}
