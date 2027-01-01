// The phone's side of Move to Phone (handoff.dart; Petal's link board 8). On Air's Move to Phone opens the sheet:
// the title and category that come along, every place live now (with why one can't move), the short-break line and
// Hold To Move. The hold opens the moving page: the phone's own camera with the big 5, 4, 3 over it, one Stay Live On
// My PC button, and no way to swipe it away while the move runs. Once the PC's stream has ended the phone's live
// screen takes its place; if the phone can't start then, the page says the stream is off and offers Try Again.
import 'dart:async';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../i18n.dart';
import '../ui/anywhere_ui.dart' show EvenText;
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'go_sheet.dart';
import 'handoff.dart';
import 'phone_live.dart';
import 'places_page.dart' show pcPlaces, titlePlaces, titlesFor;
import 'titles.dart';

/// Shown on a PC that can hand its stream over, while it's live, where the phone can go live itself.
bool canHandOff(CompanionModel m) =>
    GoSetup.supported && m.live && m.link == Link.connected && m.features.contains('phone.handoff');

Future<void> showHandoff(BuildContext context, CompanionModel m, {GoSetup? setup, PhoneLive? live, Titles? titles}) =>
    showKitSheet<void>(context, (_) => HandoffSheet(model: m, setup: setup, live: live, titles: titles));

/// One place that is live on the PC now, or goes live from the phone: whether it moves, and why not.
typedef MovingPlace = ({String id, String name, String? why, bool phoneOnly});

List<MovingPlace> movingPlaces(CompanionModel m, GoSetup setup) {
  final picked = {for (final p in setup.picked) p.id: p};
  final out = <MovingPlace>[];
  final seen = <String>{};
  for (final p in m.health.places) {
    final id = '${p['service'] ?? p['name'] ?? ''}'.toLowerCase();
    if (!seen.add(id)) continue;
    out.add((
      id: id,
      name: '${p['name'] ?? p['service'] ?? ''}',
      why: picked.containsKey(id)
          ? null
          : id == 'tiktok'
          ? t('Can\'t move to a phone yet')
          : t('No stream key on this phone'),
      phoneOnly: false,
    ));
  }
  for (final p in setup.picked) {
    if (seen.add(p.id)) out.add((id: p.id, name: p.name, why: null, phoneOnly: true));
  }
  return out;
}

class HandoffSheet extends StatefulWidget {
  const HandoffSheet({super.key, required this.model, this.setup, this.live, this.titles});
  final CompanionModel model;
  final GoSetup? setup;
  final PhoneLive? live;

  /// Tests: the titles, already read.
  final Titles? titles;

  @override
  State<HandoffSheet> createState() => _HandoffSheetState();
}

class _HandoffSheetState extends State<HandoffSheet> {
  CompanionModel get m => widget.model;
  GoSetup get setup => widget.setup ?? goSetup;
  PhoneLive get live => widget.live ?? phoneLive;
  late final Titles titles = widget.titles ?? titlesFor(m);
  bool practice = false;
  String? problem;

  @override
  void initState() {
    super.initState();
    setup.addListener(_changed);
    titles.addListener(_changed);
    m.addListener(_changed);
    if (widget.titles == null) {
      pcPlaces.load(m).then((_) {
        if (mounted) titles.load(titlePlaces(m));
      }, onError: (_) {});
    }
  }

  @override
  void dispose() {
    setup.removeListener(_changed);
    titles.removeListener(_changed);
    m.removeListener(_changed);
    if (widget.titles == null) titles.dispose();
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  Future<void> _hold() async {
    // the camera or screen is allowed first: once the PC has ended there's no time to ask
    final missing = await live.allow(setup.source);
    if (!mounted) return;
    if (missing != null) return setState(() => problem = missing);
    final nav = Navigator.of(context);
    final h = Handoff(ask: m.client.ask, pcLive: () => m.live, pc: m, setup: setup);
    nav.pop();
    nav.push(
      MaterialPageRoute<void>(
        builder: (_) => HandoffPage(model: m, handoff: h, setup: setup, live: live, practice: practice),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final places = movingPlaces(m, setup);
    final moves = setup.picked.isNotEmpty;
    final where = {
      ...titlePlaces(m),
      for (final p in places)
        if (!p.phoneOnly) p.id,
    };
    final title = titles.anyTitle(where), category = titles.anyCategory(where);
    final twitch = setup.picked.any((p) => p.id == 'twitch');
    return KitSheet(
      key: const Key('handoffReady'),
      title: moves ? t('Move to This Phone?') : t('Send Your Keys First'),
      bottom: !moves
          ? null
          : Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    t('Viewers may see a short break.'),
                    style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: Canopy.muted),
                  ),
                ),
                HoldButton(
                  key: const Key('handoffHold'),
                  label: t('Hold To Move'),
                  icon: Icons.swap_horiz_rounded,
                  job: Canopy.save,
                  onHeld: m.link == Link.connected && m.live ? _hold : null,
                ),
              ],
            ),
      children: [
        if (!moves)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Words(t('No stream keys on this phone yet. Send them from your PC while you are home.')),
          ),
        if (moves && title.isNotEmpty)
          ListCard(
            children: [
              KitRow(
                key: const Key('handoffTitle'),
                leading: Icon(Icons.podcasts_rounded, color: Canopy.bright),
                title: title,
                sub: category.isEmpty ? null : category,
              ),
            ],
          ),
        if (places.isNotEmpty)
          ListCard(
            children: [
              for (final p in places)
                KitRow(
                  key: Key('handoffPlace-${p.id}'),
                  leading: PlaceLogo(p.id, size: 32),
                  title: p.name,
                  sub: p.why ?? (p.phoneOnly ? t('Also goes live from this phone') : null),
                  keepSub: true,
                  subColor: p.why != null ? Canopy.warn : null,
                  trailing: p.why == null ? Icon(Icons.check_rounded, color: Canopy.accent) : null,
                ),
            ],
          ),
        if (problem != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Words(problem!, color: Canopy.bad),
          ),
        // trial builds only (the hand-off test, 2027-01-01): never in a store build
        if (trialBuild && moves)
          ListCard(
            children: [
              SwitchRow(
                key: const Key('handoffPractice'),
                title: t('Test Run'),
                sub: t('Your PC stays live and nothing starts here'),
                value: practice,
                onChanged: (v) => setState(() => practice = v),
              ),
              if (twitch)
                SwitchRow(
                  key: const Key('handoffTwitchTest'),
                  title: t('Twitch Test Only'),
                  sub: t('Twitch takes the stream and shows it to nobody'),
                  value: setup.twitchTest,
                  onChanged: setup.setTwitchTest,
                ),
            ],
          ),
      ],
    );
  }
}

/// The move itself: the phone's picture with the countdown over it, and one way back to the PC.
class HandoffPage extends StatefulWidget {
  const HandoffPage({
    super.key,
    required this.model,
    required this.handoff,
    required this.setup,
    this.live,
    this.practice = false,
    this.stand,
    this.start = true,
  });
  final CompanionModel model;
  final Handoff handoff;
  final GoSetup setup;
  final PhoneLive? live;
  final bool practice;

  /// Tests: a picture in place of the camera, and the hand-off started by the test.
  final Widget? stand;
  final bool start;

  @override
  State<HandoffPage> createState() => _HandoffPageState();
}

class _HandoffPageState extends State<HandoffPage> {
  Handoff get h => widget.handoff;
  PhoneLive get live => widget.live ?? phoneLive;
  RTCVideoRenderer? _view;
  MediaStream? _cam;
  bool _viewReady = false, _starting = false;

  /// Why the phone couldn't start after the PC had ended: the stream is off.
  String? off;

  bool get camera => widget.setup.source != 'screen';

  @override
  void initState() {
    super.initState();
    h.addListener(_changed);
    if (widget.stand == null && camera) _openCamera();
    if (widget.start) h.start(practice: widget.practice);
  }

  Future<void> _openCamera() async {
    try {
      final view = _view = RTCVideoRenderer();
      await view.initialize();
      final cam = await navigator.mediaDevices.getUserMedia({
        'audio': false,
        'video': {'facingMode': 'user'},
      });
      if (!mounted || h.step == HandoffStep.goLive) {
        for (final t in cam.getTracks()) {
          await t.stop();
        }
        return;
      }
      _cam = cam;
      view.srcObject = cam;
      setState(() => _viewReady = true);
    } catch (_) {} // no picture: the countdown shows on its own
  }

  /// The camera is the live stream's to open.
  Future<void> _closeCamera() async {
    final cam = _cam;
    _cam = null;
    if (_viewReady) {
      _view?.srcObject = null;
      _viewReady = false;
    }
    if (cam == null) return;
    for (final t in cam.getTracks()) {
      await t.stop();
    }
    await cam.dispose();
  }

  @override
  void dispose() {
    h.removeListener(_changed);
    if (h.running) h.cancel(); // never half moved
    _closeCamera();
    _view?.dispose();
    h.dispose();
    super.dispose();
  }

  void _changed() {
    if (!mounted) return;
    setState(() {});
    if (h.step == HandoffStep.goLive && !_starting && off == null) _goLive();
  }

  Future<void> _goLive() async {
    _starting = true;
    await _closeCamera();
    if (!mounted) return;
    widget.setup.setMode('phone');
    final why = await goLiveOnPhone(context, setup: widget.setup, live: live, model: widget.model);
    h.started(why);
    _starting = false;
    if (why != null && mounted) setState(() => off = why.isEmpty ? t('This phone didn\'t start.') : why);
  }

  void _close() => Navigator.of(context).maybePop();

  @override
  Widget build(BuildContext context) {
    final step = h.step;
    final moving = h.running;
    final tight = small(context);
    final (String title, String? words) = off != null
        ? (t('Your Stream Is Off'), off)
        : switch (step) {
            HandoffStep.practiceDone => (t('Test Run Done'), t('Your PC stayed live, and its bloom is back.')),
            HandoffStep.failed => (t('Nothing Moved'), h.problem),
            HandoffStep.cancelled => (t('Nothing Moved'), null),
            HandoffStep.asking => (t('Moving to This Phone'), t('Asking your PC…')),
            HandoffStep.waiting => (t('Moving to This Phone'), t('Waiting for your PC to end its stream…')),
            HandoffStep.goLive => (t('Moving to This Phone'), t('Starting on this phone…')),
            _ => (
              t('Moving to This Phone'),
              h.practice ? t('Be Right Back is on. Test run: your PC stays live.') : null,
            ),
          };
    final counting = step == HandoffStep.countdown && off == null;
    final ended = off == null && !moving && step != HandoffStep.goLive;
    return PopScope(
      canPop: off != null || ended,
      child: Scaffold(
        key: const Key('handoffMoving'),
        backgroundColor: Canopy.bg,
        body: Stack(
          fit: StackFit.expand,
          children: [
            if (widget.stand != null)
              widget.stand!
            else if (_viewReady && _view != null)
              RTCVideoView(_view!, mirror: true, objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover)
            else
              Center(
                child: Icon(
                  camera ? Icons.videocam_rounded : Icons.phone_android_rounded,
                  size: 64,
                  color: Canopy.muted,
                ),
              ),
            // the words and buttons stay readable over any picture
            const DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [Color(0x00000000), Color(0x33000000), Color(0xB3000000)],
                ),
              ),
            ),
            SafeArea(
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: tight ? 14 : 20, vertical: tight ? 12 : 20),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 520),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Spacer(),
                        if (counting || moving || (step == HandoffStep.goLive && off == null))
                          Center(
                            child: _Ring(
                              key: const Key('handoffCount'),
                              text: counting ? '${h.left}' : '',
                              size: tight ? 104 : 132,
                            ),
                          ),
                        SizedBox(height: tight ? 14 : 20),
                        Center(child: _Pill(title)),
                        if (words != null && words.isNotEmpty) ...[
                          const SizedBox(height: 12),
                          Words(words, color: Colors.white, center: true),
                        ],
                        const Spacer(),
                        if (moving)
                          BigButton(
                            key: const Key('handoffCancel'),
                            label: t('Stay Live On My PC'),
                            icon: Icons.desktop_windows_rounded,
                            onTap: () => h.cancel(),
                          ),
                        if (off != null) ...[
                          BigButton(
                            key: const Key('handoffAgain'),
                            label: t('Try Again'),
                            icon: Icons.refresh_rounded,
                            job: Canopy.save,
                            onTap: () {
                              setState(() => off = null);
                              _goLive();
                            },
                          ),
                          const SizedBox(height: 10),
                        ],
                        if (off != null || ended)
                          BigButton(
                            key: const Key('handoffClose'),
                            label: off != null ? t('Close') : t('Done'),
                            onTap: _close,
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Ring extends StatelessWidget {
  const _Ring({super.key, required this.text, required this.size});
  final String text;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    alignment: Alignment.center,
    decoration: BoxDecoration(
      shape: BoxShape.circle,
      color: const Color(0xE61C2420),
      border: Border.all(color: Canopy.accent, width: size * 0.05),
    ),
    child: text.isEmpty
        ? SizedBox(
            width: size * 0.36,
            height: size * 0.36,
            child: CircularProgressIndicator(strokeWidth: 4, color: Canopy.accent),
          )
        : Text(
            text,
            style: TextStyle(fontSize: size * 0.5, fontWeight: FontWeight.w900, color: Colors.white, height: 1),
          ),
  );
}

class _Pill extends StatelessWidget {
  const _Pill(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    decoration: BoxDecoration(color: const Color(0xE61C2420), borderRadius: BorderRadius.circular(12)),
    child: Text(
      text,
      textAlign: TextAlign.center,
      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: Colors.white),
    ),
  );
}

/// A message: from the title's edge (or centred over a picture), lines of even length.
class Words extends StatelessWidget {
  const Words(this.text, {super.key, this.color, this.center = false});
  final String text;
  final Color? color;
  final bool center;

  @override
  Widget build(BuildContext context) => Align(
    alignment: center ? Alignment.center : AlignmentDirectional.centerStart,
    child: EvenText(
      text,
      textAlign: center ? TextAlign.center : TextAlign.start,
      style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w600, color: color ?? Canopy.bright, height: 1.35),
    ),
  );
}
