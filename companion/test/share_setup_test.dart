// The Share tab for someone new: no leaf in the garden (one button adds it, or the steps on an older SprigCast), then
// linked, saying which leaf it sends to; and Home before SprigCast is connected.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/share_setup_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_sender.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';
import 'package:sprigcast_companion/ui/home_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show busyPc, loadFonts;

final shots = Platform.environment['SHOTS'];

Future<void> _shot(WidgetTester tester, String name) async {
  if (shots == null) return;
  final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
  await tester.runAsync(() async {
    final image = await boundary.toImage(pixelRatio: 2);
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    await File('$shots/$name.png').writeAsBytes(png!.buffer.asUint8List());
  });
}

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 20)));
    await tester.pump(const Duration(milliseconds: 50));
  }
}

Future<void> _show(WidgetTester tester, CompanionModel model, Widget page, Size size) async {
  tester.view.physicalSize = size * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    RepaintBoundary(
      key: const ValueKey('shot'),
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: Canopy.theme(),
        builder: fitTextToScreen,
        home: ListenableBuilder(
          listenable: model,
          builder: (_, _) => Scaffold(
            backgroundColor: Canopy.bg,
            body: SafeArea(child: page),
          ),
        ),
      ),
    ),
  );
}

Future<void> _end(WidgetTester tester, CompanionModel model) async {
  model.client.close();
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 10));
}

void main() {
  setUpAll(loadFonts);
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    Canopy.use(true);
  });
  tearDown(() => appLang.value = 'en');

  for (final (lang, size) in [
    ('en', const Size(412, 915)),
    ('es', const Size(320, 640)),
    ('fr', const Size(320, 640)),
  ]) {
    testWidgets('no leaf yet: one button adds it, and the tab says where it goes ($lang)', (tester) async {
      appLang.value = lang;
      final pc = busyPc()
        ..answers['app.info'] = {
          'features': ['phone.cameras', 'phone.addLeaf'],
        }
        ..answers['phone.cameras'] = {'cameras': <Map<String, dynamic>>[]}
        ..answers['phone.addLeaf'] = {
          'sourceId': 's9',
          'name': 'Phone Camera',
          'kind': 'camera',
          'code': 'c9',
          'bloom': 'Gaming',
          'visible': false,
        }
        ..answers['phone.cameraKey'] = {'url': 'https://192.168.1.20:4456/phone/c9', 'key': 'k9'};
      final model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      await _show(tester, model, CameraTab(model: model), size);
      model.client.connect();
      await _settle(tester);
      expect(find.byKey(const Key('addLeaf')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await _shot(tester, 'share-add-$lang');
      // (SprigCast lists the new leaf from now on)
      pc.answers['phone.cameras'] = {
        'cameras': [
          {'sourceId': 's9', 'name': 'Phone Camera', 'kind': 'camera', 'code': 'c9', 'bloom': 'Gaming'},
        ],
      };
      await tester.tap(find.byKey(const Key('addLeaf')));
      await _settle(tester);
      expect(pc.got.where((m) => m['do'] == 'phone.addLeaf').single['data']['kind'], 'camera');
      expect(pc.got.where((m) => m['do'] == 'phone.cameraKey').single['data']['source'], 's9');
      expect(tester.widget<Text>(find.byKey(const Key('goesTo'))).data, t('Goes to {0}', ['Gaming']));
      // added while live: it's hidden, and the phone says so
      expect(find.byType(SnackBar), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pump(const Duration(seconds: 9));
      await tester.pump(const Duration(seconds: 1));
      await _shot(tester, 'share-linked-$lang');
      await _end(tester, model);
    });
  }

  for (final (lang, size) in [('en', const Size(412, 915)), ('fr', const Size(320, 640))]) {
    testWidgets('another garden open in SprigCast: the tab says so before Start, and offers a fix ($lang)', (
      tester,
    ) async {
      appLang.value = lang;
      Map<String, dynamic> leaf(String code, String bloom) => {
        'sourceId': 's-$code',
        'name': 'Phone Camera',
        'kind': 'camera',
        'code': code,
        'bloom': bloom,
      };
      final pc = busyPc()
        ..answers['app.info'] = {
          'features': ['phone.cameras', 'phone.addLeaf'],
        }
        ..answers['phone.cameras'] = {
          'cameras': [leaf('c9', 'Test')],
        }
        ..answers['phone.cameraKey'] = {'url': 'https://192.168.1.20:4466/phone/c9', 'key': 'k9'};
      final model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      await _show(tester, model, CameraTab(key: const Key('a'), model: model), size);
      model.client.connect();
      await _settle(tester);
      // the only leaf: linked by itself, and it's in the open garden
      expect(find.byKey(const Key('shareGo')), findsOneWidget);
      expect(find.byKey(const Key('leafFix')), findsNothing);
      expect(tester.widget<Text>(find.byKey(const Key('shareNote'))).data, t('Tap To Send To Your PC'));

      // another garden with no phone leaf: one button adds one there
      pc.answers['phone.cameras'] = {'cameras': <Map<String, dynamic>>[]};
      await _show(tester, model, CameraTab(key: const Key('b'), model: model), size);
      await _settle(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('shareNote'))).data,
        t('The garden open in SprigCast has no Phone Camera sprig.'),
      );
      expect(find.text(t('Add My Camera')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await _shot(tester, 'share-other-garden-$lang');
      // Start looks once more and holds, instead of three tries that can't reach SprigCast
      final asked = pc.got.where((m) => m['do'] == 'phone.cameras').length;
      await tester.tap(find.byKey(const Key('shareGo')));
      await _settle(tester);
      expect(pc.got.where((m) => m['do'] == 'phone.cameras').length, asked + 1);
      expect(model.cameraSlot(screen: false).sender?.state, Sending.off);

      // another garden with someone else's phone leaf: pick it
      pc.answers['phone.cameras'] = {
        'cameras': [leaf('c7', 'Gaming')],
      };
      await _show(tester, model, CameraTab(key: const Key('c'), model: model), size);
      await _settle(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('shareNote'))).data,
        t("This phone's sprig isn't in the garden open in SprigCast."),
      );
      expect(find.text(t('Pick A Sprig')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await _shot(tester, 'share-other-leaf-$lang');
      // the kept link is still there: back in the first garden it works again
      expect(model.cameraSlot(screen: false).link?.url.path, '/phone/c9');
      pc.answers['phone.cameras'] = {
        'cameras': [leaf('c9', 'Test')],
      };
      await _show(tester, model, CameraTab(key: const Key('d'), model: model), size);
      await _settle(tester);
      expect(tester.widget<Text>(find.byKey(const Key('shareNote'))).data, t('Tap To Send To Your PC'));

      // its leaf sits in a bloom that isn't on air: what it sends wouldn't show
      pc.answers['phone.cameras'] = {
        'cameras': [leaf('c9', 'BRB')],
      };
      await _show(tester, model, CameraTab(key: const Key('e'), model: model), size);
      await _settle(tester);
      expect(tester.widget<Text>(find.byKey(const Key('shareNote'))).data, t("{0} isn't on air right now.", ['BRB']));
      expect(tester.takeException(), isNull);
      await _shot(tester, 'share-off-air-$lang');

      // a leaf in two blooms: SprigCast names the one on air, and switching blooms asks again before any warning
      void onAir(String name) => pc.answers['blooms.list'] = {
        'blooms': [
          for (final b in ((pc.answers['blooms.list'] as Map)['blooms'] as List).cast<Map>())
            {
              ...b,
              'onAir': b['name'] == name ? ['horizontal', 'vertical'] : [],
            },
        ],
      };
      onAir('Gaming With Friends Late Night');
      pc.answers['phone.cameras'] = {
        'cameras': [leaf('c9', 'Gaming With Friends Late Night')],
      };
      model.loadBlooms().ignore();
      await _settle(tester);
      await _show(tester, model, CameraTab(key: const Key('f'), model: model), size);
      await _settle(tester);
      expect(tester.widget<Text>(find.byKey(const Key('shareNote'))).data, t('Tap To Send To Your PC'));
      final before = pc.got.where((m) => m['do'] == 'phone.cameras').length;
      onAir('BRB');
      pc.answers['phone.cameras'] = {
        'cameras': [leaf('c9', 'BRB')],
      };
      model.loadBlooms().ignore();
      await _settle(tester);
      expect(pc.got.where((m) => m['do'] == 'phone.cameras').length, greaterThan(before));
      expect(tester.widget<Text>(find.byKey(const Key('shareNote'))).data, t('Tap To Send To Your PC'));
      await _end(tester, model);
    });
  }

  testWidgets("a PC that didn't answer offers another look, never a second leaf", (tester) async {
    final pc = busyPc()
      ..answers['app.info'] = {
        'features': ['phone.cameras', 'phone.addLeaf'],
      }
      ..errors['phone.cameras'] = {'code': 'failed', 'message': 'SprigCast took too long to answer.'};
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await _show(tester, model, CameraTab(model: model), const Size(412, 915));
    model.client.connect();
    await _settle(tester);
    expect(find.text('SprigCast took too long to answer. Look again in a moment.'), findsOneWidget);
    expect(find.byKey(const Key('addLeaf')), findsNothing);
    await _shot(tester, 'share-no-answer');
    pc.errors.clear();
    pc.answers['phone.cameras'] = {'cameras': <Map<String, dynamic>>[]};
    await tester.tap(find.byKey(const Key('lookAgain')));
    await _settle(tester);
    expect(find.byKey(const Key('addLeaf')), findsOneWidget);
    await _end(tester, model);
  });

  for (final screen in [false, true]) {
    testWidgets('an older SprigCast: the steps on the PC (${screen ? 'screen' : 'camera'})', (tester) async {
      final pc = busyPc()
        ..answers['app.info'] = {
          'features': ['phone.cameras', 'phone.thumb'],
        }
        ..answers['phone.cameras'] = {'cameras': <Map<String, dynamic>>[]};
      final model = CompanionModel(
        SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
      );
      await _show(tester, model, CameraTab(model: model, screen: screen), const Size(412, 915));
      model.client.connect();
      await _settle(tester);
      expect(find.byKey(const Key('addLeaf')), findsNothing);
      expect(find.text('Click + Add, then Phone ${screen ? 'Screen (Wi-Fi)' : 'Camera'}.'), findsOneWidget);
      expect(find.text('Name it Phone Screen.'), findsNothing);
      final asked = pc.got.where((m) => m['do'] == 'phone.cameras').length;
      await tester.tap(find.text('Look Again'));
      await _settle(tester);
      expect(pc.got.where((m) => m['do'] == 'phone.cameras').length, greaterThan(asked));
      await _shot(tester, 'share-steps-${screen ? 'screen' : 'camera'}');
      await _end(tester, model);
    });
  }

  testWidgets('Home before SprigCast is connected says so, not "Not Live"', (tester) async {
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: busyPc().connect),
    );
    await _show(tester, model, HomeTab(model: model, onChat: () {}), const Size(412, 915));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.byKey(const Key('healthLine')), findsNothing);
    expect(find.text('Your blooms show here when SprigCast is connected.'), findsOneWidget);
    await _shot(tester, 'home-not-connected');
    await _end(tester, model);
  });
}
