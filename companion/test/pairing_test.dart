import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/pairing.dart';

void main() {
  test('reads the QR link from Tools → Phone Companion', () {
    final link = PairLink.fromQr('http://192.168.1.20:4455/phone#pair=123456')!;
    expect(link.host, '192.168.1.20');
    expect(link.port, 4455);
    expect(link.code, '123456');
  });

  test('a link without a code, or not SprigCast, is refused', () {
    expect(PairLink.fromQr('http://192.168.1.20:4455/phone'), isNull);
    expect(PairLink.fromQr('http://192.168.1.20:4455/phone#pair=12345'), isNull);
    expect(PairLink.fromQr('hello there'), isNull);
    expect(PairLink.fromQr('mailto:someone#pair=123456'), isNull);
  });

  test('a typed address takes a port, a page address, or neither', () {
    expect(parseAddress('192.168.1.20'), (host: '192.168.1.20', port: 4455));
    expect(parseAddress(' 192.168.1.20:4460 '), (host: '192.168.1.20', port: 4460));
    expect(parseAddress('http://192.168.1.20:4455/phone'), (host: '192.168.1.20', port: 4455));
    expect(parseAddress(''), isNull);
  });

  test('sign-in answer matches SprigCast (control/protocol.py) and obs-websocket', () {
    expect(authAnswer('sc_test', 'abc', 'xyz'), 'qPrQ84HK3dBT9CXEnC39Pudd02L4qgxpYNaQcy/UL0k=');
  });
}
