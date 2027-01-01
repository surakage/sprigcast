// The SprigCast account on the phone (user 2027-01-01, Petal phone-07/v3/account): the code, the backup's allow-list,
// the sign-in with the PC's Allow, signed-out answers, the deletes, and the screens on phones, a tablet and a fold.
// To also save pictures:  SHOTS=/some/folder flutter test test/account_test.dart
import 'dart:convert';
import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:sprigcast_companion/account/account.dart';
import 'package:sprigcast_companion/account/account_pages.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/kit.dart' show showKitSheet;
import 'package:sprigcast_companion/ui/me_tab.dart';
import 'package:sprigcast_companion/ui/scanner_error.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;
import 'spacing.dart';

/// The session kept in memory, as the Keystore would.
class MemoryKeep extends AccountKeep {
  final map = <String, String>{};
  bool mark = true;
  @override
  Future<String?> read(String key) async => map[key];
  @override
  Future<void> write(String key, String? value) async => value == null ? map.remove(key) : map[key] = value;
  @override
  Future<bool> installed() async => mark;
  @override
  Future<void> markInstalled() async => mark = true;
}

/// The service, answering from a list per call.
class FakeService {
  final calls = <(String, String, Object?)>[];
  final answers = <String, List<Answer>>{};
  void on(String call, Answer a) => (answers[call] ??= []).add(a);

  Future<Answer> send(
    String method,
    String path, {
    Object? json,
    List<int>? bytes,
    Map<String, String> headers = const {},
    String? session,
    bool raw = false,
  }) async {
    calls.add((method, path, json ?? bytes));
    final list = answers['$method $path'];
    if (list == null || list.isEmpty) return Answer(404, {'error': 'not_found'});
    return list.length == 1 ? list.first : list.removeAt(0);
  }
}

final _now = DateTime.now().millisecondsSinceEpoch ~/ 1000;

Map<String, dynamic> _view({String name = 'Suraruisuh', int deleting = 0, bool two = true}) => {
  'id': 'a1',
  'name': name,
  'picture': {'kind': 'none'},
  'links': [
    {'id': 'l1', 'place': 'twitch', 'name': name, 'linked': _now - 86400},
    {'id': 'l2', 'place': 'youtube', 'name': name, 'linked': _now - 86400},
  ],
  'backups': [
    {'id': 'b1', 'made': _now - 600, 'size': 41000, 'label': 'Garden: Main', 'blooms': 83, 'plugins': 12},
    {
      'id': 'b2',
      'made': _now - 90000,
      'size': 40000,
      'label': 'Garden: Saturday Cozy Games With Friends',
      'blooms': 41,
      'plugins': 12,
    },
    {'id': 'b3', 'made': _now - 86400 * 4, 'size': 39000, 'label': 'MY-PC', 'blooms': 120, 'plugins': 9},
  ],
  'two_step': two,
  'recovery_codes_left': 8,
  'phone_backup': {'id': 'p1', 'made': _now - 1200, 'size': 900, 'label': 'android'},
  'devices': [
    {'id': 'd1', 'kind': 'android', 'last_used': _now, 'this': true},
    {'id': 'd2', 'kind': 'windows', 'last_used': _now, 'this': false},
    {'id': 'd3', 'kind': 'iphone', 'last_used': _now - 86400 * 3, 'this': false},
  ],
  'deleting_at': deleting,
};

Future<(Account, FakeService, MemoryKeep)> _signedIn({Map<String, dynamic>? view, List<String>? cleared}) async {
  final svc = FakeService();
  final keep = MemoryKeep()
    ..map['session'] = 's1'
    ..map['view'] = jsonEncode(view ?? _view());
  svc.on('GET /v1/me', Answer(200, view ?? _view()));
  final a = Account(keep: keep, send: svc.send, onElsewhere: () async => cleared?.add('all'));
  await a.load();
  return (a, svc, keep);
}

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    GoSetup.testAndroid = true;
  });
  tearDown(() => GoSetup.testAndroid = null);

  test('a code is 8 of the service letters, typed, spaced or in the link', () {
    expect(readCode('k7pm-4rtw'), 'K7PM4RTW');
    expect(readCode(' K7PM 4RTW '), 'K7PM4RTW');
    expect(readCode('https://account.slothbloom.com/p#K7PM4RTW'), 'K7PM4RTW');
    expect(readCode('K7PM4RT'), isNull); // too short
    expect(readCode('K7PM4RT0'), isNull); // no 0
    expect(readCode('IOLU2345'), isNull); // no I, O, L or U
  });

  test('the phone backup holds only its allow-list: never keys, servers, sign-ins, pairing or pictures', () {
    final all = {
      'golive.mode': 'phone',
      'golive.on.twitch': 'on',
      'golive.chat.twitch': 'suraruisuh',
      'golive.title': 'Cozy stream',
      'golive.yt.description': 'Hi',
      'golive.standby.style': 'sloth',
      'golive.standby.line': 'Back soon',
      'golive.own.name': 'My Server',
      'app.lang': 'fr',
      'golive.fx.voice': 'deep',
      'golive.fx.face': 'sloth',
      // never
      'golive.key.twitch': 'live_123',
      'golive.server.own': 'rtmp://x/live_123',
      'golive.signin.twitch': 'refresh',
      'golive.youtube.signin': 'refresh',
      'golive.kick.last': 'x',
      'golive.standby.pictures': '/data/me.jpg',
      'host': '192.168.1.2',
      'key': 'pairing',
      'pcId': 'pc',
      'camera.front': 'x',
      'viewer.name': 'x',
      'account.session': 's',
    };
    final back = unpackSetup(packSetup(all, kind: 'android'));
    expect(back.keys.toSet(), {
      'golive.mode', 'golive.on.twitch', 'golive.chat.twitch', 'golive.title', 'golive.yt.description', //
      'golive.standby.style', 'golive.standby.line', 'golive.own.name', 'app.lang', 'golive.fx.voice', //
      'golive.fx.face',
    });
    final c = countSetup(back);
    expect((c.places, c.cards, c.titles, c.effects), (2, 1, 2, 2));
    // a file that holds more than it may: only the allowed keys come back
    final bad = gzip.encode(
      utf8.encode(
        jsonEncode({
          'keys': {'golive.key.twitch': 'stolen', 'golive.mode': 'pc', 'host': 'evil'},
        }),
      ),
    );
    expect(unpackSetup(bad), {'golive.mode': 'pc'});
  });

  test('signing in: the claim, the wait for Allow, then the session is kept', () async {
    final svc = FakeService()
      ..on('POST /v1/phone/claim', Answer(200, {'claim': 'c1', 'expires_in': 300}))
      ..on('POST /v1/phone/wait', Answer(202, {'state': 'asking'}))
      ..on('POST /v1/phone/wait', Answer(202, {'state': 'asking'}))
      ..on('POST /v1/phone/wait', Answer(200, {'state': 'allowed', 'session': 's9', 'account': _view()}));
    final keep = MemoryKeep();
    final a = Account(keep: keep, send: svc.send);
    await a.load();
    expect(a.signedIn, isFalse);
    final c = await a.claim('K7PM4RTW');
    expect(c.claim, 'c1');
    expect(svc.calls.first.$3, {'code': 'K7PM4RTW', 'device': 'android'});
    final r = await a.wait('c1', open: () => true, first: Duration.zero, later: Duration.zero);
    expect(r, 'allowed');
    expect(svc.calls.where((c) => c.$2 == '/v1/phone/wait').length, 3);
    expect(a.signedIn, isTrue);
    expect(a.name, 'Suraruisuh');
    expect(keep.map['session'], 's9');
  });

  test('the wait stops when the sheet closes, and a No or an old code ends it', () async {
    final svc = FakeService()..on('POST /v1/phone/wait', Answer(202, {'state': 'asking'}));
    final a = Account(keep: MemoryKeep(), send: svc.send);
    var open = 3;
    expect(await a.wait('c', open: () => open-- > 0, first: Duration.zero), 'stopped');
    svc.answers.clear();
    svc.on('POST /v1/phone/wait', Answer(403, {'error': 'denied'}));
    expect(await a.wait('c', open: () => true, first: Duration.zero), 'denied');
    svc.answers.clear();
    svc.on('POST /v1/phone/wait', Answer(410, {'error': 'ran_out'}));
    expect(await a.wait('c', open: () => true, first: Duration.zero), 'ran_out');
    svc.answers.clear();
    svc.on('POST /v1/phone/wait', Answer(409, {'error': 'used'}));
    expect(await a.wait('c', open: () => true, first: Duration.zero), 'used');
    // too many asks or no network: it keeps asking (slower) until Allow
    svc.answers.clear();
    svc
      ..on('POST /v1/phone/wait', Answer(429, {'error': 'slow_down'}))
      ..on('POST /v1/phone/wait', Answer(202, {'state': 'asking'}))
      ..on('POST /v1/phone/wait', Answer(200, {'state': 'allowed', 'session': 's2', 'account': _view()}));
    expect(await a.wait('c', open: () => true, first: Duration.zero, later: Duration.zero), 'allowed');
  });

  test('a fresh install drops a session left in the Keychain', () async {
    final keep = MemoryKeep()
      ..mark = false
      ..map['session'] = 'old';
    final a = Account(keep: keep, send: FakeService().send);
    await a.load();
    expect(a.signedIn, isFalse);
    expect(keep.map['session'], isNull);
    expect(keep.mark, isTrue);
  });

  test('signed out elsewhere clears the phone; a plain end keeps it', () async {
    final cleared = <String>[];
    var (a, svc, _) = await _signedIn(cleared: cleared);
    svc.answers['GET /v1/me'] = [
      Answer(401, {'error': 'signed_out_elsewhere'}),
    ];
    await a.refresh();
    expect(a.signedIn, isFalse);
    expect(a.ended, Ended.elsewhere);
    expect(cleared, ['all']);
    cleared.clear();
    (a, svc, _) = await _signedIn(cleared: cleared);
    svc.answers['GET /v1/me'] = [
      Answer(401, {'error': 'signed_out'}),
    ];
    await a.refresh();
    expect(a.ended, Ended.ranOut);
    expect(cleared, isEmpty);
  });

  test('deleting: two-step now with its code, or in 24 hours; a delete that ran shows the notice once', () async {
    var (a, svc, keep) = await _signedIn();
    svc.on('DELETE /v1/me', Answer(401, {'error': 'wrong_code'}));
    expect(await a.delete(code: '123456'), 'wrong_code');
    expect(a.signedIn, isTrue);
    svc.answers['DELETE /v1/me'] = [
      Answer(200, {'deleted': true}),
    ];
    expect(await a.delete(code: '654321'), 'deleted');
    expect(svc.calls.last.$3, {'code': '654321'});
    expect(a.signedIn, isFalse);
    expect(a.deletedNotice, isTrue);
    expect(keep.map['deletedNotice'], 'yes');
    await a.noticeSeen();
    expect(a.deletedNotice, isFalse);

    (a, svc, keep) = await _signedIn(view: _view(two: false));
    svc.on('DELETE /v1/me', Answer(202, {'deleting_at': _now + 86400}));
    expect(await a.delete(typed: true), 'waiting');
    expect(svc.calls.last.$3, {'confirm': 'DELETE'});
    expect(a.deletingAt, _now + 86400);
    // its time passed: the next answer is signed_out, and that is the delete
    a.view!['deleting_at'] = _now - 5;
    svc.answers['GET /v1/me'] = [
      Answer(401, {'error': 'signed_out'}),
    ];
    await a.refresh();
    expect(a.ended, Ended.deleted);
    expect(a.deletedNotice, isTrue);
  });

  test('the phone backup sends only allowed settings, and a second one with no change is skipped', () async {
    FlutterSecureStorage.setMockInitialValues({'golive.mode': 'phone', 'golive.key.twitch': 'live_1', 'host': 'h'});
    final (a, svc, _) = await _signedIn();
    svc.on('PUT /v1/me/phone-backup', Answer(201, {'id': 'p2', 'made': _now, 'size': 80, 'label': 'android'}));
    expect(await a.backUp(), 'ok');
    final sent = unpackSetup(svc.calls.last.$3! as List<int>);
    expect(sent, {'golive.mode': 'phone'});
    final n = svc.calls.length;
    expect(await a.backUp(byItself: true), 'ok');
    expect(svc.calls.length, n);
    svc.answers['PUT /v1/me/phone-backup'] = [
      Answer(429, {'error': 'too_soon'}),
    ];
    expect(await a.backUp(), 'too_soon');
    expect(a.backupFailed, isNull); // too soon is not a failure
  });

  testWidgets('signing in from Me: type the code, wait for Allow, then the Account page', (tester) async {
    final svc = FakeService()
      ..on('POST /v1/phone/claim', Answer(200, {'claim': 'c1'}))
      ..on('POST /v1/phone/wait', Answer(200, {'state': 'allowed', 'session': 's', 'account': _view()}))
      ..on('GET /v1/me', Answer(200, _view()));
    account = Account(keep: MemoryKeep(), send: svc.send);
    await tester.runAsync(account.load);
    await _show(tester, const KitScaffold(child: MeTab()));
    expect(find.text('Optional'), findsOneWidget);
    await tester.tap(find.byKey(const Key('meAccount')));
    await tester.pumpAndSettle();
    expect(find.text('One Account, Phone and PC'), findsOneWidget);
    await tester.tap(find.byKey(const Key('accountScan')));
    await tester.pumpAndSettle();
    // (no camera in a test: the scanner shows its own error; the code is typed)
    await tester.enterText(find.byType(TextField), 'k7pm4rtw');
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pumpAndSettle();
    expect(find.text('Account'), findsOneWidget);
    expect(find.text('Suraruisuh'), findsOneWidget);
    expect(svc.calls.first.$3, {'code': 'K7PM4RTW', 'device': 'android'});
  });

  for (final (form, w, h, tablet) in const [
    ('phone', 412.0, 915.0, false),
    ('small', 320.0, 568.0, false),
    ('se', 375.0, 667.0, false), // iPhone SE: short, though not small() (Hawthorn 2027-01-01)
    ('tablet', 1280.0, 800.0, true),
    ('fold-open', 884.0, 1104.0, true),
  ]) {
    for (final dark in [true, false]) {
      final name = '$form-${dark ? 'dark' : 'light'}';
      testWidgets('the account fits: $name', (tester) async {
        tester.view.physicalSize = Size(w, h) * 2;
        tester.view.devicePixelRatio = 2;
        addTearDown(tester.view.reset);
        Canopy.use(dark);
        Future<void> shot(String what, {bool settle = true}) async {
          settle ? await tester.pumpAndSettle() : await tester.pump(const Duration(milliseconds: 400));
          expect(tester.takeException(), isNull, reason: what);
          if (shots != null) await shotEveryLanguage(tester, '$shots/$what-$name');
        }

        Future<void> page(Widget p) async {
          await _show(
            tester,
            tablet
                ? Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Expanded(flex: 42, child: KitScaffold(child: MeTab())),
                      Expanded(flex: 58, child: p),
                    ],
                  )
                : p,
          );
          await tester.runAsync(() async {
            for (final e in find.byType(Image).evaluate()) {
              await precacheImage((e.widget as Image).image, e);
            }
          });
          await tester.pump();
        }

        // signed out
        account = Account(keep: MemoryKeep(), send: FakeService().send);
        await tester.runAsync(account.load);
        await page(tablet ? const AccountIntroPage() : const KitScaffold(child: MeTab()));
        await shot('account-me-out');
        if (!tablet) {
          await page(const AccountIntroPage());
          await shot('account-intro');
        }
        await page(const KitScaffold(child: SizedBox()));
        showKitSheet<void>(tester.element(find.byType(SizedBox).last), (_) => const SignInSheet(camera: false));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'K7PM4R');
        await shot('account-code');
        Navigator.pop(tester.element(find.byType(SignInSheet)));
        await tester.pumpAndSettle();
        // the camera (in a test it can't open: this is the refused look)
        showKitSheet<void>(
          tester.element(find.byType(SizedBox).last),
          (c) => SignInSheet(
            cameraStandIn: ClipRRect(
              borderRadius: BorderRadius.circular(26),
              child: scannerError(c, const MobileScannerException(errorCode: MobileScannerErrorCode.permissionDenied)),
            ),
          ),
        );
        await tester.pumpAndSettle();
        await shot('account-code-camera-refused');
        Navigator.pop(tester.element(find.byType(SignInSheet)));
        await tester.pumpAndSettle();
        for (final step in ['waiting', 'denied', 'ranOut']) {
          showKitSheet<void>(
            tester.element(find.byType(SizedBox).last),
            (_) => SignInSheet(camera: false, showStep: step),
          );
          final wait = step == 'waiting';
          wait ? await tester.pump(const Duration(milliseconds: 600)) : await tester.pumpAndSettle();
          await shot('account-code-$step', settle: !wait);
          Navigator.pop(tester.element(find.byType(SignInSheet)));
          wait ? await tester.pump(const Duration(seconds: 1)) : await tester.pumpAndSettle();
        }
        // the sign-in ran out: Me says so
        account = Account(keep: MemoryKeep()..map['ended'] = 'ranOut', send: FakeService().send);
        await tester.runAsync(account.load);
        await page(const KitScaffold(child: MeTab()));
        await shot('account-me-ran-out');
        // the account was deleted: the notice at the next open
        account = Account(keep: MemoryKeep()..map['deletedNotice'] = 'yes', send: FakeService().send);
        await tester.runAsync(account.load);
        await page(const KitScaffold(child: MeTab()));
        showDeletedNotice(tester.element(find.byType(MeTab).first));
        await tester.pumpAndSettle();
        await shot('account-deleted-notice');
        Navigator.pop(tester.element(find.byType(MeTab).first));
        await tester.pumpAndSettle();

        // signed in, with a long name (French is the longest)
        final (a, svc, _) = await tester.runAsync(
          () => _signedIn(view: _view(name: 'Suraruisuh la Paresseuse Cosmique')),
        ) as (Account, FakeService, MemoryKeep);
        account = a;
        svc.on('GET /v1/me/phone-backup', Answer(404, {}));
        if (!tablet) {
          await page(const KitScaffold(child: MeTab()));
          await shot('account-me-in');
        }
        await page(const AccountPage());
        await shot('account-page');
        await page(const PhoneBackupPage());
        await shot('account-phone-backup');
        a.backupFailed = DateTime.now();
        await page(const PhoneBackupPage());
        await shot('account-phone-backup-failed');
        a.backupFailed = null;
        svc.answers['GET /v1/me/phone-backup'] = [
          Answer(
            200,
            {},
            packSetup({
              'golive.on.twitch': 'on',
              'golive.on.kick': 'on',
              'golive.chat.youtube': 'x',
              'golive.standby.style': 'sloth',
              'golive.privacy.style': 'curtain',
              'golive.title': 'Cozy',
              'golive.fx.voice': 'deep',
            }, kind: 'android'),
          ),
        ];
        await tester.runAsync(
          () => tester.tap(find.byKey(const Key('backupRestoreNow'))).then((_) async {
            await Future<void>.delayed(const Duration(milliseconds: 20));
          }),
        );
        await tester.pumpAndSettle();
        await shot('account-bring-back');
        Navigator.pop(tester.element(find.text('Bring Back Your Phone Setup?').last));
        await tester.pumpAndSettle();
        await page(const PcBackupsPage());
        await shot('account-pc-backups');
        await page(const SecurityPage());
        await shot('account-security');
        await page(const DevicesPage());
        await shot('account-devices');
        await tester.tap(find.byKey(const Key('deviceOut-d2')));
        await tester.pumpAndSettle();
        await shot('account-sign-it-out');
        Navigator.pop(tester.element(find.byKey(const Key('confirmYes'))));
        await tester.pumpAndSettle();
        await page(const PrivacyPage());
        await shot('account-privacy');
        await page(const KitScaffold(child: SizedBox()));
        showKitSheet<void>(tester.element(find.byType(SizedBox).last), (_) => const DeleteSheet(twoStep: true));
        await tester.pumpAndSettle();
        await tester.enterText(find.descendant(of: find.byType(DeleteSheet), matching: find.byType(TextField)), '123');
        await shot('account-delete-two-step');
        Navigator.pop(tester.element(find.byType(DeleteSheet)));
        await tester.pumpAndSettle();
        showKitSheet<void>(tester.element(find.byType(SizedBox).last), (_) => const DeleteSheet(twoStep: false));
        await tester.pumpAndSettle();
        await tester.enterText(
          find.descendant(of: find.byType(DeleteSheet), matching: find.byType(TextField)),
          'DELETE',
        );
        await shot('account-delete-typed');
        Navigator.pop(tester.element(find.byType(DeleteSheet)));
        await tester.pumpAndSettle();
        a.view!['deleting_at'] = _now + 86400;
        await page(const AccountPage());
        await shot('account-deleting');
        // Sign Out never covers a row: it sits 12 px or more under the last one (Petal 2027-01-01)
        final lastRow = tester.getRect(find.byKey(const Key('accountPrivacy'), skipOffstage: false));
        final signOut = tester.getRect(find.byKey(const Key('accountSignOut'), skipOffstage: false));
        expect(signOut.top - lastRow.bottom, greaterThanOrEqualTo(12), reason: 'Sign Out under the rows ($name)');
        appLang.value = 'en';
      });
    }
  }
}

/// Me is a tab in the app: a page of its own here.
class KitScaffold extends StatelessWidget {
  const KitScaffold({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => Scaffold(body: SafeArea(child: child));
}

Future<void> _show(WidgetTester tester, Widget page) async {
  await tester.pumpWidget(
    RepaintBoundary(
      key: const ValueKey('shot'),
      child: ValueListenableBuilder<String>(
        valueListenable: appLang,
        builder: (_, lang, _) => MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: Canopy.theme(),
          locale: Locale(lang),
          supportedLocales: const [Locale('en'), Locale('es'), Locale('fr')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          builder: fitTextToScreen,
          home: page,
        ),
      ),
    ),
  );
  await tester.pump();
}
