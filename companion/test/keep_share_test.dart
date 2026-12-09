// A share must outlive its tab: turning the phone (one pane becomes two) or picking another tab rebuilds the tab,
// and that used to stop the screen share.
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/camera/camera_link.dart';
import 'package:sprigcast_companion/camera/camera_slot.dart';
import 'package:sprigcast_companion/ui/camera_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fake_sprigcast.dart';

class SavedLeaf extends CameraKeeper {
  const SavedLeaf() : super('screen');
  @override
  Future<CameraLink?> load() async => CameraLink(url: Uri.parse('https://192.168.1.20:4456/phone'), key: 'k');
  @override
  Future<void> save(CameraLink link) async {}
}

void main() {
  testWidgets('the screen sender stays when the Screen tab goes away and comes back', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('FlutterWebRTC.Method'),
      (_) async => null,
    );
    final pc = FakeSprigCast();
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    Widget app(Widget child) => MaterialApp(
      theme: Canopy.theme(),
      home: Scaffold(body: child),
    );
    await tester.pumpWidget(app(CameraTab(model: model, screen: true, keeper: const SavedLeaf())));
    await tester.pump();
    final slot = model.cameraSlot(screen: true);
    final sender = slot.sender;
    expect(sender, isNotNull);

    await tester.pumpWidget(app(const SizedBox())); // another tab, or the two-pane layout
    await tester.pump();
    expect(slot.sender, same(sender));
    expect(() => sender!.addListener(() {}), returnsNormally); // not disposed

    await tester.pumpWidget(app(CameraTab(model: model, screen: true)));
    await tester.pump();
    expect(model.cameraSlot(screen: true).sender, same(sender));
  });
}
