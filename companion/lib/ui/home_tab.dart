// Home (Petal phone v2, user 2026-12-22): what viewers see now, a swipe of blooms, a peek at chat, three big mutes, and
// Go Live (or Clip and Mark while live). This Phone Only: what the phone shows, its places and its checks.
import 'dart:async';
import 'dart:math' show max, min;
import 'dart:typed_data';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/finder.dart';
import '../api/anywhere_rules.dart';
import '../api/model.dart';
import '../feel.dart';
import '../golive/handoff_sheet.dart' show canHandOff, showHandoff;
import '../golive/go_sheet.dart';
import '../golive/live_screens.dart' show saverName;
import '../golive/net_check.dart';
import '../golive/phone_details.dart';
import '../golive/phone_live.dart';
import '../golive/places_page.dart';
import '../golive/setup.dart' show showKeySheet;
import '../golive/sign_in_again.dart';
import '../golive/place_sheets.dart' show showOwnSheet;
import '../i18n.dart';
import '../log.dart';
import 'chat_tab.dart' show PlatformMark;
import 'deck_tab.dart' show Dashed;
import 'details_sheet.dart';
import 'form.dart' show onDevice, tabletScreen, thisDevice;
import 'kit.dart';
import 'me_tab.dart' show linkWords, showStreamFrom;
import 'my_buttons.dart';
import 'raised.dart';
import 'away_ui.dart' show AwayBar;
import 'anywhere_ui.dart';
import 'theme.dart';
import 'tour.dart';

class HomeTab extends StatelessWidget {
  const HomeTab({super.key, this.model, this.onChat, this.shown = true, this.tablet = false, this.awayBar = true});
  final CompanionModel? model;

  /// Opens the Chat tab (null where Chat already has its own pane).
  final VoidCallback? onChat;

  /// This tab is the one on screen (the preview only asks the PC then).
  final bool shown;

  /// A tablet's side: every bloom, New Bloom, and On Air where it's tall.
  final bool tablet;

  /// Away Mode's bar under the head (off where the two sides share one).
  final bool awayBar;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([goSetup, ?model]),
    builder: (context, _) => !pcRuns(model)
        ? PhoneHome(model: model)
        : AnywhereStatePage.showsFor(model!)
        ? AnywhereStatePage(model: model!)
        : _PcHome(model: model!, onChat: onChat, shown: shown, tablet: tablet, awayBar: awayBar),
  );
}

/// The words at the top left: a small line and the big one under it.
class _Head extends StatelessWidget {
  const _Head({required this.small, required this.big, required this.children, this.anywhere = false});
  final String small, big;
  final bool anywhere; // the globe "Anywhere" takes the small line's place
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tight = _tight(context);
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              if (anywhere)
                AnywhereMark(size: tight ? 12.5 : 14)
              else
                OneLine(
                  small,
                  least: 0.75,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 12.5 : 14, color: Canopy.muted),
                ),
              // a long bloom name takes two lines, a little smaller, and is never cut (Petal)
              FitName(
                big,
                least: 0.7,
                style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: tight ? 20 : 26,
                  height: 1.15,
                  color: Canopy.bright,
                ),
              ),
            ],
          ),
        ),
        for (final c in children) ...[const SizedBox(width: 8), c],
      ],
    );
  }
}

bool _tight(BuildContext context) => small(context);

class _PcHome extends StatefulWidget {
  const _PcHome({required this.model, this.onChat, required this.shown, required this.tablet, this.awayBar = true});
  final CompanionModel model;
  final VoidCallback? onChat;
  final bool shown, tablet, awayBar;

  @override
  State<_PcHome> createState() => _PcHomeState();
}

class _PcHomeState extends State<_PcHome> with WidgetsBindingObserver {
  CompanionModel get m => widget.model;
  final pages = PageController();
  int page = 0;
  bool busy = false, _asking = false, _seen = true;
  Uint8List? picture;
  String? shape;

  /// The last picture of each bloom that was on air here, for its tile (kept in memory only). Blooms that weren't
  /// on air have no picture: asking for one would wake their cameras.
  static final _seenOn = Expando<Map<String, Uint8List>>();
  Map<String, Uint8List> get _tiles => _seenOn[m] ??= {}; // each PC's own, gone with it
  Timer? _poll, _soon;
  String _onAir = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    m.addListener(_changed);
    homeSounds.load();
    _poll = Timer.periodic(const Duration(seconds: 5), (_) => _look());
    WidgetsBinding.instance.addPostFrameCallback((_) => _look());
    if (m.link == Link.connected && pcPlaces.missing(m)) pcPlaces.load(m);
  }

  @override
  void didUpdateWidget(_PcHome old) {
    super.didUpdateWidget(old);
    if (!old.shown && widget.shown) _look();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _seen = state == AppLifecycleState.resumed || state == AppLifecycleState.inactive;
    if (state == AppLifecycleState.resumed) _look();
  }

  void _changed() {
    final now = [for (final b in m.blooms) '${b.id}${b.onAir}'].join();
    if (now != _onAir) {
      _onAir = now;
      _soon?.cancel();
      _soon = Timer(const Duration(milliseconds: 900), _look); // after the transition
    }
    if (m.link == Link.connected && pcPlaces.missing(m)) pcPlaces.load(m);
  }

  Future<void> _look() async {
    if (_asking || !_seen || !widget.shown || !mounted || m.link != Link.connected || PhoneLog.away.value) return;
    if (ModalRoute.of(context)?.isCurrent == false) return;
    _asking = true;
    final wanted = _shape;
    final bloom = _now(wanted);
    final got = await m.preview(shape: wanted);
    _asking = false;
    if (!mounted || got == null) return;
    setState(() {
      picture = got;
      if (bloom != null && bloom.id == _now(wanted)?.id) _tiles[bloom.id] = got;
      _tiles.removeWhere((id, _) => !m.blooms.any((b) => b.id == id)); // deleted on the PC
    });
  }

  String get _shape => shape ?? (m.shapes.isEmpty || m.shapes.contains('horizontal') ? 'horizontal' : 'vertical');
  Bloom? _now(String shape) =>
      m.blooms.where((b) => b.onAir.contains(shape)).firstOrNull ??
      m.blooms.where((b) => b.onAir.isNotEmpty).firstOrNull;

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    m.removeListener(_changed);
    _poll?.cancel();
    _soon?.cancel();
    pages.dispose();
    super.dispose();
  }

  void _say(String text) {
    if (!mounted) return; // the PC answered after this page closed
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _run(String action, [Map<String, dynamic> data = const {}]) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      await m.client.ask(action, data);
    } on ApiError catch (e) {
      _say(e.message);
    } catch (e) {
      _say('$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _clip() {
    Buzz.lightImpact();
    m.client.ask('clip.save').then((r) {
      _say(r['clip'] == true ? t('Saving a clip.') : '${r['note'] ?? t("Couldn't save a clip.")}');
    }, onError: (Object e) => _say('$e'));
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([homeSounds, pcPlaces]),
    builder: (context, _) {
      final connected = m.link == Link.connected;
      final bloom = _now(_shape);
      return LayoutBuilder(
        builder: (context, box) {
          // a short phone (iPhone SE) gets the small sizes too, so Clip and Mark stay above the tab bar
          final tight =
              _tight(context) || box.maxHeight < 560 * (0.55 + 0.45 * MediaQuery.textScalerOf(context).scale(1));
          final side = tight ? 14.0 : 18.0;
          final wide = box.maxWidth - side * 2;
          final scale = MediaQuery.textScalerOf(context).scale(1);
          final least = (tight ? 408.0 : 560.0) * (0.55 + 0.45 * scale);
          final peek = widget.onChat != null && box.maxHeight >= 600 * (0.55 + 0.45 * scale);
          // a tablet shows every bloom at once where they fit, and New Bloom after them
          final add = widget.tablet && connected && m.features.contains('bloom.new');
          final tiles = m.blooms.length + (add ? 1 : 0);
          final across = widget.tablet ? max(3, min(tiles, min(6, wide ~/ 92))) : 3;
          final rows = box.maxHeight > 900 ? (tiles / across).ceil().clamp(1, widget.tablet ? 3 : 2) : 1;
          final air = widget.tablet && connected && box.maxHeight > 1000;
          // the height an upright tablet has over goes to the blooms, the card's rows and the mutes, so the gaps
          // between the parts stay the same small ones
          final lines = !air ? 0 : (m.live ? m.health.places.length + 1 : 2);
          final spare = air
              ? max(0.0, box.maxHeight - 420 - wide * 9 / 16 - rows * 96 * scale - lines * 57 * scale)
              : 0.0;
          final grown = min(spare * 0.5 / rows, 60.0);
          final gap = SizedBox(height: tight ? 6 : (air ? 20 : 10));
          final cover = box.maxHeight < 400;
          final fits = box.maxHeight >= least || cover && box.maxHeight >= least - 150;
          // edge to edge under the header; a tablet's keeps its margin and round corners
          final bleeds = !widget.tablet;
          // Away's bar takes room under the head: on a small phone the picture gives it back, so the mics and
          // buttons keep their gaps (Petal)
          final barRoom = tight && m.awayMode && connected && widget.awayBar ? 68.0 : 0.0;
          final most = (bleeds ? box.maxWidth : wide) * 9 / 16 - barRoom;
          final preview = _Preview(
            flat: bleeds,
            picture: connected ? picture : null,
            shape: _shape,
            other: m.shapes.length > 1,
            watching: m.live ? m.viewers : null,
            note: connected ? null : linkWords(m).$1,
            off: connected ? null : _pcOff(),
            onTap: m.shapes.length > 1
                ? () {
                    Buzz.selectionClick();
                    setState(() {
                      shape = _shape == 'vertical' ? 'horizontal' : 'vertical';
                      picture = null;
                    });
                    _look();
                  }
                : null,
          );
          final view = bleeds ? Bleed(child: preview) : preview;
          final head = Container(
            constraints: headHigh(context),
            padding: EdgeInsets.fromLTRB(side, tight ? 6 : 10, side, tight ? 6 : 10),
            decoration: BoxDecoration(
              border: Border(bottom: BorderSide(color: Canopy.edge)),
            ),
            child: _Head(
              anywhere: m.viaAnywhere,
              small: !connected
                  ? linkWords(m).$1
                  : m.live
                  ? t('Showing Now')
                  : t('Ready To Go'),
              big: bloom?.name ?? t('My PC'),
              children: [if ((m.live || m.recording) && !m.pcUnsure) _air(), if (connected) _places()],
            ),
          );
          final all = [
            // a Flip's cover screen: no picture, so the blooms, mutes and buttons are all in sight
            if (cover)
              const SizedBox.shrink()
            else if (fits)
              Flexible(
                child: ConstrainedBox(
                  constraints: BoxConstraints(maxHeight: most),
                  child: view,
                ),
              )
            else
              SizedBox(height: most, child: view),
            gap,
            _blooms(connected, tight, rows, across, add, grown, roomy: fits && !cover),
            if (air) ...[gap, _onAirCard(56 + min(spare * 0.35 / lines, 34))],
            if (peek) ...[gap, _peek(side)],
            gap,
            _mutes(connected, tight, 62 + min(spare * 0.15, 22)),
            gap,
            _buttons(connected, tight),
          ];
          final inside = Padding(
            padding: EdgeInsets.fromLTRB(side, bleeds && !cover ? 0 : (tight ? 6 : 14), side, tight ? 8 : 14),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: all,
            ),
          );
          return PaneSide(
            side: side,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                head,
                // Away Mode's amber bar, under the head as on Petal's board 2
                if (m.awayMode && connected && widget.awayBar) AwayBar(m),
                Expanded(child: fits ? inside : SingleChildScrollView(child: inside)),
              ],
            ),
          );
        },
      );
    },
  );

  Widget _air() => GestureDetector(
    key: const Key('homeAir'),
    onTap: () => showOnAir(context, m),
    child: Ticking(
      key: tourKeys['air'],
      build: () => OnAirPill(
        label: m.live
            ? clock(DateTime.now().difference(m.liveSince!))
            : m.recordPaused
            ? t('REC PAUSED')
            : t('REC {0}', [clock(DateTime.now().difference(m.recordSince ?? DateTime.now()))]),
        filled: m.live,
      ),
    ),
  );

  Widget _places() {
    final states = m.health.places;
    final n = m.live ? states.length : pcPlaces.list.where((p) => p.on).length;
    if (n == 0 && !m.live && !pcPlaces.loaded) return const SizedBox.shrink();
    final bad = m.live && states.any((p) => p['state'] != 'live');
    final words = n == 1 ? t('1 Place') : t('{0} Places', [n]);
    // live, the time is there too: with little room or long words only the number, so the bloom's name fits
    final wide = MediaQuery.sizeOf(context).width;
    final short = m.live && (_tight(context) || wide < 400 || wide < 480 && words.length > 9);
    return Semantics(
      key: tourKeys['places'],
      button: true,
      label: words,
      child: SmallButton(
        key: const Key('homePlaces'),
        flat: true,
        icon: Icons.circle,
        iconColor: bad ? Canopy.warn : (n == 0 ? Canopy.muted : const Color(0xFF1FC469)),
        label: short ? '$n' : words,
        onTap: () => m.live ? showOnAir(context, m) : openPage(context, PlacesPage(model: m)),
      ),
    );
  }

  Widget _blooms(bool connected, bool tight, int rows, int across, bool add, double grown, {bool roomy = false}) {
    final blooms = m.blooms;
    // every tile's name gets the lines the longest one needs: pictures level, names lined up at the top (Petal)
    return LayoutBuilder(
      builder: (context, box) {
        final lines = tileNameLines(context, blooms.map((b) => b.name), (box.maxWidth - 9 * (across - 1)) / across);
        return _bloomPages(blooms, connected, tight, rows, across, add, grown, lines, roomy);
      },
    );
  }

  Widget _bloomPages(
    List<Bloom> blooms,
    bool connected,
    bool tight,
    int rows,
    int across,
    bool add,
    double grown,
    int lines,
    bool roomy,
  ) {
    if (!roomy) lines = min(lines, 2); // no room to grow: the name takes it from the picture, as before
    final tiles = [for (final b in blooms) _tile(b, connected, lines), if (add) _NewBloomTile(onTap: _newBloom)];
    final each = across * rows;
    final count = (tiles.length / each).ceil();
    final words = MediaQuery.textScalerOf(context).scale(13) * 1.25;
    // the picture keeps one height whatever the names' length, the row grows for a wrapped name (Petal's review 9),
    // where the preview above can give the room; on a cover screen or a phone held sideways the picture gives it
    final tall = (tight ? 50.0 : 66.0 + grown) + 5 + words * (roomy ? lines : 1);
    return Column(
      key: tourKeys['blooms'],
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        InkWell(
          key: const Key('allBlooms'),
          borderRadius: BorderRadius.circular(8),
          onTap: blooms.isEmpty ? null : () => _all(connected),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 3),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    t('Blooms'),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 15 : 17, color: Canopy.bright),
                  ),
                ),
                if (blooms.isNotEmpty) ...[
                  Text(
                    blooms.length == 1 ? t('1 Bloom') : t('{0} Blooms', [blooms.length]),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: Canopy.muted),
                  ),
                  const SizedBox(width: 5),
                  Icon(Icons.chevron_right_rounded, size: 19, color: Canopy.muted),
                ],
              ],
            ),
          ),
        ),
        SizedBox(height: tight ? 2 : 5),
        if (tiles.isEmpty)
          Container(
            height: tall,
            alignment: Alignment.center,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            decoration: BoxDecoration(
              color: Canopy.card,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: Canopy.sectionEdge),
            ),
            child: Text(
              connected
                  ? t('Add a bloom in SprigCast and it shows here.')
                  : t('Your blooms show here when SprigCast is connected.'),
              textAlign: TextAlign.center,
              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Canopy.text),
            ),
          )
        else
          SizedBox(
            height: tall * rows + (rows - 1) * 9,
            child: PageView.builder(
              controller: pages,
              itemCount: count,
              onPageChanged: (i) {
                Buzz.selectionClick();
                setState(() => page = i);
              },
              itemBuilder: (context, p) => Column(
                children: [
                  for (var r = 0; r < rows; r++) ...[
                    if (r > 0) const SizedBox(height: 9),
                    SizedBox(
                      height: tall,
                      child: Row(
                        children: [
                          for (var i = 0; i < across; i++) ...[
                            if (i > 0) const SizedBox(width: 9),
                            Expanded(
                              child: tiles.elementAtOrNull(p * each + r * across + i) ?? const SizedBox.shrink(),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        if (count > 1) ...[SizedBox(height: tight ? 4 : 8), Dots(count: count, at: page.clamp(0, count - 1))],
      ],
    );
  }

  Future<void> _newBloom() async {
    final name = await showKitSheet<String>(context, (context) => const _NewBloomSheet());
    if (name != null) await _run('bloom.new', {'name': name});
  }

  /// A tall tablet has room for what a phone keeps behind the timer: live, how each place is doing; before that,
  /// what the stream needs.
  Widget _onAirCard(double row) {
    const good = Color(0xFF1FC469);
    Widget dot(Color color) => Icon(Icons.circle, size: 13, color: color);
    final places = pcPlaces.list.where((p) => p.on).toList();
    return Group(
      key: const Key('homeOnAir'),
      label: m.live ? t('On Air') : t('Before You Go'),
      child: RowsAtLeast(
        least: row,
        child: ListCard(
          children: m.live
              ? airRows(m)
              : [
                  KitRow(
                    leading: Icon(Icons.desktop_windows_rounded, color: Canopy.text),
                    title: t('My PC'),
                    value: linkWords(m).$1,
                    trailing: dot(good),
                  ),
                  KitRow(
                    leading: Icon(Icons.sensors_rounded, color: Canopy.text),
                    title: t('Places'),
                    value: places.isEmpty ? t('None') : '${places.length}',
                    trailing: dot(places.isEmpty ? Canopy.warn : good),
                    onTap: () => openPage(context, PlacesPage(model: m)),
                  ),
                ],
        ),
      ),
    );
  }

  Widget _tile(Bloom b, bool connected, int lines) => BloomTile(
    bloom: b,
    nameLines: lines,
    picture: _tiles[b.id],
    live: m.live,
    onTap: connected && !busy
        ? () {
            Buzz.selectionClick();
            _run('bloom.show', {'bloom': b.id, 'shape': 'both'});
          }
        : null,
    onHold: connected && b.shapes.length > 1 ? () => _shapes(b) : null,
  );

  /// Hold a bloom with both shapes: show it on one canvas only.
  Future<void> _shapes(Bloom b) {
    Buzz.mediumImpact();
    return showKitSheet<void>(
      context,
      (context) => KitSheet(
        title: b.name,
        sub: t('Show it on'),
        children: [
          ListCard(
            children: [
              for (final (id, name, icon) in [
                ('both', t('Both'), Icons.dashboard_rounded),
                ('horizontal', t('Horizontal'), Icons.crop_landscape_rounded),
                ('vertical', t('Vertical'), Icons.crop_portrait_rounded),
              ])
                KitRow(
                  key: Key('showOn-$id'),
                  leading: KitTile(icon, Canopy.add, size: 34),
                  title: name,
                  trailing: (id == 'both' ? b.shapes.every(b.onAir.contains) : b.onAir.contains(id))
                      ? Icon(Icons.check_rounded, color: Canopy.accent)
                      : const SizedBox.shrink(),
                  onTap: () {
                    Navigator.pop(context);
                    _run('bloom.show', {'bloom': b.id, 'shape': id});
                  },
                ),
            ],
          ),
        ],
      ),
    );
  }

  /// "7 Blooms": every one in a list.
  Future<void> _all(bool connected) => showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: m,
      builder: (context, _) => KitSheet(
        title: t('Blooms'),
        sub: m.blooms.any((b) => b.shapes.length > 1) ? t('Hold one to show it on one shape only') : null,
        closeLabel: t('Done'),
        children: [
          ListCard(
            children: [
              for (final b in m.blooms)
                GestureDetector(
                  onLongPress: connected && b.shapes.length > 1 ? () => _shapes(b) : null,
                  child: KitRow(
                    key: Key('bloom-${b.id}'),
                    title: b.name,
                    // a bloom with both shapes that shows on one canvas only says which
                    sub: b.onAir.isEmpty
                        ? null
                        : !b.shapes.every(b.onAir.contains)
                        ? (b.onAir.contains('vertical') ? t('On Vertical') : t('On Horizontal'))
                        : m.live
                        ? t('On Air')
                        : t('Showing now'),
                    subColor: m.live ? Canopy.live : null,
                    keepSub: true,
                    trailing: b.onAir.isNotEmpty
                        ? Icon(Icons.check_rounded, color: Canopy.accent)
                        : const SizedBox.shrink(),
                    onTap: connected ? () => _run('bloom.show', {'bloom': b.id, 'shape': 'both'}) : null,
                  ),
                ),
            ],
          ),
        ],
      ),
    ),
  );

  /// The two newest lines viewers wrote (user 2026-12-22: never yours, a bot's or an ignored one's).
  Widget _peek(double side) {
    final lines = m.chat.reversed.where((l) => l.fromViewer).take(2).toList().reversed.toList();
    return GestureDetector(
      key: const Key('chatPeek'),
      behavior: HitTestBehavior.opaque,
      onTap: widget.onChat,
      onVerticalDragEnd: (d) {
        if ((d.primaryVelocity ?? 0) < -200) widget.onChat?.call();
      },
      child: Bleed(
        child: Container(
          padding: EdgeInsets.symmetric(horizontal: side, vertical: 9),
          decoration: BoxDecoration(
            border: Border.symmetric(horizontal: BorderSide(color: Canopy.edge)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              for (var i = 0; i < 2; i++) ...[
                if (i > 0) const SizedBox(height: 6),
                i < lines.length
                    ? Row(
                        children: [
                          PlatformMark(platform: lines[i].platform, size: 20),
                          const SizedBox(width: 9),
                          Expanded(
                            child: Text.rich(
                              TextSpan(
                                children: [
                                  TextSpan(
                                    text: '${lines[i].user}  ',
                                    style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.accent),
                                  ),
                                  TextSpan(text: lines[i].text),
                                ],
                              ),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Canopy.bright),
                            ),
                          ),
                        ],
                      )
                    : Text(
                        lines.isEmpty && i == 0 ? t('Chat from your viewers shows here.') : '',
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14.5, color: Canopy.muted),
                      ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  Widget _mutes(bool connected, bool tight, double disc) {
    final sounds = homeSounds.pick(m.sounds);
    if (sounds.isEmpty) {
      return Text(
        connected ? t('Add a mic or a sound in SprigCast and it shows here.') : '',
        key: tourKeys['mutes'],
        textAlign: TextAlign.center,
        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: Canopy.muted),
      );
    }
    return Row(
      key: tourKeys['mutes'],
      mainAxisAlignment: MainAxisAlignment.spaceAround,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final (i, s) in sounds.indexed)
          Expanded(
            child: MuteDisc(
              key: Key('mute-${s.id}'),
              sound: s,
              size: tight ? 50 : disc,
              // On and Muted on every upright phone, never colour alone (Petal's review 9); only a phone held sideways
              // or a flip's cover screen has no height for them
              words: !tight || MediaQuery.sizeOf(context).height >= 500,
              known: !m.pcUnsure,
              onTap: connected
                  ? () {
                      Buzz.lightImpact(); // a mute is felt, not just seen
                      m.client.ask('sound.toggle', {'sound': s.id}).catchError((Object e) {
                        _say('$e');
                        return <String, dynamic>{};
                      });
                    }
                  : null,
              onHold: connected ? () => showVolume(context, m, s.id, slot: i) : null,
            ),
          ),
      ],
    );
  }

  /// True when one of [labels] wouldn't fit its share of the row at full size with its picture.
  bool _wouldShrink(List<String> labels, double wide, bool tight) {
    if (labels.length < 2) return false;
    final each = (wide - 10 * (labels.length - 1)) / labels.length - 32 - 30; // padding, picture + gap
    final style = DefaultTextStyle.of(context).style
        .merge(TextStyle(fontWeight: FontWeight.w800, fontSize: tight ? 17 : 18.5));
    for (final l in labels) {
      final p = TextPainter(
        text: TextSpan(text: l, style: style),
        textDirection: Directionality.of(context),
        textScaler: MediaQuery.textScalerOf(context),
      )..layout();
      final over = p.width > each;
      p.dispose();
      if (over) return true;
    }
    return false;
  }

  /// What the picture area says once the PC has had its first chance to answer (Petal's review 2): open
  /// SprigCast, or join its Wi-Fi when this phone is off Wi-Fi and can't reach it from anywhere. While it
  /// connects, and on the away pages, Pip and the link words stay.
  Widget? _pcOff() {
    final off = pcOffSays(m);
    if (off == null) return null;
    final blocked = off == PcOff.localNetwork;
    return FittedBox(
      fit: BoxFit.scaleDown,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          key: const Key('homePcOff'),
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              off == PcOff.openSprigCast ? Icons.desktop_windows_outlined : Icons.wifi_rounded,
              size: 46,
              color: const Color(0xFFF7C868), // the area is dark in Light too (Petal)
            ),
            const SizedBox(height: 8),
            Text(
              switch (off) {
                PcOff.joinWifi => t("Join Your PC's Wi-Fi"),
                PcOff.localNetwork => t('Turn On Local Network'),
                PcOff.openSprigCast => t('Open SprigCast On Your PC'),
              },
              // the picture area is dark in either look (Petal)
              style: const TextStyle(color: Color(0xFFE9F2EC), fontWeight: FontWeight.w900, fontSize: 17),
            ),
            const SizedBox(height: 4),
            Text(
              blocked
                  ? onDevice(
                      t('Your iPhone needs it to find SprigCast.'),
                      ipad: t('Your iPad needs it to find SprigCast.'),
                      tablet: t('Your iPad needs it to find SprigCast.'),
                    )
                  : onDevice(
                      t('This phone connects by itself.'),
                      ipad: t('This iPad connects by itself.'),
                      tablet: t('This tablet connects by itself.'),
                    ),
              style: const TextStyle(color: Color(0xFFB4C7BC), fontSize: 13),
            ),
            if (blocked) ...[
              const SizedBox(height: 12),
              SmallButton(
                key: const Key('homeOpenSettings'),
                icon: Icons.settings_rounded,
                label: t('Open Settings'),
                onTap: PcFinder.openSettings,
              ),
            ] else if (GoSetup.supported) ...[
              const SizedBox(height: 12),
              SmallButton(
                key: const Key('homeFromPhone'),
                icon: Icons.smartphone_rounded,
                label: onDevice(
                  t('Go Live From This Phone'),
                  ipad: t('Go Live From This iPad'),
                  tablet: t('Go Live From This Tablet'),
                ),
                onTap: () => showStreamFrom(context, m),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buttons(bool connected, bool tight) =>
      LayoutBuilder(builder: (context, box) => _buttonRow(connected, tight, box.maxWidth));

  Widget _buttonRow(bool connected, bool tight, double wide) {
    // three in a row on a small phone, or wherever one word would shrink: no icons, so all the words
    // keep one size (Petal)
    final clip = m.ruleFor('clip.save') != AwayRule.homeOnly, away = m.canAwayMode && !m.awayMode;
    final three = m.live && clip && away;
    final plain =
        m.live &&
        (three && tight || _wouldShrink([if (clip) t('Clip'), t('Mark'), if (away) t('Away|mode')], wide, tight));
    return Row(
      key: tourKeys['go'],
      children: [
        if (m.live) ...[
          // Clip is home only from anywhere (the PC's away rules): Mark takes the whole row
          if (m.ruleFor('clip.save') != AwayRule.homeOnly) ...[
            Expanded(
              child: BigButton(
                key: const Key('homeClip'),
                icon: plain ? null : Icons.content_cut_rounded,
                narrow: plain,
                label: t('Clip'),
                onTap: connected ? _clip : null,
              ),
            ),
            const SizedBox(width: 10),
          ],
          Expanded(
            child: BigButton(
              key: const Key('homeMark'),
              icon: plain ? null : Icons.flag_rounded,
              narrow: plain,
              label: t('Mark'),
              onTap: connected && (m.recording || m.features.contains('stream.marker')) ? () => markNow(m, _say) : null,
            ),
          ),
          // Away Mode: one tap, as set on the PC; while away the amber bar has Back instead (Petal's board 2)
          if (m.canAwayMode && !m.awayMode) ...[
            const SizedBox(width: 10),
            Expanded(
              child: BigButton(
                key: const Key('homeAway'),
                icon: plain ? null : Icons.bedtime_outlined,
                narrow: plain,
                label: t('Away|mode'),
                onTap: connected ? () => m.goAway().catchError((Object e) => _say('$e')) : null,
              ),
            ),
          ],
        ] else ...[
          Expanded(
            flex: 2,
            child: BigButton(
              key: const Key('homeRecord'),
              icon: m.recording ? Icons.stop_rounded : Icons.fiber_manual_record_rounded,
              iconColor: const Color(0xFFE5343E),
              label: m.recording ? t('Stop') : t('Record|disc'),
              onTap: connected ? () => recordTap(context, m, _say) : null,
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            flex: 3,
            child: BigButton(
              key: const Key('homeGo'),
              icon: Icons.sensors_rounded,
              label: t('Go Live'),
              job: Canopy.save,
              // dim until the PC answers, unless this phone streams by itself (Petal's review 2)
              onTap: connected || !pcRuns(m) ? () => showGoLive(context, m) : null,
            ),
          ),
        ],
      ],
    );
  }
}

/// Builds again each second, only its own words.
/// Draws only itself again each second (a running clock), and rests while the app is out of sight.
class Ticking extends StatefulWidget {
  const Ticking({super.key, required this.build});
  final Widget Function() build;

  @override
  State<Ticking> createState() => _TickingState();
}

class _TickingState extends State<Ticking> {
  late final Timer _tick = Timer.periodic(const Duration(seconds: 1), (_) {
    if (mounted && !PhoneLog.away.value) setState(() {});
  });

  @override
  void initState() {
    super.initState();
    _tick;
  }

  @override
  void dispose() {
    _tick.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.build();
}

/// A Twitch stream marker and a recording chapter in one tap; older PCs only mark the recording.
Future<void> markNow(CompanionModel m, void Function(String) say) async {
  Buzz.lightImpact();
  try {
    if (m.features.contains('stream.marker')) {
      final r = await m.client.ask('stream.marker');
      final where = ((r['where'] as List?) ?? const []).map((w) => '$w').toList();
      final on = [if (where.contains('twitch')) 'Twitch', if (where.contains('recording')) t('the recording')];
      say(on.isEmpty ? t('Marked.') : t('Marked on {0}.', [on.join(t(' and '))]));
    } else {
      await m.client.ask('record.chapter');
      say(t('Marker added to the recording.'));
    }
  } catch (e) {
    say('$e');
  }
}

/// Record: starts at once (SprigCast's warnings first, when it has any); stopping asks.
Future<void> recordTap(BuildContext context, CompanionModel m, void Function(String) say) async {
  Buzz.lightImpact();
  if (m.recording) {
    final yes = await showKitSheet<bool>(
      context,
      (context) => KitSheet(
        leading: const KitTile(Icons.fiber_manual_record_rounded, Color(0xFFE5343E)),
        title: t('Stop Recording?'),
        sub: t('The file is saved and closed.'),
        // from anywhere a hold (Petal's link board): a stray tap never stops the recording from afar
        bottom: m.viaAnywhere
            ? HoldButton(
                key: const Key('recordStop'),
                label: t('Hold To Stop Recording'),
                icon: Icons.stop_rounded,
                job: Canopy.remove,
                onHeld: () => Navigator.pop(context, true),
              )
            : BigButton(
                key: const Key('recordStop'),
                label: t('Stop Recording'),
                job: Canopy.remove,
                onTap: () => Navigator.pop(context, true),
              ),
        children: const [],
      ),
    );
    if (yes == true) {
      await m.client.ask('record.stop', const {}, m.viaAnywhere).then((_) {}, onError: (Object e) => say('$e'));
    }
    return;
  }
  try {
    await m.client.ask('record.start');
  } on ApiError catch (e) {
    if (e.code != 'doctor_warnings' || !context.mounted) return say(e.message);
    final said = [for (final w in (e.extra['warnings'] as List?) ?? const []) w is Map ? '${w['message'] ?? w}' : '$w'];
    showWarnings(
      context,
      t('Before You Record'),
      said.isEmpty ? [e.message] : said,
      () => m.client.ask('record.start', {'force': true}).then((_) {}, onError: (Object e) => say('$e')),
    );
  } catch (e) {
    say('$e');
  }
}

/// What viewers see now.
class _Preview extends StatelessWidget {
  const _Preview({
    required this.picture,
    required this.shape,
    required this.other,
    this.watching,
    this.note,
    this.onTap,
    this.flat = false,
    this.off,
  });

  /// In place of Pip while the PC doesn't answer (Petal's review 2).
  final Widget? off;

  /// Edge to edge: square corners and one line under it.
  final bool flat;
  final Uint8List? picture;
  final String shape;
  final bool other;
  final int? watching;
  final String? note;
  final VoidCallback? onTap;

  Widget _tag(IconData? icon, String words) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
    decoration: BoxDecoration(color: const Color(0xB3000000), borderRadius: BorderRadius.circular(999)),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (icon != null) ...[Icon(icon, size: 15, color: Colors.white), const SizedBox(width: 5)],
        Text(
          words,
          style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 13),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Semantics(
    image: true,
    label: t('What viewers see now'),
    child: GestureDetector(
      key: const Key('homePreview'),
      onTap: onTap,
      child: Container(
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(
          color: const Color(0xFF0A1410),
          borderRadius: flat ? null : BorderRadius.circular(16),
          border: flat ? Border(bottom: BorderSide(color: Canopy.edge)) : Border.all(color: Canopy.sectionEdge),
        ),
        child: Stack(
          fit: StackFit.expand,
          children: [
            if (picture != null)
              Image.memory(picture!, fit: BoxFit.contain, gaplessPlayback: true, filterQuality: FilterQuality.medium)
            else if (off != null)
              Center(child: off)
            else
              Center(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Image.asset('assets/pip/idle.png', height: 84),
                      const SizedBox(height: 4),
                      Text(
                        note ?? t('Getting the picture…'),
                        style: const TextStyle(color: Color(0xFFCFE3D8), fontWeight: FontWeight.w800, fontSize: 14.5),
                      ),
                    ],
                  ),
                ),
              ),
            if (watching != null)
              Positioned(left: 10, top: 10, child: _tag(null, t('{0} Watching', [shortCount(watching!)]))),
            if (other)
              Positioned(
                right: 10,
                top: 10,
                child: _tag(
                  shape == 'vertical' ? Icons.crop_portrait_rounded : Icons.crop_landscape_rounded,
                  shape == 'vertical' ? t('Vertical') : t('Horizontal'),
                ),
              ),
          ],
        ),
      ),
    ),
  );
}

/// One bloom: its last picture (or its shape), its name, a ring when viewers see it.
/// After the last bloom on a tablet: makes an empty one.
class _NewBloomTile extends StatelessWidget {
  const _NewBloomTile({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: t('New Bloom'),
    excludeSemantics: true,
    child: GestureDetector(
      key: const Key('newBloom'),
      behavior: HitTestBehavior.opaque,
      onTap: onTap,
      child: Column(
        children: [
          Expanded(
            child: CustomPaint(
              painter: Dashed(Canopy.muted.withValues(alpha: 0.6)),
              child: SizedBox.expand(child: Icon(Icons.add_rounded, color: Canopy.text, size: 26)),
            ),
          ),
          const SizedBox(height: 5),
          OneLine(
            t('New Bloom'),
            least: 0.75,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: Canopy.text),
          ),
        ],
      ),
    ),
  );
}

/// The new bloom's name; what goes in it is added on the PC.
class _NewBloomSheet extends StatefulWidget {
  const _NewBloomSheet();

  @override
  State<_NewBloomSheet> createState() => _NewBloomSheetState();
}

class _NewBloomSheetState extends State<_NewBloomSheet> {
  final name = TextEditingController();

  @override
  void dispose() {
    name.dispose();
    super.dispose();
  }

  void _add() => Navigator.pop(context, name.text.trim());

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: name,
    builder: (context, _) => KitSheet(
      title: t('New Bloom'),
      sub: t('It starts empty. Add sprigs to it on your PC.'),
      bottom: BigButton(
        key: const Key('newBloomAdd'),
        icon: Icons.add_rounded,
        label: t('Add Bloom'),
        job: Canopy.save,
        onTap: name.text.trim().isEmpty ? null : _add,
      ),
      children: [
        Group(
          label: t('Name'),
          keep: true,
          child: TextField(
            key: const Key('newBloomName'),
            controller: name,
            autofocus: true,
            maxLength: 40,
            textCapitalization: TextCapitalization.words,
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
            decoration: kitBox(hint: 'Just Chatting', counter: ''),
            onSubmitted: (_) => name.text.trim().isEmpty ? null : _add(),
          ),
        ),
      ],
    ),
  );
}

const tileNameStyle = TextStyle(fontWeight: FontWeight.w800, fontSize: 13, height: 1.25);

/// How many lines the longest bloom name takes in a tile [width] wide: 1, 2, or 3 for one that shrinks to fit.
int tileNameLines(BuildContext context, Iterable<String> names, double width) {
  final base = DefaultTextStyle.of(context).style.merge(tileNameStyle);
  var lines = 1;
  for (final n in names) {
    final p = TextPainter(
      text: TextSpan(text: n, style: base),
      maxLines: 1,
      textDirection: Directionality.of(context),
      textScaler: MediaQuery.textScalerOf(context),
    )..layout(maxWidth: width);
    final over = p.didExceedMaxLines || p.width > width;
    p.dispose();
    if (!over) continue;
    // two lines at full size, or three at the smallest (FitName's floor) for a very long one
    final two = TextPainter(
      text: TextSpan(text: n, style: base),
      maxLines: 2,
      textDirection: Directionality.of(context),
      textScaler: MediaQuery.textScalerOf(context),
    )..layout(maxWidth: width);
    final fits = !two.didExceedMaxLines;
    two.dispose();
    lines = max(lines, fits ? 2 : 3);
  }
  return lines;
}

class BloomTile extends StatelessWidget {
  const BloomTile({
    super.key,
    required this.bloom,
    this.picture,
    required this.live,
    this.onTap,
    this.onHold,
    this.nameLines = 1,
  });
  final Bloom bloom;

  /// Lines the name gets, the same for every tile beside it, so the pictures stay level (Petal).
  final int nameLines;
  final Uint8List? picture;
  final bool live;
  final VoidCallback? onTap, onHold;

  @override
  Widget build(BuildContext context) {
    final on = bloom.onAir.isNotEmpty;
    // a bloom with both shapes that shows on one canvas only says which (user 2026-12-09)
    final half = on && !bloom.shapes.every(bloom.onAir.contains)
        ? (bloom.onAir.contains('vertical') ? t('Vertical') : t('Horizontal'))
        : null;
    return Semantics(
      button: true,
      selected: on,
      label: [bloom.name, if (on) live ? t('On Air') : t('Showing now'), ?half].join(', '),
      excludeSemantics: true,
      child: GestureDetector(
        key: Key('tile-${bloom.id}'),
        behavior: HitTestBehavior.opaque,
        onTap: onTap,
        onLongPress: onHold,
        child: Column(
          children: [
            Expanded(
              child: Container(
                width: double.infinity,
                clipBehavior: Clip.antiAlias,
                foregroundDecoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: on ? Canopy.pickRing : Canopy.buttonEdge, width: on ? 3 : 1),
                ),
                decoration: BoxDecoration(color: Canopy.button, borderRadius: BorderRadius.circular(12)),
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    if (picture != null)
                      Image.memory(picture!, fit: BoxFit.cover, gaplessPlayback: true, cacheWidth: 360)
                    else
                      Icon(
                        bloom.shapes.contains('horizontal') || bloom.shapes.isEmpty
                            ? Icons.crop_landscape_rounded
                            : Icons.crop_portrait_rounded,
                        color: Canopy.muted,
                        size: 28,
                      ),
                    if (on && (live || half != null))
                      Positioned(
                        left: 7,
                        top: 7,
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                          decoration: BoxDecoration(
                            color: live ? Canopy.live : const Color(0xB3000000),
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(
                            half ?? t('On Air|badge'),
                            style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 11.5),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 5),
            ConstrainedBox(
              constraints: BoxConstraints(minHeight: MediaQuery.textScalerOf(context).scale(13) * 1.25 * nameLines),
              child: Align(
                alignment: Alignment.topCenter,
                child: FitName(
                  bloom.name,
                  least: 1,
                  align: TextAlign.center,
                  style: tileNameStyle.copyWith(color: on ? Canopy.bright : Canopy.text),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A round pearl mute like the PC's: green when heard, red when muted.
class MuteDisc extends StatefulWidget {
  const MuteDisc({
    super.key,
    required this.sound,
    required this.size,
    this.words = true,
    this.known = true,
    required this.onTap,
    required this.onHold,
  });
  final Sound sound;
  final double size;
  final bool words;

  /// False once the PC hasn't answered for a while: On / Muted would be a guess, so the line stays empty.
  final bool known;
  final VoidCallback? onTap, onHold;

  static const heard = Color(0xFF1E9B58), silent = Color(0xFFD23A33);

  static IconData icon(Sound s) => s.mic
      ? (s.muted ? Icons.mic_off_rounded : Icons.mic_rounded)
      : (s.muted ? Icons.volume_off_rounded : Icons.volume_up_rounded);

  @override
  State<MuteDisc> createState() => _MuteDiscState();
}

class _MuteDiscState extends State<MuteDisc> {
  bool down = false;

  void _down(bool on) {
    if (widget.onTap != null && on != down) setState(() => down = on);
  }

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    toggled: widget.sound.muted,
    label: widget.sound.muted ? t('Unmute {0}', [widget.sound.name]) : t('Mute {0}', [widget.sound.name]),
    hint: t('Hold to change its volume'),
    excludeSemantics: true,
    child: GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: widget.onTap,
      onTapDown: (_) => _down(true),
      onTapUp: (_) => _down(false),
      onTapCancel: () => _down(false),
      onLongPress: widget.onHold == null
          ? null
          : () {
              Buzz.mediumImpact();
              widget.onHold!();
            },
      child: Opacity(
        opacity: widget.onTap == null ? 0.55 : 1,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: widget.size,
              height: widget.size,
              decoration: RaisedLook(Canopy.mute, pressed: down),
              child: Icon(
                MuteDisc.icon(widget.sound),
                size: widget.size * 0.48,
                color: widget.sound.muted ? MuteDisc.silent : MuteDisc.heard,
              ),
            ),
            const SizedBox(height: 5),
            Text(
              widget.sound.name,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, height: 1.2, color: Canopy.bright),
            ),
            if (widget.words)
              Text(
                !widget.known ? ' ' : (widget.sound.muted ? t('Muted') : t('On')),
                style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 13,
                  height: 1.25,
                  color: widget.sound.muted ? Canopy.bad : Canopy.accent,
                ),
              ),
          ],
        ),
      ),
    ),
  );
}

/// The three sounds on Home: the mutes picked in My Buttons before, else the mic, the desktop and the music.
class HomeSounds extends ChangeNotifier {
  List<String> ids = [];
  bool _loaded = false;

  Future<void> load() async {
    if (_loaded) return;
    _loaded = true;
    final saved = await const FlutterSecureStorage().read(key: 'homeSounds').catchError((_) => null);
    ids = saved != null && saved.isNotEmpty
        ? saved.split('\n')
        : [
            for (final b in await const ButtonsKeeper().load())
              if (b.kind == 'sound') b.id,
          ];
    notifyListeners();
  }

  /// Up to three of [all]: the picked ones, then what a stream usually has.
  List<Sound> pick(List<Sound> all) {
    final out = <Sound>[];
    void add(Iterable<Sound> more) {
      for (final s in more) {
        if (out.length < 3 && !out.any((o) => o.id == s.id)) out.add(s);
      }
    }

    add([
      for (final id in ids)
        for (final s in all)
          if (s.id == id) s,
    ]);
    add(all.where((s) => s.mic).take(1));
    add(all.where((s) => s.kind == 'audio_output').take(1));
    add(all.where((s) => s.type.toLowerCase() == 'music').take(1));
    add(all);
    return out;
  }

  void put(int slot, String id, List<Sound> all) {
    final now = [for (final s in pick(all)) s.id];
    if (slot >= now.length) return;
    final was = now.indexOf(id);
    if (was >= 0) now[was] = now[slot];
    now[slot] = id;
    ids = now;
    const FlutterSecureStorage().write(key: 'homeSounds', value: ids.join('\n')).catchError((_) {});
    notifyListeners();
  }

  @visibleForTesting
  void clear() {
    ids = [];
    _loaded = false;
  }
}

final homeSounds = HomeSounds();

/// Hold a mute: its volume, how loud it is right now, and which sound sits here.
Future<void> showVolume(BuildContext context, CompanionModel m, String id, {int? slot}) =>
    showKitSheet<void>(context, (_) => VolumeSheet(model: m, id: id, slot: slot));

class VolumeSheet extends StatefulWidget {
  const VolumeSheet({super.key, required this.model, required this.id, this.slot});
  final CompanionModel model;
  final String id;
  final int? slot;

  @override
  State<VolumeSheet> createState() => _VolumeSheetState();
}

class _VolumeSheetState extends State<VolumeSheet> {
  CompanionModel get m => widget.model;
  late String id = widget.id;
  double? _drag;
  DateTime _sent = DateTime(0);
  String? why;

  @override
  void initState() {
    super.initState();
    m.watchLevels(true);
    m.loadSounds().catchError((_) {});
  }

  @override
  void dispose() {
    m.watchLevels(false);
    super.dispose();
  }

  Future<void> _set(double percent, {bool last = false}) async {
    final s = m.sound(id);
    if (s == null) return;
    setState(() => _drag = last ? null : percent);
    final now = DateTime.now();
    if (!last && now.difference(_sent) < const Duration(milliseconds: 90)) return;
    _sent = now;
    s.volumeDb = Sound.dbOf(percent.round());
    try {
      await m.client.ask('sound.volume', {'sound': id, 'db': double.parse(s.volumeDb.toStringAsFixed(1))});
      if (why != null && mounted) setState(() => why = null);
    } on ApiError catch (e) {
      if (mounted) setState(() => why = e.message);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([m, m.levels]),
    builder: (context, _) {
      final s = m.sound(id);
      if (s == null) return KitSheet(title: t('Not Found'), closeLabel: t('Done'), children: const []);
      final percent = _drag ?? s.percent.toDouble();
      final level = s.muted ? 0.0 : meterFill(m.levels.value[id] ?? 0);
      return KitSheet(
        leading: Container(
          width: 44,
          height: 44,
          decoration: const RaisedLook(Canopy.mute),
          child: Icon(MuteDisc.icon(s), color: s.muted ? MuteDisc.silent : MuteDisc.heard),
        ),
        title: s.name,
        sub: s.muted ? t('Muted') : t('On · {0}%', [percent.round()]),
        closeLabel: t('Done'),
        bottom: BigButton(
          key: const Key('volumeMute'),
          icon: s.muted ? Icons.volume_up_rounded : Icons.volume_off_rounded,
          label: s.muted ? t('Unmute {0}', [s.name]) : t('Mute {0}', [s.name]),
          job: s.muted ? Canopy.save : null,
          onTap: () {
            Buzz.lightImpact();
            m.client.ask('sound.toggle', {'sound': id}).catchError((Object _) => <String, dynamic>{});
          },
        ),
        children: [
          _Slider(percent: percent, onChanged: _set, onDone: (v) => _set(v, last: true)),
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(
                key: const Key('volumeLevel'),
                height: 9,
                child: CustomPaint(painter: _Steps(level, Canopy.buttonEdge)),
              ),
              const SizedBox(height: 5),
              Text(
                t('Level right now'),
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: Canopy.muted),
              ),
            ],
          ),
          Row(
            children: [
              for (final (i, p) in const [25, 50, 75, 100].indexed) ...[
                if (i > 0) const SizedBox(width: 8),
                Expanded(
                  child: SmallButton(
                    key: Key('volume-$p'),
                    label: '$p%',
                    flat: true,
                    picked: s.percent == p,
                    onTap: () {
                      Buzz.selectionClick();
                      _set(p.toDouble(), last: true);
                    },
                  ),
                ),
              ],
            ],
          ),
          if (widget.slot != null && m.sounds.length > 1)
            ListCard(
              children: [
                KitRow(
                  key: const Key('volumeOther'),
                  title: t('Show Another Sound Here'),
                  onTap: () => _other(context),
                ),
              ],
            ),
          if (why != null)
            Text(
              why!,
              style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w700),
            ),
        ],
      );
    },
  );

  Future<void> _other(BuildContext context) async {
    final got = await showKitSheet<String>(
      context,
      (context) => KitSheet(
        title: t('Show Here'),
        children: [
          ListCard(
            children: [
              for (final s in m.sounds)
                KitRow(
                  key: Key('here-${s.id}'),
                  leading: Icon(MuteDisc.icon(s), color: Canopy.text),
                  title: s.name,
                  trailing: RadioDot(on: s.id == id),
                  onTap: () => Navigator.pop(context, s.id),
                ),
            ],
          ),
        ],
      ),
    );
    if (got == null || !mounted) return;
    homeSounds.put(widget.slot!, got, m.sounds);
    setState(() => id = got);
  }
}

/// The big volume bar: drag anywhere on it.
class _Slider extends StatelessWidget {
  const _Slider({required this.percent, required this.onChanged, required this.onDone});
  final double percent;
  final ValueChanged<double> onChanged, onDone;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final w = box.maxWidth;
      const h = 54.0;
      double at(double x) => ((x - h / 2) / (w - h) * 100).clamp(0, 100).roundToDouble();
      final shown = percent.clamp(0, 100).toDouble();
      return Semantics(
        slider: true,
        label: t('Volume'),
        value: '${percent.round()}%',
        increasedValue: '${(shown + 5).clamp(0, 100).round()}%',
        decreasedValue: '${(shown - 5).clamp(0, 100).round()}%',
        onIncrease: () => onDone((shown + 5).clamp(0, 100)),
        onDecrease: () => onDone((shown - 5).clamp(0, 100)),
        excludeSemantics: true,
        child: GestureDetector(
          key: const Key('volumeSlider'),
          behavior: HitTestBehavior.opaque,
          onHorizontalDragUpdate: (d) => onChanged(at(d.localPosition.dx)),
          onHorizontalDragEnd: (d) => onDone(at(d.localPosition.dx)),
          onTapUp: (d) => onDone(at(d.localPosition.dx)),
          child: Container(
            height: h,
            decoration: BoxDecoration(
              color: Canopy.field,
              borderRadius: BorderRadius.circular(h / 2),
              border: Border.all(color: Canopy.fieldEdge),
            ),
            child: Stack(
              children: [
                Container(
                  width: h + (w - h) * shown / 100,
                  decoration: BoxDecoration(color: Canopy.save.fill, borderRadius: BorderRadius.circular(h / 2)),
                ),
                Positioned(
                  left: 18,
                  top: 0,
                  bottom: 0,
                  child: Center(
                    child: Text(
                      shown >= 22 ? '${percent.round()}%' : '',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.save.ink),
                    ),
                  ),
                ),
                Positioned(
                  left: (w - h) * shown / 100,
                  top: 0,
                  child: Container(
                    width: h - 2,
                    height: h - 2,
                    margin: EdgeInsets.zero,
                    decoration: BoxDecoration(
                      color: Canopy.pearl,
                      shape: BoxShape.circle,
                      border: Border.all(color: Canopy.save.edge, width: 2),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    },
  );
}

/// The level in little steps: green, then yellow from -18 dB, red from -7 dB (as the PC's meters).
class _Steps extends CustomPainter {
  const _Steps(this.level, this.off);
  final double level;
  final Color off;

  @override
  void paint(Canvas canvas, Size size) {
    const n = 24;
    final w = size.width / n;
    for (var i = 0; i < n; i++) {
      final at = (i + 0.5) / n;
      final color = at > level
          ? off
          : at < 0.70
          ? Canopy.add
          : at < 0.88
          ? Canopy.edit
          : Canopy.remove.fill;
      canvas.drawRRect(
        RRect.fromRectAndRadius(Rect.fromLTWH(i * w + 1.5, 0, w - 3, size.height), const Radius.circular(2.5)),
        Paint()..color = color,
      );
    }
  }

  @override
  bool shouldRepaint(_Steps old) => old.level != level || old.off != off;
}

/// On Air (the timer, or the places while live): how each place is doing, the title, recording, and Hold To End.
Future<void> showOnAir(BuildContext context, CompanionModel m) {
  final outer = context;
  void say(String text) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  return showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: m,
      builder: (context, _) {
        return KitSheet(
          title: m.live
              ? t('On Air')
              : m.recording
              ? t('Recording')
              : t('Stream Ended'),
          sub: m.live && m.viewers != null ? t('{0} Watching', [shortCount(m.viewers!)]) : null,
          closeLabel: t('Done'),
          bottom: !m.live
              ? null
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    // the PC's stream moves to this phone: Be Right Back, the PC ends, the phone starts (handoff.dart)
                    if (canHandOff(m)) ...[
                      BigButton(
                        key: const Key('openHandoff'),
                        label: onDevice(t('Move to Phone'), ipad: t('Move to iPad'), tablet: t('Move to Tablet')),
                        icon: Icons.swap_horiz_rounded,
                        onTap: () {
                          Navigator.pop(context);
                          if (outer.mounted) showHandoff(outer, m);
                        },
                      ),
                      const SizedBox(height: 10),
                    ],
                    HoldButton(
                      key: const Key('endHold'),
                      label: t('Hold To End Stream'),
                      icon: Icons.stop_rounded,
                      job: Canopy.remove,
                      onHeld: m.link != Link.connected
                          ? null
                          : () {
                              Navigator.pop(context);
                              m.client
                                  .ask('stream.stop', const {}, true)
                                  .then((_) {}, onError: (Object e) => say('$e'));
                            },
                    ),
                  ],
                ),
          children: [
            if (m.live) ListCard(children: airRows(m)),
            ListCard(
              children: [
                KitRow(
                  key: const Key('openDetails'),
                  leading: const KitTile(Icons.info_outline_rounded, Canopy.details, size: 34),
                  title: t('Title And Category'),
                  onTap: () {
                    // through the PC's own sign-ins when it can, else the phone's (user 2026-12-11: any time)
                    final viaPc = m.link == Link.connected && m.features.contains('details.edit');
                    PhoneLog.add('details: opened (${viaPc ? 'through the PC' : "with the phone's sign-ins"})');
                    showDetailsSheet(
                      context,
                      viaPc ? m.client.ask : PhoneDetails(goSetup).ask,
                      // the phone's own sign-in ran out: made new right here
                      fix: (p, again) => !viaPc && goSetup.ranOut.contains(p)
                          ? SignInAgain(key: ValueKey('again-$p'), setup: goSetup, place: p, done: again)
                          : null,
                    );
                  },
                ),
                KitRow(
                  key: const Key('airRecord'),
                  leading: const KitTile(Icons.fiber_manual_record_rounded, Color(0xFFE5343E), size: 34),
                  title: m.recording ? t('Stop Recording') : t('Record|disc'),
                  sub: m.recording && m.recordSince != null
                      ? clock(DateTime.now().difference(m.recordSince!))
                      : t('Saved on your PC'),
                  onTap: m.link == Link.connected ? () => recordTap(context, m, say) : null,
                ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

/// While live: how each place is doing, and the frames dropped on the way.
List<Widget> airRows(CompanionModel m) {
  final dropped = m.health.droppedPercent;
  return [
    for (final p in m.health.places)
      KitRow(
        leading: PlaceLogo('${p['service'] ?? p['name'] ?? ''}'.toLowerCase(), size: 32),
        title: '${p['name'] ?? p['service'] ?? ''}',
        value: _state('${p['state']}'),
        trailing: Icon(Icons.circle, size: 12, color: p['state'] == 'live' ? const Color(0xFF1FC469) : Canopy.warn),
      ),
    KitRow(
      title: t('Dropped Frames'),
      value: '${decimal(dropped)}%',
      trailing: Icon(Icons.speed_rounded, size: 20, color: dropped >= 1 ? Canopy.warn : Canopy.muted),
    ),
  ];
}

String _state(String state) => switch (state) {
  'reconnecting' => t('Reconnecting'),
  'connecting' => t('Connecting'),
  'stopped' => t('Stopped'),
  'live' => t('Live|state'),
  _ => state,
};

/// Home when the phone streams by itself: what it shows, where, and the checks before Go Live.
class PhoneHome extends StatefulWidget {
  const PhoneHome({super.key, this.model, this.status, this.guided = true});

  /// Pip's tour points at it (the Home tab only: this page can also open over Home).
  final bool guided;
  final CompanionModel? model;

  /// Tests: battery and heat, instead of asking the phone.
  final PhoneStatus? status;

  @override
  State<PhoneHome> createState() => _PhoneHomeState();
}

class _PhoneHomeState extends State<PhoneHome> with WidgetsBindingObserver {
  late PhoneStatus? status = widget.status;

  @override
  void initState() {
    super.initState();
    HidePopups.load();
    if (widget.status == null) {
      netCheck.run();
      _look();
      // battery and heat change while the page stays open
      _again = Timer.periodic(const Duration(minutes: 1), (_) {
        if (!PhoneLog.away.value) _look();
      });
      WidgetsBinding.instance.addObserver(this);
    }
  }

  Timer? _again;

  void _look() => phoneLive.status().then((s) {
    if (mounted) setState(() => status = s);
  }, onError: (_) {});

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _look();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _again?.cancel();
    super.dispose();
  }

  static (IconData, String) source(String id) => switch (id) {
    'screen' => (Icons.stay_current_portrait_rounded, t('Screen')),
    'both' => (Icons.picture_in_picture_rounded, t('Screen And Face Bubble')),
    'cameras' => (Icons.switch_camera_rounded, t('Both Cameras')),
    _ => (Icons.videocam_rounded, t('Camera')),
  };

  /// Pip's light, on the one copy of this page he points at.
  Key? _tour(String part) => widget.guided ? tourKeys[part] : null;

  Widget _dot(Color color) => Icon(Icons.circle, size: 13, color: color);

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([goSetup, netCheck, HidePopups.on]),
    builder: (context, _) => LayoutBuilder(
      builder: (context, box) {
        final tight = _tight(context);
        final s = goSetup;
        final q = goQuality(s.quality);
        final need = needsMbps(q.kbps, s.picked.length);
        final up = netCheck.mbps;
        final st = status;
        final (icon, name) = source(s.source);
        final roomy = MediaQuery.sizeOf(context).height >= 780;
        final side = MediaQuery.sizeOf(context).height >= upright;
        const good = Color(0xFF1FC469);
        final heatName = tabletScreen() ? t('Tablet Heat') : t('Phone Heat');
        final upload = netCheck.running
            ? t('Testing…')
            : up == null
            ? t('Not Tested')
            : '${decimal(up, up >= 10 ? 0 : 1)} Mbps';
        final uploadColor = up == null ? Canopy.muted : (up >= need ? good : Canopy.warn);
        final hasBattery = st != null && (st.saver || st.battery >= 0);
        final hasHeat = st != null && st.heatC > 0;
        final heatColor = hasHeat && st.heatC >= 40 ? Canopy.warn : good;
        final hides = !GoSetup.camerasOnly(s.source) && !GoSetup.iPhone;
        // Every reading stays in sight over Go Live: with less room the picture shrinks, then the rows get lower, then
        // the picture goes, and last the readings share one line (Hawthorn's iPhone 16 Pro picture, 2026-12-24).
        final lines = 1 + (hasBattery ? 1 : 0) + (hasHeat ? 1 : 0) + (hides ? 1 : 0);
        final bigger = MediaQuery.textScalerOf(context).scale(1) - 1;
        final spare = box.maxHeight - (424 + 57 * lines + max(0, bigger) * 220);
        final most = side ? MediaQuery.sizeOf(context).height * 0.31 : (roomy ? 156.0 : 116.0);
        const least = 74.0, lowRow = 48.0;
        final lower = (56 - lowRow) * lines;
        final picture = side
            ? most
            : tight || spare + lower < least + 12
            ? 0.0
            : (spare - 12).clamp(least, most);
        final rowHigh = side || tight ? null : 56 + min(0, spare - (picture > 0 ? picture + 12 : 0)) / lines;
        final cover = MediaQuery.sizeOf(context).height < 440 || rowHigh != null && rowHigh < lowRow;
        final low = st != null && (st.saver || (!st.charging && st.battery >= 0 && st.battery < 30));
        return EvenPage(
          rows: side ? roomyRows(context) : (cover ? null : rowHigh),
          head: _Head(
            small: t('Ready To Go'),
            big: thisDevice(),
            children: [
              KeyedSubtree(
                key: _tour('change'),
                child: SmallButton(
                  key: const Key('goFrom'),
                  flat: true,
                  label: t('Stream From'),
                  icon: Icons.expand_more_rounded,
                  iconAfter: true,
                  onTap: () => showStreamFrom(context, widget.model),
                ),
              ),
            ],
          ),
          bottom: KeyedSubtree(
            key: _tour('go'),
            child: Padding(
              padding: EdgeInsets.only(top: cover ? 4 : 0),
              child: BigButton(
                key: const Key('homeGo'),
                icon: Icons.sensors_rounded,
                label: s.picked.isEmpty ? t('Pick A Place First') : t('Go Live'),
                job: Canopy.save,
                onTap: s.picked.isEmpty ? null : () => showGoLive(context, widget.model),
              ),
            ),
          ),
          children: [
            // (a small phone goes straight to the pick, which says the same)
            if (picture > 0)
              Container(
                height: picture,
                decoration: BoxDecoration(
                  color: Canopy.card,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Canopy.sectionEdge),
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Image.asset(
                      'assets/pip/${s.picked.isEmpty ? 'idle' : 'live'}.png',
                      height: side ? 240 : picture - (picture < 100 ? 12 : 20),
                    ),
                    const SizedBox(width: 16),
                    Flexible(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(icon, color: Canopy.camera, size: picture < 100 ? 22 : 32),
                          Text(
                            name,
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18, color: Canopy.bright),
                          ),
                          Text(
                            '${q.label} · ${q.fps} fps',
                            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: Canopy.muted),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            Group(
              key: _tour('source'),
              label: t('Show Viewers'),
              child: Picks<String>(
                key: const Key('homeSource'),
                items: [
                  ('camera', t('Camera')),
                  ('screen', t('Screen')),
                  if (GoSetup.bothAllowed) ('both', t('Both')),
                  if (GoSetup.twoCameras) ('cameras', t('Two Cams')),
                ],
                value: s.source,
                onPick: s.setSource,
              ),
            ),
            Group(
              key: _tour('places'),
              label: t('Go Live On'),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  for (final (i, p) in [...goPlaces, ownPlace].indexed) ...[
                    if (i > 0) const SizedBox(width: 9),
                    Expanded(child: _place(p, tight)),
                  ],
                ],
              ),
            ),
            Group(
              key: _tour('check'),
              label: t('Before You Go'),
              child: ListCard(
                children: [
                  // a Flip's cover screen: the readings on one line, so all of it fits over the button
                  if (cover)
                    Semantics(
                      button: true,
                      child: InkWell(
                        key: const Key('checkUpload'),
                        onTap: () => showSlowUpload(context, s),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
                          child: FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Row(
                              children: [
                                for (final (i, (icon, said, value, color)) in [
                                  (Icons.speed_rounded, t('Upload'), upload, _dot(uploadColor)),
                                  if (hasBattery)
                                    (
                                      Icons.battery_full_rounded,
                                      t('Battery'),
                                      st.saver ? saverName : '${st.battery}%',
                                      _dot(low ? Canopy.warn : good),
                                    ),
                                  if (hasHeat)
                                    (Icons.device_thermostat_rounded, heatName, st.heatWord, _dot(heatColor)),
                                ].indexed) ...[
                                  if (i > 0) const SizedBox(width: 16),
                                  Icon(icon, size: 20, color: Canopy.text, semanticLabel: said),
                                  const SizedBox(width: 6),
                                  Text(
                                    value,
                                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.bright),
                                  ),
                                  const SizedBox(width: 6),
                                  color,
                                ],
                              ],
                            ),
                          ),
                        ),
                      ),
                    )
                  else
                    KitRow(
                      key: const Key('checkUpload'),
                      leading: Icon(Icons.speed_rounded, color: Canopy.text),
                      title: t('Upload'),
                      value: upload,
                      trailing: _dot(uploadColor),
                      onTap: () => showSlowUpload(context, s),
                    ),
                  // battery and heat only with a real reading (never "Unknown")
                  if (hasBattery && !cover)
                    KitRow(
                      leading: Icon(Icons.battery_full_rounded, color: Canopy.text),
                      title: t('Battery'),
                      value: st.saver ? saverName : '${st.battery}%${st.charging ? ' · ${t('Charging')}' : ''}',
                      trailing: _dot(low ? Canopy.warn : good),
                    ),
                  if (hasHeat && !cover)
                    KitRow(
                      leading: Icon(Icons.device_thermostat_rounded, color: Canopy.text),
                      title: heatName,
                      value: st.heatWord,
                      trailing: _dot(heatColor),
                    ),
                  if (hides)
                    SwitchRow(
                      key: const Key('hidePopups'),
                      leading: Icon(Icons.notifications_off_rounded, color: Canopy.text),
                      title: t('Hide Pop-ups'),
                      value: HidePopups.on.value,
                      onChanged: HidePopups.set,
                    ),
                ],
              ),
            ),
          ],
        );
      },
    ),
  );

  Widget _place(GoPlace p, bool tight) {
    final has = goSetup.keys.containsKey(p.id);
    final on = has && goSetup.on.contains(p.id);
    return Semantics(
      button: true,
      toggled: has ? on : null,
      label: has ? p.name : t('{0}, Sign In', [p.name]),
      excludeSemantics: true,
      child: GestureDetector(
        key: Key(has ? 'on-${p.id}' : 'add-${p.id}'),
        onTap: () {
          Buzz.selectionClick();
          if (has) return goSetup.setOn(p.id, !on);
          p.id == ownPlace.id ? showOwnSheet(context, goSetup) : showKeySheet(context, goSetup, p.id);
        },
        child: Container(
          height: tight ? 52 : 62,
          decoration: BoxDecoration(
            color: Canopy.card,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: on ? Canopy.save.fill : Canopy.buttonEdge, width: on ? 2 : 1),
          ),
          child: Stack(
            alignment: Alignment.center,
            children: [
              // the short name under each logo: My Own Place's link picture alone says nothing (Petal's review 12)
              Opacity(
                opacity: on ? 1 : 0.55,
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 3),
                  child: FittedBox(
                    fit: BoxFit.scaleDown, // large text on a short, sideways phone
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        PlaceLogo(p.id, size: tight ? 22 : 27),
                        const SizedBox(height: 2),
                        Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 4),
                          child: FitName(
                            p.id == ownPlace.id ? t('My Own') : p.name,
                            lines: 1,
                            least: 0.75,
                            align: TextAlign.center,
                            style: TextStyle(
                              fontWeight: FontWeight.w800,
                              fontSize: 11.5,
                              height: 1.1,
                              color: Canopy.text,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
              Positioned(
                right: 4,
                top: 4,
                child: on
                    ? Icon(Icons.check_circle_rounded, size: 17, color: Canopy.accent)
                    : has
                    ? const SizedBox.shrink()
                    : Icon(Icons.add_circle_rounded, size: 17, color: Canopy.add),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

enum PcOff { openSprigCast, joinWifi, localNetwork }

/// What Home's picture area says while the PC doesn't answer (Petal's review 2), or null (connecting, or an away
/// page says it): join the PC's Wi-Fi when this phone is off it (or on another network) and can't reach it from
/// anywhere, else open SprigCast. Home then shows no link line over it, which would say the same.
PcOff? pcOffSays(CompanionModel m) {
  if (m.link == Link.needsWifi && !m.anywhereOn) return PcOff.joinWifi;
  if (m.link != Link.reconnecting || m.pcOffline || m.anywhereSwitchedOff && m.awayFromPc) return null;
  // iPhone with Local Network off: opening SprigCast won't help, so it offers Settings (Petal)
  if (m.client.why == Why.blocked) return PcOff.localNetwork;
  if (m.client.why == Why.elsewhere && !m.client.tryingAnywhere) return PcOff.joinWifi;
  return PcOff.openSprigCast;
}
