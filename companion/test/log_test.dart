import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/log.dart';

void main() {
  setUp(() {
    PhoneLog.recent.clear();
    PhoneLog.unsent.clear();
    PhoneLog.sendToPc.value = false;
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
    expect(await sender.sendNow(), contains('too old'));
    features = {'phone.log'};
    await sender.sendNew();
    expect(asked.single['do'], 'phone.log');
    expect((asked.single['lines'] as List).single, endsWith('hello'));
    expect(PhoneLog.unsent, isEmpty);
    expect(await sender.sendNow(), startsWith('Sent 1'));
  });
}
