// Mockups for the phone app overhaul (user 2026-12-12). Not a check: draws pictures of the proposed screens.
//   SHOTS=/some/folder flutter test test/mockups/ui2_mock_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:sprigcast_companion/ui/action_disc.dart';
import 'package:sprigcast_companion/ui/menu_sheet.dart' show CanopyToggle;
import 'package:sprigcast_companion/ui/theme.dart';

Future<void> loadFonts() async {
  final nunito = FontLoader('Nunito');
  for (final w in ['Regular', 'SemiBold', 'Bold', 'ExtraBold']) {
    nunito.addFont(File('assets/fonts/Nunito-$w.ttf').readAsBytes().then((b) => ByteData.sublistView(b)));
  }
  await nunito.load();
  final root = Platform.environment['FLUTTER_ROOT'];
  final icons = File('$root/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf');
  if (root != null && icons.existsSync()) {
    await (FontLoader('MaterialIcons')..addFont(icons.readAsBytes().then((b) => ByteData.sublistView(b)))).load();
  }
}

// ---------- shared pieces ----------

Widget header(String title, {bool live = true}) => Container(
  padding: const EdgeInsets.fromLTRB(16, 10, 12, 10),
  decoration: BoxDecoration(
    color: Canopy.chrome,
    border: Border(bottom: BorderSide(color: Canopy.edge)),
  ),
  child: Row(
    children: [
      Image.asset(Canopy.logo, width: 30, height: 30),
      const SizedBox(width: 10),
      Expanded(
        child: Text(
          title,
          style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: Canopy.bright),
        ),
      ),
      if (live) const OnAirPill(label: 'LIVE 1:02:05', filled: true),
      const SizedBox(width: 8),
      const HeaderDisc(fill: Canopy.menu, icon: Icons.menu_rounded, iconColor: Colors.white, size: 44),
    ],
  ),
);

Widget bottomBar(int picked) {
  const tabs = [
    ('Home', Icons.home_rounded),
    ('Chat', Icons.chat_bubble_rounded),
    ('Deck', Icons.grid_view_rounded),
    ('Share', Icons.cast_rounded),
  ];
  return Container(
    padding: const EdgeInsets.fromLTRB(10, 8, 10, 10),
    decoration: BoxDecoration(
      color: Canopy.chrome,
      border: Border(top: BorderSide(color: Canopy.edge)),
    ),
    child: Row(
      children: [
        for (var i = 0; i < tabs.length; i++)
          Expanded(
            child: Container(
              margin: const EdgeInsets.symmetric(horizontal: 4),
              padding: const EdgeInsets.symmetric(vertical: 7),
              decoration: i == picked
                  ? BoxDecoration(
                      color: Canopy.pick,
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(color: Canopy.pickEdge, width: 1.5),
                    )
                  : null,
              child: Column(
                children: [
                  Icon(tabs[i].$2, size: 26, color: i == picked ? Canopy.pickText : Canopy.bright),
                  const SizedBox(height: 2),
                  Text(
                    tabs[i].$1,
                    style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w800,
                      color: i == picked ? Canopy.pickText : Canopy.bright,
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    ),
  );
}

Widget card({String? title, List<Widget> actions = const [], required Widget child}) => Container(
  padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
  decoration: BoxDecoration(
    color: Canopy.section,
    borderRadius: BorderRadius.circular(18),
    border: Border.all(color: Canopy.sectionEdge, width: 1.5),
  ),
  child: Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (title != null) ...[
        Row(
          children: [
            Expanded(
              child: Text(
                title,
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18, color: Canopy.bright),
              ),
            ),
            for (final a in actions) ...[const SizedBox(width: 8), a],
          ],
        ),
        const SizedBox(height: 10),
      ],
      child,
    ],
  ),
);

Widget logo(String p, {double size = 26}) => ClipRRect(
  borderRadius: BorderRadius.circular(6),
  child: Image.asset('assets/brand/$p.png', width: size, height: size),
);

Widget dot(Color c) => Container(
  width: 9,
  height: 9,
  decoration: BoxDecoration(color: c, shape: BoxShape.circle),
);

Widget note(String s) => Text(
  s,
  style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700, color: Canopy.muted),
);

Widget page(String title, int tab, List<Widget> body, {bool live = true}) => Column(
  children: [
    header(title, live: live),
    Expanded(
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
        children: [
          for (final w in body) ...[w, const SizedBox(height: 12)],
        ],
      ),
    ),
    bottomBar(tab),
  ],
);

// ---------- 1 Home (controlling the PC) ----------

Widget home() => page('Home', 0, [
  IconPick<String>(
    items: const [('pc', Icons.desktop_windows_rounded, 'My PC'), ('phone', Icons.smartphone_rounded, 'This Phone')],
    value: 'pc',
    onPick: (_) {},
  ),
  card(
    child: DiscRow(
      children: [
        ActionDisc.pearl(icon: Icons.sensors_rounded, label: 'Live', iconColor: Canopy.live, on: true, onTap: () {}),
        ActionDisc.pearl(
          icon: Icons.fiber_manual_record_rounded,
          label: 'Record',
          iconColor: Canopy.remove.fill,
          onTap: () {},
        ),
        ActionDisc(icon: Icons.content_cut_rounded, label: 'Clip', color: Canopy.clip.fill, onTap: () {}),
        ActionDisc.pearl(icon: Icons.flag_rounded, label: 'Mark', onTap: () {}),
        ActionDisc(icon: Icons.info_outline_rounded, label: 'Details', color: const Color(0xFF3F7FD9), onTap: () {}),
      ],
    ),
  ),
  // health in one line: places, then dropped frames
  card(
    child: Row(
      children: [
        logo('twitch'),
        const SizedBox(width: 5),
        dot(Canopy.accent),
        const SizedBox(width: 12),
        logo('youtube'),
        const SizedBox(width: 5),
        dot(Canopy.accent),
        const SizedBox(width: 12),
        logo('kick'),
        const SizedBox(width: 5),
        dot(Canopy.accent),
        const Spacer(),
        Icon(Icons.speed_rounded, size: 20, color: Canopy.warn),
        const SizedBox(width: 4),
        Text(
          '1.0% dropped',
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.warn),
        ),
      ],
    ),
  ),
  card(
    title: 'Blooms',
    actions: [
      SizedBox(
        width: 150,
        child: IconPick<int>(
          words: false,
          items: const [
            (0, Icons.dashboard_rounded, 'Both'),
            (1, Icons.crop_landscape_rounded, 'Horizontal'),
            (2, Icons.crop_portrait_rounded, 'Vertical'),
          ],
          value: 0,
          onPick: (_) {},
        ),
      ),
    ],
    child: Column(
      children: [
        for (final pair in const [
          ['Starting Soon', 'Just Chatting'],
          ['Gaming Late Night', 'BRB'],
        ])
          Padding(
            padding: const EdgeInsets.only(bottom: 9),
            child: Row(
              children: [
                for (final (i, name) in pair.indexed) ...[
                  if (i == 1) const SizedBox(width: 9),
                  Expanded(child: bloomTile(name, onAir: name == 'Gaming Late Night')),
                ],
              ],
            ),
          ),
      ],
    ),
  ),
  card(
    title: 'My Buttons',
    actions: [ToolTile(color: Canopy.add, icon: Icons.add_rounded, tip: 'Add', onTap: () {})],
    child: DiscRow(
      children: [
        ActionDisc.pearl(icon: Icons.mic_rounded, label: 'Mic', iconColor: Canopy.accent, size: 50, onTap: () {}),
        ActionDisc.pearl(
          icon: Icons.headphones_rounded,
          label: 'Desktop',
          iconColor: Canopy.accent,
          size: 50,
          onTap: () {},
        ),
        ActionDisc.pearl(
          icon: Icons.volume_off_rounded,
          label: 'Music',
          iconColor: Canopy.remove.fill,
          size: 50,
          onTap: () {},
        ),
        ActionDisc(
          icon: Icons.bolt_rounded,
          label: 'Scene FX',
          color: Canopy.button,
          iconColor: Canopy.bright,
          size: 50,
          onTap: () {},
        ),
      ],
    ),
  ),
]);

Widget bloomTile(String name, {bool onAir = false}) => Container(
  height: 70,
  padding: const EdgeInsets.fromLTRB(12, 9, 10, 8),
  decoration: BoxDecoration(
    color: onAir ? Canopy.pick : Canopy.button,
    borderRadius: BorderRadius.circular(14),
    border: Border.all(color: onAir ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
  ),
  child: Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        name,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: onAir ? Canopy.pickText : Canopy.bright),
      ),
      const Spacer(),
      if (onAir)
        const Align(
          alignment: Alignment.centerRight,
          child: OnAirPill(label: 'On Air', filled: true, small: true),
        ),
    ],
  ),
);

// ---------- 2 Share (camera and screen to the PC in one tab) ----------

Widget share() => page('Share', 3, [
  IconPick<String>(
    items: const [('cam', Icons.videocam_rounded, 'Camera'), ('screen', Icons.stay_current_portrait_rounded, 'Screen')],
    value: 'cam',
    onPick: (_) {},
  ),
  card(
    title: 'Send To',
    actions: [ToolTile(color: const Color(0xFF73BDEA), icon: Icons.refresh_rounded, tip: 'Look Again', onTap: () {})],
    child: Column(
      children: [
        leafRow('Phone Camera', 'In Just Chatting', picked: true),
        const SizedBox(height: 8),
        leafRow('Face Cam (Phone)', 'Not in a bloom'),
      ],
    ),
  ),
  card(
    child: AspectRatio(
      aspectRatio: 16 / 9,
      child: Container(
        decoration: BoxDecoration(color: Colors.black, borderRadius: BorderRadius.circular(12)),
        child: const Center(child: Icon(Icons.videocam_rounded, color: Colors.white24, size: 56)),
      ),
    ),
  ),
  card(
    child: DiscRow(
      children: [
        ActionDisc(
          icon: Icons.play_arrow_rounded,
          label: 'Start',
          color: Canopy.save.fill,
          iconColor: Canopy.save.ink,
          size: 64,
          onTap: () {},
        ),
        ActionDisc(icon: Icons.cameraswitch_rounded, label: 'Flip', color: Canopy.camera, onTap: () {}),
        ActionDisc.pearl(icon: Icons.mic_rounded, label: 'Mic', iconColor: Canopy.accent, onTap: () {}),
        ActionDisc(icon: Icons.tune_rounded, label: 'Quality', color: Canopy.menu, onTap: () {}),
      ],
    ),
  ),
]);

Widget leafRow(String name, String where, {bool picked = false}) => Container(
  padding: const EdgeInsets.fromLTRB(10, 9, 12, 9),
  decoration: BoxDecoration(
    color: picked ? Canopy.pick : Canopy.button,
    borderRadius: BorderRadius.circular(14),
    border: Border.all(color: picked ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
  ),
  child: Row(
    children: [
      Container(
        width: 52,
        height: 38,
        decoration: BoxDecoration(color: Colors.black, borderRadius: BorderRadius.circular(8)),
        child: const Icon(Icons.videocam_rounded, color: Canopy.camera, size: 22),
      ),
      const SizedBox(width: 12),
      Expanded(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              name,
              style: TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 15.5,
                color: picked ? Canopy.pickText : Canopy.bright,
              ),
            ),
            Text(
              where,
              style: TextStyle(
                fontWeight: FontWeight.w700,
                fontSize: 13,
                color: picked ? Canopy.pickText.withValues(alpha: 0.75) : Canopy.muted,
              ),
            ),
          ],
        ),
      ),
      if (picked) Icon(Icons.check_circle_rounded, color: Canopy.pickText, size: 22),
    ],
  ),
);

// ---------- 3 Menu ----------

Widget menu() => Stack(
  children: [
    home(),
    Positioned.fill(child: Container(color: Colors.black54)),
    Positioned(
      left: 0,
      right: 0,
      bottom: 0,
      child: Container(
        padding: const EdgeInsets.fromLTRB(18, 10, 18, 24),
        decoration: BoxDecoration(
          color: Canopy.panel,
          borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
          border: Border(top: BorderSide(color: Canopy.sectionEdge, width: 1.5)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Container(
                width: 44,
                height: 5,
                decoration: BoxDecoration(color: Canopy.muted, borderRadius: BorderRadius.circular(9)),
              ),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Icon(Icons.desktop_windows_rounded, color: Canopy.accent, size: 22),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'SURAPC · Connected',
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                  ),
                ),
                Icon(Icons.dark_mode_rounded, color: Canopy.bright, size: 22),
                const SizedBox(width: 8),
                CanopyToggle(value: Canopy.dark),
              ],
            ),
            const SizedBox(height: 16),
            Wrap(
              alignment: WrapAlignment.spaceAround,
              runSpacing: 10,
              children: [
                ActionDisc(icon: Icons.group_add_rounded, label: 'Guest', color: Canopy.save.edge, onTap: () {}),
                ActionDisc(
                  icon: Icons.description_rounded,
                  label: 'Send Logs',
                  color: const Color(0xFF5560E8),
                  onTap: () {},
                ),
                ActionDisc(icon: Icons.auto_awesome_rounded, label: "What's New", color: Canopy.menu, onTap: () {}),
                ActionDisc(icon: Icons.favorite_rounded, label: 'Tip', color: Canopy.tip.$1, onTap: () {}),
                ActionDisc(icon: Icons.help_rounded, label: 'Help', color: const Color(0xFF3F7FD9), onTap: () {}),
                ActionDisc(icon: Icons.link_off_rounded, label: 'Forget PC', color: Canopy.remove.fill, onTap: () {}),
              ],
            ),
            const SizedBox(height: 10),
            Center(child: note('Version 0.1.0 · build 310')),
          ],
        ),
      ),
    ),
  ],
);

// ---------- 4 Go Live from this phone: setup ----------

Widget setup() => page('This Phone', 0, live: false, [
  IconPick<String>(
    items: const [('pc', Icons.desktop_windows_rounded, 'My PC'), ('phone', Icons.smartphone_rounded, 'This Phone')],
    value: 'phone',
    onPick: (_) {},
  ),
  card(
    title: 'Show',
    child: DiscRow(
      children: [
        ActionDisc(icon: Icons.videocam_rounded, label: 'Camera', color: Canopy.camera, on: true, onTap: () {}),
        ActionDisc(icon: Icons.stay_current_portrait_rounded, label: 'Screen', color: Canopy.camera, onTap: () {}),
        ActionDisc(icon: Icons.picture_in_picture_rounded, label: 'Both', color: Canopy.camera, onTap: () {}),
        ActionDisc(icon: Icons.switch_camera_rounded, label: 'Two Cams', color: Canopy.camera, onTap: () {}),
      ],
    ),
  ),
  card(
    title: 'Places',
    actions: [ToolTile(color: Canopy.add, icon: Icons.add_rounded, tip: 'Add a place', onTap: () {})],
    child: Row(
      mainAxisAlignment: MainAxisAlignment.spaceAround,
      children: [
        placeTile('twitch', 'Twitch', true),
        placeTile('youtube', 'YouTube', true),
        placeTile('kick', 'Kick', false),
      ],
    ),
  ),
  card(
    child: Row(
      children: [
        Icon(Icons.wifi_rounded, color: Canopy.accent, size: 22),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            '720p · 60 fps · 4.5 Mbps',
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: Canopy.bright),
          ),
        ),
        ToolTile(color: Canopy.edit, icon: Icons.edit_rounded, tip: 'Title and tags', onTap: () {}),
        const SizedBox(width: 8),
        ToolTile(color: Canopy.menu, icon: Icons.tune_rounded, tip: 'Quality and Stand By card', onTap: () {}),
      ],
    ),
  ),
  SizedBox(
    height: 64,
    child: Material(
      color: Canopy.live,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(999),
        side: const BorderSide(color: Canopy.liveEdge, width: 1.5),
      ),
      child: const Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(Icons.sensors_rounded, color: Colors.white, size: 28),
          SizedBox(width: 10),
          Text(
            'Go Live',
            style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 21),
          ),
        ],
      ),
    ),
  ),
]);

Widget placeTile(String p, String name, bool on) => Column(
  children: [
    Container(
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: on ? Canopy.pick : Canopy.button,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
      ),
      child: Opacity(opacity: on ? 1 : 0.45, child: logo(p, size: 40)),
    ),
    const SizedBox(height: 5),
    Text(
      name,
      style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: on ? Canopy.text : Canopy.muted),
    ),
  ],
);

// ---------- 5 On air from this phone ----------

Widget onAir() => Container(
  color: Colors.black,
  child: Column(
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 6),
        child: Row(
          children: [
            const OnAirPill(label: 'LIVE 12:47', filled: true),
            const SizedBox(width: 10),
            logo('twitch', size: 22),
            const SizedBox(width: 4),
            dot(Canopy.accent),
            const SizedBox(width: 8),
            logo('youtube', size: 22),
            const SizedBox(width: 4),
            dot(Canopy.accent),
            const Spacer(),
            const Icon(Icons.visibility_rounded, color: Colors.white70, size: 20),
            const SizedBox(width: 4),
            const Text(
              '23',
              style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 15),
            ),
          ],
        ),
      ),
      Expanded(
        child: Container(
          margin: const EdgeInsets.symmetric(horizontal: 10),
          decoration: BoxDecoration(color: const Color(0xFF1B2420), borderRadius: BorderRadius.circular(16)),
          child: Stack(
            children: [
              const Center(child: Icon(Icons.videocam_rounded, color: Colors.white24, size: 72)),
              Positioned(
                left: 10,
                right: 10,
                bottom: 10,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    for (final (p, u, t) in const [
                      ('twitch', 'mossy_dev', 'that light looks great'),
                      ('youtube', 'Fern', 'hi from YouTube!'),
                      ('kick', 'acornpal', 'gg'),
                    ])
                      Container(
                        margin: const EdgeInsets.only(top: 5),
                        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
                        decoration: BoxDecoration(color: Colors.black54, borderRadius: BorderRadius.circular(12)),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            logo(p, size: 16),
                            const SizedBox(width: 6),
                            Text(
                              '$u ',
                              style: const TextStyle(color: Canopy.kick, fontWeight: FontWeight.w800, fontSize: 14),
                            ),
                            Text(
                              t,
                              style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 14),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(8, 12, 8, 6),
        child: Theme(
          data: ThemeData(),
          child: DiscRow(
            children: [
              ActionDisc.pearl(
                icon: Icons.mic_rounded,
                label: 'Mic',
                iconColor: Canopy.accent,
                size: 54,
                labelColor: Colors.white,
                onTap: () {},
              ),
              ActionDisc(
                icon: Icons.cameraswitch_rounded,
                label: 'Flip',
                color: Canopy.camera,
                size: 54,
                labelColor: Colors.white,
                onTap: () {},
              ),
              ActionDisc(
                icon: Icons.pause_rounded,
                label: 'Stand By',
                color: const Color(0xFFD99A1E),
                size: 54,
                labelColor: Colors.white,
                onTap: () {},
              ),
              ActionDisc(
                icon: Icons.chat_rounded,
                label: 'Chat',
                color: Canopy.chat.fill,
                iconColor: Canopy.chat.ink,
                size: 54,
                labelColor: Colors.white,
                onTap: () {},
              ),
              ActionDisc(
                icon: Icons.more_horiz_rounded,
                label: 'More',
                color: Canopy.menu,
                size: 54,
                labelColor: Colors.white,
                onTap: () {},
              ),
            ],
          ),
        ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
        child: SizedBox(
          height: 54,
          child: Material(
            color: Canopy.remove.fill,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(999),
              side: BorderSide(color: Canopy.remove.edge, width: 1.5),
            ),
            child: const Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(Icons.stop_rounded, color: Colors.white, size: 26),
                SizedBox(width: 8),
                Text(
                  'Hold To End',
                  style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 18),
                ),
              ],
            ),
          ),
        ),
      ),
    ],
  ),
);

void main() {
  final shots = Platform.environment['SHOTS'];
  setUpAll(loadFonts);
  final screens = {'1-home': home, '2-share': share, '3-menu': menu, '4-golive-setup': setup, '5-on-air': onAir};
  for (final dark in [true, false]) {
    for (final e in screens.entries) {
      testWidgets('mock ${e.key} ${dark ? 'dark' : 'light'}', (tester) async {
        Canopy.use(dark);
        tester.view.physicalSize = const Size(412, 892) * 2;
        tester.view.devicePixelRatio = 2;
        addTearDown(tester.view.reset);
        await tester.pumpWidget(
          MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: Canopy.theme(),
            home: RepaintBoundary(
              key: const ValueKey('shot'),
              child: Scaffold(body: SafeArea(child: e.value())),
            ),
          ),
        );
        await tester.pump();
        if (shots == null) return;
        final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(const ValueKey('shot')));
        await tester.runAsync(() async {
          for (final w in [...find.byType(Image).evaluate()]) {
            final img = w.widget as Image;
            await precacheImage(img.image, w);
          }
        });
        await tester.pump();
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          await File('$shots/${dark ? 'dark' : 'light'}-${e.key}.png').writeAsBytes(png!.buffer.asUint8List());
        });
      });
    }
  }
}
