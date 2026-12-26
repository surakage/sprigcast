// Critter Catch on the phone (user 2026-12-25: "to make it easier to track"): the critter on stream and its buttons,
// everyone who catches, and the critter guide. A viewer opens their Field Journal, a critter its page in the guide.
// Only the lists and grids scroll; the search and picks above them stay.
import 'dart:async';
import 'dart:math' show max;

import 'package:flutter/foundation.dart' show Uint8List;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError, Link;
import '../api/critters.dart';
import '../api/model.dart';
import '../i18n.dart';
import '../log.dart';
import '../viewer/items.dart';
import 'kit.dart';
import 'theme.dart';
import 'viewer_bag.dart' show ItemArt, PriceWord;

Future<void> openCritters(BuildContext context, CompanionModel model) => openPage(context, CrittersPage(model: model));

// Words ----------------------------------------------------------------------------------------------------------------

/// SprigCast sends the game's words in English: the ones it sorts critters by are said in the phone's language.
/// (Critters, their types and titles like Forest Keeper stay as the chat and the guide's website say them.)
const rarities = ['common', 'uncommon', 'rare', 'guardian'];
String rarityWord(String rarity) => switch (rarity) {
  'common' => t('Common'),
  'uncommon' => t('Uncommon'),
  'rare' => t('Rare'),
  'guardian' => t('Guardian'),
  _ => rarity,
};

String stageWord(String stage) => switch (stage) {
  'Bloomed' => t('Bloomed'),
  'Elder' => t('Elder'),
  'Never grows' => t('Never Grows'),
  'Guardian' => t('Guardian'),
  _ => stage, // Sprout: SprigCast's own word
};

String levelWord(int level) => t('Lv {0}', [level]);

String clock(Duration d) {
  final s = max(0, d.inSeconds);
  return '${s ~/ 60}:${'${s % 60}'.padLeft(2, '0')}';
}

// Parts ----------------------------------------------------------------------------------------------------------------

TextStyle strongWords([double size = 16]) =>
    TextStyle(fontWeight: FontWeight.w800, fontSize: size, height: 1.2, color: Canopy.bright);
TextStyle quietWords([double size = 13.5]) =>
    TextStyle(fontWeight: FontWeight.w700, fontSize: size, height: 1.25, color: Canopy.muted);

/// A critter's picture. [known] false: only its shape, like a page of the Journal that's still empty.
class CritterArt extends StatefulWidget {
  const CritterArt(this.critters, this.number, this.size, {super.key, this.known = true, this.glimmer = false});
  final CritterPictures critters;
  final int number;
  final double size;
  final bool known, glimmer;

  @override
  State<CritterArt> createState() => _CritterArtState();
}

class _CritterArtState extends State<CritterArt> {
  Uint8List? _bytes;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(CritterArt old) {
    super.didUpdateWidget(old);
    if (old.number != widget.number || old.glimmer != widget.glimmer || old.critters != widget.critters) _load();
  }

  void _load() {
    _bytes = widget.critters.kept(widget.number, widget.glimmer);
    if (_bytes != null) return;
    final (number, glimmer) = (widget.number, widget.glimmer);
    widget.critters.picture(number, glimmer).then((bytes) {
      if (mounted && number == widget.number && glimmer == widget.glimmer) setState(() => _bytes = bytes);
    });
  }

  @override
  Widget build(BuildContext context) {
    final bytes = _bytes;
    if (bytes == null) return SizedBox.square(dimension: widget.size);
    // a list's small pictures aren't kept at full size
    final pixels = (widget.size * MediaQuery.devicePixelRatioOf(context)).round();
    final picture = Image.memory(
      bytes,
      width: widget.size,
      height: widget.size,
      cacheWidth: pixels < 256 ? pixels : null,
      filterQuality: FilterQuality.medium,
      gaplessPlayback: true,
      excludeFromSemantics: true,
    );
    return widget.known
        ? picture
        : ColorFiltered(
            colorFilter: ColorFilter.mode(Canopy.muted.withValues(alpha: 0.32), BlendMode.srcIn),
            child: picture,
          );
  }
}

class TypeChip extends StatelessWidget {
  const TypeChip(this.type, {super.key});
  final String type;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.fromLTRB(5, 3, 9, 3),
    decoration: BoxDecoration(
      color: Canopy.button,
      borderRadius: BorderRadius.circular(20),
      border: Border.all(color: Canopy.buttonEdge),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Image.asset(
          'assets/types/${type.toLowerCase()}.png',
          width: 18,
          height: 18,
          errorBuilder: (_, _, _) => const SizedBox(width: 4, height: 18), // a type newer than this app
        ),
        const SizedBox(width: 5),
        Text(
          type,
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: Canopy.bright),
        ),
      ],
    ),
  );
}

class CritterBar extends StatelessWidget {
  const CritterBar(this.share, {super.key, this.high = 8});
  final double share, high;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(high),
    child: Container(
      height: high,
      color: Canopy.field,
      alignment: Alignment.centerLeft,
      child: FractionallySizedBox(
        widthFactor: share.clamp(0.0, 1.0),
        heightFactor: 1,
        child: ColoredBox(color: Canopy.accent),
      ),
    ),
  );
}

/// A few quiet words where a list would be.
class QuietNote extends StatelessWidget {
  const QuietNote(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 18),
    child: Text(text, textAlign: TextAlign.center, style: quietWords(15)),
  );
}

/// A viewer in a list: their partner, or the place they chat on, beside their name.
class _KeeperRow extends StatelessWidget {
  const _KeeperRow(this.model, this.keeper, {this.month = false, this.level});
  final CompanionModel model;
  final Keeper keeper;
  final bool month;

  /// On a critter's page: the level they caught it at.
  final int? level;

  @override
  Widget build(BuildContext context) {
    final c = model.critters;
    final partner = keeper.partner;
    final lv = level ?? partner?.level ?? 0;
    final tight = small(context);
    return KitRow(
      leading: partner == null
          ? SizedBox(width: 42, child: Center(child: PlaceLogo(keeper.place, size: 30)))
          : CritterArt(c, partner.num, 42, glimmer: partner.glimmer),
      title: keeper.name,
      titleLines: 2,
      sub: month
          ? null
          : [
              t('{0} of {1}', [keeper.caught, c.guide.length]),
              if (keeper.title.isNotEmpty && !tight) keeper.title,
            ].join(' · '),
      keepSub: true,
      value: month
          ? '${keeper.month}'
          : lv > 0
          ? levelWord(lv)
          : null,
      onTap: () => openPage<void>(context, KeeperPage(model: model, keeper: keeper)),
    );
  }
}

/// Reads again while the page is open, and keeps the PC telling this phone about changes only as long as it is.
mixin _Watching<T extends StatefulWidget> on State<T> {
  CritterCatch get critters;

  @override
  void initState() {
    super.initState();
    critters.open();
    critters.people.addListener(peopleChanged);
  }

  @override
  void dispose() {
    critters.people.removeListener(peopleChanged);
    critters.shut();
    super.dispose();
  }

  void peopleChanged() {}
}

// The page -------------------------------------------------------------------------------------------------------------

class CrittersPage extends StatefulWidget {
  const CrittersPage({super.key, required this.model, this.tab = 'now'});
  final CompanionModel model;
  final String tab;

  @override
  State<CrittersPage> createState() => _CrittersPageState();
}

class _CrittersPageState extends State<CrittersPage> with _Watching {
  late String _tab = widget.tab;
  bool _busy = false;

  @override
  CritterCatch get critters => widget.model.critters;

  Future<void> _do(String what) async {
    if (_busy) return;
    setState(() => _busy = true);
    final said = await critters.control(what);
    if (!mounted) return;
    setState(() => _busy = false);
    if (said != null) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(content: Text(said)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return ListenableBuilder(
      listenable: Listenable.merge([widget.model, critters]),
      builder: (context, _) {
        final game = critters.game;
        final off = _busy || widget.model.link != Link.connected;
        return KitPage(
          title: 'Critter Catch',
          bottom: _tab != 'now' || game == null
              ? null
              : Row(
                  children: [
                    Expanded(
                      child: BigButton(
                        key: const Key('critterPause'),
                        label: game.paused ? t('Resume') : t('Pause'),
                        icon: game.paused ? Icons.play_arrow_rounded : Icons.pause_rounded,
                        onTap: off ? null : () => _do(game.paused ? 'resume' : 'pause'),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: game.visitor != null
                          ? BigButton(
                              key: const Key('critterEnd'),
                              label: t('End Visit'),
                              icon: Icons.stop_rounded,
                              job: Canopy.remove,
                              onTap: off ? null : () => _do('end'),
                            )
                          : BigButton(
                              key: const Key('critterSend'),
                              label: t('Send A Critter'),
                              icon: Icons.pets_rounded,
                              job: Canopy.save,
                              onTap: off ? null : () => _do('spawn'),
                            ),
                    ),
                  ],
                ),
          child: PaneSide(
            side: 18,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SizedBox(height: tight ? 8 : 14),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 18),
                  child: Picks(
                    items: [('now', t('Now')), ('viewers', t('Viewers')), ('guide', t('Guide'))],
                    value: _tab,
                    onPick: (v) => setState(() => _tab = v),
                  ),
                ),
                SizedBox(height: tight ? 8 : 14),
                Expanded(
                  child: !critters.here
                      ? QuietNote(t('Add Critter Catch in SprigCast to use this page.'))
                      : switch (_tab) {
                          'now' => MoreBelow(child: _Now(model: widget.model)),
                          'viewers' => _Viewers(model: widget.model),
                          _ => _Guide(model: widget.model),
                        },
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

/// The critter on stream, this stream's counts and the month's best.
class _Now extends StatelessWidget {
  const _Now({required this.model});
  final CompanionModel model;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final c = model.critters;
    final game = c.game;
    if (game == null) return const SizedBox();
    final v = game.visitor;
    final line = game.paused
        ? t('Visits Are Paused')
        : game.live
        ? t('The Next One Is On Its Way')
        : t('Critters Visit While You Are Live');
    return ListView(
      padding: const EdgeInsets.symmetric(horizontal: 18),
      children: [
        if (v == null)
          Padding(
            padding: EdgeInsets.symmetric(vertical: tight ? 4 : 10),
            child: Row(
              children: [
                CritterArt(c, 1, tight ? 72 : 110, known: false),
                SizedBox(width: tight ? 12 : 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(t('No Critter Out'), style: strongWords(tight ? 18 : 22)),
                      const SizedBox(height: 3),
                      Text(line, style: quietWords(14.5)),
                    ],
                  ),
                ),
              ],
            ),
          )
        else ...[
          GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () => openPage<void>(context, CritterPage(model: model, number: v.num)),
            child: Row(
              children: [
                CritterArt(c, v.num, tight ? 96 : 140, glimmer: v.glimmer),
                SizedBox(width: tight ? 12 : 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(t('On Stream Now'), style: quietWords()),
                      Text(v.name, style: strongWords(tight ? 20 : 24)),
                      Text(
                        [
                          if (v.glimmer) 'Glimmer',
                          rarityWord(v.rarity),
                          if (v.level > 0) levelWord(v.level),
                        ].join(' · '),
                        style: quietWords(14.5),
                      ),
                      const SizedBox(height: 7),
                      Wrap(spacing: 6, runSpacing: 6, children: [for (final x in v.types) TypeChip(x)]),
                    ],
                  ),
                ),
              ],
            ),
          ),
          SizedBox(height: tight ? 8 : 12),
          Row(
            children: [
              Text(t('Health'), style: quietWords(14)),
              const SizedBox(width: 12),
              Expanded(child: CritterBar(v.health, high: 10)),
              const SizedBox(width: 12),
              Text('${(v.health * 100).round()}%', style: strongWords(15)),
            ],
          ),
        ],
        if (v != null || game.next != null && game.live && !game.paused) ...[
          const SizedBox(height: 6),
          Row(
            children: [
              Expanded(child: Text(v != null ? t('Leaves In') : t('Next Visit In'), style: quietWords(14))),
              CritterCountdown(v != null ? game.ends! : game.next!, onEnd: () => c.loadGame().catchError((_) {})),
            ],
          ),
        ],
        SizedBox(height: tight ? 10 : 16),
        Group(
          label: t('This Stream'),
          keep: true,
          child: Row(
            children: [
              for (final (n, w) in [
                (game.visits, t('Visits')),
                (game.caught, t('Caught')),
                (game.glimmers, t('Glimmers')),
              ])
                Expanded(
                  child: Column(
                    children: [
                      Text('$n', style: strongWords(tight ? 20 : 24)),
                      Text(w, textAlign: TextAlign.center, style: quietWords()),
                    ],
                  ),
                ),
            ],
          ),
        ),
        if (c.shop case final shop?) ...[
          SizedBox(height: tight ? 8 : 12),
          ListCard(
            children: [
              KitRow(
                key: const Key('shopPrices'),
                leading: ItemArt(_firstBasket(shop), tight ? 32 : 42),
                title: t('Shop Prices'),
                sub: shop.open ? t('Open · {0} things for sale', [shop.prices.length]) : t('Closed'),
                keepSub: true,
                onTap: () => openPage<void>(context, ShopPricesPage(critters: c)),
              ),
            ],
          ),
        ],
        SizedBox(height: tight ? 10 : 14),
        Group(
          label: t('Most Caught This Month'),
          keep: true,
          rows: c.top.isNotEmpty,
          child: c.top.isEmpty
              ? QuietNote(t('Nobody has caught one this month yet.'))
              : ListCard(
                  children: [
                    for (final k in c.top.take(
                      !tight
                          ? 5
                          : v != null && MediaQuery.sizeOf(context).height < 640
                          ? 2
                          : 3,
                    ))
                      _KeeperRow(model, k, month: true),
                  ],
                ),
        ),
        const SizedBox(height: 8),
      ],
    );
  }
}

Item _firstBasket(Shop shop) => shop.prices.firstOrNull?.$1 ?? Item.from(const {'id': 'jar', 'kind': 'basket'});

/// What the shop sells, for the streamer to look at. Nothing is bought or changed here.
class ShopPricesPage extends StatefulWidget {
  const ShopPricesPage({super.key, required this.critters});
  final CritterCatch critters;

  @override
  State<ShopPricesPage> createState() => _ShopPricesPageState();
}

class _ShopPricesPageState extends State<ShopPricesPage> with _Watching {
  @override
  CritterCatch get critters => widget.critters;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: critters,
    builder: (context, _) {
      final tight = small(context);
      final shop = critters.shop;
      final open = shop?.open ?? false;
      final prices = shop?.prices ?? const <(Item, int)>[];
      return KitPage(
        title: t('Shop Prices'),
        bottom: Text(
          t('Only for looking. Open or close the shop in SprigCast on your PC.'),
          textAlign: TextAlign.center,
          style: quietWords(),
        ),
        child: PaneSide(
          side: 18,
          child: MoreBelow(
            child: ListView(
              padding: EdgeInsets.fromLTRB(18, tight ? 8 : 14, 18, 16),
              children: [
                ListCard(
                  children: [
                    KitRow(
                      title: open ? t('The shop is open') : t('The shop is closed'),
                      sub: t('Viewers pay with Chat Bot Points'),
                      keepSub: true,
                      trailing: Icon(
                        open ? Icons.check_circle_rounded : Icons.lock_rounded,
                        size: 24,
                        color: open ? Canopy.accent : Canopy.muted,
                      ),
                    ),
                  ],
                ),
                for (final (label, basket) in [(t('Baskets'), true), (t('Healing'), false)])
                  if (prices.any((p) => p.$1.basket == basket)) ...[
                    SizedBox(height: tight ? 8 : 14),
                    Group(
                      label: label,
                      keep: true,
                      child: ListCard(
                        children: [
                          for (final (item, points) in prices)
                            if (item.basket == basket)
                              KitRow(
                                key: Key('price-${item.id}'),
                                leading: ItemArt(item, tight ? 36 : 46),
                                title: item.name,
                                sub: item.does,
                                keepSub: true,
                                trailing: PriceWord(points),
                              ),
                        ],
                      ),
                    ),
                  ],
              ],
            ),
          ),
        ),
      );
    },
  );
}

/// Counts down by itself, once a second, while it's on screen.
class CritterCountdown extends StatefulWidget {
  const CritterCountdown(this.until, {super.key, required this.onEnd});
  final DateTime until;
  final VoidCallback onEnd;

  @override
  State<CritterCountdown> createState() => _CritterCountdownState();
}

class _CritterCountdownState extends State<CritterCountdown> {
  late final Timer _timer;
  DateTime? _ended;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (PhoneLog.away.value) return;
      setState(() {});
      // the PC says when it left; ask once in case that word was lost
      if (_ended != widget.until && DateTime.now().isAfter(widget.until.add(const Duration(seconds: 2)))) {
        _ended = widget.until;
        widget.onEnd();
      }
    });
  }

  @override
  void dispose() {
    _timer.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Text(clock(widget.until.difference(DateTime.now())), style: strongWords(15));
}

/// Everyone with a catch or a partner, fifty at a time.
class _Viewers extends StatefulWidget {
  const _Viewers({required this.model});
  final CompanionModel model;

  @override
  State<_Viewers> createState() => _ViewersState();
}

class _ViewersState extends State<_Viewers> with _Watching {
  final _words = TextEditingController();
  final _scroll = ScrollController();
  Timer? _typing;
  List<Keeper>? _rows;
  int _total = 0, _ask = 0;
  bool _more = false;

  @override
  CritterCatch get critters => widget.model.critters;

  @override
  void initState() {
    super.initState();
    _load();
    _scroll.addListener(() {
      if (_scroll.position.extentAfter < 400) _next();
    });
  }

  @override
  void dispose() {
    _typing?.cancel();
    _words.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  void peopleChanged() => _load();

  /// From the top; as many as are shown now, up to one answer's fifty (scrolling on reads the rest again).
  Future<void> _load() async {
    final mine = ++_ask;
    try {
      final got = await critters.keepers(search: _words.text.trim());
      if (!mounted || mine != _ask) return;
      setState(() {
        final shown = _rows ?? const <Keeper>[];
        // further down, keep the rows under the finger; the top ones are new
        final fresh = {for (final k in got.keepers) k.id};
        _rows = _scroll.hasClients && _scroll.offset > 0 && shown.length > got.keepers.length
            ? [...got.keepers, ...shown.skip(got.keepers.length).where((k) => !fresh.contains(k.id))]
            : got.keepers;
        _total = got.total;
      });
    } catch (_) {
      if (mounted && mine == _ask) setState(() => _rows ??= []);
    }
  }

  Future<void> _next() async {
    final rows = _rows;
    if (_more || rows == null || rows.length >= _total) return;
    _more = true;
    final mine = _ask;
    try {
      final got = await critters.keepers(search: _words.text.trim(), offset: rows.length);
      if (!mounted || mine != _ask) return;
      final known = {for (final k in rows) k.id};
      setState(() {
        _rows = [...rows, ...got.keepers.where((k) => !known.contains(k.id))];
        _total = got.keepers.isEmpty ? _rows!.length : got.total;
      });
    } catch (_) {
      // the next scroll asks again
    } finally {
      _more = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18),
          child: TextField(
            key: const Key('findKeeper'),
            controller: _words,
            textInputAction: TextInputAction.search,
            onChanged: (_) {
              _typing?.cancel();
              _typing = Timer(const Duration(milliseconds: 300), () {
                if (_scroll.hasClients) _scroll.jumpTo(0);
                _load();
              });
            },
            decoration: kitBox(
              hint: t('Find A Viewer'),
              prefix: Icon(Icons.search_rounded, color: Canopy.muted),
            ),
          ),
        ),
        SizedBox(height: small(context) ? 8 : 12),
        Expanded(
          child: rows == null
              ? const SizedBox()
              : rows.isEmpty
              ? QuietNote(
                  _words.text.trim().isEmpty ? t('Nobody has caught a critter yet.') : t('No viewer by that name.'),
                )
              : ListView.builder(
                  controller: _scroll,
                  padding: const EdgeInsets.fromLTRB(18, 0, 18, 12),
                  itemCount: rows.length,
                  // each row its own piece, so a long list only draws what's in sight; lines as in a ListCard
                  itemBuilder: (context, i) => Bleed(
                    key: ValueKey(rows[i].id),
                    child: Material(
                      type: MaterialType.transparency,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Container(
                            height: 1,
                            margin: EdgeInsets.symmetric(horizontal: i == 0 ? 0 : 18),
                            color: Canopy.edge,
                          ),
                          _KeeperRow(widget.model, rows[i]),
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

/// A critter in a grid.
class CritterCell extends StatelessWidget {
  const CritterCell(
    this.pictures,
    this.critter, {
    super.key,
    this.known = true,
    this.glimmer = false,
    this.under,
    this.ringed = false,
    required this.onTap,
  });
  final CritterPictures pictures;
  final Critter critter;
  final bool known, glimmer;

  /// The small line under its name, in a Field Journal.
  final String? under;

  /// The green ring: a viewer's partner.
  final bool ringed;
  final VoidCallback? onTap;

  /// In a Field Journal: the level it was caught at (0: not known), or that it wasn't.
  static String had(bool known, int level) => !known
      ? t('Not Yet')
      : level > 0
      ? levelWord(level)
      : t('Has It');

  @override
  Widget build(BuildContext context) {
    final edge = BorderRadius.circular(10);
    return Material(
      color: known ? Canopy.button : Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: edge,
        side: ringed
            ? BorderSide(color: Canopy.accent, width: 2)
            : BorderSide(color: known ? Canopy.buttonEdge : Canopy.edge),
      ),
      child: InkWell(
        borderRadius: edge,
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(4, 5, 4, 5),
          child: Stack(
            children: [
              Column(
                children: [
                  Expanded(
                    child: LayoutBuilder(
                      builder: (context, box) => Center(
                        child: CritterArt(
                          pictures,
                          critter.number,
                          box.biggest.shortestSide.floorToDouble(),
                          known: known,
                          glimmer: glimmer,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 2),
                  OneLine(
                    known ? critter.name : critter.no,
                    least: 0.6,
                    style: (known ? strongWords(12.5) : quietWords(12.5)),
                  ),
                  if (under case final under?) OneLine(under, least: 0.6, style: quietWords(12)),
                ],
              ),
              if (ringed)
                Positioned(
                  top: 0,
                  left: 1,
                  child: Icon(Icons.favorite_rounded, size: 16, semanticLabel: t('Partner'), color: Canopy.accent),
                ),
              if (glimmer)
                Positioned(
                  top: 0,
                  right: 1,
                  child: Icon(
                    Icons.auto_awesome_rounded,
                    size: 16,
                    semanticLabel: 'Glimmer',
                    color: Canopy.dark ? const Color(0xFFF2C94C) : const Color(0xFF9A6A00),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Three across on a small phone, four on a big one, more on a tablet; taller cells for bigger text.
class CritterGrid extends StatelessWidget {
  const CritterGrid({super.key, required this.count, required this.cell, this.levels = false});
  final int count;
  final Widget Function(int i) cell;
  final bool levels;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final across = small(context) || snug(context) || box.maxWidth < 330 ? 3 : max(4, box.maxWidth ~/ 120);
      final wide = (box.maxWidth - 8 * (across - 1)) / across;
      final words = MediaQuery.textScalerOf(context).scale(levels ? 34 : 18);
      return GridView.builder(
        padding: const EdgeInsets.only(bottom: 12),
        gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
          crossAxisCount: across,
          mainAxisSpacing: 8,
          crossAxisSpacing: 8,
          mainAxisExtent: wide * 0.86 + words + 12,
        ),
        itemCount: count,
        itemBuilder: (context, i) => cell(i),
      );
    },
  );
}

class _Guide extends StatefulWidget {
  const _Guide({required this.model});
  final CompanionModel model;

  @override
  State<_Guide> createState() => _GuideState();
}

class _GuideState extends State<_Guide> {
  final _words = TextEditingController();
  String _rarity = '';

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  bool _fits(Critter c) {
    if (_rarity.isNotEmpty && c.rarity != _rarity) return false;
    final w = _words.text.trim().toLowerCase().replaceFirst('#', '');
    return w.isEmpty ||
        c.name.toLowerCase().contains(w) ||
        int.tryParse(w) == c.number ||
        c.types.any((x) => x.toLowerCase().startsWith(w));
  }

  Future<void> _pick() async {
    final got = await showKitSheet<String>(
      context,
      (context) => KitSheet(
        title: t('Show'),
        children: [
          ListCard(
            children: [
              for (final r in ['', ...rarities])
                KitRow(
                  key: Key('rarity-$r'),
                  title: r.isEmpty ? t('All') : rarityWord(r),
                  trailing: RadioDot(on: r == _rarity),
                  onTap: () => Navigator.pop(context, r),
                ),
            ],
          ),
        ],
      ),
    );
    if (got != null && mounted) setState(() => _rarity = got);
  }

  @override
  Widget build(BuildContext context) {
    final found = widget.model.critters.guide.where(_fits).toList();
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: TextField(
                  key: const Key('findCritter'),
                  controller: _words,
                  textInputAction: TextInputAction.search,
                  onChanged: (_) => setState(() {}),
                  decoration: kitBox(
                    hint: t('Find A Critter'),
                    prefix: Icon(Icons.search_rounded, color: Canopy.muted),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              SmallButton(
                key: const Key('guideRarity'),
                label: _rarity.isEmpty ? t('All') : rarityWord(_rarity),
                icon: Icons.expand_more_rounded,
                iconAfter: true,
                flat: true,
                onTap: _pick,
              ),
            ],
          ),
          SizedBox(height: small(context) ? 8 : 12),
          Expanded(
            child: found.isEmpty && widget.model.critters.guide.isNotEmpty
                ? QuietNote(t('No critter matches.'))
                : CritterGrid(
                    count: found.length,
                    cell: (i) => CritterCell(
                      widget.model.critters,
                      found[i],
                      onTap: () => openPage<void>(context, CritterPage(model: widget.model, number: found[i].number)),
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}

// A viewer -------------------------------------------------------------------------------------------------------------

/// One viewer, read again whenever somebody's catches, items or partner change.
mixin _OneKeeper<T extends StatefulWidget> on State<T>, _Watching<T> {
  CompanionModel get model;

  /// As the list had them: shown at once, then read again with their whole Field Journal.
  Keeper get first;
  Keeper? _full;
  String _said = '';

  @override
  CritterCatch get critters => model.critters;

  @override
  void initState() {
    super.initState();
    peopleChanged();
  }

  @override
  Future<void> peopleChanged() async {
    try {
      final got = await critters.keeper(first.id);
      if (!mounted) return;
      setState(() {
        _full = got;
        _said = '';
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _said = e.message);
    }
  }
}

class KeeperPage extends StatefulWidget {
  const KeeperPage({super.key, required this.model, required this.keeper});
  final CompanionModel model;
  final Keeper keeper;

  @override
  State<KeeperPage> createState() => _KeeperPageState();
}

class _KeeperPageState extends State<KeeperPage> with _Watching, _OneKeeper {
  @override
  CompanionModel get model => widget.model;
  @override
  Keeper get first => widget.keeper;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return ListenableBuilder(
      listenable: critters,
      builder: (context, _) {
        final k = _full ?? widget.keeper;
        final p = k.partner;
        final grown = p?.growsAt;
        return KitPage(
          title: k.name,
          child: PaneSide(
            side: 18,
            child: MoreBelow(
              child: ListView(
                padding: EdgeInsets.fromLTRB(18, tight ? 6 : 12, 18, 16),
                children: [
                  if (p == null)
                    Row(
                      children: [
                        PlaceLogo(k.place, size: tight ? 34 : 44),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Text(
                            t('No partner yet. They pick one by typing !starter in chat.'),
                            style: quietWords(14.5),
                          ),
                        ),
                      ],
                    )
                  else
                    GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTap: () => openPage<void>(context, CritterPage(model: widget.model, number: p.num)),
                      child: Row(
                        children: [
                          CritterArt(critters, p.num, tight ? 78 : 112, glimmer: p.glimmer),
                          const SizedBox(width: 14),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(t('Partner'), style: quietWords()),
                                Text(
                                  [
                                    critters.critter(p.num)?.name ?? '',
                                    levelWord(p.level),
                                  ].where((w) => w.isNotEmpty).join(' · '),
                                  style: strongWords(tight ? 17 : 20),
                                ),
                                const SizedBox(height: 7),
                                CritterBar(p.need > 0 ? p.xp / p.need : 0),
                                const SizedBox(height: 5),
                                // the list's row doesn't say when it grows, so nothing is said until the page knows
                                Text(
                                  _full == null
                                      ? ''
                                      : grown == null
                                      ? t('Full Grown')
                                      : t('Grows At Lv {0}', [grown]),
                                  style: quietWords(13),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  if (p?.health case final health?) ...[
                    SizedBox(height: tight ? 6 : 10),
                    _Health(health, p!.fullHealth, p.effect),
                  ],
                  if (_said.isNotEmpty) QuietNote(_said),
                  if (k.items case final items?) ...[
                    SizedBox(height: tight ? 8 : 14),
                    Group(
                      label: t('Items'),
                      keep: true,
                      child: ListCard(
                        children: [
                          for (final (item, n) in items)
                            KitRow(
                              key: Key('has-${item.id}'),
                              leading: ItemArt(item, tight ? 30 : 38, faded: n == 0),
                              title: item.name,
                              trailing: Text(
                                '× $n',
                                style: strongWords().copyWith(color: n == 0 ? Canopy.muted : Canopy.bright),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ],
                  SizedBox(height: tight ? 8 : 14),
                  Group(
                    label: t('Field Journal'),
                    keep: true,
                    child: ListCard(
                      children: [
                        KitRow(
                          key: const Key('journal'),
                          title: t('{0} of {1}', [k.caught, critters.guide.length]),
                          sub: [
                            if (k.title.isNotEmpty) k.title,
                            t('This Month: {0}', [k.month]),
                          ].join(' · '),
                          keepSub: true,
                          onTap: () => openPage<void>(context, JournalPage(model: widget.model, keeper: k)),
                        ),
                      ],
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
}

/// A viewer's partner's health, as the PC said it. (Theirs to heal: nothing to press here.)
class _Health extends StatelessWidget {
  const _Health(this.share, this.full, this.effect);
  final double share;
  final int full;
  final String effect;

  @override
  Widget build(BuildContext context) {
    final words = effectWords(effect);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Text(t('Health'), style: quietWords(14)),
            const SizedBox(width: 12),
            Expanded(child: CritterBar(share, high: 10)),
            const SizedBox(width: 10),
            Text(
              full > 0 ? t('{0} of {1}', [(full * share).round(), full]) : '${(share * 100).round()}%',
              style: strongWords(15),
            ),
          ],
        ),
        if (words != null) ...[
          const SizedBox(height: 4),
          Text('${words.$1}: ${words.$2}', style: quietWords(13.5).copyWith(color: Canopy.warn)),
        ],
      ],
    );
  }
}

/// Which of the 151 a viewer has.
class JournalPage extends StatefulWidget {
  const JournalPage({super.key, required this.model, required this.keeper});
  final CompanionModel model;
  final Keeper keeper;

  @override
  State<JournalPage> createState() => _JournalPageState();
}

class _JournalPageState extends State<JournalPage> with _Watching, _OneKeeper {
  String _show = 'all';

  @override
  CompanionModel get model => widget.model;
  @override
  Keeper get first => widget.keeper;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return ListenableBuilder(
      listenable: critters,
      builder: (context, _) {
        final k = _full ?? widget.keeper;
        final all = critters.guide;
        final shown = [
          for (final c in all)
            if (_show == 'all' || (_show == 'has') == k.numbers.contains(c.number)) c,
        ];
        return KitPage(
          title: k.name,
          child: PaneSide(
            side: 18,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  SizedBox(height: tight ? 8 : 14),
                  Row(
                    children: [
                      Text(t('{0} of {1}', [k.caught, all.length]), style: strongWords(17)),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(k.title, textAlign: TextAlign.end, style: quietWords(14)),
                      ),
                    ],
                  ),
                  const SizedBox(height: 7),
                  CritterBar(all.isEmpty ? 0 : k.caught / all.length, high: 10),
                  const SizedBox(height: 7),
                  Text('${t('This Month: {0}', [k.month])} · ${t('Glimmers: {0}', [k.glimmers])}', style: quietWords()),
                  SizedBox(height: tight ? 8 : 14),
                  Picks(
                    items: [('all', t('All')), ('has', t('Caught')), ('not', t('Missing'))],
                    value: _show,
                    onPick: (v) => setState(() => _show = v),
                  ),
                  const SizedBox(height: 10),
                  Expanded(
                    child: _full == null && k.numbers.isEmpty
                        ? QuietNote(_said)
                        : CritterGrid(
                            count: shown.length,
                            levels: true,
                            cell: (i) => CritterCell(
                              critters,
                              shown[i],
                              known: k.numbers.contains(shown[i].number),
                              glimmer: k.glimmerNumbers.contains(shown[i].number),
                              under: CritterCell.had(
                                k.numbers.contains(shown[i].number),
                                k.levels[shown[i].number] ?? 0,
                              ),
                              onTap: () =>
                                  openPage<void>(context, CritterPage(model: widget.model, number: shown[i].number)),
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
}

// A critter ------------------------------------------------------------------------------------------------------------

class CritterPage extends StatefulWidget {
  const CritterPage({super.key, required this.model, required this.number});
  final CompanionModel model;
  final int number;

  @override
  State<CritterPage> createState() => _CritterPageState();
}

class _CritterPageState extends State<CritterPage> with _Watching {
  ({int count, List<Keeper> keepers})? _who;

  @override
  CritterCatch get critters => widget.model.critters;

  @override
  void initState() {
    super.initState();
    peopleChanged();
  }

  @override
  void didUpdateWidget(CritterPage old) {
    super.didUpdateWidget(old);
    if (old.number != widget.number) {
      _who = null;
      peopleChanged();
    }
  }

  @override
  Future<void> peopleChanged() async {
    final asked = widget.number;
    try {
      final got = await critters.keepersOf(asked);
      if (mounted && asked == widget.number) setState(() => _who = got);
    } catch (_) {
      // the guide's part of the page stands by itself
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: critters,
    builder: (context, _) {
      final tight = small(context);
      final c = critters.critter(widget.number);
      if (c == null) return const KitPage(title: '', child: SizedBox());
      final who = _who;
      Widget fact(String label, String value, {int? opens}) {
        final row = Padding(
          padding: EdgeInsets.symmetric(vertical: tight ? 5 : 8),
          child: Row(
            children: [
              Text(label, style: quietWords(14.5)),
              const SizedBox(width: 16),
              Expanded(
                child: Text(value, textAlign: TextAlign.end, style: strongWords(15)),
              ),
              if (opens != null) ...[
                const SizedBox(width: 4),
                Icon(Icons.chevron_right_rounded, size: 22, color: Canopy.muted),
              ],
            ],
          ),
        );
        return opens == null
            ? row
            : InkWell(
                key: Key('form-$opens'),
                onTap: () => openPage<void>(context, CritterPage(model: widget.model, number: opens)),
                child: row,
              );
      }

      String types(List<String> all) => all.isEmpty ? t('None') : all.join(', ');
      final from = c.growsFrom == null ? null : critters.critter(c.growsFrom!);
      final into = c.growsInto == null ? null : critters.critter(c.growsInto!);
      return KitPage(
        title: '${c.no} ${c.name}',
        child: PaneSide(
          side: 18,
          child: ListView(
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 10),
            children: [
              Center(child: CritterArt(critters, c.number, tight ? 130 : 210)),
              const SizedBox(height: 8),
              Wrap(
                alignment: WrapAlignment.center,
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  for (final x in c.types) TypeChip(x),
                  Text({rarityWord(c.rarity), stageWord(c.stage)}.join(' · '), style: strongWords(15)),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                c.entry,
                style: TextStyle(fontSize: 15.5, height: 1.4, fontWeight: FontWeight.w600, color: Canopy.text),
              ),
              const SizedBox(height: 14),
              Group(
                label: t('About'),
                keep: true,
                rows: true,
                child: Material(
                  type: MaterialType.transparency,
                  child: Column(
                    children: [
                      fact(t('Strong Against'), types(c.strong)),
                      fact(t('Weak To'), types(c.weak)),
                      if (c.kind.isNotEmpty) fact(t('Kind'), c.kind),
                      if (c.home.isNotEmpty) fact(t('Lives In'), c.home),
                      if (c.snack.isNotEmpty) fact(t('Favorite Snack'), c.snack),
                      if (from != null) fact(t('Grows From'), from.name, opens: from.number),
                      if (into != null)
                        fact(
                          t('Grows Into'),
                          [into.name, if (c.growsAt != null) levelWord(c.growsAt!)].join(' · '),
                          opens: into.number,
                        ),
                    ],
                  ),
                ),
              ),
              if (who != null) ...[
                const SizedBox(height: 14),
                Group(
                  label: t('Viewers Who Have It: {0}', [who.count]),
                  keep: true,
                  rows: who.keepers.isNotEmpty,
                  child: who.keepers.isEmpty
                      ? QuietNote(t('Nobody has caught this one yet.'))
                      : ListCard(
                          children: [for (final k in who.keepers) _KeeperRow(widget.model, k, level: k.caughtLevel)],
                        ),
                ),
              ],
            ],
          ),
        ),
      );
    },
  );
}
