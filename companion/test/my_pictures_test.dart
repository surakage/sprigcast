// The streamer's own Stand By pictures (user 2026-12-19: "personalize the brb screens so that they can use their own
// image background or a group of images"). To also save pictures: SHOTS=/some/folder flutter test test/my_pictures_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/my_pictures.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/setup.dart';
import 'package:sprigcast_companion/golive/stand_by.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show loadFonts;

/// A test photo: a sky-to-grass gradient with a sun, [w] x [h], as PNG bytes.
Future<Uint8List> photo(int w, int h, int hue) async {
  final r = ui.PictureRecorder();
  final c = Canvas(r);
  final colours = [
    [const Color(0xff3a7bd5), const Color(0xff6dd5ed)],
    [const Color(0xffff7e5f), const Color(0xfffeb47b)],
    [const Color(0xff7f00ff), const Color(0xffe100ff)],
  ][hue % 3];
  c.drawRect(
    Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()),
    Paint()..shader = ui.Gradient.linear(Offset.zero, Offset(0, h.toDouble()), colours),
  );
  c.drawRect(Rect.fromLTWH(0, h * 0.7, w.toDouble(), h * 0.3), Paint()..color = const Color(0xff2fae6b));
  c.drawCircle(Offset(w * 0.5, h * 0.4), h * 0.15, Paint()..color = const Color(0xfffff3b0));
  final image = await r.endRecording().toImage(w, h);
  final png = await image.toByteData(format: ui.ImageByteFormat.png);
  image.dispose();
  return png!.buffer.asUint8List();
}

void main() {
  final shots = Platform.environment['SHOTS'];
  late Directory folder;
  setUpAll(loadFonts);
  setUp(() {
    folder = Directory.systemTemp.createTempSync('my-pictures');
    myPicturesTestFolder = folder;
    FlutterSecureStorage.setMockInitialValues({});
    GoSetup.testAndroid = true;
  });
  tearDown(() {
    myPicturesTestFolder = null;
    GoSetup.testAndroid = null;
    folder.deleteSync(recursive: true);
  });

  Future<void> save(String name, ui.Image image) async {
    if (shots == null) return;
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    File('$shots/$name.png')
      ..createSync(recursive: true)
      ..writeAsBytesSync(png!.buffer.asUint8List());
  }

  test('a picture covers the whole card, wide or tall, with or without words', () async {
    for (final (pw, ph, name) in [(1600, 1200, 'wide'), (900, 1600, 'tall')]) {
      File('${folder.path}/$name.png').writeAsBytesSync(await photo(pw, ph, pw));
      for (final line in ['', 'Be right back, feeding the cat']) {
        final card = await myPictureRgba('${folder.path}/$name.png', line, 1280, 720);
        expect((card.width, card.height), (1280, 720));
        expect(card.rgba.length, 1280 * 720 * 4);
        // the corners are the photo (cropped to fill), never dark bars
        for (final (x, y) in [(2, 2), (1277, 2), (2, 717), (1277, 717)]) {
          final i = (y * 1280 + x) * 4;
          expect(card.rgba[i] + card.rgba[i + 1] + card.rgba[i + 2], greaterThan(120), reason: '$name $x,$y');
        }
        if (shots != null) {
          final r = ui.PictureRecorder();
          final pic = await decodeForCard(File('${folder.path}/$name.png').readAsBytesSync(), 1280, 720);
          drawMyPicture(Canvas(r), pic, line, 1280, 720);
          await save('my-picture-$name${line.isEmpty ? '' : '-words'}', await r.endRecording().toImage(1280, 720));
        }
      }
    }
    // a missing file still gives a card (dark, with the words), never an error
    final gone = await myPictureRgba('${folder.path}/gone.png', 'Back soon', 640, 360);
    expect((gone.width, gone.height), (640, 360));
  });

  test('a set never shows the same picture twice in a row', () {
    final names = ['a', 'b', 'c'];
    var last = '';
    for (var i = 0; i < 100; i++) {
      final n = nextMyPicture(names, last: last);
      expect(n, isNot(last));
      last = n;
    }
    expect(nextMyPicture(['only'], last: 'only'), 'only');
    expect(nextMyPicture([]), '');
  });

  test('pictures are kept, capped at 10, and removing the last goes back to Surprise Me', () async {
    final s = GoSetup();
    await s.load();
    for (var i = 0; i < 3; i++) {
      File('${folder.path}/p$i.png').writeAsBytesSync([1]);
    }
    s.standBy.addPictures(['p0.png', 'p1.png', 'p2.png']);
    expect((s.standBy.style, s.standBy.pictures.length), (myPicturesStyle, 3));
    s.standBy.setEvery('30');
    s.standBy.setEvery('7'); // not a choice: ignored
    s.standBy.addPictures(List.generate(20, (i) => 'x$i.png'));
    expect(s.standBy.pictures.length, myPicturesMost);

    final again = GoSetup();
    await again.load();
    expect((again.standBy.style, again.standBy.pictures.length, again.standBy.every), (myPicturesStyle, 10, '30'));

    for (final n in [...again.standBy.pictures]) {
      again.standBy.removePicture(n);
    }
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(again.standBy.style, surprise);
    expect(again.standBy.pictures, isEmpty);
    expect(File('${folder.path}/p0.png').existsSync(), isFalse); // the copy is deleted too
    final third = GoSetup();
    await third.load();
    expect(third.standBy.style, surprise);
  });

  test('pausing shows own pictures; a set changes on its timer while paused', () async {
    FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
    final s = GoSetup();
    await s.load();
    for (var i = 0; i < 3; i++) {
      File('${folder.path}/p$i.png').writeAsBytesSync(await photo(800, 600, i));
    }
    s.standBy.addPictures(['p0.png', 'p1.png', 'p2.png']);
    s.standBy.setEvery('15');
    s.standBy.set(line: 'none');
    PhoneLive.myTurnTime = (_) => const Duration(milliseconds: 150);
    final calls = <MethodCall>[];
    final ch = const MethodChannel('sprigcast/phoneLive');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, (call) async {
      calls.add(call);
      return call.method == 'start' ? {'textureId': 7} : null;
    });
    final live = PhoneLive();
    await live.start(s, upright: false);
    await live.readyStandBy();
    expect(live.cardStyle, myPicturesStyle);
    calls.clear();
    await live.pause(true);
    await Future<void>.delayed(const Duration(milliseconds: 700));
    final cards = calls.where((c) => c.method == 'standBy').toList();
    expect(cards.length, greaterThanOrEqualTo(2), reason: calls.map((c) => c.method).join(','));
    // each change is a different picture
    final a = (cards[0].arguments as Map)['rgba'] as Uint8List, b = (cards[1].arguments as Map)['rgba'] as Uint8List;
    final at = (40 * 1280 + 40) * 4;
    expect([a[at], a[at + 1], a[at + 2]], isNot([b[at], b[at + 1], b[at + 2]]));
    await live.pause(false);
    calls.clear();
    await Future<void>.delayed(const Duration(milliseconds: 400));
    expect(calls.where((c) => c.method == 'standBy').length, lessThanOrEqualTo(1)); // only the next one, drawn ahead
    // Each Pause: no timer
    s.standBy.setEvery('pause');
    await live.pause(true);
    calls.clear();
    await Future<void>.delayed(const Duration(milliseconds: 400));
    expect(calls.where((c) => c.method == 'standBy'), isEmpty);
    await live.pause(false);
    await live.stop();
    PhoneLive.myTurnTime = (s) => Duration(seconds: s);
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(ch, null);
  });

  // user 2026-12-19 "make sure nothing is clipped": the smallest phone (320 wide) up to a big one
  for (final width in [320.0, 360.0, 412.0]) {
    testWidgets(
      'the Stand By picker offers My Pictures, shows the set and its timer, and removes one, ${width.toInt()} wide',
      (tester) async {
        final s = (await tester.runAsync(() async {
          FlutterSecureStorage.setMockInitialValues({'golive.key.kick': 'sk_9', 'golive.on.kick': 'on'});
          final s = GoSetup();
          await s.load();
          return s;
        }))!;
        final kept = <String, ImageProvider>{}; // one provider per file, so the loaded copy is found again
        myPictureImage = (f) => kept.putIfAbsent(f.path, () => MemoryImage(f.readAsBytesSync()));
        addTearDown(() => myPictureImage = (f) => FileImage(f));
        await tester.binding.setSurfaceSize(Size(width, 760));
        Future<void> show() async {
          await tester.pumpWidget(
            MaterialApp(
              theme: Canopy.theme(),
              home: Scaffold(
                backgroundColor: Canopy.bg,
                body: SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: RepaintBoundary(
                    key: const Key('shot'),
                    child: Container(
                      color: Canopy.bg,
                      child: CardPicker(setup: s, picks: s.standBy),
                    ),
                  ),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();
        }

        Future<void> shot(String name) async {
          if (shots == null) return;
          await tester.runAsync(() async {
            for (final e in find.byType(Image).evaluate()) {
              await precacheImage((e.widget as Image).image, e);
            }
          });
          await tester.pumpWidget(const SizedBox()); // fresh pictures take the loaded copies
          await show();
          await tester.runAsync(() async {
            final box = tester.renderObject<RenderRepaintBoundary>(find.byKey(const Key('shot')));
            await save(name, await box.toImage(pixelRatio: 2));
          });
        }

        await show();
        expect(find.byKey(const Key('standBy-$myPicturesStyle')), findsOneWidget);
        expect(find.byKey(const Key('myPictures')), findsNothing);
        await shot('my-pictures-empty-${width.toInt()}');

        await tester.runAsync(() async {
          for (var i = 0; i < 3; i++) {
            File('${folder.path}/p$i.png').writeAsBytesSync(await photo(800, 600, i));
          }
        });
        s.standBy.addPictures(['p0.png', 'p1.png', 'p2.png']);
        await show();
        expect(find.byKey(const Key('myPictures')), findsOneWidget);
        expect(find.byKey(const Key('standByEvery-pause')), findsOneWidget);
        expect(find.byKey(const Key('myPicturesAdd')), findsOneWidget);
        await tester.tap(find.byKey(const Key('standByEvery-30')));
        await tester.pumpAndSettle();
        expect(s.standBy.every, '30');
        expect(tester.takeException(), isNull);
        await shot('my-pictures-set-${width.toInt()}');

        await tester.tap(find.byKey(const Key('myPictureRemove-p1.png')));
        await tester.pumpAndSettle();
        expect(s.standBy.pictures, ['p0.png', 'p2.png']);
        await tester.tap(find.byKey(const Key('myPictureRemove-p0.png')));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('standByEvery-pause')), findsNothing); // one picture: nothing to change
        await tester.ensureVisible(find.byKey(const Key('standBy-bars')));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const Key('standBy-bars')));
        await tester.pumpAndSettle();
        expect(s.standBy.style, 'bars');
        expect(find.byKey(const Key('myPictures')), findsNothing); // the set shows only while My Pictures is picked
        await tester.binding.setSurfaceSize(null);
      },
    );
  }
}
