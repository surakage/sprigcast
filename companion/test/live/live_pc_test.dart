// ignore_for_file: avoid_print
// The phone's real link code against a real SprigCast on this machine (not run in CI: needs PC_INFO).
//   tool/live_pc/run_pc.sh & (a real SprigCast, offscreen), then
//   PC_INFO=/tmp/e2e/pc.json flutter test test/live/live_pc_test.dart
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/log.dart';

/// Stands between phone and PC: [cut] drops everything without a goodbye (Wi-Fi gone), [mend] lets new links in.
class Relay {
  Relay(this.to);
  final int to;
  late ServerSocket server;
  bool down = false;
  final pairs = <(Socket, Socket)>[];
  int get port => server.port;
  Future<void> start() async {
    server = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((phone) async {
      if (down) return; // a dead network: the try hangs, no refusal
      try {
        final pc = await Socket.connect(InternetAddress.loopbackIPv4, to);
        pairs.add((phone, pc));
        phone.listen(
          (d) {
            if (!down) pc.add(d);
          },
          onDone: () {
            if (!down) pc.destroy();
          },
          onError: (_) {},
        );
        pc.listen(
          (d) {
            if (!down) phone.add(d);
          },
          onDone: () {
            if (!down) phone.destroy();
          },
          onError: (_) {},
        );
      } catch (_) {
        phone.destroy(); // PC closed: refused
      }
    });
  }

  /// The phone is gone (Wi-Fi off) but the PC's side stays open, saying nothing: the PC must notice by itself.
  void vanish() {
    down = true;
    for (final (a, _) in pairs) {
      a.destroy();
    }
    pairs.clear();
  }

  void cut() => down = true; // old sockets stay open but nothing passes
  void mend() {
    down = false;
    for (final (a, b) in pairs) {
      a.destroy();
      b.destroy();
    }
    pairs.clear();
  }
}

class Watched extends SprigCastClient {
  Watched({required super.host, required super.port, super.code, super.key, required super.events, super.onKey});
  final asked = <String, String>{};
  @override
  Future<Map<String, dynamic>> ask(String action, [Map<String, dynamic> data = const {}, bool held = false]) {
    final f = super.ask(action, data, held);
    f.then(
      (_) => asked[action] = 'ok',
      onError: (Object e) => asked[action] = e is ApiError ? '${e.code}: ${e.message}' : '$e',
    );
    return f;
  }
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

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  HttpOverrides.global = null; // real sockets
  FlutterSecureStorage.setMockInitialValues({});
  final lines = <String>[];
  final info = Platform.environment['PC_INFO'];

  test(
    'pair, load everything, lose Wi-Fi, PC restart',
    () async {
      final relay = Relay(pc()['port'] as int);
      await relay.start();
      String? key;
      var home = true;
      final client =
          Watched(
              host: '127.0.0.1',
              port: relay.port,
              code: pc()['code'] as String,
              events: CompanionModel.wanted,
              onKey: (k) => key = k,
            )
            ..homeNetwork = (() async => home)
            ..note = (l) => lines.add('${DateTime.now().toIso8601String().substring(11, 23)} $l');
      final model = CompanionModel(client);
      final links = <String>[];
      client.links.listen(
        (l) => links.add('${DateTime.now().toIso8601String().substring(11, 23)} ${l.name} ${client.why.name}'),
      );
      client.connect();
      final t0 = DateTime.now();
      await until(() => client.state == Link.connected, what: 'pairing');
      print('PAIRED in ${DateTime.now().difference(t0).inMilliseconds} ms, key ${key != null}');
      await Future<void>.delayed(const Duration(seconds: 6));
      print('ASKED ON CONNECT: ${client.asked}');
      print('features: ${model.features.length}');

      // every feature screen's first ask
      for (final a in [
        'chat.status',
        'chat.recent',
        'gardens.list',
        'details.get',
        'phone.streamKeys',
        'phone.cameras',
        'app.actions',
        'chatbot.list',
        'viewers.counts',
        'phone.link',
        'chat.parts',
        'details.categories',
        'stream.status',
      ]) {
        try {
          await client.ask(a);
        } catch (_) {}
      }
      print('FEATURE ASKS: ${client.asked}');

      // Wi-Fi drops silently (no goodbye): how long until the phone notices?
      relay.cut();
      final cutAt = DateTime.now();
      await until(() => client.state != Link.connected, seconds: 60, what: 'noticing the drop');
      print('DROP NOTICED after ${DateTime.now().difference(cutAt).inMilliseconds} ms');
      await Future<void>.delayed(const Duration(seconds: 3));
      relay.mend();
      final mendAt = DateTime.now();
      await until(() => client.state == Link.connected, seconds: 60, what: 'back after Wi-Fi');
      print('BACK after Wi-Fi in ${DateTime.now().difference(mendAt).inMilliseconds} ms');

      // mobile data: home false, then cut
      home = false;
      relay.cut();
      await until(() => client.state == Link.needsWifi, seconds: 60, what: 'needsWifi');
      print('NEEDS WIFI at ${model.awayFromPc}');
      home = true;
      relay.mend();
      final wifiAt = DateTime.now();
      await until(() => client.state == Link.connected, seconds: 60, what: 'back from mobile data');
      print('BACK from mobile data in ${DateTime.now().difference(wifiAt).inMilliseconds} ms');

      // PC restart: the harness kills and restarts SprigCast when told
      File('/tmp/e2e/restart').writeAsStringSync('now');
      final rAt = DateTime.now();
      await until(() => client.state != Link.connected, seconds: 60, what: 'restart seen');
      print('RESTART SEEN after ${DateTime.now().difference(rAt).inMilliseconds} ms as ${client.state.name}');
      await until(() => client.state == Link.connected, seconds: 150, what: 'back after restart');
      print('BACK after PC restart in ${DateTime.now().difference(rAt).inMilliseconds} ms');
      client.asked.clear();
      await Future<void>.delayed(const Duration(seconds: 6));
      print('ASKED AFTER RESTART: ${client.asked}');

      // garden switch
      final gardens = await client.ask('gardens.list');
      print('GARDENS: ${jsonEncode(gardens)}');
      model.dispose();
      client.close();
      print('LINKS:\n${links.join('\n')}');
      print('NOTES:\n${lines.join('\n')}');
      print('PHONE LOG:\n${PhoneLog.recent.join('\n')}');
    },
    timeout: const Timeout(Duration(minutes: 6)),
    skip: info == null,
  );

  test(
    'garden switch: what the phone hears and what it reloads',
    () async {
      final key = File('/tmp/e2e/key').existsSync() ? File('/tmp/e2e/key').readAsStringSync() : null;
      final client = Watched(
        host: '127.0.0.1',
        port: pc()['port'] as int,
        code: key == null ? pc()['code'] as String : null,
        key: key,
        events: CompanionModel.wanted,
        onKey: (k) => File('/tmp/e2e/key').writeAsStringSync(k),
      );
      final model = CompanionModel(client);
      final heard = <String>[];
      client.stream.listen((e) => heard.add(e.name));
      client.connect();
      await until(() => client.state == Link.connected, what: 'link');
      await Future<void>.delayed(const Duration(seconds: 4));
      print(
        'BEFORE: blooms ${model.blooms.map((b) => b.name).toList()} sounds ${model.sounds.map((s) => s.name).toList()} media ${model.media.length}',
      );
      // a leaf for this phone in Main, so the switch has something to lose
      try {
        print('ADD LEAF: ${await client.ask('phone.addLeaf', {'kind': 'camera'})}');
      } catch (e) {
        print('ADD LEAF failed: $e');
      }
      await Future<void>.delayed(const Duration(seconds: 2));
      print('CAMERAS in Main: ${(await client.ask('phone.cameras'))['cameras']}');
      heard.clear();
      client.asked.clear();
      print('NEW: ${await client.ask('garden.new', {'name': 'G${DateTime.now().millisecondsSinceEpoch % 100000}'})}');
      await Future<void>.delayed(const Duration(seconds: 5));
      print('HEARD after switch: $heard');
      print('ASKED after switch: ${client.asked}');
      print(
        'AFTER: blooms ${model.blooms.map((b) => b.name).toList()} sounds ${model.sounds.map((s) => s.name).toList()} media ${model.media.length}',
      );
      print('CAMERAS in Second: ${(await client.ask('phone.cameras'))['cameras']}');
      heard.clear();
      await client.ask('garden.switch', {'garden': 'Main'});
      await Future<void>.delayed(const Duration(seconds: 4));
      print('HEARD back to Main: $heard');
      print('BACK: blooms ${model.blooms.map((b) => b.name).toList()} sounds ${model.sounds.length}');
      model.dispose();
      client.close();
    },
    timeout: const Timeout(Duration(minutes: 3)),
    skip: info == null,
  );

  test('real answers for what the phone reads', () async {
    final key = File('/tmp/e2e/key').readAsStringSync();
    final client = Watched(host: '127.0.0.1', port: pc()['port'] as int, key: key, events: CompanionModel.wanted);
    client.connect();
    await until(() => client.state == Link.connected, what: 'link');
    final out = <String, Object?>{};
    for (final (a, d) in <(String, Map<String, dynamic>)>[
      ('app.info', {}),
      ('stream.status', {}),
      ('record.status', {}),
      ('blooms.list', {}),
      ('chat.recent', {}),
      ('chat.status', {}),
      ('sounds.list', {}),
      ('media.list', {}),
      ('chatbot.list', {}),
      ('chatbot.timers', {}),
      ('viewers.counts', {}),
      ('gardens.list', {}),
      ('places.list', {}),
      ('hotkey.list', {}),
      ('automod.bans', {}),
      ('chat.modes.get', {}),
      ('details.get', {'platform': 'twitch'}),
      ('details.get', {'platform': 'kick'}),
      ('details.categories', {'platform': 'twitch', 'query': 'art'}),
      ('items.list', {'bloom': 'Starting soon'}),
      ('bloom.current', {}),
      ('chatbot.unfollows', {}),
      ('phone.away', {'code': 'nope', 'on': false}),
      ('chat.send', {'text': 'hello from the phone'}),
      ('stream.start', {}),
      ('chatbot.run', {'command': 'nope'}),
      ('clip.save', {}),
      ('hotkey.trigger', {'id': 'chapter_mark'}),
      ('phone.streamKeys', {}),
    ]) {
      try {
        out['$a ${jsonEncode(d)}'] = await client.ask(a, d);
      } catch (e) {
        out['$a ${jsonEncode(d)}'] = 'ERROR $e';
      }
    }
    File('/tmp/e2e/real_answers.json').writeAsStringSync(const JsonEncoder.withIndent(' ').convert(out));
    client.close();
  }, skip: info == null);

  test(
    'the phone vanishes: the PC drops the old session by itself, the new one keeps chat',
    () async {
      final key = File('/tmp/e2e/key').readAsStringSync();
      final relay = Relay(pc()['port'] as int);
      await relay.start();
      final client = Watched(host: '127.0.0.1', port: relay.port, key: key, events: CompanionModel.wanted);
      final model = CompanionModel(client);
      client.connect();
      await until(() => client.state == Link.connected, what: 'link');
      await Future<void>.delayed(const Duration(seconds: 3));
      print('VANISH at ${DateTime.now().toIso8601String().substring(11, 23)}');
      relay.vanish();
      await until(() => client.state != Link.connected, seconds: 60, what: 'phone notices');
      relay.down = false;
      await until(() => client.state == Link.connected, seconds: 60, what: 'back');
      print('BACK at ${DateTime.now().toIso8601String().substring(11, 23)}');
      await Future<void>.delayed(const Duration(seconds: 75)); // the PC's pings give up on the old one meanwhile
      print(
        'STILL ${client.state.name}; chat.send: ${await client.ask('chat.send', {'text': 'x'}).catchError((Object e) => {'error': '$e'})}',
      );
      model.dispose();
      client.close();
    },
    timeout: const Timeout(Duration(minutes: 4)),
    skip: info == null,
  );
}
