// The four tabs (phones get tabs, never one long page): Live, Chat, Camera, Screen. The top bar shows the LIVE timer
// (pink) or a REC pill (pink outline) on every tab, and the connection when it isn't steady.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import '../main.dart' show look;
import 'camera_tab.dart';
import 'chat_tab.dart';
import 'live_tab.dart';
import 'theme.dart';
import 'tip.dart';

class Home extends StatefulWidget {
  const Home({super.key, required this.model, required this.onForget, this.startTab = 0});
  final CompanionModel model;
  final VoidCallback onForget;
  final int startTab;

  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  late int tab = widget.startTab;
  Timer? tick;

  static const tabs = [
    ('Live', Icons.sensors_rounded),
    ('Chat', Icons.chat_bubble_outline_rounded),
    ('Camera', Icons.videocam_outlined),
    ('Screen', Icons.smartphone_rounded),
  ];

  @override
  void initState() {
    super.initState();
    // The timer pill only needs a repaint once a second, and only while live or recording.
    tick = Timer.periodic(Duration(seconds: 1), (_) {
      if (widget.model.live || widget.model.recording) setState(() {});
    });
  }

  @override
  void dispose() {
    tick?.cancel();
    super.dispose();
  }

  Widget _pill(CompanionModel m) {
    final now = DateTime.now();
    if (m.live) return OnAirPill(label: 'LIVE ${clock(now.difference(m.liveSince!))}', filled: true);
    if (m.recording) {
      return OnAirPill(
        label: m.recordPaused ? 'REC PAUSED' : 'REC ${clock(now.difference(m.recordSince!))}',
        filled: false,
      );
    }
    return SizedBox.shrink();
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    return ListenableBuilder(
      listenable: m,
      builder: (context, _) => Scaffold(
        body: SafeArea(
          bottom: false,
          child: Column(
            children: [
              Container(
                padding: snug(context) ? EdgeInsets.fromLTRB(12, 4, 4, 6) : EdgeInsets.fromLTRB(16, 8, 10, 10),
                decoration: BoxDecoration(
                  color: Canopy.chrome,
                  border: Border(bottom: BorderSide(color: Canopy.edge)),
                ),
                child: Row(
                  children: [
                    Image.asset(Canopy.logo, width: snug(context) ? 24 : 30, height: snug(context) ? 24 : 30),
                    SizedBox(width: snug(context) ? 8 : 10),
                    // One line always. When the LIVE pill and buttons leave too little room (smallest phones, bigger
                    // text) the name is left out: the tab bar below already shows which tab is open.
                    Expanded(
                      child: LayoutBuilder(
                        builder: (context, room) => room.maxWidth < 64
                            ? const SizedBox.shrink()
                            : FittedBox(
                                fit: BoxFit.scaleDown,
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  tabs[tab].$1,
                                  maxLines: 1,
                                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18, color: Canopy.bright),
                                ),
                              ),
                      ),
                    ),
                    _pill(m),
                    const TipButton(),
                    PopupMenuButton<String>(
                      icon: Icon(Icons.more_vert_rounded, color: Canopy.muted),
                      color: Canopy.panel,
                      onSelected: (picked) => picked == 'forget' ? widget.onForget() : look.value = picked,
                      itemBuilder: (_) => [
                        for (final (id, label) in const [
                          ('system', 'Look: Same As Phone'),
                          ('dark', 'Look: Dark'),
                          ('light', 'Look: Light'),
                        ])
                          CheckedPopupMenuItem(value: id, checked: look.value == id, child: Text(label)),
                        const PopupMenuDivider(),
                        const PopupMenuItem(value: 'forget', child: Text('Forget This PC')),
                      ],
                    ),
                  ],
                ),
              ),
              if (m.link != Link.connected) _LinkBar(m.link),
              Expanded(
                child: switch (tab) {
                  0 => LiveTab(model: m),
                  1 => ChatTab(model: m),
                  2 => CameraTab(key: const ValueKey('camera'), model: m),
                  _ => CameraTab(key: const ValueKey('screen'), model: m, screen: true),
                },
              ),
            ],
          ),
        ),
        bottomNavigationBar: Container(
          decoration: BoxDecoration(
            color: Canopy.chrome,
            border: Border(top: BorderSide(color: Canopy.edge)),
          ),
          child: SafeArea(
            top: false,
            child: Padding(
              padding: EdgeInsets.fromLTRB(8, 8, 8, 8),
              child: Row(
                children: [
                  for (var i = 0; i < tabs.length; i++)
                    Expanded(
                      child: GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTap: () => setState(() => tab = i),
                        child: Container(
                          padding: EdgeInsets.symmetric(vertical: 6),
                          decoration: BoxDecoration(
                            color: i == tab ? Canopy.pick : Colors.transparent,
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(tabs[i].$2, size: 24, color: i == tab ? Canopy.bright : Canopy.muted),
                              SizedBox(height: 2),
                              Text(
                                tabs[i].$1,
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                  color: i == tab ? Canopy.bright : Canopy.muted,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _LinkBar extends StatelessWidget {
  const _LinkBar(this.link);
  final Link link;

  @override
  Widget build(BuildContext context) {
    final text = switch (link) {
      Link.connecting => 'Connecting to SprigCast…',
      Link.reconnecting => "Can't reach SprigCast. Trying again… (same Wi-Fi? SprigCast open?)",
      _ => 'Not paired',
    };
    return Container(
      width: double.infinity,
      color: Canopy.selectSoft,
      padding: EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Text(
        text,
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 13.5),
      ),
    );
  }
}
