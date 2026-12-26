// Scratch, never merged: the viewer's pages on a simulator. tmp/page says which page to show.
import 'dart:async';
import 'dart:io';

import 'package:flutter/gestures.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/i18n.dart';
import 'package:sprigcast_companion/ui/form.dart';
import 'package:sprigcast_companion/ui/theme.dart';
import 'package:sprigcast_companion/ui/viewer_home.dart';
import 'package:sprigcast_companion/ui/viewer_start.dart';
import 'package:sprigcast_companion/viewer/guide.dart';
import 'package:sprigcast_companion/viewer/viewer.dart';

import 'viewer_fake.dart';

Element? _find(bool Function(Widget w) test) {
  Element? got;
  void look(Element e) {
    if (got != null) return;
    if (test(e.widget)) {
      got = e;
      return;
    }
    e.visitChildren(look);
  }

  WidgetsBinding.instance.rootElement!.visitChildren(look);
  return got;
}

Future<void> tap(bool Function(Widget w) test) async {
  final e = _find(test);
  if (e == null) return debugPrint('DEMO nothing to tap');
  await Scrollable.ensureVisible(e, alignment: 0.5);
  await Future<void>.delayed(const Duration(milliseconds: 300));
  final box = e.renderObject! as RenderBox;
  final at = box.localToGlobal(box.size.center(Offset.zero));
  debugPrint('DEMO tap at $at');
  GestureBinding.instance.handlePointerEvent(PointerDownEvent(pointer: 91, position: at));
  await Future<void>.delayed(const Duration(milliseconds: 60));
  GestureBinding.instance.handlePointerEvent(PointerUpEvent(pointer: 91, position: at));
  await Future<void>.delayed(const Duration(milliseconds: 600));
}

/// The script writes the page's name into the app's own tmp folder (an app on iOS sees no environment from simctl).
String _page() {
  final f = File('${Directory.systemTemp.path}/page');
  return f.existsSync() ? f.readAsStringSync().trim() : 'welcome';
}

Future<void> key(String k) => tap((w) => w.key == Key(k));

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // ignore: invalid_use_of_visible_for_testing_member
  FlutterSecureStorage.setMockInitialValues({'firstRunSeenViewer': 'yes'});
  final page = _page();
  restOrientation();
  await Future.wait([loadLanguage(), loadDevice()]);
  await critterGuide.load();
  Canopy.use(WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark);
  final real = page.startsWith('real-');
  final h = FakeHelper();
  if (page == 'starter') h.state = viewerState(partner: false, caught: []);
  if (page == 'caught') h.state = viewerState(caught: [1, 2]);
  if (page == 'nobody') h.state = viewerState(out: false);
  if (const {'bag', 'shop', 'buy', 'hurt', 'delete'}.contains(page)) {
    h.state = viewerState(
      bag: {'jar': 12, 'honey': 3},
      items: {'dewberry': 2, 'sunpetal': 1, 'zestroot': 1, 'coolmint': 4},
      hurt: hurtPartner(),
    );
  }
  final v = real ? Viewer() : h.viewer();
  if (!real) {
    await v.signIn('twitch');
    await v.watch(const Streamer('101', 'WWWWWWWWWWWWWWWWWWWWWWWWW'));
    await v.watch(const Streamer('100', 'SlothBloom'));
  }
  const tabs = {'critters': 1, 'critter': 1, 'stream': 2, 'nobody': 2, 'caught': 2, 'bag': 3, 'shop': 3, 'buy': 3};
  runApp(
    MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: Canopy.theme(),
      builder: (context, child) => FormWatcher(
        child: WithDuoFold(child: Builder(builder: (context) => fitTextToScreen(context, child))),
      ),
      home: page == 'welcome'
          ? WelcomePage(onStream: () {}, onWatch: () {})
          : real || page == 'signin'
          ? ViewerSignIn(viewer: v, onBack: () {})
          : ViewerHome(viewer: v, onStream: () {}, tab: tabs[page] ?? 0),
    ),
  );
  await Future<void>.delayed(const Duration(milliseconds: 2500));
  if (real) {
    await key('watchSignIn-${page.substring(5)}');
    // the place's own page stays up for its picture; then Cancel must close it and free the buttons
    Timer(const Duration(seconds: 14), v.cancelSignIn);
  }
  if (page == 'moves') {
    await key('swapMoves');
    await key('into-Leaf Swipe');
  }
  if (page == 'watching') await key('watching');
  if (page == 'switch') await key('viewerChip');
  if (page == 'critter') await tap((w) => w is Text && w.data == critterGuide.critter(5)!.name);
  if (page == 'shop' || page == 'buy') await tap((w) => w is Text && w.data == 'Shop');
  if (page == 'buy') {
    await key('buy-honey');
    await key('more');
  }
  if (page == 'delete') {
    await key('viewerChip');
    await key('viewerApp');
    await key('deleteMine');
  }
  if (page == 'caught') {
    await key('throwBasket');
    h.room.say({
      'type': 'state',
      ...viewerState(caught: [1, 2, 5]),
    });
  }
}
