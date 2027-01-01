// Effects on the live screen (user 2026-12-29, layout "looks good" on Petal's boards phone-07/v3/live-effects/): a
// violet Effects button, and a panel with Face, Voice and Sounds. Upright it is a sheet over the buttons, sideways
// a panel beside the picture; the picture shrinks whole so the face is never covered (the stream never changes).

import 'dart:async';
import 'dart:math' show max, min;

import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../ui/raised.dart';
import '../ui/theme.dart';
import 'fun.dart';

/// The Effects button's violet (Petal: #b99cf5 to #8b62e6, edge #6a45bf): the menus' colour, as it opens one.
const effectsJob = Canopy.basket;

/// A neutral ring round what's picked (never green: green is Go).
Color get _pickRing => Canopy.dark ? const Color(0xFFE3EBE6) : const Color(0xFF36443D);

class EffectsPanel extends StatefulWidget {
  const EffectsPanel({
    super.key,
    required this.fun,
    required this.camera,
    required this.sideways,
    required this.onClose,
  });
  final GoFun fun;

  /// Camera (or Both): Face shows. A shared screen has no face to put a filter on.
  final bool camera;
  final bool sideways;
  final VoidCallback onClose;

  @override
  State<EffectsPanel> createState() => _EffectsPanelState();
}

class _EffectsPanelState extends State<EffectsPanel> {
  GoFun get fun => widget.fun;
  Timer? _tick;

  List<String> get _tabs => [
    if (widget.camera && (fun.can['face'] ?? false)) 'face',
    if (fun.can['voice'] ?? false) 'voice',
    if (fun.can['sounds'] ?? false) 'sounds',
  ];

  @override
  void initState() {
    super.initState();
    fun.addListener(_changed);
    // the playing pads' progress bars move while something plays
    _tick = Timer.periodic(const Duration(milliseconds: 100), (_) {
      if (fun.playing.isNotEmpty && mounted) setState(() {});
    });
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    fun.removeListener(_changed);
    _tick?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tabs = _tabs;
    final tab = tabs.contains(fun.tab) ? fun.tab : (tabs.isEmpty ? '' : tabs.first);
    return Material(
      key: const Key('effectsPanel'),
      color: Canopy.panel,
      borderRadius: widget.sideways
          ? const BorderRadius.horizontal(left: Radius.circular(18))
          : const BorderRadius.vertical(top: Radius.circular(18)),
      child: SafeArea(
        top: widget.sideways,
        left: false,
        child: Padding(
          padding: EdgeInsets.fromLTRB(12, widget.sideways ? 10 : 6, 12, 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (!widget.sideways)
                // swipe down closes it
                GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onVerticalDragEnd: (d) {
                    if ((d.primaryVelocity ?? 0) > 150) widget.onClose();
                  },
                  child: Center(
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 8),
                      width: 36,
                      height: 4,
                      decoration: BoxDecoration(color: Canopy.muted, borderRadius: BorderRadius.circular(2)),
                    ),
                  ),
                ),
              Row(
                children: [
                  Expanded(child: _tabBar(tabs, tab)),
                  const SizedBox(width: 8),
                  _close(),
                ],
              ),
              const SizedBox(height: 10),
              Expanded(
                child: switch (tab) {
                  'face' => _face(),
                  'voice' => _voices(),
                  'sounds' => _sounds(),
                  _ => const SizedBox.shrink(),
                },
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _tabBar(List<String> tabs, String tab) {
    String name(String t0) => switch (t0) {
      'face' => t('Face'),
      'voice' => t('Voice'),
      _ => t('Sounds'),
    };
    return Container(
      height: 40,
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Canopy.field,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.fieldEdge),
      ),
      child: Row(
        children: [
          for (final t0 in tabs)
            Expanded(
              child: GestureDetector(
                key: Key('effectsTab-$t0'),
                behavior: HitTestBehavior.opaque,
                onTap: () {
                  Buzz.selectionClick();
                  setState(() => fun.tab = t0);
                },
                child: AnimatedContainer(
                  duration: const Duration(milliseconds: 150),
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: t0 == tab ? (Canopy.dark ? Canopy.pearl : const Color(0xFF36443D)) : Colors.transparent,
                    borderRadius: BorderRadius.circular(9),
                  ),
                  // the name changes colour with the pill, so the two never disagree part way through the slide
                  child: AnimatedDefaultTextStyle(
                    duration: const Duration(milliseconds: 150),
                    style: DefaultTextStyle.of(context).style.merge(
                      TextStyle(
                        color: t0 == tab ? (Canopy.dark ? Canopy.pearlText : const Color(0xFFFFFFFB)) : Canopy.bright,
                        fontWeight: FontWeight.w800,
                        fontSize: 14.5,
                      ),
                    ),
                    child: FittedBox(fit: BoxFit.scaleDown, child: Text(name(t0), maxLines: 1)),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _close() => Semantics(
    button: true,
    label: t('Close'),
    child: GestureDetector(
      key: const Key('effectsClose'),
      onTap: widget.onClose,
      child: Container(
        width: 40,
        height: 40,
        decoration: RaisedLook(Canopy.plain, radius: 12),
        child: Icon(Icons.close_rounded, size: 20, color: Canopy.plain.ink),
      ),
    ),
  );

  /// A filter or a touch-up is on and the phone doesn't see a face (yet).
  bool get _looking => (fun.face != null || fun.smooth > 0 || fun.brighten > 0) && fun.faceSeen != true;

  static const _nameStyle = TextStyle(fontWeight: FontWeight.w800, fontSize: 12, height: 1.2);

  /// Tiles as many to a row as fit at phone size ([cols] on a phone), and sized so the list always ends part way
  /// down a tile's picture, never through a name (Petal): what's below is plainly more to slide to. A row keeps room
  /// for a second name line only when one of its names needs it, so the gap from name to next tile is the same
  /// everywhere (Petal).
  /// [square]: the pictures stay square (the Face tab's: a critter's ears are the point, Petal), more columns when
  /// the room is short rather than wide, low pictures.
  Widget _grid(int cols, List<_Item> items, {double ratio = 0.86, double least = 0, bool square = false}) =>
      LayoutBuilder(
        builder: (context, box) {
          const gap = 8.0;
          const most = 84.0; // a tile's widest (tablets get more columns, not bigger tiles)
          var n = box.maxWidth > cols * (most + gap) ? ((box.maxWidth + gap) / (most + gap)).floor() : cols;
          // a narrow panel (568 sideways) gets fewer columns, never tiles too thin for a word
          while (n > 2 && (box.maxWidth - gap * (n - 1)) / n < 68) {
            n--;
          }
          if (!square) return _gridOf(context, box, n, items, ratio, least, false);
          // square: of the column counts with room for a word, the one with the biggest square pictures
          var best = n;
          var side = _gridPicture(context, box, n, items, ratio, least);
          for (var k = n + 1; (box.maxWidth - gap * (k - 1)) / k >= 68; k++) {
            final p = _gridPicture(context, box, k, items, ratio, least);
            if (p > side + 0.5) {
              side = p;
              best = k;
            }
          }
          return _gridOf(context, box, best, items, ratio, least, true);
        },
      );

  double _gridPicture(BuildContext context, BoxConstraints box, int n, List<_Item> items, double ratio, double least) {
    final w = (box.maxWidth - 8.0 * (n - 1)) / n;
    return min(_gridLayout(context, box, n, items, ratio, least).pic, w);
  }

  Widget _gridOf(
    BuildContext context,
    BoxConstraints box,
    int n,
    List<_Item> items,
    double ratio,
    double least,
    bool square,
  ) {
    const gap = 8.0, under = 3.0;
    final w = (box.maxWidth - gap * (n - 1)) / n;
    final g = _gridLayout(context, box, n, items, ratio, least);
    final rows = g.rows, names = g.names;
    final pic = square ? min(g.pic, w) : g.pic;
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (var r = 0; r < rows.length; r++) ...[
            if (r > 0) const SizedBox(height: gap),
            Row(
              children: [
                for (var i = 0; i < rows[r].length; i++) ...[
                  if (i > 0) const SizedBox(width: gap),
                  SizedBox(
                    width: w,
                    height: pic + under + names[r],
                    child: _tile(rows[r][i], names[r], picture: square && pic < w - 0.5 ? pic : null),
                  ),
                ],
              ],
            ),
          ],
        ],
      ),
    );
  }

  ({List<List<_Item>> rows, List<double> names, double pic}) _gridLayout(
    BuildContext context,
    BoxConstraints box,
    int n,
    List<_Item> items,
    double ratio,
    double least,
  ) {
    {
      const gap = 8.0;
      const one = 16.0, two = 31.0, under = 3.0; // name heights, and the space between picture and name
      final w = (box.maxWidth - gap * (n - 1)) / n;
      final scaler = MediaQuery.textScalerOf(context);
      final dir = Directionality.of(context);
      // measured in the font the name is drawn in
      final base = DefaultTextStyle.of(context).style.merge(_nameStyle);
      bool twoLines(String label) {
        final tp = TextPainter(
          text: TextSpan(text: label, style: base),
          maxLines: 2,
          textDirection: dir,
          textScaler: scaler,
        )..layout(maxWidth: w);
        final lines = tp.computeLineMetrics().length;
        tp.dispose();
        return lines > 1;
      }

      final rows = <List<_Item>>[for (var i = 0; i < items.length; i += n) items.sublist(i, min(i + n, items.length))];
      final names = [for (final r in rows) r.any((it) => twoLines(it.label)) ? two : one];
      final leastPic = max(least - under - two, 20.0);
      var pic = max(w / ratio - under - two, leastPic);
      double tall(int k) {
        var sum = 0.0;
        for (var i = 0; i < k; i++) {
          sum += pic + under + names[i] + gap;
        }
        return sum - gap;
      }

      if (tall(rows.length) > box.maxHeight) {
        // more than fits: whole rows, then about a third of the next row's picture showing; of the row counts that
        // do that, the one that changes the pictures least
        var best = pic;
        var change = double.infinity;
        for (var k = 1; k < rows.length; k++) {
          var fixed = 0.0;
          for (var i = 0; i < k; i++) {
            fixed += under + names[i] + gap;
          }
          final fitted = (box.maxHeight - fixed) / (k + 0.33);
          if (fitted < leastPic) continue;
          if ((fitted - pic).abs() < change) {
            change = (fitted - pic).abs();
            best = fitted;
          }
        }
        pic = best;
      }
      return (rows: rows, names: names, pic: pic);
    }
  }

  /// [picture]: the picture's side when the tile is wider than its picture (a short panel's small pictures keep
  /// room for whole words under them).
  Widget _tile(_Item it, double nameHeight, {double? picture}) {
    final _Item(:key, :label, :art, :picked, :onTap, :progress) = it;
    return Semantics(
      button: true,
      selected: picked,
      label: label,
      child: GestureDetector(
        key: key,
        behavior: HitTestBehavior.opaque,
        onTap: () {
          Buzz.lightImpact();
          onTap();
        },
        child: Column(
          children: [
            Expanded(
              child: _sized(
                picture,
                Container(
                  decoration: BoxDecoration(
                    color: Canopy.card,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: picked ? _pickRing : Canopy.edge, width: picked ? 2.5 : 1),
                  ),
                  child: Stack(
                    children: [
                      Positioned.fill(
                        child: Padding(
                          padding: EdgeInsets.only(bottom: progress >= 0 ? 6 : 0),
                          child: Center(child: art),
                        ),
                      ),
                      if (progress >= 0)
                        Positioned(
                          left: 10,
                          right: 10,
                          bottom: 3,
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(2),
                            child: LinearProgressIndicator(
                              value: progress.clamp(0.0, 1.0),
                              minHeight: 3,
                              color: _pickRing,
                              backgroundColor: Canopy.edge,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(height: 3),
            // two lines at the normal small size for long names (es, fr), never shrunk to fit (Petal)
            SizedBox(
              height: nameHeight,
              child: Text(
                label,
                maxLines: 2,
                textAlign: TextAlign.center,
                overflow: TextOverflow.ellipsis,
                style: _nameStyle.copyWith(color: Canopy.bright),
              ),
            ),
          ],
        ),
      ),
    );
  }

  static Widget _sized(double? side, Widget child) => side == null
      ? child
      : Center(
          child: SizedBox(width: side, height: side, child: child),
        );

  Widget _icon(IconData i, Color c) => LayoutBuilder(
    builder: (context, box) {
      // simple line art (user 12-29): an outline icon in the panel's ink, no coloured tile
      final s = (box.biggest.shortestSide * 0.5).clamp(24.0, 34.0);
      return Icon(i, size: s, color: Canopy.bright);
    },
  );

  // Face -----------------------------------------------------------------------------------------------------------

  /// Petal's board (approved 12-29): Off, then the filters, upright in one row that slides sideways (the next tile
  /// always peeking), sideways four to a row that slides down; the Smooth Skin and Brighten sliders stay put under
  /// them and go with any filter. Each tile is the PC's Preview person wearing it.
  Widget _face() {
    final small = MediaQuery.sizeOf(context).width < 360;
    final items = [
      _Item(
        key: const Key('face-off'),
        label: t('Off'),
        art: Icon(Icons.block_rounded, size: 28, color: Canopy.muted),
        picked: fun.faceId == null,
        onTap: () => fun.setFace(null),
      ),
      for (final f in fun.faces)
        _Item(
          key: Key('face-${f.id}'),
          label: t(f.name),
          art: ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: Image.asset(f.tile, fit: BoxFit.cover, width: double.infinity, height: double.infinity),
          ),
          picked: fun.faceId == f.id,
          onTap: () => fun.setFace(f.id),
        ),
    ];
    Widget tiles;
    if (widget.sideways) {
      tiles = _grid(4, items, ratio: 0.8, least: 54 + 3 + 31, square: true); // never under 54 px pictures (Petal)
    } else {
      final most = small ? 62.0 : 74.0;
      const one = 16.0, two = 31.0;
      final base = DefaultTextStyle.of(context).style.merge(_nameStyle);
      final scaler = MediaQuery.textScalerOf(context);
      final dir = Directionality.of(context);
      final twoLines = items.any((it) {
        final tp = TextPainter(
          text: TextSpan(text: it.label, style: base),
          maxLines: 2,
          textDirection: dir,
          textScaler: scaler,
        )..layout(maxWidth: most);
        final n = tp.computeLineMetrics().length;
        tp.dispose();
        return n > 1;
      });
      final name = twoLines ? two : one;
      // a short panel (a small phone, a flip half open) gets smaller tiles, never a clipped slider
      tiles = LayoutBuilder(
        builder: (context, box) {
          // an open fold or a tablet with room for two rows: the tiles wrap (Petal)
          if ((box.maxWidth >= 560 || MediaQuery.sizeOf(context).shortestSide >= 600) &&
              box.maxHeight >= 2 * (52 + 3 + two) + 8) {
            return _grid(5, items, ratio: most / (most + 3 + two), least: 52 + 3 + two, square: true);
          }
          // never under 54 px: smaller, the critters can't be told apart (Petal); the panel makes the room
          final w = (box.maxHeight - 3 - name).clamp(54.0, most);
          final across = max(w, most); // names keep the width they were measured at: never broken inside a word (Petal)
          // the row runs to the panel's edge and fades there, so a cut tile reads as more to slide to (Petal)
          const edge = 12.0, fade = 24.0;
          return SizedBox(
            height: w + 3 + name,
            child: OverflowBox(
              alignment: AlignmentDirectional.centerStart,
              maxWidth: box.maxWidth + edge,
              minWidth: box.maxWidth + edge,
              child: ShaderMask(
                shaderCallback: (r) => LinearGradient(
                  colors: const [Colors.white, Colors.white, Colors.transparent],
                  stops: [0, 1 - fade / r.width, 1],
                ).createShader(r),
                blendMode: BlendMode.dstIn,
                child: ListView.separated(
                  key: const Key('faceRow'),
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsetsDirectional.only(end: edge + fade),
                  itemCount: items.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 8),
                  itemBuilder: (_, i) => SizedBox(
                    width: across,
                    child: _tile(items[i], name, picture: across > w ? w : null),
                  ),
                ),
              ),
            ),
          );
        },
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // upright the sliders sit right under the row; sideways the tiles take the room above them
        if (widget.sideways) Expanded(child: tiles) else Flexible(child: tiles),
        // its room is always kept, so nothing jumps when the face comes and goes
        SizedBox(
          height: 24,
          child: Center(
            child: Text(
              _looking ? t('Looking for your face…') : '',
              key: const Key('faceLooking'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 12.5),
            ),
          ),
        ),
        _slider('faceSmooth', t('Smooth Skin'), fun.smooth, (v, done) => fun.setBeauty(smooth: v, done: done)),
        _slider('faceBrighten', t('Brighten'), fun.brighten, (v, done) => fun.setBeauty(brighten: v, done: done)),
      ],
    );
  }

  Widget _slider(String key, String label, double value, void Function(double, bool) set) => SizedBox(
    height: 40,
    child: Row(
      children: [
        SizedBox(
          width: 104,
          child: Text(
            label,
            maxLines: 2,
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 13.5),
          ),
        ),
        Expanded(
          child: Slider(
            key: Key(key),
            value: value,
            onChanged: (v) => set(v, false),
            onChangeEnd: (v) => set(v, true),
            activeColor: _pickRing,
            inactiveColor: Canopy.edge,
            thumbColor: Canopy.pearl,
          ),
        ),
        SizedBox(
          width: 40,
          child: Text(
            '${(value * 100).round()}%',
            textAlign: TextAlign.end,
            style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 13),
          ),
        ),
      ],
    ),
  );

  // Voice ----------------------------------------------------------------------------------------------------------

  Widget _voices() {
    final cols = widget.sideways || MediaQuery.sizeOf(context).width < 360 ? 4 : 5;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: _grid(cols, least: 40 + 34, [
            _Item(
              key: const Key('voice-off'),
              label: t('Off'),
              art: Icon(Icons.block_rounded, size: 28, color: Canopy.muted),
              picked: fun.voiceId == null,
              onTap: () => fun.setVoice(null),
            ),
            for (final v in fun.voices)
              _Item(
                key: Key('voice-${v.id}'),
                label: t(v.name),
                art: _icon(voiceIcon(v), voiceColor(v)),
                picked: fun.voiceId == v.id,
                onTap: () => fun.setVoice(v.id),
              ),
          ]),
        ),
        const SizedBox(height: 8),
        Text(
          t('Viewers hear this voice. You hear your own.'),
          textAlign: TextAlign.center,
          maxLines: 2,
          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 12.5),
        ),
      ],
    );
  }

  // Sounds ---------------------------------------------------------------------------------------------------------

  Widget _sounds() {
    final cols = widget.sideways ? 3 : 4;
    final now = DateTime.now();
    double progress(String id) {
      final l = fun.lengths[id];
      if (l == null || l.$2 <= 0) return 0;
      return now.difference(l.$1).inMilliseconds / l.$2;
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Expanded(
          child: _grid(cols, ratio: 0.95, least: 36 + 34, [
            for (final s in fun.sounds)
              _Item(
                key: Key('sound-${s.id}'),
                label: t(s.name),
                art: _icon(soundIcon(s), moodColor(s.mood)),
                picked: fun.playing.contains(s.id),
                progress: fun.playing.contains(s.id) ? progress(s.id) : -1,
                onTap: () => fun.playing.contains(s.id) ? fun.stop(s.id) : fun.play(s),
              ),
          ]),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Icon(Icons.volume_up_rounded, size: 20, color: Canopy.bright),
            Expanded(
              child: Slider(
                key: const Key('soundLevel'),
                value: fun.volume,
                onChanged: (v) => setState(() => fun.volume = v),
                activeColor: _pickRing,
                inactiveColor: Canopy.edge,
                thumbColor: Canopy.pearl,
              ),
            ),
            _stopAll(),
          ],
        ),
      ],
    );
  }

  Widget _stopAll() {
    final any = fun.playing.isNotEmpty;
    final job = any ? Canopy.remove : Canopy.plain;
    return Semantics(
      button: true,
      enabled: any,
      label: t('Stop All'),
      child: GestureDetector(
        key: const Key('soundStopAll'),
        onTap: any
            ? () {
                Buzz.mediumImpact();
                fun.stop();
              }
            : null,
        child: Container(
          height: 40,
          padding: const EdgeInsets.symmetric(horizontal: 14),
          decoration: RaisedLook(job, radius: 12),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.stop_rounded, size: 18, color: any ? Colors.white : Canopy.muted),
              const SizedBox(width: 4),
              Text(
                t('Stop All'),
                style: TextStyle(color: any ? Colors.white : Canopy.muted, fontWeight: FontWeight.w800, fontSize: 14),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The Effects button (violet, sparkle): a white dot on it while anything is on.
class EffectsButton extends StatelessWidget {
  const EffectsButton({super.key, required this.on, required this.onTap, this.small = false, this.gap});
  final bool on, small;
  final double? gap;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final size = small ? 40.0 : 52.0;
    return Padding(
      // the same gap as the live buttons under it (Petal)
      padding: EdgeInsets.only(bottom: gap ?? (small ? 6 : 0)),
      child: Semantics(
        button: true,
        label: t('Effects'),
        child: GestureDetector(
          key: const Key('liveEffects'),
          behavior: HitTestBehavior.opaque,
          onTap: () {
            Buzz.lightImpact();
            onTap();
          },
          child: SizedBox(
            width: small ? size : 76,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Container(
                      width: size,
                      height: size,
                      decoration: const RaisedLook(effectsJob),
                      child: Icon(Icons.auto_awesome_rounded, size: size * 0.5, color: Colors.white),
                    ),
                    if (on)
                      Positioned(
                        right: 0,
                        top: 0,
                        child: Container(
                          key: const Key('effectsOnDot'),
                          width: 11,
                          height: 11,
                          decoration: BoxDecoration(
                            color: Colors.white,
                            shape: BoxShape.circle,
                            border: Border.all(color: effectsJob.edge, width: 2),
                          ),
                        ),
                      ),
                  ],
                ),
                if (!small) ...[
                  const SizedBox(height: 5),
                  Text(
                    t('Effects'),
                    maxLines: 1,
                    softWrap: false,
                    overflow: TextOverflow.visible,
                    style: const TextStyle(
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

// Pictures for voices and sounds (plain icons on a raised tile in a colour of their group) ------------------------

const _voiceIcons = <String, IconData>{
  'deep': Icons.arrow_downward_outlined,
  'high': Icons.arrow_upward_outlined,
  'kid': Icons.child_care_outlined,
  'giant': Icons.hiking_outlined,
  'tiny': Icons.bug_report_outlined,
  'female': Icons.face_3_outlined,
  'male': Icons.face_6_outlined,
  'sleepy_sloth': Icons.bedtime_outlined,
  'squirrel_rush': Icons.electric_bolt_outlined,
  'wise_owl': Icons.visibility_outlined,
  'frog_croak': Icons.water_drop_outlined,
  'busy_bee': Icons.hive_outlined,
  'bear_rumble': Icons.forest_outlined,
  'mouse_squeak': Icons.cruelty_free_outlined,
  'raccoon_rascal': Icons.masks_outlined,
  'parrot': Icons.flutter_dash_outlined,
  'pixie': Icons.auto_awesome_outlined,
  'dragon': Icons.local_fire_department_outlined,
  'troll': Icons.hardware_outlined,
  'wizard': Icons.auto_fix_high_outlined,
  'mermaid': Icons.tsunami_outlined,
  'forest_spirit': Icons.park_outlined,
  'demon': Icons.mood_bad_outlined,
  'zombie': Icons.back_hand_outlined,
  'haunted_doll': Icons.toys_outlined,
  'witch': Icons.science_outlined,
  'possessed': Icons.blur_on_outlined,
  'banshee': Icons.air_outlined,
  'shadow_monster': Icons.dark_mode_outlined,
  'cursed_radio': Icons.podcasts_outlined,
  'nightmare': Icons.nights_stay_outlined,
  'retro_robot': Icons.smart_toy_outlined,
  'alien': Icons.rocket_launch_outlined,
  'space_helmet': Icons.public_outlined,
  'hologram': Icons.blur_circular_outlined,
  'intergalactic': Icons.travel_explore_outlined,
  'radio': Icons.radio_outlined,
  'old_phone': Icons.phone_in_talk_outlined,
  'walkie_talkie': Icons.settings_input_antenna_outlined,
  'megaphone': Icons.campaign_outlined,
  'cave': Icons.landscape_outlined,
  'cathedral': Icons.church_outlined,
  'in_a_jar': Icons.local_drink_outlined,
  'underwater': Icons.scuba_diving_outlined,
  'old_record': Icons.album_outlined,
  'arcade': Icons.sports_esports_outlined,
  'stadium': Icons.stadium_outlined,
  'helium': Icons.celebration_outlined,
  'slow_mo': Icons.slow_motion_video_outlined,
  'wobbly': Icons.waves_outlined,
  'choir': Icons.groups_outlined,
  'echo_echo': Icons.graphic_eq_outlined,
  'holiday_elf': Icons.redeem_outlined,
  'snowman': Icons.ac_unit_outlined,
  'jack_o_lantern': Icons.light_mode_outlined,
  'vampire': Icons.nightlife_outlined,
  'werewolf': Icons.pets_outlined,
  'skeleton': Icons.accessibility_new_outlined,
  'movie_trailer': Icons.movie_outlined,
  'superhero': Icons.shield_outlined,
  'villain': Icons.sentiment_very_dissatisfied_outlined,
  'knight': Icons.security_outlined,
};

IconData voiceIcon(FunVoice v) => _voiceIcons[v.id] ?? Icons.record_voice_over_outlined;

/// The PC's voice colours (core/voices.py), as tile colours.
Color voiceColor(FunVoice v) => switch (v.group) {
  'Basics' => const Color(0xFF3F7FD9),
  'Critters' => const Color(0xFF2FAE6B),
  'Fantasy' => const Color(0xFFA27FF0),
  'Scary' => const Color(0xFFC2369B),
  'Sci-Fi' => const Color(0xFF2AA596),
  'Places' => const Color(0xFFD99A1E),
  'Silly' => const Color(0xFFE8702E),
  'Seasonal' => const Color(0xFFD6424A),
  _ => const Color(0xFF5560E8),
};

const _soundIcons = <String, IconData>{
  'air-horn': Icons.campaign_outlined,
  'sad-trombone': Icons.music_note_outlined,
  'ba-dum-tss': Icons.album_outlined,
  'boing': Icons.sentiment_very_satisfied_outlined,
  'slide-whistle': Icons.trending_up_outlined,
  'crickets': Icons.pest_control_outlined,
  'bass-boom': Icons.speaker_outlined,
  'pipe-clang': Icons.build_outlined,
  'drumroll-ta-da': Icons.celebration_outlined,
  'sparkle': Icons.auto_awesome_outlined,
  'critter-squeak': Icons.pets_outlined,
  'sloth-yawn': Icons.bedtime_outlined,
  'leaf-rustle': Icons.eco_outlined,
  'acorn-bonk': Icons.sports_mma_outlined,
  'jump-scare': Icons.warning_amber_outlined,
  'scream': Icons.record_voice_over_outlined,
  'monster-roar': Icons.whatshot_outlined,
  'whisper': Icons.hearing_outlined,
  'ghost-wail': Icons.nights_stay_outlined,
  'creaky-door': Icons.door_front_door_outlined,
  'thunder': Icons.thunderstorm_outlined,
  'heartbeat': Icons.monitor_heart_outlined,
  'knock-left': Icons.west_outlined,
  'knock-right': Icons.east_outlined,
  'knock-around': Icons.threesixty_outlined,
  'footsteps': Icons.directions_walk_outlined,
  'fly-buzz': Icons.bug_report_outlined,
};

IconData soundIcon(FunSound s) => _soundIcons[s.id] ?? Icons.music_note_outlined;

Color moodColor(String mood) => switch (mood) {
  'Funny' => const Color(0xFFE8702E),
  'Hype' => const Color(0xFFD6424A),
  'Magic' => const Color(0xFF3F7FD9),
  'Cute' => const Color(0xFF2FAE6B),
  'Chill' => const Color(0xFF2AA596),
  'Scary' => const Color(0xFF8A55D6),
  _ => const Color(0xFF5560E8),
};

/// One tile of a grid: its name decides how tall its row's names are.
class _Item {
  const _Item({
    required this.key,
    required this.label,
    required this.art,
    required this.picked,
    required this.onTap,
    this.progress = -1,
  });
  final Key key;
  final String label;
  final Widget art;
  final bool picked;
  final VoidCallback onTap;
  final double progress;
}
