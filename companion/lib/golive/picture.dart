// Stream Mode: how a phone stream spends the battery. Three picks (Performance, Optimized, Battery Saver) with their
// real data use and the measured upload, and More Picture for the exact size and frame rate.
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'net_check.dart';
import 'phone_live.dart';

/// A Stream Mode's name.
String modeName(String id) => switch (id) {
  'performance' => t('Performance'),
  'saver' => t('Battery Saver|mode'),
  _ => t('Optimized'),
};

/// "Optimized", or the exact size when it isn't one of the modes ("480p · 30 fps", Petal: a size set in More Picture
/// Settings shows as that size).
String modeWords(GoSetup s) {
  if (s.streamMode case final id?) return modeName(id);
  final q = goQuality(s.quality);
  return '${q.label} · ${q.fps} fps';
}

/// The old name, for the pages that show the picture by its quality alone.
String pictureWords(String quality) => modeWords(GoSetup()..quality = quality);

String gbWords(double gb) => t('{0} GB', [gb >= 10 ? gb.round() : decimal(gb)]);

/// "Wi-Fi tested: 12 Mbps up", or how the test stands.
String netWords(NetCheck net) {
  final kind = switch (net.network) {
    'mobile' => t('Mobile Data'),
    'ethernet' => t('Cable'),
    'none' => t('No Connection'),
    _ => t('Wi-Fi'),
  };
  if (net.running) return t('Testing your upload…');
  if (net.network == 'none') return kind;
  final up = net.mbps;
  if (up == null) return net.done ? t("The upload test didn't finish.") : t('Upload not tested yet');
  return t('{0} tested: {1} Mbps up', [kind, decimal(up, up >= 10 ? 0 : 1)]);
}

/// The tested upload, and a button to test it again.
List<Widget> uploadRows(NetCheck net, GoSetup setup) {
  final need = needsMbps(goQuality(setup.quality).kbps, setup.picked.length), up = net.mbps;
  final ok = up != null && up >= need;
  return [
    KitRow(
      key: const Key('uploadRow'),
      title: t('Upload Speed'),
      sub: netWords(net),
      keepSub: true,
      trailing: net.running || up == null
          ? const SizedBox.shrink()
          : Text(
              ok ? t('Good|signal') : t('Slow|signal'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: ok ? Canopy.accent : Canopy.warn),
            ),
    ),
    KitRow(
      key: const Key('netAgain'),
      title: net.running ? t('Testing…') : t('Test Again'),
      sub: t('Takes a few seconds and sends 3 MB'),
      onTap: net.running ? null : () => net.run(force: true),
    ),
  ];
}

/// Stream Mode: Performance, Optimized or Battery Saver, with the real data each uses for the places picked.
Future<void> showPictureSheet(BuildContext context, {NetCheck? net, GoSetup? setup}) {
  final n = net ?? netCheck, s = setup ?? goSetup;
  n.run();
  final face = phoneLive.fun.keepsFace();
  return showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: Listenable.merge([s, n]),
      builder: (context, _) {
        final places = s.picked.length;
        // Optimized is best unless the tested upload can't carry it
        final best = n.mbps != null && n.mbps! < needsMbps(goQuality('720p30').kbps, places) ? 'saver' : 'optimized';
        final tight = small(context) || MediaQuery.sizeOf(context).height < 700;
        return KitSheet(
          title: t('Stream Mode'),
          // small phones: the three cards and More Picture Settings come first (Petal, 3247 round 1)
          sub: tight ? null : netWords(n),
          closeLabel: t('Done'),
          children: [
            for (final (id, q, _) in GoSetup.streamModes) ...[
              PickCard(
                key: Key('mode-$id'),
                compact: true,
                leading: KitTile(modeIcon(id), modeColor(id), size: tight ? 34 : 40),
                title: modeName(id),
                badge: best == id ? t('Best|mode') : null,
                text: switch (id) {
                  'performance' => t('Sharpest picture. Uses the most battery.'),
                  'saver' => t('Smaller picture. Your screen dims after 1 minute.'),
                  _ => t('Good picture that lasts longer.'),
                },
                note: t('{0} · {1} fps · {2} an hour', [
                  goQuality(q).label,
                  goQuality(q).fps,
                  gbWords(gbPerHour(goQuality(q).kbps, places)),
                ]),
                picked: s.streamMode == id,
                onTap: () {
                  Buzz.selectionClick();
                  s.setStreamMode(id);
                },
              ),
              // never off by itself: some people hide their face with it
              if (id == 'saver' && s.streamMode == id && s.source != 'screen')
                FutureBuilder<bool>(
                  future: face,
                  builder: (context, on) => on.data != true
                      ? const SizedBox.shrink()
                      : Text(
                          t('Your face filter stays on. Turn it off in Effects to save more.'),
                          key: const Key('modeFace'),
                          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13, color: Canopy.text),
                        ),
                ),
            ],
            ListCard(
              children: [
                KitRow(
                  key: const Key('morePicture'),
                  leading: Icon(Icons.tune_rounded, color: Canopy.text),
                  title: t('More Picture Settings'),
                  sub: s.streamMode == null ? modeWords(s) : t('Exact size, frame rate'),
                  keepSub: true,
                  onTap: () => openPage(context, MorePicturePage(setup: s)),
                ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

IconData modeIcon(String? id) => switch (id) {
  'performance' => Icons.speed_rounded,
  'saver' => Icons.battery_saver_rounded,
  'optimized' => Icons.balance_rounded,
  _ => Icons.tune_rounded,
};

Color modeColor(String? id) => switch (id) {
  'performance' => Canopy.details,
  'saver' => Canopy.edit,
  _ => Canopy.save.fill,
};

/// The exact size and frame rate, and what keeps a stream going. Only sizes the phone can really send are pickable.
class MorePicturePage extends StatelessWidget {
  const MorePicturePage({super.key, required this.setup});
  final GoSetup setup;

  static void _size(GoSetup s, String label) {
    final fps = goQuality(s.quality).fps;
    final same = goQualities.where((q) => q.label == label && q.fps == fps).firstOrNull;
    s.setQuality((same ?? goQualities.firstWhere((q) => q.label == label)).id);
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('More Picture'),
    child: ListenableBuilder(
      listenable: Listenable.merge([setup, netCheck]),
      builder: (context, _) {
        final q = goQuality(setup.quality);
        final can60 = goQualities.any((g) => g.label == q.label && g.fps == 60);
        final need = needsMbps(q.kbps, setup.picked.length);
        return EvenPage(
          rows: roomyRows(context),
          children: [
            Group(
              label: t('Size'),
              keep: true,
              child: Picks<String>(
                key: const Key('pictureSize'),
                items: [
                  for (final l in const ['360p', '480p', '720p', '1080p']) (l, l),
                ],
                value: q.label,
                onPick: (l) => _size(setup, l),
              ),
            ),
            Group(
              label: t('Smoothness'),
              keep: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Picks<int>(
                    key: const Key('pictureFps'),
                    items: const [(30, '30 fps'), (60, '60 fps')],
                    value: q.fps,
                    onPick: can60
                        ? (f) => setup.setQuality(goQualities.firstWhere((g) => g.label == q.label && g.fps == f).id)
                        : null,
                  ),
                  const SizedBox(height: 6),
                  Text(
                    !can60
                        ? t('60 fps works at 720p.')
                        : setup.source == 'screen'
                        ? t('60 fps is smoother and needs more upload.')
                        : t('60 fps Only If This Camera Can; Otherwise 30'),
                    style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
                  ),
                ],
              ),
            ),
            Group(
              label: t('Sending'),
              child: ListCard(
                children: [
                  KitRow(
                    title: t('Bitrate'),
                    sub: t('Eases down by itself when your upload is slow'),
                    value: '${decimal(q.kbps / 1000)} Mbps',
                  ),
                  KitRow(title: t('Upload Needed'), value: '$need Mbps'),
                  // here as well as on Places: a tablet with no PC has no Places beside it
                  ...uploadRows(netCheck, setup),
                  KitRow(title: t('Data An Hour'), value: gbWords(gbPerHour(q.kbps, setup.picked.length))),
                ],
              ),
            ),
            Group(
              label: t('Keep It Steady'),
              child: ListCard(
                children: [
                  if (!GoSetup.iPhone)
                    SwitchRow(
                      key: const Key('keepDeadZones'),
                      title: t('Keep Dead Zones'),
                      sub: t('Saves what viewers missed when the signal drops'),
                      value: setup.keepDeadZones,
                      onChanged: setup.setKeepDeadZones,
                    ),
                ],
              ),
            ),
            if (!small(context))
              Text(
                t('Your stream keeps the same shape the whole time.'),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
              ),
          ],
        );
      },
    ),
  );
}
