// Control From Anywhere on screen (Petal's link board 1): the blue globe "Anywhere" mark, and the two states a phone
// away from home can be in without a link: the PC is offline (the stream MAY have ended: the phone can't know), or
// Control From Anywhere is off for this phone (it is switched on only at the PC).
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../golive/phone_live.dart';
import '../i18n.dart';
import 'form.dart' show onDevice;
import 'kit.dart';
import 'theme.dart';

/// Blue for "Anywhere" (never the amber of Away Mode's moon), readable on both looks (Petal: #8FC2FF / #1F5DA8).
Color get anywhereBlue => Canopy.dark ? const Color(0xFF8FC2FF) : const Color(0xFF1F5DA8);

/// [text] wrapped into lines of even length, so no word is left alone on the last line.
class EvenText extends StatelessWidget {
  const EvenText(
    this.text, {
    super.key,
    required this.style,
    this.textAlign = TextAlign.center,
    this.alignment = Alignment.center,
    this.shrink = false,
  });

  /// As wide as its lines (in a pill), instead of its whole room.
  final bool shrink;
  final String text;
  final AlignmentGeometry alignment;
  final TextStyle style;
  final TextAlign textAlign;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final scaler = MediaQuery.textScalerOf(context);
      final dir = Directionality.of(context);
      final span = TextSpan(text: text, style: DefaultTextStyle.of(context).style.merge(style));
      int lines(double w) {
        final p = TextPainter(text: span, textDirection: dir, textScaler: scaler)..layout(maxWidth: w);
        final n = p.computeLineMetrics().length;
        p.dispose();
        return n;
      }

      var width = box.maxWidth;
      if (width.isFinite) {
        final n = lines(width);
        if (n == 1) {
          // one line: as wide as its words (a pill around it fits them)
          final p = TextPainter(text: span, textDirection: dir, textScaler: scaler, maxLines: 1)..layout();
          width = p.width.ceilToDouble() + 1;
          p.dispose();
        } else if (n > 1) {
          // the narrowest width that still takes the same number of lines
          var lo = width / 2, hi = width;
          for (var i = 0; i < 12; i++) {
            final mid = (lo + hi) / 2;
            if (lines(mid) <= n) {
              hi = mid;
            } else {
              lo = mid;
            }
          }
          width = hi + 1;
        }
      }
      return Align(
        alignment: alignment,
        widthFactor: shrink ? 1 : null,
        heightFactor: shrink ? 1 : null,
        child: SizedBox(
          width: width.isFinite ? width : null,
          child: Text(text, textAlign: textAlign, style: style),
        ),
      );
    },
  );
}

/// The small globe + "Anywhere", where "Showing Now" sits at home and beside the Deck's title.
class AnywhereMark extends StatelessWidget {
  const AnywhereMark({super.key, this.size = 13});
  final double size;

  @override
  Widget build(BuildContext context) => Semantics(
    label: t('Connected From Anywhere'),
    excludeSemantics: true,
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(Icons.public_rounded, size: size + 1, color: anywhereBlue),
        SizedBox(width: size * 0.3),
        Flexible(
          child: Text(
            t('Anywhere|phone link'),
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: size, color: anywhereBlue),
          ),
        ),
      ],
    ),
  );
}

/// Home when the phone is away and can't reach its PC: PC Offline, or Control From Anywhere switched off.
class AnywhereStatePage extends StatelessWidget {
  const AnywhereStatePage({super.key, required this.model, this.title = true});
  final CompanionModel model;

  /// Home's title row on top (the Deck has its own).
  final bool title;

  static bool showsFor(CompanionModel m) => m.pcOffline || (m.anywhereSwitchedOff && m.awayFromPc);

  @override
  Widget build(BuildContext context) {
    final m = model;
    final offline = m.pcOffline;
    final was = m.lastLiveAt;
    final time = was == null
        ? null
        : MaterialLocalizations.of(context).formatTimeOfDay(
            TimeOfDay.fromDateTime(was),
            alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context),
          );
    final amber = Canopy.dark ? Canopy.standBy : Canopy.warn;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // the Home title row, as on every page, the same height as theirs (Petal)
        if (title)
          Container(
            constraints: headHigh(context),
            alignment: Alignment.centerLeft,
            padding: EdgeInsets.fromLTRB(
              small(context) ? 14 : 18,
              small(context) ? 4 : 10,
              14,
              small(context) ? 4 : 10,
            ),
            decoration: BoxDecoration(
              border: Border(bottom: BorderSide(color: Canopy.edge)),
            ),
            child: Text(
              t('Home'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: small(context) ? 21 : 26, color: Canopy.bright),
            ),
          ),
        Expanded(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      offline ? Icons.cloud_off_rounded : Icons.lock_outline_rounded,
                      size: 64,
                      color: offline ? amber : Canopy.muted,
                    ),
                    const SizedBox(height: 16),
                    EvenText(
                      // (the title's own words: French breaks it "Contrôle à distance / désactivé")
                      offline ? t('Your PC Is Offline') : t('Control From Anywhere Is Off|title'),
                      key: Key(offline ? 'pcOffline' : 'anywhereOff'),
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 22, color: Canopy.bright),
                    ),
                    const SizedBox(height: 8),
                    EvenText(
                      offline
                          ? (time != null
                                ? t('It was live at {0}. Your stream may have ended.', [time])
                                : t('Looking for it…'))
                          : onDevice(
                              t('Turn it on for this phone in SprigCast on your PC.'),
                              ipad: t('Turn it on for this iPad in SprigCast on your PC.'),
                              tablet: t('Turn it on for this tablet in SprigCast on your PC.'),
                            ),
                      style: TextStyle(color: Canopy.text, height: 1.35),
                    ),
                    if (offline && time != null) ...[
                      const SizedBox(height: 14),
                      Text(
                        t('Looking for it…'),
                        style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700),
                      ),
                    ],
                    if (offline && GoSetup.supported) ...[
                      const SizedBox(height: 22),
                      BigButton(
                        key: const Key('goLiveFromPhone'),
                        label: onDevice(
                          t('Go Live From This Phone'),
                          ipad: t('Go Live From This iPad'),
                          tablet: t('Go Live From This Tablet'),
                        ),
                        icon: Icons.sensors_rounded,
                        onTap: () => goSetup.setMode('phone'),
                      ),
                    ],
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
