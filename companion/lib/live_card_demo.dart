// Scratch, never merged: starts the lock screen card with made-up values, for pictures.
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('sprigcast/liveCard');
  // each start shows the next kind: a PC stream, a stream from this phone (no Clip), a card gone old
  final count = File('${Directory.systemTemp.path}/runs');
  final run = count.existsSync() ? int.parse(count.readAsStringSync()) : 0;
  count.writeAsStringSync('${run + 1}');
  final said = ValueNotifier('starting');
  var muted = false;
  final start = DateTime.now().subtract(const Duration(hours: 1, minutes: 2, seconds: 5)).millisecondsSinceEpoch;
  Future<void> show() async {
    final ok = await channel.invokeMethod('show', {
      'title': 'Live On 3 · Gaming',
      'line': '142 watching · Signal good',
      'staleLine': 'Open SprigCast to refresh',
      'startedAt': start,
      'muted': muted,
      'standBy': false,
      'muteWord': muted ? 'Unmute' : 'Mute',
      'clipWord': run % 3 == 1 ? '' : 'Clip',
      'standByWord': 'Stand By',
      'staleAfter': run % 3 == 2 ? 15 : 600,
    });
    said.value = 'supported ${await channel.invokeMethod('supported')}\nshown: $ok';
  }

  channel.setMethodCallHandler((call) async {
    final name = (call.arguments as Map)['name'];
    if (name == 'mute') muted = !muted;
    await show();
    said.value = '${said.value}\npressed $name';
  });
  runApp(
    MaterialApp(
      home: Scaffold(
        body: Center(child: ValueListenableBuilder(valueListenable: said, builder: (_, v, _) => Text(v))),
      ),
    ),
  );
  Future.delayed(const Duration(seconds: 2), show);
}
