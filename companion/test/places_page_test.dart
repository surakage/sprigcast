// The phone's own Places page lists every place the Stream tab has, TikTok too.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/golive/phone_live.dart';
import 'package:sprigcast_companion/golive/places_page.dart';
import 'package:sprigcast_companion/golive/tiktok_sheet.dart';
import 'package:sprigcast_companion/ui/theme.dart';

void main() {
  testWidgets('TikTok is on the phone\'s Places, says when its key is refused, and opens its own sheet', (
    tester,
  ) async {
    FlutterSecureStorage.setMockInitialValues({});
    tester.view
      ..devicePixelRatio = 1
      ..physicalSize = const Size(412, 915);
    addTearDown(tester.view.reset);
    addTearDown(() => goSetup.saveKey('tiktok', '', null));
    await tester.pumpWidget(MaterialApp(theme: Canopy.theme(), home: const PlacesPage()));
    await tester.pumpAndSettle();
    for (final p in phonePlaces) {
      expect(find.byKey(Key('place-${p.id}')), findsOneWidget, reason: p.id);
    }
    final row = find.byKey(const Key('place-tiktok'));
    goSetup
      ..saveKey('tiktok', 'sk', 'rtmps://tiktok.example/live')
      ..setRefused('tiktok');
    await tester.pumpAndSettle();
    expect(find.descendant(of: row, matching: find.text('New Key Needed')), findsOneWidget);
    await tester.tap(find.text('TikTok'));
    await tester.pumpAndSettle();
    expect(find.byType(TikTokSheet), findsOneWidget);
  });
}
