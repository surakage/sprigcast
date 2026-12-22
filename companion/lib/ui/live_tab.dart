// Home (user 2026-12-12 overhaul): My PC / This Phone at the top. My PC: one row of round icon buttons (Live,
// Record, Clip, Mark, Details: one colour per job), health in one line, Blooms with an icon shape pick, My Buttons.
// This Phone: the one-page Go Live setup.
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import '../golive/live_screens.dart';
import '../golive/phone_details.dart';
import '../log.dart';
import '../golive/phone_live.dart';
import '../golive/setup.dart';
import 'action_disc.dart';
import 'my_buttons.dart';
import 'details_sheet.dart';
import 'form.dart';
import 'theme.dart';
import '../i18n.dart';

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
        final on = [if (where.contains('twitch')) 'Twitch', if (where.contains('recording')) t('the recording')];
        _say(on.isEmpty ? t('Marked.') : t('Marked on {0}.', [on.join(t(' and '))]));
      } else {
        await m.client.ask('record.chapter');
        _say(t('Marker added to the recording.'));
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
        final go = await _confirm(t('Before You Start'), warnings.isEmpty ? e.message : warnings.join('\n\n'), anyway);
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
              t('Cancel'),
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
      if (await _confirm(t('End The Stream?'), t('Every place goes offline.'), t('End Stream'))) {
        await _run('stream.stop');
      }
    } else {
      await _run('stream.start', anyway: t('Go Live Anyway'));
    }
  }

  Future<void> _recordButton() async {
    HapticFeedback.lightImpact();
    if (m.recording) {
      if (await _confirm(t('Stop Recording?'), t('The file is saved and closed.'), t('Stop'))) {
        await _run('record.stop');
      }
    } else {
      await _run('record.start', anyway: t('Record Anyway'));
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
              IconPick<String>(
                key: const Key('modePick'),
                items: [
                  ('pc', Icons.desktop_windows_rounded, t('My PC')),
                  ('phone', bigScreen() ? Icons.tablet_rounded : Icons.smartphone_rounded, thisDevice()),
                ],
                value: goSetup.mode,
                onPick: (v) {
                  HapticFeedback.selectionClick();
                  goSetup.setMode(v);
                },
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

  void _clip() => m.client.ask('clip.save').then((r) {
    _say(r['clip'] == true ? t('Saving a clip.') : '${r['note'] ?? "Couldn't save a clip."}');
  }, onError: (Object e) => _say('$e'));

  /// Title, category and tags for Twitch, YouTube and Kick (user 2026-12-11: any time, not only in Go Live On Phone):
  /// through the PC's own sign-ins when it can (Linden: details.*), else the phone's own Places sign-ins.
  void _details(bool connected) {
    final viaPc = connected && m.features.contains('details.edit');
    PhoneLog.add('details: opened (${viaPc ? 'through the PC' : "with the phone's sign-ins"})');
    showDetailsSheet(context, viaPc ? m.client.ask : PhoneDetails(goSetup).ask);
  }

  List<Widget> _pcLive(bool connected, double gap) {
    final ready = connected && !busy;
    // Mark: a Twitch stream marker and a recording chapter in one tap (Root PR 1636, stream.marker); older PCs only
    // mark the recording.
    final canMark = connected && (m.recording || (m.live && m.features.contains('stream.marker')));
    return [
      Section(
        child: DiscRow(
          children: [
            // the main app's header bubbles, phone sized: fixed words; only the colour says it's on (pink ring and
            // waves while live, red dot and ring while recording, amber bars while paused)
            ActionDisc.pearl(
              key: const Key('discLive'),
              icon: Icons.sensors_rounded,
              label: 'Live',
              iconColor: m.live ? Canopy.live : Canopy.pearlText,
              on: m.live,
              onTap: ready ? _streamButton : null,
            ),
            ActionDisc.pearl(
              key: const Key('discRecord'),
              icon: m.recordPaused ? Icons.pause_rounded : Icons.fiber_manual_record_rounded,
              label: m.recordPaused ? t('Paused') : t('Record|disc'),
              iconColor: m.recordPaused ? Canopy.warn : const Color(0xFFE5343E),
              on: m.recording,
              onTap: ready ? _recordButton : null,
            ),
            ActionDisc(
              key: const Key('discClip'),
              icon: Icons.content_cut_rounded,
              label: t('Clip'),
              color: Canopy.clip.fill,
              onTap: connected ? _clip : null,
            ),
            ActionDisc.pearl(
              key: const Key('discMark'),
              icon: Icons.flag_rounded,
              label: t('Mark'),
              onTap: canMark ? _mark : null,
            ),
            ActionDisc(
              key: const Key('openDetails'),
              icon: Icons.info_outline_rounded,
              label: t('Details'),
              color: Canopy.details,
              onTap: () => _details(connected),
            ),
          ],
        ),
      ),
      SizedBox(height: gap),
      // not connected: the phone doesn't know whether the PC is live, so no "Not Live" (the bar on top says why)
      if (connected) ...[_health(), SizedBox(height: gap)],
      _blooms(connected),
      SizedBox(height: gap),
      MyButtons(model: m),
    ];
  }

  /// Health in one line: each place's logo with its state dot, then dropped frames (or Not Live).
  Widget _health() {
    final places = m.health.places;
    final dropped = m.health.droppedPercent;
    final words = TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.text);
    return Section(
      child: Row(
        key: const Key('healthLine'),
        children: [
          Expanded(
            child: !m.live || places.isEmpty
                ? Row(
                    children: [
                      Icon(Icons.sensors_off_rounded, size: 20, color: Canopy.muted),
                      SizedBox(width: 8),
                      Text(t('Not Live'), style: words),
                    ],
                  )
                : Wrap(
                    spacing: 12,
                    runSpacing: 6,
                    children: [for (final p in places) _PlaceState(place: p, word: _stateWord('${p['state']}'))],
                  ),
          ),
          if (m.live) ...[
            SizedBox(width: 8),
            Icon(Icons.speed_rounded, size: 20, color: dropped >= 1 ? Canopy.warn : Canopy.muted),
            SizedBox(width: 4),
            Text(
              t('{0}% dropped', [dropped.toStringAsFixed(1)]),
              style: words.copyWith(color: dropped >= 1 ? Canopy.warn : Canopy.bright),
            ),
          ],
        ],
      ),
    );
  }

  static String _stateWord(String state) => switch (state) {
    'reconnecting' => t('Reconnecting'),
    'connecting' => t('Connecting'),
    'stopped' => t('Stopped'),
    'live' => 'Live',
    _ => state,
  };

  Widget _blooms(bool connected) {
    final hasBoth = m.blooms.any((b) => b.shapes.length > 1);
    final shown = m.blooms.where((b) => shape == 'both' || b.shapes.contains(shape)).toList();
    return Section(
      title: t('Blooms'),
      actions: [
        if (hasBoth)
          SizedBox(
            width: 144,
            child: IconPick<String>(
              key: const Key('shapePick'),
              words: false,
              items: [
                ('both', Icons.dashboard_rounded, t('Both')),
                ('horizontal', Icons.crop_landscape_rounded, t('Horizontal')),
                ('vertical', Icons.crop_portrait_rounded, t('Vertical')),
              ],
              value: shape,
              onPick: (s) => setState(() => shape = s),
            ),
          ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (shown.isEmpty)
            Text(
              connected
                  ? t('Add a bloom in SprigCast and it shows here.')
                  : t('Your blooms show here when SprigCast is connected.'),
              style: TextStyle(color: Canopy.text, fontSize: 15, fontWeight: FontWeight.w600, height: 1.35),
            )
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

class _BloomTile extends StatelessWidget {
  const _BloomTile({required this.bloom, required this.onAir, required this.live, required this.onTap, this.partly});
  final Bloom bloom;
  final bool onAir, live;
  final VoidCallback? onTap;

  /// On air on this one canvas only (Both view): no full pick, an "On Vertical"/"On Horizontal" badge instead.
  final String? partly;

  String get _badge => partly != null
      ? (partly == 'vertical' ? t('On Vertical') : t('On Horizontal'))
      : bloom.shapes.length > 1
      ? t('Both|badge')
      : bloom.shapes.contains('vertical')
      ? t('Vertical')
      : t('Horizontal');

  @override
  Widget build(BuildContext context) {
    // Petal companion-ui-2: the name on top (two lines, never cut), then the picture spot and the badges. The bloom
    // showing uses the "where you are" pick.
    final ink = onAir ? Canopy.pickText : Canopy.bright;
    final vertical = _badge == t('Vertical');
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
              final badge = narrow && _badge == t('Horizontal')
                  ? t('Horiz.')
                  : narrow && _badge == t('On Horizontal')
                  ? t('On Horiz.')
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
                              Flexible(
                                child: _Badge(text: t('On Air|badge'), fill: Canopy.live, ink: Colors.white),
                              ),
                              SizedBox(width: 4),
                            ],
                            // a small tile on air: On Air whole, and the picture spot still shows the shape
                            if (!(narrow && onAir && live))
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
