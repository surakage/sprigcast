import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/log.dart';

void main() {
  setUp(() {
    PhoneLog.recent.clear();
    PhoneLog.unsent.clear();
    PhoneLog.sendToPc.value = false;
    PhoneLog.away.value = false;
  });

  test('addresses are cut to their last number', () {
    expect(PhoneLog.clean('connect to 192.168.1.20:4455 failed'), 'connect to x.x.x.20:4455 failed');
  });

  test('lines only wait to be sent while sending is on, and the newest are kept', () {
    PhoneLog.add('one');
    expect(PhoneLog.unsent, isEmpty);
    PhoneLog.sendToPc.value = true;
    for (var i = 0; i < PhoneLog.keepLines + 5; i++) {
      PhoneLog.add('line $i');
    }
    expect(PhoneLog.unsent.length, PhoneLog.keepLines);
    expect(PhoneLog.unsent.last, endsWith('line ${PhoneLog.keepLines + 4}'));
    expect(PhoneLog.recent.length, PhoneLog.keepLines);
  });

  test('Send Logs takes everything the files hold, then the newest lines once', () async {
    final dir = Directory.systemTemp.createTempSync('phone-log');
    addTearDown(() {
      PhoneLog.folder = null;
      dir.deleteSync(recursive: true);
    });
    PhoneLog.add('newest one');
    PhoneLog.add('newest two\nwith a second line');
    expect(await PhoneLog.all(), hasLength(3), reason: 'no files: the lines in memory');
    PhoneLog.folder = dir;
    File('${dir.path}/companion.1.log').writeAsStringSync('oldest\n');
    // the file already has the first of the newest lines, and half of the next
    File('${dir.path}/companion.log').writeAsStringSync('old\n${PhoneLog.recent.first}\n2026-');
    final all = await PhoneLog.all();
    expect(all.take(2), ['oldest', 'old']);
    expect(all.skip(2).join('\n'), PhoneLog.recent.join('\n'));
    File('${dir.path}/companion.log').writeAsStringSync('old\n');
    expect(await PhoneLog.all(), hasLength(5), reason: 'nothing written yet: both, in order');
  });

  test('sends new lines with phone.log only when the PC takes them', () async {
    final asked = <Map<String, dynamic>>[];
    var features = <String>{};
    final sender = LogSender((action, [data = const {}]) async {
      asked.add({'do': action, ...data});
      return {};
    }, () => features);
    PhoneLog.sendToPc.value = true;
    PhoneLog.add('hello');
    await sender.sendNew();
    expect(asked, isEmpty);
    expect((await sender.sendNow()).words, contains('Too Old'));
    features = {'phone.log'};
    await sender.sendNew();
    expect(asked.single['do'], 'phone.log');
    final batch = asked.single['lines'] as List;
    expect(batch.first, endsWith('hello'));
    expect(batch.last, contains('logs not sent: this SprigCast is too old'), reason: 'the phone notes a failed send');
    expect(PhoneLog.unsent, isEmpty);
    final sent = await sender.sendNow();
    expect(sent.ok, isTrue);
    expect(sent.words, 'Logs Sent to Your PC (2 Lines)');
    expect(PhoneLog.recent.last, endsWith('logs sent to the PC (2 lines)'), reason: 'the phone notes the send too');
  });

  test('logs go in pieces of at most 500 lines, in order, the first marked all', () async {
    expect(logPieces(List.generate(1200, (i) => '$i')).map((p) => p.length), [500, 500, 200]);
    expect(logPieces(const []), isEmpty);
    final asked = <Map<String, dynamic>>[];
    final sender = LogSender((action, [data = const {}]) async {
      asked.add({...data});
      return {};
    }, () => {'phone.log'});
    PhoneLog.recent.addAll(List.generate(700, (i) => 'line $i'));
    final sent = await sender.sendNow();
    expect(sent.words, 'Logs Sent to Your PC (700 Lines)');
    expect(asked.map((a) => (a['lines'] as List).length), [500, 200]);
    expect(asked.first['all'], isTrue);
    expect(asked.last.containsKey('all'), isFalse);
    expect((asked.last['lines'] as List).last, 'line 699');
  });

  test('Send Logs Now gives up when the PC never answers', () async {
    final sender = LogSender(
      (action, [data = const {}]) => Completer<Map<String, dynamic>>().future,
      () => {'phone.log'},
    );
    final r = await sender.sendNow(wait: const Duration(milliseconds: 50));
    expect(r.ok, isFalse);
    expect(r.words, contains("Didn't Answer"));
    expect(PhoneLog.recent.last, contains("logs not sent: the PC didn't answer"));
  });

  testWidgets('sends only when something new was logged, and waits while the app is out of sight', (tester) async {
    final asked = <List>[];
    final sender = LogSender((action, [data = const {}]) async {
      asked.add(data['lines'] as List);
      return {};
    }, () => {'phone.log'});
    PhoneLog.sendToPc.value = true;
    sender.connected(true);
    await tester.pump(const Duration(minutes: 5));
    expect(asked, isEmpty, reason: 'nothing logged, nothing sent, no 30 s wakeups');
    PhoneLog.add('one');
    PhoneLog.add('two');
    await tester.pump(const Duration(seconds: 29));
    expect(asked, isEmpty);
    await tester.pump(const Duration(seconds: 2));
    expect(asked.single.length, 2, reason: 'one batch 30 s after the first new line');
    PhoneLog.away.value = true;
    PhoneLog.add('while away');
    await tester.pump(const Duration(minutes: 5));
    expect(asked.length, 1, reason: 'out of sight: wait');
    PhoneLog.away.value = false;
    await tester.pump();
    expect(asked.length, 2, reason: 'back in sight: send at once');
    expect(asked.last.single, endsWith('while away'));
    sender.dispose();
    PhoneLog.add('after');
    await tester.pump(const Duration(minutes: 1));
    expect(asked.length, 2);
    expect(PhoneLog.onNew, isNull);
  });
}
