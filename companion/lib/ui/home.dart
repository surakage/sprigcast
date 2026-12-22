// The five tabs (Petal phone v2, user 2026-12-22): Home, Chat, Deck, Share (Camera and Screen in one tab) and Me (the
// menu, as a page). The top of each tab shows the LIVE timer
// (pink) or a REC pill (pink outline) on every tab, and the connection when it isn't steady.
//
// Wider screens (a Fold or Flip opened wide, a Surface Duo across both screens, tablets, phones turned sideways at
// 600 dp or more) get two panes: the picked tab on the left and Chat always on the right, split at the hinge when
// there is one. Short screens (the Z Flip cover screen) get a slimmer top bar and icon-only tabs.
import 'dart:async';
import 'dart:math' show max;
import 'dart:ui' show DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/foundation.dart' show defaultTargetPlatform, TargetPlatform;
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart';
import '../api/finder.dart';
import '../api/model.dart';
import '../live_card.dart';
import '../log.dart';
import 'camera_tab.dart';
import 'chat_bubble.dart';
import 'chat_tab.dart';
import 'deck_chat.dart' show DeckChatSize, deckChat;
import 'deck_tab.dart';
import 'home_tab.dart';
import 'kit.dart' show SmallButton, small;
import 'me_tab.dart';
import 'tour.dart';
import 'updates_page.dart' show showWhatsNew;
import '../whats_new.dart';
import '../golive/phone_live.dart' show GoSetup, goSetup;
import '../golive/places_page.dart' show pcRuns;
import 'form.dart';
import 'theme.dart';
import '../i18n.dart';

class Home extends StatefulWidget {
  const Home({super.key, required this.model, required this.onForget, this.startTab = 0});
  final CompanionModel model;
  final VoidCallback onForget;
  final int startTab;

  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> with WidgetsBindingObserver {
  late int tab = widget.startTab;
  Timer? tick;

  // index 3 (the old Screen tab) is kept free so saved tab numbers still mean the same tab; Share holds both
  static List<(String, IconData)> get tabs => [
    (t('Home'), Icons.home_rounded),
    (t('Chat'), Icons.chat_bubble_rounded),
    (t('Share'), Icons.cast_rounded),
    (t('Share'), Icons.cast_rounded),
    (t('Deck'), Icons.grid_view_rounded), // shown third, after Chat
    (t('Share'), Icons.cast_rounded), // 5 was the Chat Bot, now a page from Chat and Me
    (t('Me'), Icons.person_rounded),
  ];
  static const order = [0, 1, 4, 2, 6];

  /// What Share sends: the camera or the phone's screen.
  late bool shareScreen = widget.startTab == 3;

  /// The chat bubble over games (Android 14+), fed from chat while it's on.
  late final ChatBubbleFeed bubble;

  @override
  void initState() {
    super.initState();
    bubble = ChatBubbleFeed(widget.model)..start();
    widget.model.addListener(_botSeen);
    liveCard.follow(widget.model);
    tourWanted.addListener(_tour);
    tourHosts++;
    WidgetsBinding.instance.addObserver(this);
    _startTick();
    _welcome();
    _lastExit();
    _openChannel.setMethodCallHandler((call) async {
      if (call.method == 'open') _open('${call.arguments}');
    });
    _openChannel.invokeMethod<String>('wanted').then((t) => _open(t ?? '')).catchError((_) {});
  }

  /// The app closed on its own last time (Android 11+: crash, freeze or low memory): say so once, in the log too, and
  /// offer to send the log to the PC so the fix can be found.
  Future<void> _lastExit() async {
    if (defaultTargetPlatform != TargetPlatform.android) return;
    final exit = await const MethodChannel('sprigcast/device').invokeMethod<Map>('lastExit').catchError((_) => null);
    if (exit == null || !mounted) return;
    final kind = '${exit['kind']}';
    await Future.delayed(const Duration(seconds: 3)); // connected by then, so Send Log knows if the PC takes logs
    if (!mounted) return;
    PhoneLog.add('last time the app closed by itself: $kind ${PhoneLog.clean('${exit['detail'] ?? ''}')}');
    final words = switch (kind) {
      'freeze' => t('The app stopped answering last time and Android closed it.'),
      'memory' => t('Android closed the app last time to free memory.'),
      _ => t('The app closed unexpectedly last time.'),
    };
    final model = widget.model;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 10),
        content: Text(words),
        action: model.features.contains('phone.log')
            ? SnackBarAction(
                label: t('Send Log'),
                onPressed: () async {
                  final said = await model.logs.sendNow();
                  if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(said.words)));
                },
              )
            : null,
      ),
    );
  }

  /// The Bot tab comes and goes with the PC's Chat Bot (chatbot.phone), so the tab bar is built again then.
  bool _hasBot = false;

  void _botSeen() {
    final has = widget.model.chatBot != null;
    if (has != _hasBot && mounted) setState(() => _hasBot = has);
    KeepAwake.want(KeepAwake.live, widget.model.live); // Look > Keep Screen On
  }

  /// Android: the share's notification or the "SprigCast Share" Quick Settings tile opens the Screen tab.
  static const _openChannel = MethodChannel('sprigcast/open');

  void _open(String which) {
    if (which == 'screen' && mounted) {
      setState(() {
        tab = 2;
        shareScreen = true;
      });
    }
  }

  /// Pip's tour is on (over the tabs).
  bool _touring = false;

  void _tour() {
    if (mounted) setState(() => _touring = true);
  }

  /// First time on this phone: Pip's tour (and no What's New on top: it's all new). After an update:
  /// the new notes once.
  Future<void> _welcome() async {
    if (await const FirstRunSeen().unseen()) {
      await const WhatsNewSeen().seen();
      const FirstRunSeen().seen();
      if (mounted) setState(() => _touring = true);
      return;
    }
    if (!await const WhatsNewSeen().unseen() || !mounted) return;
    const WhatsNewSeen().seen();
    showWhatsNew(context);
  }

  // The timer pill only needs a repaint once a second, only while live or recording, and only while the app is in
  // sight: out of sight the tick stops, and the pill catches up on return (it counts from when the stream began).
  void _startTick() {
    tick?.cancel();
    tick = Timer.periodic(Duration(seconds: 1), (_) {
      if (widget.model.live || widget.model.recording) setState(() {});
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _startTick();
      setState(() {});
    } else if (state == AppLifecycleState.hidden || state == AppLifecycleState.paused) {
      tick?.cancel();
      tick = null;
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    tick?.cancel();
    bubble.dispose();
    widget.model.removeListener(_botSeen);
    tourWanted.removeListener(_tour);
    tourHosts--;
    KeepAwake.want(KeepAwake.live, false);
    liveCard.follow(null);
    super.dispose();
  }

  Widget _pill(CompanionModel m) {
    final now = DateTime.now();
    // the PC's count of everyone watching, on every page (user 2026-12-15)
    if (m.live) {
      final time = clock(now.difference(m.liveSince!));
      // small phones: pink already says live, so the page's name keeps its room
      return OnAirPill(label: small(context) ? time : t('LIVE {0}', [time]), filled: true, viewers: m.viewers);
    }
    if (m.recording) {
      return OnAirPill(
        label: m.recordPaused ? t('REC PAUSED') : t('REC {0}', [clock(now.difference(m.recordSince!))]),
        filled: false,
      );
    }
    return SizedBox.shrink();
  }

  /// Something is over the tabs (the tour's dark layer is not: it points at them).
  bool get _covered => false;

  Widget _page(CompanionModel m, int tab, {bool wide = false}) => switch (tab) {
    0 => HomeTab(model: m, shown: !_covered, onChat: wide ? null : () => setState(() => this.tab = 1)),
    1 => KeyedSubtree(
      key: tourKeys['chat'],
      child: ChatTab(model: m),
    ),
    2 || 3 => KeyedSubtree(key: tourKeys['share'], child: _share(m)),
    6 => MeTab(model: m, guided: true),
    _ => KeyedSubtree(
      key: tourKeys['deck'],
      child: DeckTab(model: m),
    ),
  };

  /// Share: one page for the camera, one for the screen, picked like a camera app's modes.
  Widget _share(CompanionModel m) {
    final modes = Row(
      key: const Key('sharePick'),
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        for (final (screen, label) in [(false, t('Camera')), (true, t('Screen'))])
          Semantics(
            button: true,
            selected: shareScreen == screen,
            child: InkWell(
              key: Key(screen ? 'share-screen' : 'share-camera'),
              borderRadius: BorderRadius.circular(999),
              onTap: () {
                Buzz.selectionClick();
                setState(() => shareScreen = screen);
              },
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
                decoration: BoxDecoration(
                  color: shareScreen == screen ? Canopy.pick : Colors.transparent,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  label,
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: 15.5,
                    color: shareScreen == screen ? Canopy.pickText : Canopy.text,
                  ),
                ),
              ),
            ),
          ),
      ],
    );
    return shareScreen
        ? CameraTab(key: const ValueKey('screen'), model: m, screen: true, bubble: bubble, modes: modes)
        : CameraTab(key: const ValueKey('camera'), model: m, modes: modes);
  }

  /// The tabs down the left side, for the sideways Deck.
  Widget _rail(List<int> shown, int at, {bool big = false}) {
    return Container(
      key: tourKeys['nav'],
      width: big ? 92 : 76,
      decoration: BoxDecoration(
        color: Canopy.chrome,
        border: Border(right: BorderSide(color: Canopy.edge)),
      ),
      child: SafeArea(
        right: false,
        top: false,
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 6),
          child: Column(
            children: [
              for (final i in shown)
                Semantics(
                  button: true,
                  selected: i == at,
                  label: tabs[i].$1,
                  excludeSemantics: true,
                  child: GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onTap: () => setState(() => tab = i),
                    child: Container(
                      width: double.infinity,
                      margin: const EdgeInsets.symmetric(vertical: 2),
                      padding: EdgeInsets.symmetric(vertical: big ? 10 : 5),
                      decoration: BoxDecoration(
                        color: i == at ? Canopy.pick : Colors.transparent,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Column(
                        children: [
                          Icon(tabs[i].$2, size: big ? 26 : 20, color: i == at ? Canopy.pickText : Canopy.text),
                          if (big) const SizedBox(height: 3),
                          FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Text(
                              tabs[i].$1,
                              maxLines: 1,
                              style: TextStyle(
                                fontSize: big ? 13 : 11,
                                fontWeight: FontWeight.w800,
                                color: i == at ? Canopy.pickText : Canopy.text,
                              ),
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
    );
  }

  /// The tab bar: under the whole screen on a phone, under the left pane when wide.
  Widget _nav(List<int> shown, int at, bool short) {
    return Container(
      key: tourKeys['nav'],
      decoration: BoxDecoration(
        color: Canopy.chrome,
        border: Border(top: BorderSide(color: Canopy.edge)),
      ),
      // No SafeArea here: its full home-indicator inset (34 pt on Face ID iPhones) left a big gap under the labels.
      // Tab bars sit partly in that inset, like iOS's own; phones without one keep the usual padding.
      child: Builder(
        builder: (context) {
          final inset = MediaQuery.viewPaddingOf(context).bottom;
          final apple = Theme.of(context).platform == TargetPlatform.iOS;
          // iPhone: into the home-indicator inset like iOS's own tab bars. Android: just above the gesture bar.
          final below = inset <= 0 ? (short ? 4.0 : 8.0) : (apple ? max(inset - 18, 6.0) : inset + 4);
          return Padding(
            padding: short ? EdgeInsets.fromLTRB(6, 4, 6, below) : EdgeInsets.fromLTRB(8, 8, 8, below),
            child: Row(
              children: [
                for (final i in shown)
                  Expanded(
                    child: Semantics(
                      button: true,
                      selected: i == at,
                      child: GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTap: () => setState(() => tab = i),
                        child: Container(
                          padding: EdgeInsets.symmetric(vertical: short ? 4 : 6),
                          decoration: BoxDecoration(
                            color: i == at ? Canopy.pick : Colors.transparent,
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                tabs[i].$2,
                                size: short ? 22 : 24,
                                color: i == at ? Canopy.pickText : Canopy.text,
                                semanticLabel: short ? tabs[i].$1 : null,
                              ),
                              if (!short) ...[
                                SizedBox(height: 2),
                                FittedBox(
                                  fit: BoxFit.scaleDown, // a long word (Compartir) gets smaller, never two lines
                                  child: Text(
                                    tabs[i].$1,
                                    maxLines: 1,
                                    style: TextStyle(
                                      fontSize: 13,
                                      fontWeight: FontWeight.w800,
                                      color: i == at ? Canopy.pickText : Canopy.text,
                                    ),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    goForget = widget.onForget; // the Go Live pages' menus forget through Home too
    final media = MediaQuery.of(context);
    final shape = Shape.of(media);
    // the Deck turns the phone sideways and takes the whole width (no Chat pane beside it), unless a hinge splits it
    // a tablet's side rail takes 92 points: Chat gets its own pane only when the tab still has room beside it
    // (iPad 13" Split View big side, 639 wide: rail + one page with a Chat tab). Upright tablets always get one page
    // with a Chat tab (user 2026-12-15 "in portrait make nothing overlap", "Chat side is squeezed" on an iPad
    // upright); turned sideways, Chat sits beside the page.
    final roomBeside =
        !shape.form.tablet || (media.size.width >= Shape.tabletPanesFrom && media.size.width > media.size.height);
    final wide = shape.wide && roomBeside && !(tab == 4 && shape.hinge == null);
    final short = shape.short;
    // Chat has its own pane when wide, so the tabs leave it out.
    final shown = [
      for (final i in order)
        if (!wide || i != 1) i,
    ];
    final at = tab == 3 ? 2 : (shown.contains(tab) ? tab : 0);
    // sideways Deck (Petal deck2): the tabs go down the left so the keys get the height. A tablet always has its
    // tabs down the side (user 2026-12-15: "tablet looks like it was built for that"). Upright screens, a half-open
    // flip included, show one page at a time with Chat as its own tab (user 2026-12-15: "dont do chat like that on
    // portrait better to have its own tab no overlapping").
    final tablet = shape.form.tablet;
    final rail = tablet || (!wide && at == 4 && media.size.width > media.size.height);
    return ListenableBuilder(
      listenable: Listenable.merge([m, if (GoSetup.supported) goSetup]),
      builder: (context, _) {
        // This Phone mode streams on its own and reads chat itself: no PC warning on Home or Chat (user 2026-12-17:
        // "on the road this warning makes no sense"). Deck, Bot and Share still need the PC, so they keep the line.
        final phoneOnly = GoSetup.supported && goSetup.mode == 'phone' && (at == 0 || at == 1 || at == 6);
        final slim = short || small(context);
        // Home and Share have their own top (the bloom, the timer, the places; the picture); every other tab its name in big words
        final header = at == 0 || at == 2
            ? const SizedBox.shrink()
            : Padding(
                padding: EdgeInsets.fromLTRB(slim ? 14 : 18, slim ? 4 : 10, slim ? 10 : 14, slim ? 2 : 6),
                child: Row(
                  children: [
                    Expanded(
                      child: LayoutBuilder(
                        builder: (context, room) => FittedBox(
                          fit: BoxFit.scaleDown,
                          alignment: Alignment.centerLeft,
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                tabs[at].$1,
                                maxLines: 1,
                                style: TextStyle(
                                  fontWeight: FontWeight.w800,
                                  fontSize: slim ? 21 : 26,
                                  color: Canopy.bright,
                                ),
                              ),
                              // the Deck's page name and dots (Petal deck-pages); a tap renames or deletes it
                              if (at == 4)
                                ValueListenableBuilder<DeckTitle?>(
                                  valueListenable: deckTitle,
                                  builder: (context, t, _) => t == null ? const SizedBox.shrink() : _DeckTitle(t),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
                    _pill(m),
                    // the Chat Bot's page, where the PC has it (it was a tab of its own before)
                    if (at == 1 && m.chatBot != null) ...[
                      const SizedBox(width: 8),
                      SmallButton(
                        key: const Key('chatBotButton'),
                        icon: Icons.smart_toy_rounded,
                        iconColor: Canopy.accent,
                        label: 'Bot',
                        onTap: () => openBot(context, m),
                      ),
                    ],
                    // the Deck's chat over the keys, on or off (user 2026-12-17)
                    if (at == 4)
                      ListenableBuilder(
                        listenable: deckChat,
                        builder: (context, _) {
                          final on = deckChat.size != DeckChatSize.off;
                          return IconButton(
                            key: const Key('deckChatButton'),
                            tooltip: on ? t('Hide Chat') : t('Show Chat Over The Deck'),
                            padding: const EdgeInsets.symmetric(horizontal: 4),
                            onPressed: deckChat.flip,
                            icon: HeaderDisc(
                              fill: on ? Canopy.chat.fill : Canopy.button,
                              icon: on ? Icons.chat_bubble_rounded : Icons.chat_bubble_outline_rounded,
                              iconColor: on ? Canopy.chat.ink : Canopy.text,
                            ),
                          );
                        },
                      ),
                  ],
                ),
              );
        final page = Scaffold(
          body: SafeArea(
            bottom: false,
            child: Column(
              children: [
                header,
                if (m.link != Link.connected && !phoneOnly) _LinkBar(m),
                Expanded(
                  child: tablet
                      ? Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            _rail(shown, at, big: true),
                            Expanded(
                              child: wide
                                  ? _TwoPanes(
                                      shape: shape,
                                      left: _page(m, at, wide: wide),
                                      right: _page(m, 1),
                                    )
                                  : _page(m, at, wide: wide),
                            ),
                          ],
                        )
                      : wide
                      ? _TwoPanes(
                          shape: shape,
                          left: Column(
                            children: [
                              Expanded(child: _page(m, at, wide: wide)),
                              _nav(shown, at, short),
                            ],
                          ),
                          right: _page(m, 1),
                        )
                      : rail
                      ? Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            _rail(shown, at),
                            Expanded(child: _page(m, at, wide: wide)),
                          ],
                        )
                      : _page(m, at, wide: wide),
                ),
              ],
            ),
          ),
          bottomNavigationBar: wide || rail ? null : _nav(shown, at, short),
        );
        if (!_touring) return page;
        return Stack(
          children: [
            page,
            Positioned.fill(
              child: Material(
                type: MaterialType.transparency,
                child: Tour(
                  live: m.live,
                  phone: !pcRuns(m),
                  bot: m.chatBot != null,
                  onTab: (i) => setState(() => tab = i),
                  onDone: () => setState(() {
                    _touring = false;
                    tab = 0;
                  }),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

/// How much room the screen gives, and where a hinge or fold splits it.
class Shape {
  const Shape({required this.wide, required this.short, this.hinge, this.form = const FormOf(FormFactor.phone)});
  final bool wide, short;
  final Rect? hinge; // a vertical hinge or fold, in screen points, when it splits left from right

  /// The kind of screen (phone, open foldable, half-open on a table, tablet).
  final FormOf form;

  static const wideFrom = 600.0;
  static const shortUnder = 520.0;

  /// A tablet's width from which the tab and Chat sit side by side next to the rail.
  static const tabletPanesFrom = 720.0;

  static Shape of(MediaQueryData media) {
    final size = media.size;
    Rect? hinge;
    for (final f in media.displayFeatures) {
      final b = f.bounds;
      final splitsSides = b.height >= size.height * 0.9 && b.left > size.width * 0.2 && b.right < size.width * 0.8;
      final real =
          f.type == DisplayFeatureType.hinge || f.state == DisplayFeatureState.postureHalfOpened || b.width > 0;
      if (splitsSides && real) hinge = b;
    }
    return Shape(
      wide: hinge != null || size.width >= wideFrom,
      short: size.height < shortUnder,
      hinge: hinge,
      form: FormOf.of(media),
    );
  }
}

/// Where the streamer dragged the line between the page and Chat (user 2026-12-15: "can that side be resized to be
/// smaller so that chat can have more space?"): the page's share of the width, kept on this device apart for a
/// tablet and for a phone or open foldable; null = the usual split. A double tap on the line puts it back.
class PaneSplit {
  PaneSplit._();
  static const _s = FlutterSecureStorage();
  static final tablet = ValueNotifier<double?>(null);
  static final other = ValueNotifier<double?>(null);

  static Future<void> load() async {
    for (final (key, n) in [('split.tablet', tablet), ('split.other', other)]) {
      final v = double.tryParse(await _s.read(key: key).catchError((_) => null) ?? '');
      if (v != null && v > 0.1 && v < 0.9) n.value = v;
    }
  }

  static void save(bool isTablet) {
    final n = isTablet ? tablet : other;
    final key = isTablet ? 'split.tablet' : 'split.other';
    final v = n.value;
    (v == null ? _s.delete(key: key) : _s.write(key: key, value: v.toStringAsFixed(3))).catchError((_) {});
  }
}

/// The picked tab and Chat side by side. With a hinge, each pane gets its own screen; without, Chat takes about
/// two fifths (never under 300 or over 460 points). On a tablet the page takes 45% (420 to 500 points) and Chat the
/// rest. Without a hinge the line between them drags (the page keeps 380 points, Chat 320).
class _TwoPanes extends StatelessWidget {
  const _TwoPanes({required this.shape, required this.left, required this.right});
  final Shape shape;
  final Widget left, right;

  /// The grip's width: a thin line in the middle, wide enough to catch a finger.
  static const grip = 14.0;

  @override
  Widget build(BuildContext context) {
    final split = shape.form.tablet ? PaneSplit.tablet : PaneSplit.other;
    return ValueListenableBuilder<double?>(
      valueListenable: split,
      builder: (context, picked, _) => LayoutBuilder(
        builder: (context, box) {
          final hinge = shape.hinge;
          final double leftWidth, gap;
          if (hinge != null) {
            leftWidth = hinge.left;
            gap = hinge.width;
          } else {
            final double usual;
            if (shape.form.tablet) {
              // a tablet on its side (user 2026-12-15 iPad: "the chat is still squeezed in landscape and the home is
              // wide when it doesn't have to be that wide"): the page takes 45%, 420 to 500 points, Chat the rest
              usual = (box.maxWidth * 0.45).clamp(420.0, 500.0);
            } else {
              usual = box.maxWidth - (box.maxWidth * 0.4).clamp(300.0, 460.0);
            }
            // the page keeps room for its bloom tiles' badges, Chat for its top row; both grow with bigger text
            final scale = MediaQuery.textScalerOf(context).scale(1).clamp(1.0, 1.3);
            final least = 380 * scale;
            final most = box.maxWidth - grip - 320 * scale;
            final want = picked == null ? usual : picked * box.maxWidth;
            leftWidth = most < least ? usual : want.clamp(least, most);
            gap = grip;
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(width: leftWidth, child: left),
              if (hinge != null)
                Container(width: gap, color: Canopy.chrome)
              else
                _Grip(
                  onDrag: (dx) => split.value = ((leftWidth + dx) / box.maxWidth).clamp(0.1, 0.9),
                  onDone: () => PaneSplit.save(shape.form.tablet),
                  onReset: () {
                    split.value = null;
                    PaneSplit.save(shape.form.tablet);
                  },
                ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Container(
                      padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
                      color: Canopy.chrome,
                      child: Row(
                        children: [
                          Icon(Icons.chat_bubble_rounded, size: 18, color: Canopy.chat.edge),
                          const SizedBox(width: 8),
                          Text(
                            t('Chat'),
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                          ),
                        ],
                      ),
                    ),
                    Expanded(child: right),
                  ],
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

/// The line between the page and Chat: drag it, double tap it to put it back; screen readers move it by steps.
class _Grip extends StatelessWidget {
  const _Grip({required this.onDrag, required this.onDone, required this.onReset});
  final void Function(double dx) onDrag;
  final VoidCallback onDone, onReset;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: t('Resize Chat'),
      hint: t('Drag, or double tap to reset'),
      onIncrease: () {
        onDrag(-40);
        onDone();
      },
      onDecrease: () {
        onDrag(40);
        onDone();
      },
      child: MouseRegion(
        cursor: SystemMouseCursors.resizeColumn,
        child: GestureDetector(
          key: const Key('paneGrip'),
          behavior: HitTestBehavior.opaque,
          onHorizontalDragUpdate: (d) => onDrag(d.delta.dx),
          onHorizontalDragEnd: (_) => onDone(),
          onDoubleTap: onReset,
          child: SizedBox(
            width: _TwoPanes.grip,
            child: Stack(
              alignment: Alignment.center,
              children: [
                Center(child: Container(width: 1, color: Canopy.edge)),
                Container(
                  width: 6,
                  height: 44,
                  decoration: BoxDecoration(color: Canopy.muted, borderRadius: BorderRadius.circular(3)),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _LinkBar extends StatelessWidget {
  const _LinkBar(this.model);
  final CompanionModel model;

  static String _cantReach(CompanionModel m) => switch (m.client.why) {
    Why.blocked => t(
      'Local Network is off for this app, so your iPhone keeps it from SprigCast. Tap to open Settings.',
    ),
    Why.elsewhere => t("This phone is on a different network than SprigCast. It reconnects when you're back."),
    // the first tries: SprigCast restarting or a short Wi-Fi drop, nothing to do yet
    _ when m.pcClosed =>
      m.client.misses < 3
          ? t('Reconnecting to SprigCast…')
          : t('Open SprigCast on your PC. This phone reconnects by itself.'),
    _ => t("Can't reach SprigCast. Trying again… (same Wi-Fi? SprigCast open?)"),
  };

  @override
  Widget build(BuildContext context) {
    final link = model.link;
    final text = switch (link) {
      Link.connecting => t('Connecting to SprigCast…'),
      Link.reconnecting => _cantReach(model),
      Link.needsWifi => t('PC link needs Wi-Fi. It reconnects when this phone is back on the same Wi-Fi as SprigCast.'),
      _ => t('Not paired'),
    };
    // off Wi-Fi nothing is wrong, so the line is calm: quieter words, a Wi-Fi icon, no bright warning text
    final elsewhere = link == Link.reconnecting && model.client.why == Why.elsewhere;
    final calm = link == Link.needsWifi || elsewhere;
    final bar = Container(
      key: const Key('linkBar'),
      width: double.infinity,
      color: calm ? Canopy.chrome : Canopy.selectSoft,
      padding: EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Row(
        children: [
          if (calm) ...[Icon(Icons.wifi_off_rounded, size: 18, color: Canopy.muted), const SizedBox(width: 10)],
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                color: calm ? Canopy.muted : Canopy.bright,
                fontWeight: calm ? FontWeight.w600 : FontWeight.w700,
                fontSize: 14.5,
              ),
            ),
          ),
        ],
      ),
    );
    if (link != Link.reconnecting || model.client.why != Why.blocked) return bar;
    return GestureDetector(onTap: PcFinder.openSettings, child: bar);
  }
}

class _DeckTitle extends StatelessWidget {
  const _DeckTitle(this.t);
  final DeckTitle t;

  @override
  Widget build(BuildContext context) => GestureDetector(
    behavior: HitTestBehavior.opaque,
    onTap: t.onTap,
    child: Padding(
      padding: const EdgeInsets.only(left: 14),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            t.text,
            style: TextStyle(color: Canopy.muted, fontSize: 16, fontWeight: FontWeight.w800),
          ),
          const SizedBox(width: 10),
          for (var i = 0; i < t.dots; i++)
            Container(
              margin: const EdgeInsets.symmetric(horizontal: 2.5),
              width: i == t.at ? 20 : 7,
              height: 7,
              decoration: BoxDecoration(
                color: i == t.at ? Canopy.pick : Canopy.edge,
                borderRadius: BorderRadius.circular(4),
              ),
            ),
        ],
      ),
    ),
  );
}
