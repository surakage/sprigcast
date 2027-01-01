// Control From Anywhere on screen (Petal's link board 1): the blue globe "Anywhere" mark, and the two states a phone
// away from home can be in without a link: the PC is offline (the stream MAY have ended: the phone can't know), or
// Control From Anywhere is off for this phone (it is switched on only at the PC).
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../golive/phone_live.dart';
import '../i18n.dart';
import 'theme.dart';

/// Blue for "Anywhere" (never the amber of Away Mode's moon).
const anywhereBlue = Canopy.details;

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
  const AnywhereStatePage({super.key, required this.model});
  final CompanionModel model;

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
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              offline ? Icons.cloud_off_rounded : Icons.lock_outline_rounded,
              size: 64,
              color: offline ? Canopy.standBy : Canopy.muted,
            ),
            const SizedBox(height: 16),
            Text(
              offline ? t('Your PC Is Offline') : t('Control From Anywhere Is Off'),
              key: Key(offline ? 'pcOffline' : 'anywhereOff'),
              textAlign: TextAlign.center,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 22, color: Canopy.bright),
            ),
            const SizedBox(height: 8),
            Text(
              offline
                  ? (time != null ? t('It was live at {0}. Your stream may have ended.', [time]) : t('Looking for it…'))
                  : t('Turn it on for this phone in SprigCast on your PC.'),
              textAlign: TextAlign.center,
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
              OutlinedButton.icon(
                key: const Key('goLiveFromPhone'),
                onPressed: () => goSetup.setMode('phone'),
                icon: const Icon(Icons.sensors_rounded, size: 18),
                label: Text(t('Go Live From This Phone')),
                style: OutlinedButton.styleFrom(
                  foregroundColor: Canopy.bright,
                  side: BorderSide(color: Canopy.edge),
                  shape: const StadiumBorder(),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
