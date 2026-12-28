// Scratch, never merged: the real Home on the Deck tab with the tests' pretend PC. tmp/page = "<lang> <what>".
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/deck/deck.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'critter_pc.dart';
import 'fit_test.dart' show busyPc;
import 'sim_viewer_demo.dart' show tap;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final f = File('${Directory.systemTemp.path}/page');
  final [lang, what] = (f.existsSync() ? f.readAsStringSync().trim() : 'en keys').split(' ');
  DeckKey job(String id) => DeckKey(KeyKind.job, id: id);
  final pages = [
    DeckPage('Main', [
      const DeckKey(KeyKind.live),
      for (final j in ['poll-end', 'prediction-lock', 'prediction-cancel', 'countdown-reset', 'pngtuber-next']) job(j),
      for (final j in ['picturepeek-stop', 'wordbloom-pause', 'letterrace-next', 'deaths-add', 'critter-send']) job(j),
      const DeckKey(KeyKind.garden, id: 'Gaming', label: 'Gaming'),
      const DeckKey(KeyKind.place, id: 'out-4', label: 'Twitch', op: 'stop'),
    ]),
  ];
  // ignore: invalid_use_of_visible_for_testing_member
  FlutterSecureStorage.setMockInitialValues({
    'whatsNewSeen': whatsNew.first.id,
    'firstRunSeen': 'yes',
    'buttonsMoved': 'yes',
    'deck': jsonEncode([for (final p in pages) p.toJson()]),
  });
  restOrientation();
  await Future.wait([loadLanguage(), feel.load(), loadDevice()]);
  appLang.value = lang;
  final pc = busyPc();
  addCritters(pc, out: true);
  pc.answers['gardens.list'] = {'garden': 'Main', 'gardens': ['Main', 'Gaming']};
  pc.answers['app.actions'] = {
    'actions': [
      for (final a in [...deckJobs.map((j) => j.does), 'garden.switch', 'path.switch'])
        {'do': a, 'about': '', 'fields': {}},
    ],
  };
  final model = CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
  );
  Canopy.use(WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark);
  runApp(
    MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: Canopy.theme(),
      builder: (context, child) => FormWatcher(
        child: WithDuoFold(child: Builder(builder: (context) => fitTextToScreen(context, child))),
      ),
      home: Home(model: model, onForget: () {}, startTab: 4),
    ),
  );
  model.client.connect();
  await Future<void>.delayed(const Duration(seconds: 3));
  if (what.startsWith('side')) {
    await SystemChrome.setPreferredOrientations(const [DeviceOrientation.landscapeRight]);
    await Future<void>.delayed(const Duration(seconds: 3));
  }
  if (what.endsWith('add')) {
    await tap((w) => w is Semantics && w.properties.label == t('Add a button here'));
    await Future<void>.delayed(const Duration(seconds: 1));
  }
  if (what.endsWith('chat')) {
    // the list itself, moved to the new Chat group
    await tap((w) => w is Semantics && w.properties.label == t('Add a button here'));
    await Future<void>.delayed(const Duration(seconds: 1));
    Element? last;
    void look(Element e) {
      if (e.widget is Text && (e.widget as Text).data == t('Lock Prediction')) last = e;
      e.visitChildren(look);
    }

    WidgetsBinding.instance.rootElement!.visitChildren(look);
    if (last != null) await Scrollable.ensureVisible(last!, alignment: 0.5);
  }
}
