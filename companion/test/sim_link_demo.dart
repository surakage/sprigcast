// Scratch, never merged: the phone and PC link's pages on a simulator. tmp/page says "<language> <page>".
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/anywhere.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/deck/deck.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/golive/handoff.dart';
import 'package:sprigcast_companion/golive/handoff_sheet.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/alerts_page.dart';
import 'package:sprigcast_companion/ui/away_ui.dart';
import 'package:sprigcast_companion/ui/details_sheet.dart' show StreamDetails;
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/home_tab.dart' show showOnAir;
import 'package:sprigcast_companion/ui/me_tab.dart' show MyPcPage;
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'fit_test.dart' show busyPc;
import 'sim_viewer_demo.dart' show tap;

Future<void> wait([int ms = 900]) => Future<void>.delayed(Duration(milliseconds: ms));
Future<void> word(String en) => tap((w) => w is Text && w.data == t(en));

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final f = File('${Directory.systemTemp.path}/page');
  final asked = (f.existsSync() ? f.readAsStringSync().trim() : 'en home').split(' ');
  final (lang, page) = (asked[0], asked[1]);
  // ignore: invalid_use_of_visible_for_testing_member
  FlutterSecureStorage.setMockInitialValues({
    'whatsNewSeen': whatsNew.first.id,
    'firstRunSeen': 'yes',
    'buttonsMoved': 'yes',
    'deck': jsonEncode([
      DeckPage('Main', const [
        DeckKey(KeyKind.live),
        DeckKey(KeyKind.record),
        DeckKey(KeyKind.job, id: 'away'),
        DeckKey(KeyKind.mark),
      ]).toJson(),
    ]),
  });
  restOrientation();
  await Future.wait([loadLanguage(), feel.load(), loadDevice()]);
  appLang.value = lang;
  var away = false;
  Map<String, dynamic> status() => {
    'away': away,
    'since': away ? DateTime.now().millisecondsSinceEpoch ~/ 1000 - 900 : null,
    'did': {'hidden': away ? 2 : 0, 'muted': away ? 1 : 0, 'guard': away, 'bloom': false},
    'off': <String>[],
    'names': {
      'hide': ['Webcam', 'Webcam Tall'],
      'mute': ['Mic'],
      'guard': true,
      'bloom': 'Be Right Back',
    },
    'micOn': false,
  };
  final pc = busyPc()
    ..answers['app.info'] = {
      'features': ['phone.cameras', 'away.mode', 'phone.handoff'],
    }
    ..replies['away.status'] = ((_) => status())
    ..replies['away.start'] = (_) {
      away = true;
      return status();
    };
  pc.answers['sounds.list'] = {
    'sounds': [
      {'id': 's1', 'name': 'Mic', 'kind': 'audio_input', 'muted': true},
      {'id': 's2', 'name': 'Desktop', 'muted': false},
      {'id': 's3', 'name': 'Music', 'muted': true},
    ],
  };
  pc.replies['alerts.settings'] = (_) => {
    'on': true,
    'kinds': {
      for (final k in ['pc_offline', 'frames', 'platform', 'recording', 'mic_away', 'ends_soon']) k: k != 'frames',
    },
    'again_minutes': 5,
  };
  goSetup.setMode('pc');
  final model = CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
  );
  Canopy.use(WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark);
  final nav = GlobalKey<NavigatorState>();
  runApp(
    MaterialApp(
      navigatorKey: nav,
      debugShowCheckedModeBanner: false,
      theme: Canopy.theme(),
      locale: Locale(lang),
      supportedLocales: const [Locale('en'), Locale('es'), Locale('fr')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      builder: (context, child) => FormWatcher(
        child: WithDuoFold(child: Builder(builder: (context) => fitTextToScreen(context, child))),
      ),
      home: Home(model: model, onForget: () {}),
    ),
  );
  model.client.connect();
  await wait(2500);
  void tell() =>
      model.notifyListeners(); // ignore: invalid_use_of_protected_member, invalid_use_of_visible_for_testing_member
  void link() {
    model.client.away = AwayNames(List.filled(32, 7));
    model.client.viaAnywhere = true;
    tell();
  }

  final s = GoSetup();
  for (final p in ['twitch', 'youtube']) {
    s.saveKey(p, 'live_123', null);
    s.setOn(p, true);
  }
  final ctx = nav.currentContext!;
  switch (page) {
    case 'home':
      link();
    case 'deck' || 'hold-end' || 'hold-record':
      link();
      await wait();
      await word('Deck');
      if (page == 'hold-end') await word('End Stream');
      if (page == 'hold-record') await word('Recording|deck key');
    case 'my-pc':
      link();
      nav.currentState!.push(MaterialPageRoute<void>(builder: (_) => MyPcPage(model: model)));
    case 'pc-offline':
      link();
      model.client
        ..viaAnywhere = false
        ..pcInRoom = false
        ..why = Why.pcOffline;
      model
        ..lastLiveAt = DateTime(2027, 1, 1, 22, 58)
        ..link = Link.reconnecting;
      tell();
    case 'off':
      model
        ..anywhereSwitchedOff = true
        ..link = Link.needsWifi;
      tell();
    case 'away' || 'away-list' || 'away-deck' || 'away-chat':
      link();
      await wait();
      await model.goAway();
      await wait();
      if (page == 'away-deck') await word('Deck');
      if (page == 'away-chat') await word('Chat');
      if (page == 'away-list') showAwaySheet(ctx, model);
    case 'alerts':
      link();
      nav.currentState!.push(MaterialPageRoute<void>(builder: (_) => AlertsPage(model: model)));
    case 'on-air':
      showOnAir(ctx, model);
    case 'move' || 'move-nokeys':
      showHandoff(
        ctx,
        model,
        setup: page == 'move' ? s : GoSetup(),
        titles: Titles((action, [data = const {}]) async => <String, dynamic>{})
          ..read['twitch'] = StreamDetails({
            'title': 'Cozy Sunday Stream',
            'category': {'id': '1', 'name': 'Just Chatting'},
          }),
      );
    case 'moving':
      final live = ValueNotifier(true);
      final h = Handoff(
        ask: (a, [d = const {}, held = false]) async => {
          'endsIn': 60,
          'bloom': 'Be Right Back',
          'details': [],
          'dry': true,
        },
        pcLive: () => live.value,
        pc: live,
        setup: s,
      );
      nav.currentState!.push(
        MaterialPageRoute<void>(
          builder: (_) => HandoffPage(
            model: model,
            handoff: h,
            setup: s,
            start: false,
            stand: const ColoredBox(color: Color(0xFF3A6B8C)),
          ),
        ),
      );
      await wait();
      h.start(practice: true);
  }
}
