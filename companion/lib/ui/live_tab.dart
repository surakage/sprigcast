// Live: Go Live / End Stream and Record, how each place is doing, which bloom is on air, and quick buttons.
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import '../golive/live_screens.dart';
import '../golive/phone_details.dart';
import '../log.dart';
import '../golive/phone_live.dart';
import '../golive/setup.dart';
import 'my_buttons.dart';
import 'details_sheet.dart';
import 'theme.dart';

class LiveTab extends StatefulWidget {
  const LiveTab({super.key, required this.model});
  final CompanionModel model;

  @override
  State<LiveTab> createState() => _LiveTabState();
}

class _LiveTabState extends State<LiveTab> {
  String shape = 'both';
  bool busy = false;

  CompanionModel get m => widget.model;

  Future<void> _mark() async {
    HapticFeedback.lightImpact();
    try {
      if (m.features.contains('stream.marker')) {
        final r = await m.client.ask('stream.marker');
        final where = ((r['where'] as List?) ?? const []).map((w) => '$w').toList();
        final on = [if (where.contains('twitch')) 'Twitch', if (where.contains('recording')) 'the recording'];
        _say(on.isEmpty ? 'Marked.' : 'Marked on ${on.join(' and ')}.');
      } else {
        await m.client.ask('record.chapter');
        _say('Marker added to the recording.');
      }
    } catch (e) {
      _say('$e');
    }
  }

  void _say(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text), backgroundColor: Canopy.panel));

  /// Run an action; when the Stream doctor would warn first, show why and offer to go ahead anyway.
  Future<void> _run(String action, {Map<String, dynamic> data = const {}, String? anyway}) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      await m.client.ask(action, data);
    } on ApiError catch (e) {
      if (e.code == 'doctor_warnings' && anyway != null && mounted) {
        final warnings = ((e.extra['warnings'] as List?) ?? []).map((w) => w is Map ? '${w['message'] ?? w}' : '$w');
        final go = await _confirm('Before You Start', warnings.isEmpty ? e.message : warnings.join('\n\n'), anyway);
        if (go) {
          await m.client.ask(action, {...data, 'force': true}).catchError((Object e) {
            _say('$e');
            return <String, dynamic>{};
          });
        }
      } else {
        _say(e.message);
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<bool> _confirm(String title, String text, String yes) async {
    final answer = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(
          title,
          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
        ),
        content: Text(text, style: TextStyle(color: Canopy.text, height: 1.35)),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(
              'Cancel',
              style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800),
            ),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(
              yes,
              style: TextStyle(color: Canopy.live, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
    return answer ?? false;
  }

  // a light tap feel on the big buttons, so a press is felt without looking (iPhone Taptic Engine / Android vibrator)
  Future<void> _streamButton() async {
    HapticFeedback.lightImpact();
    if (m.live) {
      if (await _confirm('End The Stream?', 'Every place goes offline.', 'End Stream')) await _run('stream.stop');
    } else {
      await _run('stream.start', anyway: 'Go Live Anyway');
    }
  }

  Future<void> _recordButton() async {
    HapticFeedback.lightImpact();
    if (m.recording) {
      if (await _confirm('Stop Recording?', 'The file is saved and closed.', 'Stop')) await _run('record.stop');
    } else {
      await _run('record.start', anyway: 'Record Anyway');
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([m, goSetup]),
      builder: (context, _) {
        final connected = m.link == Link.connected;
        final gap = snug(context) ? 8.0 : 12.0;
        // Go Live On Phone (Petal companion-ui-4): the phone streams on its own, with the streamer's keys
        final phone = GoSetup.supported && goSetup.mode == 'phone';
        return ListView(
          padding: snug(context) ? EdgeInsets.fromLTRB(10, 10, 10, 16) : EdgeInsets.fromLTRB(16, 14, 16, 20),
          children: [
            if (GoSetup.supported) ...[
              GoPick(
                options: const [('pc', 'With My PC'), ('phone', 'Phone Only')],
                value: goSetup.mode,
                onChanged: goSetup.setMode,
              ),
              SizedBox(height: gap),
            ],
            if (phone)
              GoLiveSetup(
                setup: goSetup,
                onNext: () => openReadyCheck(context, model: m),
                askPc: connected && m.features.contains('phone.streamKeys')
                    ? () => m.client.ask('phone.streamKeys')
                    : null,
              )
            else
              ..._pcLive(connected, gap),
          ],
        );
      },
    );
  }

  List<Widget> _pcLive(bool connected, double gap) => [
    Row(
      children: [
        // V1's header buttons, phone sized: always "Go Live" and "Record" (fixed labels); only the colour says
        // it's on. Waves turn pink with a pink edge while live; the dot turns red while recording.
        Expanded(
          child: _OnAirButton(
            label: 'Go Live',
            icon: Icons.sensors_rounded,
            on: m.live,
            onColor: Canopy.live,
            onTap: connected && !busy ? _streamButton : null,
          ),
        ),
        SizedBox(width: 12),
        Expanded(
          child: _OnAirButton(
            label: m.recordPaused ? 'Paused' : 'Record',
            icon: m.recordPaused ? Icons.pause_rounded : Icons.fiber_manual_record_rounded,
            on: m.recording,
            onColor: m.recordPaused ? Canopy.warn : const Color(0xFFE5343E),
            onTap: connected && !busy ? _recordButton : null,
          ),
        ),
      ],
    ),
    SizedBox(height: gap),
    _health(),
    SizedBox(height: gap),
    _blooms(connected),
    SizedBox(height: gap),
    MyButtons(model: m),
    SizedBox(height: gap),
    Section(
      title: 'Quick',
      child: Row(
        children: [
          Expanded(
            child: CanopyButton.job(
              Canopy.clip,
              icon: Icons.content_cut_rounded,
              label: 'Clip',
              onTap: connected
                  ? () => m.client.ask('clip.save').then((r) {
                      _say(r['clip'] == true ? 'Saving a clip.' : '${r['note'] ?? "Couldn't save a clip."}');
                    }, onError: (Object e) => _say('$e'))
                  : null,
            ),
          ),
          SizedBox(width: 9),
          Expanded(
            // Mark: a Twitch stream marker and a recording chapter in one tap (Root PR 1636,
            // stream.marker); older PCs only mark the recording. Neutral like other actions.
            child: CanopyButton(
              icon: Icons.flag_rounded,
              label: 'Mark',
              onTap: connected && (m.recording || (m.live && m.features.contains('stream.marker'))) ? _mark : null,
            ),
          ),
        ],
      ),
    ),
    // Title, category and tags for Twitch, YouTube and Kick (user 2026-12-11: any time, not only in Go Live On
    // Phone): through the PC's own sign-ins when it can (Linden: details.*), else the phone's own Places sign-ins.
    SizedBox(height: gap),
    CanopyButton(
      key: const Key('openDetails'),
      icon: Icons.edit_rounded,
      label: 'Stream Details',
      onTap: () {
        final viaPc = connected && m.features.contains('details.edit');
        PhoneLog.add('details: opened (${viaPc ? 'through the PC' : "with the phone's sign-ins"})');
        showDetailsSheet(context, viaPc ? m.client.ask : PhoneDetails(goSetup).ask);
      },
    ),
  ];

  Widget _health() {
    final places = m.health.places;
    Widget row(String left, String right, {Color? color}) => Padding(
      padding: EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(
            child: Text(
              left,
              style: TextStyle(color: Canopy.text, fontSize: 16, fontWeight: FontWeight.w700),
            ),
          ),
          Text(
            right,
            style: TextStyle(color: color ?? Canopy.bright, fontWeight: FontWeight.w800, fontSize: 16),
          ),
        ],
      ),
    );
    if (!m.live) {
      return Section(
        title: 'Health',
        child: row('Stream', 'Not Live', color: Canopy.text),
      );
    }
    final dropped = m.health.droppedPercent;
    return Section(
      title: 'Health',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Each place: its official logo with a state dot (green live, amber otherwise), like V1's chat bar.
          Wrap(
            spacing: 14,
            runSpacing: 8,
            children: [for (final p in places) _PlaceState(place: p, word: _stateWord('${p['state']}'))],
          ),
          SizedBox(height: 8),
          row('Dropped Frames', '${dropped.toStringAsFixed(1)}%', color: dropped >= 1 ? Canopy.warn : Canopy.bright),
        ],
      ),
    );
  }

  static String _stateWord(String state) => switch (state) {
    'reconnecting' => 'Reconnecting',
    'connecting' => 'Connecting',
    'stopped' => 'Stopped',
    'live' => 'Live',
    _ => state,
  };

  Widget _blooms(bool connected) {
    final hasBoth = m.blooms.any((b) => b.shapes.length > 1);
    final shown = m.blooms.where((b) => shape == 'both' || b.shapes.contains(shape)).toList();
    return Section(
      title: 'Blooms',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (hasBoth) ...[
            _ShapePicker(value: shape, onChanged: (s) => setState(() => shape = s)),
            SizedBox(height: 12),
          ],
          if (shown.isEmpty)
            Text('No blooms yet.', style: TextStyle(color: Canopy.muted))
          else
            GridView(
              shrinkWrap: true,
              physics: NeverScrollableScrollPhysics(),
              // tall enough for a two-line name and the badge row, at the phone's own text size
              gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: 2,
                mainAxisSpacing: 9,
                crossAxisSpacing: 9,
                mainAxisExtent: 26 + MediaQuery.textScalerOf(context).scale(15) * 1.2 * 2 + 26,
              ),
              children: [
                for (final b in shown)
                  _BloomTile(
                    bloom: b,
                    // Both view: a full pick only when it's on air on every canvas it has; a Both bloom that another
                    // pick replaced on one canvas only shows "On Vertical"/"On Horizontal" (user 2026-12-09: both
                    // tiles looked picked after a one-shape bloom replaced half of a Both one)
                    onAir: shape == 'both' ? b.shapes.every(b.onAir.contains) : b.onAir.contains(shape),
                    partly: shape == 'both' && b.onAir.isNotEmpty && !b.shapes.every(b.onAir.contains)
                        ? (b.onAir.contains('vertical') ? 'vertical' : 'horizontal')
                        : null,
                    live: m.live,
                    onTap: connected ? () => _run('bloom.show', data: {'bloom': b.id, 'shape': shape}) : null,
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

class _ShapePicker extends StatelessWidget {
  const _ShapePicker({required this.value, required this.onChanged});
  final String value;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    const options = [('both', 'Both'), ('horizontal', 'Horizontal'), ('vertical', 'Vertical')];
    return Container(
      padding: EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Canopy.chrome,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Row(
        children: [
          for (final (id, label) in options)
            Expanded(
              child: Semantics(
                button: true,
                selected: value == id,
                child: GestureDetector(
                  onTap: () => onChanged(id),
                  child: Container(
                    padding: EdgeInsets.symmetric(vertical: 7),
                    decoration: BoxDecoration(
                      color: value == id ? Canopy.pick : Colors.transparent,
                      borderRadius: BorderRadius.circular(9),
                      border: value == id ? Border.all(color: Canopy.pickEdge, width: 1.5) : null,
                    ),
                    // one line: shrinks a little on the smallest phones with bigger text instead of "Horizont / al"
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        label,
                        maxLines: 1,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 14.5,
                          color: value == id ? Canopy.pickText : Canopy.bright,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _BloomTile extends StatelessWidget {
  const _BloomTile({required this.bloom, required this.onAir, required this.live, required this.onTap, this.partly});
  final Bloom bloom;
  final bool onAir, live;
  final VoidCallback? onTap;

  /// On air on this one canvas only (Both view): no full pick, an "On Vertical"/"On Horizontal" badge instead.
  final String? partly;

  String get _badge => partly != null
      ? (partly == 'vertical' ? 'On Vertical' : 'On Horizontal')
      : bloom.shapes.length > 1
      ? 'Both'
      : bloom.shapes.contains('vertical')
      ? 'Vertical'
      : 'Horizontal';

  @override
  Widget build(BuildContext context) {
    // Petal companion-ui-2: the name on top (two lines, never cut), then the picture spot and the badges. The bloom
    // showing uses the "where you are" pick.
    final ink = onAir ? Canopy.pickText : Canopy.bright;
    final vertical = _badge == 'Vertical';
    return Material(
      color: onAir ? Canopy.pick : Canopy.button,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: onAir ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Padding(
          padding: EdgeInsets.fromLTRB(10, 8, 8, 7),
          child: LayoutBuilder(
            builder: (context, box) {
              final narrow = box.maxWidth < 140;
              final badge = narrow && _badge == 'Horizontal'
                  ? 'Horiz.'
                  : narrow && _badge == 'On Horizontal'
                  ? 'On Horiz.'
                  : _badge;
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Expanded(
                    child: Align(
                      alignment: Alignment.topLeft,
                      child: TwoLines(
                        bloom.name,
                        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: ink, height: 1.2),
                      ),
                    ),
                  ),
                  Row(
                    children: [
                      // the picture spot: the canvas shape in the theme's deep green, like V1's empty preview
                      Container(
                        width: vertical ? 12 : 22,
                        height: vertical ? 18 : 13,
                        decoration: BoxDecoration(
                          color: const Color(0xFF115C3D),
                          borderRadius: BorderRadius.circular(3),
                          border: Border.all(color: ink.withValues(alpha: 0.35)),
                        ),
                      ),
                      SizedBox(width: 6),
                      Expanded(
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.end,
                          children: [
                            if (onAir && live) ...[
                              _Badge(text: 'On Air', fill: Canopy.live, ink: Colors.white),
                              SizedBox(width: 4),
                            ],
                            Flexible(
                              child: _Badge(
                                text: badge,
                                fill: onAir || partly != null ? Canopy.pickEdge : Canopy.section,
                                ink: onAir || partly != null ? Canopy.pickText : Canopy.text,
                                edge: onAir || partly != null ? null : Canopy.buttonEdge,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ],
              );
            },
          ),
        ),
      ),
    );
  }
}

class _Badge extends StatelessWidget {
  const _Badge({required this.text, required this.fill, required this.ink, this.edge});
  final String text;
  final Color fill, ink;
  final Color? edge;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(horizontal: 6, vertical: 1.5),
      decoration: BoxDecoration(
        color: fill,
        borderRadius: BorderRadius.circular(7),
        border: edge == null ? null : Border.all(color: edge!),
      ),
      child: Text(
        text,
        maxLines: 1,
        softWrap: false,
        overflow: TextOverflow.fade,
        style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w800, color: ink),
      ),
    );
  }
}

/// Go Live / Record: a pearl button in both looks with a dark icon over its fixed label. While on, the icon and
/// edge take the on colour (pink for live, red for recording) and the label stays.
class _OnAirButton extends StatelessWidget {
  const _OnAirButton({
    required this.label,
    required this.icon,
    required this.on,
    required this.onColor,
    required this.onTap,
  });
  final String label;
  final IconData icon;
  final bool on;
  final Color onColor;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Opacity(
      opacity: onTap == null ? 0.55 : 1,
      child: Material(
        color: Canopy.pearl,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(18),
          side: BorderSide(color: on ? onColor : Canopy.buttonEdge, width: on ? 3 : 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(18),
          onTap: onTap,
          child: Padding(
            padding: EdgeInsets.symmetric(vertical: 14),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 30, color: on ? onColor : Canopy.pearlText),
                SizedBox(height: 4),
                Text(
                  label,
                  maxLines: 1,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.pearlText),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// One place in Health: its official logo, a state dot, and the state word when it isn't live.
class _PlaceState extends StatelessWidget {
  const _PlaceState({required this.place, required this.word});
  final Map<String, dynamic> place;
  final String word;

  @override
  Widget build(BuildContext context) {
    final service = '${place['service'] ?? place['name'] ?? ''}'.toLowerCase();
    final logo = switch (service) {
      'twitch' => 'assets/brand/twitch.png',
      'youtube' => 'assets/brand/youtube.png',
      'kick' => 'assets/brand/kick.png',
      _ => null,
    };
    final live = place['state'] == 'live';
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (logo != null)
          ClipRRect(borderRadius: BorderRadius.circular(5), child: Image.asset(logo, width: 24, height: 24))
        else
          Text(
            '${place['name'] ?? service}',
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
          ),
        SizedBox(width: 5),
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(color: live ? const Color(0xFF1FC469) : Canopy.warn, shape: BoxShape.circle),
        ),
        if (!live) ...[
          SizedBox(width: 4),
          Text(
            word,
            style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w800, fontSize: 14),
          ),
        ],
      ],
    );
  }
}
