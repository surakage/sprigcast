import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/near.dart';

void main() {
  test("the PC's network by the phone's own address, never mobile data's", () {
    const wifi = (name: 'wlan0', address: '192.168.1.31');
    expect(sameNetwork('192.168.1.20', [wifi]), isTrue);
    expect(sameNetwork('192.168.10.20', [wifi]), isFalse);
    expect(sameNetwork('192.168.1.20', [(name: 'tun0', address: '10.8.0.2'), wifi]), isTrue); // a VPN on top
    expect(sameNetwork('10.0.0.5', [(name: 'rmnet_data1', address: '10.0.0.9')]), isFalse);
    expect(sameNetwork('10.0.0.5', [(name: 'pdp_ip0', address: '10.0.0.9')]), isFalse);
    expect(sameNetwork('127.0.0.1', [(name: 'lo', address: '127.0.0.1')]), isFalse);
    expect(sameNetwork('my-pc.local', [wifi]), isFalse);
  });
}
