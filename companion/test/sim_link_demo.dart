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
import 'package:sprigcast_companion/golive/live_screens.dart' show GoLivePage;
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/place_sheets.dart' show showTitleSheet;
import 'package:sprigcast_companion/golive/places_page.dart';
import 'package:sprigcast_companion/golive/stream_tab.dart';
import 'package:sprigcast_companion/golive/tiktok_sheet.dart';
import 'package:sprigcast_companion/golive/titles.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/alerts_page.dart';
import 'package:sprigcast_companion/ui/away_ui.dart';
import 'package:sprigcast_companion/ui/details_sheet.dart' show StreamDetails;
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/home_tab.dart' show showOnAir;
import 'package:sprigcast_companion/ui/chat_tab.dart';
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'chat_bot_test.dart' show botPc;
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
      'features': [
        'phone.cameras', 'away.mode', 'phone.handoff', 'phone.anywhere', 'phone.away', 'places.list', //
        'chatbot.phone',
        'chat.modes',
        'automod.bans',
        'chat.moderate',
        'chatbot.unfollows',
        'chat.parts',
        'chat.unban', //
        'phone.streamKeys',
      ],
    }
    ..replies['away.status'] = ((_) => status())
    ..replies['away.start'] = (_) {
      away = true;
      return status();
    };
  pc.replies['details.get'] = (d) => {
    'platform': d['platform'],
    'title': 'Walk With The Sloths',
    'category': {'id': '1', 'name': 'Just Chatting'},
  };
  if (page == 'tiktok-busy') {
    final st = Map<String, dynamic>.from(pc.answers['stream.status'] as Map);
    final one = Map<String, dynamic>.from((st['places'] as List).first as Map);
    pc.answers['stream.status'] = {
      ...st,
      'places': [
        ...st['places'] as List,
        {...one, 'id': 'tk', 'service': 'tiktok', 'name': 'TikTok'},
      ],
    };
  }
  if (const {
        'stream-pc', 'home-idle', 'me', 'stream-phone', 'stream-screen', 'mode', 'while-live', 'title', //
      }.contains(page) ||
      page.startsWith('share') ||
      (page.startsWith('tiktok') && page != 'tiktok-busy')) {
    pc.answers['stream.status'] = {'on': false, 'places': []};
    pc.answers['record.status'] = {'on': false};
  }
  final bot = botPc();
  for (final k in bot.answers.keys) {
    if (k.startsWith('chatbot.') || k.startsWith('automod.') || k == 'chat.modes.get') pc.answers[k] = bot.answers[k]!;
  }
  pc.answers['chat.ban'] = {'banned': true};
  pc.answers['chat.unban'] = {'ok': true};
  pc.answers['places.list'] = {
    'places': [
      for (final (i, (n, on)) in const [
        ('Twitch', true),
        ('YouTube', true),
        ('Kick', false),
        ('TikTok', false),
      ].indexed)
        {
          'id': 'p$i',
          'place': 'p$i',
          'name': n,
          'service': n.toLowerCase(),
          'platform': n.toLowerCase(),
          'on': on,
          'ready': true,
        },
    ],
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
  void go(Widget w) => nav.currentState!.push(MaterialPageRoute<void>(builder: (_) => w));
  switch (page) {
    case 'pc-off' || 'join-wifi':
      model.link = page == 'pc-off' ? Link.reconnecting : Link.needsWifi;
      tell();
    case 'places-pc':
      go(PlacesPage(model: model));
    case 'places-phone':
      for (final p in ['twitch', 'youtube']) {
        goSetup.saveKey(p, 'live_123', null);
        goSetup.setOn(p, true);
      }
      goSetup.setMode('phone');
      go(PlacesPage(model: model));
    case 'no-pc' || 'no-pc-me':
      goSetup.setMode('phone');
      nav.currentState!.pushReplacement(
        MaterialPageRoute<void>(builder: (_) => GoLivePage(startTab: page == 'no-pc' ? 2 : 6)),
      );
    case 'home-idle':
      break;
    case 'me':
      await word('Me');
    case 'stream-pc' || 'stream-live' || 'stream-off':
      if (page == 'stream-off') {
        model.link = Link.reconnecting;
        tell();
      }
      openStreamTab!();
    case 'stream-phone' ||
        'stream-screen' ||
        'mode' ||
        'while-live' ||
        'title' ||
        'tiktok' ||
        'tiktok-saved' ||
        'tiktok-new-key' ||
        'tiktok-new-tile' ||
        'tiktok-no-pc' ||
        'tiktok-busy':
      final has = page == 'tiktok-saved' || page.startsWith('tiktok-new');
      for (final p in ['twitch', 'youtube', if (has) 'tiktok']) {
        goSetup.saveKey(p, 'live_123', has ? 'rtmps://push.example.com/live' : null);
        goSetup.setOn(p, true);
      }
      goSetup
        ..setMode('phone')
        ..setSource(page == 'stream-screen' ? 'screen' : 'camera');
      openStreamTab!();
      await wait(1500);
      if (page == 'mode') await tap((w) => w.key == const Key('optMode'));
      if (page == 'while-live') await tap((w) => w.key == const Key('optWhileLive'));
      if (page.startsWith('tiktok-new')) goSetup.setRefused('tiktok');
      if (page == 'tiktok-no-pc') {
        model.link = Link.reconnecting;
        tell();
      }
      await wait(600);
      if (page == 'tiktok-saved') showTikTokSheet(ctx, goSetup, model);
      if (const {'tiktok', 'tiktok-new-key', 'tiktok-no-pc'}.contains(page)) {
        await tap((w) => w.key == const Key('go-tiktok'));
      }
      if (page == 'title') await tap((w) => w.key == const Key('goTitle'));
    case 'share' || 'share-screen':
      openStreamTab!();
      await wait(1500);
      await tap((w) => w.key == const Key('optShare'));
      await wait(1500);
      if (page == 'share-screen') await tap((w) => w.key == const Key('share-screen'));
    case 'chat-more':
      await word('Chat');
      await wait();
      await tap((w) => w.key == const Key('chatGear'));
    case 'blocked':
      model.client
        ..why = Why.blocked
        ..blocked = (_, _) async => true;
      model.link = Link.reconnecting;
      tell();
    case 'anywhere':
      go(FromAnywherePage(model: model, code: 's1'));
    case 'anywhere-on':
      link();
      go(FromAnywherePage(model: model, code: 's1'));
    case 'pc-page':
      go(MyPcPage(model: model));
    case 'title-sheet' || 'title-youtube' || 'title-replace':
      goSetup.setSameTitle(false);
      final titles = Titles(
        (action, [data = const {}]) async => action == 'details.categories'
            ? {'categories': []}
            : {
                'title': data['platform'] == 'kick' ? 'Kick Only Title' : 'Walk With The Sloths',
                'category': {'id': '1', 'name': 'Just Chatting'},
                if (data['platform'] == 'youtube') ...{'description': 'Cozy sloths.', 'privacy': 'public'},
                'limits': {'title': data['platform'] == 'twitch' ? 140 : 100},
              },
      );
      await titles.load(['twitch', 'youtube', 'kick']);
      showTitleSheet(ctx, titles, const ['twitch', 'youtube', 'kick']);
      await wait();
      if (page == 'title-youtube') await tap((w) => w.key == const Key('titleTab-youtube'));
      if (page == 'title-replace') await tap((w) => w.key == const Key('titleSave'));
    case 'bot' || 'bot-timers' || 'bot-mod':
      openBot(ctx, model);
      await wait(1500);
      if (page == 'bot-timers') await word('Timed Messages');
      if (page == 'bot-mod') await word('Mod');
    case 'ban':
      await word('Chat');
      await wait();
      await banWithUndo(ctx, model, 'twitch', 'u3', 'AVeryLongDisplayNameThatGoesOnAndOn', inChat: true);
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
        moving: const {'twitch', 'youtube'},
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
