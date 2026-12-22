// Picture: how sharp a phone stream is. Three picks (Light, Balanced, Sharp) with their real data use, the measured
// upload, Long Stream, and More Picture for the exact size and frame rate.
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'net_check.dart';
import 'phone_live.dart';

/// The three picks and the quality each one is.
const picturePicks = [('light', '480p30'), ('balanced', '720p30'), ('sharp', '1080p30')];

String pictureName(String id) => switch (id) {
  'light' => t('Light|picture'),
  'balanced' => t('Balanced'),
  _ => t('Sharp'),
};

/// "Balanced", or the exact size when it isn't one of the three ("720p 60 fps").
String pictureWords(String quality) {
  for (final (id, q) in picturePicks) {
    if (q == quality) return pictureName(id);
  }
  final q = goQuality(quality);
  return '${q.label} ${q.fps} fps';
}

String gbWords(double gb) => t('{0} GB', [gb >= 10 ? gb.round() : gb.toStringAsFixed(1)]);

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
  return t('{0} tested: {1} Mbps up', [kind, up.toStringAsFixed(up >= 10 ? 0 : 1)]);
}

Future<void> showPictureSheet(BuildContext context, {NetCheck? net, GoSetup? setup}) {
  final n = net ?? netCheck, s = setup ?? goSetup;
  n.run();
  return showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: Listenable.merge([s, n]),
      builder: (context, _) {
        final places = s.picked.length;
        final best = n.mbps == null ? null : bestFor(n.mbps!, places, n.network);
        final bestPick = best == null || !best.fits
            ? null
            : goQuality(best.quality.id).short >= 720
            ? 'balanced'
            : 'light';
        return KitSheet(
          title: t('Picture'),
          sub: netWords(n),
          closeLabel: t('Done'),
          children: [
            for (final (id, q) in picturePicks)
              PickCard(
                key: Key('picture-$id'),
                title: pictureName(id),
                badge: bestPick == id ? t('Best') : null,
                text: t('{0} · {1} an hour', [goQuality(q).label, gbWords(gbPerHour(goQuality(q).kbps, places))]),
                picked: s.quality == q,
                onTap: () {
                  Buzz.selectionClick();
                  s.setQuality(q);
                },
              ),
            ListCard(
              children: [
                SwitchRow(
                  key: const Key('longStream'),
                  title: t('Long Stream'),
                  sub: t('Cooler phone, steadier picture'),
                  keepSub: true,
                  value: s.longStream,
                  onChanged: s.setLongStream,
                ),
                KitRow(
                  key: const Key('morePicture'),
                  title: t('More Picture Settings'),
                  sub: t('Exact size, frame rate'),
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
      listenable: setup,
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
                    value: '${(q.kbps / 1000).toStringAsFixed(1)} Mbps',
                  ),
                  KitRow(title: t('Upload Needed'), value: '$need Mbps'),
                  KitRow(title: t('Data An Hour'), value: gbWords(gbPerHour(q.kbps, setup.picked.length))),
                ],
              ),
            ),
            Group(
              label: t('Keep It Steady'),
              child: ListCard(
                children: [
                  SwitchRow(
                    title: t('Step Down Sooner'),
                    sub: t('Long Stream: eases off when the phone is warm or at 20% battery'),
                    value: setup.longStream,
                    onChanged: setup.setLongStream,
                  ),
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
