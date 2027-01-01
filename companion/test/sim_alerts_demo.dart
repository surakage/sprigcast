import 'package:flutter/material.dart';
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
}
