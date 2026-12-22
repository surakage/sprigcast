import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show visibleForTesting;
import 'package:flutter/painting.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';

import '../log.dart';

/// The streamer's own pictures for the Stand By, Privacy and Dead Zone cards (user 2026-12-19: "personalize the brb screens so that they can use their
/// own image background or a group of images"). Picked from the phone's photos (Android's photo picker, no
/// storage permission), shrunk to at most 1920 on the long side, and copied into the app's own folder, so a photo
/// deleted from the gallery later still works on stream. Only file names are kept in settings; none are logged.

/// Pictures a streamer can keep (each one is drawn only when it shows, so more only costs storage).
const myPicturesMost = 10;

/// How often a set of pictures changes while the camera is paused: 'pause' = a new one each pause, else seconds.
const myPictureEveryChoices = ['pause', '15', '30', '60'];

/// The Stand By style id for the streamer's own pictures (next to stand_by.dart's drawn styles).
const myPicturesStyle = 'mine';

/// Tests put the copies here instead of the app's folder.
@visibleForTesting
Directory? myPicturesTestFolder;

/// The folder the copies live in.
Future<Directory> myPicturesFolder() async {
  final test = myPicturesTestFolder;
  if (test != null) return test;
  final base = await getApplicationSupportDirectory();
  final dir = Directory('${base.path}/stand-by-pictures');
  if (!dir.existsSync()) dir.createSync(recursive: true);
  return dir;
}

/// Opens the phone's photo picker for up to [room] pictures and copies them in. Returns the new files' names
/// (empty when the streamer picked nothing).
Future<List<String>> pickMyPictures(int room, {ImagePicker? picker}) async {
  if (room <= 0) return [];
  final p = picker ?? ImagePicker();
  final picked = room == 1
      ? [
          ?await p.pickImage(
            source: ImageSource.gallery,
            maxWidth: 1920,
            maxHeight: 1920,
            imageQuality: 88,
            requestFullMetadata: false,
          ),
        ]
      : await p.pickMultiImage(
          maxWidth: 1920,
          maxHeight: 1920,
          imageQuality: 88,
          limit: room,
          requestFullMetadata: false,
        );
  if (picked.isEmpty) return [];
  final dir = await myPicturesFolder();
  final names = <String>[];
  final stamp = DateTime.now().millisecondsSinceEpoch;
  for (final (i, x) in picked.take(room).indexed) {
    try {
      final bytes = await x.readAsBytes();
      // a picture that can't be read (an odd format) is left out instead of breaking the card later
      final codec = await ui.instantiateImageCodec(bytes, targetWidth: 8);
      codec.dispose();
      final dot = x.name.lastIndexOf('.');
      final ext = dot < 0 ? 'jpg' : x.name.substring(dot + 1).toLowerCase();
      final name = 'pic-$stamp-$i.${ext.length > 4 ? 'jpg' : ext}';
      await File('${dir.path}/$name').writeAsBytes(bytes, flush: true);
      names.add(name);
    } catch (e) {
      PhoneLog.add('cards: a picked picture was left out (${e.runtimeType})');
    }
  }
  PhoneLog.add('cards: ${names.length} own picture(s) added');
  return names;
}

/// Deletes one copy (the settings list is changed by the caller).
Future<void> dropMyPicture(String name) async {
  try {
    final f = File('${(await myPicturesFolder()).path}/$name');
    if (f.existsSync()) await f.delete();
  } catch (_) {}
}

/// The full path of a kept picture.
Future<String> myPicturePath(String name) async => '${(await myPicturesFolder()).path}/$name';

final _random = math.Random();

/// The next picture to show: in a set, a random one that isn't [last] (a set of one always shows that one).
String nextMyPicture(List<String> names, {String last = ''}) {
  if (names.isEmpty) return '';
  final choices = names.length > 1 ? names.where((n) => n != last).toList() : names;
  return choices[_random.nextInt(choices.length)];
}

/// Decodes [bytes] only as big as a [w] x [h] card needs (the picture covers the card, so its shorter side fits).
Future<ui.Image> decodeForCard(Uint8List bytes, int w, int h) async {
  final buffer = await ui.ImmutableBuffer.fromUint8List(bytes);
  final desc = await ui.ImageDescriptor.encoded(buffer);
  final scale = math.max(w / desc.width, h / desc.height);
  final tw = math.min(desc.width, (desc.width * scale).ceil());
  final th = math.min(desc.height, (desc.height * scale).ceil());
  final codec = await desc.instantiateCodec(targetWidth: tw, targetHeight: th);
  final frame = await codec.getNextFrame();
  codec.dispose();
  desc.dispose();
  buffer.dispose();
  return frame.image;
}

/// Draws the streamer's own picture over the whole card (cropped to fill it, never stretched or barred), with
/// [line] (their own words or a joke) on a soft dark strip at the bottom when there is one, and [title] (what a
/// Privacy or Dead Zone card says: "PRIVACY LOCK ON · Mic Is Off") on one at the top.
void drawMyPicture(Canvas c, ui.Image? pic, String line, double w, double h, {String title = ''}) {
  c.save();
  c.clipRect(Rect.fromLTWH(0, 0, w, h));
  c.drawRect(Rect.fromLTWH(0, 0, w, h), Paint()..color = const Color(0xff0e0e10));
  if (pic != null) {
    final iw = pic.width.toDouble(), ih = pic.height.toDouble();
    final scale = math.max(w / iw, h / ih);
    final sw = w / scale, sh = h / scale;
    final src = Rect.fromLTWH((iw - sw) / 2, (ih - sh) / 2, sw, sh);
    c.drawImageRect(pic, src, Rect.fromLTWH(0, 0, w, h), Paint()..filterQuality = FilterQuality.medium);
  }
  _strip(c, title.trim(), w, h, top: true);
  _strip(c, line.trim(), w, h, top: false);
  c.restore();
}

/// Words on a soft dark strip near the top or bottom edge ('' = none).
void _strip(Canvas c, String words, double w, double h, {required bool top}) {
  if (words.isEmpty) return;
  final size = math.max(14.0, math.min(w, h) * 0.055);
  final tp = TextPainter(
    text: TextSpan(
      text: words,
      style: TextStyle(
        fontFamily: 'Nunito',
        fontWeight: FontWeight.w800,
        fontSize: size,
        color: const Color(0xffffffff),
      ),
    ),
    textAlign: TextAlign.center,
    textDirection: TextDirection.ltr,
    maxLines: 2,
    ellipsis: '…',
  )..layout(maxWidth: w * 0.86);
  final pad = size * 0.6;
  final boxH = tp.height + pad * 1.4;
  final y = top ? h * 0.05 : h - boxH - h * 0.05;
  final box = RRect.fromRectAndRadius(
    Rect.fromCenter(center: Offset(w / 2, y + boxH / 2), width: tp.width + pad * 2.4, height: boxH),
    Radius.circular(boxH / 2.4),
  );
  c.drawRRect(box, Paint()..color = const Color(0xb3000000));
  tp.paint(c, Offset((w - tp.width) / 2, y + (boxH - tp.height) / 2));
}

/// The card from a kept picture as raw RGBA (what the stream takes). A missing or broken file gives a plain dark
/// card with the words, so a pause never shows a stale picture ([mustRead]: it throws instead).
Future<({Uint8List rgba, int width, int height})> myPictureRgba(
  String path,
  String line,
  int w,
  int h, {
  String title = '',
  bool mustRead = false,
}) async {
  w = math.max(16, w);
  h = math.max(16, h);
  ui.Image? pic;
  try {
    pic = await decodeForCard(await File(path).readAsBytes(), w, h);
  } catch (e) {
    PhoneLog.add('cards: own picture not read (${e.runtimeType})');
    if (mustRead) rethrow;
  }
  final recorder = ui.PictureRecorder();
  final c = Canvas(recorder, Rect.fromLTWH(0, 0, w.toDouble(), h.toDouble()));
  drawMyPicture(c, pic, line, w.toDouble(), h.toDouble(), title: title);
  final image = await recorder.endRecording().toImage(w, h);
  pic?.dispose();
  try {
    final data = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    return (rgba: data!.buffer.asUint8List(), width: image.width, height: image.height);
  } finally {
    image.dispose();
  }
}
