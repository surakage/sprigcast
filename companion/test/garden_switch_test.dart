// A garden switch on the PC (live try 2027-01-01, the phone's link against a real SprigCast): the new garden has its
// own sounds, media and Phone leaves, so the phone loads them all again, not only the blooms.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/log.dart';

import 'fake_sprigcast.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  Future<void> settle() => Future<void>.delayed(const Duration(milliseconds: 50));

  test('after a garden switch the phone loads the new garden sounds, media and Phone leaves', () async {
    final pc = FakeSprigCast()
      ..answers['app.info'] = {
        'features': ['phone.cameras', 'sounds.list', 'media.list'],
      }
      ..answers['sounds.list'] = {
        'sounds': [
          {'id': 'mic', 'name': 'Mic', 'muted': false},
          {'id': 'desk', 'name': 'Desktop', 'muted': false},
        ],
      };
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    model.client.connect();
    for (var i = 0; i < 6; i++) {
      await settle();
    }
    expect(model.link, Link.connected);
    expect(model.sounds.map((s) => s.name), ['Mic', 'Desktop']);
    int asked(String a) => pc.got.where((m) => m['do'] == a).length;
    final before = {
      for (final a in ['sounds.list', 'media.list', 'phone.cameras', 'blooms.list']) a: asked(a),
    };

    pc.answers['sounds.list'] = {
      'sounds': [
        {'id': 'guitar', 'name': 'Guitar', 'muted': true},
      ],
    };
    pc.event('garden.changed', {'garden': 'Music'});
    for (var i = 0; i < 6; i++) {
      await settle();
    }
    for (final a in before.keys) {
      expect(asked(a), before[a]! + 1, reason: '$a asked again');
    }
    expect(model.sounds.map((s) => s.name), ['Guitar']);
    expect(PhoneLog.recent.any((l) => l.contains('the PC switched gardens, loading its lists again')), isTrue);
    model.dispose();
    model.client.close();
  });
}
