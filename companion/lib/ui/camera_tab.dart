// Camera and Screen: the phone's camera (and mic), or its screen, into a Phone Camera leaf in SprigCast. Connect the
// leaf once (picked from SprigCast's list when it offers one, else by its QR code and 6-digit code), then start.
// Camera and Screen each keep their own leaf, so both can go at once to two leaves.
import 'dart:async';

import 'package:flutter/foundation.dart' show defaultTargetPlatform, TargetPlatform;
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../api/client.dart';
import '../api/model.dart';
import '../camera/camera_link.dart';
import '../camera/camera_sender.dart';
import '../camera/camera_slot.dart';
import '../guest/away.dart';
import 'scanner_error.dart';
import 'chat_bubble.dart';
import 'guest_screen.dart';
import 'kit.dart' show CanopyToggle;
import 'action_disc.dart';
import 'theme.dart';
import '../log.dart';
import '../i18n.dart';

class CameraTab extends StatefulWidget {
  const CameraTab({super.key, required this.model, this.screen = false, this.keeper, this.bubble});
  final CompanionModel model;
  final bool screen;
  final CameraKeeper? keeper;

  /// The chat bubble over games switch (Screen tab, Android 14+).
  final ChatBubbleFeed? bubble;

  @override
  State<CameraTab> createState() => _CameraTabState();
}

class _CameraTabState extends State<CameraTab> {
  late final CameraSlot slot = widget.model.cameraSlot(screen: widget.screen, keeper: widget.keeper);
  bool get screen => widget.screen;
  CameraKeeper get keeper => slot.keeper;
  CameraLink? get link => slot.link;
  CameraSender? get sender => slot.sender;
  bool get loading => slot.loading;
  String? note;
  final pin = TextEditingController();
  CameraLink? scanned;

  /// A word before sharing when the phone's Wi-Fi is the slow kind (2.4 GHz) or weak (Android only: an iPhone app
  /// can't read the band without the hotspot entitlement and location).
  String? wifiHint;

  static const _device = MethodChannel('sprigcast/device');

  @override
  void initState() {
    super.initState();
    slot.addListener(_changed);
    _checkWifi();
  }

  Future<void> _checkWifi() async {
    if (defaultTargetPlatform != TargetPlatform.android) return;
    try {
      final w = await _device.invokeMethod<Map>('wifi');
      final ghz = (w?['ghz'] as num?)?.toDouble() ?? 0;
      final rssi = (w?['rssi'] as num?)?.toInt() ?? 0;
      final hint = wifiHint = w == null
          ? null
          : rssi != 0 && rssi < -70
          ? t('Your Wi-Fi signal is weak here. Move closer to the router for a smoother picture.')
          : ghz > 2 && ghz < 3
          ? t('Your phone is on 2.4 GHz Wi-Fi. A 5 GHz network gives a smoother picture.')
          : null;
      if (mounted && hint != null) setState(() {});
    } catch (_) {}
  }

  @override
  void dispose() {
    // the sender stays with the slot: turning the phone or picking another tab never stops a share
    slot.removeListener(_changed);
    _clock?.cancel();
    pin.dispose();
    super.dispose();
  }

  void _use(CameraLink l) => slot.use(l);

  void _changed() {
    if (mounted) setState(() {});
  }

  /// Repaints the share timer once a second, only while a share is live and this tab is on screen.
  Timer? _clock;

  void _keepClock(bool on) {
    if (on && _clock == null) {
      _clock = Timer.periodic(const Duration(seconds: 1), (_) {
        if (!PhoneLog.away.value) _changed();
      });
    } else if (!on) {
      _clock?.cancel();
      _clock = null;
    }
  }

  Future<void> _forget() async {
    await slot.forget();
    setState(() => scanned = null);
  }

  Future<void> _pickFromSprigCast(Map<String, dynamic> camera) async {
    try {
      final want = {'source': camera['sourceId'] ?? camera['source']};
      var got = await widget.model.client.ask('phone.cameraKey', want);
      for (var i = 0; i < 5 && '${got['url'] ?? ''}'.isEmpty; i++) {
        // the garden's first phone leaf starts SprigCast's phone page, which takes a moment
        await Future<void>.delayed(const Duration(milliseconds: 600));
        got = await widget.model.client.ask('phone.cameraKey', want);
      }
      final fp = '${got['fingerprint'] ?? camera['fingerprint'] ?? ''}'.toLowerCase();
      final l = CameraLink(
        url: Uri.parse('${got['url']}'),
        key: '${got['key']}',
        fingerprint: RegExp(r'^[0-9a-f]{64}$').hasMatch(fp) ? fp : null, // pinned from the start (newer PCs)
      );
      if (!isHomeAddress(l.url.host)) throw ApiError('failed', t('SprigCast has no home network address right now.'));
      await keeper.save(l);
      _use(l);
    } on ApiError catch (e) {
      setState(() => note = e.message);
    }
  }

  Future<void> _scan() async {
    final text = await showDialog<String>(
      context: context,
      builder: (context) => Dialog(
        clipBehavior: Clip.antiAlias,
        child: SizedBox(
          width: 300,
          height: 300,
          child: MobileScanner(
            errorBuilder: scannerError,
            onDetect: (capture) {
              final raw = capture.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
              if (raw != null) Navigator.pop(context, raw);
            },
          ),
        ),
      ),
    );
    if (text == null) return;
    final l = CameraLink.fromQr(text);
    setState(() {
      scanned = l;
      note = l == null ? t("That isn't a Phone Camera leaf's code.") : t('Now type the 6-digit code under it.');
    });
  }

  Future<void> _pair() async {
    final l = scanned;
    if (l == null) return;
    final signal = CameraSignal(l);
    try {
      await signal.pair(pin.text);
      await keeper.save(l);
      pin.clear();
      _use(l);
    } on CameraError catch (e) {
      setState(() => note = e.message);
    } finally {
      signal.close();
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const SizedBox.shrink();
    final s = sender;
    if (s == null) return _connect();
    final sending = s.state != Sending.off && s.state != Sending.failed;
    final since = s.liveSince;
    _keepClock(since != null && TickerMode.valuesOf(context).enabled);
    final time = since == null ? null : shareTime(DateTime.now().difference(since));
    final shown = MediaQuery.of(context);
    s.screenLongSide = (shown.size.longestSide * shown.devicePixelRatio).round();
    return ListView(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 20),
      children: [
        AspectRatio(
          // shorter than the old 9:13, so the buttons stay in sight without scrolling (overhaul)
          aspectRatio: 4 / 3,
          child: Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: Canopy.chrome,
              borderRadius: BorderRadius.circular(20),
              border: Border.all(color: Canopy.sectionEdge, width: 1.5),
            ),
            child: Stack(
              children: [
                Positioned.fill(
                  child: screen
                      ? Center(
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(Icons.smartphone_rounded, size: 64, color: Canopy.muted),
                              const SizedBox(height: 10),
                              Text(
                                sending ? t('Your screen is going to SprigCast') : t('Your phone screen'),
                                style: TextStyle(color: Canopy.muted, fontSize: 16),
                              ),
                            ],
                          ),
                        )
                      : sending && s.previewTexture != null
                      ? ClipRect(
                          child: FittedBox(
                            fit: BoxFit.cover,
                            child: SizedBox(
                              width: 1000 * s.previewAspect,
                              height: 1000,
                              // the direct camera's own preview (the stream itself isn't mirrored; the preview of the
                              // front camera is, like a mirror)
                              child: Transform.flip(
                                flipX: !s.back,
                                child: Texture(textureId: s.previewTexture!),
                              ),
                            ),
                          ),
                        )
                      : sending
                      ? RTCVideoView(
                          s.preview,
                          mirror: !s.back,
                          objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover,
                        )
                      : Center(
                          child: Text(
                            s.back ? t('Back camera') : t('Front camera'),
                            style: TextStyle(color: Canopy.muted, fontSize: 16),
                          ),
                        ),
                ),
                if (s.paused)
                  Positioned.fill(
                    child: ColoredBox(
                      color: Canopy.bg.withValues(alpha: 0.86),
                      child: Center(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Text(
                            t('Paused. SprigCast shows a paused picture and hears nothing.'),
                            textAlign: TextAlign.center,
                            style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w800),
                          ),
                        ),
                      ),
                    ),
                  ),
                if (s.state == Sending.live)
                  Positioned(
                    top: 12,
                    left: 12,
                    // PAUSED while Privacy Pause holds it; else ON AIR while a live/recorded bloom shows this leaf
                    // (Root's tally), else IN SPRIGCAST
                    child: OnAirPill(
                      label:
                          '${s.paused ? t('PAUSED') : (widget.model.slotOnAir(slot) ? t('ON AIR') : t('IN SPRIGCAST'))}${time == null ? '' : ' · $time'}',
                      filled: !s.paused,
                    ),
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),
        // one row of round icon buttons, one colour per job (user 2026-12-12 overhaul): Start/Stop green/red, Flip
        // teal, Mic or Phone Sound pearl, Hide Pop-ups blue when on, Quality violet, Pause blue
        Section(
          child: DiscRow(
            children: [
              ActionDisc(
                key: const Key('shareGo'),
                icon: sending
                    ? Icons.stop_rounded
                    : (s.state == Sending.failed ? Icons.replay_rounded : Icons.play_arrow_rounded),
                // after a share that ended on its own (Wi-Fi, PC gone, Android stopped it): one tap starts it again
                label: sending
                    ? t('Stop')
                    : (s.state == Sending.failed ? t('Again') : (screen ? t('Share') : t('Start'))),
                color: sending ? Canopy.remove.fill : Canopy.save.fill,
                iconColor: sending ? Canopy.remove.ink : Canopy.save.ink,
                size: 62,
                onTap: () => sending ? s.stop() : s.start().catchError((_) {}),
              ),
              if (!screen)
                ActionDisc(
                  key: const Key('shareFlip'),
                  icon: Icons.cameraswitch_rounded,
                  label: t('Flip'), // (said "Back", which reads as go back; the picture says which camera it is)
                  color: Canopy.camera,
                  onTap: s.flip,
                ),
              if (!screen || !s.iPhone)
                ActionDisc.pearl(
                  key: const Key('shareMic'),
                  icon: screen
                      ? (s.mic ? Icons.volume_up_rounded : Icons.volume_off_rounded)
                      : (s.mic ? Icons.mic_rounded : Icons.mic_off_rounded),
                  label: screen ? (s.mic ? t('Sound On') : t('Sound Off')) : (s.mic ? t('Mic On') : t('Mic Off')),
                  iconColor: s.mic ? Canopy.save.edge : Canopy.remove.fill,
                  // picked before the share starts (mute while sharing is on the sound meter)
                  onTap: sending ? null : () => setState(() => s.mic = !s.mic),
                ),
              if (screen && !s.iPhone)
                ActionDisc(
                  key: const Key('shareQuiet'),
                  icon: slot.hidePopups ? Icons.notifications_off_rounded : Icons.notifications_rounded,
                  label: slot.hidePopups ? t('Pop-ups Off') : t('Pop-ups On'),
                  color: slot.hidePopups ? Canopy.apply.fill : Canopy.button,
                  iconColor: slot.hidePopups ? Canopy.apply.ink : Canopy.bright,
                  onTap: () => slot.setHidePopups(!slot.hidePopups),
                ),
              if (sending && s.canPause)
                // Privacy Pause: one tap hides the phone from SprigCast without ending the share
                ActionDisc(
                  key: const Key('sharePause'),
                  icon: s.paused ? Icons.play_arrow_rounded : Icons.pause_rounded,
                  label: s.paused ? t('Resume') : t('Pause'),
                  color: s.paused ? Canopy.save.fill : Canopy.standBy,
                  iconColor: s.paused ? Canopy.save.ink : Colors.white,
                  onTap: () => s.pause(!s.paused),
                )
              else
                ActionDisc(
                  key: const Key('shareQuality'),
                  icon: Icons.tune_rounded,
                  label: s.height >= 1080 ? '1080p' : '720p',
                  color: Canopy.menu,
                  onTap: sending ? null : () => setState(() => s.height = s.height >= 1080 ? 720 : 1080),
                ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        _goesTo(sending),
        if (!screen)
          _AwayRow(model: widget.model, code: link?.url.pathSegments.lastOrNull ?? '', sending: sending, back: s.back),
        ValueListenableBuilder<double?>(
          valueListenable: s.level,
          builder: (context, level, _) => level == null || !s.mic || !sending
              ? const SizedBox.shrink()
              : Padding(
                  padding: const EdgeInsets.only(top: 10),
                  child: SoundMeter(
                    label: screen ? t('Phone Sound') : t('Mic'),
                    icon: screen ? Icons.volume_up_rounded : Icons.mic_rounded,
                    mutedIcon: screen ? Icons.volume_off_rounded : Icons.mic_off_rounded,
                    level: level,
                    muted: s.muted,
                    onTap: s.canMute ? () => s.mute(!s.muted) : null,
                  ),
                ),
        ),
        const SizedBox(height: 10),
        Text(
          screen && s.phoneSound == false && sending && s.mic
              ? t("{0}\nPhone sound didn't start (it needs Android 10 or later).", [s.note])
              : s.paused
              ? t('Paused. Tap Resume when you are ready.')
              : s.state == Sending.live && s.note == t('Live in SprigCast') && time != null
              ? t('Live in SprigCast for {0}', [time])
              : s.note,
          textAlign: TextAlign.center,
          style: TextStyle(
            color: s.state == Sending.failed ? Canopy.warn : Canopy.muted,
            fontSize: 15,
            fontWeight: FontWeight.w700,
          ),
        ),
        if (screen &&
            s.phoneSound == true &&
            s.state == Sending.live &&
            Theme.of(context).platform != TargetPlatform.iOS)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              t('Phone speaker is muted while you share. Your volume comes back when you stop.'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.bright, fontSize: 15, fontWeight: FontWeight.w800),
            ),
          ),
        if (s.direct && s.state == Sending.live) ...[
          const SizedBox(height: 6),
          Text(
            t(
              'You can leave the app now. Your screen keeps going to SprigCast. Stop from the red bar, Control Center, or here.',
            ),
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.bright, fontSize: 15, fontWeight: FontWeight.w800),
          ),
        ],
        if (!sending && wifiHint != null) ...[
          const SizedBox(height: 6),
          Text(
            wifiHint!,
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.bright, fontSize: 14.5, fontWeight: FontWeight.w700),
          ),
        ],
        const SizedBox(height: 8),
        if (screen) ...[
          const SizedBox(height: 8),
          Text(
            Theme.of(context).platform == TargetPlatform.iOS
                // (said "comes in a later build" before every share: only an older SprigCast without the direct
                // share really goes without sound)
                ? (s.direct || !sending
                      ? t(
                          "Your iPhone's sound goes too. Hear it twice? Turn off Monitor for this leaf in SprigCast. Apple Music can't be shared.",
                        )
                      : t(
                          'Update SprigCast on your PC to send your phone sound too. Stop any time from the red sign at the top of your iPhone.',
                        ))
                : t(
                    "The phone's sound goes to SprigCast and the phone stays quiet (Android 10 or later). Android shows a notification while you share.",
                  ),
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.muted, fontSize: 13.5),
          ),
          if (widget.bubble != null) ...[const SizedBox(height: 8), BubbleRow(feed: widget.bubble!)],
        ],
      ],
    );
  }

  /// Which leaf this tab sends to, by name, with Change beside it.
  Widget _goesTo(bool sending) {
    final m = widget.model;
    final code = link?.url.pathSegments.lastOrNull ?? '';
    final name = m.leafNames[code] ?? '', bloom = m.leafBlooms[code] ?? '';
    return Section(
      child: Row(
        children: [
          Icon(Icons.eco_rounded, color: Canopy.accent, size: 24),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  name.isEmpty
                      ? t('Goes to SprigCast')
                      : t('Goes to {0}', [name.replaceAll('-', '\u2011')]), // "Wi-Fi" never splits at its hyphen
                  key: const Key('goesTo'),
                  style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w800),
                ),
                if (bloom.isNotEmpty)
                  Text(
                    t('In {0}', [bloom]),
                    style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w600),
                  ),
              ],
            ),
          ),
          TextButton(
            key: const Key('changeLeaf'),
            onPressed: sending ? null : _forget, // Stop first: changing ends the share
            child: Text(
              t('Change'),
              style: TextStyle(color: sending ? Canopy.muted : Canopy.bright, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
  }

  bool adding = false;

  /// No leaf in the garden yet: SprigCast makes one in the bloom on air (phone.addLeaf) and this tab links to it.
  Future<void> _addLeaf() async {
    setState(() {
      adding = true;
      note = null;
    });
    try {
      final got = await widget.model.client.ask('phone.addLeaf', {'kind': screen ? 'screen' : 'camera'});
      PhoneLog.add('share: SprigCast added a ${screen ? 'screen' : 'camera'} leaf for this phone');
      final code = '${got['code'] ?? ''}', bloom = '${got['bloom'] ?? ''}';
      widget.model.leafNames[code] = '${got['name'] ?? ''}';
      widget.model.leafBlooms[code] = bloom;
      await _pickFromSprigCast(got);
      if (got['visible'] == false && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            duration: const Duration(seconds: 8),
            content: Text(
              t("Added to {0}, hidden because you're live. Show it in SprigCast when you're ready.", [bloom]),
            ),
          ),
        );
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => note = e.message);
    } finally {
      if (mounted) {
        setState(() {
          adding = false;
          listed = null; // it's in the list now, linked or not
        });
      }
    }
  }

  /// SprigCast's phone leaves for this tab. Newer PCs mark each leaf "kind": "camera" or "screen" (a Phone Screen
  /// leaf), so each tab lists only its own kind. Older PCs don't, so names and the other tab's leaf decide.
  bool kinds = false; // the PC marks leaves camera or screen (it has Phone Screen leaves)
  Future<Map<String, dynamic>>? listed;

  Future<Map<String, dynamic>> _leaves() async {
    final got = await widget.model.client.ask('phone.cameras');
    widget.model.readNames(got);
    widget.model.readAway(got).catchError((_) {});
    final all = ((got['cameras'] as List?) ?? const []).whereType<Map>().toList();
    if (all.any((c) => c.containsKey('kind'))) {
      if (!kinds && mounted) setState(() => kinds = true);
      final want = screen ? 'screen' : 'camera';
      return {...got, 'cameras': all.where((c) => (c['kind'] == 'screen' ? 'screen' : 'camera') == want).toList()};
    }
    // Older PCs: a leaf named for the screen, or the one the Screen tab sends to, is a screen leaf; the rest are
    // cameras. Each tab lists only its own, so Phone Screen never shows under Camera.
    bool named(Map c) => '${c['name']}'.toLowerCase().contains('screen');
    final other = (await CameraKeeper(screen ? 'camera' : 'screen').load())?.url;
    bool usedByOther(Map c) {
      if (other == null) return false;
      final u = Uri.tryParse('${c['url']}');
      return u != null && u.host == other.host && u.port == other.port && u.path == other.path;
    }

    final mine = all.where((c) => !usedByOther(c) && (screen ? true : !named(c))).toList();
    if (screen) mine.sort((a, b) => (named(b) ? 1 : 0) - (named(a) ? 1 : 0));
    return {...got, 'cameras': mine};
  }

  /// The garden has no leaf for this phone: one button that adds it (newer SprigCast), else the steps on the PC.
  Widget _noLeaf() {
    final m = widget.model;
    final canAdd = m.features.contains('phone.addLeaf');
    // (an older SprigCast without Phone Screen leaves uses a Phone Camera leaf with that name)
    final hasScreens = kinds || canAdd || m.features.contains('phone.thumb');
    final leaf = !screen ? t('Phone Camera') : (hasScreens ? t('Phone Screen (Wi-Fi)') : t('Phone Camera'));
    final again = CanopyButton.job(
      Canopy.apply,
      label: t('Look Again'),
      icon: Icons.refresh_rounded,
      onTap: () => setState(() => listed = null),
    );
    return Section(
      title: canAdd
          ? (screen ? t('Show This Screen In SprigCast') : t('Use This Phone As A Camera'))
          : (screen ? t('Add Your Phone Screen First') : t('Add Your Phone Camera First')),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: canAdd
            ? [
                Text(
                  t('SprigCast adds it to the bloom you have on now. You can move it on your PC after.'),
                  style: TextStyle(color: Canopy.text, fontSize: 16, fontWeight: FontWeight.w600, height: 1.35),
                ),
                const SizedBox(height: 12),
                CanopyButton.job(
                  Canopy.save,
                  key: const Key('addLeaf'),
                  label: adding ? t('Adding…') : (screen ? t('Add My Screen') : t('Add My Camera')),
                  icon: Icons.add_rounded,
                  big: true,
                  onTap: adding ? null : _addLeaf,
                ),
              ]
            : [
                _Step(1, t('On your PC, open Build in SprigCast and click a sprig.')),
                _Step(2, t('Click + Add, then {0}.', [leaf])),
                if (screen && leaf == t('Phone Camera')) ...[
                  _Step(3, t('Name it Phone Screen.')),
                  _Step(4, t('Come back here and tap Look Again.')),
                ] else
                  _Step(3, t('Come back here and tap Look Again.')),
                const SizedBox(height: 2),
                again,
              ],
      ),
    );
  }

  Widget _connect() {
    final m = widget.model;
    final fromList = m.features.contains('phone.cameras') && m.link == Link.connected;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 20),
      children: [
        // the old link stopped working (SprigCast reset, leaf deleted): say why it's asking again
        if (slot.lostNote != null) ...[
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: Canopy.section,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: Canopy.warn, width: 1.5),
            ),
            child: Text(
              slot.lostNote!,
              style: TextStyle(color: Canopy.bright, fontSize: 15, fontWeight: FontWeight.w700, height: 1.3),
            ),
          ),
          const SizedBox(height: 12),
        ],
        if (fromList)
          FutureBuilder<Map<String, dynamic>>(
            future: listed ??= _leaves(),
            builder: (context, snap) {
              final looking = snap.connectionState != ConnectionState.done;
              final cameras = ((snap.data?['cameras'] as List?) ?? const []).whereType<Map>().toList();
              if (!looking && cameras.isEmpty) return _noLeaf();
              return Section(
                title: screen ? t('Send Your Screen To') : t('Send Your Camera To'),
                actions: [
                  ToolTile(
                    color: Canopy.apply.fill,
                    icon: Icons.refresh_rounded,
                    tip: t('Look Again'),
                    onTap: looking ? null : () => setState(() => listed = null),
                  ),
                ],
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (looking)
                      Text(t('Looking…'), style: TextStyle(color: Canopy.muted))
                    else
                      for (final (i, c) in cameras.indexed)
                        Padding(
                          padding: EdgeInsets.only(top: i == 0 ? 0 : 8),
                          child: _LeafRow(
                            model: widget.model,
                            code: '${c['code'] ?? ''}',
                            bloom: '${c['bloom'] ?? ''}',
                            name: '${c['name']}',
                            screen: c['kind'] == 'screen' || (c['kind'] == null && screen),
                            onTap: () => _pickFromSprigCast(c.cast<String, dynamic>()),
                          ),
                        ),
                  ],
                ),
              );
            },
          )
        else
          Section(
            title: t('Scan The Leaf'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  screen
                      ? t('In SprigCast, double-click your Phone Screen leaf. Its pop-up shows the code.')
                      : t('In SprigCast, double-click your Phone Camera leaf. Its pop-up shows the code.'),
                  style: TextStyle(color: Canopy.text, fontSize: 15, fontWeight: FontWeight.w600, height: 1.35),
                ),
                const SizedBox(height: 12),
                CanopyButton(label: scanned == null ? t('Scan Its QR Code') : t('Scanned. Scan Again?'), onTap: _scan),
                if (scanned != null) ...[
                  const SizedBox(height: 10),
                  TextField(
                    controller: pin,
                    keyboardType: TextInputType.number,
                    maxLength: 6,
                    inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                    style: TextStyle(color: Canopy.bright, fontSize: 19, fontWeight: FontWeight.w800),
                    decoration: InputDecoration(
                      hintText: t('6-digit code'),
                      counterText: '',
                      filled: true,
                      fillColor: Canopy.chrome,
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(12),
                        borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
                      ),
                    ),
                  ),
                  const SizedBox(height: 10),
                  CanopyButton.job(Canopy.save, label: t('Connect'), onTap: _pair),
                ],
              ],
            ),
          ),
        if (note != null) ...[
          const SizedBox(height: 10),
          Text(
            note!,
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.warn, fontSize: 15),
          ),
        ],
      ],
    );
  }
}

/// One numbered step of a short how-to.
class _Step extends StatelessWidget {
  const _Step(this.number, this.words);
  final int number;
  final String words;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 10),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 26,
          height: 26,
          alignment: Alignment.center,
          decoration: BoxDecoration(color: Canopy.button, shape: BoxShape.circle),
          child: Text(
            '$number',
            style: TextStyle(color: Canopy.bright, fontSize: 14, fontWeight: FontWeight.w800),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(
              words,
              style: TextStyle(color: Canopy.text, fontSize: 16, fontWeight: FontWeight.w600, height: 1.3),
            ),
          ),
        ),
      ],
    ),
  );
}

/// V1's list row for a leaf: its kind tile (teal, the camera job colour), the name, and a chevron.
/// A phone leaf to pick (Petal companion-ui-2 camera): its picture as it is now on the PC, name, the bloom it's in,
/// and a pink On Air tally while that bloom is live.
class _LeafRow extends StatelessWidget {
  const _LeafRow({
    required this.model,
    required this.code,
    required this.bloom,
    required this.name,
    required this.screen,
    required this.onTap,
  });
  final CompanionModel model;
  final String code, bloom, name;
  final bool screen;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final tight = MediaQuery.sizeOf(context).width < 360;
    final onAir = model.onAir[code] == true;
    final w = screen ? (tight ? 22.0 : 30.0) : (tight ? 58.0 : 84.0);
    final h = screen ? (tight ? 38.0 : 52.0) : (tight ? 34.0 : 48.0);
    return Material(
      color: Canopy.button,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 9),
          child: Row(
            children: [
              SizedBox(
                width: tight ? 58 : 84,
                height: h,
                child: Center(
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(7),
                    child: SizedBox(
                      width: w,
                      height: h,
                      child: FutureBuilder<Uint8List?>(
                        future: model.thumb(code, maxSide: 160),
                        initialData: model.cachedThumb(code),
                        builder: (context, snap) {
                          final jpeg = snap.data;
                          if (jpeg != null) return Image.memory(jpeg, fit: BoxFit.cover, gaplessPlayback: true);
                          // no picture yet (older PC, or the leaf isn't drawing): the kind's icon on dark
                          return ColoredBox(
                            color: const Color(0xFF0B0F0D),
                            child: Icon(
                              screen ? Icons.smartphone_rounded : Icons.videocam_rounded,
                              color: Canopy.camera,
                              size: tight ? 18 : 22,
                            ),
                          );
                        },
                      ),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      name.replaceAll('-', '\u2011'), // "Wi-Fi" never splits at its hyphen
                      style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w700),
                    ),
                    if (onAir || bloom.isNotEmpty)
                      Padding(
                        padding: const EdgeInsets.only(top: 3),
                        child: Row(
                          children: [
                            if (onAir) ...[
                              OnAirPill(label: t('On Air'), filled: true, small: true),
                              SizedBox(width: 6),
                            ],
                            if (bloom.isNotEmpty)
                              Flexible(
                                child: Text(
                                  t('In {0}', [bloom]),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w600),
                                ),
                              ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
              Icon(Icons.chevron_right_rounded, color: Canopy.text),
            ],
          ),
        ),
      ),
    );
  }
}

/// Camera From Anywhere's state in words.
String awayWords(String state) => switch (state) {
  'off' => t('Off. Turn it on to send this camera when you are away from home Wi-Fi.'),
  'connecting' => t('Getting ready…'),
  'watching' => t('Ready. Off home Wi-Fi, tap Send From Anywhere here.'),
  'in use' => t('In use now.'),
  'no internet' => t("SprigCast can't reach the internet. It keeps trying."),
  'taken over' => t('Another SprigCast is listening for this phone.'),
  'pair again' => t('This stopped working. Turn it off and on again here at home.'),
  _ => '',
};

/// Camera From Anywhere for this leaf (lib/guest/away.dart). At home: the switch, with what SprigCast's side is doing.
/// Away from home Wi-Fi with the switch on: one button that sends this camera through its private guest room.
class _AwayRow extends StatelessWidget {
  const _AwayRow({required this.model, required this.code, required this.sending, required this.back});
  final CompanionModel model;
  final String code;
  final bool sending, back;

  static String stateWords(String state) => awayWords(state);

  @override
  Widget build(BuildContext context) {
    if (code.isEmpty) return const SizedBox.shrink();
    final home = model.link == Link.connected;
    if (home && model.canAway) {
      final a = model.away[code] ?? (on: false, state: 'off');
      final words = stateWords(a.state);
      return Padding(
        padding: const EdgeInsets.only(top: 10),
        child: Section(
          child: Material(
            color: Colors.transparent,
            child: InkWell(
              key: const Key('awaySwitch'),
              borderRadius: BorderRadius.circular(14),
              onTap: () => model.setAway(code, !a.on).catchError((_) {}),
              child: Row(
                children: [
                  Icon(Icons.public_rounded, color: Canopy.camera, size: 26),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          t('Camera From Anywhere'),
                          style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w800),
                        ),
                        if (words.isNotEmpty)
                          Text(
                            words,
                            key: const Key('awayState'),
                            style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w600),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  CanopyToggle(value: a.on),
                ],
              ),
            ),
          ),
        ),
      );
    }
    // not paired any more (or a pairing that never finished): nothing to send to
    if (home || sending || model.link == Link.unpaired || model.link == Link.codeExpired) {
      return const SizedBox.shrink();
    }
    return FutureBuilder<AwayRoom?>(
      future: model.awayKeeper.room(code),
      builder: (context, snap) {
        final room = snap.data;
        if (room == null) return const SizedBox.shrink();
        if (model.link == Link.connecting && model.client.why == Why.closed) return const SizedBox.shrink(); // home
        // home, but SprigCast isn't open: sending from anywhere can't work either, so say what does (user 2026-12-22)
        if (model.pcClosed) {
          return Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Section(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    t('Open SprigCast on your PC to send this camera.'),
                    key: const Key('awayOpenPc'),
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Canopy.bright, fontSize: 15, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 10),
                  CanopyButton(
                    key: const Key('awayNotHome'),
                    label: t("I'm Not Home"),
                    icon: Icons.public_rounded,
                    onTap: model.sayNotHome,
                  ),
                ],
              ),
            ),
          );
        }
        return Padding(
          padding: const EdgeInsets.only(top: 10),
          child: Section(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  t("You're away from home Wi-Fi. Send this camera to SprigCast from anywhere."),
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Canopy.bright, fontSize: 15, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 10),
                CanopyButton.job(
                  Canopy.save,
                  key: const Key('awaySend'),
                  label: t('Send From Anywhere'),
                  icon: Icons.public_rounded,
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute(
                      builder: (_) => GuestScreen(
                        room: room.room,
                        pass: room.pass,
                        leaf: room.leaf.isEmpty ? null : room.leaf,
                        back: back,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

/// "0:42", "12:05", "1:02:05": how long a share has been live.
String shareTime(Duration d) {
  final h = d.inHours, m = d.inMinutes % 60, sec = (d.inSeconds % 60).toString().padLeft(2, '0');
  return h > 0 ? '$h:${m.toString().padLeft(2, '0')}:$sec' : '$m:$sec';
}
