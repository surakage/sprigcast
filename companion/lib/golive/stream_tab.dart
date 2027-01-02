// The Stream tab (Petal's layout 1, boards 8 and 9; user 2027-01-01 "lets try layout 1", "organize it so that it does
// not become overwhelming", "and that the features are easily accessible", "yes organize it"). One page for going
// live, top to bottom: My PC / This Phone, Show Viewers (phone only), Go Live On (places and the title), Options as
// buttons that each say their value, and one big button. It takes the place of the Share tab, the Go Live sheet and
// the On Air sheet; nothing sits behind a "more" menu, and it fits a 320 x 568 phone without scrolling.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError, Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/form.dart' show onDevice, tabletScreen, thisDevice;
import '../ui/guest_screen.dart';
import '../ui/home_tab.dart' show recordTap;
import '../ui/kit.dart';
import '../ui/me_tab.dart' show WhileLivePage, pairPc;
import '../ui/theme.dart';
import '../ui/tour.dart' show tourKeys;
import 'cards_page.dart';
import 'go_sheet.dart';
import 'handoff_sheet.dart' show canHandOff, showHandoff;
import 'live_screens.dart' show saverName;
import 'net_check.dart';
import 'phone_live.dart';
import 'picture.dart';
import 'place_sheets.dart';
import 'places_page.dart';
import 'setup.dart' show cardName, showKeySheet;
import 'tiktok_sheet.dart';
import 'titles.dart';

/// Open the Stream tab from anywhere in the app (set by the page that has one; null in tests and on its own). A
/// [problem] is why the last try didn't go live.
void Function({String? problem})? openStreamTab;

/// Share To My PC (set by Home, which keeps the camera and screen slots): opens the camera or screen share page.
void Function(BuildContext context)? openShare;

/// The PC is live on TikTok now: TikTok takes one stream per key, so the phone leaves its TikTok off (Petal's board 9).
bool tiktokOnPc(CompanionModel? m) =>
    m != null && m.live && m.health.places.any((p) => '${p['service'] ?? ''}'.toLowerCase() == 'tiktok');

/// The camera or the screen goes to the PC now (the Stream tab's dot and its Share To My PC button).
bool sharingNow(CompanionModel? m) => m?.sharing ?? false;

class StreamTab extends StatefulWidget {
  const StreamTab({super.key, this.model, this.problem, this.live, this.status, this.guided = true});
  final CompanionModel? model;
  final PhoneLive? live;

  /// Why the last try didn't go live (from a Go Live elsewhere).
  final String? problem;

  /// Tests: the phone's battery and heat, instead of asking.
  final PhoneStatus? status;

  /// Pip's tour points at this one.
  final bool guided;

  @override
  State<StreamTab> createState() => StreamTabState();
}

class StreamTabState extends State<StreamTab> with WidgetsBindingObserver {
  CompanionModel? get m => widget.model;
  PhoneLive get live => widget.live ?? phoneLive;
  bool get pc => pcRuns(m);
  late Titles titles = titlesFor(m);
  late String? problem = widget.problem;
  late PhoneStatus? status = widget.status;
  bool busy = false, record = false;

  /// What SprigCast's Stream Doctor said before starting.
  List<String> doctor = const [];
  late String _mode = goSetup.mode;
  Timer? _again;

  @override
  void initState() {
    super.initState();
    HidePopups.load();
    goSetup.addListener(_changed);
    pcPlaces.addListener(_changed);
    m?.addListener(_connected);
    if (pc) {
      pcPlaces.load(m!);
    } else {
      netCheck.run();
    }
    titles.load(titlePlaces(m));
    if (widget.status == null) {
      _look();
      // battery and heat change while the tab stays open
      _again = Timer.periodic(const Duration(minutes: 1), (_) {
        if (!PhoneLog.away.value) _look();
      });
      WidgetsBinding.instance.addObserver(this);
    }
  }

  void _look() => live.status().then((s) {
    if (mounted) setState(() => status = s);
  }, onError: (_) {});

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _look();
  }

  @override
  void didUpdateWidget(StreamTab oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.problem != oldWidget.problem && widget.problem != null) problem = widget.problem;
  }

  /// Opened before the PC answered: its places and titles come in once it does.
  Link? _link;
  void _connected() {
    final now = m?.link;
    if (!mounted || now == _link) return;
    _link = now;
    if (now != Link.connected) return;
    titles.dispose();
    titles = titlesFor(m);
    if (pc) pcPlaces.load(m!);
    _changed();
  }

  void _changed() {
    if (!mounted) return;
    if (_mode != goSetup.mode) {
      _mode = goSetup.mode;
      titles.dispose();
      titles = titlesFor(m);
      doctor = const [];
      problem = null;
      pc ? pcPlaces.load(m!) : netCheck.run();
    }
    titles.load(titlePlaces(m));
    setState(() {});
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _again?.cancel();
    goSetup.removeListener(_changed);
    pcPlaces.removeListener(_changed);
    m?.removeListener(_connected);
    titles.dispose();
    super.dispose();
  }

  void _say(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _go({bool force = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = null;
    });
    goSetup.only = null; // a hand-off's places only
    PhoneLog.add('go live: held on the Stream tab (${pc ? 'my PC' : 'this phone, ${goSetup.source}'})');
    if (pc) {
      try {
        // (the button is a hold: from anywhere the PC needs to hear that)
        await m!.client.ask('stream.start', {if (force) 'force': true}, true);
        if (record && !m!.recording) {
          await m!.client.ask('record.start', {'force': true}).catchError((Object _) => <String, dynamic>{});
        }
        record = false;
      } on ApiError catch (e) {
        if (!mounted) return;
        setState(() {
          if (e.code == 'doctor_warnings') {
            doctor = [
              for (final w in (e.extra['warnings'] as List?) ?? const []) (w is Map ? '${w['message'] ?? w}' : '$w'),
            ];
            if (doctor.isEmpty) doctor = [e.message];
          } else {
            problem = e.message;
          }
        });
      } catch (e) {
        if (mounted) setState(() => problem = '$e');
      }
    } else {
      final why = await goLiveOnPhone(context, live: widget.live, model: m, stay: true);
      if (mounted) setState(() => problem = why == '' ? null : why);
    }
    if (mounted) setState(() => busy = false);
  }

  void _end() {
    PhoneLog.add('go live: Hold To End on the Stream tab');
    m!.client.ask('stream.stop', const {}, true).then((_) {}, onError: (Object e) => _say('$e'));
  }

  /// The one thing most worth fixing first, if any: title, line, the quick fix's word and what it does. Shown as one
  /// row over the big button, only when there is one.
  (IconData, String, String, String, VoidCallback)? _warning(BuildContext context) {
    if (pc) {
      if (doctor.isEmpty) return null;
      return (
        Icons.healing_rounded,
        t('Before You Start'),
        doctor.first,
        t('See All'),
        () => showWarnings(context, t('Before You Start'), doctor, () => _go(force: true)),
      );
    }
    if (goSetup.picked.any((p) => goSetup.refused.contains(p.id))) {
      return (
        Icons.key_rounded,
        t('New Key Needed'),
        tiktokPlace.name,
        t('Fix'),
        () => showTikTokSheet(context, goSetup, m),
      );
    }
    final need = needsMbps(goQuality(goSetup.quality).kbps, goSetup.picked.length);
    final up = netCheck.mbps;
    if (netCheck.done && !netCheck.running && netCheck.network == 'none') {
      return (
        Icons.wifi_off_rounded,
        t('No Connection'),
        t('Turn on Wi-Fi or mobile data.'),
        t('Test Again'),
        () => netCheck.run(force: true),
      );
    }
    if (up != null && up < need && goSetup.picked.isNotEmpty) {
      return (
        Icons.hourglass_bottom_rounded,
        t('Slow Upload'),
        t('{0} of {1} Mbps', [decimal(up, up >= 10 ? 0 : 1), need]),
        t('Fix'),
        () => showSlowUpload(context, goSetup, onGo: _go),
      );
    }
    final s = status;
    if (s != null) {
      final saver = goSetup.streamMode == 'saver';
      if (s.heatC >= 40) {
        return (
          Icons.device_thermostat_rounded,
          s.heatC >= 43
              ? onDevice(t('Your Phone Is Hot'), ipad: t('Your iPad Is Hot'), tablet: t('Your Tablet Is Hot'))
              : onDevice(t('Your Phone Is Warm'), ipad: t('Your iPad Is Warm'), tablet: t('Your Tablet Is Warm')),
          saver ? t('Battery Saver eases off sooner.') : t('Battery Saver keeps it cooler.'),
          saver ? t('Mode') : t('Use'),
          () => saver ? showPictureSheet(context) : goSetup.setStreamMode('saver'),
        );
      }
      if (s.saver || (!s.charging && s.battery >= 0 && s.battery < 30)) {
        return (
          Icons.battery_alert_rounded,
          // the phone's own saver by its own name (Android: Battery Saver, iPhone: Low Power Mode), never ours
          s.saver ? t('{0} Is On', [saverName]) : t('Battery At {0}%', [s.battery]),
          s.saver ? t('It lowers your picture.') : t('Plug in for a longer stream.'),
          t('Mode'),
          () => showPictureSheet(context),
        );
      }
    }
    return null;
  }

  Widget _warn((IconData, String, String, String, VoidCallback) w) => Container(
    key: const Key('goWarning'),
    padding: EdgeInsets.symmetric(horizontal: 12, vertical: fit.squeezed ? 2 : (fit.tight ? 4 : 8)),
    decoration: BoxDecoration(
      color: Color.alphaBlend(Canopy.warn.withValues(alpha: 0.16), Canopy.section),
      borderRadius: BorderRadius.circular(12),
      border: Border.all(color: Canopy.edge),
    ),
    child: Row(
      children: [
        KitTile(w.$1, Canopy.standBy, size: fit.tight ? 24 : 34),
        const SizedBox(width: 10),
        Expanded(
          child: fit.squeezed
              // the smallest phones: one line, "Slow Upload · 4.0 of 8 Mbps" (Petal, 3247 round 1)
              ? FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: AlignmentDirectional.centerStart,
                  child: Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(
                          text: w.$2,
                          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
                        ),
                        TextSpan(text: ' · ${w.$3}'),
                      ],
                    ),
                    maxLines: 1,
                    softWrap: false,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.text),
                  ),
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      w.$2,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: fit.tight ? 14 : 15,
                        color: Canopy.bright,
                      ),
                    ),
                    Text(
                      w.$3,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontWeight: FontWeight.w700, fontSize: fit.tight ? 12 : 13, color: Canopy.text),
                    ),
                  ],
                ),
        ),
        const SizedBox(width: 8),
        SmallButton(key: const Key('goFix'), label: w.$4, job: Canopy.apply, onTap: w.$5),
      ],
    ),
  );

  // Places ---------------------------------------------------------------------------------------------------------

  Widget _tile({
    required Key key,
    required String place,
    required String name,
    required bool has,
    required bool on,
    required VoidCallback? onTap,
    VoidCallback? onHold,
    Color? mark,
    bool dim = false,
    bool badKey = false,
  }) {
    final tight = fit.tight;
    final size = fit.squeezed ? 36.0 : (tight ? 42.0 : (fit.slim ? 48.0 : 52.0 + 12 * fit.grow));
    return Semantics(
      button: true,
      toggled: has ? on : null,
      label: dim
          ? '$name, ${t('Live On Your PC')}'
          : badKey
          ? '$name, ${t('New Key Needed')}'
          : has
          ? name
          : t('{0}, Sign In', [name]),
      excludeSemantics: true,
      child: GestureDetector(
        key: key,
        behavior: HitTestBehavior.opaque,
        onTap: onTap == null
            ? null
            : () {
                Buzz.selectionClick();
                onTap();
              },
        onLongPress: onHold,
        child: Column(
          children: [
            SizedBox(
              width: size + 8,
              height: size + 6,
              child: Stack(
                children: [
                  Positioned(
                    left: 4,
                    top: 6,
                    child: Container(
                      width: size,
                      height: size,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: Canopy.card,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: mark ?? (on ? Canopy.save.fill : Canopy.buttonEdge),
                          width: on || mark != null ? 2 : 1,
                        ),
                      ),
                      child: Opacity(
                        opacity: dim || has && !on ? 0.5 : 1,
                        child: PlaceLogo(place, size: size * 0.58),
                      ),
                    ),
                  ),
                  if (on || !has || dim || badKey)
                    Positioned(
                      right: 0,
                      top: 0,
                      child: Container(
                        width: 20,
                        height: 20,
                        decoration: BoxDecoration(
                          color: dim
                              ? Canopy.details
                              : badKey
                              ? Canopy.warn
                              : (on ? Canopy.save.fill : Canopy.add),
                          shape: BoxShape.circle,
                          border: Border.all(color: Canopy.panel, width: 2),
                        ),
                        child: Icon(
                          // dimmed: the PC is live on it
                          dim
                              ? Icons.desktop_windows_rounded
                              : badKey
                              ? Icons.key_rounded
                              : on
                              ? Icons.check_rounded
                              : Icons.add_rounded,
                          size: dim ? 11 : 13,
                          color: badKey
                              ? Colors.black
                              : on
                              ? Canopy.save.ink
                              : Colors.white,
                        ),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 3),
            FitName(
              name,
              lines: 1,
              least: 0.75,
              align: TextAlign.center,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 12.5, color: on ? Canopy.bright : Canopy.muted),
            ),
          ],
        ),
      ),
    );
  }

  /// Up to five places share one row; more wrap.
  Widget _row(List<Widget> tiles) => tiles.length <= 5
      ? Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [for (final tile in tiles) Expanded(child: tile)],
        )
      : Wrap(spacing: 6, runSpacing: 6, children: [for (final tile in tiles) SizedBox(width: 64, child: tile)]);

  /// Live: the places the PC sends to now, each with how it's doing.
  List<Widget> _liveTiles() => [
    for (final p in m!.health.places)
      _tile(
        key: Key('live-${p['id'] ?? p['service']}'),
        place: '${p['service'] ?? p['name'] ?? ''}'.toLowerCase(),
        name: '${p['name'] ?? p['service'] ?? ''}',
        has: true,
        on: p['state'] == 'live',
        mark: p['state'] == 'live' ? null : Canopy.warn,
        onTap: null,
      ),
  ];

  List<Widget> _tiles() => pc
      ? [
          for (final p in pcPlaces.list)
            _tile(
              key: Key('go-${p.id}'),
              place: p.service,
              name: p.name,
              has: true,
              on: p.on,
              onTap: () async {
                try {
                  await pcPlaces.set(m!, p.id, !p.on);
                } catch (e) {
                  if (mounted) setState(() => problem = '$e');
                }
              },
            ),
        ]
      : [
          for (final p in phonePlaces)
            if (p.id == 'tiktok' && tiktokOnPc(m))
              // one stream per TikTok key: the PC has it now (Petal's board 9)
              _tile(
                key: const Key('go-tiktok'),
                place: 'tiktok',
                name: tiktokPlace.name,
                has: true,
                on: false,
                dim: true,
                onTap: () => _say(t('TikTok takes one stream per key, and your PC is live on it.')),
              )
            else
              _tile(
                key: Key('go-${p.id}'),
                place: p.id,
                mark: goSetup.refused.contains(p.id) ? Canopy.warn : null,
                badKey: goSetup.refused.contains(p.id),
                name: p.id == ownPlace.id && !goSetup.keys.containsKey(p.id) ? t('My Own') : p.name,
                has: goSetup.keys.containsKey(p.id),
                on: goSetup.keys.containsKey(p.id) && goSetup.on.contains(p.id),
                onTap: () => goSetup.refused.contains(p.id)
                    ? showTikTokSheet(context, goSetup, m)
                    : goSetup.keys.containsKey(p.id)
                    ? goSetup.setOn(p.id, !goSetup.on.contains(p.id))
                    : p.id == tiktokPlace.id
                    ? showTikTokSheet(context, goSetup, m)
                    : p.id == ownPlace.id
                    ? showOwnSheet(context, goSetup)
                    : showKeySheet(context, goSetup, p.id),
                onHold: () => p.id == tiktokPlace.id
                    ? showTikTokSheet(context, goSetup, m)
                    : p.id == ownPlace.id
                    ? showOwnSheet(context, goSetup)
                    : goSetup.keys.containsKey(p.id)
                    ? showPlaceSheet(context, goSetup, p.id, titles)
                    : showKeySheet(context, goSetup, p.id),
              ),
        ];

  // Options --------------------------------------------------------------------------------------------------------

  List<Widget> _options(bool pcLive) {
    final mm = m;
    final share = OptionButton(
      key: const Key('optShare'),
      icon: Icons.cast_rounded,
      color: Canopy.camera,
      title: t('Share To My PC'),
      value: sharingNow(mm) ? t('On') : t('Off'),
      onTap: mm == null || openShare == null ? null : () => openShare!(context),
    );
    final friend = OptionButton(
      key: const Key('optFriend'),
      icon: Icons.group_add_rounded,
      color: Canopy.camera,
      title: t('Join A Friend'),
      onTap: () =>
          Navigator.of(context, rootNavigator: true).push(MaterialPageRoute<void>(builder: (_) => const GuestScreen())),
    );
    if (pc && mm != null) {
      final recording = mm.recording;
      final recordButton = OptionButton(
        key: const Key('optRecord'),
        icon: recording || record ? Icons.fiber_manual_record_rounded : Icons.radio_button_unchecked_rounded,
        color: const Color(0xFFE5343E),
        title: t('Record'),
        value: recording || record ? t('On') : t('Off'),
        on: recording || record,
        onTap: mm.link != Link.connected
            ? null
            : pcLive || recording
            ? () => recordTap(context, mm, _say)
            : () {
                Buzz.selectionClick();
                setState(() => record = !record);
              },
      );
      if (pcLive) {
        return [
          recordButton,
          share,
          if (canHandOff(mm))
            OptionButton(
              key: const Key('optMove'),
              icon: Icons.swap_horiz_rounded,
              color: Canopy.accent,
              title: onDevice(t('Move To This Phone'), ipad: t('Move To This iPad'), tablet: t('Move To This Tablet')),
              onTap: () => showHandoff(context, mm),
            ),
        ];
      }
      return [recordButton, share, friend];
    }
    final on = WhileLivePage.onCount();
    return [
      OptionButton(
        key: const Key('optMode'),
        icon: modeIcon(goSetup.streamMode),
        color: modeColor(goSetup.streamMode),
        title: t('Mode'),
        value: modeWords(goSetup),
        onTap: () => showPictureSheet(context),
      ),
      OptionButton(
        key: const Key('optCards'),
        icon: Icons.image_rounded,
        color: Canopy.standBy,
        title: t('Cards'),
        value: cardName(goSetup.standBy.style),
        onTap: () => openPage(context, const CardsPage()),
      ),
      OptionButton(
        key: const Key('optWhileLive'),
        icon: tabletScreen() ? Icons.tablet_rounded : Icons.smartphone_rounded,
        color: Canopy.details,
        title: t('While Live'),
        value: on == 0 ? t('Off') : t('{0} On|count', [on]),
        onTap: () => openPage(context, const WhileLivePage()),
      ),
      friend,
    ];
  }

  /// Two buttons a row; an odd last one fills its row.
  Widget _grid(List<Widget> buttons, double gap) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (var i = 0; i < buttons.length; i += 2) ...[
        if (i > 0) SizedBox(height: gap),
        IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(child: buttons[i]),
              if (i + 1 < buttons.length) ...[SizedBox(width: gap), Expanded(child: buttons[i + 1])],
            ],
          ),
        ),
      ],
    ],
  );

  TabFit get fit => TabFit.of(context, pc: pc, live: pc && (m?.live ?? false));

  /// Pip's light, on a phone with no PC (his phone tour): where from, what viewers see, the places, the options and
  /// the big button. With a PC his stop is the whole tab ('share', set by Home).
  Key? _tour(String part) => widget.guided ? tourKeys[part] : null;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([titles, netCheck, live, HidePopups.on, feel, ?m]),
    builder: (context, _) {
      final mm = m;
      final pcLive = pc && mm!.live;
      final where = titlePlaces(mm);
      final count = pc ? pcPlaces.list.where((p) => p.on).length : goSetup.picked.length;
      final warning = pcLive ? null : _warning(context);
      final title = titles.anyTitle(where);
      final sub = [
        if (titles.anyCategory(where).isNotEmpty) titles.anyCategory(where),
        if (where.length > 1) goSetup.sameTitle ? t('Same On All') : t('Different On Each'),
      ].join(' · ');
      final ready = pc ? mm!.link == Link.connected && !mm.live : !live.live;
      final going = busy || live.starting;
      final tight = fit.tight;
      final gap = fit.squeezed ? 6.0 : (tight ? 8.0 : 10.0);
      final phoneBusy = live.live || live.starting;
      final fromPc = pc;
      // My PC / This Phone stays where it is, as big as it is, on both its sides: only what's under it changes (Petal)
      final face = TabFit.of(context, pc: false);
      final side = face.squeezed ? 14.0 : 18.0;
      final top = face.squeezed
          ? 7.0
          : face.slim
          ? 10.0
          : 14.0;
      final mic = !pc && GoSetup.iPhone && goSetup.source == 'screen';
      final tablet = onTablet(context);
      final places = pcLive
          ? _liveTiles()
          : pc && pcPlaces.list.isEmpty
          ? null
          : _tiles();
      final switches = GoSetup.supported && !pcLive;
      final page = _Fit(
        fit: fit,
        child: EvenPage(
          fromTop: true,
          rows: fit.grow > 0 ? 56 + 14 * fit.grow : null,
          gap: fit.squeezed ? 6 : (tight || fit.slim ? 8 : 12),
          padding: EdgeInsets.fromLTRB(
            side,
            switches ? (tablet ? 32 : gap) : top,
            side,
            fit.squeezed
                ? 7
                : fit.slim
                ? 10
                : 16,
          ),
          // the groups share what's left evenly down to the button (Petal's board 8), so tall phones have no band
          // (My PC's side has two: between them alone it would all be one hole)
          spread: tight && !(pc && switches) ? MainAxisAlignment.spaceBetween : MainAxisAlignment.spaceEvenly,
          bottom: KeyedSubtree(
            key: _tour('go'),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (warning != null) ...[_warn(warning), SizedBox(height: gap)],
                if (problem != null) ...[
                  Text(
                    problem!,
                    key: const Key('goProblem'),
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w800),
                  ),
                  SizedBox(height: gap),
                ],
                if (pcLive)
                  HoldButton(
                    key: const Key('endHold'),
                    label: t('Hold To End Stream'),
                    icon: Icons.stop_rounded,
                    job: Canopy.remove,
                    onHeld: mm.link != Link.connected ? null : _end,
                  )
                else
                  HoldButton(
                    key: const Key('goHold'),
                    label: going
                        ? t('Starting…')
                        : count == 0
                        ? t('Pick A Place First')
                        : count == 1
                        ? t('Hold To Go Live')
                        : t('Hold To Go Live On {0}', [count]),
                    icon: Icons.sensors_rounded,
                    job: Canopy.save,
                    onHeld: ready && !going && count > 0 ? _go : null,
                  ),
              ],
            ),
          ),
          children: [
            if (!pc && !pcLive)
              KeyedSubtree(
                key: _tour('source'),
                child: Picks<String>(
                  key: const Key('homeSource'),
                  dense: tight,
                  least: fit.grow > 0 ? 44 + 10 * fit.grow : null,
                  items: [
                    ('camera', t('Camera')),
                    ('screen', t('Screen')),
                    if (GoSetup.bothAllowed) ('both', t('Both')),
                    if (GoSetup.twoCameras) ('cameras', t('Two Cams')),
                  ],
                  value: goSetup.source,
                  onPick: goSetup.setSource,
                ),
              ),
            KeyedSubtree(
              key: _tour('places'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // the one heading: the pickers and buttons around it say what they are (Petal's board 10)
                  Text(
                    pcLive ? t('Live On') : t('Go Live On'),
                    style: TextStyle(
                      fontSize: tight ? 13.5 : 15,
                      height: 1.2,
                      fontWeight: FontWeight.w800,
                      color: Canopy.text,
                    ),
                  ),
                  SizedBox(height: tight ? 2 : 6),
                  if (places == null)
                    Text(
                      pcPlaces.loaded
                          ? t('Add Twitch, YouTube or Kick in SprigCast on your PC and they show here.')
                          : mm!.link == Link.connected
                          ? t('Reading…')
                          : onDevice(
                              t("Your PC isn't connected. Tap This Phone to stream from it instead."),
                              ipad: t("Your PC isn't connected. Tap This iPad to stream from it instead."),
                              tablet: t("Your PC isn't connected. Tap This Tablet to stream from it instead."),
                            ),
                      style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: 14.5),
                    )
                  else
                    _row(places),
                  // the phone side keeps its title row with no place signed in, saying how (Petal, 3247 round 1)
                  if (where.isNotEmpty || pcLive || !pc) ...[
                    SizedBox(height: mic && gap < 8 ? 8 : gap),
                    OptionButton(
                      key: const Key('goTitle'),
                      icon: Icons.edit_rounded,
                      color: Canopy.text,
                      title: title.isNotEmpty
                          ? title
                          : titles.loading && where.isNotEmpty
                          ? t('Reading…')
                          : t('Add A Title'),
                      value: where.isEmpty && !pcLive
                          ? t('Sign in to a place to change it from here')
                          : sub.isEmpty
                          ? null
                          : sub,
                      wide: true,
                      onTap: titles.loading || where.isEmpty ? null : () => showTitleSheet(context, titles, where),
                    ),
                  ],
                ],
              ),
            ),
            // iPhone: its broadcast sheet starts with the Microphone off, so a Screen stream would go out silent
            if (mic)
              ListCard(
                children: [
                  KitRow(
                    key: const Key('goMic'),
                    leading: KitTile(Icons.mic_rounded, Canopy.save.edge, size: fit.squeezed ? 24 : (tight ? 28 : 34)),
                    title: t('Microphone'),
                    sub: t('Turn it on in the next pop-up'),
                    keepSub: true,
                  ),
                ],
              ),
            KeyedSubtree(key: _tour('check'), child: _grid(_options(pcLive), gap)),
          ],
        ),
      );
      if (!switches) return page;
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // where from: My PC or This Phone (no PC paired: My PC pairs one)
          Padding(
            padding: EdgeInsets.fromLTRB(side, top, side, 0),
            child: Center(
              heightFactor: 1,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: widest),
                child: KeyedSubtree(
                  key: _tour('change'),
                  child: Picks<String>(
                    key: const Key('streamFrom'),
                    dense: face.tight,
                    least: face.grow > 0 ? 44 + 10 * face.grow : null,
                    items: [('pc', t('My PC')), ('phone', thisDevice())],
                    value: fromPc ? 'pc' : 'phone',
                    onPick: phoneBusy
                        ? null
                        : (mode) {
                            Buzz.selectionClick();
                            if (mode == 'pc' && mm == null) return pairPc?.call(context);
                            // the PC is live: This Phone moves its stream here instead of being locked
                            if (mode == 'phone' && mm != null && mm.live && canHandOff(mm)) {
                              showHandoff(context, mm);
                              return;
                            }
                            if (mode == 'phone' && mm != null && mm.live) return;
                            goSetup.setMode(mode);
                          },
                  ),
                ),
              ),
            ),
          ),
          Expanded(child: page),
        ],
      );
    },
  );
}

/// How the Stream tab uses the screen it has. It fits whole at normal text (Petal, 3247 round 1), never packs tighter
/// than it must, and with room to spare the parts grow instead of leaving gaps (user 2027-01-01: "it looks
/// compressed", "spacious, everything needs to have a purpose so the layout should flow").
class TabFit {
  const TabFit({required this.squeezed, required this.tight, required this.slim, required this.grow});

  /// [pc]: My PC's side, which has fewer parts than This Phone's, and fewer still while it's [live].
  factory TabFit.of(BuildContext context, {required bool pc, bool live = false}) {
    final room = clearHeight(context);
    final little = small(context);
    final tight = little || room < (pc ? 620 : 725);
    // a tablet with the height for it: switches of 60, buttons of 88 (Petal, 3247 on the iPad); a low one, a phone's
    final big = onTablet(context) && MediaQuery.sizeOf(context).height >= 1000;
    return TabFit(
      squeezed: little || room < (pc ? 560 : 660),
      tight: tight,
      slim: !tight && !big && !pc && room < 840,
      grow: big
          ? 1.6
          : tight
          ? 0
          : ((room -
                        (live
                            ? 600
                            : pc
                            ? 700
                            : 900)) /
                    190)
                .clamp(0, 2)
                .toDouble(),
    );
  }

  /// The smallest phones and 360 x 640: the warning takes one line too.
  final bool squeezed;

  /// A short phone: smaller parts.
  final bool tight;

  /// Most phones, This Phone's side, which has the most parts.
  final bool slim;

  /// 0 to 2: how much bigger the parts are where there's room.
  final double grow;
}

class _Fit extends InheritedWidget {
  const _Fit({required this.fit, required super.child});
  final TabFit fit;

  static TabFit of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<_Fit>()?.fit ?? TabFit.of(context, pc: false);

  @override
  bool updateShouldNotify(_Fit old) => true;
}

/// An option on the Stream tab: its name and, under it, what it's set to now (Petal's board 8).
class OptionButton extends StatelessWidget {
  const OptionButton({
    super.key,
    required this.icon,
    required this.color,
    required this.title,
    this.value,
    this.on = false,
    this.wide = false,
    required this.onTap,
  });
  final IconData icon;
  final Color color;
  final String title;
  final String? value;

  /// It's on now: [value] in green.
  final bool on;

  /// The title's box, a whole row: a long title ends in "…", "›" says it opens, and it never looks switched off.
  final bool wide;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final fit = _Fit.of(context);
    final tight = fit.tight;
    return Semantics(
      button: true,
      label: value == null ? title : '$title, $value',
      excludeSemantics: true,
      child: Opacity(
        opacity: onTap == null && !wide ? 0.5 : 1,
        child: Material(
          color: Canopy.card,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: Canopy.buttonEdge),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap == null
                ? null
                : () {
                    Buzz.selectionClick();
                    onTap!();
                  },
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: fit.squeezed ? 36 : (tight ? 44 : (fit.slim ? 48 : 56 + 20 * fit.grow)),
              ),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: tight ? 10 : 12, vertical: tight ? 4 : 6),
                child: Row(
                  children: [
                    Icon(icon, color: color, size: tight ? 20 : 22),
                    SizedBox(width: tight ? 8 : 10),
                    Expanded(
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          // short phones: each on one line, shrunk to fit rather than cut (Petal, 3247 round 1)
                          _line(
                            title,
                            !wide && (tight || fit.slim),
                            TextStyle(
                              fontWeight: FontWeight.w800,
                              fontSize: tight ? 14 : 15,
                              height: 1.15,
                              color: Canopy.bright,
                            ),
                          ),
                          if (value != null)
                            _line(
                              value!,
                              tight || fit.slim || wide && onTap == null,
                              TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 12.5,
                                color: on ? Canopy.accent : Canopy.muted,
                              ),
                            ),
                        ],
                      ),
                    ),
                    if (wide && onTap != null) Icon(Icons.chevron_right_rounded, color: Canopy.text),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _line(String words, bool one, TextStyle style) => one
      ? FittedBox(
          fit: BoxFit.scaleDown,
          alignment: AlignmentDirectional.centerStart,
          child: Text(words, maxLines: 1, softWrap: false, style: style),
        )
      : Text(words, maxLines: wide ? 1 : 2, overflow: TextOverflow.ellipsis, style: style);
}
