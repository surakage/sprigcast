// What the app does while nobody looks at it: battery and memory (user 2026-12-23).
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/log.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';

import 'fake_sprigcast.dart';

void main() {
  setUp(() {
    KeepAwake.reset();
    PhoneLog.away.value = false;
  });
  tearDown(() {
    KeepAwake.reset();
    PhoneLog.away.value = false;
  });

  CompanionModel linked(FakeSprigCast pc) {
    final client = SprigCastClient(
      host: '192.168.1.20',
      port: 4455,
      key: 'k',
      events: CompanionModel.wanted,
      socket: pc.connect,
    );
    final model = CompanionModel(client);
    client.connect();
    return model;
  }

  int asked(FakeSprigCast pc, String what) => pc.got.where((m) => m['do'] == what).length;

  testWidgets('five minutes out of sight with nothing running: the link rests, and coming back links at once', (
    tester,
  ) async {
    final pc = FakeSprigCast();
    final m = linked(pc);
    await tester.pump(const Duration(milliseconds: 100));
    expect(m.link, Link.connected);
    PhoneLog.away.value = true;
    await tester.pump(const Duration(minutes: 4));
    expect(m.link, Link.connected);
    await tester.pump(const Duration(minutes: 2));
    expect(m.link, isNot(Link.connected));
    final before = pc.got.length;
    await tester.pump(const Duration(hours: 1));
    expect(pc.got.length, before, reason: 'nothing is sent or tried while it rests');
    PhoneLog.away.value = false;
    await tester.pump(const Duration(milliseconds: 100));
    expect(m.link, Link.connected);
    m.dispose();
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('live, or sharing the camera: the link stays, and rests once that is over', (tester) async {
    final pc = FakeSprigCast();
    pc.answers['stream.status'] = {'on': true, 'seconds': 60};
    final m = linked(pc);
    await tester.pump(const Duration(milliseconds: 100));
    expect(m.live, isTrue);
    PhoneLog.away.value = true;
    await tester.pump(const Duration(seconds: 6)); // the look that was already on its way
    final looks = asked(pc, 'stream.status');
    await tester.pump(const Duration(minutes: 1));
    expect(
      asked(pc, 'stream.status') - looks,
      lessThanOrEqualTo(2),
      reason: 'twice a minute out of sight, not 12 times',
    );
    for (var i = 0; i < 40; i++) {
      await tester.pump(const Duration(seconds: 30));
    }
    expect(m.link, Link.connected);

    pc.answers['stream.status'] = {'on': false};
    KeepAwake.want(KeepAwake.camera, true);
    for (var i = 0; i < 20; i++) {
      await tester.pump(const Duration(seconds: 30));
    }
    expect(m.live, isFalse);
    expect(m.link, Link.connected);

    KeepAwake.want(KeepAwake.camera, false);
    for (var i = 0; i < 12; i++) {
      await tester.pump(const Duration(seconds: 30));
    }
    expect(m.link, isNot(Link.connected));
    m.dispose();
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('back in sight while live: the stream is looked at again at once', (tester) async {
    final pc = FakeSprigCast();
    pc.answers['stream.status'] = {'on': true, 'seconds': 60};
    final m = linked(pc);
    await tester.pump(const Duration(milliseconds: 100));
    PhoneLog.away.value = true;
    await tester.pump(const Duration(seconds: 7));
    final looks = asked(pc, 'stream.status');
    PhoneLog.away.value = false;
    await tester.pump(const Duration(milliseconds: 100));
    expect(asked(pc, 'stream.status'), looks + 1);
    m.dispose();
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('My PC asks nothing while the app is out of sight', (tester) async {
    final pc = FakeSprigCast();
    final m = linked(pc);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pumpWidget(MaterialApp(home: MyPcPage(model: m)));
    await tester.pump(const Duration(seconds: 4));
    PhoneLog.away.value = true;
    await tester.pump();
    final asks = asked(pc, 'record.status');
    expect(asks, greaterThan(1));
    await tester.pump(const Duration(minutes: 1));
    expect(asked(pc, 'record.status'), asks);
    await tester.pumpWidget(const SizedBox());
    m.dispose();
    await tester.pump(const Duration(seconds: 1));
  });

  test('a shared camera dims after a minute like a stream does; a shared screen never does', () {
    KeepAwake.want(KeepAwake.camera, true);
    expect(KeepAwake.dims.value, isTrue);
    KeepAwake.want('slottrue', true); // viewers see this phone's screen
    expect(KeepAwake.dims.value, isFalse);
    KeepAwake.want('slottrue', false);
    expect(KeepAwake.dims.value, isTrue);
    KeepAwake.want(KeepAwake.camera, false);
    expect(KeepAwake.dims.value, isFalse);
  });

  testWidgets('a whole evening of chat: only the newest lines are kept', (tester) async {
    final pc = FakeSprigCast();
    final m = linked(pc);
    await tester.pump(const Duration(milliseconds: 100));
    for (var i = 0; i < 5000; i++) {
      pc.event('chat.received', {'platform': 'twitch', 'user': 'u$i', 'text': 'line $i', 'id': '$i'});
      if (i % 500 == 0) await tester.pump();
    }
    await tester.pump(const Duration(milliseconds: 100));
    expect(m.chat.length, CompanionModel.keep);
    expect(m.chatTotal, 5000);
    m.dispose();
    await tester.pump(const Duration(seconds: 1));
  });
}
