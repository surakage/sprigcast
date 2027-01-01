// Away Mode on the phone (Petal's link board 2; PC away_mode.py). One tap on Away steps away with what is set on the
// PC; while away an amber bar stays on Home, Chat and the Deck with Back; a tap on the bar shows what Away changed.
// Each part switches on or off while away (away.set); what Away does next time is set on the PC.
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

/// The mic-on warning's red: white words on it read 6.5 to 1.
const awayRed = Color(0xFFB3261E);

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
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      tight
                          ? t('Away {0}|mode', [awayTime(context, since)])
                          : t('Away Since {0}', [awayTime(context, since)]),
                      maxLines: 2,
                      style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: _awayInk),
                    ),
                    // the most private thing here (Petal): a mic that is on while away says so on the bar itself
                    // a solid red pill the size of the time line, white words (Petal: it must not be missed)
                    if (m.awayMicOn)
                      Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: DecoratedBox(
                          key: const Key('awayMicOn'),
                          decoration: BoxDecoration(color: awayRed, borderRadius: BorderRadius.circular(999)),
                          child: Padding(
                            padding: const EdgeInsets.fromLTRB(8, 3, 12, 3),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                const Icon(Icons.mic_rounded, size: 18, color: Colors.white),
                                const SizedBox(width: 4),
                                Flexible(
                                  child: Text(
                                    t('Mic On While Away'),
                                    style: const TextStyle(
                                      fontSize: 16,
                                      fontWeight: FontWeight.w800,
                                      color: Colors.white,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              SmallButton(
                key: const Key('awayBack'),
                label: t('Back|away'),
                job: Canopy.save,
                onTap: busy ? null : _back,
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
      String names(String part) {
        final n = m.awayNames[part];
        return n is List ? n.map((e) => '$e').where((e) => e.isNotEmpty).join(', ') : (n is String ? n : '');
      }

      Widget part(Key key, IconData icon, String title, String name) => SwitchRow(
        key: key,
        leading: Icon(icon, color: Canopy.bright),
        title: title,
        sub: names(name).isEmpty ? null : names(name),
        keepSub: true,
        value: !m.awayOff.contains(name),
        onChanged: since == null ? null : (v) => m.setAwayPart(name, v).catchError((_) {}),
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
              part(const Key('awayHide'), Icons.videocam_off_outlined, t('Hide Webcam'), 'hide'),
              part(const Key('awayMute'), Icons.mic_off_outlined, t('Mute Mic'), 'mute'),
              part(const Key('awayGuard'), Icons.timer_off_outlined, t('Pause End Timer'), 'guard'),
              // Away never touches chat plugins: the bot, commands and games keep going
              KitRow(
                key: const Key('awayPlugins'),
                leading: Icon(Icons.extension_outlined, color: Canopy.bright),
                title: t('Keep Chat Plugins On'),
                sub: t('Bot, commands and games'),
                keepSub: true,
                trailing: Icon(Icons.check_rounded, color: Canopy.accent),
              ),
              part(const Key('awayBloom'), Icons.local_cafe_outlined, t('Show a Bloom'), 'bloom'),
            ],
          ),
        ],
      );
    },
  ),
);
