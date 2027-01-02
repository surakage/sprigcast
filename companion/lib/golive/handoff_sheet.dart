// The phone's side of Move to Phone (handoff.dart; Petal's link board 8). On Air's Move to Phone opens the sheet:
// the title and category that come along, every place live now (with why one can't move), the short-break line and
// Hold To Move. The hold opens the moving page: the phone's own camera with the big 5, 4, 3 over it, one Stay Live On
// My PC button, and no way to swipe it away while the move runs. Once the PC's stream has ended the phone's live
// screen takes its place; if the phone can't start then, the page says the stream is off and offers Try Again.
import 'dart:async';

import 'package:flutter/foundation.dart' show defaultTargetPlatform;
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/anywhere_ui.dart' show EvenText;
import '../ui/form.dart' show onDevice;
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'go_sheet.dart';
import 'handoff.dart';
import 'live_screens.dart' show saverName;
import 'phone_live.dart';
import 'setup.dart' show KeysFromPc, offerKeysFromPc, showKeySheet;
import 'places_page.dart' show pcPlaces, titlePlaces, titlesFor;
import 'sign_in.dart' show KeySignIn;
import 'titles.dart';

/// Shown on a PC that can hand its stream over, while it's live, where the phone can go live itself.
bool canHandOff(CompanionModel m) =>
    GoSetup.supported && m.live && m.link == Link.connected && m.features.contains('phone.handoff');

Future<void> showHandoff(BuildContext context, CompanionModel m, {GoSetup? setup, PhoneLive? live, Titles? titles}) =>
    showKitSheet<void>(context, (_) => HandoffSheet(model: m, setup: setup, live: live, titles: titles));

/// Whether the PC is sending to this place of stream.status now.
bool sendingNow(Map<String, dynamic> place) => place['on'] == true;

/// One place that is live on the PC now, or goes live from the phone: whether it moves, and why not.
typedef MovingPlace = ({String id, String name, String? why, String? via});

List<MovingPlace> movingPlaces(CompanionModel m, GoSetup setup) {
  final was = setup.only;
  setup.only = null; // every place with a key here, whatever the last hand-off moved
  final picked = {for (final p in setup.picked) p.id: p};
  setup.only = was;
  final out = <MovingPlace>[];
  final seen = <String>{};
  var own = picked.containsKey(ownPlace.id);
  for (final p in m.health.places) {
    // stream.status lists every place, switched off or not: only one the PC is sending to now can move (Dew's hand-off
    // test 2027-01-01: three off places went live from the phone). No "on" at all = not sure = not taken.
    if (!sendingNow(p)) continue;
    final id = '${p['service'] ?? p['name'] ?? ''}'.toLowerCase();
    if (!seen.add(id)) continue;
    final name = '${p['name'] ?? p['service'] ?? ''}';
    if (picked.containsKey(id)) {
      out.add((id: id, name: name, why: null, via: null));
    } else if (own && !goPlaces.any((g) => g.id == id)) {
      // TikTok or a server of the streamer's own: My Own Place carries it, with the key typed there
      own = false;
      out.add((id: id, name: name, why: null, via: ownPlace.id));
    } else {
      out.add((
        id: id,
        name: name,
        why: id == 'tiktok'
            ? onDevice(
                t('Can\'t move to a phone yet'),
                ipad: t('Can\'t move to an iPad yet'),
                tablet: t('Can\'t move to a tablet yet'),
              )
            : onDevice(
                t('No stream key on this phone'),
                ipad: t('No stream key on this iPad'),
                tablet: t('No stream key on this tablet'),
              ),
        via: null,
      ));
    }
  }
  return out;
}

/// "Kick", "Kick and TikTok", "Twitch, Kick and TikTok".
String namesList(List<String> names) =>
    names.length < 2 ? names.join() : '${names.sublist(0, names.length - 1).join(', ')}${t(' and ')}${names.last}';

/// The phone's places a hand-off goes live on: only where the PC is live now (never a new stream elsewhere).
Set<String> movingIds(List<MovingPlace> places) => {
  for (final p in places)
    if (p.why == null) p.via ?? p.id,
};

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
  bool practice = false, tests = false;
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
    // what the PC is sending to right now, read again at the hold, not the last reading
    try {
      await m.loadStreamNow();
    } catch (e) {
      PhoneLog.add('hand-off: couldn\'t read where the PC is live ($e), nothing asked');
      if (mounted) setState(() => problem = t('Nothing moved. Try again.'));
      return;
    }
    if (!mounted) return;
    final moving = movingIds(movingPlaces(m, setup));
    if (moving.isEmpty || !m.live) {
      PhoneLog.add('hand-off: the PC isn\'t live on a place this phone has a key for, nothing asked');
      return setState(() => problem = t('Nothing moved. Try again.'));
    }
    final h = Handoff(
      ask: m.client.ask,
      pcLive: () => m.live,
      pc: m,
      setup: setup,
      moving: moving,
      check: () async {
        try {
          await m.loadStreamNow().timeout(const Duration(seconds: 4));
          return m.live;
        } catch (_) {
          return null;
        }
      },
      youtubeHold: (known, stream) async {
        final refresh = setup.youtubeSignIn, key = setup.keys['youtube'];
        if (refresh == null || key == null) return null;
        return KeySignIn()
            .youtubeHoldOpen(refresh: refresh, key: key, known: known, stream: stream)
            .timeout(const Duration(seconds: 8));
      },
      youtubeRelease: (id) async {
        final refresh = setup.youtubeSignIn;
        if (refresh != null) await KeySignIn().youtubeAutoStopOn(refresh: refresh, id: id);
      },
    );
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
    final moves = movingIds(places).isNotEmpty;
    final ending = [
      for (final p in places)
        if (p.why != null) p.name,
    ];
    final where = {...titlePlaces(m), for (final p in places) p.id};
    final title = titles.anyTitle(where), category = titles.anyCategory(where);
    final twitch = movingIds(places).contains('twitch');
    // the PC's YouTube is private or unlisted and this phone has only its key: asking the PC would only show viewers
    // Be Right Back for a move that can't happen (Dew, trial 2679), so the sheet says so and offers the sign-in
    final ytPrivacy = '${titles.read['youtube']?.raw['privacy'] ?? ''}';
    final ytBlocked =
        movingIds(places).contains('youtube') &&
        (ytPrivacy == 'private' || ytPrivacy == 'unlisted') &&
        setup.youtubeSignIn == null;
    return KitSheet(
      key: const Key('handoffReady'),
      title: moves
          ? onDevice(t('Move to This Phone?'), ipad: t('Move to This iPad?'), tablet: t('Move to This Tablet?'))
          : t('Send Your Keys First'),
      bottom: !moves
          ? null
          : Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (ending.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(
                      t('{0} will end.', [namesList(ending)]),
                      key: const Key('handoffEnding'),
                      style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: Canopy.warn),
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    t('Viewers may see a short break.'),
                    style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: Canopy.muted),
                  ),
                ),
                if (ytBlocked) ...[
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Text(
                      t('Your YouTube stream is {0}. Sign in to YouTube on this phone to move it.', [
                        (ytPrivacy == 'private' ? t('Private') : t('Unlisted')).replaceAll(' ', '\u00a0'),
                      ]),
                      key: const Key('handoffYoutubeNeeds'),
                      style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: Canopy.warn),
                    ),
                  ),
                  BigButton(
                    key: const Key('handoffYoutubeSignInFirst'),
                    label: t('Sign In'),
                    job: Canopy.save,
                    onTap: () => showKeySheet(context, setup, 'youtube'),
                  ),
                ] else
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
            child: Words(
              onDevice(
                t('No stream keys on this phone yet. Send them from your PC while you are home.'),
                ipad: t('No stream keys on this iPad yet. Send them from your PC while you are home.'),
                tablet: t('No stream keys on this tablet yet. Send them from your PC while you are home.'),
              ),
            ),
          ),
        if (moves && title.isNotEmpty)
          ListCard(
            children: [
              KitRow(
                key: const Key('handoffTitle'),
                leading: Icon(Icons.podcasts_rounded, color: Canopy.bright),
                title: title,
                sub: category.isEmpty ? null : category,
                keepSub: true,
              ),
            ],
          ),
        if (moves)
          ListCard(
            children: [
              for (final p in places)
                KitRow(
                  key: Key('handoffPlace-${p.id}'),
                  leading: PlaceLogo(p.id, size: 32),
                  title: p.name,
                  sub: p.why ?? (p.via != null ? t('Through My Own Place') : null),
                  keepSub: true,
                  subColor: p.why != null ? Canopy.warn : null,
                  trailing: p.why == null ? Icon(Icons.check_rounded, color: Canopy.accent) : null,
                ),
            ],
          ),
        // a place with no key here: the PC can send it now (home only), instead of a trip to Places (user 2027-01-01)
        if ((!moves || places.any((p) => p.why != null && p.id != 'tiktok')) && offerKeysFromPc(m, setup))
          KeysFromPc(key: const Key('handoffKeys'), setup: setup, ask: () => m.client.ask('phone.streamKeys')),
        if (problem != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Words(problem!, color: Canopy.bad),
          ),
        // trial builds only (the hand-off test, 2027-01-01): never in a store build
        // trial builds only, and folded away: the real move is the default (Honeysuckle 2027-01-01)
        if (trialBuild && moves)
          ListCard(
            children: [
              KitRow(
                key: const Key('handoffTests'),
                title: t('Test Options'),
                sub: practice || setup.twitchTest ? t('On') : null,
                trailing: Icon(tests ? Icons.expand_less_rounded : Icons.expand_more_rounded, color: Canopy.muted),
                onTap: () => setState(() => tests = !tests),
              ),
              if (tests)
                SwitchRow(
                  key: const Key('handoffPractice'),
                  title: t('Test Run'),
                  sub: t('Your PC stays live and nothing starts here'),
                  value: practice,
                  onChanged: (v) => setState(() => practice = v),
                ),
              if (tests && twitch)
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
  bool _viewReady = false, _starting = false, _saver = false;

  /// Why the phone couldn't start after the PC had ended: the stream is off.
  String? off;

  bool get camera => widget.setup.source != 'screen';

  @override
  void initState() {
    super.initState();
    h.addListener(_changed);
    // Battery Saver lowers the picture: the countdown says so (Dew's test 2027-01-01: 720p30 with no word of it)
    live.status().then((s) {
      if (mounted && s.saver) setState(() => _saver = true);
    }, onError: (_) {});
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
    widget.setup.handedOff = true;
    final why = await goLiveOnPhone(context, setup: widget.setup, live: live, model: widget.model);
    h.started(why);
    if (why != null) {
      // nothing started here: back to being the PC's remote
      widget.setup.handedOff = false;
      widget.setup.setMode('pc');
    }
    _starting = false;
    if (why == null || !mounted) return;
    final said = why.isEmpty
        ? onDevice(
            t('This phone didn\'t start.'),
            ipad: t('This iPad didn\'t start.'),
            tablet: t('This tablet didn\'t start.'),
          )
        : why;
    setState(() => off = said);
  }

  void _close() => Navigator.of(context).maybePop();

  @override
  Widget build(BuildContext context) {
    final step = h.step;
    final moving = h.running;
    final tight = small(context);
    final movingWords = onDevice(
      t('Moving to This Phone'),
      ipad: t('Moving to This iPad'),
      tablet: t('Moving to This Tablet'),
    );
    final (String title, String? words) = off != null
        ? (t('Your Stream Is Off'), off)
        : switch (step) {
            HandoffStep.practiceDone => (t('Test Run Done'), t('Your PC stayed live, and its bloom is back.')),
            HandoffStep.failed => (t('Nothing Moved'), h.problem),
            HandoffStep.cancelled => (t('Nothing Moved'), null),
            HandoffStep.asking => (movingWords, t('Asking your PC…')),
            HandoffStep.waiting => (movingWords, t('Waiting for your PC to end its stream…')),
            HandoffStep.goLive => (
              movingWords,
              onDevice(
                t('Starting on this phone…'),
                ipad: t('Starting on this iPad…'),
                tablet: t('Starting on this tablet…'),
              ),
            ),
            _ => (movingWords, h.practice ? t('Be Right Back is on. Test run: your PC stays live.') : null),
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
                  camera
                      ? Icons.videocam_rounded
                      : defaultTargetPlatform == TargetPlatform.iOS
                      ? Icons.phone_iphone_rounded
                      : Icons.phone_android_rounded,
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
                          Center(child: _Pill(words, small: true)),
                        ],
                        // where it goes live: only the places the PC was live on (Dew's test 2027-01-01)
                        if (!h.practice && (moving || step == HandoffStep.goLive) && off == null) ...[
                          const SizedBox(height: 12),
                          Center(
                            child: _Pill(
                              key: const Key('handoffWhere'),
                              t('Going live on {0}', [
                                    namesList([
                                      for (final p in h.places)
                                        p.id == 'youtube' && h.youtubePrivacy != null
                                            ? t('{0} ({1})', [
                                                p.name,
                                                (h.youtubePrivacy == 'private' ? t('Private') : t('Unlisted'))
                                                    .toLowerCase(),
                                              ])
                                            : p.name,
                                    ]),
                                  ]) +
                                  (h.setup.twitchTest && h.places.any((p) => p.id == 'twitch')
                                      ? t(' (Twitch test)')
                                      : ''),
                              small: true,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Center(
                            child: _Pill(
                              key: const Key('handoffWith'),
                              '${switch (widget.setup.source) {
                                'screen' => t('Screen'),
                                'both' => '${t('Camera')} + ${t('Screen')}',
                                _ => t('Camera'),
                              }} · ${live.muted ? t('Mic Off') : t('Mic On')}',
                              small: true,
                            ),
                          ),
                          if (_saver) ...[
                            const SizedBox(height: 8),
                            Center(
                              child: _Pill(
                                key: const Key('handoffSaver'),
                                '${t('{0} Is On', [saverName])} ${t('It lowers your picture.')}',
                                small: true,
                              ),
                            ),
                          ],
                        ],
                        const Spacer(),
                        // once the countdown ran out the PC is ending its stream: nothing to take back
                        if (moving && step != HandoffStep.waiting)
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
                        // the PC's YouTube is private or unlisted: the same YouTube sign-in as in Places, then move again
                        if (ended && h.needsYoutubeSignIn) ...[
                          BigButton(
                            key: const Key('handoffYoutubeSignIn'),
                            label: t('Sign In'),
                            job: Canopy.save,
                            onTap: () => showKeySheet(context, widget.setup, 'youtube'),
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

/// The Dark look's green: camera pages are dark in both looks (Petal).
const _green = Color(0xFF5FDD97);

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
      border: Border.all(color: _green, width: size * 0.05),
    ),
    child: text.isEmpty
        ? SizedBox(
            width: size * 0.36,
            height: size * 0.36,
            child: const CircularProgressIndicator(strokeWidth: 4, color: _green),
          )
        : Text(
            text,
            style: TextStyle(fontSize: size * 0.5, fontWeight: FontWeight.w900, color: Colors.white, height: 1),
          ),
  );
}

class _Pill extends StatelessWidget {
  const _Pill(this.text, {super.key, this.small = false});
  final String text;
  final bool small;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
    decoration: BoxDecoration(color: const Color(0xE61C2420), borderRadius: BorderRadius.circular(12)),
    child: EvenText(
      text,
      shrink: true,
      textAlign: TextAlign.center,
      style: TextStyle(
        fontSize: small ? 15 : 18,
        fontWeight: small ? FontWeight.w600 : FontWeight.w800,
        color: Colors.white,
        height: small ? 1.35 : null,
      ),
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
  Widget build(BuildContext context) => EvenText(
    text,
    textAlign: center ? TextAlign.center : TextAlign.start,
    alignment: center ? Alignment.center : AlignmentDirectional.centerStart,
    style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w600, color: color ?? Canopy.bright, height: 1.35),
  );
}
