// Go Live On Phone screens (Petal companion-ui-4): Ready Check, the live screen (upright and sideways), Hold to End,
// and Stream Ended.
import 'dart:async';
import 'dart:math' show max, min, pi;

import 'package:flutter/services.dart' show SystemChrome;
import 'package:flutter/foundation.dart' show ValueListenable;
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart' show Link;
import '../api/model.dart';
import '../ui/chat_bubble.dart' show chatPieces;
import '../ui/chat_tab.dart' show PlatformMark;
import '../ui/kit.dart';
import '../ui/home.dart' show Shape;
import '../ui/me_tab.dart';
import 'effects_panel.dart';
import 'go_sheet.dart';
import '../ui/panes.dart';
import '../ui/tab_bar.dart';
import '../ui/raised.dart';
import '../ui/theme.dart';
import '../ui/tour.dart';
import '../log.dart';
import '../ui/event_look.dart';
import '../ui/form.dart';
import 'own_chat.dart';
import 'phone_details.dart';
import 'phone_live.dart';
import 'places_page.dart';
import 'stream_tab.dart';
import 'read_aloud.dart';
import '../i18n.dart';

/// The bar at the top of a Go Live page: the logo, the page name and the violet menu (the Tip heart without a PC).
class GoHeader extends StatelessWidget {
  const GoHeader(this.title, {super.key, this.model, this.back = true, this.backBlocked, this.menu = true});

  /// Off where the page has a Me tab.
  final bool menu;
  final String title;

  /// A Back chevron at the top left whenever there is a page to go back to (user 2026-12-16 iPad: "there is no
  /// way to go back if i accidentally press go live"; iPadOS has no system Back). Off where the page has its own
  /// way out (Stream Ended's Done).
  final bool back;

  /// While true, Back does nothing (the stream is starting).
  final bool Function()? backBlocked;

  /// The linked PC, or null: the violet menu leaves out its PC-only rows without one.
  final CompanionModel? model;

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    return Container(
      padding: tight ? EdgeInsets.fromLTRB(12, 4, 8, 6) : EdgeInsets.fromLTRB(16, 8, 10, 10),
      decoration: BoxDecoration(
        color: Canopy.chrome,
        border: Border(bottom: BorderSide(color: Canopy.edge)),
      ),
      child: Row(
        children: [
          if (back && Navigator.of(context).canPop())
            Semantics(
              button: true,
              label: t('Back'),
              excludeSemantics: true,
              child: SizedBox(
                width: 44,
                height: 44,
                child: IconButton(
                  key: const Key('goBack'),
                  tooltip: t('Back'),
                  padding: EdgeInsets.zero,
                  icon: Icon(Icons.arrow_back_ios_new_rounded, color: Canopy.bright, size: 22),
                  onPressed: () {
                    if (backBlocked?.call() == true) return;
                    Buzz.selectionClick();
                    Navigator.of(context).maybePop();
                  },
                ),
              ),
            )
          else
            Image.asset(Canopy.logo, width: tight ? 24 : 30, height: tight ? 24 : 30),
          SizedBox(width: tight ? 8 : 10),
          Expanded(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Text(
                title,
                maxLines: 1,
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
              ),
            ),
          ),
          // the menu shows with or without a linked PC (user 2026-12-19: phone-only streamers need Updates + Send Logs);
          // the Tip heart lives inside it
          if (menu)
            IconButton(
              key: const Key('goMenu'),
              tooltip: t('Menu'),
              padding: const EdgeInsets.symmetric(horizontal: 4),
              onPressed: () => openMe(context, model),
              icon: const HeaderDisc(fill: Canopy.menu, icon: Icons.menu_rounded, iconColor: Colors.white),
            ),
        ],
      ),
    );
  }
}

/// The page for a phone that isn't linked to a PC: the Stream tab and Me (Petal's layout 1). Chat and the Deck need a PC.
class GoLivePage extends StatefulWidget {
  const GoLivePage({super.key, this.model, this.startTab = 0});
  final CompanionModel? model;

  /// 2 is Stream, 6 is Me (Home's own tab numbers; an old 0 is Stream too).
  final int startTab;

  @override
  State<GoLivePage> createState() => _GoLivePageState();
}

class _GoLivePageState extends State<GoLivePage> {
  bool _touring = false;
  late int _tab = widget.startTab == 6 ? 6 : 2;

  /// Open fold: the page beside Me, and how many were shown.
  Widget? _beside;
  int _shown = 0;

  /// On its own (no PC, and no Home under it), so Pip's tour is this page's to show.
  late final bool _alone = widget.model == null && tourHosts == 0;

  @override
  void initState() {
    super.initState();
    if (widget.model == null) openStreamTab ??= _toStream;
    if (!_alone) return;
    tourWanted.addListener(_tour);
    tourHosts++;
    _welcome();
  }

  void _tour() {
    if (mounted) setState(() => _touring = true);
  }

  Future<void> _welcome() async {
    if (!await const FirstRunSeen.phone().unseen()) return;
    const FirstRunSeen.phone().seen();
    _tour();
  }

  void _toStream({String? problem}) {
    if (mounted) {
      setState(() {
        _tab = 2;
        _problem = problem;
      });
    }
  }

  String? _problem;

  @override
  void dispose() {
    if (openStreamTab == _toStream) openStreamTab = null;
    tourWanted.removeListener(_tour);
    if (_alone) tourHosts--;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final shape = Shape.of(MediaQuery.of(context));
    final tablet = shape.form.tablet;
    final tabs = [(2, t('Stream'), Icons.sensors_rounded), (6, t('Me'), Icons.person_rounded)];
    final keys = {if (_alone) 6: tourKeys['me']!};
    // (Pip's tour still names the phone's Home 0: that's the Stream tab now)
    void pick(int i) => setState(() => _tab = i == 6 ? 6 : 2);
    // a tablet with no PC: the tab alone, in the middle (Petal)
    final lone = tablet && shape.hinge == null && widget.model == null;
    Widget middle(Widget child, {bool words = false}) => !lone
        ? (words ? Align(heightFactor: 1, alignment: Alignment.centerLeft, child: child) : child)
        : Align(
            heightFactor: words ? 1 : null,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 560),
              child: words
                  ? Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 18),
                      child: Align(heightFactor: 1, alignment: Alignment.centerLeft, child: child),
                    )
                  : child,
            ),
          );
    // each side of an open fold is a phone of its own, so sizes come from in there
    Widget part(int at) => Builder(
      builder: (context) {
        final slim = shape.short || small(context);
        return Column(
          children: [
            if (at == 2 && Navigator.canPop(context))
              GoHeader(t('Stream'), model: widget.model, menu: false)
            else
              Container(
                constraints: headHigh(context),
                padding: lone
                    ? EdgeInsets.symmetric(vertical: slim ? 4 : 10)
                    : EdgeInsets.fromLTRB(slim ? 14 : 18, slim ? 4 : 10, 14, slim ? 4 : 10),
                decoration: BoxDecoration(
                  border: Border(bottom: BorderSide(color: Canopy.edge)),
                ),
                child: middle(
                  Text(
                    at == 2 ? t('Stream') : t('Me'),
                    maxLines: 1,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: slim ? 21 : 26, color: Canopy.bright),
                  ),
                  words: true,
                ),
              ),
            Expanded(
              child: middle(
                at == 2
                    ? KeyedSubtree(
                        key: _alone ? tourKeys['share'] : null,
                        child: StreamTab(model: widget.model, guided: _alone, problem: _problem),
                      )
                    : MeTab(model: widget.model),
              ),
            ),
          ],
        );
      },
    );
    final Widget page;
    if (lone) {
      // Places beside it only said the same again
      page = part(_tab);
    } else if (shape.sides && widget.model == null) {
      // an open fold, a side each: Stream beside its places, Me beside the page picked in it
      final beside = (_tab == 6 ? _beside : null) ?? const PlacesPage();
      final left = Pane(
        name: 'tab-$_tab',
        child: Scaffold(body: part(_tab)),
      );
      page = SideBySide(
        hinge: shape.hinge,
        drags: tablet,
        left: _tab == 2
            ? left
            : OtherSide(
                showing: beside.runtimeType,
                show: (page) => setState(() {
                  _beside = page;
                  _shown++;
                }),
                child: left,
              ),
        right: Pane(name: 'beside-$_tab-$_shown', child: beside),
      );
    } else {
      page = part(_tab);
    }
    return PopScope(
      // Android's Back on Me goes to Stream first
      canPop: _tab == 2,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) pick(2);
      },
      child: Stack(
        children: [
          Scaffold(
            body: SafeArea(
              bottom: false,
              child: tablet
                  ? Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        TabRail(tabs: tabs, at: _tab, onPick: pick, big: true, keys: keys),
                        Expanded(child: page),
                      ],
                    )
                  : Column(
                      children: [
                        Expanded(child: page),
                        BottomTabs(tabs: tabs, at: _tab, onPick: pick, short: shape.short, keys: keys),
                      ],
                    ),
            ),
          ),
          if (_touring)
            Positioned.fill(
              child: Material(
                type: MaterialType.transparency,
                child: Tour(phone: true, tabs: false, onTab: pick, onDone: () => setState(() => _touring = false)),
              ),
            ),
        ],
      ),
    );
  }
}

IconData sourceIcon(String source) => switch (source) {
  'screen' => Icons.smartphone_rounded,
  'both' => Icons.picture_in_picture_alt_rounded,
  _ => Icons.videocam_outlined,
};

/// iPhone/iPad, when the app opens: a Screen stream that kept running in the broadcast extension while iOS closed
/// the app gets its live page back, with its numbers and a working Hold to End (Hawthorn 2026-12-15 iPad log).
Future<bool> resumeScreenLive(NavigatorState? nav, {PhoneLive? live, GoSetup? setup, CompanionModel? model}) async {
  final l = live ?? phoneLive;
  if (nav == null || l.live || l.starting) return false;
  final st = await l.status();
  final stats = st.screenLive;
  if (stats == null || !nav.mounted) return false;
  final s = setup ?? goSetup;
  l.resumeScreen(stats);
  final details = PhoneDetails(s);
  ownChat
    ..clear()
    ..twitchCount = details.twitchViewers
    ..start(s.chatToRead, youtube: details.youtubeChatToken);
  SystemChrome.setPreferredOrientations(anyWay);
  nav.push(
    MaterialPageRoute(
      builder: (_) => LiveScreen(live: l, setup: s, model: model),
    ),
  );
  return true;
}

/// The live screen (gollive / golweak / golhold / golland / golbothlive).
class LiveScreen extends StatefulWidget {
  const LiveScreen({super.key, required this.live, required this.setup, this.model, this.stand});
  final PhoneLive live;
  final GoSetup setup;
  final CompanionModel? model;

  /// Tests: a stand-in for the camera picture.
  final Widget? stand;

  @override
  State<LiveScreen> createState() => LiveScreenState();
}

class LiveScreenState extends State<LiveScreen> with TickerProviderStateMixin {
  late final hold = AnimationController(vsync: this, duration: const Duration(milliseconds: 1500));

  /// Hold To Unlock: a short hold, so a pocket or a stray tap can't undo a Privacy Lock.
  late final unlockHold = AnimationController(vsync: this, duration: const Duration(milliseconds: 1000));
  StreamSubscription<void>? _endSub;
  bool chatOn = true, _placed = false;

  /// The Effects panel is open (Face, Voice, Sounds).
  bool _fx = false;

  /// This stream can have effects (an iPhone sharing its screen can't).
  bool get _fxAny => live.fun.any;
  void _openFx(bool on) {
    if (on == _fx) return;
    setState(() => _fx = on);
  }

  Widget _fxPanel(bool sideways) =>
      EffectsPanel(fun: live.fun, camera: live.source != 'screen', sideways: sideways, onClose: () => _openFx(false));

  bool get _chatShown => _viewSwitch ? _chatPicked : chatOn;

  /// Upright strips: the Chat button swaps the picture for Chat (its own view), not a glance over the picture.
  bool _viewSwitch = false, _chatPicked = false;

  /// Follows the stream (Stand By tapped here, or set by itself while the streamer is in another app).
  bool get cameraPaused => live.paused;
  Offset? _drag;
  int mostViewers = 0, chatLines = 0, _chatSeen = 0;

  PhoneLive get live => widget.live;

  @override
  void initState() {
    super.initState();
    hold.addStatusListener((s) {
      if (s == AnimationStatus.completed) _end();
    });
    hold.addListener(() => setState(() {}));
    FormWatcher.holds++;
    unlockHold.addStatusListener((s) {
      if (s != AnimationStatus.completed) return;
      Buzz.mediumImpact();
      unlockHold.value = 0;
      live.unlock();
    });
    unlockHold.addListener(() => setState(() {}));
    _endSub = live.ended.listen((_) => _showEnded());
    _chatSeen = widget.model?.chatTotal ?? 0;
    widget.model?.addListener(_counts);
    ownChat.addListener(_own);
    readAloud.addListener(_readChanged);
    readAloud.start(_feed);
    for (final l in _feed) {
      if (l.isEvent) _seenEvents.add(_eventKey(l)); // only new events pop up
    }
  }

  void _readChanged() {
    if (mounted) setState(() {});
  }

  void _own() {
    if (ownChat.viewerTotal case final n?) mostViewers = max(mostViewers, n);
    readAloud.feed(_feed);
    _lookForEvents();
    if (mounted) setState(() {});
  }

  /// The chat on screen: the phone's own reading, else the linked PC's.
  List<ChatLine> get _feed => ownChat.on ? ownChat.lines : (widget.model?.chat ?? const []);

  // Event pop-up (user 2026-12-11: "a basic popup on screen showing that an event was triggered") -------------

  final _seenEvents = <String>{};
  final _waiting = <ChatLine>[];
  ChatLine? popup;
  Timer? _popTimer;

  String _eventKey(ChatLine l) => '${l.platform}|${l.id}|${l.alert}|${l.user}|${l.amount}';

  void _lookForEvents() {
    final fresh = <ChatLine>[];
    final feed = _feed;
    for (var i = feed.length - 1; i >= max(0, feed.length - 20); i--) {
      final l = feed[i];
      if (l.isEvent && _seenEvents.add(_eventKey(l))) fresh.insert(0, l);
    }
    if (fresh.isEmpty) return;
    _waiting.addAll(fresh);
    if (_waiting.length > 5) _waiting.removeRange(0, _waiting.length - 5); // a flood shows its last few
    if (popup == null) _nextPopup();
  }

  void _nextPopup() {
    _popTimer?.cancel();
    if (_waiting.isEmpty) {
      popup = null;
      return;
    }
    popup = _waiting.removeAt(0);
    Buzz.lightImpact();
    _popTimer = Timer(const Duration(seconds: 4), () {
      if (mounted) setState(_nextPopup);
    });
  }

  void _counts() {
    final m = widget.model;
    if (m == null) return;
    mostViewers = max(mostViewers, m.viewers ?? 0);
    chatLines = m.chatTotal - _chatSeen; // counted, not the kept lines: those stop at ${CompanionModel.keep}
    if (!ownChat.on) {
      readAloud.feed(_feed);
      final had = popup;
      _lookForEvents();
      if (mounted && popup != had) setState(() {});
    }
  }

  @override
  void dispose() {
    widget.model?.removeListener(_counts);
    ownChat.removeListener(_own);
    readAloud.removeListener(_readChanged);
    readAloud.stopReading();
    _popTimer?.cancel();
    _endSub?.cancel();
    hold.dispose();
    unlockHold.dispose();
    FormWatcher.holds--;
    super.dispose();
  }

  Future<void> _end() async {
    Buzz.heavyImpact();
    await live.stop();
  }

  void _showEnded() {
    if (ownChat.on) chatLines = ownChat.total;
    ownChat.stop();
    if (!mounted) return;
    if (live.cancelled) {
      // nothing went live: back to Go Live, saying why
      restOrientation();
      final nav = Navigator.of(context);
      final why = live.endedWhy ?? t('Screen sharing didn\'t start.');
      nav.pop();
      showGoLive(nav.context, widget.model, problem: why);
      return;
    }
    restOrientation();
    Navigator.of(context).pushReplacement(
      MaterialPageRoute(
        builder: (_) => StreamEnded(
          summary: live.summary ?? const {},
          places: Map.of(live.places),
          why: live.endedWhy,
          fps: goQuality(widget.setup.quality).fps,
          mostViewers: widget.model?.viewers == null && mostViewers == 0 ? null : mostViewers,
          chatLines: widget.model == null && chatLines == 0 ? null : chatLines,
          model: widget.model,
        ),
      ),
    );
  }

  bool get _connected => widget.model?.link == Link.connected;

  /// Chat to show: the phone's own (a phone stream), else the linked PC's.
  bool get _hasChat => ownChat.on || _connected;

  @override
  Widget build(BuildContext context) {
    final media = MediaQuery.of(context);
    final sideways = media.size.width > media.size.height;
    return PopScope(
      canPop: false, // the back gesture never ends a stream: Hold to End does
      child: Scaffold(
        backgroundColor: Colors.black,
        body: ListenableBuilder(
          listenable: Listenable.merge([live, live.fun]),
          builder: (context, _) {
            // user 2026-12-15: each form factor gets its own layout. A tablet or an open foldable: Chat in its own
            // column beside the picture. A foldable half open on a table: the picture above the fold, the buttons,
            // Chat and Hold to End below it.
            final form = FormOf.of(media);
            final fold = form.fold;
            _viewSwitch = false; // only the strips layout swaps the picture for Chat
            if (fold != null) return _tabletop(fold);
            // a tablet or an open foldable: every part in its own strip, nothing over the picture. A phone, upright
            // or sideways: the picture fills the screen and Chat floats over it (user 2026-12-17 "It should overlay
            // like normal"), shown or hidden by the Chat button.
            if (form.roomy) return _roomy(media);
            return _stage(sideways, chatOverlay: true);
          },
        ),
      ),
    );
  }

  /// A tablet or an open foldable (user 2026-12-15: "utilize the space much better with no overlaps"): everything
  /// in its own strip. The chips on top, the picture whole in the middle (16:9, nothing over it), the buttons and Hold
  /// To End centred under it, and Chat in its own column when wide (below everything when a tall window is forced).
  Widget _roomy(MediaQueryData media) {
    final wide = media.size.width > media.size.height;
    final showChat = chatOn && _hasChat;
    final roomBeside = wide && media.size.width >= 840;
    // Effects on a tablet (Petal): the panel takes the Chat column's place, or sits under the picture
    final fx = _fx && _fxAny;
    final side = (showChat || fx) && roomBeside;
    // upright, Chat is its own view in the picture's place (the Chat button switches back), never stacked under it
    _viewSwitch = !roomBeside;
    final chatView = _hasChat && _viewSwitch && _chatPicked;
    final note = live.locked ? _lockBanner(true) : _pauseNote();
    final pop = popup == null ? null : KeyedSubtree(key: ValueKey(_eventKey(popup!)), child: _eventPopup(popup!));
    // upright: the picture sits right under the chips (the spare room gathers above the buttons, where thumbs are)
    final picture = Align(
      alignment: wide ? Alignment.center : Alignment.topCenter,
      child: AspectRatio(
        key: const Key('livePicture'),
        aspectRatio: 16 / 9,
        child: ClipRRect(
          borderRadius: BorderRadius.circular(16),
          child: Stack(
            fit: StackFit.expand,
            children: [
              const ColoredBox(color: Colors.black),
              _picture(),
              _tapNote(),
            ],
          ),
        ),
      ),
    );
    final main = SafeArea(
      right: !side,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
        child: Column(
          key: const Key('livePane'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _top(),
            const SizedBox(height: 10),
            // the picture keeps its own size; the panel fills the rest (no empty band, Petal)
            if (fx && !roomBeside) ...[
              SizedBox(height: min(media.size.height * 0.45, (media.size.width - 28) * 9 / 16), child: picture),
              const SizedBox(height: 10),
              Expanded(
                child: ClipRRect(borderRadius: BorderRadius.circular(18), child: _fxPanel(false)),
              ),
            ] else
              Expanded(
                child: chatView
                    ? Container(
                        key: const Key('liveChatView'),
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: const Color(0xff101412),
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Align(alignment: Alignment.bottomLeft, child: _chat(false, most: 5000)),
                      )
                    : picture,
              ),
            const SizedBox(height: 10),
            if (note != null) ...[Center(child: note), const SizedBox(height: 10)],
            if (!side && pop != null) ...[Center(child: pop), const SizedBox(height: 10)],
            Center(child: _buttons(false, effects: true)),
            const SizedBox(height: 10),
            Center(
              child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: _holdToEnd()),
            ),
          ],
        ),
      ),
    );
    if (!side) return main;
    if (fx) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(child: main),
          SizedBox(width: media.size.width >= 1200 ? 400 : 340, child: _fxPanel(true)),
        ],
      );
    }
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(child: main),
        Container(
          key: const Key('liveChatPanel'),
          width: media.size.width >= 1200 ? 400 : 340,
          color: const Color(0xff101412),
          child: SafeArea(
            left: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Row(
                    children: [
                      Icon(Icons.chat_bubble_rounded, size: 18, color: Canopy.chat.fill),
                      const SizedBox(width: 8),
                      Text(
                        t('Chat'),
                        style: TextStyle(color: Colors.white, fontSize: 16, fontWeight: FontWeight.w800),
                      ),
                    ],
                  ),
                  // a pop-up (follow, sub, raid) waits at the top of Chat, never over the picture
                  AnimatedSwitcher(
                    duration: const Duration(milliseconds: 250),
                    child: pop == null
                        ? const SizedBox.shrink()
                        : Padding(padding: const EdgeInsets.only(top: 10), child: pop),
                  ),
                  Expanded(
                    child: Align(alignment: Alignment.bottomLeft, child: _chat(false, most: 5000)),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }

  /// The picture with everything over it (the phone layout; a tablet keeps it beside its Chat column).
  Widget _stage(bool sideways, {required bool chatOverlay}) {
    final chat = chatOn && _hasChat && chatOverlay;
    final size = MediaQuery.sizeOf(context);
    final fx = _fx && _fxAny;
    // Effects open (Petal): the phone's own view shrinks whole beside or above the panel, so the face stays in view
    final fxW = size.width < 600 ? 272.0 : 336.0;
    // (at least 290: the Face row keeps 54 px square pictures on a small phone, Petal)
    final fxH = min(320.0, max(290.0, size.height * 0.36));
    final picture = Stack(
      fit: StackFit.expand,
      children: [
        // the words of a screen share stay between the chips and Chat
        _picture(
          room: MediaQuery.paddingOf(context).add(
            sideways
                ? EdgeInsets.fromLTRB(16, 60, 90, chat ? 140 : 16)
                : EdgeInsets.fromLTRB(16, 104, 16, chat ? 308 : 172),
          ),
        ),
        _tapNote(),
      ],
    );
    if (fx) {
      return Stack(
        fit: StackFit.expand,
        children: [
          Positioned(
            left: 0,
            top: 0,
            right: sideways ? fxW : 0,
            bottom: sideways ? 0 : fxH,
            child: GestureDetector(
              key: const Key('effectsPicture'),
              behavior: HitTestBehavior.opaque,
              onTap: () => _openFx(false), // a tap on the picture closes it
              child: Stack(
                fit: StackFit.expand,
                children: [
                  _picture(room: const EdgeInsets.fromLTRB(16, 60, 16, 16)),
                  SafeArea(
                    right: false,
                    bottom: false,
                    child: Padding(
                      padding: const EdgeInsets.all(8),
                      child: Stack(
                        children: [
                          Positioned(left: 0, top: 0, right: 0, child: _top()),
                          // the two newest chat lines stay in view above the panel
                          if (chatOn && _hasChat)
                            Positioned(left: 0, right: 40, bottom: 0, child: _chat(sideways, last: 2)),
                          if (live.locked) Positioned.fill(child: Center(child: _lockBanner(sideways))),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (sideways)
            Positioned(right: 0, top: 0, bottom: 0, width: fxW, child: _fxPanel(true))
          else
            Positioned(left: 0, right: 0, bottom: 0, height: fxH, child: _fxPanel(false)),
        ],
      );
    }
    return Stack(
      fit: StackFit.expand,
      children: [
        picture,
        SafeArea(
          child: Padding(
            padding: EdgeInsets.all(sideways ? 8 : 10),
            child: Stack(
              children: [
                Positioned(left: 0, top: 0, right: sideways ? 90 : 0, child: _top()),
                // the phone still shows the camera while paused; only the stream gets the Stand By card
                if (live.locked)
                  const SizedBox.shrink() // the lock banner sits on top of everything, below
                else if (_pauseNote() != null)
                  Positioned.fill(child: Center(child: _pauseNote()!)),
                // upright (user 2026-12-12 overhaul): one row of round buttons above Hold To End; sideways:
                // a column down the right, so the picture keeps its width
                if (sideways)
                  Positioned(right: 0, top: 0, bottom: 0, child: _buttons(sideways))
                else
                  Positioned(left: 0, right: 0, bottom: 66, child: _buttons(sideways)),
                // Effects (Petal): upright in the Chat button's column, just above it; sideways it tops the column
                if (!sideways && _fxAny)
                  Positioned(
                    right: 0,
                    bottom: 156,
                    child: SizedBox(
                      width: 76,
                      child: EffectsButton(on: live.fun.onWords.isNotEmpty, onTap: () => _openFx(true)),
                    ),
                  ),
                if (chat)
                  Positioned(
                    left: 0,
                    right: sideways ? 398 : (_fxAny ? 76 : 0),
                    bottom: sideways ? 8 : 170,
                    child: _chat(sideways),
                  ),
                Positioned(
                  left: 0,
                  right: sideways ? 90 : 70,
                  top: sideways ? 48 : 96,
                  child: IgnorePointer(
                    child: Center(
                      child: AnimatedSwitcher(
                        duration: const Duration(milliseconds: 250),
                        transitionBuilder: (child, a) => FadeTransition(
                          opacity: a,
                          child: ScaleTransition(scale: Tween(begin: 0.9, end: 1.0).animate(a), child: child),
                        ),
                        child: popup == null
                            ? const SizedBox.shrink()
                            : KeyedSubtree(key: ValueKey(_eventKey(popup!)), child: _eventPopup(popup!)),
                      ),
                    ),
                  ),
                ),
                // over the chat glance and pop-ups, so nothing covers Hold To Unlock
                if (live.locked)
                  Positioned(
                    left: 0,
                    right: sideways ? 90 : 0,
                    top: 0,
                    bottom: sideways ? 60 : 130,
                    child: Center(child: _lockBanner(sideways)),
                  ),
                Positioned(
                  left: sideways ? null : 0,
                  right: sideways ? 90 : 0,
                  bottom: 0,
                  width: sideways ? 300 : null,
                  child: _holdToEnd(),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  /// While paused: what viewers see, or the count down to the camera coming back. Null when nothing to say.
  Widget? _pauseNote() {
    if (live.locked || !cameraPaused) return null;
    if (live.backIn > 0) {
      return Container(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
        decoration: BoxDecoration(color: Colors.black.withValues(alpha: 0.7), borderRadius: BorderRadius.circular(20)),
        child: Column(
          key: const Key('backInNote'),
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              t('Camera Back In {0}', [live.backIn]),
              style: TextStyle(color: Colors.white, fontSize: 16, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 2),
            Text(
              t('Move anything private out of view'),
              style: TextStyle(color: Colors.white, fontSize: 13, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            FilledButton(
              key: const Key('stayPaused'),
              style: FilledButton.styleFrom(
                backgroundColor: Canopy.standBy,
                foregroundColor: Colors.white,
                shape: const StadiumBorder(),
              ),
              onPressed: live.stayPaused,
              child: Text(t('Stay Paused'), style: TextStyle(fontWeight: FontWeight.w800)),
            ),
          ],
        ),
      );
    }
    return IgnorePointer(
      child: _chip(
        Text(
          live.awayPaused
              ? t('Viewers See Your Privacy Break Card')
              : live.muted
              ? t('Paused · Viewers See Your Stand By Card')
              : t('Paused · Stand By Card On · Mic Still On'),
          key: const Key('pausedNote'),
          style: TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.w800),
        ),
      ),
    );
  }

  /// Half open on a table: the picture (with its chips and the Privacy Lock banner) above the fold; the buttons,
  /// Chat and Hold to End below it, so nothing sits on the fold.
  Widget _tabletop(Rect fold) {
    final top = MediaQuery.viewPaddingOf(context).top;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          height: fold.top,
          child: Stack(
            fit: StackFit.expand,
            children: [
              _picture(),
              _tapNote(),
              Padding(
                padding: EdgeInsets.fromLTRB(10, top + 8, 10, 8),
                child: Stack(
                  children: [
                    Positioned(left: 0, top: 0, right: 0, child: _top()),
                    if (live.locked) Positioned.fill(child: Center(child: _lockBanner(true))),
                  ],
                ),
              ),
            ],
          ),
        ),
        Container(height: max(1.0, fold.height), color: Colors.black),
        Expanded(
          child: SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _buttons(false, effects: true),
                  if (_fx && _fxAny)
                    Expanded(
                      child: Padding(
                        padding: const EdgeInsets.only(top: 6, bottom: 4),
                        child: ClipRRect(borderRadius: BorderRadius.circular(18), child: _fxPanel(false)),
                      ),
                    )
                  else if (chatOn && _hasChat)
                    Expanded(
                      child: Align(alignment: Alignment.bottomLeft, child: _chat(false, most: 5000)),
                    )
                  else
                    const Spacer(),
                  const SizedBox(height: 8),
                  _holdToEnd(),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }

  /// The camera (or the Both picture) as it goes out; for Screen, a note (the phone shows the shared app itself).
  Widget _picture({EdgeInsetsGeometry room = const EdgeInsets.all(16)}) {
    if (widget.stand != null) return widget.stand!;
    if (live.textureId >= 0 && !live.faceOverlay) {
      // The preview is the stream's own landscape box (user 2026-12-10: a portrait 1080x1920 box blew it up when
      // held sideways). Camera shows the whole box, as on stream (blurred sides included); Both fills the landscape
      // screen it's locked to.
      final child = FittedBox(
        fit: GoSetup.camerasOnly(live.source) ? BoxFit.contain : BoxFit.cover,
        clipBehavior: Clip.hardEdge,
        child: SizedBox(width: 1920, height: 1080, child: Texture(textureId: live.textureId)),
      );
      if (live.source != 'both') return child;
      // Both: drag the face bubble; on letting go it snaps to the nearest clear corner
      return LayoutBuilder(
        builder: (context, box) {
          final corners = bubbleCorners(box.biggest, sideways: box.maxWidth > box.maxHeight, chat: chatOn && _hasChat);
          if (!_placed) {
            _placed = true;
            live.bubble(x: corners.first.dx, y: corners.first.dy);
          }
          return GestureDetector(
            onPanUpdate: (d) {
              _drag = Offset(
                (d.localPosition.dx / box.maxWidth).clamp(0.0, 1.0),
                (d.localPosition.dy / box.maxHeight).clamp(0.0, 1.0),
              );
              live.bubble(x: _drag!.dx, y: _drag!.dy);
            },
            onPanEnd: (_) {
              final at = _drag;
              if (at == null) return;
              final near = corners.reduce((a, b) => (a - at).distanceSquared <= (b - at).distanceSquared ? a : b);
              live.bubble(x: near.dx, y: near.dy);
              _drag = null;
            },
            child: child,
          );
        },
      );
    }
    return Container(
      color: Canopy.lens, // the live screen stays dark in both looks, like a camera view
      alignment: Alignment.center,
      padding: room,
      // a small picture box upright: the note shrinks to fit, never spills
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(sourceIcon(live.source), size: 56, color: Canopy.camera),
            SizedBox(height: 10),
            Text(
              t('Your Screen Is Live'),
              style: TextStyle(color: nightCanopy.bright, fontWeight: FontWeight.w800, fontSize: 20),
            ),
            SizedBox(height: 6),
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                live.faceOverlay
                    ? t('Drag Your Face Bubble Anywhere · Use Home to Leave')
                    : t('Use Home to Leave · Come Back to End'),
                maxLines: 1,
                textAlign: TextAlign.center,
                style: TextStyle(color: nightCanopy.muted, fontWeight: FontWeight.w600, fontSize: 14.5),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// The answer to the last button tap, faded in over the picture's middle (never covers the buttons).
  Widget _tapNote() => IgnorePointer(
    child: Align(
      alignment: const Alignment(0, -0.2),
      child: AnimatedOpacity(
        opacity: live.note == null ? 0 : 1,
        duration: const Duration(milliseconds: 160),
        child: AnimatedSwitcher(
          duration: const Duration(milliseconds: 120),
          child: Container(
            key: ValueKey(live.noteId),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            decoration: BoxDecoration(
              color: Colors.black.withValues(alpha: 0.7),
              borderRadius: BorderRadius.circular(999),
            ),
            child: Text(
              live.note ?? '',
              key: const Key('liveTapNote'),
              style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 16),
            ),
          ),
        ),
      ),
    ),
  );

  Widget _chip(Widget child, {Color? fill}) => Container(
    padding: EdgeInsets.symmetric(horizontal: 10, vertical: 5),
    decoration: BoxDecoration(
      color: fill ?? Colors.black.withValues(alpha: 0.55),
      borderRadius: BorderRadius.circular(999),
    ),
    child: child,
  );

  /// A tap on the viewer count: how many on each place. A place that doesn't say shows a dash, never a 0.
  void _viewersByPlace() {
    final own = ownChat.on;
    final rows = <(String, String)>[
      if (own)
        for (final p in widget.setup.picked)
          (p.name, ownChat.viewers[p.id] == null ? '—' : shortCount(ownChat.viewers[p.id]!))
      else
        (t('All Places, From SprigCast'), widget.model?.viewers == null ? '—' : shortCount(widget.model!.viewers!)),
    ];
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
          child: Column(
            key: const Key('viewersSheet'),
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                t('Watching Now'),
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: Canopy.bright),
              ),
              const SizedBox(height: 10),
              for (final (name, count) in rows)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 6),
                  child: Row(
                    children: [
                      Expanded(
                        child: Text(
                          name,
                          style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: Canopy.bright),
                        ),
                      ),
                      Text(
                        count,
                        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: Canopy.bright),
                      ),
                    ],
                  ),
                ),
              if (own && widget.setup.signInFor('twitch') == null && widget.setup.picked.any((p) => p.id == 'twitch'))
                Text(
                  t('Twitch shares its count once you sign in to Twitch under Places.'),
                  style: TextStyle(fontSize: 13, color: Canopy.muted),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _top() {
    final dead = live.deadZone || live.health == 'dead';
    final weak = dead || live.health == 'weak';
    // the Effects panel takes part of the screen: the short words fit beside it
    final tight = snug(context) || (_fx && _fxAny);
    // the phone's own stream counts its own places (user 2026-12-15); a PC stream shows the PC's count
    final viewers = ownChat.on ? ownChat.viewerTotal : widget.model?.viewers;
    final anyFailed = live.places.values.where((p) => p.state == 'failed' || p.state == 'retrying').toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            // small phones: the pill shows only the timer (Petal)
            OnAirPill(
              label: tight
                  ? clock(Duration(seconds: live.seconds))
                  : t('LIVE {0}', [clock(Duration(seconds: live.seconds))]),
              filled: true,
            ),
            _chip(
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: weak ? nightCanopy.warn : const Color(0xFF1FC469),
                      shape: BoxShape.circle,
                    ),
                  ),
                  SizedBox(width: 6),
                  Text(
                    dead
                        ? t('Lost Signal · Viewers See Back Soon')
                        : t('{0} · {1} Mbps', [weak ? t('Weak') : t('Good'), decimal(live.kbps / 1000)]),
                    style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 13.5),
                  ),
                ],
              ),
            ),
            // Read Chat Aloud: always here, so it can be turned on mid-stream too (user 2026-12-12); tap switches it
            GestureDetector(
              onTap: () {
                Buzz.selectionClick();
                readAloud.toggle();
              },
              child: _chip(
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      readAloud.on && readAloud.headphones ? Icons.headphones_rounded : Icons.headset_off_rounded,
                      size: 15,
                      color: Colors.white,
                    ),
                    SizedBox(width: 4),
                    Text(
                      !readAloud.on
                          ? (tight ? t('Read Off') : t('Read Chat Aloud · Off'))
                          : !readAloud.headphones
                          ? (tight ? t('Paused') : t('Reading Paused · Connect Headphones'))
                          : readAloud.silent
                          ? (tight ? t('Volume 0') : t('Reading · Phone Volume Is At 0'))
                          : GoSetup.iPhone && widget.setup.source == 'screen'
                          // ReplayKit's app sound would carry the voice to viewers (Hawthorn): iOS stays quiet
                          ? (tight ? t('Paused') : t('Reading Paused While Sharing The Screen'))
                          : (tight ? t('Reading') : t('Reading Chat')),
                      key: const Key('readAloudChip'),
                      style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 13.5),
                    ),
                  ],
                ),
              ),
            ),
            // what Effects has on ("Deep"): a tap opens the panel
            if (live.fun.onWords.isNotEmpty && !_fx)
              GestureDetector(
                key: const Key('effectsChip'),
                onTap: () => _openFx(true),
                // long names end in "…" rather than run off the screen
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxWidth: max(120.0, MediaQuery.sizeOf(context).width - 140)),
                  child: _chip(
                    // a filter on and no face seen: viewers see the plain camera, so it's said in the warning colour
                    // (Petal: amber #E6A737, dark ink)
                    fill: live.fun.faceLost ? const Color(0xFFE6A737) : null,
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          live.fun.faceLost ? Icons.visibility_off_outlined : Icons.auto_awesome_rounded,
                          size: 15,
                          color: live.fun.faceLost ? const Color(0xFF14201A) : Colors.white,
                        ),
                        SizedBox(width: 4),
                        Flexible(
                          child: Text(
                            live.fun.faceLost ? live.fun.lostWords : live.fun.onWords,
                            key: const Key('effectsChipWords'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: live.fun.faceLost ? const Color(0xFF14201A) : Colors.white,
                              fontWeight: FontWeight.w800,
                              fontSize: 13.5,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            // Battery Saver or heat lowers the quality: say so for as long as it lasts (S26 log 2026-12-11)
            if (live.lighter.isNotEmpty)
              _chip(
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      live.lighter == 'hot' ? Icons.thermostat_rounded : Icons.battery_saver_rounded,
                      size: 15,
                      color: Colors.white,
                    ),
                    SizedBox(width: 4),
                    Text(
                      live.lighter == 'hot'
                          ? (tight
                                ? t('Warm')
                                : live.lighterFps > 0
                                ? t('Phone Warm · {0} fps', [live.lighterFps])
                                : t('Phone Warm · Lower Quality'))
                          : live.lighter == 'battery'
                          ? (tight ? t('Low') : t('Battery Low · Lower Quality'))
                          : (tight ? t('Saver') : t('{0} · Lower Quality', [saverName])),
                      key: const Key('lighterChip'),
                      style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 13.5),
                    ),
                  ],
                ),
              ),
            if (viewers != null)
              GestureDetector(
                key: const Key('liveViewers'),
                onTap: _viewersByPlace,
                child: Semantics(
                  button: true,
                  label: viewerWords(viewers),
                  excludeSemantics: true,
                  child: _chip(
                    Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.people_alt_rounded, size: 15, color: Colors.white),
                        SizedBox(width: 4),
                        Text(
                          shortCount(viewers),
                          style: TextStyle(
                            color: Colors.white,
                            fontWeight: FontWeight.w800,
                            fontSize: 13.5,
                            fontFeatures: const [FontFeature.tabularFigures()],
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        ),
        if (live.toast != null) ...[
          SizedBox(height: 8),
          _chip(
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.priority_high_rounded, size: 15, color: Canopy.pearlText),
                SizedBox(width: 4),
                Flexible(
                  child: Text(
                    tight ? t('Quality Lowered') : live.toast!,
                    style: TextStyle(color: Canopy.pearlText, fontWeight: FontWeight.w800, fontSize: 13.5),
                  ),
                ),
              ],
            ),
            fill: const Color(0xFFE6C55A),
          ),
        ],
        for (final p in anyFailed) ...[
          SizedBox(height: 6),
          _chip(
            Text(
              '${p.name}: ${p.words}',
              style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 13),
            ),
          ),
        ],
      ],
    );
  }

  Widget _buttons(bool sideways, {bool effects = false}) {
    final first = _buttonItems(sideways, effects, null);
    // seven buttons sideways on a short screen (Two Cameras): 3 px between them so all of them fit (Petal)
    final items = sideways && first.length >= 7 && MediaQuery.sizeOf(context).height < 420
        ? _buttonItems(sideways, effects, 3)
        : first;
    if (!sideways) {
      return Row(
        key: const Key('liveButtonRow'),
        crossAxisAlignment: CrossAxisAlignment.start,
        // six buttons (Two Cameras) on a 320 pt phone: each shrinks a little rather than overflow
        children: [
          for (final i in items)
            Expanded(
              child: Center(
                child: FittedBox(fit: BoxFit.scaleDown, child: i),
              ),
            ),
        ],
      );
    }
    return SingleChildScrollView(
      child: Column(mainAxisSize: MainAxisSize.min, children: items),
    );
  }

  /// Chat over the picture, newest at the bottom; drag it to read back (user 2026-12-11: it couldn't scroll).

  List<Widget> _buttonItems(bool sideways, bool effects, double? gap) {
    final camera = live.source != 'screen';
    return <Widget>[
      if ((sideways || effects) && _fxAny)
        EffectsButton(on: live.fun.onWords.isNotEmpty, onTap: () => _openFx(!_fx), small: sideways, gap: gap),
      _LiveButton(
        key: const Key('liveMic'),
        label: live.muted ? t('Muted') : t('Mic'),
        icon: live.muted ? Icons.mic_off_rounded : Icons.mic_rounded,
        fill: live.muted ? Canopy.remove.fill : Canopy.pearl,
        ink: live.muted ? Colors.white : Canopy.save.edge,
        onTap: () => live.setMuted(!live.muted),
        level: live.source == 'screen' && live.muted ? null : live.micLevel,
        small: sideways,
        gap: gap,
      ),
      if (live.source == 'both' || live.source == 'cameras')
        _LiveButton(
          key: const Key('liveBubble'),
          label: t('Bubble'),
          icon: live.bubbleOn ? Icons.face_rounded : Icons.face_retouching_off_rounded,
          fill: live.bubbleOn ? Canopy.camera : Canopy.button,
          ink: live.bubbleOn ? Colors.white : Canopy.bright,
          onTap: () {
            live.bubble(show: !live.bubbleOn);
            live.tell(live.bubbleOn ? t('Bubble Shown') : t('Bubble Hidden'));
          },
          small: sideways,
          gap: gap,
        ),
      // Privacy Lock (deep navy): one tap, picture and sound off for viewers; the banner's hold unlocks it
      if (!live.locked)
        _LiveButton(
          key: const Key('liveLock'),
          label: t('Lock'),
          icon: Icons.lock_rounded,
          fill: Canopy.privacy,
          ink: Colors.white,
          onTap: () {
            Buzz.heavyImpact();
            live.lock();
          },
          small: sideways,
          gap: gap,
        ),
      if (camera && live.source != 'both' && !live.locked)
        _LiveButton(
          key: const Key('liveCamera'),
          // Stand By (amber): the stream shows the Stand By card; tap again to come back (green)
          label: cameraPaused ? t('Resume') : t('Stand By'),
          icon: cameraPaused ? Icons.play_arrow_rounded : Icons.pause_rounded,
          fill: cameraPaused ? Canopy.save.fill : Canopy.standBy,
          ink: cameraPaused ? Canopy.save.ink : Colors.white,
          onTap: () {
            final on = !cameraPaused;
            live.tell(on ? t('Camera Paused') : t('Camera On'));
            live.pause(on);
          },
          small: sideways,
          gap: gap,
        ),
      if (camera)
        _LiveButton(
          key: const Key('liveFlip'),
          // Two Cameras: the bubble's camera and the big one change places
          label: live.source == 'cameras' ? t('Swap') : t('Flip'),
          icon: Icons.cameraswitch_rounded,
          fill: Canopy.camera,
          ink: Colors.white,
          onTap: live.flip,
          small: sideways,
          gap: gap,
        ),
      if (_hasChat)
        _LiveButton(
          key: const Key('liveChat'),
          label: t('Chat'),
          icon: _chatShown ? Icons.chat_rounded : Icons.speaker_notes_off_rounded,
          fill: _chatShown ? Canopy.chat.fill : Canopy.button,
          ink: _chatShown ? Canopy.chat.ink : Canopy.bright,
          onTap: () {
            if (_viewSwitch) {
              setState(() => _chatPicked = !_chatPicked);
              live.tell(_chatPicked ? t('Chat') : t('Picture'));
              return;
            }
            setState(() => chatOn = !chatOn);
            live.tell(chatOn ? t('Chat Shown') : t('Chat Hidden'));
          },
          small: sideways,
          gap: gap,
        ),
    ];
  }

  /// Stream events show as small coloured cards in it.
  Widget _chat(bool sideways, {double? most, int? last}) {
    final lines = _feed;
    if (last != null) {
      // above the Effects panel: only the newest whole lines, nothing scrolled or faded (Petal)
      return Column(
        key: const Key('liveChatNewest'),
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final l in lines.skip(max(0, lines.length - last)))
            Padding(padding: const EdgeInsets.only(top: 5), child: l.isEvent ? _eventChip(l) : _chatChip(l)),
        ],
      );
    }
    final count = min(lines.length, OwnChat.keep);
    return ConstrainedBox(
      constraints: BoxConstraints(maxHeight: most ?? (sideways ? 150 : 220)),
      child: ShaderMask(
        // the oldest lines fade out at the top instead of being cut
        shaderCallback: (r) => const LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Colors.transparent, Colors.white],
          stops: [0, 0.12],
        ).createShader(r),
        blendMode: BlendMode.dstIn,
        child: ListView.builder(
          key: const Key('liveChatList'),
          reverse: true,
          shrinkWrap: true,
          padding: EdgeInsets.only(top: 18),
          itemCount: count,
          itemBuilder: (context, i) {
            final l = lines[lines.length - 1 - i];
            return Padding(
              padding: EdgeInsets.only(top: 5),
              child: Align(alignment: Alignment.centerLeft, child: l.isEvent ? _eventChip(l) : _chatChip(l)),
            );
          },
        ),
      ),
    );
  }

  Widget _chatChip(ChatLine l) => _chip(
    Text.rich(
      TextSpan(
        children: [
          // which place it came from, by its logo before the name (user 2026-12-11)
          if (PlatformMark.known.contains(l.platform))
            WidgetSpan(
              alignment: PlaceholderAlignment.middle,
              child: Padding(
                padding: EdgeInsets.only(right: 5),
                child: PlatformMark(platform: l.platform, size: 15),
              ),
            ),
          TextSpan(
            text: '${l.user} ',
            style: TextStyle(color: readable(l.color ?? Canopy.chat.fill, Colors.black), fontWeight: FontWeight.w800),
          ),
          ...chatPieces(l, size: 18),
        ],
      ),
      // the whole message (user 2026-12-10: long ones were cut with "…")
      style: TextStyle(color: Colors.white, fontSize: 13.5, fontWeight: FontWeight.w600),
    ),
  );

  /// An event in the chat: its job colour, icon and one line.
  Widget _eventChip(ChatLine l) {
    final (:colours, :icon, :title, :more) = eventLook(l);
    return _chip(
      Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (PlatformMark.known.contains(l.platform)) ...[
            PlatformMark(platform: l.platform, size: 15),
            SizedBox(width: 5),
          ],
          Icon(icon, size: 16, color: Colors.white),
          SizedBox(width: 6),
          Flexible(
            child: Text(
              more.isEmpty ? title : '$title · $more',
              style: TextStyle(color: Colors.white, fontSize: 13.5, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
      fill: colours.$1.withValues(alpha: 0.85),
    );
  }

  /// The pop-up for a new event: big enough to notice, gone after 4 s.
  Widget _eventPopup(ChatLine l) {
    final (:colours, :icon, :title, :more) = eventLook(l);
    final (fill, edge) = colours;
    return Container(
      key: const Key('eventPopup'),
      constraints: BoxConstraints(maxWidth: 340),
      padding: EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: fill,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: edge, width: 2),
        boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: 0.35), blurRadius: 14, offset: Offset(0, 4))],
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 30, color: Colors.white),
          SizedBox(width: 10),
          Flexible(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  title,
                  style: TextStyle(color: Colors.white, fontSize: 16, fontWeight: FontWeight.w900),
                ),
                Text(
                  [
                    if (more.isNotEmpty) more,
                    t('on {0}', [Canopy.platformName(l.platform)]),
                  ].join(' · '),
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: Colors.white.withValues(alpha: 0.9),
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  /// Privacy Lock On: what viewers get now, and the one way back (a 1 s hold).
  Widget _lockBanner(bool sideways) {
    final held = unlockHold.value > 0;
    void letGo() {
      if (unlockHold.status != AnimationStatus.completed) unlockHold.reverse();
    }

    return Container(
      key: const Key('lockBanner'),
      constraints: BoxConstraints(maxWidth: sideways ? 360 : 330),
      margin: const EdgeInsets.symmetric(horizontal: 12),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      decoration: BoxDecoration(
        color: Canopy.privacy.withValues(alpha: 0.94),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: Colors.white24, width: 1.5),
        boxShadow: const [BoxShadow(color: Colors.black54, blurRadius: 10, offset: Offset(0, 3))],
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.lock_rounded, color: Colors.white, size: 30),
          const SizedBox(height: 6),
          Text(
            t('Privacy Lock On'),
            style: TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w900),
          ),
          const SizedBox(height: 2),
          Text(
            t('Viewers Can\'t See Or Hear You'),
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 2),
          Text(
            t('Chat keeps going · The stream stays up'),
            textAlign: TextAlign.center,
            style: TextStyle(color: Colors.white70, fontSize: 12, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 12),
          Listener(
            key: const Key('holdToUnlock'),
            onPointerDown: (_) {
              Buzz.selectionClick();
              unlockHold.forward();
            },
            onPointerUp: (_) => letGo(),
            onPointerCancel: (_) => letGo(),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(14),
              child: SizedBox(
                height: 46,
                child: Stack(
                  children: [
                    Positioned.fill(child: Container(color: Colors.white.withValues(alpha: 0.16))),
                    Positioned.fill(
                      child: Align(
                        alignment: Alignment.centerLeft,
                        child: FractionallySizedBox(
                          widthFactor: unlockHold.value,
                          child: Container(color: Canopy.save.fill),
                        ),
                      ),
                    ),
                    Positioned.fill(
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(Icons.lock_open_rounded, color: held ? Canopy.save.ink : Colors.white, size: 19),
                          const SizedBox(width: 8),
                          Flexible(
                            child: FittedBox(
                              fit: BoxFit.scaleDown,
                              child: Text(
                                held ? t('Keep Holding…') : t('Hold To Unlock'),
                                maxLines: 1,
                                style: TextStyle(
                                  color: held ? Canopy.save.ink : Colors.white,
                                  fontWeight: FontWeight.w800,
                                  fontSize: 16,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Hold to End (red): a slow fill so a stray tap never ends the stream.
  Widget _holdToEnd() {
    final held = hold.value > 0;
    final left = ((1 - hold.value) * 1.5).ceil();
    void letGo() {
      if (hold.status != AnimationStatus.completed) hold.reverse();
    }

    // a Listener, not a tap: the fill starts the moment a finger is down and empties the moment it lifts
    return Listener(
      key: const Key('holdToEnd'),
      onPointerDown: (_) {
        Buzz.selectionClick();
        hold.forward();
      },
      onPointerUp: (_) => letGo(),
      onPointerCancel: (_) => letGo(),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(16),
        child: Stack(
          children: [
            Container(
              height: 54,
              decoration: held
                  ? BoxDecoration(
                      color: Canopy.remove.fill.withValues(alpha: 0.65),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(color: Canopy.remove.edge),
                    )
                  : RaisedLook(Canopy.remove, radius: 16),
            ),
            Positioned.fill(
              child: Align(
                alignment: Alignment.centerLeft,
                child: FractionallySizedBox(
                  widthFactor: hold.value,
                  child: Container(color: Canopy.remove.fill),
                ),
              ),
            ),
            Positioned.fill(
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.stop_outlined, color: Colors.white, size: 20),
                  SizedBox(width: 8),
                  Text(
                    held ? t('Keep Holding… {0} s', [left]) : t('Hold To End Stream'),
                    style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 17),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Where the Both bubble may sit (its centre, 0-1 of the picture): the 4 corners clear of the LIVE chips, the right
/// column of buttons, the chat glance and Hold to End. The first is the start spot (top-left, Petal golbothlive).
List<Offset> bubbleCorners(Size box, {required bool sideways, required bool chat}) {
  final half = 0.30 * (box.width < box.height ? box.width : box.height) / 2; // LiveGl bubbleSize 0.30 of the short side
  // upright: the buttons are a row above Hold To End, so the right side is clear and the bottom sits higher
  final left = 12 + half, right = box.width - (sideways ? 100 : 12) - half;
  final top = (sideways ? 56 : (box.width < 360 ? 100 : 64)) + half; // small phones: the chips take 2 rows
  final bottom = box.height - (sideways ? 76 : (chat ? 310 : 160)) - half;
  Offset at(double x, double y) => Offset(x / box.width, y / box.height);
  return [at(left, top), at(right, top), at(left, bottom), at(right, bottom)];
}

/// A round live button with its word under it (the right column). It shrinks and darkens while pressed.
class _LiveButton extends StatefulWidget {
  const _LiveButton({
    super.key,
    required this.label,
    required this.icon,
    required this.fill,
    required this.ink,
    required this.onTap,
    this.level,
    this.small = false,
    this.gap,
  });

  /// The space under it (seven buttons down a 320 high screen get 3).
  final double? gap;
  final String label;
  final IconData icon;
  final Color fill, ink;
  final VoidCallback onTap;
  final bool small;

  /// The Mic button: a green ring around it fills with what the mic hears (still while muted).
  final ValueListenable<double>? level;

  @override
  State<_LiveButton> createState() => _LiveButtonState();
}

class _LiveButtonState extends State<_LiveButton> {
  bool down = false;

  /// [button] with the level ring drawn just outside it (when this button has a level).
  Widget _ring(double size, Widget button) {
    final level = widget.level;
    if (level == null) return button;
    return ValueListenableBuilder<double>(
      valueListenable: level,
      builder: (context, v, child) =>
          CustomPaint(key: const Key('liveMicLevel'), foregroundPainter: _LevelRing(meterFill(v)), child: child),
      child: button,
    );
  }

  void _down(bool on) {
    if (on != down) setState(() => down = on);
  }

  @override
  Widget build(BuildContext context) {
    final size = widget.small ? 40.0 : 52.0;
    return Padding(
      padding: EdgeInsets.only(bottom: widget.gap ?? (widget.small ? 6 : 10)),
      child: Semantics(
        button: true,
        label: widget.label,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: (_) => _down(true),
          onTapUp: (_) => _down(false),
          onTapCancel: () => _down(false),
          onTap: () {
            Buzz.lightImpact();
            widget.onTap();
          },
          child: SizedBox(
            width: 76,
            child: Column(
              children: [
                _ring(
                  size,
                  AnimatedScale(
                    scale: down ? 0.86 : 1,
                    duration: const Duration(milliseconds: 90),
                    curve: Curves.easeOut,
                    child: Container(
                      width: size,
                      height: size,
                      decoration: RaisedLook(
                        widget.fill == Canopy.button
                            ? Canopy.plain
                            : widget.fill == Canopy.pearl
                            ? Canopy.mute
                            : Job.of(widget.fill),
                        pressed: down,
                      ),
                      child: Icon(widget.icon, size: size * 0.5, color: widget.ink),
                    ),
                  ),
                ),
                if (!widget.small) ...[
                  SizedBox(height: 5),
                  Text(
                    widget.label,
                    maxLines: 1,
                    softWrap: false,
                    overflow: TextOverflow.visible,
                    style: TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w800,
                      fontSize: 13,
                      shadows: [Shadow(color: Colors.black, blurRadius: 4)],
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// A green arc just outside the Mic button, clockwise from the top, as long as the mic is loud (yellow near the top of
/// the range, like the sound meters).
class _LevelRing extends CustomPainter {
  _LevelRing(this.fill);
  final double fill;

  @override
  void paint(Canvas canvas, Size size) {
    if (fill <= 0.01) return;
    final rect = (Offset.zero & size).inflate(4.5); // just outside the button, so the column doesn't move
    canvas.drawArc(
      rect,
      -pi / 2,
      2 * pi * fill,
      false,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round
        ..color = fill > 0.88 ? Canopy.edit : Canopy.add,
    );
  }

  @override
  bool shouldRepaint(_LevelRing old) => old.fill != fill;
}

/// Dead zones (user 2026-12-18): "3 Dead Zones · Longest 40 s · At 1:35:00, 1:53:00 and 2:10:00" (time only, never where),
/// plus where the phone kept them. Null when the signal never dropped.
String? deadZoneLine(Map<String, dynamic> summary) {
  final zones = [
    for (final raw in (summary['deadZones'] as List?) ?? const [])
      if (raw is Map) ((raw['at'] as num?)?.toInt() ?? 0, (raw['seconds'] as num?)?.toInt() ?? 0),
  ];
  if (zones.isEmpty) return null;
  final longest = zones.map((z) => z.$2).reduce((a, b) => a > b ? a : b);
  final shown = zones.take(5).map((z) => clock(Duration(seconds: z.$1))).toList();
  final at = shown.length == 1
      ? shown.first
      : t('{0} and {1}', [shown.sublist(0, shown.length - 1).join(', '), shown.last]) +
            (zones.length > 5 ? t(' (first 5)') : '');
  String len(int s) => s < 60 ? t('{0} s', [s]) : t('{0} min {1} s', [s ~/ 60, s % 60]);
  final kept = (summary['keptCopies'] as num?)?.toInt() ?? 0;
  final head = zones.length == 1
      ? t('1 Dead Zone · Longest {0} · At {1}', [len(longest), at])
      : t('{0} Dead Zones · Longest {1} · At {2}', [zones.length, len(longest), at]);
  return head + (kept > 0 ? '\n${t('Kept On This Phone In Movies/SprigCast')}' : '');
}

/// Stream Ended (golend): each place's result and how the stream went.
class StreamEnded extends StatelessWidget {
  const StreamEnded({
    super.key,
    required this.summary,
    required this.places,
    required this.fps,
    this.why,
    this.mostViewers,
    this.chatLines,
    this.model,
  });
  final CompanionModel? model;
  final Map<String, dynamic> summary;
  final Map<String, PlaceNow> places;
  final int fps;
  final String? why;
  final int? mostViewers, chatLines;

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    final seconds = (summary['seconds'] as num?)?.toInt() ?? 0;
    final dropped = (summary['dropped'] as num?)?.toInt() ?? 0;
    final frames = max(1, seconds * fps * max(1, places.length));
    final avg = (summary['averageKbps'] as num?)?.toInt() ?? 0;
    final hottest = (summary['hottest'] as num?)?.toDouble() ?? 0;
    final stats = <(String, String)>[
      (clock(Duration(seconds: seconds)), t('Time Live')),
      if (mostViewers != null) ('$mostViewers', t('Most Viewers')),
      if (chatLines != null) ('$chatLines', t('Chat Lines')),
      ('${decimal(dropped * 100 / frames)}%', t('Frames Dropped')),
      (t('{0} Mbps', [decimal(avg / 1000)]), t('Average Speed')),
      if (hottest > 0) ('${hottest.round()}°C', t('Hottest')),
    ];
    final side = tight ? 10.0 : 16.0;
    final line = Container(height: 1, color: Canopy.edge);
    final high = 24 + MediaQuery.textScalerOf(context).scale(21 + 13) * 1.5;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            GoHeader(t('Stream Ended'), model: model, back: false),
            Expanded(
              child: PaneSide(
                side: side,
                child: ListView(
                  padding: readablePadding(
                    context,
                    tight ? EdgeInsets.fromLTRB(10, 10, 10, 12) : EdgeInsets.fromLTRB(16, 14, 16, 16),
                  ),
                  children: [
                    if (why != null)
                      Padding(
                        padding: EdgeInsets.only(bottom: 10),
                        child: Text(
                          why!,
                          style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w700, fontSize: 15),
                        ),
                      ),
                    if (places.isNotEmpty) ListCard(children: [for (final p in places.values) _place(p, side)]),
                    SizedBox(height: tight ? 10 : 14),
                    if (deadZoneLine(summary) case final line?)
                      Padding(
                        padding: EdgeInsets.only(bottom: 8),
                        child: Text(
                          line,
                          key: const Key('endedDeadZones'),
                          style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: 14.5),
                        ),
                      ),
                    SizedBox(height: 4),
                    // one flat grid, two across, split by thin lines
                    Bleed(
                      child: Column(
                        children: [
                          line,
                          for (var i = 0; i < stats.length; i += 2) ...[
                            SizedBox(
                              height: high,
                              child: Row(
                                children: [
                                  Expanded(child: _stat(stats[i].$1, stats[i].$2, side)),
                                  Container(width: 1, color: Canopy.edge),
                                  Expanded(
                                    child: i + 1 < stats.length
                                        ? _stat(stats[i + 1].$1, stats[i + 1].$2, side)
                                        : const SizedBox.shrink(),
                                  ),
                                ],
                              ),
                            ),
                            line,
                          ],
                        ],
                      ),
                    ),
                    SizedBox(height: 18),
                    CanopyButton.job(
                      Canopy.save,
                      key: const Key('endedDone'),
                      label: t('Done'),
                      big: true,
                      onTap: () => Navigator.of(context).pop(),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _place(PlaceNow p, double side) {
    final clean = p.state != 'failed';
    final id = goPlaces.where((g) => g.name == p.name).firstOrNull?.id;
    return Padding(
      padding: EdgeInsets.symmetric(horizontal: side, vertical: 12),
      child: Row(
        children: [
          if (id != null) PlaceLogo(id, size: 34),
          SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  p.name,
                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 16.5),
                ),
                Text(
                  clean ? t('Ended Cleanly') : p.words,
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13.5),
                ),
              ],
            ),
          ),
          Container(
            width: 24,
            height: 24,
            decoration: BoxDecoration(color: clean ? Canopy.save.edge : Canopy.bad, shape: BoxShape.circle),
            child: Icon(clean ? Icons.check_rounded : Icons.close_rounded, size: 16, color: Colors.white),
          ),
        ],
      ),
    );
  }

  Widget _stat(String big, String small, double side) => Padding(
    padding: EdgeInsets.symmetric(horizontal: side, vertical: 10),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            big,
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 21),
          ),
        ),
        // one line in every language: a longer name (Spanish, French) shrinks a little instead of wrapping
        FittedBox(
          fit: BoxFit.scaleDown,
          alignment: Alignment.centerLeft,
          child: Text(
            small,
            maxLines: 1,
            style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13),
          ),
        ),
      ],
    ),
  );
}

/// What the phone calls its battery saver: Low Power Mode on iPhone, Battery Saver on Android.
String get saverName => GoSetup.iPhone ? t('Low Power Mode') : t('Battery Saver');

/// Before a Screen or Both stream: viewers see everything on the screen (user 2026-12-15 "do all"). Answers true for
/// Go Live; Don't Show Again keeps it away from the next starts.
Future<bool> showScreenWarning(BuildContext context, GoSetup setup) async {
  var never = false;
  final go = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Canopy.panel,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    builder: (context) => StatefulBuilder(
      builder: (context, setSheet) {
        Widget line(IconData icon, String words) => Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Row(
            children: [
              Icon(icon, size: 20, color: Canopy.standBy),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  words,
                  style: TextStyle(color: Canopy.text, fontSize: 15, fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
        );
        return SafeArea(
          child: SingleChildScrollView(
            key: const Key('screenWarning'),
            padding: EdgeInsets.fromLTRB(20, 18, 20, snug(context) ? 12 : 18),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  t('Viewers See Your Whole Screen'),
                  style: TextStyle(color: Canopy.bright, fontSize: 20, fontWeight: FontWeight.w900),
                ),
                const SizedBox(height: 4),
                Text(
                  t('Everything that shows on it goes on stream, so check before you open:'),
                  style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 14),
                line(Icons.sms_rounded, t('Messages and pop-ups')),
                line(Icons.home_rounded, t('Addresses, maps and receipts')),
                line(Icons.account_balance_rounded, t('Passwords, bank and shopping apps')),
                const SizedBox(height: 6),
                Container(
                  padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
                  decoration: BoxDecoration(color: Canopy.privacy, borderRadius: BorderRadius.circular(14)),
                  child: Row(
                    children: [
                      const Icon(Icons.lock_rounded, color: Colors.white, size: 20),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          // iPhone has no notification buttons (Hawthorn 1866)
                          GoSetup.iPhone
                              ? t('Tap Lock to hide it all at once')
                              : t('Tap Lock (or Privacy Lock in the notification) to hide it all at once'),
                          style: TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.w700),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 10),
                InkWell(
                  key: const Key('screenWarningNever'),
                  borderRadius: BorderRadius.circular(10),
                  onTap: () => setSheet(() => never = !never),
                  child: Row(
                    children: [
                      Checkbox(value: never, onChanged: (v) => setSheet(() => never = v == true)),
                      Text(
                        t('Don\'t Show Again'),
                        style: TextStyle(color: Canopy.text, fontSize: 15, fontWeight: FontWeight.w700),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
                CanopyButton.job(
                  Canopy.save,
                  key: const Key('screenWarningGo'),
                  label: t('Go Live'),
                  big: true,
                  onTap: () => Navigator.of(context).pop(true),
                ),
                const SizedBox(height: 8),
                CanopyButton(
                  key: const Key('screenWarningNo'),
                  label: t('Not Yet'),
                  onTap: () => Navigator.of(context).pop(false),
                ),
              ],
            ),
          ),
        );
      },
    ),
  );
  if (go == true && never) setup.setScreenWarned();
  PhoneLog.add('go live: screen warning ${go == true ? 'ok' : 'not yet'}${go == true && never ? ', not again' : ''}');
  return go == true;
}
