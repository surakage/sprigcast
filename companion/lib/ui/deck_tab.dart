// Deck: the phone as a Stream Deck (user 2026-12-10, Petal companion-ui-3 "Deck v2"). Sideways, 5 x 3 slots a page,
// swipe between pages. An empty slot is a dashed "+" card: a tap there opens the Add a Button panel and the pick lands
// in that slot. A tap on a key presses it (Go Live / End Stream and keys set to Hold to Confirm need a 1 s hold); a
// long press opens that key's settings. Keys show live state: the bloom on air, a muted mic, Go Live and Record with
// their time. The panel sits beside the grid, or over it on small phones.
import 'dart:async';
import 'dart:math' show max, min;

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart';
import '../api/anywhere_rules.dart';
import '../api/model.dart';
import '../deck/deck.dart';
import 'deck_chat.dart';
import 'form.dart';
import 'away_ui.dart' show awayAmber;
import 'kit.dart';
import 'raised.dart';
import 'theme.dart';
import '../log.dart';
import 'my_buttons.dart';
import '../i18n.dart';

class DeckTab extends StatefulWidget {
  const DeckTab({super.key, required this.model, this.keeper = const DeckKeeper(), this.turn = true, this.chat = true});
  final CompanionModel model;
  final DeckKeeper keeper;

  /// Let the phone turn sideways while the Deck shows (off in tests).
  final bool turn;

  /// Chat may sit over the keys (off where Chat is beside the Deck).
  final bool chat;

  @override
  State<DeckTab> createState() => _DeckTabState();
}

class _DeckTabState extends State<DeckTab> {
  List<DeckPage> pages = [];
  bool loaded = false;
  final pager = PageController();
  int page = 0;

  /// What each swipe shows: a page, and from which slot. Upright a page's 15 slots are 9 and then the other 6.
  List<({int page, int from, int count})> _views = const [];
  int _view = 0;

  Timer? _tick;

  /// The open panel: adding to a slot, or a key's settings. Null: closed.
  ({int page, int slot, bool add})? panel;

  CompanionModel get m => widget.model;

  /// Decks on screen that keep the app sideways.
  static int _turned = 0;

  @override
  void initState() {
    super.initState();
    pager.addListener(_title);
    if (widget.turn) {
      // counted: turning sideways moves the Deck beside the tab rail, so a new Deck starts before the old one is
      // disposed; only the last Deck to go turns the app back upright (313 bug: it flipped back and stayed upright)
      _turned++;
      FormWatcher.holds++;
      // a tablet or an open foldable already has room either way: it keeps turning freely
      if (!bigScreen()) {
        // upright by itself, sideways when the phone is turned (user 2026-12-22)
        SystemChrome.setPreferredOrientations(const [
          DeviceOrientation.portraitUp,
          DeviceOrientation.landscapeLeft,
          DeviceOrientation.landscapeRight,
        ]);
      }
    }
    deckChat.load();
    widget.keeper.load().then((saved) async {
      if (saved != null) {
        await _oldButtons(saved);
        if (mounted) _show(saved);
      } else {
        await _firstDeck();
        if (mounted && _waits) m.addListener(_bloomsCame);
      }
    });
    // Go Live and Record keys count their time
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted && !PhoneLog.away.value && (m.live || m.recording)) setState(() {});
    });
  }

  /// The starter deck shows without blooms: their list isn't here yet. Not saved until it is.
  bool _waits = false;

  void _show(List<DeckPage> deck) => setState(() {
    pages = deck;
    _title();
    loaded = true;
  });

  /// First time: a starter deck from the PC's blooms and sounds. Opened before the PC sent its blooms it was saved
  /// without them, for good (Hawthorn 2026-12-23), so it's only kept once they're here.
  Future<void> _firstDeck() async {
    await m.loadSounds().catchError((_) {});
    final deck = starterDeck(m.blooms, m.sounds);
    _waits = m.blooms.isEmpty;
    if (!_waits) {
      await widget.keeper.save(deck);
      await _oldButtons(deck);
    }
    if (mounted) _show(deck);
  }

  void _bloomsCame() {
    if (m.blooms.isEmpty || panel != null) return; // a slot being filled right now is never swapped away
    m.removeListener(_bloomsCame);
    if (_waits) unawaited(_firstDeck());
  }

  @override
  void dispose() {
    m.removeListener(_bloomsCame);
    _tick?.cancel();
    pager.dispose();
    // leave the top bar's title to the next tab (after this frame, not while the tree is being torn down)
    WidgetsBinding.instance.addPostFrameCallback((_) => deckTitle.value = null);
    // back to upright: every other screen stays portrait (user 2026-12-10)
    if (widget.turn) FormWatcher.holds--;
    if (widget.turn && --_turned == 0) restOrientation();
    super.dispose();
  }

  /// My Buttons' actions from older versions: once, as a page of their own.
  Future<void> _oldButtons(List<DeckPage> deck) async {
    const keeper = ButtonsKeeper();
    if (await keeper.moved()) return;
    final actions = [
      for (final b in await keeper.load())
        if (b.kind == 'hotkey') DeckKey(KeyKind.action, id: b.id, label: b.label),
    ];
    if (actions.isNotEmpty) {
      deck.add(DeckPage(t('My Buttons'), actions));
      await widget.keeper.save(deck);
    }
    await keeper.setMoved();
  }

  Future<void> _save() async {
    _waits = false; // changed by hand: theirs now
    setState(() {});
    _title();
    await widget.keeper.save(pages);
  }

  /// The page name for the top, and the dots.
  void _title() {
    if (_views.isEmpty) return;
    final scrolling = pager.hasClients && pager.position.isScrollingNotifier.value;
    final at = (scrolling ? (pager.page ?? _view.toDouble()) : _view.toDouble()).round().clamp(0, _views.length);
    // a page just deleted: the views are made again when the grid is drawn
    final on = at < _views.length ? _views[at].page : pages.length;
    deckTitle.value = DeckTitle(
      on < pages.length ? pages[on].name : t('New Page'),
      dots: _views.length + 1,
      at: at,
      onTap: page < pages.length ? _pageSettings : null,
    );
  }

  Future<void> _newPage() async {
    setState(() => pages.add(DeckPage(newPageName(pages), const [])));
    await _save();
  }

  /// Tap the page name: rename it, or delete it (with its keys).
  Future<void> _pageSettings() async {
    if (page >= pages.length) return;
    final what = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Canopy.panel,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: Icon(Icons.edit_rounded, color: Canopy.edit),
              title: Text(
                t('Rename Page'),
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
              ),
              onTap: () => Navigator.pop(context, 'rename'),
            ),
            if (pages.length > 1)
              ListTile(
                leading: Icon(Icons.delete_outline_rounded, color: Canopy.remove.fill),
                title: Text(
                  t('Delete Page'),
                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                ),
                onTap: () => Navigator.pop(context, 'delete'),
              ),
          ],
        ),
      ),
    );
    if (!mounted || what == null) return;
    if (what == 'rename') {
      final name = await _rename(pages[page].name);
      if (name == null || name.trim().isEmpty) return;
      pages[page].name = name.trim();
    } else if (pages[page].isEmpty ||
        await _confirm(
          t('Delete {0}?', [pages[page].name]),
          t('Its buttons go with it.'),
          t('Delete'),
          color: Canopy.remove.fill,
        )) {
      pages.removeAt(page);
      page = page.clamp(0, pages.length - 1);
      panel = null;
    } else {
      return;
    }
    await _save();
  }

  Future<String?> _rename(String now) {
    final text = TextEditingController(text: now);
    return showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(
          t('Rename Page'),
          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
        ),
        content: TextField(
          controller: text,
          autofocus: true,
          maxLength: 20,
          style: TextStyle(color: Canopy.bright),
          onSubmitted: (v) => Navigator.pop(context, v),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(
              t('Cancel'),
              style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800),
            ),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, text.text),
            child: Text(
              t('Save'),
              style: TextStyle(color: Canopy.save.fill, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
  }

  void _say(String text) {
    if (!mounted) return; // the PC answered after this page closed
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  // Pressing --------------------------------------------------------------------------------------------------

  Future<void> _run(String action, [Map<String, dynamic> data = const {}, String? anyway]) async {
    try {
      final r = await m.client.ask(action, data, _held);
      final note = r['note'];
      if (note is String && note.isNotEmpty) _say(note);
    } on ApiError catch (e) {
      if (e.code == 'doctor_warnings' && anyway != null && mounted) {
        final warnings = ((e.extra['warnings'] as List?) ?? []).map((w) => w is Map ? '${w['message'] ?? w}' : '$w');
        if (await _confirm(t('Before You Start'), warnings.isEmpty ? e.message : warnings.join('\n\n'), anyway)) {
          await m.client.ask(action, {...data, 'force': true}, _held).catchError((Object e) {
            _say('$e');
            return <String, dynamic>{};
          });
        }
      } else {
        _say(e.message);
      }
    }
  }

  Future<bool> _confirm(String title, String text, String yes, {Color? color}) async {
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
              style: TextStyle(color: color ?? Canopy.live, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
    return answer ?? false;
  }

  /// The key being pressed was held (its hold card), so the PC takes Go Live, End and the like from anywhere.
  bool _held = false;

  /// Keys pressed from anywhere say "Sending…" until the PC answers (Petal: never the new state before that).
  final Set<DeckKey> _sending = {};

  Future<void> _press(DeckKey k) async {
    if (m.link != Link.connected) return _say(t('Not connected to SprigCast.'));
    final (action, hotkey) = deckKeyAction(k, m);
    final rule = m.ruleFor(action, hotkey: hotkey);
    if (rule == AwayRule.homeOnly) return _say(t('That only works on your home network.'));
    Buzz.lightImpact();
    final needsHold = k.holds || rule == AwayRule.hold;
    if (needsHold && !await _hold(k)) return;
    _held = needsHold;
    final away = m.viaAnywhere;
    if (away) setState(() => _sending.add(k));
    try {
      await _pressNow(k);
    } finally {
      _held = false;
      if (away && mounted) setState(() => _sending.remove(k));
    }
  }

  Future<void> _pressNow(DeckKey k) async {
    switch (k.kind) {
      case KeyKind.live:
        await (m.live ? _run('stream.stop') : _run('stream.start', const {}, t('Go Live Anyway')));
      case KeyKind.record:
        await (m.recording ? _run('record.stop') : _run('record.start', const {}, t('Record Anyway')));
      case KeyKind.clip:
        await m.client
            .ask('clip.save')
            .then(
              (r) => _say(r['clip'] == true ? t('Saving a clip.') : '${r['note'] ?? t("Couldn't save a clip.")}'),
              onError: (Object e) => _say(e is ApiError ? e.message : '$e'),
            );
      case KeyKind.mark:
        final marker = m.features.contains('stream.marker');
        await m.client
            .ask(marker ? 'stream.marker' : 'record.chapter')
            .then(
              (_) => _say(marker ? t('Marked.') : t('Marker added to the recording.')),
              onError: (Object e) => _say(e is ApiError ? e.message : '$e'),
            );
      case KeyKind.bloom:
        await _run('bloom.show', {'bloom': k.id});
      case KeyKind.sound:
        await (k.op == 'toggle'
            ? _run('sound.toggle', {'sound': k.id})
            : _run('sound.volume', {'sound': k.id, 'change': k.op == 'louder' ? soundStepDb : -soundStepDb}));
      case KeyKind.item:
        await _run('item.toggle', {'item': k.id, if (k.bloom != null) 'bloom': k.bloom});
      case KeyKind.action:
        await _run('hotkey.run', {'hotkey': k.id});
      case KeyKind.media:
        await _run('media.${mediaOps.contains(k.op) ? k.op : 'toggle'}', {'media': k.id});
      case KeyKind.light:
        await _light(k);
      case KeyKind.garden:
        await _run('garden.switch', {'garden': k.id});
      case KeyKind.path:
        await _run('path.switch', {'path': k.id});
      case KeyKind.place:
        await _place(k);
      case KeyKind.job:
        final j = deckJob(k.id);
        if (j == null) return _say(t('This button needs a newer phone app.'));
        await m.client
            .ask(j.does, j.data)
            .then(
              // Away and Back: the amber bar coming or going says it worked, so only a failure shows (Petal)
              (r) => j.id == 'away'
                  ? null
                  : _say(
                      '${r['note'] ?? ''}'.isNotEmpty
                          ? '${r['note']}'
                          // Away and Back says which of the two happened (Poppy)
                          : t('{0}: done.', [k.title]),
                    ),
              onError: (Object e) => _say(_jobError(e, j)),
            );
    }
  }

  /// A job's error in words: an action the PC hasn't got means its plugin isn't added there (or SprigCast is older).
  String _jobError(Object e, DeckJob j) {
    if (e is! ApiError) return '$e';
    if (e.code != 'unknown_action') return e.message;
    return j.group == jobPlugins ? t('Add its plugin in SprigCast first.') : t('This needs a newer SprigCast.');
  }

  /// A Place key: start or stop sending to that place while live; the other places carry on.
  Future<void> _place(DeckKey k) async {
    if (!m.live) return _say(t('Go live first. Then this starts or stops {0} on its own.', [k.title]));
    final sending = m.health.places.any((p) => '${p['id']}' == k.id && p['on'] == true);
    final start = k.op == 'start' || (k.op != 'stop' && !sending);
    if (start == sending) return _say(start ? t('{0} is already on.', [k.title]) : t('{0} is already off.', [k.title]));
    await _run(start ? 'place.start' : 'place.stop', {'place': k.id});
  }

  /// A Light key: on or off, brighter or dimmer, or its color, on its light or (All Lights) every one.
  Future<void> _light(DeckKey k) async {
    final which = <String, Object>{if (k.id.isNotEmpty && k.id != '*') 'light': k.id};
    final (String, Map<String, Object>) job = switch (k.op) {
      'on' => ('lights.set', {'on': true}),
      'off' => ('lights.set', {'on': false}),
      'brighter' || 'dimmer' => ('lights.set', {'step': k.op}),
      'color' => ('lights.color', {'color': k.color.isEmpty ? 'white' : k.color}),
      _ => ('lights.set', {'on': 'toggle'}),
    };
    try {
      final r = await m.client.ask(job.$1, {...which, ...job.$2});
      m.setLights(r['states']);
    } on ApiError catch (e) {
      // lights.* are there only once a light is added on the PC
      _say(e.code == 'unknown_action' ? t('Add a light on the PC first: Tools > Lights.') : e.message);
    }
  }

  /// A 1 s hold on a red (or green) disc before the key runs (Petal deckhold), so a stray tap never ends a stream.
  Future<bool> _hold(DeckKey k) async {
    final places = m.health.places
        .map((p) => '${p['name'] ?? p['service'] ?? ''}')
        .where((n) => n.isNotEmpty)
        .toSet()
        .join(', ');
    final ending = k.kind == KeyKind.live && m.live;
    final held = await showDialog<bool>(
      context: context,
      builder: (context) => _HoldCard(
        title: k.kind == KeyKind.live
            ? (ending ? t('End Stream?') : t('Go Live?'))
            : k.kind == KeyKind.record && m.recording
            ? t('Stop Recording?')
            : '${k.title}?',
        note: k.kind == KeyKind.live ? places : '',
        color: k.kind == KeyKind.live && !ending ? Canopy.save.fill : Canopy.remove.fill,
      ),
    );
    return held ?? false;
  }

  // Setting up -------------------------------------------------------------------------------------------------

  Future<List<DeckKey>>? _hotkeys;
  Future<_Offer>? _offer;

  void _open(int p, int slot, {required bool add}) {
    if (add && m.link != Link.connected) return _say(t('Connect to SprigCast to add buttons.'));
    if (!add) Buzz.selectionClick();
    // asked each time: hotkeys change on the PC, and a missed answer must not leave the list empty for good
    _hotkeys = m.client
        .ask('hotkey.list')
        .then(
          (r) => ((r['hotkeys'] as List?) ?? const [])
              .whereType<Map>()
              .map((h) => DeckKey(KeyKind.action, id: '${h['id']}', label: '${h['about'] ?? h['id']}'))
              .toList(),
        )
        .catchError((Object _) => <DeckKey>[]);
    _offer = _Offer.ask(m);
    m.loadSounds().catchError((_) {});
    m.loadMedia().catchError((_) {});
    m.loadLights().catchError((_) {});
    setState(() => panel = (page: p, slot: slot, add: add));
  }

  Future<void> _put(DeckKey? k) async {
    final at = panel;
    if (at == null) return;
    pages[at.page].slots[at.slot] = k;
    setState(() => panel = null);
    await _save();
  }

  Future<void> _move(int by) async {
    final at = panel;
    if (at == null) return;
    final slots = pages[at.page].slots;
    final to = at.slot + by;
    if (to < 0 || to >= keysPerPage) return;
    final other = slots[to];
    slots[to] = slots[at.slot];
    slots[at.slot] = other;
    setState(() => panel = (page: at.page, slot: to, add: false));
    await _save();
  }

  Widget _panel(BuildContext context) {
    final at = panel!;
    void close() => setState(() => panel = null);
    final key = pages[at.page].slots[at.slot];
    return Material(
      color: Canopy.panel,
      shape: Border(left: BorderSide(color: Canopy.edge)),
      child: at.add || key == null
          ? FutureBuilder<(List<DeckKey>, _Offer)>(
              future: Future.wait([_hotkeys!, _offer!]).then((r) => (r[0] as List<DeckKey>, r[1] as _Offer)),
              builder: (context, got) => _AddPanel(
                model: m,
                hotkeys: got.data?.$1 ?? const [],
                offer: got.data?.$2 ?? const _Offer(),
                onPick: _put,
                onClose: close,
              ),
            )
          : _KeyPanel(
              key: ValueKey('${at.page}-${at.slot}'),
              deckKey: key,
              colors: key.id == '*' ? m.lights.any((l) => l.colors) : (m.light(key.id)?.colors ?? true),
              onSave: _put,
              onRemove: () => _put(null),
              onChange: () => setState(() => panel = (page: at.page, slot: at.slot, add: true)),
              onMove: at.slot > 0 || at.slot < keysPerPage - 1 ? _move : null,
              canLeft: at.slot > 0,
              canRight: at.slot < keysPerPage - 1,
              onClose: close,
            ),
    );
  }

  // Showing ----------------------------------------------------------------------------------------------------

  @override
  Widget build(BuildContext context) {
    if (!loaded) return const SizedBox.shrink();
    return ListenableBuilder(
      listenable: Listenable.merge([m, deckChat]),
      builder: (context, _) => LayoutBuilder(
        builder: (context, box) {
          // beside the grid when there's room; over it on small phones (Petal: 360 tall or less)
          final beside = box.maxWidth >= 700 && box.maxHeight > 300;
          final grid = _grid();
          if (panel == null) return _withChat(grid, box);
          if (beside) {
            return Row(
              children: [
                Expanded(child: grid),
                SizedBox(width: min(360, box.maxWidth * 0.4), child: _panel(context)),
              ],
            );
          }
          return Stack(
            children: [
              grid,
              Positioned.fill(child: _panel(context)),
            ],
          );
        },
      ),
    );
  }

  /// Chat over the keys at every size; the keys never shrink. The Add / key panel takes its place while it's open.
  Widget _withChat(Widget grid, BoxConstraints box) => switch (widget.chat ? deckChat.size : DeckChatSize.off) {
    DeckChatSize.off => grid,
    // Big floats over the keys too (user 2026-12-17: "i prefer it this way than sharing the screen"): the keys
    // keep their size; taps outside the chat still press them, and it opens on the side away from Go Live.
    DeckChatSize.big => Stack(
      children: [
        grid,
        Positioned(
          top: 0,
          bottom: 0,
          left: deckChat.left ? 0 : null,
          right: deckChat.left ? null : 0,
          width: DeckChatPanel.widthIn(box.maxWidth),
          child: DeckChatPanel(model: m),
        ),
      ],
    ),
    _ => Stack(
      children: [
        grid,
        Positioned.fill(child: DeckChat(model: m)),
      ],
    ),
  };

  Widget _grid() => NotificationListener<ScrollEndNotification>(
    onNotification: (_) {
      _title();
      return false;
    },
    child: _pages(),
  );

  Widget _pages() => LayoutBuilder(
    builder: (context, all) {
      const gap = 8.0;
      // user 2026-12-22: 3 x 3 upright; 5 x 3 when the phone is turned (and on wide screens). Same keys, same order.
      final across = deckAcross(all.maxWidth, all.maxHeight);
      // an upright tablet's side has the height for the whole page: 3 across, 5 down
      final whole = across < keysAcross && all.maxHeight >= 900;
      final views = deckViews(pages, whole ? keysAcross : across);
      if (views.length != _views.length || (views.isNotEmpty && views.first.count != _views.first.count)) {
        _views = views;
        _view = max(0, views.indexWhere((v) => v.page == page));
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted) return;
          if (pager.hasClients && pager.page?.round() != _view && page < pages.length) pager.jumpToPage(_view);
          _title();
        });
      }
      _views = views;
      final hint = across < keysAcross && all.maxHeight > 380;
      return Column(
        children: [
          Expanded(
            child: PageView.builder(
              controller: pager,
              itemCount: views.length + 1,
              onPageChanged: (i) => setState(() {
                _view = i;
                page = i < views.length ? views[i].page : pages.length;
                if (panel != null && panel!.page != page) panel = null;
                _title();
              }),
              itemBuilder: (context, i) => Padding(
                padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
                child: i == views.length
                    ? _NewPage(onTap: _newPage)
                    : LayoutBuilder(
                        builder: (context, box) {
                          final v = views[i];
                          final rows = whole ? keysPerPage ~/ across : 3;
                          var w = (box.maxWidth - gap * (across - 1)) / across;
                          var h = (box.maxHeight - gap * (rows - 1)) / rows;
                          // upright keys fill the page; never past 1.6x as tall as wide (a tablet 1.9x), or as wide as tall
                          h = min(h, w * (whole ? 1.9 : 1.6));
                          w = min(w, h * 1.6);
                          return Align(
                            alignment: across < keysAcross && (whole || v.count < 9)
                                ? Alignment.topCenter
                                : Alignment.center,
                            child: SizedBox(
                              width: w * across + gap * (across - 1),
                              child: Wrap(
                                spacing: gap,
                                runSpacing: gap,
                                children: [for (var k = v.from; k < v.from + v.count; k++) _slot(v.page, k, w, h)],
                              ),
                            ),
                          );
                        },
                      ),
              ),
            ),
          ),
          if (hint)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
              child: Text(
                t('Swipe for more. Hold a button to change it.'),
                textAlign: TextAlign.center,
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
              ),
            ),
        ],
      );
    },
  );

  Widget _slot(int p, int i, double w, double h) => SizedBox(
    width: w,
    height: h,
    child: Container(
      // the slot being set up is outlined green
      foregroundDecoration: panel?.page == p && panel?.slot == i
          ? BoxDecoration(
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: Canopy.save.fill, width: 3),
            )
          : null,
      child: pages[p].slots[i] == null
          ? (m.viaAnywhere ? const SizedBox.shrink() : _EmptySlot(onTap: () => _open(p, i, add: true)))
          // from anywhere a home-only key leaves its place empty, so the other keys never move (Petal)
          : m.viaAnywhere &&
                m.ruleFor(deckKeyAction(pages[p].slots[i]!, m).$1, hotkey: deckKeyAction(pages[p].slots[i]!, m).$2) ==
                    AwayRule.homeOnly
          ? const SizedBox.shrink()
          : _Key(
              model: m,
              deckKey: pages[p].slots[i]!,
              sending: _sending.contains(pages[p].slots[i]!),
              onTap: () => _press(pages[p].slots[i]!),
              onLongPress: () => _open(p, i, add: false),
            ),
    ),
  );
}

/// What each swipe shows with [across] keys in a row: a whole page of 15, or (upright) its first 9 and, once those are
/// full or something sits there, the other 6.
List<({int page, int from, int count})> deckViews(List<DeckPage> pages, int across) => [
  for (final (p, d) in pages.indexed)
    if (across >= keysAcross)
      (page: p, from: 0, count: keysPerPage)
    else ...[
      (page: p, from: 0, count: 9),
      if (d.slots.take(9).every((k) => k != null) || d.slots.skip(9).any((k) => k != null))
        (page: p, from: 9, count: keysPerPage - 9),
    ],
];

/// Keys across a Deck page [w] x [h]: 5 when it's wider than tall, 3 when it's taller.
int deckAcross(double w, double h) => w >= h ? keysAcross : keysPerPage ~/ keysAcross;

/// The top bar's words on the Deck: the page name (or "Main → Sounds" mid-swipe) and its dots.
class DeckTitle {
  const DeckTitle(this.text, {required this.dots, required this.at, this.onTap});
  final String text;
  final int dots, at;
  final VoidCallback? onTap;
}

final deckTitle = ValueNotifier<DeckTitle?>(null);

/// The page past the last one: a dashed "New Page" card (Petal decknew).
class _NewPage extends StatelessWidget {
  const _NewPage({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: t('New Page'),
    excludeSemantics: true,
    child: InkWell(
      borderRadius: BorderRadius.circular(18),
      onTap: onTap,
      child: CustomPaint(
        painter: Dashed(Canopy.muted.withValues(alpha: 0.6)),
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.add_rounded, size: 40, color: Canopy.bright),
              Text(
                t('New Page'),
                style: TextStyle(color: Canopy.bright, fontSize: 20, fontWeight: FontWeight.w800),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

String _clock(DateTime since) {
  final d = DateTime.now().difference(since);
  final h = d.inHours, mm = d.inMinutes % 60, ss = d.inSeconds % 60;
  String two(int n) => n.toString().padLeft(2, '0');
  return h > 0 ? '$h:${two(mm)}:${two(ss)}' : '$mm:${two(ss)}';
}

/// One key, in its live state (Petal companion-ui-3 "deck").
class _Key extends StatelessWidget {
  const _Key({
    required this.model,
    required this.deckKey,
    required this.onTap,
    required this.onLongPress,
    this.small = false,
    this.sending = false,
  });
  final CompanionModel model;
  final DeckKey deckKey;
  final VoidCallback onTap, onLongPress;
  final bool small; // a tile in the Add a Button panel
  final bool sending; // pressed from anywhere, the PC hasn't answered yet

  @override
  Widget build(BuildContext context) {
    final m = model;
    final k = deckKey;
    // every key is the same quiet raised button (Petal phone v3); its little tile carries the job's colour, and a
    // ring says it's on: live, recording, muted, playing, lit
    var job = Canopy.plain;
    Color? ring;
    IconData? icon;
    Color tile = Canopy.quiet;
    String? under;
    switch (k.kind) {
      case KeyKind.live:
        icon = Icons.sensors_rounded;
        tile = m.live ? Canopy.live : Canopy.add;
        if (m.live) {
          ring = Canopy.live;
          under = _clock(m.liveSince!);
        }
      case KeyKind.record:
        icon = Icons.fiber_manual_record_rounded;
        tile = const Color(0xFFE5343E);
        if (m.recording) {
          ring = const Color(0xFFE5343E);
          under = m.recordPaused ? t('Paused') : _clock(m.recordSince!);
        }
      case KeyKind.clip:
        tile = Canopy.clip.fill;
        icon = Icons.content_cut_rounded;
      case KeyKind.mark:
        icon = Icons.flag_outlined;
      case KeyKind.bloom:
        final b = m.blooms.where((b) => b.id == k.id).firstOrNull;
        final onAir = b != null && b.onAir.isNotEmpty;
        icon = Icons.crop_landscape_rounded;
        tile = Canopy.add;
        if (onAir) {
          job = Job(Canopy.pick, Canopy.pickText, Canopy.pickEdge);
          ring = Canopy.live;
          under = t('On Air');
        } else if (b == null && m.blooms.isNotEmpty) {
          under = t('Not Found');
        }
      case KeyKind.sound:
        final s = m.sound(k.id);
        final muted = s?.muted ?? false;
        icon = switch (k.op) {
          'louder' => Icons.volume_up_rounded,
          'quieter' => Icons.volume_down_rounded,
          _ => muted ? Icons.mic_off_rounded : Icons.volume_up_rounded,
        };
        tile = muted ? Canopy.remove.fill : Canopy.add;
        if (muted) ring = Canopy.remove.fill;
        under = s == null ? null : (muted ? t('Muted') : t('On'));
      case KeyKind.item:
        icon = Icons.visibility_outlined;
        tile = Canopy.camera;
      case KeyKind.action:
        icon = Icons.bolt_rounded;
        tile = Canopy.menu;
      case KeyKind.media:
        // one color per job: play/start green, pause Stand By amber, stop red; the key lights while it plays
        final f = m.mediaFile(k.id);
        final playing = f?.playing ?? false;
        switch (k.op) {
          case 'restart':
            icon = Icons.replay_rounded;
            tile = Canopy.add;
          case 'stop':
            icon = Icons.stop_rounded;
            tile = Canopy.remove.fill;
          default:
            icon = playing ? Icons.pause_rounded : Icons.play_arrow_rounded;
            tile = playing ? Canopy.standBy : Canopy.add;
        }
        if (playing) ring = Canopy.save.fill;
        under = f == null
            ? (m.media.isNotEmpty ? t('Not Found') : null)
            : switch (f.state) {
                'playing' => t('Playing'),
                'paused' => t('Paused'),
                _ => null,
              };
      case KeyKind.light:
        // lit amber while on; a Color key (or a light showing a color) wears that color
        final on = m.lightOn(k.id);
        final l = m.light(k.id);
        icon = on ? Icons.lightbulb_rounded : Icons.lightbulb_outline_rounded;
        final shown = lightShade(k.op == 'color' ? k.color : (l?.color ?? ''));
        tile = shown ?? (on ? Canopy.standBy : Canopy.quiet);
        if (on) ring = Canopy.standBy;
        under = l == null && k.id != '*' ? (m.lights.isNotEmpty ? t('Not Found') : null) : (on ? t('On') : t('Off'));
      case KeyKind.garden:
        icon = Icons.yard_outlined;
        tile = Canopy.add;
      case KeyKind.path:
        icon = Icons.alt_route_rounded;
        tile = Canopy.add;
      case KeyKind.place:
        final sending = m.health.places.any((p) => '${p['id']}' == k.id && p['on'] == true);
        icon = switch (k.op) {
          'start' => Icons.play_arrow_rounded,
          'stop' => Icons.stop_rounded,
          _ => Icons.cell_tower_rounded,
        };
        tile = k.op == 'stop' ? Canopy.remove.fill : (sending ? Canopy.live : Canopy.add);
        if (sending) {
          ring = Canopy.live;
          under = t('Sending');
        }
      case KeyKind.job:
        final (IconData i, Color c) = switch (k.id) {
          'record-pause' => (Icons.pause_circle_outline_rounded, Canopy.standBy), // amber like every pause
          'chapter' => (Icons.bookmark_add_outlined, Canopy.quiet),
          'poll-end' => (Icons.how_to_vote_outlined, Canopy.remove.fill), // red like every End (Petal)
          'prediction-lock' => (Icons.lock_clock_outlined, Canopy.standBy),
          'prediction-cancel' => (Icons.undo_rounded, Canopy.remove.fill),
          'screenshot' => (Icons.photo_camera_outlined, Canopy.camera),
          'camera' => (Icons.videocam_outlined, Canopy.camera),
          'replay' => (Icons.replay_circle_filled_rounded, Canopy.clip.fill),
          'replay-stop' => (Icons.stop_circle_outlined, Canopy.remove.fill),
          'deaths-add' => (Icons.add_rounded, Canopy.menu),
          'deaths-remove' => (Icons.remove_rounded, Canopy.menu),
          'deaths-reset' ||
          'timer-reset' ||
          'countdown-reset' ||
          'pngtuber-reset' => (Icons.restart_alt_rounded, Canopy.quiet),
          'deaths-show' => (Icons.sentiment_very_dissatisfied_outlined, Canopy.menu),
          'timer' => (Icons.timer_outlined, Canopy.standBy),
          'timer-add' || 'countdown-add' => (Icons.more_time_rounded, Canopy.standBy),
          'countdown' => (Icons.hourglass_bottom_rounded, Canopy.standBy),
          'away' => (Icons.bedtime_outlined, awayAmber),
          'break' => (Icons.coffee_outlined, Canopy.standBy),
          'break-end' => (Icons.play_circle_outline_rounded, Canopy.add),
          'end-stop' => (Icons.sensors_rounded, Canopy.add),
          'end-later' => (Icons.snooze_rounded, Canopy.quiet),
          'alerts-pause' => (Icons.notifications_paused_outlined, Canopy.standBy),
          'alerts-resume' => (Icons.notifications_active_outlined, Canopy.add),
          'alerts-skip' || 'tts-skip' || 'clip-next' => (Icons.skip_next_rounded, Canopy.menu),
          'tts-clear' || 'emotes-clear' => (Icons.clear_all_rounded, Canopy.remove.fill),
          'hydrate' => (Icons.water_drop_outlined, Canopy.camera),
          'hydrate-snooze' => (Icons.snooze_rounded, Canopy.quiet),
          'nametag' => (Icons.badge_outlined, Canopy.menu),
          'pngtuber-next' => (Icons.face_retouching_natural_rounded, Canopy.menu),
          'points-games' => (Icons.casino_outlined, Canopy.standBy),
          'battles-test' || 'walkers-royale' => (Icons.sports_kabaddi_rounded, Canopy.live),
          'critter-send' => (Icons.pets_rounded, Canopy.add),
          'quiz-start' ||
          'wordbloom-start' ||
          'bingo-start' ||
          'letterrace-start' ||
          'picturepeek-start' => (Icons.play_arrow_rounded, Canopy.add),
          'picturepeek-reveal' => (Icons.visibility_outlined, Canopy.camera),
          'bingo-call' => (Icons.campaign_outlined, Canopy.menu),
          String id when id.endsWith('-pause') => (Icons.pause_rounded, Canopy.standBy),
          String id when id.endsWith('-resume') => (Icons.play_arrow_rounded, Canopy.add),
          String id when id.endsWith('-skip') || id.endsWith('-next') => (Icons.skip_next_rounded, Canopy.menu),
          String id
              when id.endsWith('-end') || id.endsWith('-stop') || id.endsWith('-clear') || id.endsWith('-leave') =>
            (Icons.stop_rounded, Canopy.remove.fill),
          _ => (Icons.bolt_rounded, Canopy.menu),
        };
        icon = i;
        tile = c;
        if (k.id == 'record-pause' && m.recordPaused) {
          ring = const Color(0xFFE5343E);
          under = t('Paused');
        }
        if (k.id == 'away' && m.awayMode) ring = awayAmber;
    }
    // an Add a Button tile is a choice, not the key at work: no running time or state line under its name, so the
    // name keeps both its lines (Hawthorn: "Iniciar dire…" while live at 86 px)
    // a live key says what a press does now (Petal): End Stream while live, Recording while it records (a name of
    // the streamer's own stays)
    final name = k.kind == KeyKind.live && m.live && (k.title == t('Go Live') || k.title == 'Go Live')
        ? t('End Stream')
        : k.kind == KeyKind.record && m.recording && (k.title == t('Record') || k.title == 'Record')
        ? t('Recording|deck key')
        // Away and Back names what a tap does (Petal): Away, then Back while away
        : k.kind == KeyKind.job && k.id == 'away' && k.label.isEmpty && !small
        ? (m.awayMode ? t('Back|away') : t('Away|mode'))
        : k.title;
    if (sending) under = t('Sending…');
    if (small) under = null;
    return Semantics(
      button: true,
      label: [name, ?under].join(', '),
      hint: t('Long press for settings'),
      excludeSemantics: true,
      child: Raised(
        job: job,
        radius: 18,
        ring: ring,
        onTap: onTap,
        onLongPress: onLongPress,
        child: SizedBox.expand(
          child: Padding(
            padding: EdgeInsets.all(small ? 5 : 8),
            // sized from the key itself (Petal 2026-12-27): the icon is about 40% of the key's height, so it is one
            // size across a grid; names come in two sizes (big for one short word, normal for the rest, up to three
            // lines), and only a name with a word too long for the key steps down so no word ever breaks
            child: LayoutBuilder(
              builder: (context, box) {
                final room = min(box.maxHeight, box.maxWidth * 1.1);
                final iconSize = (room * (small ? 0.44 : 0.4)).clamp(18.0, 48.0);
                final normal = (iconSize * 0.36).clamp(10.0, 16.0);
                final lineH = 1.12;
                final underSize = normal * 0.85;
                final left = box.maxHeight - iconSize - 4 - (under != null ? underSize * 1.2 : 0);
                final lines = (left / (normal * lineH * 1.08)).floor().clamp(1, 3);
                var size = _bigName(context, name, normal * 1.25, box.maxWidth) ? normal * 1.25 : normal;
                final word = _longest(context, name, size);
                if (word > box.maxWidth) size = max(7.0, size * box.maxWidth / word); // this name only
                // a hair taller than the key (a font's own line gaps) shrinks a touch rather than spilling over
                return FittedBox(
                  fit: BoxFit.scaleDown,
                  child: SizedBox(
                    width: box.maxWidth,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        KitTile(icon!, tile, size: iconSize),
                        const SizedBox(height: 4),
                        Text(
                          name,
                          textAlign: TextAlign.center,
                          maxLines: lines,
                          overflow: TextOverflow.ellipsis,
                          textScaler: TextScaler.noScaling, // already sized to the key
                          style: TextStyle(color: job.ink, fontSize: size, fontWeight: FontWeight.w800, height: lineH),
                        ),
                        if (under != null)
                          Text(
                            under,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            textScaler: TextScaler.noScaling,
                            style: TextStyle(
                              color: job.ink.withValues(alpha: 0.75),
                              fontSize: underSize,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

/// A name of one word that fits the key at the big size ("Clip", "Capture") shows big.
bool _bigName(BuildContext context, String name, double size, double width) =>
    !name.trim().contains(' ') && _longest(context, name, size) <= width;

class _EmptySlot extends StatelessWidget {
  const _EmptySlot({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: t('Add a button here'),
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onTap,
        child: CustomPaint(
          painter: Dashed(Canopy.muted.withValues(alpha: 0.6)),
          child: Center(child: Icon(Icons.add_rounded, size: 30, color: Canopy.muted)),
        ),
      ),
    );
  }
}

class Dashed extends CustomPainter {
  Dashed(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5;
    final path = Path()..addRRect(RRect.fromRectAndRadius(Offset.zero & size, const Radius.circular(18)).deflate(1));
    for (final metric in path.computeMetrics()) {
      for (double d = 0; d < metric.length; d += 12) {
        canvas.drawPath(metric.extractPath(d, d + 6), paint);
      }
    }
  }

  @override
  bool shouldRepaint(Dashed old) => old.color != color;
}

/// Add a Button (Petal deckplus): Find, then Stream, Blooms, Sound, Leaves (pick a bloom, then what's in it) and
/// Actions (hotkeys, plugins' too). The pick lands in the slot.
class _AddPanel extends StatefulWidget {
  const _AddPanel({
    required this.model,
    required this.hotkeys,
    required this.onPick,
    required this.onClose,
    this.offer = const _Offer(),
  });
  final CompanionModel model;
  final List<DeckKey> hotkeys;
  final _Offer offer;
  final ValueChanged<DeckKey> onPick;
  final VoidCallback onClose;

  @override
  State<_AddPanel> createState() => _AddPanelState();
}

class _AddPanelState extends State<_AddPanel> {
  String find = '';
  String? itemsOf; // a bloom picked for Leaves
  List<DeckKey>? items;

  Future<void> _items(Bloom b) async {
    setState(() {
      itemsOf = b.name;
      items = null;
    });
    final r = await widget.model.client
        .ask('items.list', {'bloom': b.id})
        .catchError((Object _) => <String, dynamic>{});
    final shapes = (r['shapes'] as Map?) ?? const {};
    final seen = <String>{};
    final found = <DeckKey>[
      for (final list in shapes.values)
        if (list is List)
          for (final it in list.whereType<Map>())
            if (seen.add('${it['id']}')) DeckKey(KeyKind.item, id: '${it['id']}', label: '${it['name']}', bloom: b.id),
    ];
    if (mounted) setState(() => items = found);
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    final o = widget.offer;
    final jobs = deckJobs.where((j) => o.has(j.does)).toList();
    bool fits(DeckKey k) => find.isEmpty || k.title.toLowerCase().contains(find.toLowerCase());
    final groups = <(String, List<DeckKey>)>[
      (
        t('Stream'),
        const [DeckKey(KeyKind.live), DeckKey(KeyKind.record), DeckKey(KeyKind.clip), DeckKey(KeyKind.mark)],
      ),
      (t('Blooms'), [for (final b in m.blooms) DeckKey(KeyKind.bloom, id: b.id, label: b.name)]),
      (t('Sound'), [for (final s in m.sounds) DeckKey(KeyKind.sound, id: s.id, label: s.name)]),
      (t('Videos & Sound Files'), [for (final f in m.media) DeckKey(KeyKind.media, id: f.id, label: f.name)]),
      (
        t('Lights'),
        [
          if (m.lights.length > 1) DeckKey(KeyKind.light, id: '*', label: t('All Lights')),
          for (final l in m.lights) DeckKey(KeyKind.light, id: l.id, label: l.name),
        ],
      ),
      (t('Gardens'), [for (final g in o.gardens) DeckKey(KeyKind.garden, id: g, label: g)]),
      (t('Paths'), [for (final p in o.paths) DeckKey(KeyKind.path, id: p, label: p)]),
      (t('Places'), [for (final p in o.places) DeckKey(KeyKind.place, id: p.$1, label: p.$2)]),
      for (final g in const [jobRecording, jobCounters, jobChat, jobGames, jobPlugins])
        (t(g), [for (final j in jobs.where((j) => j.group == g)) DeckKey(KeyKind.job, id: j.id)]),
      // a PC hotkey that does what a job key above does is left out, so the same button isn't offered twice
      (
        t('Actions'),
        [
          for (final h in widget.hotkeys)
            if (!jobs.any((j) => j.does == h.id || t(j.label).toLowerCase() == h.title.toLowerCase())) h,
        ],
      ),
    ];
    return ListView(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 72),
      children: [
        _PanelTitle(icon: Icons.add_rounded, title: t('Add a Button'), onClose: widget.onClose),
        const SizedBox(height: 8),
        TextField(
          onChanged: (v) => setState(() => find = v.trim()),
          style: TextStyle(color: Canopy.bright, fontSize: 15),
          decoration: InputDecoration(
            isDense: true,
            hintText: t('Find a button'),
            hintStyle: TextStyle(color: Canopy.muted),
            prefixIcon: Icon(Icons.search_rounded, color: Canopy.muted, size: 20),
            filled: true,
            fillColor: Canopy.field,
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: BorderSide(color: Canopy.fieldEdge),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
            ),
          ),
        ),
        for (final (name, keys) in groups)
          if (keys.where(fits).isNotEmpty) ...[
            _head(name),
            if (name == t(jobGames))
              // a small heading per game, so 40 play / stop / skip tiles aren't one wall (Petal)
              for (final game in gameNames.keys)
                ...() {
                  final mine = [
                    for (final k in keys.where(fits))
                      if (deckJob(k.id)!.does.startsWith('$game.')) k,
                  ];
                  if (mine.isEmpty) return const <Widget>[];
                  // one tile with the game's own name needs no heading over it (Points Games)
                  if (mine.length == 1 && mine.single.title == t(gameNames[game]!)) return [_tiles(mine)];
                  return [_subhead(t(gameNames[game]!)), _tiles(mine)];
                }()
            else
              _tiles(keys.where(fits).toList()),
          ],
        if (m.blooms.isNotEmpty && find.isEmpty) ...[
          _head(itemsOf == null ? t('Sprigs · Pick a Bloom') : t('Sprigs in {0}', [itemsOf])),
          if (itemsOf == null)
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [for (final b in m.blooms) Chip2(label: b.name, on: false, onTap: () => _items(b))],
            )
          else if (items == null)
            const Padding(
              padding: EdgeInsets.all(12),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (items!.isEmpty)
            Text(t('Nothing in that bloom.'), style: TextStyle(color: Canopy.muted))
          else
            _tiles(items!),
        ],
      ],
    );
  }

  Widget _head(String text) => Padding(
    padding: const EdgeInsets.only(top: 14, bottom: 8),
    child: Text(
      text.toUpperCase(),
      style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w800, letterSpacing: 0.6),
    ),
  );

  Widget _subhead(String text) => Padding(
    padding: const EdgeInsets.only(top: 6, bottom: 6),
    child: Text(
      text,
      style: TextStyle(color: Canopy.text, fontSize: 13, fontWeight: FontWeight.w700),
    ),
  );

  Widget _tiles(List<DeckKey> keys) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: [
      for (final k in keys)
        SizedBox(
          width: 86,
          height: 86,
          child: _Key(model: widget.model, deckKey: k, small: true, onTap: () => widget.onPick(k), onLongPress: () {}),
        ),
    ],
  );
}

class _PanelTitle extends StatelessWidget {
  const _PanelTitle({required this.title, required this.onClose, this.icon});
  final String title;
  final IconData? icon;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      if (icon != null) ...[Icon(icon, color: Canopy.bright, size: 22), const SizedBox(width: 6)],
      Expanded(
        child: Text(
          title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(color: Canopy.bright, fontSize: 18, fontWeight: FontWeight.w800),
        ),
      ),
      ToolTile(color: Canopy.button, icon: Icons.close_rounded, tip: t('Close'), onTap: onClose),
    ],
  );
}

/// A key's settings (Petal deckset): what it does (Change Button), Label, Hold to Confirm, Move, Remove, Save.
class _KeyPanel extends StatefulWidget {
  const _KeyPanel({
    super.key,
    required this.deckKey,
    required this.onSave,
    required this.onRemove,
    required this.onChange,
    required this.onMove,
    required this.canLeft,
    required this.canRight,
    required this.onClose,
    this.colors = true,
  });
  final DeckKey deckKey;

  /// A Light key's light shows colors (else its Color press offers whites only).
  final bool colors;
  final ValueChanged<DeckKey> onSave;
  final VoidCallback onRemove, onChange, onClose;
  final ValueChanged<int>? onMove;
  final bool canLeft, canRight;

  @override
  State<_KeyPanel> createState() => _KeyPanelState();
}

class _KeyPanelState extends State<_KeyPanel> {
  late final label = TextEditingController(text: widget.deckKey.title);
  late bool hold = widget.deckKey.hold;
  late String op = widget.deckKey.op;
  late String color = widget.deckKey.color;

  @override
  void dispose() {
    label.dispose();
    super.dispose();
  }

  String get _does => switch (widget.deckKey.kind) {
    KeyKind.live => t('Go Live / End Stream'),
    KeyKind.record => t('Record / Stop'),
    KeyKind.clip => t('Save a Clip'),
    KeyKind.mark => t('Mark'),
    KeyKind.bloom => t('Show Bloom'),
    KeyKind.sound => t('Mute / Unmute'),
    KeyKind.item => t('Show / Hide a Sprig'),
    KeyKind.action => t('Run Action'),
    KeyKind.media => t('Play a File'),
    KeyKind.light => t('Light'),
    KeyKind.garden => t('Switch Garden'),
    KeyKind.path => t('Switch Path'),
    KeyKind.place => t('Start / Stop a Place'),
    KeyKind.job => t(deckJob(widget.deckKey.id)?.label ?? widget.deckKey.id),
  };

  @override
  Widget build(BuildContext context) {
    final k = widget.deckKey;
    final fixed = k.kind.index < KeyKind.bloom.index; // Go Live, Record, Clip, Mark keep their words
    final small = TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w800);
    return ListView(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 72), // clear of a note along the bottom (Petal)
      children: [
        _PanelTitle(title: k.title, onClose: widget.onClose),
        const SizedBox(height: 10),
        Text(t('Does'), style: small),
        const SizedBox(height: 4),
        Material(
          color: Canopy.card,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: Canopy.sectionEdge),
          ),
          child: ListTile(
            dense: true,
            title: Text(
              fixed || k.kind == KeyKind.job ? _does : '$_does · ${k.label.isEmpty ? k.id : k.label}',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 15),
            ),
            trailing: Text(
              t('Change'),
              style: TextStyle(color: Canopy.apply.fill, fontWeight: FontWeight.w800),
            ),
            onTap: widget.onChange,
          ),
        ),
        if (!fixed) ...[
          const SizedBox(height: 10),
          Text(t('Label'), style: small),
          const SizedBox(height: 4),
          TextField(
            controller: label,
            maxLength: 24,
            style: TextStyle(color: Canopy.bright, fontSize: 15),
            decoration: InputDecoration(
              isDense: true,
              counterText: '',
              filled: true,
              fillColor: Canopy.field,
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide(color: Canopy.fieldEdge),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
              ),
            ),
          ),
        ],
        for (final (kind, choices) in [
          (KeyKind.sound, [('toggle', t('Mute / Unmute')), ('louder', t('Louder')), ('quieter', t('Quieter'))]),
          (KeyKind.place, [('toggle', t('Start / Stop')), ('start', t('Start')), ('stop', t('Stop'))]),
        ])
          if (k.kind == kind) ...[
            const SizedBox(height: 10),
            Text(t('Press'), style: small),
            const SizedBox(height: 4),
            // the both-ways choice on its own row, so all three keep one word size (Petal)
            for (final line in [choices.take(1), choices.skip(1)]) ...[
              Row(
                children: [
                  for (final (i, (id, words)) in line.indexed) ...[
                    if (i > 0) const SizedBox(width: 8),
                    Expanded(
                      child: Chip2(
                        key: Key('${kind.name}Op-$id'),
                        label: words,
                        on: op == id,
                        onTap: () => setState(() => op = id),
                      ),
                    ),
                  ],
                ],
              ),
              const SizedBox(height: 8),
            ],
          ],
        if (k.kind == KeyKind.media) ...[
          const SizedBox(height: 10),
          Text(t('Press'), style: small),
          const SizedBox(height: 4),
          Row(
            children: [
              for (final (i, (id, words)) in [
                ('toggle', t('Play / Pause')),
                ('restart', t('From Start')),
                ('stop', t('Stop')),
              ].indexed) ...[
                if (i > 0) const SizedBox(width: 8),
                Expanded(
                  child: Chip2(
                    key: Key('mediaOp-$id'),
                    label: words,
                    on: op == id,
                    onTap: () => setState(() => op = id),
                  ),
                ),
              ],
            ],
          ),
        ],
        if (k.kind == KeyKind.light) ...[
          const SizedBox(height: 10),
          Text(t('Press'), style: small),
          const SizedBox(height: 4),
          for (final line in [
            [('toggle', t('On / Off')), ('on', t('On')), ('off', t('Off'))],
            [('brighter', t('Brighter')), ('dimmer', t('Dimmer')), ('color', t('Color'))],
          ]) ...[
            Row(
              children: [
                for (final (i, (id, words)) in line.indexed) ...[
                  if (i > 0) const SizedBox(width: 8),
                  Expanded(
                    child: Chip2(
                      key: Key('lightOp-$id'),
                      label: words,
                      on: op == id,
                      onTap: () => setState(() => op = id),
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 8),
          ],
          if (op == 'color')
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final c in [...lightWhites, if (widget.colors) ...lightColors])
                  _Swatch(color: c, on: color == c, onTap: () => setState(() => color = c)),
              ],
            ),
        ],
        if (k.kind != KeyKind.live)
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            value: hold,
            onChanged: (v) => setState(() => hold = v),
            title: Text(
              t('Hold to Confirm'),
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
            ),
          ),
        if (widget.onMove != null)
          Row(
            children: [
              Expanded(
                child: Chip2(
                  label: t('Move Left'),
                  on: false,
                  onTap: widget.canLeft ? () => widget.onMove!(-1) : () {},
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Chip2(
                  label: t('Move Right'),
                  on: false,
                  onTap: widget.canRight ? () => widget.onMove!(1) : () {},
                ),
              ),
            ],
          ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: CanopyButton.job(Canopy.remove, label: t('Remove'), onTap: widget.onRemove),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: CanopyButton.job(
                Canopy.save,
                label: t('Save'),
                onTap: () => widget.onSave(
                  k.copy(
                    label: fixed ? null : label.text.trim(),
                    hold: hold,
                    op: op,
                    color: op == 'color' ? (color.isEmpty ? 'white' : color) : null,
                  ),
                ),
              ),
            ),
          ],
        ),
      ],
    );
  }
}

/// What a Light key's color looks like on the phone: a #hex, or a white's word (warm, white, cool); null for none.
Color? lightShade(String c) {
  if (c.length == 7 && c.startsWith('#')) {
    final v = int.tryParse(c.substring(1), radix: 16);
    return v == null ? null : Color(0xFF000000 | v);
  }
  return switch (c) {
    'warm' => const Color(0xFFF7B267),
    'white' => const Color(0xFFF4F1E6),
    'cool' => const Color(0xFFA9D4F5),
    _ => null,
  };
}

/// One color a Light key can show: a round dot, ringed when picked, its name for screen readers.
class _Swatch extends StatelessWidget {
  const _Swatch({required this.color, required this.on, required this.onTap});
  final String color;
  final bool on;
  final VoidCallback onTap;

  String get _name => switch (color) {
    'warm' => t('Warm'),
    'white' => t('White'),
    'cool' => t('Cool'),
    '#ff0000' => t('Red'),
    '#ff8000' => t('Orange'),
    '#ffff00' => t('Yellow'),
    '#00ff00' => t('Green'),
    '#00ffff' => t('Cyan'),
    '#0000ff' => t('Blue'),
    '#8000ff' => t('Purple'),
    '#ff6eb4' => t('Pink'),
    _ => t('Color'),
  };

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    label: _name,
    child: GestureDetector(
      key: Key('swatch-$color'),
      onTap: onTap,
      child: Container(
        width: 40,
        height: 40,
        decoration: BoxDecoration(
          color: lightShade(color),
          shape: BoxShape.circle,
          border: Border.all(color: on ? Canopy.pickEdge : Canopy.sectionEdge, width: on ? 3.5 : 1.5),
        ),
      ),
    ),
  );
}

/// "End Stream?" (or Go Live?, or any key set to Hold to Confirm): hold the disc for a second (Petal deckhold).
class _HoldCard extends StatefulWidget {
  const _HoldCard({required this.title, required this.note, required this.color});
  final String title, note;
  final Color color;

  @override
  State<_HoldCard> createState() => _HoldCardState();
}

class _HoldCardState extends State<_HoldCard> with SingleTickerProviderStateMixin {
  late final hold = AnimationController(vsync: this, duration: const Duration(seconds: 1))
    ..addStatusListener((s) {
      if (s == AnimationStatus.completed && mounted) {
        Buzz.heavyImpact();
        Navigator.pop(context, true);
      }
    });

  @override
  void dispose() {
    hold.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // a narrow phone (320 wide, long French words): the disc above the words, so no word breaks (Petal)
    final narrow = MediaQuery.sizeOf(context).width < 380;
    // the raised pop-up colour and a thin edge, so it never melts into the keys behind (Petal)
    return Dialog(
      backgroundColor: Canopy.card,
      insetPadding: narrow ? const EdgeInsets.symmetric(horizontal: 20, vertical: 24) : null,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(24),
        side: BorderSide(color: Canopy.sectionEdge),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 18, 24, 18),
        child: Flex(
          direction: narrow ? Axis.vertical : Axis.horizontal,
          mainAxisSize: MainAxisSize.min,
          children: [
            Semantics(
              button: true,
              label: t('Hold for one second'),
              child: GestureDetector(
                onTapDown: (_) => hold.forward(),
                onTapUp: (_) => hold.reverse(),
                onTapCancel: () => hold.reverse(),
                child: AnimatedBuilder(
                  animation: hold,
                  builder: (context, _) => SizedBox(
                    width: 88,
                    height: 88,
                    child: Stack(
                      alignment: Alignment.center,
                      children: [
                        Container(
                          width: 88,
                          height: 88,
                          decoration: BoxDecoration(color: widget.color, shape: BoxShape.circle),
                        ),
                        SizedBox(
                          width: 76,
                          height: 76,
                          child: CircularProgressIndicator(value: hold.value, strokeWidth: 5, color: Colors.white),
                        ),
                        Icon(
                          widget.title == t('Go Live?') ? Icons.sensors_rounded : Icons.stop_rounded,
                          color: Colors.white,
                          size: 34,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(width: 18, height: 14),
            Flexible(
              fit: FlexFit.loose,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: narrow ? CrossAxisAlignment.center : CrossAxisAlignment.start,
                children: [
                  Text(
                    widget.title,
                    textAlign: narrow ? TextAlign.center : TextAlign.start,
                    style: TextStyle(color: Canopy.bright, fontSize: 20, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 4),
                  AnimatedBuilder(
                    animation: hold,
                    builder: (context, _) => Text(
                      hold.value > 0 ? t('Keep Holding… 1 s') : t('Hold the Button for 1 s'),
                      textAlign: narrow ? TextAlign.center : TextAlign.start,
                      style: TextStyle(color: Canopy.muted, fontSize: 15, fontWeight: FontWeight.w800),
                    ),
                  ),
                  if (widget.note.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Text(
                      widget.note,
                      textAlign: narrow ? TextAlign.center : TextAlign.start,
                      style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w700),
                    ),
                  ],
                  TextButton(
                    onPressed: () => Navigator.pop(context, false),
                    style: TextButton.styleFrom(
                      padding: EdgeInsets.zero,
                      minimumSize: const Size(0, 40),
                      alignment: narrow ? Alignment.center : Alignment.centerLeft,
                    ),
                    child: Text(
                      t('Cancel'),
                      style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800),
                    ),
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

/// What the PC offers the Add a Button panel besides its blooms, sounds and files: gardens, paths, places and the
/// Control API's actions (so a plugin's job keys show only once that plugin is added). Asked each time it opens.
class _Offer {
  const _Offer({this.gardens = const [], this.paths = const [], this.places = const [], this.actions});
  final List<String> gardens, paths;
  final List<(String, String)> places;

  /// The PC's actions; null: it didn't say (an older PC), so every job shows and a press says what's missing.
  final Set<String>? actions;

  bool has(String action) => actions?.contains(action) ?? true;

  static Future<_Offer> ask(CompanionModel m) async {
    Future<Map<String, dynamic>> get(String a) => m.client.ask(a).catchError((Object _) => <String, dynamic>{});
    final r = await Future.wait([get('gardens.list'), get('paths.list'), get('places.list'), get('app.actions')]);
    List<String> words(Object? l) => [for (final w in (l as List?) ?? const []) '$w'];
    final acts = r[3]['actions'];
    return _Offer(
      gardens: words(r[0]['gardens']),
      paths: words(r[1]['paths']),
      places: [
        for (final p in ((r[2]['places'] as List?) ?? const []).whereType<Map>())
          if (p['on'] != false) ('${p['id']}', '${p['name'] ?? p['fullName'] ?? p['service'] ?? p['id']}'),
      ],
      actions: acts is List ? {for (final a in acts.whereType<Map>()) '${a['do']}'} : null,
    );
  }
}

/// How wide the longest word of a key's name is at [size].
double _longest(BuildContext context, String words, double size) {
  final p = TextPainter(
    text: TextSpan(
      text: words,
      style: DefaultTextStyle.of(context).style.merge(TextStyle(fontSize: size, fontWeight: FontWeight.w800)),
    ),
    textAlign: TextAlign.center,
    textDirection: TextDirection.ltr,
  );
  final wide = (p..layout()).minIntrinsicWidth;
  p.dispose();
  return wide + 1;
}

/// The action a key asks of the PC (and its hotkey), as the away rules judge it.
(String, String?) deckKeyAction(DeckKey k, CompanionModel m) => switch (k.kind) {
  KeyKind.live => (m.live ? 'stream.stop' : 'stream.start', null),
  KeyKind.record => (m.recording ? 'record.stop' : 'record.start', null),
  KeyKind.clip => ('clip.save', null),
  KeyKind.mark => (m.features.contains('stream.marker') ? 'stream.marker' : 'record.chapter', null),
  KeyKind.bloom => ('bloom.show', null),
  KeyKind.sound => (k.op == 'toggle' ? 'sound.toggle' : 'sound.volume', null),
  KeyKind.item => ('item.toggle', null),
  KeyKind.action => ('hotkey.run', k.id),
  KeyKind.media => ('media.toggle', null),
  KeyKind.light => ('lights.set', null),
  KeyKind.garden => ('garden.switch', null),
  KeyKind.path => ('path.switch', null),
  KeyKind.place => ('place.start', null),
  KeyKind.job => (deckJob(k.id)?.does ?? '', null),
};
