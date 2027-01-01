import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/api/pairing.dart';

import 'fake_sprigcast.dart';

Future<void> settle() => Future.delayed(const Duration(milliseconds: 20));

void main() {
  test('off the home network (mobile data) a lost link looks at the network instead of dialling the PC', () async {
    final pc = FakeSprigCast();
    var tries = 0;
    var home = true;
    final notes = <String>[];
    final client =
        SprigCastClient(
            host: 'pc',
            port: 4455,
            key: 'k',
            events: const [],
            socket: (uri) {
              tries++;
              return pc.connect(uri);
            },
          )
          ..homeNetwork = (() async => home)
          ..note = notes.add;
    client.connect();
    await settle();
    home = false;
    pc.last!.hangUp(1001);
    await Future.delayed(const Duration(milliseconds: 1300));
    expect(tries, 1);
    expect(notes.single, contains('not on Wi-Fi'));
    expect(client.state, Link.needsWifi);
    client.close();
  });

  test(
    'a lost link off Wi-Fi says needsWifi at once (never "reconnecting"), and links up when Wi-Fi is back',
    () async {
      final pc = FakeSprigCast();
      var tries = 0;
      var home = true;
      final seen = <Link>[];
      final client = SprigCastClient(
        host: 'pc',
        port: 4455,
        key: 'k',
        events: const [],
        socket: (uri) {
          tries++;
          return pc.connect(uri);
        },
      )..homeNetwork = (() async => home);
      client.links.listen(seen.add);
      client.connect();
      await settle();
      expect(client.state, Link.connected);
      home = false;
      pc.last!.hangUp(1001);
      await settle();
      expect(client.state, Link.needsWifi);
      expect(seen.last, Link.needsWifi);
      expect(seen.where((l) => l == Link.reconnecting), isEmpty);
      expect(tries, 1);
      client.close();
    },
  );

  test('a link lost while the app is out of sight waits for it to come back, unless a share runs', () async {
    final pc = FakeSprigCast();
    var tries = 0;
    var away = true;
    var sharing = false;
    final client = SprigCastClient(
      host: 'pc',
      port: 4455,
      key: 'k',
      events: const [],
      socket: (uri) {
        tries++;
        return pc.connect(uri);
      },
    )..outOfSight = (() => away);
    client.keepTrying = () => sharing;
    client.connect();
    await settle();
    expect(client.state, Link.connected);

    pc.last!.hangUp(1001);
    await settle();
    expect(client.state, Link.reconnecting);
    expect(client.held, isTrue);
    await Future.delayed(const Duration(milliseconds: 1200));
    expect(tries, 1); // no tries in the background

    away = false;
    client.backInSight();
    await settle();
    expect(client.state, Link.connected);
    expect(tries, 2);

    away = true;
    sharing = true;
    pc.last!.hangUp(1001);
    await settle();
    expect(client.held, isFalse); // a share keeps the network, so it tries as before
    client.close();
  });

  test(
    'a retry that comes due out of sight holds instead of saying "needs Wi-Fi" (Android hides the network)',
    () async {
      final pc = FakeSprigCast();
      var tries = 0;
      var away = false;
      var home = true;
      final notes = <String>[];
      final client =
          SprigCastClient(
              host: 'pc',
              port: 4455,
              key: 'k',
              events: const [],
              socket: (uri) {
                tries++;
                return pc.connect(uri);
              },
            )
            ..homeNetwork = (() async => home)
            ..outOfSight = (() => away)
            ..note = notes.add;
      client.connect();
      await settle();
      pc.last!.hangUp(1001); // lost on screen: a retry is due in 1 s
      await settle();
      expect(client.state, Link.reconnecting);
      // the phone goes in a pocket; in the background Android reports no network at all
      away = true;
      home = false;
      await Future.delayed(const Duration(milliseconds: 1300));
      expect(client.state, Link.reconnecting);
      expect(client.held, isTrue);
      expect(notes.where((n) => n.contains('not on Wi-Fi')), isEmpty);
      expect(tries, 1);
      away = false;
      home = true;
      client.backInSight();
      await settle();
      expect(client.state, Link.connected);
      client.close();
    },
  );

  test('pairs once with the code, keeps the key, and asks in API 1', () async {
    final pc = FakeSprigCast();
    String? kept;
    final client = SprigCastClient(
      host: 'pc',
      port: 4455,
      code: '123456',
      events: CompanionModel.wanted,
      onKey: (k) => kept = k,
      socket: pc.connect,
    );
    client.connect();
    await settle();
    expect(pc.got.first['pair'], '123456');
    expect(pc.got.first['api'], 1);
    expect(pc.got.first['events'], [
      'chat',
      'output',
      'bloom',
      'sound',
      'media',
      'alert',
      'phone.keyframe',
      'phone.health',
      'phone.usb',
      'phone.tally',
      'phone.away',
      'crittercatch.changed',
      'plugins.changed',
      'garden.changed',
      'away',
    ]);
    expect(kept, 'sc_new');
    expect(client.state, Link.connected);

    pc.answers['bloom.current'] = {'onAir': {}};
    expect(await client.ask('bloom.current'), {'onAir': {}});
    expect(pc.got.last['data'], {});
    client.close();
  });

  test('signs in with the kept key, never sending the key itself', () async {
    final pc = FakeSprigCast();
    final client = SprigCastClient(host: 'pc', port: 4455, key: 'sc_test', events: const [], socket: pc.connect);
    client.connect();
    await settle();
    expect(pc.got.first['auth'], authAnswer('sc_test', 'abc', 'xyz'));
    expect(pc.got.first.toString().contains('sc_test'), isFalse);
    client.close();
  });

  test('a wrong code ends as codeExpired; a removed phone as unpaired', () async {
    final pc = FakeSprigCast();
    final client = SprigCastClient(host: 'pc', port: 4455, code: '000000', events: const [], socket: pc.connect);
    client.connect();
    await settle();
    expect(client.state, Link.codeExpired);

    final again = SprigCastClient(host: 'pc', port: 4455, key: 'sc_old', events: const [], socket: pc.connect);
    again.connect();
    await settle();
    pc.last!.hangUp(4009);
    await settle();
    expect(again.state, Link.unpaired);
    expect(again.key, isNull);
  });

  test('errors come back with their code and extra fields', () async {
    final pc = FakeSprigCast()
      ..errors['stream.start'] = {
        'code': 'doctor_warnings',
        'message': 'Not going live: low space.',
        'warnings': ['Low space.'],
      };
    final client = SprigCastClient(host: 'pc', port: 4455, key: 'k', events: const [], socket: pc.connect);
    client.connect();
    await settle();
    await expectLater(
      client.ask('stream.start'),
      throwsA(
        isA<ApiError>().having((e) => e.code, 'code', 'doctor_warnings').having(
          (e) => e.extra['warnings'],
          'warnings',
          ['Low space.'],
        ),
      ),
    );
    client.close();
  });

  test('the model follows chat, blooms, sounds, stream and recording', () async {
    final pc = FakeSprigCast()
      ..answers['stream.status'] = {
        'on': true,
        'seconds': 65,
        'frames': 990,
        'skipped': 10,
        'places': [
          {'place': 'out-1', 'name': 'Twitch', 'service': 'twitch', 'state': 'live'},
        ],
      }
      ..answers['record.status'] = {'on': false}
      ..answers['blooms.list'] = {
        'blooms': [
          {
            'id': 'b1',
            'name': 'Gaming',
            'shapes': {'horizontal': 'b1', 'vertical': 'b1v'},
            'onAir': ['horizontal'],
          },
          {
            'id': 'b2',
            'name': 'BRB',
            'shapes': {'horizontal': 'b2'},
            'onAir': [],
          },
        ],
      }
      ..answers['chat.recent'] = {
        'lines': [
          {'platform': 'twitch', 'id': '1', 'user': 'MossyMoth', 'userId': 'u1', 'text': 'hi', 'color': '#B48CFF'},
        ],
        'reading': {'twitch': 'live', 'kick': 'connecting'},
      }
      ..answers['sounds.list'] = {
        'sounds': [
          {'id': 's1', 'name': 'Mic', 'muted': false},
          {'id': 's2', 'name': 'Game', 'muted': true},
        ],
      };
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    model.client.connect();
    await settle();
    expect(model.live, isTrue);
    expect(model.health.droppedPercent, closeTo(1.0, 0.001));
    expect(model.recording, isFalse);
    expect(model.blooms.map((b) => b.name), ['Gaming', 'BRB']);
    expect(model.blooms.first.onAir, {'horizontal'});
    expect(model.chat.single.user, 'MossyMoth');
    expect(model.chatPlatforms, ['twitch', 'kick']);

    pc.event('chat.received', {'platform': 'kick', 'id': '2', 'user': 'leaf', 'userId': 'u2', 'text': 'GG', 'time': 1});
    pc.event('chat.received', {
      'platform': 'kick',
      'id': '3',
      'user': 'leaf',
      'userId': 'u2',
      'text': 'again',
      'time': 2,
    });
    await settle();
    expect(model.chat.length, 3);
    pc.event('chat.deleted', {'platform': 'kick', 'id': '2'});
    await settle();
    expect(model.chat.map((l) => l.id), ['1', '3']);
    pc.event('chat.cleared', {'platform': 'kick', 'userId': 'u2'});
    await settle();
    expect(model.chat.map((l) => l.id), ['1']);
    pc.event('chat.cleared', {'platform': 'twitch', 'userId': ''});
    await settle();
    expect(model.chat, isEmpty);

    expect(model.sounds.map((s) => '${s.name} ${s.muted}'), ['Mic false', 'Game true']);
    pc.event('sound.changed', {'id': 's1', 'name': 'Mic', 'muted': true});
    await settle();
    expect(model.sound('s1')!.muted, isTrue);

    pc.answers['stream.status'] = {'on': false};
    pc.event('stream.changed', {'on': false});
    await settle();
    expect(model.live, isFalse);
    model.dispose();
  });

  test('refused at the saved address: looks for the PC by its id before forgetting it', () async {
    // the router gave the PC's old address to another PC that runs SprigCast too
    final pc = FakeSprigCast();
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) => uri.host == '192.168.1.20' ? RefusingSocket(pc) : pc.connect(uri),
    )..refind = () async => (host: '192.168.1.44', port: 4455, phonePort: null);
    client.connect();
    await settle();
    expect(client.state, Link.connected);
    expect(client.host, '192.168.1.44');
    expect(client.key, 'sc_key');
    client.close();

    // the same PC says no: it really was removed there
    final gone = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) => RefusingSocket(pc),
    )..refind = () async => (host: '192.168.1.20', port: 4455, phonePort: null);
    gone.connect();
    await settle();
    expect(gone.state, Link.unpaired);
    gone.close();
  });

  test("the cable goes to another PC: the home address decides, the pairing stays", () async {
    final pc = FakeSprigCast();
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) => uri.host == '127.0.0.1' ? RefusingSocket(pc) : pc.connect(uri),
    )..usbFirst = true;
    client.connect();
    await settle();
    expect(client.state, Link.connected);
    expect(client.viaUsb, isFalse);
    client.close();
  });

  test('linking a PC that never answers stops after two tries and says why', () async {
    for (final (home, near, why) in [
      (true, false, Why.elsewhere),
      (true, true, Why.closed),
      (false, false, Why.offWifi),
    ]) {
      final pc = FakeSprigCast();
      var tries = 0;
      final client =
          SprigCastClient(
              host: '192.168.1.20',
              port: 4455,
              code: '123456',
              events: const [],
              socket: (uri) {
                tries++;
                return DeadSocket(pc);
              },
            )
            ..homeNetwork = (() async => home)
            ..nearPc = (_) async => near;
      client.connect();
      await Future.delayed(const Duration(milliseconds: 1300));
      expect(client.state, Link.noAnswer);
      expect(client.why, why);
      expect(tries, home ? 2 : 1);
      client.close();
    }
  });

  test("on the PC's own network it's home, whatever the phone calls the connection (a VPN)", () async {
    final pc = FakeSprigCast();
    final client = SprigCastClient(host: '192.168.1.20', port: 4455, key: 'k', events: const [], socket: pc.connect)
      ..homeNetwork = (() async => false)
      ..nearPc = (_) async => true;
    client.start();
    await settle();
    expect(client.state, Link.connected);
    client.close();
  });

  test('back on screen: a link that waits tries at once, one that went quiet is replaced', () async {
    final pc = FakeSprigCast();
    var dead = false;
    var tries = 0;
    final client = SprigCastClient(
      host: 'pc',
      port: 4455,
      key: 'k',
      events: const [],
      socket: (uri) {
        tries++;
        return dead ? DeadSocket(pc) : pc.connect(uri);
      },
    );
    client.connect();
    await settle();
    dead = true;
    pc.last!.hangUp(1001);
    await Future.delayed(const Duration(milliseconds: 3200)); // tried after 1 s and 2 s; the next is 4 s off
    expect(tries, 3);
    dead = false;
    client.backInSight();
    await settle();
    expect(client.state, Link.connected);
    client.backInSight(); // it answers: nothing changes
    await settle();
    expect(tries, 4);
    pc.quiet = true; // the socket looks open but nothing comes back
    client.backInSight();
    await Future.delayed(const Duration(milliseconds: 4300));
    expect(tries, 5);
    expect(client.state, Link.connected);
    client.close();
  });

  test('an odd message is skipped, the link stays', () async {
    final pc = FakeSprigCast();
    final notes = <String>[];
    final client = SprigCastClient(host: 'pc', port: 4455, key: 'k', events: const [], socket: pc.connect)
      ..note = notes.add;
    client.connect();
    await settle();
    pc.last!.push({'event': 7});
    await settle();
    expect(client.state, Link.connected);
    expect(notes.single, contains('could not be read'));
    client.close();
  });

  test('finds the PC again at its new address after the saved one fails twice', () async {
    final pc = FakeSprigCast();
    String? movedTo;
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) => uri.host == '192.168.1.20' ? DeadSocket(pc) : pc.connect(uri),
    );
    var looked = 0;
    client.refind = () async {
      looked++;
      return (host: '192.168.1.44', port: 4455, phonePort: 4466);
    };
    client.onMoved = (host, port, phone) => movedTo = '$host:$port:$phone';
    client.connect();
    await Future.delayed(const Duration(milliseconds: 1600));
    expect(looked, 1, reason: 'looks only after two failures');
    expect(movedTo, '192.168.1.44:4455:4466');
    expect(client.host, '192.168.1.44');
    expect(client.state, Link.connected);
    client.close();
  });

  test('USB first: no cable goes straight to Wi-Fi, a cable is used, the leaf follows', () async {
    final pc = FakeSprigCast();
    var cable = false;
    final tried = <String>[];
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) {
        tried.add(uri.host);
        return uri.host == '127.0.0.1' && !cable ? DeadSocket(pc) : pc.connect(uri);
      },
    )..usbFirst = true;
    client.connect();
    await Future.delayed(const Duration(milliseconds: 50));
    expect(tried, ['127.0.0.1', '192.168.1.20'], reason: 'no cable: Wi-Fi at once, no wait');
    expect(client.state, Link.connected);
    expect(client.viaUsb, isFalse);

    // the cable goes in; SprigCast says so (phone.cameras usb: true), and the link moves over
    cable = true;
    tried.clear();
    client.preferUsb();
    await Future.delayed(const Duration(milliseconds: 50));
    expect(tried, ['127.0.0.1']);
    expect(client.viaUsb, isTrue);
    expect(client.host, '192.168.1.20', reason: 'the kept address stays the home one');

    final signal = CameraSignal(
      CameraLink(url: Uri.parse('https://192.168.1.20:4466/phone/abc'), key: 'k'),
      usb: () => client.viaUsb,
    );
    expect(signal.url.toString(), 'https://127.0.0.1:4466/phone/abc');
    client.close();
  });

  test('a cable that missed is not tried again for a minute (no loop)', () async {
    final pc = FakeSprigCast();
    final tried = <String>[];
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'sc_key',
      events: const [],
      socket: (uri) {
        tried.add(uri.host);
        return uri.host == '127.0.0.1' ? DeadSocket(pc) : pc.connect(uri);
      },
    )..usbFirst = true;
    client.connect();
    await Future.delayed(const Duration(milliseconds: 50));
    tried.clear();
    client.preferUsb(); // another phone is on the cable: one try, back on Wi-Fi
    await Future.delayed(const Duration(milliseconds: 50));
    expect(tried, ['127.0.0.1', '192.168.1.20']);
    tried.clear();
    client.preferUsb(); // SprigCast still says usb: true after the reconnect: not again
    await Future.delayed(const Duration(milliseconds: 50));
    expect(tried, isEmpty);
    expect(client.state, Link.connected);
    client.close();
  });
}

/// A PC that isn't at this address any more: the connection drops at once.
class DeadSocket extends FakeSocket {
  DeadSocket(super.server) {
    hangUp(1006);
  }
  @override
  void push(Map<String, dynamic> message) {}
}

/// Another PC's SprigCast: says no at sign-in.
class RefusingSocket extends FakeSocket {
  RefusingSocket(super.server) {
    Future.microtask(() => hangUp(4009));
  }
}
