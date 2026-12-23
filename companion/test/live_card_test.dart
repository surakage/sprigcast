// The lock screen card while live: its words, its buttons, and that it goes away with the stream.
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/live_card.dart';
import 'package:sprigcast_companion/log.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('test/liveCard');
  final calls = <MethodCall>[];
  final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  late PhoneLive phone;
  late LiveCard card;

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({'lockCard.asked': 'yes'});
    calls.clear();
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return call.method == 'show' ? true : null;
    });
    for (final other in ['phone', 'direct', 'device']) {
      messenger.setMockMethodCallHandler(MethodChannel('test/$other'), (_) async => null);
    }
    PhoneLog.away.value = false;
    phone = PhoneLive(
      channel: const MethodChannel('test/phone'),
      direct: const MethodChannel('test/direct'),
      device: const MethodChannel('test/device'),
    );
    card = LiveCard(channel: channel, phone: phone);
  });
  tearDown(() {
    feel.lockCard = true;
    card.dispose();
    phone.dispose();
  });

  CompanionModel pc({String on = 'b1', bool muted = false}) {
    final model = CompanionModel(SprigCastClient(host: 'pc', port: 4455, key: 'k', events: const []))
      ..liveSince = DateTime.now().subtract(const Duration(minutes: 62))
      ..blooms = [
        Bloom('b1', 'Gaming', {'horizontal'}, on == 'b1' ? {'horizontal'} : {}, false),
        Bloom('b2', 'BRB', {'horizontal'}, on == 'b2' ? {'horizontal'} : {}, false),
      ]
      ..sounds = [Sound('mic', 'Mic', muted, kind: 'audio_input')]
      ..health = const Health(
        places: [
          {'state': 'live'},
          {'state': 'live'},
          {'state': 'live'},
        ],
      )
      ..viewers = 142;
    addTearDown(model.dispose); // else it dials for real when a later test comes back in sight
    return model;
  }

  test('another PC paired: the old Home closing leaves the new PC its card', () {
    final old = pc(), other = pc(on: 'b2');
    card.follow(old);
    card.follow(other); // the new Home opens first
    card.leave(old);
    expect(card.now()?['title'], 'Live On 3 · BRB');
    card.leave(other);
    expect(card.now(), isNull);
  });

  test("the PC's stream: where, the bloom and who's watching", () async {
    card.follow(pc());
    final now = card.now()!;
    expect(now['title'], 'Live On 3 · Gaming');
    expect(now['line'], '142 watching'); // not connected in this test: no signal word without a reading
    expect([now['muteWord'], now['clipWord'], now['standByWord']], ['Mute', 'Clip', 'Stand By']);
    expect(calls.single.method, 'show');
    card.look();
    expect(calls, hasLength(1), reason: 'nothing changed');
    card.follow(pc(muted: true));
    expect((calls.last.arguments as Map)['muteWord'], 'Unmute');
  });

  test('Stand By needs a bloom for it, and says nothing without one', () {
    final m = pc()
      ..blooms = [
        Bloom('b1', 'Breakfast Show', {'horizontal'}, {'horizontal'}, false),
      ];
    card.follow(m);
    expect(card.now()!['standByWord'], '');
    card.follow(pc(on: 'b2'));
    expect(card.now()!['standBy'], isTrue);
    expect(card.now()!['standByWord'], '', reason: 'nowhere known to go back to');
  });

  test('it ends with the stream, and Lock Screen Controls turns it off', () async {
    final m = pc();
    card.follow(m);
    m.liveSince = null;
    card.look();
    expect(calls.last.method, 'end');
    m.liveSince = DateTime.now();
    card.look();
    expect(calls.last.method, 'show');
    feel.set(lockCard: false);
    expect(calls.last.method, 'end');
  });

  test('it waits for the app to be on screen before it first shows', () {
    PhoneLog.away.value = true;
    card.follow(pc());
    expect(calls, isEmpty);
    PhoneLog.away.value = false;
    expect(calls.single.method, 'show');
    PhoneLog.away.value = false;
  });

  test("this phone's own stream: Mute and Stand By work from the card, no Clip", () async {
    phone.live = true;
    phone.places['Twitch'] = PlaceNow('Twitch')..state = 'live';
    card.look();
    final now = card.now()!;
    expect((now['title'], now['line'], now['clipWord']), ('Live On 1', 'Signal good', ''));
    await card.press('mute');
    expect(phone.muted, isTrue);
    expect((calls.last.arguments as Map)['muteWord'], 'Unmute');
    await card.press('standBy');
    expect(phone.paused, isTrue);
    expect((calls.last.arguments as Map)['standByWord'], 'Come Back');
    phone.live = false;
    card.look();
    expect(calls.last.method, 'end');
  });
}
