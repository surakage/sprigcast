// My Buttons: the SprigCast things this phone can press, picked on the phone. Two kinds:
//  - a mute for one sound in the mixer (sound.toggle; shows muted or on, kept live by sound.changed);
//  - any hotkey action SprigCast offers, plugins' too (hotkey.list / hotkey.run).
// Kept on the phone, so nothing changes on the PC.
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import 'theme.dart';

/// One picked button: kind "sound" (id = sound id) or "hotkey" (id = hotkey action id).
class MyButton {
  const MyButton(this.kind, this.id, this.label);
  final String kind, id, label;

  Map<String, String> toJson() => {'kind': kind, 'id': id, 'label': label};
  static MyButton? fromJson(Object? j) => j is Map && j['kind'] is String && j['id'] is String
      ? MyButton('${j['kind']}', '${j['id']}', '${j['label'] ?? j['id']}')
      : null;

  bool same(MyButton o) => o.kind == kind && o.id == id;
}

/// Keeps the picked buttons in the phone's storage.
class ButtonsKeeper {
  const ButtonsKeeper();
  static const _s = FlutterSecureStorage();
  static const most = 12;

  Future<List<MyButton>> load() async {
    try {
      final raw = await _s.read(key: 'buttons');
      if (raw == null) return [];
      return (jsonDecode(raw) as List).map(MyButton.fromJson).whereType<MyButton>().toList();
    } catch (_) {
      return [];
    }
  }

  Future<void> save(List<MyButton> buttons) =>
      _s.write(key: 'buttons', value: jsonEncode([for (final b in buttons) b.toJson()]));
}

class MyButtons extends StatefulWidget {
  const MyButtons({super.key, required this.model, this.keeper = const ButtonsKeeper()});
  final CompanionModel model;
  final ButtonsKeeper keeper;

  @override
  State<MyButtons> createState() => _MyButtonsState();
}

class _MyButtonsState extends State<MyButtons> {
  List<MyButton> buttons = [];
  bool loaded = false;

  CompanionModel get m => widget.model;

  @override
  void initState() {
    super.initState();
    widget.keeper.load().then((b) {
      if (mounted) {
        setState(() {
          buttons = b;
          loaded = true;
        });
      }
    });
  }

  void _say(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text), backgroundColor: Canopy.panel));

  Future<void> _press(MyButton b) async {
    try {
      if (b.kind == 'sound') {
        await m.client.ask('sound.toggle', {'sound': b.id});
      } else {
        final r = await m.client.ask('hotkey.run', {'hotkey': b.id});
        if (r['note'] is String && '${r['note']}'.isNotEmpty) _say('${r['note']}');
      }
    } on ApiError catch (e) {
      _say(e.message);
    }
  }

  Future<void> _pick() async {
    final hotkeys = await m.client
        .ask('hotkey.list')
        .then(
          (r) => ((r['hotkeys'] as List?) ?? const [])
              .whereType<Map>()
              .map((h) => MyButton('hotkey', '${h['id']}', '${h['about'] ?? h['id']}'))
              .toList(),
        )
        .catchError((Object _) => <MyButton>[]);
    await m.loadSounds().catchError((_) {});
    if (!mounted) return;
    final sounds = [for (final s in m.sounds) MyButton('sound', s.id, s.name)];
    final picked = await showModalBottomSheet<List<MyButton>>(
      context: context,
      backgroundColor: Canopy.panel,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (context) => _Picker(sounds: sounds, hotkeys: hotkeys, picked: buttons),
    );
    if (picked == null) return;
    setState(() => buttons = picked);
    await widget.keeper.save(picked);
  }

  @override
  Widget build(BuildContext context) {
    final connected = m.link == Link.connected;
    return Section(
      title: 'My Buttons',
      note: buttons.isEmpty ? 'pick what this phone can press' : null,
      child: LayoutBuilder(
        builder: (context, box) {
          // Three across on a phone, more on wide panes (about 110 points each), two on a tiny cover screen.
          final across = (box.maxWidth / 110).floor().clamp(2, 6);
          final w = (box.maxWidth - (across - 1) * 9) / across;
          return Wrap(
            spacing: 9,
            runSpacing: 9,
            children: [
              for (final b in buttons)
                SizedBox(width: w, height: 74, child: b.kind == 'sound' ? _mute(b, connected) : _action(b, connected)),
              SizedBox(
                width: w,
                height: 74,
                child: _EditTile(onTap: connected && loaded ? _pick : null, empty: buttons.isEmpty),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _action(MyButton b, bool connected) => _Tile(
    label: b.label,
    icon: Icons.bolt_rounded,
    iconColor: Canopy.muted,
    onTap: connected ? () => _press(b) : null,
  );

  Widget _mute(MyButton b, bool connected) {
    final s = m.sound(b.id);
    final muted = s?.muted ?? false;
    return _Tile(
      label: s?.name ?? b.label,
      pearl: true,
      icon: muted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
      iconColor: muted ? const Color(0xFFD23A33) : const Color(0xFF1E9B58),
      sub: s == null ? 'Not Found' : (muted ? 'Muted' : 'On'),
      onTap: connected && s != null ? () => _press(b) : null,
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.label, required this.onTap, this.pearl = false, this.icon, this.iconColor, this.sub});
  final String label;
  final VoidCallback? onTap;
  final bool pearl;
  final IconData? icon;
  final Color? iconColor;
  final String? sub;

  @override
  Widget build(BuildContext context) {
    final fill = pearl ? Canopy.pearl : Canopy.button;
    final ink = pearl ? Canopy.pearlText : Canopy.bright;
    return Opacity(
      opacity: onTap == null ? 0.55 : 1,
      child: Material(
        color: fill,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (icon != null) Icon(icon, size: 22, color: iconColor),
                Text(
                  label,
                  maxLines: sub == null ? 2 : 1,
                  overflow: TextOverflow.ellipsis,
                  textAlign: TextAlign.center,
                  style: TextStyle(color: ink, fontWeight: FontWeight.w800, fontSize: 13, height: 1.2),
                ),
                if (sub != null)
                  Text(
                    sub!,
                    style: TextStyle(color: ink.withValues(alpha: 0.75), fontWeight: FontWeight.w700, fontSize: 11),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _EditTile extends StatelessWidget {
  const _EditTile({required this.onTap, required this.empty});
  final VoidCallback? onTap;
  final bool empty;

  @override
  Widget build(BuildContext context) {
    return Opacity(
      opacity: onTap == null ? 0.55 : 1,
      child: Material(
        color: Colors.transparent,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: BorderSide(color: Canopy.sectionEdge, width: 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Tooltip(
            message: empty ? 'Pick Buttons' : 'Edit Buttons',
            child: Center(
              child: Icon(
                empty ? Icons.add_rounded : Icons.edit_rounded,
                color: empty ? Canopy.add : Canopy.edit,
                size: 28,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Pick buttons: two tabs (Mutes, Actions), each a wrap of chips; tap to add or take away. Done saves.
class _Picker extends StatefulWidget {
  const _Picker({required this.sounds, required this.hotkeys, required this.picked});
  final List<MyButton> sounds, hotkeys, picked;

  @override
  State<_Picker> createState() => _PickerState();
}

class _PickerState extends State<_Picker> {
  late final List<MyButton> picked = [...widget.picked];
  int tab = 0;

  bool _has(MyButton b) => picked.any(b.same);

  void _flip(MyButton b) => setState(() {
    if (_has(b)) {
      picked.removeWhere(b.same);
    } else if (picked.length < ButtonsKeeper.most) {
      picked.add(b);
    }
  });

  @override
  Widget build(BuildContext context) {
    final list = tab == 0 ? widget.sounds : widget.hotkeys;
    final sorted = [...list]..sort((a, b) => a.label.toLowerCase().compareTo(b.label.toLowerCase()));
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.7),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'My Buttons',
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 18),
              ),
              const SizedBox(height: 4),
              Text(
                '${picked.length} of ${ButtonsKeeper.most} picked. Tap to add or take away.',
                style: TextStyle(color: Canopy.muted, fontSize: 13),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Chip2(label: 'Mutes', on: tab == 0, onTap: () => setState(() => tab = 0)),
                  const SizedBox(width: 8),
                  Chip2(label: 'Actions', on: tab == 1, onTap: () => setState(() => tab = 1)),
                ],
              ),
              const SizedBox(height: 12),
              Flexible(
                child: SingleChildScrollView(
                  child: sorted.isEmpty
                      ? Text(
                          tab == 0 ? 'No sounds in the mixer yet.' : 'SprigCast offers no actions here.',
                          style: TextStyle(color: Canopy.muted),
                        )
                      : Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            for (final b in sorted)
                              Chip2(label: _has(b) ? '✓ ${b.label}' : b.label, on: _has(b), onTap: () => _flip(b)),
                          ],
                        ),
                ),
              ),
              const SizedBox(height: 14),
              CanopyButton.job(Canopy.save, label: 'Done', onTap: () => Navigator.pop(context, picked)),
            ],
          ),
        ),
      ),
    );
  }
}
