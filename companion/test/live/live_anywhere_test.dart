// ignore_for_file: avoid_print
// Control From Anywhere with the real PC (PR 3202's AnywhereLink) and the real relay (integrations/away-link under
// wrangler dev), all on this machine (not run in CI: needs PC_INFO and AWAY_LOCAL).
//   wrangler dev --local --port 8799 in integrations/away-link; SPRIGCAST_AWAY_SERVER=http://127.0.0.1:8799
//   tool/live_pc/run_pc.sh &; then PC_INFO=/tmp/e2e/pc.json AWAY_LOCAL=1 flutter test test/live/live_anywhere_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';

/// The home network: [cut] stops everything passing, [mend] lets new links in.
class Home {
  Home(this.to);
  final int to;
  late ServerSocket server;
  bool down = false;
  final pairs = <(Socket, Socket)>[];
  int get port => server.port;
  Future<void> start() async {
    server = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((phone) async {
      if (down) return;
      try {
        final pc = await Socket.connect(InternetAddress.loopbackIPv4, to);
        pairs.add((phone, pc));
        phone.listen((d) => down ? null : pc.add(d), onDone: () => pc.destroy(), onError: (_) {});
        pc.listen((d) => down ? null : phone.add(d), onDone: () => phone.destroy(), onError: (_) {});
      } catch (_) {
        phone.destroy();
      }
    });
  }

  void cut() {
    down = true;
    for (final (a, b) in pairs) {
      a.destroy();
      b.destroy();
    }
    pairs.clear();
  }

  void mend() => down = false;
}

Map<String, dynamic> pc() =>
    jsonDecode(File(Platform.environment['PC_INFO']!).readAsStringSync()) as Map<String, dynamic>;

Future<void> until(bool Function() ok, {int seconds = 30, String what = ''}) async {
  final end = DateTime.now().add(Duration(seconds: seconds));
  while (!ok()) {
    if (DateTime.now().isAfter(end)) throw TimeoutException('waited $seconds s for $what');
    await Future<void>.delayed(const Duration(milliseconds: 100));
  }
}

String stamp() => DateTime.now().toIso8601String().substring(11, 23);

Future<String> tryAsk(
  SprigCastClient c,
  String action, [
  Map<String, dynamic> data = const {},
  bool held = false,
]) async {
  try {
    await c.ask(action, data, held);
    return 'ok';
  } on ApiError catch (e) {
    return '${e.code}: ${e.message}';
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  HttpOverrides.global = null; // real sockets
  FlutterSecureStorage.setMockInitialValues({});
  final lines = <String>[];
  final ready = Platform.environment['PC_INFO'] != null && Platform.environment['AWAY_LOCAL'] != null;

  test(
    'pair at home, switch on, leave home, PC restart, come home, switch off',
    () async {
      final home = Home(pc()['port'] as int);
      await home.start();
      var onWifi = true;
      final client =
          SprigCastClient(
              host: '127.0.0.1',
              port: home.port,
              code: pc()['code'] as String,
              events: CompanionModel.wanted,
            )
            ..homeNetwork = (() async => onWifi)
            ..nearPc = ((_) async => onWifi)
            ..note = (l) => lines.add('${stamp()} $l');
      final model = CompanionModel(client);
      client.links.listen((l) => lines.add('${stamp()} [${l.name} ${client.why.name}]'));
      client.connect();
      await until(() => client.state == Link.connected, what: 'pairing');
      print('PAIRED');

      File('/tmp/e2e/cmd').writeAsStringSync('anywhere');
      await Future<void>.delayed(const Duration(seconds: 2));
      home.cut(); // a fresh home link asks phone.anywhere
      home.mend();
      await until(() => model.anywhereOn, seconds: 60, what: 'the secret on the home link');
      print('SECRET KEPT, server ${client.awayServer}');

      onWifi = false;
      home.cut();
      final leftAt = DateTime.now();
      await until(
        () => client.state == Link.connected && client.viaAnywhere,
        seconds: 90,
        what: 'linked from anywhere',
      );
      print('FROM ANYWHERE after ${DateTime.now().difference(leftAt).inMilliseconds} ms');
      expect(model.viaAnywhere, isTrue);

      final asks = {
        'stream.status': await tryAsk(client, 'stream.status'),
        'blooms.list': await tryAsk(client, 'blooms.list'),
        'screenshot.take': await tryAsk(client, 'screenshot.take'),
        'stream.start (no hold)': await tryAsk(client, 'stream.start'),
        'record.start': await tryAsk(client, 'record.start'),
        'record.stop (held)': await tryAsk(client, 'record.stop', const {}, true),
        'garden.new': await tryAsk(client, 'garden.new', {'name': 'x'}),
      };
      print('AWAY ASKS: $asks');
      expect(asks['stream.status'], 'ok');
      expect(asks['screenshot.take'], startsWith('home_only'));
      expect(asks['stream.start (no hold)'], startsWith('needs_hold'));
      expect(asks['record.start'], 'ok');
      expect(asks['record.stop (held)'], 'ok');

      // the PC restarts while the phone is away
      File('/tmp/e2e/restart').writeAsStringSync('');
      final restartAt = DateTime.now();
      await until(() => client.state != Link.connected, seconds: 30, what: 'the PC gone');
      await until(() => model.pcOffline, seconds: 30, what: 'PC Offline');
      print('PC OFFLINE after ${DateTime.now().difference(restartAt).inMilliseconds} ms');
      await until(() => client.state == Link.connected, seconds: 120, what: 'back from anywhere after a PC restart');
      print('BACK FROM ANYWHERE after ${DateTime.now().difference(restartAt).inMilliseconds} ms');
      expect(client.viaAnywhere, isTrue);

      // home again
      onWifi = true;
      home.mend();
      final homeAt = DateTime.now();
      await client.tryHome();
      await until(() => client.state == Link.connected && !client.viaAnywhere, seconds: 60, what: 'the home link');
      print('HOME LINK after ${DateTime.now().difference(homeAt).inMilliseconds} ms');

      // switched off on the PC while away
      onWifi = false;
      home.cut();
      await until(() => client.state == Link.connected && client.viaAnywhere, seconds: 90, what: 'away again');
      File('/tmp/e2e/cmd').writeAsStringSync('anywhere-off');
      await until(() => model.anywhereSwitchedOff, seconds: 60, what: 'Switched Off');
      print('SWITCHED OFF seen; state ${client.state.name} ${client.why.name}, secret kept: ${model.anywhereOn}');
      expect(model.anywhereOn, isFalse);
      client.close();
    },
    skip: ready ? false : 'needs a real PC and relay (PC_INFO, AWAY_LOCAL)',
    timeout: const Timeout(Duration(minutes: 8)),
  );

  tearDownAll(() {
    if (lines.isNotEmpty) print(lines.join('\n'));
  });
}
