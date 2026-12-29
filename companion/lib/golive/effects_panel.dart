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

  static const _nameStyle = TextStyle(fontWeight: FontWeight.w800, fontSize: 12, height: 1.2);

  /// Tiles as many to a row as fit at phone size ([cols] on a phone), and sized so the list always ends part way
  /// down a tile's picture, never through a name (Petal): what's below is plainly more to slide to. A row keeps room
  /// for a second name line only when one of its names needs it, so the gap from name to next tile is the same
  /// everywhere (Petal).
  Widget _grid(int cols, List<_Item> items, {double ratio = 0.86, double least = 0}) => LayoutBuilder(
    builder: (context, box) {
      const gap = 8.0;
      const most = 84.0; // a tile's widest (tablets get more columns, not bigger tiles)
      const one = 16.0, two = 31.0, under = 3.0; // name heights, and the space between picture and name
      var n = box.maxWidth > cols * (most + gap) ? ((box.maxWidth + gap) / (most + gap)).floor() : cols;
      // a narrow panel (568 sideways) gets fewer columns, never tiles too thin for a word
      while (n > 2 && (box.maxWidth - gap * (n - 1)) / n < 68) {
        n--;
      }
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
                    SizedBox(width: w, height: pic + under + names[r], child: _tile(rows[r][i], names[r])),
                  ],
                ],
              ),
            ],
          ],
        ),
      );
    },
  );

  Widget _tile(_Item it, double nameHeight) {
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
              child: Container(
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

  Widget _icon(IconData i, Color c) => LayoutBuilder(
    builder: (context, box) {
      final s = (box.biggest.shortestSide * 0.58).clamp(26.0, 36.0);
      return Container(
        width: s,
        height: s,
        decoration: RaisedLook(Job.of(c), radius: s * 0.3),
        child: Icon(i, size: s * 0.6, color: Colors.white),
      );
    },
  );

  // Voice ----------------------------------------------------------------------------------------------------------

  /// The voice's drawn picture (the PC's Voices art), else a plain icon.
  Widget _voiceArt(FunVoice v) => LayoutBuilder(
    builder: (context, box) {
      final s = (box.biggest.shortestSide * 0.78).clamp(28.0, 60.0);
      return Image.asset(
        'assets/fun/voices/${v.icon}.webp',
        width: s,
        height: s,
        filterQuality: FilterQuality.medium,
        errorBuilder: (_, _, _) => _icon(voiceIcon(v), voiceColor(v)),
      );
    },
  );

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
                art: _voiceArt(v),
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

  /// The sound's drawn picture (tools/sound_icons, the voice art's finish), else a plain icon.
  Widget _soundArt(FunSound s) => LayoutBuilder(
    builder: (context, box) {
      final px = (box.biggest.shortestSide * 0.8).clamp(28.0, 60.0);
      return Image.asset(
        'assets/fun/sound-art/${s.id}.webp',
        width: px,
        height: px,
        filterQuality: FilterQuality.medium,
        errorBuilder: (_, _, _) => _icon(soundIcon(s), moodColor(s.mood)),
      );
    },
  );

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
                art: _soundArt(s),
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
  'deep': Icons.arrow_downward_rounded,
  'high': Icons.arrow_upward_rounded,
  'kid': Icons.child_care_rounded,
  'giant': Icons.landscape_rounded,
  'tiny': Icons.bug_report_rounded,
  'female': Icons.face_3_rounded,
  'male': Icons.face_6_rounded,
  'sleepy_sloth': Icons.bedtime_rounded,
  'squirrel_rush': Icons.bolt_rounded,
  'wise_owl': Icons.visibility_rounded,
  'frog_croak': Icons.water_drop_rounded,
  'busy_bee': Icons.hive_rounded,
  'bear_rumble': Icons.forest_rounded,
  'mouse_squeak': Icons.cruelty_free_rounded,
  'raccoon_rascal': Icons.masks_rounded,
  'parrot': Icons.flutter_dash_rounded,
  'pixie': Icons.auto_awesome_rounded,
  'dragon': Icons.local_fire_department_rounded,
  'troll': Icons.terrain_rounded,
  'wizard': Icons.auto_fix_high_rounded,
  'mermaid': Icons.waves_rounded,
  'forest_spirit': Icons.park_rounded,
  'demon': Icons.whatshot_rounded,
  'zombie': Icons.back_hand_rounded,
  'haunted_doll': Icons.toys_rounded,
  'witch': Icons.science_rounded,
  'possessed': Icons.blur_on_rounded,
  'banshee': Icons.campaign_rounded,
  'shadow_monster': Icons.dark_mode_rounded,
  'cursed_radio': Icons.radio_rounded,
  'nightmare': Icons.nights_stay_rounded,
  'retro_robot': Icons.smart_toy_rounded,
  'alien': Icons.rocket_launch_rounded,
  'space_helmet': Icons.public_rounded,
  'hologram': Icons.blur_circular_rounded,
  'intergalactic': Icons.travel_explore_rounded,
  'radio': Icons.radio_rounded,
  'old_phone': Icons.phone_in_talk_rounded,
  'walkie_talkie': Icons.settings_input_antenna_rounded,
  'megaphone': Icons.campaign_rounded,
  'cave': Icons.landscape_rounded,
  'cathedral': Icons.church_rounded,
  'in_a_jar': Icons.local_drink_rounded,
  'underwater': Icons.scuba_diving_rounded,
  'old_record': Icons.album_rounded,
  'arcade': Icons.sports_esports_rounded,
  'stadium': Icons.stadium_rounded,
  'helium': Icons.celebration_rounded,
  'slow_mo': Icons.slow_motion_video_rounded,
  'wobbly': Icons.waves_rounded,
  'choir': Icons.groups_rounded,
  'echo_echo': Icons.graphic_eq_rounded,
  'holiday_elf': Icons.redeem_rounded,
  'snowman': Icons.ac_unit_rounded,
  'jack_o_lantern': Icons.light_mode_rounded,
  'vampire': Icons.nightlife_rounded,
  'werewolf': Icons.pets_rounded,
  'skeleton': Icons.accessibility_new_rounded,
  'movie_trailer': Icons.movie_rounded,
  'superhero': Icons.shield_rounded,
  'villain': Icons.sentiment_very_dissatisfied_rounded,
  'knight': Icons.security_rounded,
};

IconData voiceIcon(FunVoice v) => _voiceIcons[v.id] ?? Icons.record_voice_over_rounded;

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
  'air-horn': Icons.campaign_rounded,
  'sad-trombone': Icons.music_note_rounded,
  'ba-dum-tss': Icons.album_rounded,
  'boing': Icons.sentiment_very_satisfied_rounded,
  'slide-whistle': Icons.trending_up_rounded,
  'crickets': Icons.pest_control_rounded,
  'bass-boom': Icons.speaker_rounded,
  'pipe-clang': Icons.plumbing_rounded,
  'drumroll-ta-da': Icons.celebration_rounded,
  'sparkle': Icons.auto_awesome_rounded,
  'critter-squeak': Icons.pets_rounded,
  'sloth-yawn': Icons.bedtime_rounded,
  'leaf-rustle': Icons.eco_rounded,
  'acorn-bonk': Icons.sports_mma_rounded,
  'jump-scare': Icons.bolt_rounded,
  'scream': Icons.record_voice_over_rounded,
  'monster-roar': Icons.whatshot_rounded,
  'whisper': Icons.hearing_rounded,
  'ghost-wail': Icons.nights_stay_rounded,
  'creaky-door': Icons.door_front_door_rounded,
  'thunder': Icons.thunderstorm_rounded,
  'heartbeat': Icons.favorite_rounded,
  'knock-left': Icons.west_rounded,
  'knock-right': Icons.east_rounded,
  'knock-around': Icons.threesixty_rounded,
  'footsteps': Icons.directions_walk_rounded,
  'fly-buzz': Icons.bug_report_rounded,
};

IconData soundIcon(FunSound s) => _soundIcons[s.id] ?? Icons.music_note_rounded;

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
