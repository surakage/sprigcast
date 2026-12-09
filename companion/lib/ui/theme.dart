// Night Canopy, the SprigCast look (same colours as src/sprigcast/app/theme.py): deep greens, one green accent for
// actions, grey for picks, and pink only for Live and Recording.
import 'dart:math';

import 'package:material_ui/material_ui.dart';

/// One of the main app's two looks: Night Canopy (Dark) or its Light twin, Morning Canopy. Values come from
/// theme.palette("slothbloom") and theme.palette("morning") in src/sprigcast/app/theme.py.
class CanopyColors {
  const CanopyColors({
    required this.dark,
    required this.bg,
    required this.chrome,
    required this.panel,
    required this.card,
    required this.section,
    required this.sectionEdge,
    required this.edge,
    required this.text,
    required this.bright,
    required this.muted,
    required this.accent,
    required this.accentText,
    required this.selectSoft,
    required this.pick,
    required this.pickEdge,
    required this.button,
    required this.buttonEdge,
    required this.warn,
    required this.bad,
  });
  final bool dark;
  final Color bg, chrome, panel, card, section, sectionEdge, edge, text, bright, muted, accent, accentText;
  final Color selectSoft, pick, pickEdge, button, buttonEdge, warn, bad;
}

const nightCanopy = CanopyColors(
  dark: true,
  bg: Color(0xFF0A0E0C),
  chrome: Color(0xFF0B0F0D),
  panel: Color(0xFF1A241F),
  card: Color(0xFF1D2722),
  section: Color(0xFF202C26),
  sectionEdge: Color(0xFF465850),
  edge: Color(0xFF2A3630),
  text: Color(0xFFE6EDE8),
  bright: Color(0xFFF2F7F3),
  muted: Color(0xFFA2B0A8),
  accent: Color(0xFF4FD88F),
  accentText: Color(0xFF07130D),
  selectSoft: Color(0xFF3B3B3C),
  pick: Color(0xFF3B3B3B),
  pickEdge: Color(0xFF6C6C6C),
  button: Color(0xFF2E3C35),
  buttonEdge: Color(0xFF566860),
  warn: Color(0xFFE6C55A),
  bad: Color(0xFFF2665E),
);

const morningCanopy = CanopyColors(
  dark: false,
  bg: Color(0xFFD9CBAB),
  chrome: Color(0xFFE3D8C0),
  panel: Color(0xFFEDE6D7),
  card: Color(0xFFF0EBDE),
  section: Color(0xFFF3EFE5),
  sectionEdge: Color(0xFFC9B687),
  edge: Color(0xFFDCD0B2),
  text: Color(0xFF102817),
  bright: Color(0xFF0B210F),
  muted: Color(0xFF38413C),
  accent: Color(0xFF207548),
  accentText: Color(0xFFFFFFFC),
  selectSoft: Color(0xFFD8D6D3),
  pick: Color(0xFFCECCC8),
  pickEdge: Color(0xFF7E7970),
  button: Color(0xFFC0CEC7),
  buttonEdge: Color(0xFF8EA098),
  warn: Color(0xFF7B6419),
  bad: Color(0xFFA21D16),
);

/// The look in use. [use] switches it; the app then rebuilds every screen once.
class Canopy {
  static CanopyColors c = nightCanopy;
  static void use(bool dark) => c = dark ? nightCanopy : morningCanopy;

  static bool get dark => c.dark;
  static Color get bg => c.bg;
  static Color get chrome => c.chrome;
  static Color get panel => c.panel;
  static Color get card => c.card;
  static Color get section => c.section;
  static Color get sectionEdge => c.sectionEdge;
  static Color get edge => c.edge;
  static Color get text => c.text;
  static Color get bright => c.bright;
  static Color get muted => c.muted;
  static Color get accent => c.accent;
  static Color get accentText => c.accentText;
  static Color get selectSoft => c.selectSoft;
  static Color get pick => c.pick;
  static Color get pickEdge => c.pickEdge;
  static Color get button => c.button;
  static Color get buttonEdge => c.buttonEdge;
  static Color get warn => c.warn;
  static Color get bad => c.bad;
  static String get logo => c.dark ? 'assets/brand/logo.png' : 'assets/brand/logo-light.png';

  // The same in both looks: pink for Live and Recording, the off-white pearl buttons, platform colours.
  static const live = Color(0xFFF0477F);
  static const liveEdge = Color(0xFFC2305F);
  static const pearl = Color(0xFFF4F3EE);
  static const pearlText = Color(0xFF26302B);
  static const twitch = Color(0xFF9146FF);
  static const youtube = Color(0xFFFF0033);
  static const kick = Color(0xFF53FC18);

  // One colour per job, from the main app's colour sheet (icon_pack.TILE / theme.HEADER_HUES), the same in both
  // looks, so a streamer knows a button by its colour: Chat = lime, Clip = magenta, Menus = violet.
  static const chat = Color(0xFF8CBF26);
  static const chatEdge = Color(0xFF3D5A08);
  static const chatInk = Color(0xFF16230A);
  static const clip = Color(0xFFC2369B);
  static const clipEdge = Color(0xFF5E0F48);
  static const menu = Color(0xFF8A55D6);

  static ThemeData theme() {
    final base = ThemeData(
      brightness: dark ? Brightness.dark : Brightness.light,
      fontFamily: 'Nunito',
      scaffoldBackgroundColor: bg,
      colorScheme: (dark ? ColorScheme.dark() : ColorScheme.light()).copyWith(
        primary: accent,
        onPrimary: accentText,
        surface: panel,
        onSurface: text,
        error: bad,
      ),
    );
    return base.copyWith(
      textTheme: base.textTheme.apply(bodyColor: text, displayColor: bright, fontFamily: 'Nunito'),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: panel,
        contentTextStyle: TextStyle(color: text),
      ),
      dialogTheme: DialogThemeData(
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
/// Keeps the phone's text size setting, but caps it by screen width so small phones stay tidy:
/// 320 pt (iPhone SE) up to about 1.1x, 375-390 pt up to about 1.3x, the biggest phones up to about 1.45x.
Widget fitTextToScreen(BuildContext context, Widget? child) {
  final media = MediaQuery.of(context);
  final most = (media.size.width / 300).clamp(1.0, 2.0);
  return MediaQuery.withClampedTextScaling(maxScaleFactor: most, child: child ?? const SizedBox.shrink());
}

/// Small phones (iPhone SE size, or bigger text on a mid-size phone): tighter padding and smaller big buttons.
bool snug(BuildContext context) {
  final media = MediaQuery.of(context);
  return media.size.width / media.textScaler.scale(1) < 340;
}

class Section extends StatelessWidget {
  const Section({super.key, required this.title, this.note, required this.child});
  final String title;
  final String? note;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    return Container(
      padding: tight ? EdgeInsets.fromLTRB(12, 10, 12, 12) : EdgeInsets.fromLTRB(14, 12, 14, 14),
      decoration: BoxDecoration(
        color: Canopy.section,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // the title wraps instead of running off the card on small phones or with bigger text
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Text(
                  title,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.bright),
                ),
              ),
              if (note != null) ...[
                SizedBox(width: 8),
                Text(note!, style: TextStyle(fontSize: 13, color: Canopy.muted)),
              ],
            ],
          ),
          SizedBox(height: tight ? 6 : 8),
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
    this.fill,
    this.ink,
    this.edge,
    this.big = false,
  });
  final String label;
  final String? sub;
  final VoidCallback? onTap;
  final Color? fill, ink, edge;
  final bool big;

  @override
  Widget build(BuildContext context) {
    final off = onTap == null;
    final fill = this.fill ?? Canopy.button, ink = this.ink ?? Canopy.bright, edge = this.edge ?? Canopy.buttonEdge;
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
            padding: EdgeInsets.symmetric(vertical: big ? (snug(context) ? 13 : 18) : 11, horizontal: 10),
            // Big buttons keep one line and shrink a little to fit; long names (leaves) wrap up to two lines.
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (big)
                  FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Text(
                      label,
                      maxLines: 1,
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: ink),
                    ),
                  )
                else
                  Text(
                    label,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: ink),
                  ),
                if (sub != null)
                  Text(
                    sub!,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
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
      padding: EdgeInsets.symmetric(horizontal: 11, vertical: 5),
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
          SizedBox(width: 6),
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
        padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        decoration: BoxDecoration(
          color: on ? Canopy.pick : Canopy.button,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
        ),
        child: FittedBox(
          fit: BoxFit.scaleDown,
          child: Text(
            label,
            maxLines: 1,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: on ? Canopy.bright : Canopy.muted),
          ),
        ),
      ),
    );
  }
}

String clock(Duration d) {
  String two(int n) => n.toString().padLeft(2, '0');
  return '${d.inHours}:${two(d.inMinutes % 60)}:${two(d.inSeconds % 60)}';
}

double _contrast(Color a, Color b) {
  final la = a.computeLuminance(), lb = b.computeLuminance();
  return (max(la, lb) + 0.05) / (min(la, lb) + 0.05);
}

/// A chat name's own colour, made readable on [on]: darkened in Light, lightened in Dark, same hue, until it
/// reaches 4.5:1 (the main app does the same for faded text in Light mode).
Color readable(Color color, Color on, {double least = 4.5}) {
  var hsl = HSLColor.fromColor(color);
  final darker = on.computeLuminance() > 0.4;
  for (var i = 0; i < 20 && _contrast(hsl.toColor(), on) < least; i++) {
    hsl = hsl.withLightness((hsl.lightness + (darker ? -0.05 : 0.05)).clamp(0.0, 1.0));
  }
  return hsl.toColor();
}
