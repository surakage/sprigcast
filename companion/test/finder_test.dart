import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/finder.dart';

void main() {
  test('finds this PC by its id among the SprigCast PCs on the network', () async {
    final finder = PcFinder(
      (_) async => [
        {
          'name': 'SprigCast-aaaa',
          'host': '192.168.1.30',
          'port': 4455,
          'txt': {'id': 'aaaa000000000000', 'v': '1', 'phone': '4466'},
        },
        {
          'name': 'SprigCast-bbbb',
          'host': '192.168.1.44',
          'port': 4460,
          'txt': {'id': 'bbbb000000000000', 'v': '1', 'phone': ''},
        },
      ],
    );
    final found = await finder.find('bbbb000000000000');
    expect(found?.host, '192.168.1.44');
    expect(found?.port, 4460);
    expect(found?.phonePort, isNull);
    expect(await finder.find('cccc000000000000'), isNull);
    expect(await finder.find(''), isNull);
  });
}
