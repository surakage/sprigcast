// A viewer's own screens (Petal's critter-viewer boards, approved by the user 2026-12-25): Partner, Critters and On
// Stream, for one streamer at a time. Nothing here controls a stream, and no other viewer is shown.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../golive/sign_in.dart' show SignInProblem;
import '../i18n.dart';
import '../viewer/guide.dart';
import '../viewer/viewer.dart';
import 'critters_page.dart';
import 'help_page.dart';
import 'home.dart' show Shape;
import 'kit.dart';
import 'me_tab.dart' show LookPage;
import 'panes.dart';
import 'tab_bar.dart';
import 'theme.dart';
import 'tour.dart';
import 'updates_page.dart';
import 'viewer_bag.dart';
import 'viewer_start.dart';

String moveWord(Move m) => switch (m.kind) {
  'strike' => t('Strike {0}', [m.power]),
  'guard' => t('Guard'),
  'boost' => t('Power Up'),
  'swift' => t('Speed Up'),
  'heal' => t('Heal'),
  'weaken' => t('Weaken'),
  _ => m.kind,
};

class ViewerHome extends StatefulWidget {
  const ViewerHome({super.key, required this.viewer, required this.onStream, this.linked = false, this.tab = 0});
  final Viewer viewer;

  /// Over to My Stream (or to I Stream's first page).
  final VoidCallback onStream;

  /// This phone also runs a stream: a PC is linked, or it goes live by itself.
  final bool linked;
  final int tab;

  @override
  State<ViewerHome> createState() => _ViewerHomeState();
}

class _ViewerHomeState extends State<ViewerHome> with WidgetsBindingObserver {
  late int _tab = widget.tab;
  String _show = 'all';
  bool _inRoom = false, _touring = false, _shop = false;
  Viewer get v => widget.viewer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    v.said.addListener(_told);
    v.addListener(_welcome);
    tourHosts++;
    tourWanted.addListener(_tour);
    critterGuide.load().then((_) {
      if (mounted) setState(() {});
    });
    _room();
    if (!_inRoom) v.read();
    _welcome();
  }

  @override
  void dispose() {
    v.removeListener(_welcome);
    tourHosts--;
    tourWanted.removeListener(_tour);
    WidgetsBinding.instance.removeObserver(this);
    v.said.removeListener(_told);
    if (_inRoom) v.leave();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.inactive) return; // the notification shade, a call banner
    v.setAway(state != AppLifecycleState.resumed);
    if (state != AppLifecycleState.resumed) critterGuide.lighter();
  }

  void _tour() {
    if (mounted && v.state?.partner != null) setState(() => _touring = true);
  }

  /// Pip's tour once, when there's a partner to show.
  Future<void> _welcome() async {
    if (v.state?.partner == null) return;
    v.removeListener(_welcome);
    if (!await const FirstRunSeen.viewer().unseen()) return;
    const FirstRunSeen.viewer().seen();
    _tour();
  }

  void _told() {
    if (v.said.value case final said? when mounted) sayHere(context, said.text);
  }

  void _pick(int i, {String? show, bool? shop}) {
    setState(() {
      _tab = i;
      if (shop != null) _shop = shop;
      if (show != null) _show = show;
    });
    _room();
    if (!_inRoom) v.read();
  }

  /// The live connection is only there while On Stream is.
  void _room() {
    final on = _tab == 2;
    if (on == _inRoom) return;
    _inRoom = on;
    on ? v.enter() : v.leave();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: v,
    builder: (context, _) {
      final shape = Shape.of(MediaQuery.of(context));
      final tablet = shape.form.tablet;
      final tabs = [
        (0, t('Partner'), Icons.favorite_border_rounded),
        (1, t('Critters'), Icons.grid_view_rounded),
        (2, t('On Stream'), Icons.sensors_rounded),
        (3, t('Bag'), Icons.shopping_bag_outlined),
      ];
      final out = v.state?.wild?.here ?? false;
      Widget side(int at, {bool chip = true}) => Pane(
        name: 'viewer-$at',
        child: Scaffold(
          body: Builder(builder: (context) => _part(context, at, chip: chip)),
        ),
      );
      // two sides: the critters beside whatever is open, the partner beside the critters
      final Widget page = shape.sides
          ? SideBySide(hinge: shape.hinge, drags: tablet, left: side(_tab), right: side(_tab == 1 ? 0 : 1, chip: false))
          : Builder(builder: (context) => _part(context, _tab));
      return PopScope(
        canPop: _tab == 0,
        onPopInvokedWithResult: (popped, _) {
          if (!popped) _pick(0);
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
                          TabRail(
                            tabs: tabs,
                            at: _tab,
                            onPick: _pick,
                            big: true,
                            keys: {1: tourKeys['critters']!, 2: tourKeys['stream']!, 3: tourKeys['bag']!},
                            dots: {if (out) 2},
                          ),
                          Expanded(child: page),
                        ],
                      )
                    : Column(
                        children: [
                          Expanded(child: page),
                          BottomTabs(
                            tabs: tabs,
                            at: _tab,
                            onPick: _pick,
                            short: shape.short,
                            keys: {1: tourKeys['critters']!, 2: tourKeys['stream']!, 3: tourKeys['bag']!},
                            dots: {if (out) 2},
                          ),
                        ],
                      ),
              ),
            ),
            if (_touring)
              Positioned.fill(
                child: Material(
                  type: MaterialType.transparency,
                  child: Tour(viewer: true, onTab: _pick, onDone: () => setState(() => _touring = false)),
                ),
              ),
          ],
        ),
      );
    },
  );

  Widget _part(BuildContext context, int at, {bool chip = true}) {
    final s = v.state;
    final starting = s != null && s.partner == null && s.starters.isNotEmpty && at != 1 && at != 3;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        _head(
          context,
          starting ? t('Pick Your Starter') : [t('My Partner'), t('My Critters'), t('On Stream Now'), t('Bag')][at],
          small: starting ? t('Your first critter is free') : null,
          chip: chip,
          // (the tour points at these on Partner; two sides never hold the same key)
          lit: at == 0,
        ),
        if (chip && v.now != null) KeyedSubtree(key: at == 0 ? tourKeys['watching'] : null, child: _watching(context)),
        Expanded(
          child: v.now == null
              ? _NoStreamer(viewer: v)
              : s == null || critterGuide.all.isEmpty
              ? _Waiting(viewer: v)
              : starting
              ? _Starter(viewer: v)
              : switch (at) {
                  0 => _Partner(
                    viewer: v,
                    buttons: chip ? tourKeys['partner'] : null,
                    onChange: () => _pick(1, show: 'has'),
                    onShop: () => _pick(3, shop: true),
                  ),
                  1 => _Critters(viewer: v, show: _show, onShow: (x) => setState(() => _show = x)),
                  2 => _OnStream(viewer: v, onShop: () => _pick(3, shop: true)),
                  _ => ViewerBag(viewer: v, shop: _shop, onShop: (on) => setState(() => _shop = on)),
                },
        ),
      ],
    );
  }

  Widget _head(BuildContext context, String title, {String? small, bool chip = true, bool lit = false}) {
    final tight = _tight(context);
    return Container(
      constraints: headHigh(context),
      padding: EdgeInsets.fromLTRB(tight ? 14 : 18, tight ? 5 : 10, tight ? 10 : 14, tight ? 5 : 10),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: Canopy.edge)),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (small != null) OneLine(small, least: 0.7, style: quietWords(tight ? 12.5 : 14)),
                OneLine(title, least: 0.6, style: strongWords(tight ? 21 : 26)),
              ],
            ),
          ),
          if (chip) ...[
            const SizedBox(width: 10),
            Semantics(
              button: true,
              key: lit ? tourKeys['switch'] : null,
              label: '${t('Switch')}, ${v.name}',
              child: Material(
                color: Canopy.button,
                shape: StadiumBorder(side: BorderSide(color: Canopy.buttonEdge)),
                child: InkWell(
                  key: const Key('viewerChip'),
                  customBorder: const StadiumBorder(),
                  onTap: () => _switch(context),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(11, 8, 8, 8),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        PlaceLogo(v.place, size: 22),
                        if (MediaQuery.sizeOf(context).width >= 400 && !tight) ...[
                          const SizedBox(width: 8),
                          ConstrainedBox(
                            constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.26),
                            child: OneLine(v.name, least: 0.6, style: strongWords(14.5)),
                          ),
                        ],
                        const SizedBox(width: 4),
                        Icon(Icons.arrow_drop_down_rounded, size: 24, color: Canopy.bright),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// Whose stream these critters belong to: one partner per streamer (user 2026-12-25).
  Widget _watching(BuildContext context) {
    final tight = _tight(context);
    final live = v.state?.live ?? false;
    return Material(
      color: Canopy.band,
      child: InkWell(
        key: const Key('watching'),
        onTap: () => showWatching(context, v),
        child: Container(
          padding: EdgeInsets.symmetric(horizontal: tight ? 14 : 18, vertical: tight ? 6 : 9),
          decoration: BoxDecoration(
            border: Border(bottom: BorderSide(color: Canopy.edge)),
          ),
          child: Row(
            children: [
              Expanded(
                child: Row(
                  children: [
                    Text(t('Watching'), style: quietWords()),
                    const SizedBox(width: 8),
                    Flexible(child: OneLine(v.now!.name, least: 0.6, style: strongWords(14.5))),
                    if (live) ...[const SizedBox(width: 8), const LiveMark()],
                  ],
                ),
              ),
              const SizedBox(width: 10),
              if (MediaQuery.sizeOf(context).width >= 380) ...[
                Text(t('Change'), style: strongWords(13.5)),
                const SizedBox(width: 5),
              ],
              Icon(Icons.chevron_right_rounded, size: 20, color: Canopy.bright),
            ],
          ),
        ),
      ),
    );
  }

  void _switch(BuildContext context) => showKitSheet<void>(
    context,
    (sheet) => KitSheet(
      title: t('Switch'),
      closeLabel: t('Done'),
      children: [
        SideCard(
          key: const Key('sideCritters'),
          icon: Icons.pets_rounded,
          title: t('My Critters'),
          note: v.demo
              ? t('A demo with pretend critters')
              : t('Signed in as {0} on {1}', [v.name, Canopy.platformName(v.place)]),
          picked: true,
          onTap: () => Navigator.pop(sheet),
        ),
        SideCard(
          key: const Key('sideStream'),
          icon: Icons.sensors_rounded,
          title: t('My Stream'),
          note: widget.linked ? t('Control my stream from here') : t('Links to SprigCast on your PC'),
          picked: false,
          onTap: () {
            Navigator.pop(sheet);
            widget.onStream();
          },
        ),
        ListCard(
          children: [
            KitRow(
              key: const Key('viewerApp'),
              title: t('This App'),
              onTap: () {
                Navigator.pop(sheet);
                openPage<void>(context, ViewerAppPage(viewer: v));
              },
            ),
            KitRow(
              key: const Key('viewerSignOut'),
              title: t('Sign Out'),
              onTap: () {
                Navigator.pop(sheet);
                v.signOut();
              },
            ),
          ],
        ),
      ],
    ),
  );
}

bool _tight(BuildContext context) => small(context);

class LiveMark extends StatelessWidget {
  const LiveMark({super.key});

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 1),
    decoration: BoxDecoration(color: Canopy.live, borderRadius: BorderRadius.circular(6)),
    child: Text(
      t('Live'),
      style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 12.5, height: 1.3, color: Color(0xFF2B0716)),
    ),
  );
}

/// The rows of Me a viewer needs: how the app looks, its language, updates, help and logs.
class ViewerAppPage extends StatelessWidget {
  const ViewerAppPage({super.key, required this.viewer});
  final Viewer viewer;

  @override
  Widget build(BuildContext context) {
    final tile = small(context) ? 30.0 : 36.0;
    return KitPage(
      title: t('This App'),
      child: EvenPage(
        spread: MainAxisAlignment.start,
        children: [
          ListCard(
            children: [
              KitRow(
                leading: KitTile(Icons.palette_rounded, Canopy.menu, size: tile),
                title: t('Look'),
                onTap: () => openPage<void>(context, const LookPage()),
              ),
              KitRow(
                leading: KitTile(Icons.system_update_rounded, Canopy.apply.edge, size: tile),
                title: t('Updates'),
                onTap: () => openPage<void>(context, const UpdatesPage()),
              ),
              KitRow(
                leading: KitTile(Icons.help_rounded, Canopy.details, size: tile),
                title: t('Help And Logs'),
                onTap: () => openPage<void>(context, const HelpPage()),
              ),
              KitRow(
                key: const Key('deleteMine'),
                leading: KitTile(Icons.delete_rounded, Canopy.remove.fill, size: tile),
                title: t('Delete My Data'),
                onTap: () => showKitSheet<void>(context, (context) => _DeleteSheet(viewer: viewer)),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Asks first: nothing of theirs comes back.
class _DeleteSheet extends StatefulWidget {
  const _DeleteSheet({required this.viewer});
  final Viewer viewer;

  @override
  State<_DeleteSheet> createState() => _DeleteSheetState();
}

class _DeleteSheetState extends State<_DeleteSheet> {
  bool _busy = false;

  Future<void> _delete() async {
    setState(() => _busy = true);
    try {
      await widget.viewer.deleteMine();
      if (mounted) Navigator.of(context).popUntil((r) => r.isFirst);
    } on SignInProblem catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      sayHere(context, e.message);
    }
  }

  @override
  Widget build(BuildContext context) => KitSheet(
    title: t('Delete My Data?'),
    bottom: BigButton(
      key: const Key('deleteNow'),
      label: t('Delete My Data'),
      job: Canopy.remove,
      onTap: _busy ? null : _delete,
    ),
    children: [
      Text(
        t("Your partner, critters and items are deleted for every streamer in this app. This can't be undone."),
        style: quietWords(15),
      ),
    ],
  );
}

// The streamer ---------------------------------------------------------------------------------------------------------

Future<void> showWatching(BuildContext context, Viewer v) =>
    showKitSheet<void>(context, (context) => WatchingSheet(viewer: v));

class WatchingSheet extends StatefulWidget {
  const WatchingSheet({super.key, required this.viewer});
  final Viewer viewer;

  @override
  State<WatchingSheet> createState() => _WatchingSheetState();
}

class _WatchingSheetState extends State<WatchingSheet> {
  final _words = TextEditingController();
  Timer? _typing;
  List<Streamer>? _found;
  String? _said;
  int _ask = 0;

  @override
  void dispose() {
    _typing?.cancel();
    _words.dispose();
    super.dispose();
  }

  Future<void> _find() async {
    final mine = ++_ask, words = _words.text.trim();
    if (words.length < 3) return setState(() => _found = _said = null);
    try {
      final got = await widget.viewer.find(words);
      if (mounted && mine == _ask) {
        setState(() {
          _found = got;
          _said = null;
        });
      }
    } on SignInProblem catch (e) {
      if (mounted && mine == _ask) {
        setState(() {
          _found = null;
          _said = e.message;
        });
      }
    }
  }

  void _pick(Streamer s) {
    Navigator.pop(context);
    widget.viewer.watch(s);
  }

  Widget _card(Streamer s, {bool on = false}) {
    final v = widget.viewer;
    final c = critterGuide.critter(s.num);
    final live = on && (v.state?.live ?? false);
    return Material(
      key: Key('streamer-${s.channel}'),
      color: Canopy.card,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: on ? Canopy.pickRing : Canopy.sectionEdge, width: on ? 2.5 : 1),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => _pick(s),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Row(
            children: [
              CritterArt(critterGuide, c == null ? 1 : s.num, 48, known: c != null, glimmer: s.glimmer),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(child: OneLine(s.name, least: 0.6, style: strongWords())),
                        if (live) ...[const SizedBox(width: 8), const LiveMark()],
                      ],
                    ),
                    Text(
                      c == null
                          ? t('No partner yet. Pick a starter.')
                          : '${c.name} ${levelWord(s.level)} · ${t('{0} of {1}', [s.caught, critterGuide.all.length])}',
                      style: quietWords(),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              RadioDot(on: on),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final v = widget.viewer;
    final found = _found;
    return KitSheet(
      title: t('Watching'),
      closeLabel: t('Done'),
      children: [
        Text(
          t('Each streamer has their own critters. Your partner and catches stay with that stream.'),
          style: quietWords(14),
        ),
        TextField(
          key: const Key('findStreamer'),
          controller: _words,
          textInputAction: TextInputAction.search,
          autocorrect: false,
          onChanged: (_) {
            _typing?.cancel();
            _typing = Timer(const Duration(milliseconds: 500), _find);
          },
          decoration: kitBox(
            hint: t('Find A Streamer'),
            prefix: Icon(Icons.search_rounded, color: Canopy.muted),
          ),
        ),
        if (_said != null) Text(_said!, style: quietWords(14).copyWith(color: Canopy.warn)),
        if (found != null && found.isEmpty)
          Text(
            t('Nobody by that name yet. A streamer shows up here once they let viewers play from the app.'),
            style: quietWords(14),
          ),
        if (found != null)
          for (final s in found) _card(s, on: s.channel == v.now?.channel)
        else
          for (final s in v.streamers) _card(s, on: s.channel == v.now?.channel),
      ],
    );
  }
}

class _NoStreamer extends StatelessWidget {
  const _NoStreamer({required this.viewer});
  final Viewer viewer;

  @override
  Widget build(BuildContext context) => EvenPage(
    spread: MainAxisAlignment.center,
    bottom: BigButton(
      key: const Key('findFirst'),
      label: t('Find A Streamer'),
      icon: Icons.search_rounded,
      job: Canopy.save,
      onTap: () => showWatching(context, viewer),
    ),
    children: [
      Column(
        children: [
          CritterArt(critterGuide, 1, small(context) ? 110 : 160),
          const SizedBox(height: 12),
          Text(t('Who Do You Watch?'), textAlign: TextAlign.center, style: strongWords(22)),
          const SizedBox(height: 6),
          Text(
            t('Each streamer has their own critters. Your partner and catches stay with that stream.'),
            textAlign: TextAlign.center,
            style: quietWords(15),
          ),
        ],
      ),
    ],
  );
}

/// Nothing read yet, or why it couldn't be.
class _Waiting extends StatelessWidget {
  const _Waiting({required this.viewer});
  final Viewer viewer;

  @override
  Widget build(BuildContext context) {
    final why = viewer.problem;
    if (why == null) return Center(child: CircularProgressIndicator(color: Canopy.accent));
    return EvenPage(
      spread: MainAxisAlignment.center,
      bottom: viewer.ranOut
          ? BigButton(
              key: const Key('viewerSignInAgain'),
              label: t('Sign In Again'),
              job: Canopy.save,
              onTap: () => viewer.signIn(viewer.place).then((_) => viewer.read()).catchError((Object e) {
                if (context.mounted) sayHere(context, '$e');
              }),
            )
          : BigButton(label: t('Try Again'), icon: Icons.refresh_rounded, onTap: viewer.read),
      children: [Text(why, textAlign: TextAlign.center, style: quietWords(16))],
    );
  }
}

// Starter --------------------------------------------------------------------------------------------------------------

class _Starter extends StatefulWidget {
  const _Starter({required this.viewer});
  final Viewer viewer;

  @override
  State<_Starter> createState() => _StarterState();
}

class _StarterState extends State<_Starter> {
  late int _pick = widget.viewer.state!.starters.first;
  bool _busy = false;

  /// The highest of its base stats, in words.
  String _best(int num) {
    final s = critterGuide.statsAt(num, 5);
    if (s.length < 4) return '';
    // Health runs higher than the rest at every level
    final rest = [s[1], s[2], s[3]];
    final top = rest.indexOf(rest.reduce((a, b) => a > b ? a : b));
    return [t('High Power'), t('High Guard'), t('High Speed')][top];
  }

  Future<void> _choose() async {
    setState(() => _busy = true);
    final why = await widget.viewer.pickStarter(_pick);
    if (!mounted) return;
    setState(() => _busy = false);
    sayHere(
      context,
      why ??
          (widget.viewer.state?.live == true
              ? t('{0} is on its way to you.', [critterGuide.critter(_pick)?.name ?? ''])
              : t('Saved. It joins you when {0} is live next.', [widget.viewer.now?.name ?? ''])),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final tall = MediaQuery.sizeOf(context).height >= 800;
    final all = widget.viewer.state!.starters;
    if (!all.contains(_pick)) _pick = all.first;
    return EvenPage(
      spread: MainAxisAlignment.spaceEvenly,
      gap: tight ? 8 : 14,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          BigButton(
            key: const Key('chooseStarter'),
            label: t('Choose {0}', [critterGuide.critter(_pick)?.name ?? '']),
            job: Canopy.save,
            onTap: _busy ? null : _choose,
          ),
          SizedBox(height: tight ? 5 : 9),
          Text(t('You can switch to any critter you catch later.'), textAlign: TextAlign.center, style: quietWords()),
        ],
      ),
      children: [
        if (!tight)
          Text(
            t('It walks with you in chat, levels up as you chat, and grows.'),
            textAlign: TextAlign.center,
            style: quietWords(15.5),
          ),
        for (final n in all)
          if (critterGuide.critter(n) case final c?)
            Semantics(
              button: true,
              selected: n == _pick,
              child: Material(
                color: Canopy.card,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(12),
                  side: BorderSide(
                    color: n == _pick ? Canopy.pickRing : Canopy.buttonEdge,
                    width: n == _pick ? 2.5 : 1,
                  ),
                ),
                child: InkWell(
                  key: Key('starter-$n'),
                  borderRadius: BorderRadius.circular(12),
                  onTap: () => setState(() => _pick = n),
                  child: Padding(
                    padding: EdgeInsets.symmetric(horizontal: 14, vertical: tight ? 5 : 10),
                    child: Row(
                      children: [
                        CritterArt(critterGuide, n, tight ? 52 : (tall ? 116 : 96)),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(c.name, style: strongWords(tight ? 16.5 : 19)),
                              const SizedBox(height: 5),
                              Wrap(
                                spacing: 8,
                                runSpacing: 5,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  for (final x in c.types) TypeChip(x),
                                  Text(_best(n), style: quietWords()),
                                ],
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 8),
                        RadioDot(on: n == _pick),
                      ],
                    ),
                  ),
                ),
              ),
            ),
      ],
    );
  }
}

// Partner and a critter's page -----------------------------------------------------------------------------------------

/// Its picture, types, level and how far to its next form.
/// An upright tablet: more height than the pages have to say, so what's on them is drawn larger, not further apart.
bool _roomy(BuildContext context) => MediaQuery.sizeOf(context).height >= 1100;

class _Top extends StatelessWidget {
  const _Top({required this.num, this.glimmer = false, required this.level, this.share, this.growsAt, this.bond});
  final int num, level;
  final bool glimmer;

  /// XP toward the next level; null: not known.
  final double? share;
  final int? growsAt;

  /// Said in the level line where there's no room for its own row (small phones).
  final int? bond;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    // a tall phone has room to spare
    final high = MediaQuery.sizeOf(context).height, tall = high >= 800, roomy = _roomy(context);
    final c = critterGuide.critter(num);
    if (c == null) return const SizedBox();
    final into = c.growsInto == null ? null : critterGuide.critter(c.growsInto!);
    final grows = into == null || growsAt == null
        ? t('Full Grown')
        : t('Grows into {0} at Lv {1}', [into.name, growsAt!]);
    final words = [
      if (roomy)
        Text(c.name, textAlign: TextAlign.center, style: strongWords(28))
      else
        OneLine(c.name, least: 0.6, style: strongWords(tight ? 19 : 23)),
      SizedBox(height: roomy ? 10 : 6),
      Wrap(
        alignment: roomy ? WrapAlignment.center : WrapAlignment.start,
        spacing: 8,
        runSpacing: 5,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          for (final x in c.types) TypeChip(x),
          Text(
            [
              if (level > 0) levelWord(level),
              rarityWord(c.rarity),
              if (glimmer) 'Glimmer',
              if (bond case final b?) t('Bond {0}', [b]),
            ].join(' · '),
            style: quietWords(14),
          ),
        ],
      ),
      if (share case final part?) ...[SizedBox(height: roomy ? 16 : 8), CritterBar(part)],
      SizedBox(height: roomy ? 9 : 5),
      if (tight)
        OneLine(grows, least: 0.8, style: quietWords())
      else
        Text(grows, textAlign: roomy ? TextAlign.center : null, style: quietWords()),
    ];
    if (roomy) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(child: CritterArt(critterGuide, num, high * (high >= 1250 ? 0.27 : 0.22), glimmer: glimmer)),
          const SizedBox(height: 8),
          ...words,
        ],
      );
    }
    return Row(
      children: [
        CritterArt(critterGuide, num, tight ? 70 : (tall ? 150 : 124), glimmer: glimmer),
        SizedBox(width: tight ? 12 : 16),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: words),
        ),
      ],
    );
  }
}

List<Widget> _fightSide(
  BuildContext context,
  List<int> stats,
  List<Move> moves, {
  (int, int)? Function(String move)? left,

  /// Three stats in one line and the moves without their bar: a small phone's own partner, whose Health is said above.
  bool brief = false,
}) {
  final tight = small(context);
  return [
    if (stats.length == 4 && brief)
      Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          for (final (i, word) in [t('Power'), t('Guard'), t('Speed')].indexed)
            Text.rich(
              TextSpan(
                text: '$word ',
                style: quietWords(),
                children: [TextSpan(text: '${stats[i + 1]}', style: strongWords(15))],
              ),
            ),
        ],
      )
    else if (stats.length == 4)
      Group(
        label: t('Stats'),
        child: Row(
          children: [
            for (final (i, word) in [t('Health'), t('Power'), t('Guard'), t('Speed')].indexed)
              Expanded(
                child: Column(
                  children: [
                    OneLine(word, least: 0.6, style: quietWords()),
                    Text('${stats[i]}', style: strongWords(tight ? 17 : 20)),
                  ],
                ),
              ),
          ],
        ),
      ),
    if (moves.isNotEmpty)
      Group(
        label: moves.length < 4 ? t('Its Moves') : t('Its Four Moves'),
        keep: !brief,
        child: ListCard(children: [for (final m in moves) _MoveRow(m, left: left?.call(m.name))]),
      ),
  ];
}

class _MoveRow extends StatelessWidget {
  const _MoveRow(this.move, {this.end, this.left});
  final Move move;

  /// (left, full) uses, while it isn't at its full count.
  final (int, int)? left;
  final Widget? end;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.symmetric(
      horizontal: PaneSide.of(context) == 0 ? 14 : PaneSide.of(context),
      vertical: small(context) ? 3 : (_roomy(context) ? 16 : 9),
    ),
    child: Row(
      children: [
        Expanded(child: Text(move.name, style: strongWords(small(context) ? 14.5 : 15.5))),
        const SizedBox(width: 10),
        if (move.type != 'Plain') ...[
          Image.asset(
            'assets/types/${move.type.toLowerCase()}.png',
            width: 20,
            height: 20,
            semanticLabel: move.type,
            errorBuilder: (_, _, _) => const SizedBox(width: 4),
          ),
          const SizedBox(width: 7),
        ],
        Text(
          left == null ? moveWord(move) : '${moveWord(move)} · ${t('{0} left', [left!.$1])}',
          style: left?.$1 == 0 ? quietWords(14).copyWith(color: Canopy.warn) : quietWords(14),
        ),
        if (end != null) ...[const SizedBox(width: 10), end!],
      ],
    ),
  );
}

class _Partner extends StatelessWidget {
  const _Partner({required this.viewer, this.buttons, required this.onChange, required this.onShop});
  final Key? buttons;
  final Viewer viewer;
  final VoidCallback onChange, onShop;

  /// Bond gifts, as SprigCast gives them (partners.BOND_TOUCHES).
  static List<(int, String)> get gifts => [
    (3, t('a sparkle')),
    (10, t('a trail of leaves')),
    (25, t('a glow')),
    (50, t('a flower crown')),
  ];

  @override
  Widget build(BuildContext context) {
    final p = viewer.state!.partner;
    if (p == null) {
      return EvenPage(
        spread: MainAxisAlignment.center,
        children: [
          Text(
            t("{0} hasn't turned on starter critters.", [viewer.now?.name ?? '']),
            textAlign: TextAlign.center,
            style: quietWords(16),
          ),
        ],
      );
    }
    final tight = small(context);
    final next = gifts.where((g) => g.$1 > p.bond).firstOrNull;
    return RefreshIndicator(
      onRefresh: viewer.read,
      child: EvenPage(
        spread: MainAxisAlignment.spaceBetween,
        bottom: Row(
          key: buttons,
          children: [
            Expanded(
              child: BigButton(
                key: const Key('swapMoves'),
                label: t('Swap Moves'),
                icon: Icons.swap_horiz_rounded,
                twoLines: true,
                onTap: p.spare.isEmpty ? null : () => showSwapMoves(context, viewer),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: BigButton(
                key: const Key('changePartner'),
                label: t('Change Partner'),
                twoLines: true,
                onTap: onChange,
              ),
            ),
          ],
        ),
        children: [
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _Top(
                num: p.num,
                glimmer: p.glimmer,
                level: p.level,
                share: p.need > 0 ? p.xp / p.need : 1,
                growsAt: p.growsAt,
                bond: tight ? p.bond : null,
              ),
              SizedBox(height: tight ? 8 : (_roomy(context) ? 24 : 14)),
              Healing(
                viewer: viewer,
                builder: (context, p) => Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    HealthRow(
                      p,
                      short: tight,
                      end: p.hurt || p.tired || p.effect.isNotEmpty
                          ? SmallButton(
                              key: const Key('heal'),
                              label: t('Heal|button'),
                              job: Canopy.save,
                              onTap: () => showHeal(context, viewer, onShop: onShop),
                            )
                          : null,
                    ),
                    // (a small phone: the Heal sheet says what it does)
                    if (p.effect.isNotEmpty && !tight) ...[
                      const SizedBox(height: 6),
                      Text(effectLine(p), style: quietWords(13.5).copyWith(color: Canopy.warn)),
                    ],
                  ],
                ),
              ),
              if (MediaQuery.sizeOf(context).height >= 1250)
                if (critterGuide.critter(p.num)?.entry case final about?) ...[
                  const SizedBox(height: 24),
                  Text(about, style: quietWords(15).copyWith(color: Canopy.text, height: 1.4)),
                ],
            ],
          ),
          // (a flip cover has no room for them whole: they're on its page in Critters)
          if (MediaQuery.sizeOf(context).height >= 480)
            Healing(
              viewer: viewer,
              builder: (context, p) => Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final (i, w) in _fightSide(context, p.stats, p.moves, left: p.left, brief: tight).indexed) ...[
                    if (i > 0) SizedBox(height: tight ? 8 : 16),
                    w,
                  ],
                ],
              ),
            ),
          if (!tight)
            ListCard(
              children: [
                KitRow(
                  title: t('Bond {0}', [p.bond]),
                  sub: next == null ? t('Every gift is yours') : t('Next gift at {0}: {1}', [next.$1, next.$2]),
                ),
              ],
            ),
        ],
      ),
    );
  }
}

Future<void> showSwapMoves(BuildContext context, Viewer v) =>
    showKitSheet<void>(context, (context) => SwapMovesSheet(viewer: v));

class SwapMovesSheet extends StatefulWidget {
  const SwapMovesSheet({super.key, required this.viewer});
  final Viewer viewer;

  @override
  State<SwapMovesSheet> createState() => _SwapMovesSheetState();
}

class _SwapMovesSheetState extends State<SwapMovesSheet> {
  String? _into;
  bool _busy = false;

  Future<void> _swap(String out) async {
    setState(() => _busy = true);
    final why = await widget.viewer.swapMoves(out, _into!);
    if (!mounted) return;
    if (why == null) return Navigator.pop(context); // SprigCast's answer comes as a message
    setState(() => _busy = false);
    sayHere(context, why);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.viewer,
    builder: (context, _) {
      final p = widget.viewer.state?.partner;
      if (p == null) return const SizedBox();
      final spare = p.spare;
      final into = spare.any((m) => m.name == _into) ? _into : null;
      final next = critterGuide.nextMove(p.num, p.level);
      return KitSheet(
        title: t('Swap Moves'),
        closeLabel: t('Done'),
        children: [
          Group(
            label: t('Learned, Not In Its Four'),
            keep: true,
            child: ListCard(
              children: [
                for (final m in spare)
                  _MoveRow(
                    m,
                    end: SmallButton(
                      key: Key('into-${m.name}'),
                      label: m.name == into ? t('Picked') : t('Swap In'),
                      flat: true,
                      picked: m.name == into,
                      onTap: () => setState(() => _into = m.name),
                    ),
                  ),
              ],
            ),
          ),
          if (into != null)
            Group(
              label: t('Swap {0} In For', [into]),
              keep: true,
              child: Column(
                children: [
                  for (var i = 0; i < p.moves.length; i += 2) ...[
                    if (i > 0) const SizedBox(height: 10),
                    Row(
                      children: [
                        for (final m in p.moves.skip(i).take(2)) ...[
                          if (m != p.moves[i]) const SizedBox(width: 10),
                          Expanded(
                            child: BigButton(
                              key: Key('out-${m.name}'),
                              label: m.name,
                              twoLines: true,
                              job: Canopy.save,
                              onTap: _busy ? null : () => _swap(m.name),
                            ),
                          ),
                        ],
                      ],
                    ),
                  ],
                ],
              ),
            ),
          if (next != null)
            Text(t('Next move: {0} at Lv {1}.', [next.$2, next.$1]), textAlign: TextAlign.center, style: quietWords()),
        ],
      );
    },
  );
}

/// One of their caught critters, with the button that makes it their partner.
class MyCritterPage extends StatefulWidget {
  const MyCritterPage({super.key, required this.viewer, required this.number});
  final Viewer viewer;
  final int number;

  @override
  State<MyCritterPage> createState() => _MyCritterPageState();
}

class _MyCritterPageState extends State<MyCritterPage> {
  bool _busy = false;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.viewer,
    builder: (context, _) {
      final n = widget.number;
      final c = critterGuide.critter(n), s = widget.viewer.state;
      if (c == null || s == null) return const KitPage(title: '', child: SizedBox());
      final p = s.partner, mine = p?.num == n;
      final glimmer = mine ? p!.glimmer : s.glimmers.contains(n);
      final level = mine ? p!.level : s.levels[n] ?? 0;
      final partner = p == null ? null : critterGuide.critter(p.num);
      return KitPage(
        title: '${c.no} ${c.name}',
        child: EvenPage(
          spread: MainAxisAlignment.spaceEvenly,
          bottom: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (mine)
                Container(
                  key: const Key('yourPartner'),
                  height: small(context) ? 48 : 56,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: Canopy.accent, width: 2),
                  ),
                  child: Text('✓ ${t('Your Partner')}', style: strongWords(17)),
                )
              else
                BigButton(
                  key: const Key('makePartner'),
                  label: t('Make {0} My Partner', [c.name]),
                  job: Canopy.save,
                  onTap: _busy
                      ? null
                      : () async {
                          setState(() => _busy = true);
                          await makePartner(context, widget.viewer, n, glimmer: glimmer);
                          if (mounted) setState(() => _busy = false);
                        },
                ),
              const SizedBox(height: 8),
              Text(
                mine
                    ? t('Swap its moves from the Partner tab.')
                    : partner == null
                    ? t('You can change partner any time from Critters.')
                    : t('{0} stays in your critters and keeps its level.', [partner.name]),
                textAlign: TextAlign.center,
                style: quietWords(),
              ),
            ],
          ),
          children: [
            Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _Top(
                  num: n,
                  glimmer: glimmer,
                  level: level,
                  share: mine && p!.need > 0 ? p.xp / p.need : null,
                  growsAt: c.growsAt,
                ),
                if (level > 0 && MediaQuery.sizeOf(context).height >= 800) ...[
                  SizedBox(height: _roomy(context) ? 24 : 16),
                  Text(c.entry, style: quietWords(15).copyWith(color: Canopy.text, height: 1.4)),
                ],
              ],
            ),
            // a level that isn't known gives no stats: better none than wrong ones
            if (mine || level > 0)
              Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final (i, w) in _fightSide(
                    context,
                    mine ? p!.stats : critterGuide.statsAt(n, level),
                    mine ? p!.moves : critterGuide.movesAt(n, level),
                  ).indexed) ...[if (i > 0) SizedBox(height: small(context) ? 8 : (_roomy(context) ? 28 : 16)), w],
                ],
              )
            else
              Text(c.entry, style: quietWords(15).copyWith(color: Canopy.text, height: 1.4)),
          ],
        ),
      );
    },
  );
}

/// True when it's on its way.
Future<bool> makePartner(BuildContext context, Viewer v, int number, {bool glimmer = false}) async {
  final why = await v.makePartner(number, glimmer: glimmer);
  if (!context.mounted) return why == null;
  final name = critterGuide.critter(number)?.name ?? '';
  sayHere(
    context,
    why ??
        (v.state?.live == true
            ? t('{0} is on its way to you.', [name])
            : t('Saved. It joins you when {0} is live next.', [v.now?.name ?? ''])),
  );
  return why == null;
}

// Critters -------------------------------------------------------------------------------------------------------------

class _Critters extends StatelessWidget {
  const _Critters({required this.viewer, required this.show, required this.onShow});
  final Viewer viewer;
  final String show;
  final ValueChanged<String> onShow;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final s = viewer.state!, all = critterGuide.all;
    final shown = [
      for (final c in all)
        if (show == 'all' || (show == 'has') == s.numbers.contains(c.number)) c,
    ];
    return PaneSide(
      side: 18,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(height: tight ? 6 : 12),
            Row(
              children: [
                Text(t('{0} of {1}', [s.numbers.length, all.length]), style: strongWords(18)),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(s.title, textAlign: TextAlign.end, style: quietWords(14)),
                ),
              ],
            ),
            const SizedBox(height: 7),
            CritterBar(s.numbers.length / all.length, high: 10),
            if (!tight) ...[
              const SizedBox(height: 7),
              Text(t('Glimmers: {0}', [s.glimmers.length]), style: quietWords()),
            ],
            SizedBox(height: tight ? 8 : 12),
            Picks(items: [('all', t('All')), ('has', t('Caught')), ('not', t('Missing'))], value: show, onPick: onShow),
            const SizedBox(height: 10),
            Expanded(
              child: shown.isEmpty
                  ? QuietNote(show == 'has' ? t('None yet. Catch one on stream.') : t('You caught every one of them!'))
                  : CritterGrid(
                      count: shown.length,
                      levels: true,
                      cell: (i) {
                        final n = shown[i].number, has = s.numbers.contains(n), mine = s.partner?.num == n;
                        return CritterCell(
                          critterGuide,
                          shown[i],
                          known: has || mine,
                          glimmer: s.glimmers.contains(n),
                          ringed: mine,
                          under: mine ? levelWord(s.partner!.level) : CritterCell.had(has, s.levels[n] ?? 0),
                          onTap: has || mine
                              ? () => openPage<void>(context, MyCritterPage(viewer: viewer, number: n))
                              : null,
                        );
                      },
                    ),
            ),
          ],
        ),
      ),
    );
  }
}

// On Stream ------------------------------------------------------------------------------------------------------------

class _OnStream extends StatefulWidget {
  const _OnStream({required this.viewer, required this.onShop});
  final Viewer viewer;
  final VoidCallback onShop;

  @override
  State<_OnStream> createState() => _OnStreamState();
}

class _OnStreamState extends State<_OnStream> {
  bool _busy = false;

  /// The Basket picked, while they still have one of it.
  String? _basket;
  Viewer get v => widget.viewer;

  Future<void> _do(Future<String?> Function() work) async {
    if (_busy) return;
    setState(() => _busy = true);
    final why = await work();
    if (!mounted) return;
    setState(() => _busy = false);
    if (why != null) sayHere(context, why);
  }

  @override
  Widget build(BuildContext context) {
    final s = v.state!, w = s.wild;
    if (v.caught case final got?) return _caught(context, got);
    final c = w == null ? null : critterGuide.all.where((c) => c.name == w.name).firstOrNull;
    if (w == null || c == null || !w.here) return _none(context, s);
    // (an iPhone SE is wide enough for the big rows but too short: the time left has to show above the buttons)
    final tight = small(context) || MediaQuery.sizeOf(context).height < 720;
    final p = s.partner, mine = p == null ? null : critterGuide.critter(p.num);
    final kind = (s.baskets[_basket] ?? 0) > 0 ? _basket : s.basket;
    final left = s.baskets[kind];
    final worn = p?.spentNow ?? false;
    // a folded phone's cover: the two buttons side by side, so the critter's health still fits above them
    final flat = MediaQuery.sizeOf(context).height < 480;
    final send = mine == null || w.health.$2 <= 0
        ? null
        : worn
        ? BigButton(
            key: const Key('healPartner'),
            label: t('Heal {0}', [mine.name]),
            job: Canopy.save,
            onTap: () => showHeal(context, v, onShop: widget.onShop),
          )
        : BigButton(
            key: const Key('sendPartner'),
            label: t('Send {0} In', [mine.name]),
            job: Canopy.save,
            onTap: _busy ? null : () => _do(v.sendPartner),
          );
    final toss = kind == null
        ? BigButton(key: const Key('toShop'), label: t('Get Baskets In The Shop'), twoLines: flat, onTap: widget.onShop)
        : BigButton(
            key: const Key('throwBasket'),
            label: left == null || flat ? t('Throw A Basket') : t('Throw A Basket · {0} Left', [left]),
            job: Canopy.basket,
            onTap: _busy ? null : () => _do(() => v.throwBasket(kind, c.number)),
          );
    // the partner's own row: only where the Basket picks leave room for it
    final row = mine != null && !tight && MediaQuery.sizeOf(context).height >= (s.counted ? 1000 : 860);
    return EvenPage(
      spread: MainAxisAlignment.spaceEvenly,
      gap: 8,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (send != null && flat)
            Row(
              children: [
                Expanded(child: send),
                const SizedBox(width: 10),
                Expanded(child: toss),
              ],
            )
          else ...[
            if (send != null) ...[send, SizedBox(height: tight ? 7 : 11)],
            toss,
          ],
          if (!tight || kind == null || worn) ...[
            const SizedBox(height: 8),
            Text(
              worn && !row && kind != null
                  ? t('It needs some health back before it can help.')
                  : kind == null
                  ? t('You have no Baskets left. Free ones come with your first chat message each day.')
                  : t('Lower its health first and every Basket works better.'),
              textAlign: TextAlign.center,
              style: quietWords(),
            ),
          ],
        ],
      ),
      children: [
        Column(
          children: [
            if (!tight) Text(t("A wild critter is out on {0}'s stream", [v.now?.name ?? '']), style: quietWords(14)),
            CritterArt(critterGuide, c.number, _artSize(context), glimmer: w.glimmer),
            _named(w.name, w.types.isEmpty ? c.types : w.types, c.rarity, w.level, w.glimmer, tight),
            SizedBox(height: tight ? 8 : (_roomy(context) ? 28 : 16)),
            if (w.health.$2 > 0)
              Row(
                children: [
                  Text(t('Health'), style: quietWords(14)),
                  const SizedBox(width: 14),
                  Expanded(child: CritterBar(w.share, high: 10)),
                  const SizedBox(width: 12),
                  Text('${(w.share * 100).round()}%', style: strongWords(15)),
                ],
              ),
            SizedBox(height: tight ? 4 : 8),
            Row(
              children: [
                Expanded(child: Text(t('Leaves In'), style: quietWords(14))),
                CritterCountdown(
                  w.until,
                  onEnd: () {
                    if (mounted) setState(() {});
                  },
                ),
              ],
            ),
          ],
        ),
        if (!flat && s.counted && !(tight && kind == null))
          Group(
            label: t('Pick A Basket'),
            child: BasketPicks(state: s, picked: kind, tight: tight, onPick: (id) => setState(() => _basket = id)),
          ),
        if (row)
          ListCard(
            children: [
              KitRow(
                leading: CritterArt(critterGuide, p!.num, tight ? 32 : 44, glimmer: p.glimmer),
                title: worn ? t('{0} is worn out', [mine.name]) : t('{0} is ready', [mine.name]),
                sub: worn
                    ? t('It needs some health back before it can help.')
                    : _match(mine.types, mine.strong, mine.weak, w.types),
              ),
            ],
          ),
      ],
    );
  }

  double _artSize(BuildContext context) {
    final high = MediaQuery.sizeOf(context).height, counted = widget.viewer.state?.counted ?? false;
    if (_roomy(context)) return high * (counted ? 0.25 : 0.3);
    return (high * (small(context) || high < 720 ? 0.16 : (counted ? 0.19 : 0.24))).clamp(52, 230) -
        (high < 480 ? 18 : 0);
  }

  static String? _match(List<String> own, List<String> strong, List<String> weak, List<String> wild) {
    final good = wild.where(strong.contains).firstOrNull, bad = wild.where(weak.contains).firstOrNull;
    if (good != null && bad == null) return t('{0} is strong against {1}.', [own.first, good]);
    if (bad != null && good == null) return t('{0} is weak to {1}. It will still help.', [own.first, bad]);
    return null;
  }

  Widget _named(String name, List<String> types, String rarity, int level, bool glimmer, bool tight) => Column(
    children: [
      Text(name, textAlign: TextAlign.center, style: strongWords(tight ? 20 : 25)),
      const SizedBox(height: 6),
      Wrap(
        alignment: WrapAlignment.center,
        crossAxisAlignment: WrapCrossAlignment.center,
        spacing: 8,
        runSpacing: 5,
        children: [
          for (final x in types) TypeChip(x),
          Text(
            [rarityWord(rarity), if (level > 0) levelWord(level), if (glimmer) 'Glimmer'].join(' · '),
            style: quietWords(14),
          ),
        ],
      ),
    ],
  );

  Widget _none(BuildContext context, ViewerState s) {
    final name = v.now?.name ?? '';
    return EvenPage(
      spread: MainAxisAlignment.center,
      children: [
        Column(
          children: [
            CritterArt(critterGuide, 1, small(context) ? 110 : 160),
            const SizedBox(height: 10),
            Text(t('No Critter Out Right Now'), textAlign: TextAlign.center, style: strongWords(21)),
            const SizedBox(height: 6),
            Text(
              !s.live
                  ? t("{0} isn't live. Critters come by during the stream.", [name])
                  : !s.plays
                  ? t("{0} doesn't have Critter Catch on right now.", [name])
                  : t('{0} is live. One shows up every few minutes.', [name]),
              textAlign: TextAlign.center,
              style: quietWords(15),
            ),
          ],
        ),
      ],
    );
  }

  Widget _caught(BuildContext context, Caught got) {
    final tight = small(context);
    final s = v.state!, c = critterGuide.critter(got.num), p = s.partner;
    if (c == null) return const SizedBox();
    final mine = p == null ? null : critterGuide.critter(p.num);
    return EvenPage(
      spread: MainAxisAlignment.spaceEvenly,
      bottom: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          BigButton(
            key: const Key('makePartner'),
            label: t('Make {0} My Partner', [c.name]),
            job: Canopy.save,
            onTap: _busy
                ? null
                : () async {
                    setState(() => _busy = true);
                    final went = await makePartner(context, v, got.num, glimmer: got.glimmer);
                    if (mounted) setState(() => _busy = false);
                    if (went) v.doneCaught();
                  },
          ),
          SizedBox(height: tight ? 7 : 11),
          BigButton(
            key: const Key('keepPartner'),
            label: mine == null ? t('Done') : t('Keep {0}', [mine.name]),
            onTap: v.doneCaught,
          ),
          if (!tight) ...[
            const SizedBox(height: 8),
            Text(t('You can change partner any time from Critters.'), textAlign: TextAlign.center, style: quietWords()),
          ],
        ],
      ),
      children: [
        Column(
          children: [
            if (!tight) Text(t('Your Basket worked'), style: quietWords(14)),
            CritterArt(critterGuide, got.num, _artSize(context), glimmer: got.glimmer),
            _named(t('You Caught {0}!', [c.name]), c.types, c.rarity, got.level, got.glimmer, tight),
          ],
        ),
        ListCard(
          children: [
            KitRow(
              title: t('{0} of {1}', [s.numbers.length, critterGuide.all.length]),
              sub: got.fresh
                  ? t('{0} is new in your critters', [c.name])
                  : t('{0} is now a Glimmer in your critters', [c.name]),
              keepSub: true,
            ),
            if (mine != null)
              KitRow(
                leading: CritterArt(critterGuide, p!.num, tight ? 32 : 44, glimmer: p.glimmer),
                title: t('Partner now: {0}', [mine.name]),
                sub: levelWord(p.level),
              ),
          ],
        ),
      ],
    );
  }
}
