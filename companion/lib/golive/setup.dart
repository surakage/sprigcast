// Go Live On Phone setup (user 2026-12-12 overhaul, one page): what the stream shows, the places with their keys, the
// quality line, then Go Live.
import 'dart:io' show File;

import 'package:flutter/services.dart' show Clipboard, HapticFeedback;
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/client.dart' show ApiError;
import '../log.dart';
import '../ui/action_disc.dart';
import '../ui/details_sheet.dart';
import '../ui/menu_sheet.dart' show CanopyToggle;
import '../ui/theme.dart';
import 'net_check.dart';
import 'phone_details.dart';
import 'phone_live.dart';
import 'read_aloud.dart';
import 'sign_in.dart';
import 'my_pictures.dart';
import 'privacy_card.dart';
import 'stand_by.dart';
import '../i18n.dart';

/// The network test's result and the best settings for it, with Use Best Settings and Test Again.
class NetworkCard extends StatefulWidget {
  const NetworkCard({super.key, required this.setup, required this.net});
  final GoSetup setup;
  final NetCheck net;

  @override
  State<NetworkCard> createState() => _NetworkCardState();
}

class _NetworkCardState extends State<NetworkCard> {
  @override
  void initState() {
    super.initState();
    widget.net.run();
  }

  static (IconData, String) _kind(String network) => switch (network) {
    'wifi' => (Icons.wifi_rounded, t('Wi-Fi')),
    'mobile' => (Icons.signal_cellular_alt_rounded, t('Mobile Data')),
    'ethernet' => (Icons.settings_ethernet_rounded, t('Cable')),
    'none' => (Icons.wifi_off_rounded, t('No Connection')),
    _ => (Icons.public_rounded, t('Connection')),
  };

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([widget.net, widget.setup]),
    builder: (context, _) {
      final net = widget.net, setup = widget.setup;
      final places = setup.picked.isEmpty ? 1 : setup.picked.length;
      final (icon, name) = _kind(net.network);
      final up = net.mbps;
      final best = up == null ? null : bestFor(up, places, net.network);
      final current = goQuality(setup.quality);
      final words = TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 14.5);
      final quiet = TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13.5);
      final placesWord = places == 1 ? t('1 place') : t('{0} places', [places]);
      String label(GoQuality q) => '${q.label} ${q.fps} fps';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(icon, size: 22, color: net.network == 'none' ? Canopy.bad : Canopy.bright),
              SizedBox(width: 10),
              Expanded(
                child: Text(name, style: words.copyWith(fontSize: 16, fontWeight: FontWeight.w800)),
              ),
              Text(
                key: const Key('netSpeed'),
                net.running
                    ? t('Testing…')
                    : up != null
                    ? t('{0} Mbps up', [up.toStringAsFixed(1)])
                    : net.done
                    ? t("Couldn't Test")
                    : '',
                style: words,
              ),
            ],
          ),
          if (best != null && !net.running) ...[
            SizedBox(height: 8),
            Text(
              key: const Key('netBest'),
              best.fits
                  ? t('Best for {0}: {1}', [placesWord, label(best.quality)])
                  : t('Too slow for {0}, even at {1}. Try fewer places{2}.', [
                      placesWord,
                      label(best.quality),
                      net.network == 'mobile' ? t(' or Wi-Fi') : t(' or move closer to the router'),
                    ]),
              style: words.copyWith(color: best.fits ? Canopy.bright : Canopy.warn),
            ),
            if (net.network == 'mobile')
              Padding(
                padding: EdgeInsets.only(top: 4),
                child: Text(
                  t('Mobile data: about {0} GB an hour.', [gbPerHour(best.quality.kbps, places).toStringAsFixed(1)]),
                  style: quiet,
                ),
              ),
          ] else if (net.done && !net.running && net.network != 'none') ...[
            SizedBox(height: 8),
            Text(t("The upload test didn't finish. You can still go live; Ready Check tests again."), style: quiet),
          ],
          SizedBox(height: 10),
          Row(
            children: [
              if (best != null && best.quality.id != current.id && !net.running) ...[
                Expanded(
                  child: CanopyButton.job(
                    Canopy.apply,
                    key: const Key('netUseBest'),
                    label: t('Use Best Settings'),
                    onTap: () {
                      HapticFeedback.selectionClick();
                      setup.setQuality(best.quality.id);
                    },
                  ),
                ),
                SizedBox(width: 9),
              ],
              Expanded(
                child: CanopyButton(
                  key: const Key('netAgain'),
                  label: net.running ? t('Testing…') : t('Test Again'),
                  onTap: net.running ? null : () => net.run(force: true),
                ),
              ),
            ],
          ),
        ],
      );
    },
  );
}

/// A row of silver picks in a dark well (the Live tab's With My PC / Phone Only).
class GoPick extends StatelessWidget {
  const GoPick({super.key, required this.options, required this.value, required this.onChanged});
  final List<(String, String)> options;
  final String value;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Canopy.chrome,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Row(
        children: [
          for (final (id, label) in options)
            Expanded(
              child: Semantics(
                button: true,
                selected: value == id,
                child: GestureDetector(
                  key: Key('pick-$id'),
                  onTap: () => onChanged(id),
                  child: Container(
                    padding: EdgeInsets.symmetric(vertical: 8),
                    decoration: BoxDecoration(
                      color: value == id ? Canopy.pick : Colors.transparent,
                      borderRadius: BorderRadius.circular(9),
                      border: value == id ? Border.all(color: Canopy.pickEdge, width: 1.5) : null,
                    ),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        label,
                        maxLines: 1,
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 14.5,
                          color: value == id ? Canopy.pickText : Canopy.bright,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// A place's official logo in a rounded square.
class PlaceLogo extends StatelessWidget {
  const PlaceLogo(this.place, {super.key, this.size = 30});
  final String place;
  final double size;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(size * 0.24),
    child: Image.asset('assets/brand/$place.png', width: size, height: size),
  );
}

/// The setup on one page (user 2026-12-12 overhaul): what to Show as round buttons, the Places as logo tiles, the
/// quality on one line with Edit (title and tags) and Quality (network test, sharpness, Stand By card), then one pink
/// Go Live (the Ready Check comes next, as before).
class GoLiveSetup extends StatelessWidget {
  const GoLiveSetup({super.key, required this.setup, required this.onNext, this.askPc, this.net});
  final GoSetup setup;
  final VoidCallback onNext;

  /// The network test (default: the app's one [netCheck]).
  final NetCheck? net;

  /// Asks the linked PC for its saved stream keys (phone.streamKeys: {waiting: true} until the streamer answers the
  /// PC's pop-up, then {places}). Null hides
  /// Get Keys From My PC: no PC linked, or a PC that can't send them.
  final Future<Map<String, dynamic>> Function()? askPc;

  NetCheck get _net => net ?? netCheck;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: setup,
      builder: (context, _) {
        final tight = snug(context);
        final gap = tight ? 8.0 : 12.0;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _show(context, tight),
            SizedBox(height: gap),
            _places(context, tight),
            SizedBox(height: gap),
            const ReadAloudSwitch(key: Key('readAloudSwitch')),
            SizedBox(height: gap),
            _QualityLine(setup: setup, net: _net, onEdit: () => _edit(context), onQuality: () => _quality(context)),
            SizedBox(height: gap + 4),
            GoLivePill(key: const Key('goNext'), onTap: setup.picked.isEmpty ? null : onNext),
            if (setup.picked.isEmpty) ...[
              SizedBox(height: 8),
              Text(
                t('Add a key for at least one place.'),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w600),
              ),
            ],
          ],
        );
      },
    );
  }

  Widget _show(BuildContext context, bool tight) {
    final sources = [
      ('camera', t('Camera'), Icons.videocam_rounded),
      ('screen', t('Screen'), Icons.stay_current_portrait_rounded),
      if (GoSetup.bothAllowed) ('both', t('Both'), Icons.picture_in_picture_rounded),
      if (GoSetup.twoCameras) ('cameras', t('Two Cams'), Icons.switch_camera_rounded),
    ];
    return Section(
      title: tight ? null : t('Show'),
      child: DiscRow(
        children: [
          for (final (id, label, icon) in sources)
            ActionDisc(
              key: Key('source-$id'),
              icon: icon,
              label: label,
              color: Canopy.camera,
              picked: setup.source == id,
              size: tight ? 50 : 58,
              onTap: () {
                HapticFeedback.selectionClick();
                setup.setSource(id);
              },
            ),
        ],
      ),
    );
  }

  Widget _places(BuildContext context, bool tight) {
    return Section(
      title: tight ? null : t('Places'),
      actions: [
        ToolTile(
          key: const Key('placeKeys'),
          color: Canopy.add,
          icon: Icons.add_rounded,
          tip: t('Add Or Change A Key'),
          onTap: () => _pickPlace(context),
        ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceAround,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [for (final p in goPlaces) _PlaceTile(setup: setup, place: p.id, name: p.name, tight: tight)],
          ),
          if (askPc != null) ...[
            SizedBox(height: tight ? 8 : 12),
            _FromPc(key: const Key('keysFromPc'), setup: setup, ask: askPc!),
          ],
        ],
      ),
    );
  }

  /// The green +: pick a place to add, change or remove its key.
  Future<void> _pickPlace(BuildContext context) async {
    final place = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Colors.transparent,
      builder: (context) => _Sheet(
        title: t('Add Or Change A Key'),
        children: [
          for (final p in goPlaces)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 4),
              child: Material(
                color: Canopy.button,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                  side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
                ),
                child: InkWell(
                  key: Key('pickPlace-${p.id}'),
                  borderRadius: BorderRadius.circular(14),
                  onTap: () => Navigator.pop(context, p.id),
                  child: Padding(
                    padding: const EdgeInsets.all(10),
                    child: Row(
                      children: [
                        PlaceLogo(p.id, size: 32),
                        SizedBox(width: 12),
                        Expanded(
                          child: Text(
                            p.name,
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16.5, color: Canopy.bright),
                          ),
                        ),
                        Text(
                          setup.keys.containsKey(p.id) ? t('Key Saved') : t('No Key'),
                          style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                        ),
                        SizedBox(width: 6),
                        Icon(
                          setup.keys.containsKey(p.id) ? Icons.edit_rounded : Icons.add_rounded,
                          size: 20,
                          color: setup.keys.containsKey(p.id) ? Canopy.edit : Canopy.add,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
    if (place != null && context.mounted) showKeySheet(context, setup, place);
  }

  /// The yellow pencil: title, category and tags with the phone's own sign-ins (as the Home Details button).
  void _edit(BuildContext context) {
    PhoneLog.add("details: opened from Go Live setup (with the phone's sign-ins)");
    showDetailsSheet(context, PhoneDetails(setup).ask);
  }

  /// The violet Quality tile: the network test, how sharp, and the Stand By card.
  Future<void> _quality(BuildContext context) => showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (context) => ListenableBuilder(
      listenable: setup,
      builder: (context, _) => _Sheet(
        title: t('Quality'),
        children: [
          Section(
            title: t('Network'),
            child: NetworkCard(setup: setup, net: _net),
          ),
          SizedBox(height: 12),
          Section(title: t('Sharpness'), child: _sharpness()),
          if (GoSetup.camerasOnly(setup.source)) ...[
            SizedBox(height: 12),
            Section(
              title: t('Stand By Card'),
              child: StandByPicker(setup: setup),
            ),
          ],
          SizedBox(height: 12),
          Section(
            title: t('Privacy Card'),
            child: CardPicker(setup: setup, deadZone: false),
          ),
          SizedBox(height: 12),
          Section(
            title: t('Lost Signal Card'),
            child: CardPicker(setup: setup, deadZone: true),
          ),
          SizedBox(height: 14),
          CanopyButton.job(Canopy.save, label: t('Done'), onTap: () => Navigator.pop(context)),
        ],
      ),
    ),
  );

  Widget _sharpness() {
    final q = goQuality(setup.quality);
    final need = needsMbps(q.kbps, setup.picked.length);
    final kbpsText = '${(q.kbps ~/ 1000)},${(q.kbps % 1000).toString().padLeft(3, '0')} kbps';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            for (final (i, g) in goQualities.indexed) ...[
              if (i > 0) SizedBox(width: 6),
              Expanded(
                child: _Tile(
                  key: Key('quality-${g.id}'),
                  on: setup.quality == g.id,
                  onTap: () => setup.setQuality(g.id),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Column(
                      children: [
                        Text(g.label, maxLines: 1, style: _tileWords(setup.quality == g.id)),
                        Text(
                          '${g.fps} fps',
                          maxLines: 1,
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: (setup.quality == g.id ? Canopy.pickText : Canopy.muted),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
        SizedBox(height: 10),
        Text(
          t('{0} · Needs {1} Mbps Upload', [kbpsText, need]),
          style: TextStyle(color: Canopy.text, fontSize: 13.5, fontWeight: FontWeight.w700),
        ),
        // mobile data per hour, every place's copy counted (each place gets its own)
        Text(
          t('About {0} Data An Hour{1}', [
            _gb(gbPerHour(q.kbps, setup.picked.length)),
            setup.picked.length > 1 ? t(' · {0} Places', [setup.picked.length]) : '',
          ]),
          key: const Key('dataPerHour'),
          style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
        ),
        if (q.fps > 30 && setup.source != 'screen')
          Text(
            t('60 fps Only If This Camera Can; Otherwise 30'),
            key: const Key('camera60Note'),
            style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
          ),
        SizedBox(height: 12),
        // user 2026-12-15 (phone list): a stream that has to last, e.g. hours on battery
        Semantics(
          toggled: setup.longStream,
          child: InkWell(
            key: const Key('longStream'),
            borderRadius: BorderRadius.circular(14),
            onTap: () => setup.setLongStream(!setup.longStream),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                children: [
                  Icon(Icons.battery_charging_full_rounded, size: 22, color: Canopy.text),
                  SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          t('Long Stream'),
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                        ),
                        Text(
                          t(
                            'Eases off sooner when the phone warms up or the battery drops to 20%, so it lasts for hours',
                          ),
                          style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                        ),
                      ],
                    ),
                  ),
                  SizedBox(width: 10),
                  CanopyToggle(value: setup.longStream),
                ],
              ),
            ),
          ),
        ),
        // user 2026-12-18 (dead zones, "all 5"): while the signal is gone viewers see the Lost Signal card, and the
        // phone keeps the real picture for clips. Android for now (the iPhone keeps none yet).
        if (!GoSetup.iPhone)
          Semantics(
            toggled: setup.keepDeadZones,
            child: InkWell(
              key: const Key('keepDeadZones'),
              borderRadius: BorderRadius.circular(14),
              onTap: () => setup.setKeepDeadZones(!setup.keepDeadZones),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Icon(Icons.video_file_rounded, size: 22, color: Canopy.text),
                    SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            t('Keep Dead Zones'),
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                          ),
                          Text(
                            t(
                              'When the signal drops, the phone saves what viewers missed to Movies/SprigCast for clips',
                            ),
                            style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                          ),
                        ],
                      ),
                    ),
                    SizedBox(width: 10),
                    CanopyToggle(value: setup.keepDeadZones),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }

  static String _gb(double gb) => gb >= 10 ? t('{0} GB', [gb.round()]) : t('{0} GB', [gb.toStringAsFixed(1)]);

  static TextStyle _tileWords(bool on) =>
      TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: on ? Canopy.pickText : Canopy.bright);
}

/// A place as a logo tile: silver when it goes live, faded when it's off. No key yet: tap adds one. With a key: tap
/// turns it on or off, long-press changes or removes the key.
class _PlaceTile extends StatelessWidget {
  const _PlaceTile({required this.setup, required this.place, required this.name, required this.tight});
  final GoSetup setup;
  final String place, name;
  final bool tight;

  @override
  Widget build(BuildContext context) {
    final has = setup.keys.containsKey(place);
    final on = has && setup.on.contains(place);
    final signIn = needsSignIn(setup, place);
    final size = tight ? 34.0 : 40.0;
    return Semantics(
      button: true,
      toggled: has ? on : null,
      label: has ? name : t('{0}, Add Key', [name]),
      excludeSemantics: true,
      child: Tooltip(
        message: has ? t('{0} · Tap: On/Off · Hold: Change Key', [name]) : t('{0} · Add Key', [name]),
        child: GestureDetector(
          key: Key(has ? 'on-$place' : 'add-$place'),
          behavior: HitTestBehavior.opaque,
          onTap: () {
            HapticFeedback.selectionClick();
            has ? setup.setOn(place, !on) : showKeySheet(context, setup, place);
          },
          onLongPress: () => showKeySheet(context, setup, place),
          child: SizedBox(
            width: tight ? 84 : 96,
            child: Column(
              children: [
                Stack(
                  clipBehavior: Clip.none,
                  children: [
                    Container(
                      padding: EdgeInsets.all(tight ? 6 : 8),
                      decoration: BoxDecoration(
                        color: on ? Canopy.pick : Canopy.button,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
                      ),
                      child: Opacity(
                        opacity: on ? 1 : 0.45,
                        child: PlaceLogo(place, size: size),
                      ),
                    ),
                    if (!has)
                      Positioned(
                        right: -6,
                        bottom: -6,
                        child: Container(
                          width: 22,
                          height: 22,
                          decoration: BoxDecoration(
                            color: Canopy.add,
                            shape: BoxShape.circle,
                            border: Border.all(color: Canopy.section, width: 2),
                          ),
                          child: Icon(Icons.add_rounded, size: 15, color: Colors.white),
                        ),
                      ),
                  ],
                ),
                SizedBox(height: 6),
                Text(
                  name,
                  maxLines: 1,
                  style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w800, color: on ? Canopy.text : Canopy.muted),
                ),
                // a pasted key can't change the title: say so instead of skipping Stream Details quietly
                // (iPhone 2026-12-11: keys from before sign-ins were kept, Details never showed)
                if (signIn)
                  Text(
                    t('Sign In For Details'),
                    key: Key('signInHint-$place'),
                    maxLines: 2,
                    textAlign: TextAlign.center,
                    style: TextStyle(fontWeight: FontWeight.w700, fontSize: 12, color: Canopy.accent),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The quality on one line: the network's dot, "720p · 60 fps · 4.5 Mbps", the yellow Edit pencil and the violet
/// Quality tile. It starts the network test once (before anything, user 2026-12-10).
class _QualityLine extends StatefulWidget {
  const _QualityLine({required this.setup, required this.net, required this.onEdit, required this.onQuality});
  final GoSetup setup;
  final NetCheck net;
  final VoidCallback onEdit, onQuality;

  @override
  State<_QualityLine> createState() => _QualityLineState();
}

class _QualityLineState extends State<_QualityLine> {
  @override
  void initState() {
    super.initState();
    widget.net.run();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([widget.net, widget.setup]),
    builder: (context, _) {
      final setup = widget.setup, net = widget.net;
      final q = goQuality(setup.quality);
      final need = needsMbps(q.kbps, setup.picked.length);
      final up = net.mbps ?? lastUploadMbps;
      final color = net.network == 'none'
          ? Canopy.bad
          : up == null
          ? Canopy.muted
          : up >= need
          ? Canopy.save.edge
          : up >= need * 0.75
          ? Canopy.warn
          : Canopy.bad;
      final icon = switch (net.network) {
        'mobile' => Icons.signal_cellular_alt_rounded,
        'ethernet' => Icons.settings_ethernet_rounded,
        'none' => Icons.wifi_off_rounded,
        _ => Icons.wifi_rounded,
      };
      final slow = up != null && up < need;
      return Section(
        child: Row(
          key: const Key('qualityLine'),
          children: [
            Tooltip(
              message: net.running
                  ? t('Testing The Network…')
                  : up == null
                  ? t('Network Not Tested')
                  : t('{0} Mbps Up{1}', [
                      up.toStringAsFixed(1),
                      slow ? t(' · Needs {0}', [need]) : '',
                    ]),
              child: Icon(icon, size: 22, color: color),
            ),
            SizedBox(width: 8),
            Expanded(
              child: FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(
                  t('{0} · {1} fps · {2} Mbps', [q.label, q.fps, (q.kbps / 1000).toStringAsFixed(1)]),
                  maxLines: 1,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15.5, color: Canopy.bright),
                ),
              ),
            ),
            SizedBox(width: 8),
            ToolTile(
              key: const Key('goEdit'),
              color: Canopy.edit,
              icon: Icons.edit_rounded,
              tip: t('Title And Tags'),
              onTap: widget.onEdit,
            ),
            SizedBox(width: 8),
            ToolTile(
              key: const Key('goQuality'),
              color: Canopy.menu,
              icon: Icons.tune_rounded,
              tip: t('Quality And Cards'),
              onTap: widget.onQuality,
            ),
          ],
        ),
      );
    },
  );
}

/// The one pink Go Live button (pink: it puts you on air).
class GoLivePill extends StatelessWidget {
  const GoLivePill({super.key, required this.onTap});
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Opacity(
    opacity: onTap == null ? 0.5 : 1,
    child: SizedBox(
      height: snug(context) ? 56 : 62,
      child: Material(
        color: Canopy.live,
        shape: const StadiumBorder(side: BorderSide(color: Canopy.liveEdge, width: 1.5)),
        child: InkWell(
          customBorder: const StadiumBorder(),
          onTap: onTap == null
              ? null
              : () {
                  HapticFeedback.lightImpact();
                  onTap!();
                },
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(Icons.sensors_rounded, color: Colors.white, size: 28),
              SizedBox(width: 10),
              Text(
                t('Go Live'),
                style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 21),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

/// A brand sheet from the bottom: a grab bar, a title, then its parts.
class _Sheet extends StatelessWidget {
  const _Sheet({required this.title, required this.children});
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SafeArea(
    top: false,
    child: Container(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.9, maxWidth: 560),
      margin: const EdgeInsets.fromLTRB(8, 0, 8, 8),
      decoration: BoxDecoration(
        color: Canopy.chrome,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 14),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 5,
                decoration: BoxDecoration(color: Canopy.edge, borderRadius: BorderRadius.circular(3)),
              ),
            ),
            SizedBox(height: 10),
            Text(
              title,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
            ),
            SizedBox(height: 12),
            ...children,
          ],
        ),
      ),
    ),
  );
}

/// A pick tile: silver when picked, the plain button colour otherwise.
class _Tile extends StatelessWidget {
  const _Tile({super.key, required this.on, required this.onTap, required this.child});
  final bool on;
  final VoidCallback onTap;
  final Widget child;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Container(
        padding: EdgeInsets.symmetric(vertical: 9, horizontal: 6),
        decoration: BoxDecoration(
          color: on ? Canopy.pick : Canopy.button,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
        ),
        child: child,
      ),
    ),
  );
}

/// Get Keys From My PC: the PC shows "Send your stream keys?" and answers with the keys of its places.
class _FromPc extends StatefulWidget {
  const _FromPc({super.key, required this.setup, required this.ask});
  final GoSetup setup;
  final Future<Map<String, dynamic>> Function() ask;

  @override
  State<_FromPc> createState() => _FromPcState();
}

class _FromPcState extends State<_FromPc> {
  bool waiting = false;

  Future<void> _get() async {
    setState(() => waiting = true);
    String said;
    try {
      // the PC asks "Send Your Stream Keys?" and answers {waiting: true} until the streamer picks (Linden: poll every
      // 2 s; Don't Send or 60 s without an answer = "declined"). Keys are never logged.
      var answer = await widget.ask();
      final until = DateTime.now().add(const Duration(seconds: 75));
      while (answer['waiting'] == true && mounted) {
        if (DateTime.now().isAfter(until)) throw ApiError('declined', t('Not Sent'));
        await Future<void>.delayed(const Duration(seconds: 2));
        answer = await widget.ask();
      }
      final got = widget.setup.takeFromPc(answer['places'] as List? ?? const []);
      said = got == 0
          ? t('No Twitch, YouTube or Kick Keys on Your PC')
          : got == 1
          ? t('1 Key Saved')
          : t('{0} Keys Saved', [got]);
      if (got > 0) HapticFeedback.mediumImpact();
    } on ApiError catch (e) {
      said = e.code == 'declined' ? t('Not Sent') : e.message;
    } catch (e) {
      said = '$e';
    }
    if (!mounted) return;
    setState(() => waiting = false);
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(said), backgroundColor: Canopy.panel));
  }

  @override
  Widget build(BuildContext context) {
    return CanopyButton.job(
      Canopy.apply,
      icon: Icons.computer_rounded,
      label: waiting ? t('Answer on Your PC') : t('Get Keys From My PC'),
      onTap: waiting ? null : _get,
    );
  }
}

/// The Add Key sheet: the stream key (hidden until the eye is tapped), Paste, Scan QR, and the server.
Future<void> showKeySheet(BuildContext context, GoSetup setup, String place) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Canopy.panel,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    builder: (context) => KeySheet(setup: setup, place: place),
  );
}

/// Where each place shows its stream key, and what to tap there (Get My Key: no PC needed).
/// [place] has a key but no kept sign-in, so Stream Details can't change its title (Sign In and Get My Key fixes it).
bool needsSignIn(GoSetup setup, String place) =>
    keyPages.containsKey(place) && setup.keys.containsKey(place) && setup.signInFor(place) == null;

Map<String, (String, String)> get keyPages => {
  'twitch': ('https://dashboard.twitch.tv/settings/stream', t('Tap Copy beside Primary Stream Key, then come back.')),
  'youtube': ('https://studio.youtube.com/channel/UC/livestreaming', t('Tap Copy beside Stream Key, then come back.')),
  'kick': (
    'https://kick.com/dashboard/settings/stream',
    t('Open Stream URL & Key, tap Copy on the key, then come back.'),
  ),
};

/// Whether [text] looks like [place]'s stream key (so Get My Key only fills in a real key from the clipboard).
bool looksLikeKey(String place, String text) {
  final t = text.trim();
  if (t.isEmpty || t.contains(RegExp(r'\s')) || t.length < 10 || t.length > 200) return false;
  return switch (place) {
    'twitch' => RegExp(r'^live_[A-Za-z0-9_]+$').hasMatch(t),
    'youtube' => RegExp(r'^[A-Za-z0-9]{4}(-[A-Za-z0-9]{4}){3,4}$').hasMatch(t),
    'kick' => RegExp(r'^sk_[A-Za-z0-9_.-]+$').hasMatch(t),
    _ => !t.contains('://'),
  };
}

class KeySheet extends StatefulWidget {
  const KeySheet({super.key, required this.setup, required this.place, this.signIn});
  final GoSetup setup;
  final String place;

  /// Tests: makes the sign-in (default: the real one).
  final KeySignIn Function()? signIn;

  @override
  State<KeySheet> createState() => _KeySheetState();
}

class _KeySheetState extends State<KeySheet> with WidgetsBindingObserver {
  late final key = TextEditingController(text: widget.setup.keys[widget.place] ?? '');

  /// The last sign-in here: YouTube's is kept on Save when its key is the one saved.
  Fetched? signedIn;
  late final server = TextEditingController(text: widget.setup.servers[widget.place] ?? '');
  late final chatName = TextEditingController(text: widget.setup.chatNames[widget.place] ?? '');
  bool show = false, ownServer = false;

  /// Get My Key opened the place's key page: on coming back, take a copied key from the clipboard.
  bool fetching = false;
  ({bool ok, String words})? fetched;

  /// Sign In and Get My Key: the sign-in that's running (null when none).
  KeySignIn? signingIn;

  GoPlace get p => goPlace(widget.place);

  @override
  void initState() {
    super.initState();
    ownServer = widget.setup.servers.containsKey(widget.place);
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && fetching) takeCopiedKey();
  }

  Future<void> _getMyKey() async {
    final page = keyPages[widget.place];
    if (page == null) return;
    HapticFeedback.selectionClick();
    setState(() {
      fetching = true;
      fetched = null;
    });
    await launchUrl(Uri.parse(page.$1), mode: LaunchMode.externalApplication).catchError((_) => false);
  }

  /// Back from the key page: fills in the copied key, or says what to do.
  Future<void> takeCopiedKey() async {
    fetching = false;
    String? copied;
    try {
      copied = (await Clipboard.getData('text/plain'))?.text?.trim();
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      if (copied != null && looksLikeKey(widget.place, copied)) {
        key.text = copied;
        fetched = (ok: true, words: t('Key Added From Your Copy. Tap Save.'));
        HapticFeedback.mediumImpact();
      } else {
        fetched = (ok: false, words: t('No {0} key was copied. Tap Get My Key and copy the key there.', [p.name]));
      }
    });
  }

  /// Signs in to the place on this phone (the same sign-ins as SprigCast on the PC) and fills in its key.
  Future<void> _signIn() async {
    HapticFeedback.selectionClick();
    final run = widget.signIn?.call() ?? KeySignIn();
    setState(() {
      signingIn = run;
      fetched = null;
      fetching = false;
    });
    try {
      final got = await run.fetch(widget.place, saved: widget.setup.keys[widget.place]);
      // Saved at once, even while the app is still behind the sign-in page or the sheet was closed (S26 2026-12-11:
      // Twitch finished in 5 s while the app was paused and looked like it failed)
      final s = widget.setup;
      s.saveKey(widget.place, got.key, got.server != null && got.server != p.server ? got.server : null);
      if (got.chat != null) s.setChatName(widget.place, got.chat!);
      s.keepSignIn(widget.place, got.refresh);
      PhoneLog.add('${widget.place} key: saved from sign-in');
      if (!mounted) return;
      HapticFeedback.mediumImpact();
      setState(() {
        signedIn = got;
        key.text = got.key;
        if (got.chat != null) chatName.text = got.chat!;
        if (got.server != null && got.server != p.server) {
          ownServer = true;
          server.text = got.server!;
        }
        fetched = (ok: true, words: t('Signed In As {0}. Key Saved.', [got.account]));
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => fetched = (ok: false, words: '$e'));
    } finally {
      if (mounted) setState(() => signingIn = null);
    }
  }

  @override
  void dispose() {
    signingIn?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    key.dispose();
    server.dispose();
    chatName.dispose();
    super.dispose();
  }

  Future<void> _paste() async {
    final c = await Clipboard.getData('text/plain');
    final t = c?.text?.trim();
    if (t != null && t.isNotEmpty) setState(() => key.text = t);
  }

  Future<void> _scan() async {
    final got = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const _ScanKey()));
    if (got != null && got.trim().isNotEmpty) setState(() => key.text = got.trim());
  }

  InputDecoration _box({Widget? suffix, String? hint}) => goBox(suffix: suffix, hint: hint);

  Widget _label(String text) => Padding(
    padding: EdgeInsets.only(bottom: 6),
    child: Text(
      text,
      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.bright),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final saved = widget.setup.keys.containsKey(widget.place);
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 10, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                decoration: BoxDecoration(color: Canopy.sectionEdge, borderRadius: BorderRadius.circular(9)),
              ),
            ),
            SizedBox(height: 14),
            Row(
              children: [
                PlaceLogo(p.id, size: 28),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    t('{0} Key', [p.name]),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
                  ),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label(t('Stream Key')),
            TextField(
              key: const Key('keyField'),
              controller: key,
              obscureText: !show,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, letterSpacing: show ? 0 : 2),
              decoration: _box(
                hint: t('Paste or type your key'),
                suffix: IconButton(
                  tooltip: show ? t('Hide The Key') : t('Show The Key'),
                  icon: Icon(show ? Icons.visibility_off_outlined : Icons.visibility_outlined, color: Canopy.text),
                  onPressed: () => setState(() => show = !show),
                ),
              ),
            ),
            if (keyPages[widget.place] case final page?) ...[
              SizedBox(height: 10),
              // No PC needed: sign in here and the key fills in (the sign-in is kept for Stream Details)
              CanopyButton.job(
                Canopy.apply,
                key: const Key('signInKey'),
                icon: Icons.login_rounded,
                label: signingIn != null ? t('Waiting for {0}…', [p.name]) : t('Sign In and Get My Key'),
                onTap: signingIn != null ? null : _signIn,
              ),
              if (signingIn != null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    onPressed: () => signingIn?.cancel(),
                    child: Text(
                      t('Cancel'),
                      style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800),
                    ),
                  ),
                )
              else
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    key: const Key('getMyKey'),
                    onPressed: _getMyKey,
                    style: TextButton.styleFrom(padding: EdgeInsets.symmetric(horizontal: 2)),
                    child: Text(
                      t('Or open the {0} key page and copy it', [p.name]),
                      style: TextStyle(color: Canopy.accent, fontWeight: FontWeight.w800, fontSize: 14),
                    ),
                  ),
                ),
              if (fetching)
                Text(
                  page.$2,
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13.5),
                ),
            ],
            if (fetched case final f?) ...[
              SizedBox(height: 8),
              Row(
                key: const Key('getMyKeyResult'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    f.ok ? Icons.check_circle_rounded : Icons.error_outline_rounded,
                    size: 18,
                    color: f.ok ? Canopy.add : Canopy.warn,
                  ),
                  SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      f.words,
                      style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 14),
                    ),
                  ),
                ],
              ),
            ],
            SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: CanopyButton(label: t('Paste'), onTap: _paste),
                ),
                SizedBox(width: 9),
                Expanded(
                  child: CanopyButton(label: t('Scan QR'), onTap: _scan),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label(t('Server')),
            GestureDetector(
              key: const Key('serverPick'),
              onTap: () => setState(() => ownServer = !ownServer),
              child: Container(
                padding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                decoration: BoxDecoration(
                  color: Canopy.chrome,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Canopy.sectionEdge, width: 1.5),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        ownServer ? t('My Own Server') : t('Default'),
                        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                      ),
                    ),
                    Icon(Icons.expand_more_rounded, color: Canopy.text),
                  ],
                ),
              ),
            ),
            if (ownServer) ...[
              SizedBox(height: 8),
              TextField(
                controller: server,
                autocorrect: false,
                keyboardType: TextInputType.url,
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                decoration: _box(hint: p.server),
              ),
            ],
            SizedBox(height: 14),
            // a phone stream reads its own chat from this channel (Sign In fills it in)
            _label(t('Channel For Chat')),
            TextField(
              key: const Key('chatName'),
              controller: chatName,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
              decoration: _box(
                hint: switch (widget.place) {
                  'youtube' => t('@handle (Sign In fills it in)'),
                  _ => t('Your {0} name', [p.name]),
                },
              ),
            ),
            if (saved)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: () {
                    widget.setup.saveKey(widget.place, '', null);
                    Navigator.pop(context);
                  },
                  child: Text(
                    t('Remove This Key'),
                    style: TextStyle(color: Canopy.remove.fill, fontWeight: FontWeight.w800),
                  ),
                ),
              ),
            SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextButton(
                    onPressed: () => Navigator.pop(context),
                    child: Text(
                      t('Cancel'),
                      style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800, fontSize: 16),
                    ),
                  ),
                ),
                SizedBox(width: 9),
                Expanded(
                  child: ListenableBuilder(
                    listenable: key,
                    builder: (context, _) => CanopyButton.job(
                      Canopy.save,
                      key: const Key('saveKey'),
                      label: t('Save'),
                      onTap: key.text.trim().isEmpty
                          ? null
                          : () {
                              widget.setup.saveKey(widget.place, key.text, ownServer ? server.text : null);
                              widget.setup.setChatName(widget.place, chatName.text);
                              // the sign-in stays with its key: Stream Details (and YouTube's Go Live) use it
                              if (signedIn != null && key.text.trim() == signedIn!.key) {
                                widget.setup.keepSignIn(widget.place, signedIn!.refresh);
                              }
                              Navigator.pop(context);
                            },
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Scan a stream key shown as a QR code (some places show one on their dashboard).
class _ScanKey extends StatefulWidget {
  const _ScanKey();

  @override
  State<_ScanKey> createState() => _ScanKeyState();
}

class _ScanKeyState extends State<_ScanKey> {
  bool done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t('Scan The Key'))),
      body: MobileScanner(
        onDetect: (capture) {
          final v = capture.barcodes.firstOrNull?.rawValue;
          if (done || v == null || v.isEmpty) return;
          done = true;
          Navigator.pop(context, v);
        },
      ),
    );
  }
}

/// A Go Live text box (the key sheet's look).
InputDecoration goBox({Widget? suffix, String? hint}) => InputDecoration(
  filled: true,
  fillColor: Canopy.chrome,
  hintText: hint,
  hintStyle: TextStyle(color: Canopy.muted),
  suffixIcon: suffix,
  contentPadding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.accent, width: 1.5),
  ),
);

/// The Stand By card a camera pause shows on stream (stand_by.dart): the style (or Surprise Me) and the bottom
/// line (a new joke each time, the streamer's own, or none). User 2026-12-11: "these options should be available
/// in the mobile going live part".
class StandByPicker extends StatefulWidget {
  const StandByPicker({super.key, required this.setup});
  final GoSetup setup;

  @override
  State<StandByPicker> createState() => _StandByPickerState();
}

class _StandByPickerState extends State<StandByPicker> {
  late final _own = TextEditingController(text: widget.setup.standByOwn);

  /// Where the streamer's own pictures live (read once; the thumbnails show the copies).
  String? _folder;
  bool _picking = false;

  @override
  void initState() {
    super.initState();
    myPicturesFolder().then((d) {
      if (mounted) setState(() => _folder = d.path);
    }, onError: (_) {});
  }

  Future<void> _add() async {
    if (_picking) return;
    setState(() => _picking = true);
    try {
      final names = await pickMyPictures(myPicturesMost - widget.setup.myPictures.length);
      widget.setup.addMyPictures(names);
    } catch (e) {
      PhoneLog.add('stand by: photo picker failed (${e.runtimeType})');
    }
    if (mounted) setState(() => _picking = false);
  }

  File? _file(String name) => _folder == null ? null : File('$_folder/$name');

  // the picker follows the setup by itself, so adding or removing a picture shows at once wherever it sits
  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    widget.setup.removeListener(_changed);
    widget.setup.addListener(_changed);
  }

  @override
  void dispose() {
    widget.setup.removeListener(_changed);
    _own.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final setup = widget.setup;
    final lines = [('joke', t('Joke')), ('own', t('My Own')), ('none', t('None'))];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          t('Pause the camera and viewers see this. Your mic stays on, so you can keep talking.'),
          style: TextStyle(color: Canopy.text, fontSize: 13.5, fontWeight: FontWeight.w600),
        ),
        SizedBox(height: 10),
        SizedBox(
          height: 96,
          child: ListView(
            key: const Key('standByStyles'),
            scrollDirection: Axis.horizontal,
            children: [
              _MyPicturesThumb(
                key: const Key('standBy-$myPicturesStyle'),
                first: setup.myPictures.isEmpty ? null : _file(setup.myPictures.first),
                on: setup.standByStyle == myPicturesStyle,
                busy: _picking,
                onTap: () => setup.myPictures.isEmpty ? _add() : setup.setStandBy(style: myPicturesStyle),
              ),
              for (final id in [surprise, ...standByStyles]) ...[
                SizedBox(width: 8),
                _StandByThumb(
                  key: Key('standBy-$id'),
                  style: id,
                  on: setup.standByStyle == id,
                  onTap: () => setup.setStandBy(style: id),
                ),
              ],
            ],
          ),
        ),
        if (setup.standByStyle == myPicturesStyle && setup.myPictures.isNotEmpty) ...[
          SizedBox(height: 10),
          _MyPicturesRow(
            names: setup.myPictures,
            file: _file,
            busy: _picking,
            onAdd: setup.myPictures.length < myPicturesMost ? _add : null,
            onRemove: setup.removeMyPicture,
          ),
          if (setup.myPictures.length > 1) ...[
            SizedBox(height: 8),
            Text(
              t('Change Picture'),
              style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w700),
            ),
            SizedBox(height: 6),
            Row(
              children: [
                for (final (i, id) in myPictureEveryChoices.indexed) ...[
                  if (i > 0) SizedBox(width: 8),
                  Expanded(
                    // "Each Pause" gets more room, so its words stay as big as the seconds' on small phones
                    flex: id == 'pause' ? 5 : 3,
                    child: _Tile(
                      key: Key('standByEvery-$id'),
                      on: setup.myPictureEvery == id,
                      onTap: () => setup.setMyPictureEvery(id),
                      child: Center(
                        child: FittedBox(
                          fit: BoxFit.scaleDown,
                          child: Text(
                            id == 'pause' ? t('Each Pause') : t('{0} s', [id]),
                            maxLines: 1,
                            style: GoLiveSetup._tileWords(setup.myPictureEvery == id),
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ],
            ),
          ],
        ],
        SizedBox(height: 10),
        Row(
          children: [
            for (final (i, (id, label)) in lines.indexed) ...[
              if (i > 0) SizedBox(width: 8),
              Expanded(
                child: _Tile(
                  key: Key('standByLine-$id'),
                  on: setup.standByLine == id,
                  onTap: () => setup.setStandBy(line: id),
                  child: Center(
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(label, maxLines: 1, style: GoLiveSetup._tileWords(setup.standByLine == id)),
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
        if (setup.standByLine == 'own') ...[
          SizedBox(height: 10),
          TextField(
            key: const Key('standByOwn'),
            controller: _own,
            maxLength: standByLineMost,
            textCapitalization: TextCapitalization.sentences,
            decoration: goBox(hint: t('Your line, like "Be right back, hiding the mess"')),
            onChanged: (t) => setup.setStandBy(own: t),
          ),
        ] else if (setup.standByLine == 'joke')
          Padding(
            padding: EdgeInsets.only(top: 6),
            child: Text(
              t('A different joke each pause, like "{0}".', [standByJokes[1]]),
              style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
            ),
          ),
      ],
    );
  }
}

/// The Privacy card (Privacy Break and Privacy Lock) or the Lost Signal card ([deadZone]): a look, or the streamer's
/// own picture (user 2026-12-22: "add the option to change privacy, and the other cards with your own").
class CardPicker extends StatefulWidget {
  const CardPicker({super.key, required this.setup, required this.deadZone});
  final GoSetup setup;
  final bool deadZone;

  @override
  State<CardPicker> createState() => _CardPickerState();
}

class _CardPickerState extends State<CardPicker> {
  String? _folder;
  bool _picking = false;

  @override
  void initState() {
    super.initState();
    myPicturesFolder().then((d) {
      if (mounted) setState(() => _folder = d.path);
    }, onError: (_) {});
    widget.setup.addListener(_changed);
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    widget.setup.removeListener(_changed);
    super.dispose();
  }

  String get _picture => widget.deadZone ? widget.setup.deadZonePicture : widget.setup.privacyPicture;
  String get _style => widget.deadZone ? widget.setup.deadZoneStyle : widget.setup.privacyStyle;

  Future<void> _pick() async {
    if (_picking) return;
    setState(() => _picking = true);
    try {
      final names = await pickMyPictures(1);
      if (names.isNotEmpty) widget.setup.setOwnCardPicture(names.first, deadZone: widget.deadZone);
    } catch (e) {
      PhoneLog.add('cards: photo picker failed (${e.runtimeType})');
    }
    if (mounted) setState(() => _picking = false);
  }

  void _choose(String style) =>
      widget.deadZone ? widget.setup.setDeadZoneCard(style) : widget.setup.setPrivacyCard(style);

  @override
  Widget build(BuildContext context) {
    final dead = widget.deadZone;
    final mine = _style == myPicturesStyle && _picture.isNotEmpty;
    final file = _picture.isEmpty || _folder == null ? null : File('$_folder/$_picture');
    final styles = dead ? deadZoneStyles : [surprise, ...privacyStyles];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          dead
              ? t('Viewers see this when your signal drops on the move. The stream comes back by itself.')
              : t('Viewers see this when you lock the stream or leave the app.'),
          style: TextStyle(color: Canopy.text, fontSize: 13.5, fontWeight: FontWeight.w600),
        ),
        SizedBox(height: 10),
        SizedBox(
          height: 96,
          child: ListView(
            key: Key(dead ? 'deadZoneStyles' : 'privacyStyles'),
            scrollDirection: Axis.horizontal,
            children: [
              _MyPicturesThumb(
                key: Key('${dead ? 'deadZone' : 'privacy'}-$myPicturesStyle'),
                first: file,
                on: mine,
                busy: _picking,
                label: t('My Picture'),
                onTap: () => _picture.isEmpty ? _pick() : _choose(myPicturesStyle),
              ),
              for (final id in styles) ...[
                SizedBox(width: 8),
                _CardThumb(
                  key: Key('${dead ? 'deadZone' : 'privacy'}-$id'),
                  name: id == surprise ? standByNames[surprise]! : (dead ? deadZoneNames : privacyNames)[id] ?? id,
                  shuffle: id == surprise,
                  on: _style == id,
                  draw: (c, w, h) => drawPrivacy(c, id, '', w, h, locked: !dead, micOn: false, deadZone: dead),
                  onTap: () => _choose(id),
                ),
              ],
            ],
          ),
        ),
        if (mine) ...[
          SizedBox(height: 8),
          Text(
            t('Your picture fills the stream, with "{0}" on it so viewers know.', [
              ownCardLine(locked: !dead, micOn: false, deadZone: dead).split(' · ')[1],
            ]),
            style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
          ),
          SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: CanopyButton.job(
                  Canopy.apply,
                  key: Key('${dead ? 'deadZone' : 'privacy'}PictureChange'),
                  label: t('Change Picture'),
                  icon: Icons.add_photo_alternate_rounded,
                  onTap: _picking ? null : _pick,
                ),
              ),
              SizedBox(width: 8),
              Expanded(
                child: CanopyButton.job(
                  Canopy.remove,
                  key: Key('${dead ? 'deadZone' : 'privacy'}PictureRemove'),
                  label: t('Remove'),
                  icon: Icons.close_rounded,
                  onTap: () => widget.setup.setOwnCardPicture('', deadZone: dead),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}

/// A Privacy or Lost Signal look: a small copy of the real card (drawn at 320 x 180), its name under it.
class _CardThumb extends StatelessWidget {
  const _CardThumb({
    super.key,
    required this.name,
    required this.on,
    required this.draw,
    required this.onTap,
    this.shuffle = false,
  });
  final String name;
  final bool on, shuffle;
  final void Function(Canvas c, double w, double h) draw;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    label: name,
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: SizedBox(
        width: 112,
        child: Column(
          children: [
            Container(
              width: 112,
              height: 63,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(9),
                border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: on ? 3 : 1.5),
              ),
              clipBehavior: Clip.antiAlias,
              child: shuffle
                  ? Container(
                      color: Canopy.button,
                      alignment: Alignment.center,
                      child: Icon(Icons.shuffle_rounded, size: 30, color: Canopy.bright),
                    )
                  : RepaintBoundary(
                      child: FittedBox(
                        fit: BoxFit.fill,
                        child: SizedBox(width: 320, height: 180, child: CustomPaint(painter: _DrawPainter(name, draw))),
                      ),
                    ),
            ),
            SizedBox(height: 5),
            Text(
              name,
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: on ? Canopy.bright : Canopy.muted),
            ),
          ],
        ),
      ),
    ),
  );
}

class _DrawPainter extends CustomPainter {
  _DrawPainter(this.id, this.draw);
  final String id;
  final void Function(Canvas c, double w, double h) draw;

  @override
  void paint(Canvas canvas, Size size) => draw(canvas, size.width, size.height);

  @override
  bool shouldRepaint(_DrawPainter old) => old.id != id;
}

/// One style: a small copy of the real card (drawn at 320 x 180 and scaled down), its name under it.
class _StandByThumb extends StatelessWidget {
  const _StandByThumb({super.key, required this.style, required this.on, required this.onTap});
  final String style;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    label: standByNames[style],
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: SizedBox(
        width: 112,
        child: Column(
          children: [
            Container(
              width: 112,
              height: 63,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(9),
                border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: on ? 3 : 1.5),
              ),
              clipBehavior: Clip.antiAlias,
              child: style == surprise
                  ? Container(
                      color: Canopy.button,
                      alignment: Alignment.center,
                      child: Icon(Icons.shuffle_rounded, size: 30, color: Canopy.bright),
                    )
                  : RepaintBoundary(
                      child: FittedBox(
                        fit: BoxFit.fill,
                        child: SizedBox(width: 320, height: 180, child: CustomPaint(painter: _StandByPainter(style))),
                      ),
                    ),
            ),
            SizedBox(height: 5),
            Text(
              standByNames[style] ?? style,
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: on ? Canopy.bright : Canopy.muted),
            ),
          ],
        ),
      ),
    ),
  );
}

/// How a kept picture is shown in the picker (tests read the bytes at once: a file read on the test clock never ends).
@visibleForTesting
ImageProvider Function(File) myPictureImage = (f) => FileImage(f);

/// My Pictures: the streamer's first own picture as the thumb, or a + to pick some (user 2026-12-19).
class _MyPicturesThumb extends StatelessWidget {
  const _MyPicturesThumb({
    super.key,
    required this.first,
    required this.on,
    required this.busy,
    required this.onTap,
    this.label,
  });
  final File? first;
  final bool on, busy;
  final VoidCallback onTap;
  final String? label;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    label: label ?? t('My Pictures'),
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: SizedBox(
        width: 112,
        child: Column(
          children: [
            Container(
              width: 112,
              height: 63,
              decoration: BoxDecoration(
                color: Canopy.button,
                borderRadius: BorderRadius.circular(9),
                border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: on ? 3 : 1.5),
              ),
              clipBehavior: Clip.antiAlias,
              child: busy
                  ? Center(
                      child: SizedBox(
                        width: 22,
                        height: 22,
                        child: CircularProgressIndicator(strokeWidth: 2.5, color: Canopy.add),
                      ),
                    )
                  : first == null
                  ? Center(child: Icon(Icons.add_photo_alternate_rounded, size: 30, color: Canopy.add))
                  : Image(
                      image: ResizeImage(myPictureImage(first!), width: 240),
                      fit: BoxFit.cover,
                      gaplessPlayback: true,
                    ),
            ),
            SizedBox(height: 5),
            Text(
              label ?? t('My Pictures'),
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: on ? Canopy.bright : Canopy.muted),
            ),
          ],
        ),
      ),
    ),
  );
}

/// The kept pictures in a row, each with a red x to take it away, and a green + while there's room.
class _MyPicturesRow extends StatelessWidget {
  const _MyPicturesRow({
    required this.names,
    required this.file,
    required this.busy,
    required this.onAdd,
    required this.onRemove,
  });
  final List<String> names;
  final File? Function(String) file;
  final bool busy;
  final VoidCallback? onAdd;
  final void Function(String) onRemove;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        names.length == 1
            ? t('Your picture covers the whole stream while paused.')
            : t('{0} pictures, one at a time, never the same twice in a row.', [names.length]),
        style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
      ),
      SizedBox(height: 6),
      // a Wrap, not a sideways list: every picture and the + stay in sight on the smallest phones
      Wrap(
        key: const Key('myPictures'),
        spacing: 0,
        runSpacing: 4,
        children: [
          for (final name in names) ...[
            Stack(
              clipBehavior: Clip.none,
              children: [
                Container(
                  width: 92,
                  height: 52,
                  margin: EdgeInsets.only(top: 6, right: 6),
                  decoration: BoxDecoration(
                    color: Canopy.button,
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: Canopy.buttonEdge, width: 1.5),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: file(name) == null
                      ? null
                      : Image(
                          image: ResizeImage(myPictureImage(file(name)!), width: 200),
                          fit: BoxFit.cover,
                          gaplessPlayback: true,
                        ),
                ),
                Positioned(
                  right: 0,
                  top: 0,
                  child: Semantics(
                    button: true,
                    label: t('Remove'),
                    child: GestureDetector(
                      key: Key('myPictureRemove-$name'),
                      onTap: () {
                        HapticFeedback.selectionClick();
                        onRemove(name);
                      },
                      child: Container(
                        width: 22,
                        height: 22,
                        decoration: BoxDecoration(color: Canopy.remove.fill, shape: BoxShape.circle),
                        child: Icon(Icons.close_rounded, size: 15, color: Canopy.remove.ink),
                      ),
                    ),
                  ),
                ),
              ],
            ),
            SizedBox(width: 6),
          ],
          if (onAdd != null)
            Semantics(
              button: true,
              label: t('Add Pictures'),
              child: GestureDetector(
                key: const Key('myPicturesAdd'),
                onTap: busy
                    ? null
                    : () {
                        HapticFeedback.selectionClick();
                        onAdd!();
                      },
                child: Container(
                  width: 52,
                  height: 52,
                  margin: EdgeInsets.only(top: 6),
                  decoration: BoxDecoration(
                    color: Canopy.button,
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: Canopy.add, width: 1.5),
                  ),
                  child: Icon(Icons.add_rounded, size: 26, color: Canopy.add),
                ),
              ),
            ),
        ],
      ),
    ],
  );
}

class _StandByPainter extends CustomPainter {
  _StandByPainter(this.style);
  final String style;

  @override
  void paint(Canvas canvas, Size size) => drawStandBy(canvas, style, '', size.width, size.height);

  @override
  bool shouldRepaint(_StandByPainter old) => old.style != style;
}

/// Read Chat Aloud as a real switch on the first Go Live page (user 2026-12-12: "make that check at the first page
/// and actual button or somehow easier to differentiate"; it was only a tappable line on Ready Check).
/// Test Voice (S26 2026-12-13: nothing was heard all stream): one line said now, before going live.
class ReadAloudSwitch extends StatefulWidget {
  const ReadAloudSwitch({super.key});

  @override
  State<ReadAloudSwitch> createState() => _ReadAloudSwitchState();
}

class _ReadAloudSwitchState extends State<ReadAloudSwitch> {
  String? said;

  /// Asked after a test line plays: "Did You Hear It?" (user 2026-12-15).
  bool asking = false;

  Future<void> _test() async {
    HapticFeedback.selectionClick();
    final words = await readAloud.test();
    if (!mounted) return;
    setState(() {
      said = words;
      asking = words == t('Playing A Test Line');
    });
  }

  Future<void> _heard(bool yes) async {
    HapticFeedback.selectionClick();
    final words = await readAloud.heard(yes);
    if (!mounted) return;
    setState(() {
      said = words;
      asking = !yes && words == t('Trying Another Way. Listen Again');
    });
  }

  Widget _small(String label, VoidCallback onTap, {Key? key}) => OutlinedButton(
    key: key,
    onPressed: onTap,
    style: OutlinedButton.styleFrom(
      foregroundColor: Canopy.bright,
      side: BorderSide(color: Canopy.chat.fill, width: 1.5),
      padding: const EdgeInsets.symmetric(horizontal: 12),
      minimumSize: const Size(0, 34),
      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      shape: const StadiumBorder(),
    ),
    child: Text(label, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13)),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: readAloud,
    builder: (context, _) {
      final r = readAloud;
      final warn = r.on && (!r.headphones || r.silent);
      final note = !r.on
          ? t('Off · Chat Read Into Your Headphones')
          : !r.headphones
          ? t('On · Connect Headphones')
          : r.silent
          ? t('On · Phone Volume Is At 0')
          : t('On · Headphones Connected');
      return Section(
        child: Semantics(
          toggled: r.on,
          label: t('Read Chat Aloud'),
          excludeSemantics: true,
          child: InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: () {
              HapticFeedback.selectionClick();
              r.toggle();
            },
            child: Row(
              children: [
                Icon(
                  warn ? Icons.headset_off_rounded : Icons.headphones_rounded,
                  color: r.on ? Canopy.chat.fill : Canopy.bright,
                  size: 26,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        t('Read Chat Aloud'),
                        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                      ),
                      Text(
                        note,
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 13.5,
                          color: warn ? Canopy.warn : Canopy.muted,
                        ),
                      ),
                      if (r.on && r.headphones)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Row(
                            children: [
                              _small(t('Test Voice'), _test, key: const Key('readAloudTest')),
                              if (said != null && !r.silent) ...[
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Text(
                                    said!,
                                    key: const Key('readAloudSaid'),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(fontWeight: FontWeight.w600, fontSize: 12.5, color: Canopy.muted),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      if (r.on && r.headphones && asking)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Row(
                            children: [
                              Text(
                                t('Did You Hear It?'),
                                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: Canopy.bright),
                              ),
                              const SizedBox(width: 10),
                              _small(t('Yes'), () => _heard(true), key: const Key('readAloudHeardYes')),
                              const SizedBox(width: 8),
                              _small(t('No'), () => _heard(false), key: const Key('readAloudHeardNo')),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(width: 10),
                CanopyToggle(value: r.on),
              ],
            ),
          ),
        ),
      );
    },
  );
}
