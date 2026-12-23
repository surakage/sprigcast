// My Cards (user 2026-12-22): Stand By, Privacy and Dead Zone each take the streamer's own pictures and words.
//
// To also save pictures:  SHOTS=/some/folder flutter test test/cards_picker_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/my_pictures.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/cards_page.dart';
import 'package:sprigcast_companion/golive/privacy_card.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/golive/stand_by.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

final shots = Platform.environment['SHOTS'];

Future<Uint8List> _photo(Color color) async {
  final rec = ui.PictureRecorder();
  final c = Canvas(rec);
  c.drawRect(const Rect.fromLTWH(0, 0, 800, 450), Paint()..color = color);
  c.drawCircle(const Offset(400, 225), 120, Paint()..color = const Color(0xffffe08a));
  final image = await rec.endRecording().toImage(800, 450);
  return (await image.toByteData(format: ui.ImageByteFormat.png))!.buffer.asUint8List();
}

/// The picture on each card shown (a privacy look's own; null = not read yet).
Iterable<ui.Image?> _art(WidgetTester tester) => tester
    .widgetList<CustomPaint>(find.byType(CustomPaint))
    .map((p) => p.painter)
    .whereType<CardPainter>()
    .where((p) => privacyStyles.contains(p.style))
    .map((p) => p.art);

void main() {
  late Directory folder;
  setUpAll(loadFonts);
  setUp(() {
    folder = Directory.systemTemp.createTempSync('cards');
    myPicturesTestFolder = folder;
    GoSetup.testAndroid = true;
    FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
  });
  tearDown(() {
    myPicturesTestFolder = null;
    GoSetup.testAndroid = null;
    appLang.value = 'en';
    folder.deleteSync(recursive: true);
  });

  test('each card keeps its own look, words and pictures', () async {
    final s = GoSetup();
    await s.load();
    s.privacyCard.addPictures(['a.png']);
    s.privacyCard.set(line: 'own', own: 'Back in a minute');
    s.deadCard.set(style: 'signalNight', line: 'none');
    final again = GoSetup();
    await again.load();
    expect((again.privacyCard.style, again.privacyCard.own), (myPicturesStyle, 'Back in a minute'));
    expect((again.deadCard.style, again.deadCard.line), ('signalNight', 'none'));
    expect((again.standBy.style, again.standBy.line, again.standBy.pictures.length), (surprise, 'joke', 0));
    again.deadCard.set(style: 'padlock'); // another card's look is never loaded
    final third = GoSetup();
    await third.load();
    expect(third.deadCard.style, surprise);
  });

  test('the lock and dead zone cards go out with the own picture, or the drawn card when it is gone', () async {
    final s = GoSetup();
    await s.load();
    const red = Color(0xffc02020), blue = Color(0xff2040c0);
    File('${folder.path}/red.png').writeAsBytesSync(await _photo(red));
    File('${folder.path}/blue.png').writeAsBytesSync(await _photo(blue));
    s.privacyCard.addPictures(['red.png']);
    s.deadCard.addPictures(['blue.png']);
    s.deadCard.set(line: 'none');
    final cards = <String, Map>{};
    const ch = MethodChannel('sprigcast/phoneLive');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(ch, (call) async {
      if (call.method.endsWith('Card')) cards[call.method] = call.arguments as Map;
      return call.method == 'start' ? {'textureId': 7} : null;
    });
    List<int> at(String card, double x, double y) {
      final c = cards[card]!, w = c['width'] as int, h = c['height'] as int, px = c['rgba'] as Uint8List;
      final i = ((y * h).round() * w + (x * w).round()) * 4;
      return [px[i], px[i + 1], px[i + 2]];
    }

    final live = PhoneLive();
    await live.start(s, upright: false);
    await Future<void>.delayed(const Duration(milliseconds: 600));
    expect(at('lockCard', 0.02, 0.5), [0xc0, 0x20, 0x20]);
    expect(at('deadZoneCard', 0.02, 0.5), [0x20, 0x40, 0xc0]);
    // the lock's own picture still says what it is; None leaves the dead zone picture bare
    bool words(String card, List<int> picture) =>
        [for (var x = 0.3; x < 0.7; x += 0.01) at(card, x, 0.09)].any((p) => p.toString() != picture.toString());
    expect(words('lockCard', [0xc0, 0x20, 0x20]), isTrue);
    expect(words('deadZoneCard', [0x20, 0x40, 0xc0]), isFalse);
    await live.stop();

    // the copy is gone: the drawn Privacy card, never a blank one
    File('${folder.path}/red.png').deleteSync();
    cards.clear();
    final second = PhoneLive();
    await second.start(s, upright: false);
    await Future<void>.delayed(const Duration(milliseconds: 600));
    expect(at('lockCard', 0.02, 0.5), isNot([0x0e, 0x0e, 0x10]));
    await second.stop();
    messenger.setMockMethodCallHandler(ch, null);
  });

  for (final (lang, width) in [('en', 412.0), ('es', 320.0), ('fr', 320.0)]) {
    testWidgets('My Cards: all three, nothing cut ($lang, ${width.toInt()} wide)', (tester) async {
      appLang.value = lang;
      Canopy.use(true);
      final s = (await tester.runAsync(() async {
        final s = GoSetup();
        await s.load();
        for (final (n, c) in [('a.png', const Color(0xff2f6b4f)), ('b.png', const Color(0xff6b3f7a))]) {
          File('${folder.path}/$n').writeAsBytesSync(await _photo(c));
        }
        return s;
      }))!;
      final kept = <String, ImageProvider>{};
      myPictureImage = (f) => kept.putIfAbsent(f.path, () => MemoryImage(f.readAsBytesSync()));
      addTearDown(() => myPictureImage = (f) => FileImage(f));
      await tester.binding.setSurfaceSize(Size(width, 620));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      Future<void> show() async {
        await tester.pumpWidget(
          RepaintBoundary(
            key: const Key('shot'),
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: Canopy.theme(),
              builder: fitTextToScreen,
              home: CardsPage(setup: s),
            ),
          ),
        );
        await tester.pumpAndSettle();
      }

      Future<void> shot(String name) async {
        expect(tester.takeException(), isNull);
        if (shots == null) return;
        await tester.runAsync(() async {
          for (final e in find.byType(Image).evaluate()) {
            await precacheImage((e.widget as Image).image, e);
          }
        });
        await tester.pump();
        await tester.runAsync(() async {
          final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
          final png = await (await box.toImage(pixelRatio: 2)).toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/cards-$name-$lang.png').writeAsBytes(png!.buffer.asUint8List());
        });
      }

      await show();
      expect(find.byKey(const Key('standBy-bars')), findsOneWidget);
      await shot('standby');
      await tester.tap(find.byKey(const Key('card-privacy')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('standBy-padlock')), findsOneWidget);
      // the pictures are read one after the other
      for (var i = 0; i < 200 && !_art(tester).every((p) => p != null); i++) {
        await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 10)));
        await tester.pump();
      }
      expect(_art(tester), isNotEmpty);
      expect(_art(tester).every((p) => p != null), isTrue); // the shared pictures, not a bare card
      await shot('privacy');
      s.privacyCard.addPictures(['a.png', 'b.png']);
      s.privacyCard.set(line: 'none');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('myPictures')), findsOneWidget);
      await shot('privacy-own');
      await tester.tap(find.byKey(const Key('card-deadzone')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('standBy-signal')), findsOneWidget);
      expect(find.byKey(const Key('myPictures')), findsNothing); // Privacy's pictures aren't this card's
      await shot('deadzone');
      // one set for all three: the dead zone card says whose it uses
      s.setSameCards(true);
      await tester.pumpAndSettle();
      expect(find.text(t('Uses Your Stand By Pictures And Words')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  }

  testWidgets('an iPhone has no dead zone card to pick', (tester) async {
    GoSetup.testAndroid = false;
    final s = GoSetup();
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: CardsPage(setup: s),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Privacy'), findsOneWidget);
    expect(find.text('Dead Zone'), findsNothing);
  });
}
