// A viewer's Bag (Petal's critter-viewer boards 7 and 8, approved by the user 2026-12-26): what they carry, the shop, and
// healing their partner. Chat Bot Points only; SprigCast on the streamer's PC decides and answers every tap.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import '../viewer/guide.dart';
import '../viewer/items.dart';
import '../viewer/viewer.dart';
import 'critters_page.dart';
import 'kit.dart';
import 'theme.dart';

void sayHere(BuildContext context, String words) => ScaffoldMessenger.of(context)
  ..hideCurrentSnackBar()
  ..showSnackBar(SnackBar(content: Text(words)));

/// 1250 as "1,250", the way the app's language writes it.
String pointsWord(int n) {
  final digits = '$n',
      comma = switch (appLang.value) {
        'es' => '.',
        'fr' => '\u202f',
        _ => ',',
      };
  return [
    for (final (i, d) in digits.split('').indexed) ...[if (i > 0 && (digits.length - i) % 3 == 0) comma, d],
  ].join();
}

/// An item's picture. The healing items have none yet: an icon in its own colour.
class ItemArt extends StatelessWidget {
  const ItemArt(this.item, this.size, {super.key, this.faded = false});
  final Item item;
  final double size;
  final bool faded;

  static const _icons = {
    // healing grows from a drop to a full tonic, moves (leaf green, so gold stays with
    // honey) from a seed to a bloom (Critter Catch 101, 2026-12-27)
    'dewdrop': (Icons.opacity_rounded, Color(0xFF7FA3E8)),
    'dewberry': (Icons.water_drop_rounded, Color(0xFF5B7FDB)),
    'honeyberry': (Icons.hive_rounded, Color(0xFFD9A320)),
    'sunpetal': (Icons.local_florist_rounded, Color(0xFFE0922F)),
    'zestseed': (Icons.grain_rounded, Color(0xFF7DA83A)),
    'zestsprig': (Icons.grass_rounded, Color(0xFF6E9E2E)),
    'zestroot': (Icons.bolt_rounded, Color(0xFF5F8F24)),
    'zestbloom': (Icons.filter_vintage_rounded, Color(0xFF4F7F1C)),
    'coolmint': (Icons.eco_rounded, Color(0xFF2FA98C)),
    'warmstone': (Icons.local_fire_department_rounded, Color(0xFFD9653B)),
    'drymoss': (Icons.wb_sunny_rounded, Color(0xFF8A9A4B)),
    'wakepepper': (Icons.alarm_rounded, Color(0xFFC94A3A)),
    'shears': (Icons.content_cut_rounded, Color(0xFF7D8C99)),
    'clearbell': (Icons.notifications_rounded, Color(0xFFC79A2B)),
    'bravenut': (Icons.shield_rounded, Color(0xFFA0703F)),
    'balm': (Icons.spa_rounded, Color(0xFF4FA34F)),
  };

  @override
  Widget build(BuildContext context) {
    final plain = _icons[item.id];
    Widget drawn((IconData, Color) of) => SizedBox.square(
      dimension: size,
      child: Center(child: KitTile(of.$1, of.$2, size: size * 0.86)),
    );
    return Opacity(
      opacity: faded ? 0.4 : 1,
      child: plain != null
          ? drawn(plain)
          : Image.asset(
              'assets/items/${item.id}.webp',
              width: size,
              height: size,
              cacheWidth: (size * MediaQuery.devicePixelRatioOf(context)).round().clamp(1, 160),
              filterQuality: FilterQuality.medium,
              excludeFromSemantics: true,
              errorBuilder: (_, _, _) => drawn((Icons.healing_rounded, Canopy.accent)),
            ),
    );
  }
}

/// The mark in front of a price.
class PointMark extends StatelessWidget {
  const PointMark({super.key, this.size = 8.5});
  final double size;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.symmetric(horizontal: size * 0.25),
    child: Transform.rotate(
      angle: 0.7854,
      child: Container(width: size, height: size, color: Canopy.bright),
    ),
  );
}

/// A price in points, never money.
class PriceWord extends StatelessWidget {
  const PriceWord(this.points, {super.key});
  final int points;

  @override
  Widget build(BuildContext context) => Semantics(
    label: t('{0} points', [pointsWord(points)]),
    excludeSemantics: true,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        const PointMark(),
        const SizedBox(width: 5),
        Text(pointsWord(points), style: strongWords(14.5)),
      ],
    ),
  );
}

/// Draws again every few seconds while the partner heals: nothing is asked, the time alone says how far it is.
class Healing extends StatefulWidget {
  const Healing({super.key, required this.viewer, required this.builder});
  final Viewer viewer;
  final Widget Function(BuildContext context, MyPartner partner) builder;

  @override
  State<Healing> createState() => _HealingState();
}

class _HealingState extends State<Healing> {
  Timer? _tick;

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.viewer.state?.partner;
    _tick?.cancel();
    if (p == null) return const SizedBox();
    if (p.hurt || p.tired) {
      _tick = Timer(const Duration(seconds: 10), () {
        if (mounted) setState(() {});
      });
    }
    return widget.builder(context, p);
  }
}

/// "Singed: It loses a little health each turn."
String effectLine(MyPartner p) => switch (effectWords(p.effect)) {
  (final name, final does) => '$name: $does',
  null => p.effect,
};

/// How the partner is, in one line: healing by itself, or what ails it.
String healWords(MyPartner p, {bool effect = true}) => [
  if (p.hurt) t('It heals by itself. Full in about {0} min.', [p.healsIn]),
  if (effect && p.effect.isNotEmpty) effectLine(p),
  if (!p.hurt && p.effect.isEmpty) p.tired ? t('Its moves come back with time.') : t('Healthy and ready.'),
].join(' ');

/// Health as a bar and "97 of 156".
class HealthRow extends StatelessWidget {
  const HealthRow(this.partner, {super.key, this.end, this.short = false});
  final MyPartner partner;

  /// Its effect stands in for the word Health, where a line of its own has no room (small phones).
  final bool short;
  final Widget? end;

  @override
  Widget build(BuildContext context) {
    final full = partner.stats.length == 4 ? partner.stats.first : 0;
    return Row(
      children: [
        if (short && partner.effect.isNotEmpty)
          Text(effectWords(partner.effect)?.$1 ?? partner.effect, style: quietWords(14).copyWith(color: Canopy.warn))
        else
          Text(t('Health'), style: quietWords(14)),
        const SizedBox(width: 12),
        Expanded(child: CritterBar(partner.health, high: 10)),
        const SizedBox(width: 10),
        Text(
          full > 0 ? t('{0} of {1}', [(full * partner.health).round(), full]) : '${(partner.health * 100).round()}%',
          style: strongWords(15),
        ),
        if (end != null) ...[const SizedBox(width: 10), end!],
      ],
    );
  }
}

/// Uses items one at a time; the button waits until SprigCast has it.
mixin UsesItems<T extends StatefulWidget> on State<T> {
  bool busy = false;

  Future<void> use(Viewer v, Item item) async {
    if (busy) return;
    setState(() => busy = true);
    final why = await v.useItem(item.id);
    if (!mounted) return;
    setState(() => busy = false);
    if (why != null) sayHere(context, why); // (else SprigCast's own answer comes as a message)
  }
}

/// One item they carry: how many, and Use for one that helps their partner.
class _Owned extends StatelessWidget {
  const _Owned(this.item, this.count, {this.onUse, this.usable = true, this.words = false});
  final Item item;
  final int count;
  final VoidCallback? onUse;

  /// Baskets are thrown, not used.
  final bool usable;

  /// Say what it does on small phones too.
  final bool words;

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    return KitRow(
      key: Key('own-${item.id}'),
      leading: ItemArt(item, tight ? 34 : 46, faded: count == 0),
      title: item.name,
      titleColor: count == 0 ? Canopy.muted : null,
      sub: item.does,
      keepSub: words,
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text('× $count', style: strongWords(15).copyWith(color: count == 0 ? Canopy.muted : null)),
          if (usable && count > 0) ...[
            const SizedBox(width: 10),
            SmallButton(key: Key('use-${item.id}'), label: t('Use'), job: Canopy.save, onTap: onUse),
          ],
        ],
      ),
    );
  }
}

class ViewerBag extends StatefulWidget {
  const ViewerBag({super.key, required this.viewer, required this.shop, required this.onShop});
  final Viewer viewer;

  /// The Shop side is on.
  final bool shop;
  final ValueChanged<bool> onShop;

  @override
  State<ViewerBag> createState() => _ViewerBagState();
}

class _ViewerBagState extends State<ViewerBag> with UsesItems {
  Viewer get v => widget.viewer;

  @override
  Widget build(BuildContext context) {
    final s = v.state!, tight = small(context), side = tight ? 14.0 : 18.0;
    final closed = widget.shop && !s.shopOpen;
    final rows = widget.shop ? _shop(s) : _items(s);
    return PaneSide(
      side: side,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: EdgeInsets.fromLTRB(side, tight ? 7 : 12, side, tight ? 8 : 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Text(t('{0} points', [pointsWord(s.points)]), style: strongWords(18)),
                    if (!tight) ...[
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(t('Chat on stream to earn more'), textAlign: TextAlign.end, style: quietWords(13)),
                      ),
                    ],
                  ],
                ),
                SizedBox(height: tight ? 7 : 10),
                Picks(items: [(false, t('Items')), (true, t('Shop'))], value: widget.shop, onPick: widget.onShop),
              ],
            ),
          ),
          Expanded(
            child: closed
                ? _closed(s)
                : MoreBelow(
                    child: RefreshIndicator(
                      onRefresh: v.read,
                      child: ListView(
                        key: PageStorageKey('bag-${widget.shop}'),
                        physics: const AlwaysScrollableScrollPhysics(),
                        padding: EdgeInsets.fromLTRB(side, 0, side, 16),
                        children: rows,
                      ),
                    ),
                  ),
          ),
          if (!widget.shop && s.partner != null)
            Padding(
              padding: EdgeInsets.symmetric(horizontal: side),
              child: _foot(s),
            ),
        ],
      ),
    );
  }

  List<Widget> _items(ViewerState s) {
    // what they carry and what they could buy; a remedy nobody sells yet isn't promised
    final known = [
      for (final i in critterGuide.items)
        if (s.have(i) > 0 || s.prices.containsKey(i.id) || i.basket) i,
    ];
    final p = s.partner,
        owned = [
          for (final i in known)
            if (s.have(i) > 0) i,
        ];
    // what they have comes first: with every Basket listed, the healing ones would sit far below the fold
    final groups = [
      (
        t('Baskets'),
        [
          for (final i in owned)
            if (i.basket) i,
        ],
      ),
      for (final (label, kind) in _kinds)
        (
          label,
          [
            for (final i in owned)
              if (i.kind == kind) i,
          ],
        ),
      (
        t('Not In Your Bag Yet'),
        [
          for (final i in known)
            if (s.have(i) == 0) i,
        ],
      ),
    ].where((g) => g.$2.isNotEmpty);
    return [
      for (final (n, (label, items)) in groups.indexed) ...[
        if (n > 0) SizedBox(height: small(context) ? 8 : 14),
        Group(
          label: label,
          keep: true,
          child: ListCard(
            children: [
              for (final i in items)
                _Owned(
                  i,
                  s.have(i),
                  usable: !i.basket,
                  onUse: !i.basket && !busy && s.live && (p?.helps(i) ?? false) ? () => use(v, i) : null,
                ),
            ],
          ),
        ),
      ],
    ];
  }

  Widget _foot(ViewerState s) => Healing(
    viewer: v,
    builder: (context, p) => ListCard(
      children: [
        KitRow(
          key: const Key('bagPartner'),
          leading: CritterArt(critterGuide, p.num, small(context) ? 32 : 44, glimmer: p.glimmer),
          title: t('{0} · Health {1}%', [critterGuide.critter(p.num)?.name ?? '', (p.health * 100).round()]),
          sub: healWords(p),
        ),
      ],
    ),
  );

  /// The items after the Baskets, each kind under its own heading: move refills and remedies don't heal (Petal).
  static List<(String, String)> get _kinds => [(t('Healing'), 'healing'), (t('Moves'), 'energy'), (t('Cures'), 'cure')];

  List<Widget> _shop(ViewerState s) {
    final sold = [
      for (final i in critterGuide.items)
        if (s.prices.containsKey(i.id)) i,
    ];
    return [
      for (final (n, (label, kind)) in [(t('Baskets'), 'basket'), ..._kinds].indexed)
        if (sold.any((i) => i.kind == kind)) ...[
          if (n > 0) SizedBox(height: small(context) ? 8 : 14),
          Group(
            label: label,
            keep: true,
            child: ListCard(
              children: [
                for (final i in sold)
                  if (i.kind == kind) _forSale(s, i),
              ],
            ),
          ),
        ],
    ];
  }

  /// A narrow side has the price over the button, so the words keep their room.
  Widget _forSale(ViewerState s, Item i) =>
      LayoutBuilder(builder: (context, box) => _sale(s, i, small(context) || box.maxWidth < 380));

  Widget _sale(ViewerState s, Item i, bool narrow) => KitRow(
    key: Key('sale-${i.id}'),
    leading: ItemArt(i, small(context) ? 36 : 48),
    title: i.name,
    sub: '${i.does}\n${t('You have {0}', [s.have(i)])}',
    keepSub: true,
    trailing: Flex(
      direction: narrow ? Axis.vertical : Axis.horizontal,
      mainAxisSize: MainAxisSize.min,
      children: [
        PriceWord(s.prices[i.id]!),
        SizedBox(width: narrow ? 0 : 10, height: 3),
        SmallButton(
          key: Key('buy-${i.id}'),
          label: t('Buy'),
          job: Canopy.save,
          onTap: () => showKitSheet<void>(context, (context) => BuySheet(viewer: v, item: i)),
        ),
      ],
    ),
  );

  Widget _closed(ViewerState s) => EvenPage(
    spread: MainAxisAlignment.center,
    children: [
      Column(
        children: [
          if (critterGuide.items.firstOrNull case final i?) ItemArt(i, small(context) ? 90 : 140),
          const SizedBox(height: 12),
          Text(t('The Shop Is Closed'), textAlign: TextAlign.center, style: strongWords(21)),
          const SizedBox(height: 6),
          Text(
            s.live
                ? t('{0} has the shop off right now. Your items are safe.', [v.now?.name ?? ''])
                : t("{0} isn't live. The shop opens during the stream.", [v.now?.name ?? '']),
            textAlign: TextAlign.center,
            style: quietWords(15),
          ),
        ],
      ),
    ],
  );
}

class BuySheet extends StatefulWidget {
  const BuySheet({super.key, required this.viewer, required this.item});
  final Viewer viewer;
  final Item item;

  @override
  State<BuySheet> createState() => _BuySheetState();
}

class _BuySheetState extends State<BuySheet> {
  int _count = 1;
  bool _busy = false;

  Future<void> _buy() async {
    setState(() => _busy = true);
    final why = await widget.viewer.buy(widget.item.id, _count);
    if (!mounted) return;
    if (why == null) return Navigator.pop(context); // SprigCast's answer comes as a message
    setState(() => _busy = false);
    sayHere(context, why);
  }

  Widget _step(String key, IconData icon, String words, int by) => Semantics(
    button: true,
    label: words,
    child: SmallButton(
      key: Key(key),
      label: '',
      icon: icon,
      onTap: _count + by < 1 || _count + by > buyMost ? null : () => setState(() => _count += by),
    ),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.viewer,
    builder: (context, _) {
      final s = widget.viewer.state, i = widget.item, price = s?.prices[i.id];
      final tight = small(context);
      if (s == null || price == null) {
        return KitSheet(
          title: t('Buy {0}', [i.name]),
          closeLabel: t('Done'),
          children: [Text(t('The Shop Is Closed'), style: quietWords(15))],
        );
      }
      final total = price * _count, short = total - s.points;
      return KitSheet(
        title: t('Buy {0}', [i.name]),
        bottom: BigButton(
          key: const Key('buyNow'),
          label: t('Buy {0} For {1}', [_count, pointsWord(total)]),
          job: short > 0 ? null : Canopy.save,
          onTap: _busy || short > 0 ? null : _buy,
        ),
        children: [
          Row(
            children: [
              ItemArt(i, tight ? 60 : 84),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const PointMark(size: 10),
                        const SizedBox(width: 7),
                        Expanded(child: Text(t('{0} points each', [pointsWord(price)]), style: strongWords(17))),
                      ],
                    ),
                    const SizedBox(height: 3),
                    Text(t('You have {0} points', [pointsWord(s.points)]), style: quietWords(14)),
                  ],
                ),
              ),
            ],
          ),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              _step('fewer', Icons.remove_rounded, t('Fewer'), -1),
              Column(
                children: [
                  Text('$_count', key: const Key('buyCount'), style: strongWords(26)),
                  Text(t('1 to {0}', [buyMost]), style: quietWords()),
                ],
              ),
              _step('more', Icons.add_rounded, t('More'), 1),
            ],
          ),
          if (short > 0)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
              decoration: BoxDecoration(
                color: Canopy.warn.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: Canopy.warn),
              ),
              child: Text(
                _count > 1
                    ? t('You need {0} more points for {1}. Chat to earn more, or buy fewer.', [
                        pointsWord(short),
                        _count,
                      ])
                    : t('You need {0} more points. Chat to earn more.', [pointsWord(short)]),
                style: quietWords(14).copyWith(color: Canopy.warn),
              ),
            )
          else
            Text(
              t('Total {0} points. {1} left after.', [pointsWord(total), pointsWord(s.points - total)]),
              textAlign: TextAlign.center,
              style: quietWords(14),
            ),
        ],
      );
    },
  );
}

Future<void> showHeal(BuildContext context, Viewer v, {VoidCallback? onShop}) =>
    showKitSheet<void>(context, (context) => HealSheet(viewer: v, onShop: onShop));

class HealSheet extends StatefulWidget {
  const HealSheet({super.key, required this.viewer, this.onShop});
  final Viewer viewer;

  /// To the shop, when they carry nothing that helps.
  final VoidCallback? onShop;

  @override
  State<HealSheet> createState() => _HealSheetState();
}

class _HealSheetState extends State<HealSheet> with UsesItems {
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.viewer,
    builder: (context, _) => Healing(
      viewer: widget.viewer,
      builder: (context, p) {
        final s = widget.viewer.state!;
        final mine = [
          for (final i in critterGuide.items)
            if (!i.basket && s.have(i) > 0) i,
        ];
        return KitSheet(
          title: t('Heal {0}', [critterGuide.critter(p.num)?.name ?? '']),
          closeLabel: t('Done'),
          bottom: mine.any(p.helps) || widget.onShop == null || !p.hurt && !p.tired && p.effect.isEmpty
              ? null
              : BigButton(
                  key: const Key('healShop'),
                  label: t('Get Items In The Shop'),
                  onTap: () {
                    Navigator.pop(context);
                    widget.onShop!();
                  },
                ),
          children: [
            HealthRow(p),
            Text(
              p.hurt || p.effect.isNotEmpty || p.tired
                  ? '${healWords(p, effect: false)} ${t('An item is faster.')}'.trim()
                  : healWords(p),
              style: quietWords(14),
            ),
            if (p.effect.isNotEmpty) Text(effectLine(p), style: quietWords(14).copyWith(color: Canopy.warn)),
            if (mine.isNotEmpty)
              ListCard(
                children: [
                  for (final i in mine)
                    _Owned(
                      i,
                      s.have(i),
                      words: true,
                      onUse: !busy && s.live && p.helps(i) ? () => use(widget.viewer, i) : null,
                    ),
                ],
              )
            else
              Text(t('You carry nothing that heals yet.'), textAlign: TextAlign.center, style: quietWords(14)),
            if (!s.live)
              Text(
                t("{0} isn't live. Items work during the stream.", [widget.viewer.now?.name ?? '']),
                style: quietWords(14).copyWith(color: Canopy.warn),
              ),
          ],
        );
      },
    ),
  );
}

/// The Basket the next throw takes, on On Stream: whatever kinds the streamer has.
class BasketPicks extends StatelessWidget {
  const BasketPicks({super.key, required this.state, required this.picked, required this.onPick, this.tight});
  final ViewerState state;
  final String? picked;
  final ValueChanged<String> onPick;

  /// One low line of chips; null: on small phones.
  final bool? tight;

  @override
  Widget build(BuildContext context) {
    final tight = this.tight ?? small(context), roomy = MediaQuery.sizeOf(context).height >= 1100;
    final all = critterGuide.items.where((i) => i.basket);
    // what they can throw first: more kinds than fit slide, and theirs could be the last
    final kinds = [...all.where((i) => state.have(i) > 0), ...all.where((i) => state.have(i) == 0)];
    Widget chip(Item i) {
      final n = state.have(i), on = i.id == picked;
      return Semantics(
        button: true,
        selected: on,
        label: '${i.name}, $n',
        excludeSemantics: true,
        child: Material(
          color: on ? Canopy.selectSoft : Canopy.card,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: on ? Canopy.basket.fill : Canopy.buttonEdge, width: on ? 2.5 : 1),
          ),
          child: InkWell(
            key: Key('basket-${i.id}'),
            borderRadius: BorderRadius.circular(12),
            onTap: n > 0 ? () => onPick(i.id) : null,
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: 6, vertical: tight ? 4 : 7),
              child: tight
                  ? Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        ItemArt(i, 28, faded: n == 0),
                        const SizedBox(width: 6),
                        Text('× $n', style: strongWords(14).copyWith(color: n == 0 ? Canopy.muted : null)),
                      ],
                    )
                  : Column(
                      children: [
                        ItemArt(i, roomy ? 58 : 40, faded: n == 0),
                        const SizedBox(height: 2),
                        Text(i.name, textAlign: TextAlign.center, style: quietWords(13)),
                        Text('× $n', style: strongWords(14).copyWith(color: n == 0 ? Canopy.muted : null)),
                      ],
                    ),
            ),
          ),
        ),
      );
    }

    return LayoutBuilder(
      builder: (context, box) {
        // three fill the row; more kinds than fit slide
        final wide = (box.maxWidth - 20) / 3;
        Widget line(Iterable<Item> some) => IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (n, i) in some.indexed) ...[if (n > 0) const SizedBox(width: 10), Expanded(child: chip(i))],
            ],
          ),
        );
        return kinds.length <= 3
            ? line(kinds)
            : roomy
            ? Column(
                children: [
                  for (var n = 0; n < kinds.length; n += 3) ...[
                    if (n > 0) const SizedBox(height: 10),
                    line(kinds.skip(n).take(3)),
                  ],
                ],
              )
            : SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final (n, i) in kinds.indexed) ...[
                      if (n > 0) const SizedBox(width: 10),
                      ConstrainedBox(
                        constraints: BoxConstraints(minWidth: wide * 0.92),
                        child: chip(i),
                      ),
                    ],
                  ],
                ),
              );
      },
    );
  }
}
