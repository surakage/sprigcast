import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/phone_alerts_ios.dart';
final said = ValueNotifier<String>('');
void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  appLang.value = 'es';
  runApp(MaterialApp(home: Scaffold(body: Center(child: ValueListenableBuilder(valueListenable: said, builder: (_, v, _) => Text(v, style: const TextStyle(fontSize: 22)))))));
  final a = PhoneAlertsIos();
  void say(String s) { said.value = '${said.value}$s\n'; print('DEMO $s'); }
  say('keep ${await a.keep('AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8')}');
  await a.listen(onPress: (k, x, id) => say('press $k $x $id'), onAddress: (p) => say('address ${p.token?.length}'));
  say('status ${await a.allowed()}');
  final r = await a.register();
  say('register ${r.allowed} ${r.token?.length} ${r.sandbox}');
  say('status ${await a.allowed()}');
  const st = FlutterSecureStorage();
  if (await st.read(key: 'demo') != null) return;
  await st.write(key: 'demo', value: '1');
  await const MethodChannel('sprigcast/alerts').invokeMethod('demo', {'after': 10.0, 'info': {"k": "platform", "n": "N2nCuw3Fl0lKPe1Qvn_hlypaYI0jPxRaZd8Xo-4IhJOMZfo_LUfzv3STlMjbmKZwBKo8UfMqN72hHd4gRKI5OoNmRKq8y8AmAV6iqmM2gPXdtMfPuQPv4zwpYy5Hu-wnJJOgvjpHgBX3L1l5k58"}});
  await const MethodChannel('sprigcast/alerts').invokeMethod('demo', {'after': 20.0, 'info': {"k": "recording", "n": "6X4pLFcKcKWED3QUq6IpKL9fXT09RXOeg8e2zVD5JjwmgKeWxGjdQkinoay2WMHcuaCJOHlIhCo5eq92FCRa0GB40yH9agVEaqMI3WU1BHU"}});
  await const MethodChannel('sprigcast/alerts').invokeMethod('demo', {'after': 30.0, 'info': {"k": "pc_offline"}});
  await const MethodChannel('sprigcast/alerts').invokeMethod('demo', {'after': 42.0, 'info': {"k": "needs", "n": "BY0X8_vmVh-pd1h0bCTeheVGdG4E9AeQxGFuNnsQu2CCfHHhevlV6MrZiROU39JGpw6TBmJs6A3oF5lFMstXY-BdKGYogRAQ1nNJpEMhJu4OzmX5m4ozdat_JTnmHIIHMQxJ4LRFah6MOLbX8Pvpr8KtPeCZRA3etCzeCBh9KbDsmCxbhfGrqMdeVtS6fzcTzOvceQSepDNlVrnnLQ"}});
  await const MethodChannel('sprigcast/alerts').invokeMethod('demo', {'after': 75.0, 'info': {"k": "platform", "n": "N2nCuw3Fl0lKPe1Qvn_hlypaYI0jPxRaZd8Xo-4IhJOMZfo_LUfzv3STlMjbmKZwBKo8UfMqN72hHd4gRKI5OoNmRKq8y8AmAV6iqmM2gPXdtMfPuQPv4zwpYy5Hu-wnJJOgvjpHgBX3L1l5k58"}});
  say('sent');
}
