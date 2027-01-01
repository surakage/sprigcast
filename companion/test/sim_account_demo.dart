// Scratch, never merged: the account's pages on a simulator. tmp/page says "<language> <page>".
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/account/account.dart';
import 'package:sprigcast_companion/account/account_pages.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/feel.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/home.dart';
import 'package:sprigcast_companion/ui/kit.dart' show showKitSheet;
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/whats_new.dart';

import 'account_test.dart' show FakeService, MemoryKeep;
import 'fit_test.dart' show busyPc;
import 'sim_viewer_demo.dart' show tap;

final _now = DateTime.now().millisecondsSinceEpoch ~/ 1000;

Map<String, dynamic> _view({required bool two, int deleting = 0}) => {
  'id': 'a1',
  'name': 'CozyFern',
  'picture': {'kind': 'none'},
  'links': [
    {'id': 'l1', 'place': 'twitch', 'name': 'CozyFern', 'linked': _now - 86400},
    {'id': 'l2', 'place': 'youtube', 'name': 'Cozy Fern', 'linked': _now - 86400},
  ],
  'backups': [
    {'id': 'b1', 'made': _now - 600, 'size': 41000, 'label': 'Main', 'blooms': 12, 'plugins': 8},
    {'id': 'b2', 'made': _now - 90000, 'size': 40000, 'label': 'Main', 'blooms': 11, 'plugins': 8},
  ],
  'two_step': two,
  'recovery_codes_left': 8,
  'phone_backup': {'id': 'p1', 'made': _now - 1200, 'size': 900, 'label': deviceKind()},
  'devices': [
    {'id': 'd1', 'kind': deviceKind(), 'last_used': _now, 'this': true},
    {'id': 'd2', 'kind': 'windows', 'last_used': _now, 'this': false},
    {'id': 'd3', 'kind': 'android', 'last_used': _now - 86400 * 9, 'this': false},
  ],
  'deleting_at': deleting,
};

/// The real Keychain, as the app uses it: what it holds after a write, and after the app was deleted and put back.
Future<void> _keychain(String what) async {
  final out = File('${Directory.systemTemp.path}/said');
  final said = <String>[];
  try {
    final keep = AccountKeep();
    if (what == 'keep-write') {
      await keep.markInstalled();
      await keep.write('session', 'test-session');
      said.add('written, reads back: ${await keep.read('session') == 'test-session'}');
    } else {
      said.add('mark after putting it back: ${await keep.installed()}');
      said.add('the Keychain still has the old one: ${await keep.read('session') == 'test-session'}');
      final a = Account(send: FakeService().send);
      await a.load();
      said.add('signed in after that: ${a.signedIn}');
      said.add('left in the Keychain: ${await keep.read('session')}');
      said.add('mark now: ${await keep.installed()}');
    }
  } catch (e) {
    said.add('FAILED $e');
  }
  out.writeAsStringSync('${said.join('\n')}\n');
}

Future<void> key(String k) => tap((w) => w.key == Key(k));

void type(String words) {
  void look(Element e) {
    if (e is StatefulElement && e.state is EditableTextState) {
      (e.state as EditableTextState).updateEditingValue(TextEditingValue(text: words));
      return;
    }
    e.visitChildren(look);
  }

  WidgetsBinding.instance.rootElement!.visitChildren(look);
}

Future<void> wait([int ms = 1000]) => Future<void>.delayed(Duration(milliseconds: ms));

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final f = File('${Directory.systemTemp.path}/page');
  final asked = (f.existsSync() ? f.readAsStringSync().trim() : 'en me-out').split(' ');
  final (lang, page) = (asked[0], asked[1]);
  if (page.startsWith('keep-')) {
    await _keychain(page);
    return runApp(const SizedBox());
  }
  // ignore: invalid_use_of_visible_for_testing_member
  FlutterSecureStorage.setMockInitialValues({
    'whatsNewSeen': whatsNew.first.id,
    'firstRunSeen': 'yes',
    'buttonsMoved': 'yes',
  });
  restOrientation();
  await Future.wait([loadLanguage(), feel.load(), loadDevice()]);
  appLang.value = lang;
  final out = const {'me-out', 'intro', 'scan', 'wait', 'deleted'}.contains(page);
  final view = _view(
    two: page != 'delete-typed' && !page.startsWith('deleting'),
    deleting: page.startsWith('deleting') ? _now + 86000 : 0,
  );
  final svc = FakeService()
    ..on('POST /v1/phone/claim', Answer(200, {'claim': 'c1'}))
    ..on('POST /v1/phone/wait', Answer(202, {'state': 'asking'}))
    ..on('GET /v1/me', Answer(200, view));
  final keep = MemoryKeep();
  if (!out) {
    keep.map['session'] = 's1';
    keep.map['view'] = jsonEncode(view);
  }
  if (page == 'deleted') keep.map['deletedNotice'] = 'yes';
  account = Account(keep: keep, send: svc.send);
  await account.load();
  final model = CompanionModel(
    SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: busyPc().connect),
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
      home: Home(model: model, onForget: () {}, startTab: 6),
    ),
  );
  model.client.connect();
  await wait(3000);
  if (page.startsWith('me-')) return;
  if (page == 'deleted') return showDeletedNotice(nav.currentContext!);
  if (page.startsWith('delete-')) {
    showKitSheet<void>(nav.currentContext!, (_) => DeleteSheet(twoStep: page == 'delete-two'));
    await wait();
    return type(page == 'delete-two' ? '123' : 'DELETE');
  }
  await key('meAccount');
  await wait();
  if (page == 'scan' || page == 'wait') {
    await key('accountScan');
    await wait(1500);
    type(page == 'wait' ? 'K7PM4RTW' : 'K7PM');
    await wait();
    if (page == 'wait') await key('accountSignIn');
  }
  const opens = {
    'backup': 'accountPhoneBackup',
    'pcbackups': 'accountPcBackups',
    'security': 'accountSecurity',
    'devices': 'accountDevices',
    'privacy': 'accountPrivacy',
  };
  if (opens[page] != null) await key(opens[page]!);
  if (page == 'deleting-end') {
    await wait();
    void look(Element e) {
      if (e is StatefulElement && e.state is ScrollableState) {
        final p = (e.state as ScrollableState).position;
        p.jumpTo(p.maxScrollExtent);
      }
      e.visitChildren(look);
    }
    WidgetsBinding.instance.rootElement!.visitChildren(look);
  }
}
