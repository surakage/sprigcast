// The phone's Alerts page (Petal's link board 3, /mnt/project-files/petal/phone-07/link/3-alerts.png): one switch per
// alert, all on at first, kept on the PC (alerts.settings, src/sprigcast/anywhere_alerts.py), which decides what it
// sends. When the phone blocks notifications an amber row says so on top, with Turn On, and the list is dimmed.
// Also where a tap on an alert leads: Platform Disconnected opens the On Air sheet, Stream Ends its own sheet.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../i18n.dart';
import '../log.dart';
import '../phone_alerts.dart';
import 'away_ui.dart' show awayAmber;
import 'home_tab.dart' show showOnAir;
import 'kit.dart';
import 'theme.dart';

/// The six on the page, in the board's order ("needs" has its own switches on the PC's plugins).
List<(String kind, IconData icon, String title, String? sub)> alertRows() => [
  ('pc_offline', Icons.cloud_off_rounded, t('PC Went Offline'), null),
  ('frames', Icons.speed_rounded, t('Frames Dropping'), null),
  ('platform', Icons.link_off_rounded, t('Platform Disconnected'), null),
  ('recording', Icons.radio_button_unchecked_rounded, t('Recording Stopped'), t("When you didn't stop it")),
  ('mic_away', Icons.mic_none_rounded, t('Mic On While Away'), null),
  ('ends_soon', Icons.timer_outlined, t('Stream Ends in 5 Minutes'), null),
];

class AlertsPage extends StatefulWidget {
  const AlertsPage({super.key, required this.model, this.alerts});
  final CompanionModel model;
  final PhoneAlerts? alerts;

  @override
  State<AlertsPage> createState() => _AlertsPageState();
}

class _AlertsPageState extends State<AlertsPage> with WidgetsBindingObserver {
  late final PhoneAlerts alerts = widget.alerts ?? phoneAlerts.alerts;
  Map<String, bool> kinds = {for (final r in alertRows()) r.$1: true};
  bool loaded = false;

  /// 'yes', 'no' or 'ask'.
  String allowed = 'yes';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.model.addListener(_linked);
    unawaited(_load());
  }

  /// Opened before the link was up (or it came back): read the PC's switches then.
  void _linked() {
    if (!loaded && !_loading && widget.model.link == Link.connected) unawaited(_load());
  }

  bool _loading = false;

  @override
  void dispose() {
    widget.model.removeListener(_linked);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// Back from the phone's settings: whether notifications are on now.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) unawaited(_allowed());
  }

  Future<void> _allowed() async {
    final now = await alerts.allowed();
    if (mounted && now != allowed) setState(() => allowed = now);
  }

  Future<void> _load() async {
    _loading = true;
    await _allowed();
    try {
      final got = await widget.model.client.ask('alerts.settings');
      final k = got['kinds'];
      if (!mounted) return;
      setState(() {
        loaded = true;
        if (k is Map) {
          for (final r in alertRows()) {
            kinds[r.$1] = k[r.$1] != false;
          }
        }
      });
    } catch (e) {
      PhoneLog.add('alerts: the PC\'s alert switches not read (${e.runtimeType})');
    }
    _loading = false;
  }

  Future<void> _set(String kind, bool on) async {
    final before = kinds[kind] ?? true;
    setState(() => kinds[kind] = on);
    try {
      await widget.model.client.ask('alerts.settings', {
        'set': {
          'kinds': {kind: on},
        },
      });
      PhoneLog.add('alerts: $kind ${on ? 'on' : 'off'}');
    } catch (e) {
      if (!mounted) return;
      setState(() => kinds[kind] = before);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
    }
  }

  Future<void> _turnOn() async {
    if (allowed == 'ask') {
      await alerts.register();
      await _allowed();
    } else {
      await alerts.openSettings();
    }
  }

  @override
  Widget build(BuildContext context) {
    final off = allowed != 'yes';
    final tight = small(context);
    return KitPage(
      title: t('Alerts||phone'),
      child: ListenableBuilder(
        listenable: widget.model,
        builder: (context, _) {
          final linked = widget.model.link == Link.connected;
          // the switches are the PC's: with no PC they can't change, and the page says so (Petal)
          final canSet = loaded && linked && !off;
          // the same side margins and width as My PC (Petal: a tablet's rows don't run edge to edge)
          return EvenPage(
            spread: MainAxisAlignment.start,
            gap: 0,
            children: [
              if (off) ...[
                ListCard(
                  children: [
                    KitRow(
                      key: const Key('alertsOff'),
                      leading: _lined(
                        Icon(Icons.warning_amber_rounded, color: Canopy.dark ? awayAmber : Canopy.standBy),
                      ),
                      title: t('Notifications Are Off'),
                      trailing: SmallButton(
                        key: const Key('alertsTurnOn'),
                        label: t('Turn On'),
                        job: Canopy.save,
                        onTap: _turnOn,
                      ),
                    ),
                  ],
                ),
                SizedBox(height: tight ? 8 : 12),
              ] else if (!linked) ...[
                Padding(
                  key: const Key('alertsNoPc'),
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    t("Your PC isn't connected, so these can't change now."),
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: Canopy.muted),
                  ),
                ),
              ],
              ListCard(
                children: [
                  for (final (kind, icon, title, sub) in alertRows())
                    KitRow(
                      key: Key('alert-$kind'),
                      leading: _lined(Icon(icon, color: Canopy.text)),
                      title: title,
                      sub: sub,
                      keepSub: sub != null,
                      toggled: kinds[kind] ?? true,
                      // only the switch dims: the names stay readable (Petal round 1)
                      trailing: Opacity(
                        opacity: canSet ? 1 : 0.45,
                        child: CanopyToggle(value: kinds[kind] ?? true),
                      ),
                      onTap: canSet ? () => _set(kind, !(kinds[kind] ?? true)) : null,
                    ),
                ],
              ),
            ],
          );
        },
      ),
    );
  }
}

/// Row icons line up with the page's back arrow.
Widget _lined(Widget icon) => Padding(padding: const EdgeInsets.only(left: 4), child: icon);

/// Where a tap on an alert leads, once the app is open (lib/phone_alerts.dart onPress 'open').
void openAlert(BuildContext context, CompanionModel m, String kind) {
  switch (kind) {
    case 'platform' || 'frames':
      unawaited(showOnAir(context, m));
    case 'ends_soon':
      unawaited(showEndsSoon(context, m));
    default:
      // PC Went Offline, Your Mic Is On, Recording Stopped: Home, which shows the offline page or the Away bar
      Navigator.of(context).popUntil((r) => r.isFirst);
  }
}

/// Stream Ends in 4:32, Break & End Guard: Let It End, or Pause Timer (break.pause on).
Future<void> showEndsSoon(BuildContext context, CompanionModel m) async {
  int? left;
  var paused = false;
  try {
    final got = await m.client.ask('break.get');
    if (got['endIn'] is num) left = (got['endIn'] as num).round();
    paused = got['paused'] == true;
  } catch (_) {}
  if (!context.mounted) return;
  // late taps: the stream already ended, or the timer was paused meanwhile; never count a dead timer (Petal)
  final ended = !m.live;
  String clock(int s) => '${s ~/ 60}:${(s % 60).toString().padLeft(2, '0')}';
  final title = ended
      ? t('Stream Ended')
      : paused
      ? t('End Timer Paused')
      : left == null
      ? t('Stream Ends Soon')
      : t('Stream Ends in {0}', [clock(left)]);
  final choose = !ended && !paused;
  await showKitSheet<void>(
    context,
    (sheet) => KitSheet(
      key: const Key('endsSoonSheet'),
      title: title,
      sub: ended ? null : t('Break & End Guard'), // who ended it isn't known here
      leading: Icon(Icons.timer_outlined, color: Canopy.dark ? awayAmber : Canopy.standBy, size: 40),
      closeLabel: choose ? null : t('Done'),
      head: choose ? const SizedBox.shrink() : null, // Let It End closes it (and a swipe down)
      bottom: !choose
          ? null
          : LayoutBuilder(
              builder: (context, box) {
                final let = CanopyButton(
                  key: const Key('letItEnd'),
                  label: t('Let It End'),
                  onTap: () => Navigator.of(sheet).pop(),
                );
                final pause = CanopyButton.job(
                  Canopy.save,
                  key: const Key('pauseTimer'),
                  label: t('Pause Timer'),
                  onTap: () async {
                    Navigator.of(sheet).pop();
                    try {
                      await m.client.ask('break.pause', {'on': true});
                      PhoneLog.add('alert: ends_soon timer paused');
                    } catch (e) {
                      if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
                    }
                  },
                );
                // side by side only while both fit on one line; else stacked, green on top (Petal)
                final style = TextStyle(fontWeight: FontWeight.w800, fontSize: 16);
                final scale = MediaQuery.textScalerOf(context);
                double wide(String s) => (TextPainter(
                  text: TextSpan(text: s, style: style),
                  textDirection: TextDirection.ltr,
                  textScaler: scale,
                )..layout()).width;
                final half = (box.maxWidth - 12) / 2 - 40;
                if (wide(t('Let It End')) > half || wide(t('Pause Timer')) > half) {
                  return Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [pause, const SizedBox(height: 10), let],
                  );
                }
                return IntrinsicHeight(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Expanded(child: let),
                      const SizedBox(width: 12),
                      Expanded(child: pause),
                    ],
                  ),
                );
              },
            ),
      children: const [],
    ),
  );
}
