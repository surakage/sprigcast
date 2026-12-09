// Live: Go Live / End Stream and Record, how each place is doing, which bloom is on air, and quick buttons.
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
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

  Future<void> _streamButton() async {
    if (m.live) {
      if (await _confirm('End The Stream?', 'Every place goes offline.', 'End Stream')) await _run('stream.stop');
    } else {
      await _run('stream.start', anyway: 'Go Live Anyway');
    }
  }

  Future<void> _recordButton() async {
    if (m.recording) {
      if (await _confirm('Stop Recording?', 'The file is saved and closed.', 'Stop')) await _run('record.stop');
    } else {
      await _run('record.start', anyway: 'Record Anyway');
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: m,
      builder: (context, _) {
        final connected = m.link == Link.connected;
        final places = m.health.places;
        final gap = snug(context) ? 8.0 : 10.0;
        return ListView(
          padding: snug(context) ? EdgeInsets.fromLTRB(10, 10, 10, 16) : EdgeInsets.fromLTRB(14, 12, 14, 20),
          children: [
            Row(
              children: [
                Expanded(
                  child: CanopyButton(
                    big: true,
                    label: m.live ? 'End Stream' : 'Go Live',
                    sub: m.live ? '${places.where((p) => p['state'] == 'live').length} Places Live' : 'Off',
                    fill: m.live ? Canopy.live : Canopy.pearl,
                    ink: m.live ? Colors.white : Canopy.pearlText,
                    edge: m.live ? Canopy.liveEdge : Canopy.buttonEdge,
                    onTap: connected && !busy ? _streamButton : null,
                  ),
                ),
                SizedBox(width: 10),
                Expanded(
                  child: CanopyButton(
                    big: true,
                    label: m.recording ? 'Stop Rec' : 'Record',
                    sub: m.recording ? (m.recordPaused ? 'Paused' : 'Recording') : 'Off',
                    fill: m.recording ? Canopy.live : Canopy.pearl,
                    ink: m.recording ? Colors.white : Canopy.pearlText,
                    edge: m.recording ? Canopy.liveEdge : Canopy.buttonEdge,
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
            Section(
              title: 'Quick',
              child: Row(
                children: [
                  Expanded(
                    child: CanopyButton(
                      label: 'Clip',
                      fill: Canopy.clip,
                      ink: Colors.white,
                      edge: Canopy.clipEdge,
                      onTap: connected
                          ? () => m.client.ask('clip.save').then((r) {
                              _say(r['clip'] == true ? 'Saving a clip.' : '${r['note'] ?? "Couldn't save a clip."}');
                            }, onError: (Object e) => _say('$e'))
                          : null,
                    ),
                  ),
                  SizedBox(width: 9),
                  Expanded(
                    child: CanopyButton(
                      label: 'Marker',
                      onTap: connected && m.recording
                          ? () => m.client
                                .ask('record.chapter')
                                .then((_) => _say('Marker added to the recording.'), onError: (Object e) => _say('$e'))
                          : null,
                    ),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }

  Widget _health() {
    final places = m.health.places;
    Widget row(String left, String right, {Color? color}) => Padding(
      padding: EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          Expanded(
            child: Text(left, style: TextStyle(color: Canopy.muted, fontSize: 14)),
          ),
          Text(
            right,
            style: TextStyle(color: color ?? Canopy.bright, fontWeight: FontWeight.w800, fontSize: 14),
          ),
        ],
      ),
    );
    if (!m.live) {
      return Section(
        title: 'Health',
        child: row('Stream', 'Not live', color: Canopy.muted),
      );
    }
    final names = places.map((p) => '${p['name'] ?? p['service'] ?? p['place']}').toList();
    final notLive = places.where((p) => p['state'] != 'live').toList();
    final dropped = m.health.droppedPercent;
    return Section(
      title: 'Health',
      child: Column(
        children: [
          if (notLive.isEmpty)
            row(names.join(' · '), 'All Live', color: Canopy.accent)
          else
            for (final p in notLive)
              row('${p['name'] ?? p['service']}', _stateWord('${p['state']}'), color: Canopy.warn),
          row('Dropped Frames', '${dropped.toStringAsFixed(1)}%', color: dropped >= 1 ? Canopy.warn : Canopy.bright),
        ],
      ),
    );
  }

  static String _stateWord(String state) => switch (state) {
    'reconnecting' => 'Reconnecting',
    'connecting' => 'Connecting',
    'stopped' => 'Stopped',
    _ => state,
  };

  Widget _blooms(bool connected) {
    final hasBoth = m.blooms.any((b) => b.shapes.length > 1);
    final shown = m.blooms.where((b) => shape == 'both' || b.shapes.contains(shape)).toList();
    return Section(
      title: 'Blooms',
      note: 'Tap To Put On Air',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (hasBoth) ...[
            _ShapePicker(value: shape, onChanged: (s) => setState(() => shape = s)),
            SizedBox(height: 10),
          ],
          if (shown.isEmpty)
            Text('No blooms yet.', style: TextStyle(color: Canopy.muted))
          else
            GridView.count(
              crossAxisCount: 2,
              shrinkWrap: true,
              physics: NeverScrollableScrollPhysics(),
              mainAxisSpacing: 9,
              crossAxisSpacing: 9,
              childAspectRatio: 2.9,
              children: [
                for (final b in shown)
                  _BloomTile(
                    bloom: b,
                    onAir: shape == 'both' ? b.onAir.isNotEmpty : b.onAir.contains(shape),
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
                        fontSize: 13.5,
                        color: value == id ? Canopy.bright : Canopy.muted,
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
  const _BloomTile({required this.bloom, required this.onAir, required this.live, required this.onTap});
  final Bloom bloom;
  final bool onAir, live;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Stack(
      clipBehavior: Clip.none,
      children: [
        Positioned.fill(
          child: Material(
            color: onAir ? Canopy.pick : Canopy.button,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
              side: BorderSide(color: onAir ? Canopy.pickEdge : Canopy.buttonEdge, width: onAir ? 2 : 1.5),
            ),
            child: InkWell(
              borderRadius: BorderRadius.circular(14),
              onTap: onTap,
              child: Center(
                child: Padding(
                  padding: EdgeInsets.symmetric(horizontal: 8),
                  child: Text(
                    bloom.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.bright),
                  ),
                ),
              ),
            ),
          ),
        ),
        if (onAir)
          Positioned(
            top: -8,
            right: 8,
            child: Container(
              padding: EdgeInsets.symmetric(horizontal: 7, vertical: 2),
              decoration: BoxDecoration(
                color: live ? Canopy.live : Canopy.pickEdge,
                borderRadius: BorderRadius.circular(8),
              ),
              child: Text(
                live ? 'ON AIR' : 'SHOWING',
                style: TextStyle(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w800,
                  color: live ? Colors.white : Canopy.pearlText,
                ),
              ),
            ),
          ),
      ],
    );
  }
}
