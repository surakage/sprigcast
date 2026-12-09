// Night Canopy, the SprigCast look (same colours as src/sprigcast/app/theme.py): deep greens, one green accent for
// actions, grey for picks, and pink only for Live and Recording.
import 'package:material_ui/material_ui.dart';

class Canopy {
  static const bg = Color(0xFF0A0E0C);
  static const chrome = Color(0xFF0B0F0D);
  static const panel = Color(0xFF1A241F);
  static const card = Color(0xFF1D2722);
  static const section = Color(0xFF202C26);
  static const sectionEdge = Color(0xFF465850);
  static const edge = Color(0xFF2A3630);
  static const text = Color(0xFFE6EDE8);
  static const bright = Color(0xFFF2F7F3);
  static const muted = Color(0xFFA2B0A8);
  static const accent = Color(0xFF4FD88F);
  static const accentText = Color(0xFF07130D);
  static const selectSoft = Color(0xFF214030);
  static const pick = Color(0xFF3B4741);
  static const pickEdge = Color(0xFFC9D3CE);
  static const live = Color(0xFFF0477F);
  static const liveEdge = Color(0xFFC2305F);
  static const button = Color(0xFF2E3C35);
  static const buttonEdge = Color(0xFF566860);
  static const pearl = Color(0xFFE9EEEB);
  static const pearlText = Color(0xFF16201B);
  static const warn = Color(0xFFF2B84B);
  static const bad = Color(0xFFEF5A5A);
  static const twitch = Color(0xFF9146FF);
  static const youtube = Color(0xFFFF0033);
  static const kick = Color(0xFF53FC18);

  static ThemeData theme() {
    final base = ThemeData(
      brightness: Brightness.dark,
      fontFamily: 'Nunito',
      scaffoldBackgroundColor: bg,
      colorScheme: const ColorScheme.dark(
        primary: accent,
        onPrimary: accentText,
        surface: panel,
        onSurface: text,
        error: bad,
      ),
    );
    return base.copyWith(
      textTheme: base.textTheme.apply(bodyColor: text, displayColor: bright, fontFamily: 'Nunito'),
      dialogTheme: const DialogThemeData(
        backgroundColor: panel,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.all(Radius.circular(20)),
          side: BorderSide(color: sectionEdge, width: 1.5),
        ),
      ),
    );
  }

  static Color platform(String platform) => switch (platform) {
    'twitch' => twitch,
    'youtube' => youtube,
    'kick' => kick,
    _ => muted,
  };

  static String platformName(String platform) => switch (platform) {
    'twitch' => 'Twitch',
    'youtube' => 'YouTube',
    'kick' => 'Kick',
    'all' => 'All',
    _ => platform,
  };
}

/// A titled card with a visible edge, like SprigCast's section cards.
class Section extends StatelessWidget {
  const Section({super.key, required this.title, this.note, required this.child});
  final String title;
  final String? note;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
      decoration: BoxDecoration(
        color: Canopy.section,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Text(
                title,
                style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.bright),
              ),
              const Spacer(),
              if (note != null) Text(note!, style: const TextStyle(fontSize: 13, color: Canopy.muted)),
            ],
          ),
          const SizedBox(height: 8),
          child,
        ],
      ),
    );
  }
}

/// A rounded button with a visible edge. [fill] and [ink] colour it by its job.
class CanopyButton extends StatelessWidget {
  const CanopyButton({
    super.key,
    required this.label,
    this.sub,
    required this.onTap,
    this.fill = Canopy.button,
    this.ink = Canopy.bright,
    this.edge = Canopy.buttonEdge,
    this.big = false,
  });
  final String label;
  final String? sub;
  final VoidCallback? onTap;
  final Color fill, ink, edge;
  final bool big;

  @override
  Widget build(BuildContext context) {
    final off = onTap == null;
    return Opacity(
      opacity: off ? 0.55 : 1,
      child: Material(
        color: fill,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: BorderSide(color: edge, width: 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Padding(
            padding: EdgeInsets.symmetric(vertical: big ? 20 : 12, horizontal: 8),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  label,
                  textAlign: TextAlign.center,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: big ? 19 : 15, color: ink),
                ),
                if (sub != null)
                  Text(
                    sub!,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 12, color: ink.withValues(alpha: 0.85)),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The pink LIVE timer pill, or an outlined pink REC pill while only recording.
class OnAirPill extends StatelessWidget {
  const OnAirPill({super.key, required this.label, required this.filled});
  final String label;
  final bool filled;

  @override
  Widget build(BuildContext context) {
    final ink = filled ? Colors.white : Canopy.live;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
      decoration: BoxDecoration(
        color: filled ? Canopy.live : Colors.transparent,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: Canopy.live, width: 1.5),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: ink, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(color: ink, fontWeight: FontWeight.w800, fontSize: 13),
          ),
        ],
      ),
    );
  }
}

/// A pill-shaped pick (grey when picked, never green).
class Chip2 extends StatelessWidget {
  const Chip2({super.key, required this.label, required this.on, required this.onTap});
  final String label;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 6),
        decoration: BoxDecoration(
          color: on ? Canopy.pick : Canopy.button,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
        ),
        child: Text(
          label,
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: on ? Canopy.bright : Canopy.muted),
        ),
      ),
    );
  }
}

String clock(Duration d) {
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.inHours}:${two(d.inMinutes % 60)}:${two(d.inSeconds % 60)}';
}
