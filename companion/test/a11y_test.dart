// Screen readers (TalkBack, VoiceOver) hear the app's own chips and tabs as buttons that say whether they're on.
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/theme.dart';

void main() {
  testWidgets('a chip is a button and says when it is on', (tester) async {
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Row(
            children: [
              Chip2(label: 'Mic On', on: true, onTap: () {}),
              Chip2(label: '720p', on: false, onTap: () {}),
            ],
          ),
        ),
      ),
    );
    expect(
      tester.getSemantics(find.text('Mic On')),
      matchesSemantics(label: 'Mic On', isButton: true, isSelected: true, hasSelectedState: true, hasTapAction: true),
    );
    expect(
      tester.getSemantics(find.text('720p')),
      matchesSemantics(label: '720p', isButton: true, hasSelectedState: true, hasTapAction: true),
    );
    handle.dispose();
  });
}
