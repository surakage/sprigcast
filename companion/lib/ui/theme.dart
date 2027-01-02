// Night Canopy, the SprigCast look (same colours as src/sprigcast/app/theme.py): deep greens, one green accent for
// actions, grey for picks, and pink only for Live and Recording.
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import '../i18n.dart';
import 'raised.dart';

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
    required this.pickText,
    required this.button,
    required this.buttonEdge,
    required this.warn,
    required this.bad,
    required this.band,
    required this.field,
    required this.fieldEdge,
    required this.plain,
  });
  final bool dark;
  final Color bg, chrome, panel, card, section, sectionEdge, edge, text, bright, muted, accent, accentText;
  final Color selectSoft, pick, pickEdge, pickText, button, buttonEdge, warn, bad;

  /// The tinted bar over a group of rows, and the boxes you type in.
  final Color band, field, fieldEdge;

  /// The quiet raised button.
  final Job plain;
}

// Flat panes (user 2026-12-24, Petal phone v3 = the PC's pc-08): bg, chrome, panel and section are one pane colour,
// split by 1 px lines (edge); card and button are the flat raised fill of picks, chips and tiles.
const nightCanopy = CanopyColors(
  dark: true,
  bg: Color(0xFF1A2520),
  chrome: Color(0xFF1A2520),
  panel: Color(0xFF1A2520),
  card: Color(0xFF2A3830),
  section: Color(0xFF1A2520),
  sectionEdge: Color(0xFF55695E),
  edge: Color(0xFF43554B),
  text: Color(0xFFE9F0EB),
  bright: Color(0xFFF4F8F5),
  muted: Color(0xFFB9C5BE), // one step brighter (iPhone check 2026-12-09: notes didn't pop)
  accent: Color(0xFF5FDD97),
  accentText: Color(0xFF07130D),
  selectSoft: Color(0xFF3B3B3C),
  // "Where you are" (picked tab, Both | Horizontal | Vertical, the bloom on air): the main app's silver, dark words.
  pick: Color(0xFFE3EBE6),
  pickEdge: Color(0xFF9AA39E),
  pickText: Color(0xFF14201A),
  button: Color(0xFF2A3830),
  buttonEdge: Color(0xFF55695E),
  warn: Color(0xFFE6C55A),
  bad: Color(0xFFF2665E),
  band: Color(0xFF222F29),
  field: Color(0xFF0B0F0D),
  fieldEdge: Color(0xFF3A4841),
  plain: Job(
    Color(0xFF2A3830),
    Color(0xFFF4F8F5),
    Color(0xFF5C7166),
    top: Color(0xFF34443B),
    low: Color(0xFF27342D),
    light: 0.14,
  ),
);

const morningCanopy = CanopyColors(
  dark: false,
  bg: Color(0xFFF6F2E8),
  chrome: Color(0xFFF6F2E8),
  panel: Color(0xFFF6F2E8),
  card: Color(0xFFE6DCC4),
  section: Color(0xFFF6F2E8),
  sectionEdge: Color(0xFFB3A070),
  edge: Color(0xFFB3A070),
  text: Color(0xFF14251B),
  bright: Color(0xFF0D1A12),
  muted: Color(0xFF38413C),
  accent: Color(0xFF1B7447),
  accentText: Color(0xFFFFFFFC),
  selectSoft: Color(0xFFD8D6D3),
  // Light's "where you are": charcoal with off-white words, like the main app.
  pick: Color(0xFF36443D),
  pickEdge: Color(0xFF26302B),
  pickText: Color(0xFFFFFFFB),
  button: Color(0xFFE6DCC4),
  buttonEdge: Color(0xFFB3A070),
  warn: Color(0xFF705A14),
  bad: Color(0xFFA21D16),
  band: Color(0xFFEBE3D0),
  field: Color(0xFFFBF9F3),
  fieldEdge: Color(0xFFB9A878),
  plain: Job(
    Color(0xFFE6DCC4),
    Color(0xFF14251B),
    Color(0xFFA8956A),
    top: Color(0xFFF3ECD9),
    low: Color(0xFFDFD3B6),
    light: 0.7,
  ),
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
  static Color get pickText => c.pickText;
  static Color get button => c.button;
  static Color get buttonEdge => c.buttonEdge;
  static Color get band => c.band;
  static Color get field => c.field;
  static Color get fieldEdge => c.fieldEdge;
  static Job get plain => c.plain;
  static Color get warn => c.warn;
  static Color get bad => c.bad;
  static String get logo => c.dark ? 'assets/brand/logo.png' : 'assets/brand/logo-light.png';

  // The same in both looks: pink for Live and Recording, the off-white pearl buttons, platform colours.
  // One colour, one job (the main app's colour sheet, user 2026-12-04): a streamer knows what a button does from
  // its colour alone. Same in Dark and Light, like the main app. Pink stays for on air only.
  static const save = Job(
    Color(0xFF5FDD97),
    Color(0xFF07130D),
    Color(0xFF23915A),
    top: Color(0xFF6FE6A6),
    low: Color(0xFF3FC77C),
  ); // Go and keep: Start, Pair, Done
  static const remove = Job(
    Color(0xFFD6424A),
    Color(0xFFFFFFFF),
    Color(0xFFA32720),
    top: Color(0xFFEE6157),
    low: Color(0xFFD43A31),
  ); // Stop, Forget, take away
  static const apply = Job(
    Color(0xFF73BDEA),
    Color(0xFF0B1C2B),
    Color(0xFF3A7FB8),
    top: Color(0xFF8CC8F4),
    low: Color(0xFF58A6E2),
  ); // Use or check it now
  static const basket = Job(
    Color(0xFFA27FF0),
    Color(0xFFFFFFFF),
    Color(0xFF6A45BF),
    top: Color(0xFFB99CF5),
    low: Color(0xFF8B62E6),
  ); // Throw A Basket: violet
  static const clip = Job(Color(0xFFC2369B), Color(0xFFFFFFFF), Color(0xFF5E0F48)); // Clip: magenta
  static const chat = Job(Color(0xFF8CBF26), Color(0xFF16230A), Color(0xFF3D5A08)); // Chat: lime (icon_pack lime)
  /// The mutes: an off-white button with a green or red picture on it.
  static const mute = Job(
    Color(0xFFF4F3EE),
    Color(0xFF14201A),
    Color(0xFFA9A698),
    top: Color(0xFFFFFFFF),
    low: Color(0xFFE4E2D8),
    light: 0.9,
  );

  /// Behind a camera's or a screen's picture: near black in both looks.
  static const lens = Color(0xFF0A0E0C);
  static const edit = Color(0xFFD6B10C); // the Edit pencil: yellow
  static const add = Color(0xFF2FAE6B); // Add: green
  static const menu = Color(0xFF8A55D6); // menus and More: violet
  static const camera = Color(0xFF2AA596); // cameras and capture: teal
  static const details = Color(0xFF3F7FD9); // Details and Help (info): blue
  static const standBy = Color(0xFFD99A1E); // Stand By / pause: amber
  static const logs = Color(0xFF5560E8); // Send Logs: indigo
  static const quiet = Color(0xFF7E90A1); // nothing on: Mark, a light that's off
  static const privacy = Color(0xFF22365C); // Privacy Lock: deep navy (white ink)

  /// The ring round a picked round button: silver on Dark, charcoal on Light (the main app's picks).
  static Color get pickRing => c.pick;

  // stream event cards in chat (Petal companion-ui-3): follow teal, sub Twitch purple, raid Settings orange,
  // cheer Search indigo, tip gold; the second colour is the icon tile's edge
  static const follow = (Color(0xFF2AA596), Color(0xFF17675E));
  static const sub = (Color(0xFF9146FF), Color(0xFF5B2CA0));
  static const raid = (Color(0xFFE8702E), Color(0xFF9A4415));
  static const cheer = (Color(0xFF5560E8), Color(0xFF2E37A6));
  static const tip = (Color(0xFFC79A1A), Color(0xFF7A5D0A));

  /// Highlight bands: first-time chatter green, highlight word yellow (the Edit yellow).
  static Color get firstBand => add.withValues(alpha: dark ? 0.14 : 0.11);
  static Color get wordBand => edit.withValues(alpha: 0.15);

  static const live = Color(0xFFF0477F);
  static const liveEdge = Color(0xFFC2305F);
  static const pearl = Color(0xFFF4F3EE);
  static const pearlText = Color(0xFF26302B);
  static const twitch = Color(0xFF9146FF);
  static const youtube = Color(0xFFFF0033);
  static const kick = Color(0xFF53FC18);
  static const tiktok = Color(0xFF25F4EE); // (the PC's TikTok mark colour; its tile is black)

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
    // Body text never in thin Regular: SemiBold at 16 by default, so plain lines pop on a phone (iPhone check
    // 2026-12-09). Text styles without a weight or size take these.
    final type = base.textTheme.apply(bodyColor: text, displayColor: bright, fontFamily: 'Nunito');
    return base.copyWith(
      textTheme: type.copyWith(
        bodyLarge: type.bodyLarge?.copyWith(fontSize: 17, fontWeight: FontWeight.w600),
        bodyMedium: type.bodyMedium?.copyWith(fontSize: 16, fontWeight: FontWeight.w600),
        bodySmall: type.bodySmall?.copyWith(fontSize: 14, fontWeight: FontWeight.w600),
        labelLarge: type.labelLarge?.copyWith(
          fontSize: 15,
          fontWeight: FontWeight.w800,
        ), // (text buttons, a note's too)
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: card,
        contentTextStyle: TextStyle(color: text, fontFamily: 'Nunito', fontWeight: FontWeight.w700, fontSize: 15),
        actionTextColor: dark ? accent : bright, // (Flutter's own was black on the dark card: user's S26, 2027-01-02)
        elevation: 0,
        // short messages float above a page's main button, the chat box and the Deck's bottom row, never over them
        // (Petal's review 7)
        behavior: SnackBarBehavior.floating,
        insetPadding: const EdgeInsets.fromLTRB(18, 0, 18, 88),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: BorderSide(color: sectionEdge),
        ),
      ),
      bottomSheetTheme: BottomSheetThemeData(backgroundColor: panel, elevation: 0, shape: sheetShape),
      dialogTheme: DialogThemeData(
        backgroundColor: panel,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.all(Radius.circular(18)),
          side: BorderSide(color: sectionEdge),
        ),
      ),
    );
  }

  static Color platform(String platform) => switch (platform) {
    'twitch' => twitch,
    'youtube' => youtube,
    'kick' => kick,
    'tiktok' => tiktok,
    _ => muted,
  };

  static String platformName(String platform) => switch (platform) {
    'twitch' => 'Twitch',
    'youtube' => 'YouTube',
    'kick' => 'Kick',
    'tiktok' => 'TikTok',
    'all' => t('All'),
    _ => platform,
  };
}

/// A titled card with a visible edge, like SprigCast's section cards.
/// Keeps the phone's text size setting, but caps it by screen width so small phones stay tidy:
/// 320 pt (iPhone SE) up to about 1.1x, 375-390 pt up to about 1.3x, the biggest phones up to about 1.45x.
Widget fitTextToScreen(BuildContext context, Widget? child) {
  final media = MediaQuery.of(context);
  final most = (media.size.width / 300).clamp(1.0, 2.0);
  // Same Nunito on both, sized for each: iPhone body text is 17 pt where Android's is 16 dp, and iOS draws Nunito a
  // little lighter, so every size goes one step up on iPhone (iPhone check 2026-12-09).
  final apple = Theme.of(context).platform == TargetPlatform.iOS;
  final fitted = MediaQuery.withClampedTextScaling(maxScaleFactor: most, child: child ?? const SizedBox.shrink());
  if (!apple) return fitted;
  // the clamp sits inside, so it limits the stepped-up size too
  return MediaQuery(
    data: media.copyWith(textScaler: TextScaler.linear(media.textScaler.scale(1) * 17 / 16)),
    child: fitted,
  );
}

/// Small phones (iPhone SE size, or bigger text on a mid-size phone): tighter padding and smaller big buttons.
bool snug(BuildContext context) {
  final media = MediaQuery.of(context);
  return media.size.width / media.textScaler.scale(1) < 340;
}

/// A job colour: fill, words, edge; and for a raised button its two stops and how light its top line is.
class Job {
  const Job(this.fill, this.ink, this.edge, {this._top, this._low, this.light = 0.45});

  /// One of the app's colours as a button: white words, a darker edge.
  Job.of(Color c, {Color ink = Colors.white}) : this(c, ink, Color.lerp(c, Colors.black, 0.32)!);
  final Color fill, ink, edge;
  final Color? _top, _low;
  final double light;

  Color get top => _top ?? Color.lerp(fill, Colors.white, 0.14)!;
  Color get low => _low ?? Color.lerp(fill, Colors.black, 0.12)!;

  @override
  bool operator ==(Object other) =>
      other is Job &&
      other.fill == fill &&
      other.ink == ink &&
      other.edge == edge &&
      other.top == top &&
      other.low == low;

  @override
  int get hashCode => Object.hash(fill, ink, edge, top, low);
}

/// A raised button with round corners, in its job's colour or the quiet one.
class CanopyButton extends StatelessWidget {
  const CanopyButton({super.key, required this.label, this.sub, required this.onTap, this.big = false, this.icon})
    : job = null;

  /// A button in its job's colour.
  const CanopyButton.job(
    Job this.job, {
    super.key,
    required this.label,
    this.sub,
    required this.onTap,
    this.big = false,
    this.icon,
  });
  final Job? job;
  final String label;
  final String? sub;
  final VoidCallback? onTap;
  final bool big;

  /// A small icon before the label (Petal: Clip scissors, Mark flag).
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final off = onTap == null;
    final job = this.job ?? Canopy.plain, ink = job.ink;
    return Opacity(
      opacity: off ? 0.55 : 1,
      child: Raised(
        job: job,
        radius: 16,
        onTap: onTap,
        child: Center(
          heightFactor: 1,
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
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: ink),
                    ),
                  )
                else if (icon != null)
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(icon, size: 18, color: ink),
                      SizedBox(width: 6),
                      // long labels wrap to a second line instead of losing their end (320 wide phones)
                      Flexible(
                        child: Text(
                          label,
                          textAlign: TextAlign.center,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: ink),
                        ),
                      ),
                    ],
                  )
                else
                  Text(
                    label,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: ink),
                  ),
                if (sub != null)
                  Text(
                    sub!,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: ink.withValues(alpha: 0.85)),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// V1's small square job tile: a coloured tile with a white icon (the yellow Edit pencil, the green Add).
class ToolTile extends StatelessWidget {
  const ToolTile({
    super.key,
    required this.color,
    required this.icon,
    required this.tip,
    required this.onTap,
    this.dim = true,
  });
  final bool dim; // fade when it can't be pressed (off for a tile that only labels a row)
  final Color color;
  final IconData icon;
  final String tip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tip,
      child: Opacity(
        opacity: onTap == null && dim ? 0.55 : 1,
        child: Raised(
          job: color == Canopy.button ? Canopy.plain : Job.of(color),
          radius: 9,
          onTap: onTap,
          child: SizedBox(
            width: 34,
            height: 34,
            child: Icon(icon, size: 19, color: color == Canopy.button ? Canopy.bright : Colors.white),
          ),
        ),
      ),
    );
  }
}

/// V1's round header button: a disc in its job colour (or pearl), with its icon.
class HeaderDisc extends StatelessWidget {
  const HeaderDisc({super.key, required this.fill, required this.icon, required this.iconColor, this.size = 40});
  final Color fill, iconColor;
  final IconData icon;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: RaisedLook(fill == Canopy.button ? Canopy.plain : Job.of(fill)),
      child: Icon(icon, size: size * 0.5, color: iconColor),
    );
  }
}

/// The pink LIVE timer pill, or an outlined pink REC pill while only recording.
class OnAirPill extends StatelessWidget {
  const OnAirPill({super.key, required this.label, required this.filled, this.small = false, this.viewers});
  final String label;
  final bool filled;

  /// Watching now, shown small after the label (user 2026-12-15); null: no count known, nothing shown.
  final int? viewers;

  /// The tally size in a list row.
  final bool small;

  @override
  Widget build(BuildContext context) {
    final ink = filled ? Colors.white : Canopy.live;
    return Container(
      padding: small
          ? EdgeInsets.symmetric(horizontal: 7, vertical: 2)
          : EdgeInsets.symmetric(horizontal: 11, vertical: 5),
      decoration: BoxDecoration(
        color: filled ? Canopy.live : Colors.transparent,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: Canopy.live, width: 1.5),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: small ? 6 : 8,
            height: small ? 6 : 8,
            decoration: BoxDecoration(color: ink, shape: BoxShape.circle),
          ),
          SizedBox(width: small ? 4 : 6),
          Text(
            label,
            style: TextStyle(color: ink, fontWeight: FontWeight.w800, fontSize: small ? 11.5 : 14),
          ),
          if (viewers != null) ...[
            SizedBox(width: small ? 5 : 8),
            Semantics(
              label: viewerWords(viewers!),
              excludeSemantics: true,
              child: Row(
                key: const Key('pillViewers'),
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.people_alt_rounded, size: small ? 12 : 15, color: ink),
                  SizedBox(width: 3),
                  Text(
                    shortCount(viewers!),
                    style: TextStyle(
                      color: ink,
                      fontWeight: FontWeight.w800,
                      fontSize: small ? 11.5 : 14,
                      fontFeatures: const [FontFeature.tabularFigures()], // digits don't jump
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// 950, 1.2K, 12K, 1.3M: short enough for a pill.
String shortCount(int n) {
  if (n < 1000) return '$n';
  String one(double v) => v >= 10 ? '${v.round()}' : v.toStringAsFixed(1).replaceFirst('.0', '');
  if (n < 1000000) return '${one(n / 1000)}K';
  return '${one(n / 1000000)}M';
}

/// What a screen reader says for a count: "1 Viewer", "42 Viewers".
String viewerWords(int n) => n == 1 ? t('1 Viewer') : t('{0} Viewers', [n]);

/// A pill-shaped pick (grey when picked, never green).
class Chip2 extends StatelessWidget {
  const Chip2({super.key, required this.label, required this.on, required this.onTap});
  final String label;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    // a switch-like chip: screen readers hear "button, selected" (it was only text before)
    return Semantics(
      button: true,
      selected: on,
      child: GestureDetector(
        onTap: onTap,
        child: Container(
          padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
          decoration: BoxDecoration(
            color: on ? Canopy.pick : Canopy.button,
            borderRadius: BorderRadius.circular(999),
            border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge),
          ),
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              label,
              maxLines: 1,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: on ? Canopy.pickText : Canopy.text),
            ),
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

/// A name on one line, never wrapped (iPhone check 2026-12-09: "Starting / Soon"): shrinks to as little as [least]
/// of its size to fit, and only past that ends in "…".
class OneLine extends StatelessWidget {
  const OneLine(this.text, {super.key, required this.style, this.least = 0.8});
  final String text;
  final TextStyle style;
  final double least;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final scaler = MediaQuery.textScalerOf(context);
        final painter = TextPainter(
          text: TextSpan(text: text, style: DefaultTextStyle.of(context).style.merge(style)),
          maxLines: 1,
          textDirection: Directionality.of(context),
          textScaler: scaler,
        )..layout();
        final wide = painter.width;
        painter.dispose();
        final size = style.fontSize ?? 16;
        // a hair smaller than the sum says: letters don't shrink quite evenly, and one point over ends in "…"
        final fit = wide <= box.maxWidth ? 1.0 : (box.maxWidth / wide * 0.98).clamp(least, 1.0);
        return Text(
          text,
          maxLines: 1,
          softWrap: false,
          overflow: TextOverflow.ellipsis,
          style: style.copyWith(fontSize: size * fit),
        );
      },
    );
  }
}

/// A name that is never cut (user rule: names wrap, never "…"): one line while it fits at [least] of its size or
/// more, else up to [lines] lines, a step smaller each time it still doesn't fit (down to half its size).
class FitName extends StatelessWidget {
  const FitName(
    this.text, {
    super.key,
    required this.style,
    this.least = 0.8,
    this.lines = 2,
    this.align,
    this.smallest = 11,
  });

  /// The smallest size it goes down to; past it a name takes one more line rather than shrink.
  final double smallest;
  final String text;
  final TextStyle style;
  final double least;
  final int lines;
  final TextAlign? align;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final scaler = MediaQuery.textScalerOf(context);
        final base = DefaultTextStyle.of(context).style.merge(style);
        final size = style.fontSize ?? 16;
        bool fits(double scale, int most) {
          final painter = TextPainter(
            text: TextSpan(
              text: text,
              style: base.copyWith(fontSize: size * scale),
            ),
            maxLines: most,
            textDirection: Directionality.of(context),
            textScaler: scaler,
          )..layout(maxWidth: box.maxWidth);
          // a word longer than the line breaks mid-word: that counts as not fitting on its own line count
          final ok = !painter.didExceedMaxLines && painter.width <= box.maxWidth;
          painter.dispose();
          return ok;
        }

        var scale = 1.0, most = 1;
        var found = false;
        for (var s = 1.0; s >= least - 1e-6 && !found; s -= 0.05) {
          if (fits(s, 1)) (scale, most, found) = (s, 1, true);
        }
        final floor = min(1.0, smallest / size);
        for (var n = 2; n <= lines && !found; n++) {
          for (var s = min(1.0, least); s >= floor - 1e-6 && !found; s -= 0.05) {
            if (fits(s, n)) (scale, most, found) = (s, n, true);
          }
        }
        // still too long at the smallest size: as many lines as it takes, never "…"
        if (!found) (scale, most) = (floor, 0);
        return Text(
          text,
          maxLines: most == 0 ? null : most,
          textAlign: align,
          style: style.copyWith(fontSize: size * scale),
        );
      },
    );
  }
}

/// Where a sound peak (0..1) sits on the meter: -60 dB at the left, 0 dB at the right.
double meterFill(double peak) {
  if (peak <= 0.001) return 0;
  return ((20 * log(peak) / ln10 + 60) / 60).clamp(0.0, 1.0);
}

/// The Mic / Phone Sound card with its level bar (Petal's companion-ui-2 "share"): green to 70% of the bar
/// (-18 dB), yellow to 88% (-7 dB), red above.
class SoundMeter extends StatelessWidget {
  const SoundMeter({
    super.key,
    required this.label,
    required this.icon,
    required this.level,
    this.muted = false,
    this.mutedIcon,
    this.onTap,
  });

  final String label;
  final IconData icon;
  final double level;

  /// Muted: red crossed icon, "Muted", an empty bar. A tap ([onTap]) mutes or unmutes.
  final bool muted;
  final IconData? mutedIcon;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final fill = muted ? 0.0 : meterFill(level);
    final card = Container(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
      decoration: BoxDecoration(
        color: Canopy.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.sectionEdge),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Icon(muted ? (mutedIcon ?? icon) : icon, size: 20, color: muted ? Canopy.remove.fill : Canopy.add),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w800),
                ),
              ),
              Text(
                muted ? t('Muted') : t('On'),
                style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w800),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Semantics(
            label: t('{0} level', [label]),
            value: t('{0} percent', [(fill * 100).round()]),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(3),
              child: SizedBox(height: 5, child: CustomPaint(painter: _MeterPainter(fill, Canopy.field))),
            ),
          ),
        ],
      ),
    );
    if (onTap == null) return card;
    return Semantics(
      button: true,
      toggled: muted,
      label: muted ? t('Unmute {0}', [label]) : t('Mute {0}', [label]),
      child: GestureDetector(behavior: HitTestBehavior.opaque, onTap: onTap, child: card),
    );
  }
}

class _MeterPainter extends CustomPainter {
  _MeterPainter(this.fill, this.track);

  final double fill;
  final Color track;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = track);
    void part(double from, double to, Color color) {
      final end = min(fill, to);
      if (end <= from) return;
      canvas.drawRect(Rect.fromLTRB(size.width * from, 0, size.width * end, size.height), Paint()..color = color);
    }

    part(0, 0.70, Canopy.add);
    part(0.70, 0.88, Canopy.edit);
    part(0.88, 1, Canopy.remove.fill);
  }

  @override
  bool shouldRepaint(_MeterPainter old) => old.fill != fill || old.track != track;
}

/// Up to two lines, never cut on the word (Petal companion-ui-2: bloom names): a long name steps its size down from
/// [style]'s size to [least] (half a point at a time) until it fits two lines; past that it ends with "…".
class TwoLines extends StatelessWidget {
  const TwoLines(this.text, {super.key, required this.style, this.least = 12.5});
  final String text;
  final TextStyle style;
  final double least;

  /// The font size at which [text] fits two lines of [width] (or [least]).
  static double fit(String text, TextStyle style, double width, TextScaler scaler, {double least = 12.5}) {
    var size = style.fontSize ?? 15;
    while (size > least) {
      final painter = TextPainter(
        text: TextSpan(
          text: text,
          style: style.copyWith(fontSize: size),
        ),
        maxLines: 2,
        textDirection: TextDirection.ltr,
        textScaler: scaler,
      )..layout(maxWidth: width);
      // a single word wider than the line would break mid-word: count that as not fitting
      final words = text.split(RegExp(r'\s+'));
      final widest = words
          .map((w) {
            final p = TextPainter(
              text: TextSpan(
                text: w,
                style: style.copyWith(fontSize: size),
              ),
              textDirection: TextDirection.ltr,
              textScaler: scaler,
            )..layout();
            final x = p.width;
            p.dispose();
            return x;
          })
          .fold<double>(0, (a, b) => a > b ? a : b);
      final fits = !painter.didExceedMaxLines && widest <= width;
      painter.dispose();
      if (fits) break;
      size -= 0.5;
    }
    return size < least ? least : size;
  }

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final merged = DefaultTextStyle.of(context).style.merge(style);
        final size = fit(text, merged, box.maxWidth, MediaQuery.textScalerOf(context), least: least);
        return Text(
          text,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: style.copyWith(fontSize: size),
        );
      },
    );
  }
}
