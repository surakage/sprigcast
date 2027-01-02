// The five tabs (Petal phone v2, user 2026-12-22): Home, Chat, Deck, Share (Camera and Screen in one tab) and Me (the
// menu, as a page). The top of each tab shows the LIVE timer
// (pink) or a REC pill (pink outline) on every tab, and the connection when it isn't steady.
//
// Wider screens get two sides, each a phone screen of its own (Petal, approved by the user 2026-12-22): the picked tab
// with Chat beside it, or Me with its picked page. Tablets have their tabs down the left and no Chat tab, since Chat
// never leaves; open folds keep the phone's bottom bar and are split at the hinge when there is one. Short screens (the Z Flip cover screen) get a slimmer top bar and icon-only tabs.
import 'dart:async';
import 'dart:ui' show DisplayFeatureState, DisplayFeatureType;

import 'package:flutter/foundation.dart' show defaultTargetPlatform, TargetPlatform;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart';
import '../api/finder.dart';
import '../api/model.dart';
import '../live_card.dart';
import '../log.dart';
import 'chat_bubble.dart';
import 'chat_tab.dart';
import 'deck_chat.dart' show DeckChatSize, deckChat;
import 'deck_tab.dart';
import 'home_tab.dart';
import 'kit.dart' show headHigh, SmallButton, small;
import 'me_tab.dart';
import 'panes.dart';
import 'tab_bar.dart';
import 'tour.dart';
import 'updates_page.dart' show showWhatsNew;
import '../whats_new.dart';
import '../golive/phone_live.dart' show GoSetup, goSetup, phoneLive;
import '../golive/places_page.dart' show pcRuns;
import '../golive/stream_tab.dart';
import 'share_page.dart';
import 'form.dart';
import 'away_ui.dart' show AwayBar;
import 'anywhere_ui.dart';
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

  // index 3 (the old Screen tab) is kept free so saved tab numbers still mean the same tab; Stream holds it
  static List<(String, IconData)> get tabs => [
    (t('Home'), Icons.home_rounded),
    (t('Chat'), Icons.chat_bubble_rounded),
    (t('Stream'), Icons.sensors_rounded), // the Stream tab took Share's place (Petal's layout 1, user 2027-01-01)
    (t('Stream'), Icons.sensors_rounded),
    (t('Deck'), Icons.grid_view_rounded), // shown third, after Chat
    (t('Stream'), Icons.sensors_rounded), // 5 was the Chat Bot, now a page from Chat
    (t('Me'), Icons.person_rounded),
  ];
  static const order = [0, 1, 4, 2, 6];

  /// A tablet's: Chat is always beside them.
  static const tabletOrder = [0, 4, 2, 6];

  /// Why the last Go Live didn't start, said on the Stream tab.
  String? _problem;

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
    _welcome();
    _lastExit();
    openStreamTab = _toStream;
    openShare = (context) => openSharePage(context, widget.model, bubble);
    if (widget.startTab == 3) WidgetsBinding.instance.addPostFrameCallback((_) => _open('screen'));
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
    // never over a live: its controls sit where the note shows (user's S26, 2027-01-02: it covered Smooth Skin)
    if (phoneLive.live || phoneLive.starting) return;
    final model = widget.model;
    final note = ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 10),
        persist: false, // (Flutter keeps one with a button up until it's tapped)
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
    void live() {
      if (!mounted) return phoneLive.removeListener(live);
      if (phoneLive.live || phoneLive.starting) note.close();
    }

    phoneLive.addListener(live);
    await note.closed;
    phoneLive.removeListener(live);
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
      setState(() => tab = 2);
      openSharePage(context, widget.model, bubble, screen: true);
    }
  }

  /// Go Live and the places from anywhere in the app open the Stream tab.
  void _toStream({String? problem}) {
    if (mounted) {
      setState(() {
        tab = 2;
        _problem = problem;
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

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) setState(() {});
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    bubble.dispose();
    widget.model.removeListener(_botSeen);
    tourWanted.removeListener(_tour);
    tourHosts--;
    if (openStreamTab == _toStream) openStreamTab = null;
    openShare = null;
    KeepAwake.want(KeepAwake.live, false);
    liveCard.leave(widget.model);
    super.dispose();
  }

  /// The clock at the top, drawn again each second by itself (not the whole page with it).
  // (PC Offline: the last live time isn't live any more, so no counting pill)
  Widget _pill(CompanionModel m, {bool brief = false}) =>
      (m.live || m.recording) && !m.pcUnsure && !AnywhereStatePage.showsFor(m)
      ? Ticking(build: () => _clock(m, brief))
      : const SizedBox.shrink();

  Widget _clock(CompanionModel m, bool brief) {
    final now = DateTime.now();
    // the PC's count of everyone watching, on every page (user 2026-12-15)
    if (m.live) {
      final time = clock(now.difference(m.liveSince!));
      // small phones: pink already says live, so the page's name keeps its room
      return OnAirPill(label: brief || small(context) ? time : t('LIVE {0}', [time]), filled: true, viewers: m.viewers);
    }
    if (m.recording) {
      return OnAirPill(
        label: m.recordPaused
            ? t('REC PAUSED')
            : brief || small(context)
            ? clock(now.difference(m.recordSince!)) // as LIVE: the page's name keeps its room
            : t('REC {0}', [clock(now.difference(m.recordSince!))]),
        filled: false,
      );
    }
    return SizedBox.shrink();
  }

  /// Something is over the tabs (the tour's dark layer is not: it points at them).
  bool get _covered => false;

  Widget _page(CompanionModel m, int tab, {bool beside = false, bool tablet = false}) => switch (tab) {
    0 => HomeTab(
      model: m,
      awayBar: !beside,
      shown: !_covered,
      onChat: beside ? null : () => setState(() => this.tab = 1),
      tablet: tablet,
    ),
    1 => KeyedSubtree(
      key: tourKeys['chat'],
      child: ChatTab(model: m),
    ),
    2 || 3 => KeyedSubtree(
      key: tourKeys['share'],
      child: StreamTab(model: m, problem: _problem, guided: false),
    ),
    6 => MeTab(model: m, guided: true),
    // PC Offline and Switched Off: the Deck says so too, under its own title (Petal), instead of keys that can't work
    _ when AnywhereStatePage.showsFor(m) => AnywhereStatePage(model: m, title: false),
    _ => KeyedSubtree(
      key: tourKeys['deck'],
      child: DeckTab(model: m, chat: !beside),
    ),
  };

  List<TabItem> _items(List<int> shown) => [for (final i in shown) (i, tabs[i].$1, tabs[i].$2)];

  Widget _rail(List<int> shown, int at, {bool big = false}) => TabRail(
    key: big ? null : tourKeys['nav'],
    keys: {if (big) 6: tourKeys['nav']!},
    tabs: _items(shown),
    dots: {if (widget.model.sharing) 2},
    at: at,
    big: big,
    onPick: (i) => setState(() => tab = i),
  );

  Widget _nav(List<int> shown, int at, bool short) => BottomTabs(
    key: tourKeys['nav'],
    dots: {if (widget.model.sharing) 2},
    tabs: _items(shown),
    at: at,
    short: short,
    onPick: (i) => setState(() => tab = i),
  );

  /// The top of a tab: its name in big words, the time while live, and its own buttons.
  Widget _head(
    BuildContext context,
    CompanionModel m,
    int at, {
    bool short = false,
    bool pill = true,
    bool beside = false,
  }) {
    final slim = short || small(context);
    // Home has its own top (the bloom, the timer, the places); every other tab its name in big words
    return at == 0
        ? const SizedBox.shrink()
        : Container(
            constraints: headHigh(context),
            padding: EdgeInsets.fromLTRB(slim ? 14 : 18, slim ? 4 : 10, slim ? 10 : 14, slim ? 4 : 10),
            decoration: BoxDecoration(
              border: Border(bottom: BorderSide(color: Canopy.edge)),
            ),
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
                          // linked from outside the home: the globe "Anywhere" above the Deck's and Chat's title, as on Home
                          // (Chat beside a page leaves it to that page)
                          if ((at == 4 || (at == 1 && !beside)) && m.viaAnywhere)
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                AnywhereMark(size: slim ? 12.5 : 14),
                                Text(
                                  tabs[at].$1,
                                  maxLines: 1,
                                  style: TextStyle(
                                    fontWeight: FontWeight.w800,
                                    fontSize: slim ? 20 : 26,
                                    height: 1.15,
                                    color: Canopy.bright,
                                  ),
                                ),
                              ],
                            )
                          else
                            Text(
                              tabs[at].$1,
                              maxLines: 1,
                              style: TextStyle(
                                fontWeight: FontWeight.w800,
                                fontSize: slim ? 21 : 26,
                                color: Canopy.bright,
                              ),
                            ),
                          // the Deck's page name and dots (Petal deck-pages); a tap renames or deletes it. From
                          // anywhere on a narrow phone, the dots alone, so nothing shrinks
                          if (at == 4)
                            ValueListenableBuilder<DeckTitle?>(
                              valueListenable: deckTitle,
                              builder: (context, t, _) => t == null
                                  ? const SizedBox.shrink()
                                  : _DeckTitle(t, name: !(m.viaAnywhere && room.maxWidth < 240)),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
                // the Deck's page name and dots sit in front of it: where they'd touch, only the time
                if (pill) ...[
                  if (at == 4 && (m.live || m.recording)) const SizedBox(width: 10),
                  _pill(
                    m,
                    brief: at == 4 && MediaQuery.sizeOf(context).width - MediaQuery.paddingOf(context).horizontal < 400,
                  ),
                ],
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
                // Chat's gear: Chat Look, Read Chat Aloud, Critter Catch (Petal's layout 1)
                if (at == 1)
                  IconButton(
                    key: const Key('chatGear'),
                    tooltip: t('Chat Settings'),
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    onPressed: () => showChatMore(context, m),
                    icon: HeaderDisc(fill: Canopy.button, icon: Icons.settings_rounded, iconColor: Canopy.text),
                  ),
                // the Deck's chat over the keys, on or off (user 2026-12-17)
                if (at == 4 && !beside)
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
  }

  // Two sides: tablets, open folds and iPhone Duo (Petal, approved by the user 2026-12-22) ---------------------------

  /// The page beside Me, and how many were shown (each gets a fresh side).
  Widget? _beside;
  int _shown = 0;

  /// One side with a tab in it. [pill]: the time while live shows on it.
  Widget _side(CompanionModel m, int at, {bool pill = true, bool bar = false, bool tablet = false}) => Pane(
    name: 'tab-$at',
    child: Builder(
      builder: (context) => Scaffold(
        body: Column(
          children: [
            _head(context, m, at, pill: pill, beside: true),
            if (bar) _LinkBar(m),
            Expanded(child: _page(m, at, beside: true, tablet: tablet)),
          ],
        ),
      ),
    ),
  );

  /// Home, Deck and Share have Chat beside them; Me has the page picked in it. An open fold's Chat tab is Chat over
  /// both sides; a tablet has no Chat tab.
  Widget _twoSides(CompanionModel m, Shape shape, int at, {required bool bar}) {
    final tablet = shape.form.tablet;
    final beside = _beside ?? MyPcPage(model: m);
    final left = _side(m, at, bar: bar, tablet: tablet);
    final sides = at == 1
        ? left
        : SideBySide(
            hinge: shape.hinge,
            drags: tablet,
            left: at == 6
                ? OtherSide(
                    showing: beside.runtimeType,
                    show: (page) => setState(() {
                      _beside = page;
                      _shown++;
                    }),
                    child: left,
                  )
                : left,
            right: at == 6 ? Pane(name: 'beside-$_shown', child: beside) : _side(m, 1, pill: false),
          );
    // Away Mode's bar once, across both sides (Petal)
    final away = m.awayMode && m.link == Link.connected && at != 2 && at != 3 && !AnywhereStatePage.showsFor(m);
    final both = away
        ? Column(
            children: [
              AwayBar(m),
              Expanded(child: sides),
            ],
          )
        : sides;
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: tablet
            ? Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _rail(tabletOrder, at, big: true),
                  Expanded(child: both),
                ],
              )
            : both,
      ),
      bottomNavigationBar: tablet ? null : _nav(order, at, shape.short),
    );
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    goForget = widget.onForget; // the Go Live pages' menus forget through Home too
    final media = MediaQuery.of(context);
    final shape = Shape.of(media);
    final short = shape.short;
    final tablet = shape.form.tablet;
    // the Deck turns a phone sideways and takes the whole width, with no Chat beside it
    final two = shape.sides && !(tab == 4 && !shape.form.roomy);
    final shown = two && tablet ? tabletOrder : order;
    final at = tab == 3 ? 2 : (shown.contains(tab) ? tab : 0);
    // sideways Deck (Petal deck2): the tabs go down the left so the keys get the height. A tablet always has its tabs
    // down the side (user 2026-12-15: "tablet looks like it was built for that"); one with no room for two sides (in
    // split screen, or with big text) shows one page at a time with a Chat tab.
    final rail = tablet || (at == 4 && media.size.width > media.size.height);
    return ListenableBuilder(
      listenable: Listenable.merge([m, if (GoSetup.supported) goSetup]),
      builder: (context, _) {
        // This Phone mode streams on its own and reads chat itself: no PC warning on Home or Chat (user 2026-12-17:
        // "on the road this warning makes no sense"). Deck, Bot and Share still need the PC, so they keep the line.
        final phoneOnly = GoSetup.supported && goSetup.mode == 'phone' && (at <= 2 || at == 6);
        // PC Offline and Switched Off fill Home (and the tablet's sides) with their own words: no bar over them
        final bar =
            m.link != Link.connected &&
            !phoneOnly &&
            !((at == 0 || at == 4 || two) && AnywhereStatePage.showsFor(m)) &&
            // Home's picture area says it already (Petal)
            !((at == 0 || two) && pcOffSays(m) != null);
        final page = two
            ? _twoSides(m, shape, at, bar: bar)
            : Scaffold(
                body: SafeArea(
                  bottom: false,
                  child: Column(
                    children: [
                      _head(context, m, at, short: short),
                      if (bar) _LinkBar(m),
                      if (_awayBar(m, at)) AwayBar(m),
                      Expanded(
                        child: rail
                            ? Row(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  _rail(shown, at, big: tablet),
                                  Expanded(child: _page(m, at)),
                                ],
                              )
                            : _page(m, at),
                      ),
                    ],
                  ),
                ),
                bottomNavigationBar: rail ? null : _nav(shown, at, short),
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
                  critters: m.critters.here,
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
  const Shape({
    required this.wide,
    required this.short,
    this.sides = false,
    this.hinge,
    this.form = const FormOf(FormFactor.phone),
  });
  final bool wide, short;
  final Rect? hinge; // a vertical hinge or fold, in screen points, when it splits left from right

  /// The kind of screen (phone, open foldable, half-open on a table, tablet).
  final FormOf form;

  static const wideFrom = 600.0;
  static const shortUnder = 520.0;

  /// Room for two sides: next to the tabs on a tablet, each at least as wide as a small phone for the text size.
  final bool sides;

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
    final wide = hinge != null || size.width >= wideFrom;
    final form = FormOf.of(media);
    return Shape(
      wide: wide,
      sides: form.tablet ? (size.width - TabRail.bigWide) / media.textScaler.scale(1) >= SideBySide.least * 2 : wide,
      short: size.height < shortUnder,
      hinge: hinge,
      form: form,
    );
  }
}

/// Away Mode's amber bar stays on Chat and the Deck while away (Home has it under its own head), never on Share
/// or Me (Petal's board 2).
bool _awayBar(CompanionModel m, int at) =>
    m.awayMode &&
    m.link == Link.connected &&
    at != 0 &&
    at != 2 &&
    at != 3 &&
    at != 6 &&
    !AnywhereStatePage.showsFor(m);

class _LinkBar extends StatelessWidget {
  const _LinkBar(this.model);
  final CompanionModel model;

  static String _cantReach(CompanionModel m) => switch (m.client.why) {
    Why.blocked => onDevice(
      t('Local Network is off for this app, so your iPhone keeps it from SprigCast. Tap to open Settings.'),
      ipad: t('Local Network is off for this app, so your iPad keeps it from SprigCast. Tap to open Settings.'),
      tablet: t('Local Network is off for this app, so your iPhone keeps it from SprigCast. Tap to open Settings.'),
    ),
    Why.pcOffline => t('Your PC Is Offline'),
    Why.anywhereOff => t('Control From Anywhere Is Off'),
    // through the room (Control From Anywhere): home Wi-Fi isn't what's missing
    _ when m.client.tryingAnywhere => t('Connecting to SprigCast…'),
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
      Link.needsWifi when model.anywhereOn => t('Connecting to SprigCast…'),
      Link.needsWifi => onDevice(
        t('PC link needs Wi-Fi. It reconnects when this phone is back on the same Wi-Fi as SprigCast.'),
        ipad: t('PC link needs Wi-Fi. It reconnects when this iPad is back on the same Wi-Fi as SprigCast.'),
        tablet: t('PC link needs Wi-Fi. It reconnects when this tablet is back on the same Wi-Fi as SprigCast.'),
      ),
      _ => t('Not paired'),
    };
    // off Wi-Fi nothing is wrong, so the line is calm: quieter words, a Wi-Fi icon, no bright warning text
    final elsewhere = link == Link.reconnecting && model.client.why == Why.elsewhere;
    final calm = link == Link.needsWifi || elsewhere;
    final bar = Container(
      key: const Key('linkBar'),
      width: double.infinity,
      color: calm ? Canopy.band : Canopy.selectSoft,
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
  const _DeckTitle(this.t, {this.name = true});
  final DeckTitle t;
  final bool name;

  @override
  Widget build(BuildContext context) => GestureDetector(
    behavior: HitTestBehavior.opaque,
    onTap: t.onTap,
    child: Padding(
      padding: const EdgeInsets.only(left: 14),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (name) ...[
            Text(
              t.text,
              style: TextStyle(color: Canopy.muted, fontSize: 16, fontWeight: FontWeight.w800),
            ),
            const SizedBox(width: 10),
          ],
          for (var i = 0; i < t.dots; i++)
            Container(
              key: i == t.dots - 1 ? const Key('deckDots') : null,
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
