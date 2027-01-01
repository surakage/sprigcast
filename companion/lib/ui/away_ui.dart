// Away Mode on the phone (Petal's link board 2; PC away_mode.py). One tap on Away steps away with what is set on the
// PC; while away an amber bar stays on Home, Chat and the Deck with Back; a tap on the bar shows what Away changed.
// What Away does is set on the PC (away.settings is home only and never from anywhere), so the list only shows it.
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../i18n.dart';
import 'kit.dart';
import 'theme.dart';

/// The bar's amber: the moon's colour, never the Anywhere blue (Petal: never mix them).
const awayAmber = Color(0xFFF2C14E);
const _awayInk = Color(0xFF2A2208);

String awayTime(BuildContext context, DateTime at) => MaterialLocalizations.of(context)
    .formatTimeOfDay(TimeOfDay.fromDateTime(at), alwaysUse24HourFormat: MediaQuery.alwaysUse24HourFormatOf(context));

/// The amber bar while away: Away Since 10:42 PM, and Back.
class AwayBar extends StatefulWidget {
  const AwayBar(this.model, {super.key});
  final CompanionModel model;

  @override
  State<AwayBar> createState() => _AwayBarState();
}

class _AwayBarState extends State<AwayBar> {
  bool busy = false;

  Future<void> _back() async {
    setState(() => busy = true);
    try {
      await widget.model.comeBack();
    } catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    }
    if (mounted) setState(() => busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.model;
    final since = m.awaySince;
    if (since == null) return const SizedBox.shrink();
    final tight = small(context);
    return Material(
      key: const Key('awayBar'),
      color: awayAmber,
      child: InkWell(
        onTap: () => showAwaySheet(context, m),
        child: Padding(
          padding: EdgeInsets.fromLTRB(tight ? 14 : 18, 8, tight ? 10 : 14, 8),
          child: Row(
            children: [
              const Icon(Icons.bedtime_outlined, color: _awayInk, size: 24),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  tight
                      ? t('Away {0}|mode', [awayTime(context, since)])
                      : t('Away Since {0}', [awayTime(context, since)]),
                  maxLines: 2,
                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: _awayInk),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(
                key: const Key('awayBack'),
                onPressed: busy ? null : _back,
                style: FilledButton.styleFrom(
                  backgroundColor: const Color(0xFF3FCB7E),
                  foregroundColor: const Color(0xFF0E2A1A),
                  shape: const StadiumBorder(),
                  padding: EdgeInsets.symmetric(horizontal: tight ? 14 : 18, vertical: 10),
                  textStyle: Theme.of(context).textTheme.labelLarge
                      ?.copyWith(fontSize: 15.5, fontWeight: FontWeight.w800),
                ),
                child: Text(t('Back|away')),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// What Away changed this time, with Back.
Future<void> showAwaySheet(BuildContext context, CompanionModel m) => showKitSheet<void>(
  context,
  (context) => ListenableBuilder(
    listenable: m,
    builder: (context, _) {
      final since = m.awaySince;
      final did = m.awayDid;
      int count(String k) => did[k] is num ? (did[k] as num).toInt() : 0;
      Widget row(Key key, IconData icon, String title, bool on) => KitRow(
        key: key,
        leading: Icon(icon, color: Canopy.bright),
        title: title,
        trailing: Text(
          on ? t('On') : t('Off'),
          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: on ? Canopy.accent : Canopy.muted),
        ),
      );
      return KitSheet(
        key: const Key('awaySheet'),
        title: t('Away|mode'),
        sub: since == null ? null : t('Since {0}', [awayTime(context, since)]),
        closeLabel: t('Done'),
        bottom: since == null
            ? null
            : BigButton(
                key: const Key('awaySheetBack'),
                label: t('Back|away'),
                icon: Icons.undo_rounded,
                job: Canopy.save,
                onTap: () {
                  Navigator.pop(context);
                  m.comeBack().catchError((_) {});
                },
              ),
        children: [
          ListCard(
            children: [
              row(const Key('awayHide'), Icons.videocam_off_outlined, t('Hide Webcam'), count('hidden') > 0),
              row(const Key('awayMute'), Icons.mic_off_outlined, t('Mute Mic'), count('muted') > 0),
              row(const Key('awayGuard'), Icons.timer_off_outlined, t('Pause End Timer'), did['guard'] == true),
              // Away never touches chat plugins: the bot, commands and games keep going
              row(const Key('awayPlugins'), Icons.extension_outlined, t('Keep Chat Plugins On'), true),
              row(const Key('awayBloom'), Icons.local_cafe_outlined, t('Show a Bloom'), did['bloom'] == true),
            ],
          ),
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              t('Change what Away does on your PC.'),
              style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: Canopy.muted),
            ),
          ),
        ],
      );
    },
  ),
);
