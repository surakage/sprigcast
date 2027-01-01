// Go Live (Petal phone v2): one sheet from the bottom with the places, the title, a few quick picks and Hold To Go
// Live On N. My PC: SprigCast there starts the stream. This Phone Only: the phone streams by itself. Anything worth
// fixing first (slow upload, a hot phone, SprigCast's own Stream Doctor) shows as one line with its fix.
import 'package:flutter/services.dart' show DeviceOrientation, SystemChrome;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError, Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/form.dart' show tabletScreen, thisDevice;
import '../ui/kit.dart';
import '../ui/me_tab.dart' show showStreamFrom;
import '../ui/theme.dart';
import 'cards_page.dart';
import 'live_screens.dart' show LiveScreen, saverName, showScreenWarning;
import 'net_check.dart';
import 'own_chat.dart';
import 'phone_details.dart';
import 'phone_live.dart';
import 'picture.dart';
import 'place_sheets.dart';
import 'places_page.dart';
import 'setup.dart' show cardName, showKeySheet;
import 'titles.dart';

/// Hide pop-ups while the phone's screen is on stream (Android).
class HidePopups {
  static const _key = 'screen.hidePopups';
  static final on = ValueNotifier(false);

  static Future<void> load() async =>
      on.value = await const FlutterSecureStorage().read(key: _key).catchError((_) => null) == 'on';

  static void set(bool v) {
    on.value = v;
    const FlutterSecureStorage().write(key: _key, value: v ? 'on' : 'off').catchError((_) {});
  }
}

const anyWay = [DeviceOrientation.portraitUp, DeviceOrientation.landscapeLeft, DeviceOrientation.landscapeRight];

/// Starts the phone's own stream and opens its live screen in place of the page on top. Answers why it couldn't, or
/// null when it's on its way.
Future<String?> goLiveOnPhone(BuildContext context, {GoSetup? setup, PhoneLive? live, CompanionModel? model}) async {
  final s = setup ?? goSetup, l = live ?? phoneLive;
  final nav = Navigator.of(context), whole = Navigator.of(context, rootNavigator: true);
  final screen = !GoSetup.camerasOnly(s.source);
  final missing = await l.allow(s.source);
  if (missing != null) return missing;
  if (!context.mounted) return null;
  if (screen && !s.screenWarned && (!await showScreenWarning(context, s) || !context.mounted)) return '';
  // user 2026-12-10: every stream is one landscape box, whichever way the phone is held; the picture fits inside it
  // (soft blurred sides) and Camera follows turns, so the whole picture is always on stream
  try {
    await l.start(s, upright: false, hidePopups: HidePopups.on.value && screen);
  } catch (e) {
    return '$e';
  }
  // a phone stream reads its own chat (user 2026-12-10); a PC stream's chat comes over the link instead
  final details = PhoneDetails(s);
  ownChat
    ..clear()
    ..twitchCount = details.twitchViewers
    ..start(s.chatToRead, youtube: details.youtubeChatToken);
  model?.checkChatNow(); // the PC's chat finds the phone's stream now, not in a minute or three
  // iPhone Screen turns freely: iOS's own Start Broadcast sheet is still up and a landscape lock squeezed it into a
  // thin strip (Hawthorn 2026-12-11); the stream is one landscape box either way
  SystemChrome.setPreferredOrientations(!screen || GoSetup.iPhone ? anyWay : const [DeviceOrientation.landscapeLeft]);
  if (!nav.mounted) return null;
  final page = MaterialPageRoute<void>(
    builder: (_) => LiveScreen(live: l, setup: s, model: model),
  );
  // from one side of an open fold: the live screen takes both
  if (nav != whole) {
    nav.pop();
    whole.push(page);
    return null;
  }
  nav.pushReplacement(page);
  return null;
}

Future<void> showGoLive(BuildContext context, CompanionModel? model, {String? problem}) {
  goSetup.only = null; // a hand-off's places only
  if (pcRuns(model)) {
    pcPlaces.load(model!);
  } else {
    netCheck.run();
  }
  return showKitSheet<void>(context, (_) => GoLiveSheet(model: model, problem: problem));
}

class GoLiveSheet extends StatefulWidget {
  const GoLiveSheet({super.key, this.model, this.problem, this.live, this.status});
  final CompanionModel? model;
  final PhoneLive? live;

  /// Why the last try didn't go live.
  final String? problem;

  /// Tests: the phone's battery and heat, instead of asking.
  final PhoneStatus? status;

  @override
  State<GoLiveSheet> createState() => _GoLiveSheetState();
}

class _GoLiveSheetState extends State<GoLiveSheet> {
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

  @override
  void initState() {
    super.initState();
    HidePopups.load();
    goSetup.addListener(_changed);
    pcPlaces.addListener(_changed);
    if (pc && m!.link != Link.connected) m!.addListener(_connected);
    titles.load(titlePlaces(m));
    if (status == null) {
      live.status().then((s) {
        if (mounted) setState(() => status = s);
      }, onError: (_) {});
    }
  }

  /// Opened before the PC answered: its places and titles come in once it does.
  void _connected() {
    if (!mounted || m!.link != Link.connected) return;
    m!.removeListener(_connected);
    titles.dispose();
    titles = titlesFor(m);
    pcPlaces.load(m!);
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
    goSetup.removeListener(_changed);
    pcPlaces.removeListener(_changed);
    m?.removeListener(_connected);
    titles.dispose();
    super.dispose();
  }

  Future<void> _go({bool force = false}) async {
    if (busy) return;
    setState(() {
      busy = true;
      problem = null;
    });
    PhoneLog.add('go live: held (${pc ? 'my PC' : 'this phone, ${goSetup.source}'})');
    if (pc) {
      try {
        // (the sheet's button is a hold: from anywhere the PC needs to hear that)
        await m!.client.ask('stream.start', {if (force) 'force': true}, true);
        if (record && !m!.recording) {
          await m!.client.ask('record.start', {'force': true}).catchError((Object _) => <String, dynamic>{});
        }
        if (mounted) return Navigator.pop(context);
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
      final why = await goLiveOnPhone(context, live: widget.live, model: m);
      if (mounted) setState(() => problem = why == '' ? null : why);
    }
    if (mounted) setState(() => busy = false);
  }

  /// The one thing most worth fixing first, if any: title, line, the quick fix's word and what it does.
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
    if (up != null && up < need) {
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
      if (s.heatC >= 40) {
        return (
          Icons.device_thermostat_rounded,
          tabletScreen()
              ? (s.heatC >= 43 ? t('Your Tablet Is Hot') : t('Your Tablet Is Warm'))
              : (s.heatC >= 43 ? t('Your Phone Is Hot') : t('Your Phone Is Warm')),
          goSetup.longStream ? t('Long Stream is on, so it eases off sooner.') : t('Long Stream keeps it cooler.'),
          goSetup.longStream ? t('Picture') : t('Turn On'),
          () => goSetup.longStream ? showPictureSheet(context) : goSetup.setLongStream(true),
        );
      }
      if (s.saver || (!s.charging && s.battery >= 0 && s.battery < 30)) {
        return (
          Icons.battery_alert_rounded,
          s.saver ? t('{0} Is On', [saverName]) : t('Battery At {0}%', [s.battery]),
          s.saver ? t('It lowers your picture.') : t('Plug in for a longer stream.'),
          t('Lighter'),
          () => showPictureSheet(context),
        );
      }
    }
    return null;
  }

  Widget _warn((IconData, String, String, String, VoidCallback) w) => Bleed(
    child: Container(
      key: const Key('goWarning'),
      padding: EdgeInsets.symmetric(horizontal: small(context) ? 14 : 18, vertical: 8),
      decoration: BoxDecoration(
        color: Color.alphaBlend(Canopy.warn.withValues(alpha: 0.16), Canopy.section),
        border: Border.symmetric(horizontal: BorderSide(color: Canopy.edge)),
      ),
      child: Row(
        children: [
          KitTile(w.$1, Canopy.standBy, size: small(context) ? 30 : 36),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  w.$2,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: Canopy.bright),
                ),
                Text(
                  w.$3,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: Canopy.text),
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          SmallButton(key: const Key('goFix'), label: w.$4, job: Canopy.apply, onTap: w.$5),
        ],
      ),
    ),
  );

  Widget _tile({
    required Key key,
    required String place,
    required String name,
    required bool has,
    required bool on,
    required VoidCallback? onTap,
    VoidCallback? onHold,
  }) {
    final size = small(context) ? 46.0 : 56.0;
    return Semantics(
      button: true,
      toggled: has ? on : null,
      label: has ? name : t('{0}, Sign In', [name]),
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
        child: SizedBox(
          width: 74,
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
                          border: Border.all(color: on ? Canopy.save.fill : Canopy.buttonEdge, width: on ? 2 : 1),
                        ),
                        child: Opacity(
                          opacity: has && !on ? 0.5 : 1,
                          child: PlaceLogo(place, size: size * 0.58),
                        ),
                      ),
                    ),
                    if (on || !has)
                      Positioned(
                        right: 0,
                        top: 0,
                        child: Container(
                          width: 21,
                          height: 21,
                          decoration: BoxDecoration(
                            color: on ? Canopy.save.fill : Canopy.add,
                            shape: BoxShape.circle,
                            border: Border.all(color: Canopy.panel, width: 2),
                          ),
                          child: Icon(
                            on ? Icons.check_rounded : Icons.add_rounded,
                            size: 14,
                            color: on ? Canopy.save.ink : Colors.white,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 4),
              Text(
                name,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: on ? Canopy.bright : Canopy.muted),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Up to four places share one row; more wrap.
  Widget _row(List<Widget> tiles) => tiles.length <= 4
      ? Row(children: [for (final tile in tiles) Expanded(child: tile)])
      : Wrap(spacing: 8, runSpacing: 8, children: tiles);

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
          for (final p in [...goPlaces, ownPlace])
            _tile(
              key: Key('go-${p.id}'),
              place: p.id,
              name: p.id == ownPlace.id && !goSetup.keys.containsKey(p.id) ? t('My Own') : p.name,
              has: goSetup.keys.containsKey(p.id),
              on: goSetup.keys.containsKey(p.id) && goSetup.on.contains(p.id),
              onTap: () => goSetup.keys.containsKey(p.id)
                  ? goSetup.setOn(p.id, !goSetup.on.contains(p.id))
                  : p.id == ownPlace.id
                  ? showOwnSheet(context, goSetup)
                  : showKeySheet(context, goSetup, p.id),
              onHold: () => p.id == ownPlace.id
                  ? showOwnSheet(context, goSetup)
                  : goSetup.keys.containsKey(p.id)
                  ? showPlaceSheet(context, goSetup, p.id, titles)
                  : showKeySheet(context, goSetup, p.id),
            ),
        ];

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([titles, netCheck, live, HidePopups.on, ?m]),
    builder: (context, _) {
      final where = titlePlaces(m);
      final count = pc ? pcPlaces.list.where((p) => p.on).length : goSetup.picked.length;
      final warning = _warning(context);
      final title = titles.anyTitle(where);
      final sub = [
        if (titles.anyCategory(where).isNotEmpty) titles.anyCategory(where),
        if (where.length > 1) goSetup.sameTitle ? t('Same On All') : t('Different On Each'),
      ].join(' · ');
      final ready = pc ? m!.link == Link.connected && !m!.live : !live.live;
      final going = busy || live.starting;
      return KitSheet(
        title: t('Go Live'),
        head: SmallButton(
          key: const Key('goFrom'),
          flat: true,
          label: pc ? t('My PC') : thisDevice(),
          icon: Icons.expand_more_rounded,
          iconAfter: true,
          onTap: () => showStreamFrom(context, m),
        ),
        bottom: HoldButton(
          key: const Key('goHold'),
          label: going
              ? t('Starting…')
              : count == 0
              ? t('Pick A Place First')
              : count == 1
              ? t('Hold To Go Live')
              : t('Hold To Go Live On {0}', [count]),
          job: Canopy.save,
          onHeld: ready && !going && count > 0 ? _go : null,
        ),
        children: [
          if (!pc)
            Picks<String>(
              key: const Key('goSource'),
              items: [
                ('camera', t('Camera')),
                ('screen', t('Screen')),
                if (GoSetup.bothAllowed) ('both', t('Both')),
                if (GoSetup.twoCameras) ('cameras', t('Two Cams')),
              ],
              value: goSetup.source,
              onPick: goSetup.setSource,
            ),
          if (pc && pcPlaces.list.isEmpty)
            Text(
              pcPlaces.loaded
                  ? t('Add Twitch, YouTube or Kick in SprigCast on your PC and they show here.')
                  : m!.link == Link.connected
                  ? t('Reading…')
                  : t("Your PC isn't connected. Tap My PC to stream from this phone instead."),
              style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: 15),
            )
          else
            _row(_tiles()),
          if (where.isNotEmpty)
            ListCard(
              children: [
                KitRow(
                  key: const Key('goTitle'),
                  title: title.isNotEmpty
                      ? title
                      : titles.loading
                      ? t('Reading…')
                      : t('Add A Title'),
                  sub: sub.isEmpty ? null : sub,
                  keepSub: true,
                  onTap: titles.loading
                      ? null
                      : () => goSetup.sameTitle
                            ? showTitleSheet(context, titles, where)
                            : openPage(context, PlacesPage(model: m)),
                ),
              ],
            ),
          Row(
            children: [
              for (final (i, c) in _chips(context).indexed) ...[
                if (i > 0) const SizedBox(width: 8),
                Expanded(child: c),
              ],
            ],
          ),
          // iPhone: its broadcast sheet starts with the Microphone off, so a Screen stream would go out silent
          if (!pc && GoSetup.iPhone && goSetup.source == 'screen')
            ListCard(
              children: [
                KitRow(
                  key: const Key('goMic'),
                  leading: KitTile(Icons.mic_rounded, Canopy.save.edge, size: small(context) ? 30 : 36),
                  title: t('Microphone'),
                  sub: t('Turn it on in the next pop-up'),
                  keepSub: true,
                ),
              ],
            ),
          if (warning != null) _warn(warning),
          if (problem != null)
            Text(
              problem!,
              key: const Key('goProblem'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.warn, fontSize: 14.5, fontWeight: FontWeight.w800),
            ),
        ],
      );
    },
  );

  List<Widget> _chips(BuildContext context) => pc
      ? [
          SmallButton(
            key: const Key('goPlaces'),
            flat: true,
            icon: Icons.sensors_rounded,
            iconColor: Canopy.add,
            label: t('Places'),
            onTap: () => openPage(context, PlacesPage(model: m)),
          ),
          SmallButton(
            key: const Key('goRecord'),
            flat: true,
            icon: record || m!.recording ? Icons.fiber_manual_record_rounded : Icons.radio_button_unchecked_rounded,
            iconColor: const Color(0xFFE5343E),
            label: record || m!.recording ? t('Record On') : t('Record Off'),
            onTap: m!.recording
                ? null
                : () {
                    Buzz.selectionClick();
                    setState(() => record = !record);
                  },
          ),
        ]
      : [
          SmallButton(
            key: const Key('goPicture'),
            flat: true,
            icon: Icons.high_quality_rounded,
            iconColor: Canopy.menu,
            label: pictureWords(goSetup.quality),
            onTap: () => showPictureSheet(context),
          ),
          SmallButton(
            key: const Key('goCard'),
            flat: true,
            icon: Icons.image_rounded,
            iconColor: Canopy.standBy,
            label: cardName(goSetup.standBy.style),
            onTap: () => openPage(context, const CardsPage()),
          ),
          if (!GoSetup.camerasOnly(goSetup.source) && !GoSetup.iPhone)
            SmallButton(
              key: const Key('goPopups'),
              flat: true,
              icon: HidePopups.on.value ? Icons.notifications_off_rounded : Icons.notifications_rounded,
              iconColor: Canopy.details,
              label: HidePopups.on.value ? t('Pop-ups Off') : t('Pop-ups On'),
              onTap: () {
                Buzz.selectionClick();
                HidePopups.set(!HidePopups.on.value);
              },
            ),
        ];
}

/// Slow Upload: what the phone has against what the places need, and three ways out.
Future<void> showSlowUpload(BuildContext context, GoSetup setup, {VoidCallback? onGo, NetCheck? net}) {
  final n = net ?? netCheck;
  return showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: Listenable.merge([setup, n]),
      builder: (context, _) {
        final up = n.mbps ?? 0;
        final places = setup.picked;
        final need = needsMbps(goQuality(setup.quality).kbps, places.length);
        final best = bestFor(up, places.length, n.network);
        final fewer = places.length > 1 ? places.last : null;
        final fine = up >= need;
        void done() => Navigator.pop(context);
        return KitSheet(
          leading: const KitTile(Icons.hourglass_bottom_rounded, Canopy.standBy),
          title: fine ? t('Your Upload Fits Now') : t('Slow Upload'),
          closeLabel: t('Close'),
          bottom: fine || onGo == null
              ? null
              : TextButton(
                  key: const Key('goAnyway'),
                  onPressed: () {
                    done();
                    onGo();
                  },
                  child: Text(
                    t('Go Live Anyway'),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.text),
                  ),
                ),
          children: [
            ListCard(
              children: [
                Padding(
                  padding: EdgeInsets.symmetric(horizontal: small(context) ? 14 : 18, vertical: 14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      // side by side, or what's needed on its own line where both don't fit
                      Wrap(
                        alignment: WrapAlignment.spaceBetween,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        spacing: 12,
                        runSpacing: 2,
                        children: [
                          Text(
                            n.running ? t('Testing…') : t('You have {0} Mbps', [decimal(up, up >= 10 ? 0 : 1)]),
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                          ),
                          Text(
                            places.length == 1
                                ? t('1 place needs {0}', ['$need Mbps'])
                                : t('{0} places need {1}', [places.length, '$need Mbps']),
                            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(6),
                        child: LinearProgressIndicator(
                          value: n.running ? null : (up / need).clamp(0, 1),
                          minHeight: 11,
                          color: fine ? Canopy.save.fill : Canopy.warn,
                          backgroundColor: Canopy.chrome,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        fine ? t("You're good to go.") : t('Viewers may see stutters unless you pick a fix.'),
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            Group(
              label: t('Pick A Fix'),
              keep: true,
              child: ListCard(
                children: [
                  if (!fine && best.quality.kbps < goQuality(setup.quality).kbps)
                    KitRow(
                      key: const Key('fixLighter'),
                      title: t('Go Lighter'),
                      sub: best.fits
                          ? t('{0} at {1} fps · fits your upload', [best.quality.label, best.quality.fps])
                          : t('{0} at {1} fps · the lightest there is', [best.quality.label, best.quality.fps]),
                      keepSub: true,
                      trailing: SmallButton(
                        label: t('Use'),
                        job: Canopy.save,
                        onTap: () => setup.setQuality(best.quality.id),
                      ),
                    ),
                  if (!fine && fewer != null)
                    KitRow(
                      key: const Key('fixFewer'),
                      title: t('Skip {0} This Time', [fewer.name]),
                      sub: t('One place less to send to'),
                      trailing: SmallButton(label: t('Use'), onTap: () => setup.setOn(fewer.id, false)),
                    ),
                  KitRow(
                    key: const Key('fixTest'),
                    title: n.running ? t('Testing…') : t('Test Again'),
                    sub: t('Takes a few seconds and sends 3 MB'),
                    onTap: n.running ? null : () => n.run(force: true),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    ),
  );
}

/// SprigCast's own warnings before a stream or a recording, with a quiet way to go ahead.
Future<void> showWarnings(BuildContext context, String title, List<String> warnings, VoidCallback onGo) =>
    showKitSheet<void>(
      context,
      (context) => KitSheet(
        leading: const KitTile(Icons.healing_rounded, Canopy.standBy),
        title: title,
        closeLabel: t('Close'),
        bottom: BigButton(
          key: const Key('warningsGo'),
          label: t('Go Ahead Anyway'),
          onTap: () {
            Navigator.pop(context);
            onGo();
          },
        ),
        children: [
          ListCard(
            children: [
              for (final w in warnings)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                  child: Text(
                    w,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, height: 1.35, color: Canopy.text),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
