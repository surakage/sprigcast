// Mark: one tap puts a Twitch stream marker and a recording chapter (stream.marker, Root PR 1636) and says where.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/api/client.dart';
import 'package:sprigcast_companion/api/model.dart';
import 'package:sprigcast_companion/ui/home_tab.dart';
import 'package:sprigcast_companion/ui/theme.dart';

import 'fit_test.dart' show busyPc;

void main() {
  testWidgets('Mark asks stream.marker and says where it went', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    tester.view.physicalSize = const Size(412, 2400) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final pc = busyPc()
      ..answers['app.info'] = {
        'features': ['phone.cameras', 'stream.marker'],
      }
      ..answers['stream.marker'] = {
        'ok': true,
        'where': ['recording', 'twitch'],
      };
    final model = CompanionModel(
      SprigCastClient(host: 'pc', port: 4455, key: 'k', events: CompanionModel.wanted, socket: pc.connect),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: Canopy.theme(),
        home: Scaffold(
          body: HomeTab(model: model, onChat: () {}),
        ),
      ),
    );
    model.client.connect();
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    await tester.tap(find.text('Mark'));
    for (var i = 0; i < 4; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    expect(pc.got.where((m) => m['do'] == 'stream.marker' || m['action'] == 'stream.marker'), isNotEmpty);
    expect(find.text('Marked on Twitch and the recording.'), findsOneWidget);
    model.client.close();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 10)); // the note's own timer
  });
}
