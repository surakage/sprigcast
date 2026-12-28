// Camera and Screen: the phone's camera (and mic), or its screen, into a Phone Camera leaf in SprigCast. Connect the
// leaf once (picked from SprigCast's list when it offers one, else by its QR code and 6-digit code), then start.
// Camera and Screen each keep their own leaf, so both can go at once to two leaves.
import 'dart:async';
import 'dart:math' show max;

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
import '../feel.dart';
import '../guest/away.dart';
import 'scanner_error.dart';
import 'chat_bubble.dart';
import 'guest_screen.dart';
import 'home.dart' show Shape;
import 'kit.dart';
import 'action_disc.dart';
import 'raised.dart';
import 'theme.dart';
import '../log.dart';
import '../i18n.dart';

class CameraTab extends StatefulWidget {
  const CameraTab({super.key, required this.model, this.screen = false, this.keeper, this.bubble, this.modes});
  final CompanionModel model;

  /// The Camera / Screen pick, shown under the picture like a camera app's modes.
  final Widget? modes;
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
    widget.model.addListener(_airMoved);
    _checkWifi();
    WidgetsBinding.instance.addPostFrameCallback((_) => _checkLeaf());
  }

  /// Whether the garden open in SprigCast has this phone's leaf: null, not known (an older PC, not linked, or not
  /// asked yet). SprigCast only runs its phone page while the open garden has a phone leaf, so with another garden open
  /// Start can't reach it (Hawthorn, 2026-12-26: "SprigCast didn't answer" with "SlothBloom 24-7 (Mac)" open).
  bool? leafHere;

  /// How many leaves of this tab's kind the open garden has: one could be picked instead.
  int otherLeaves = 0;
  bool _checking = false, _asked = false;

  /// Asks SprigCast for its phone leaves, when the tab opens and when a share fails. The kept link stays either way,
  /// so opening the other garden again makes it work again.
  Future<void> _checkLeaf() async {
    final m = widget.model, code = link?.url.pathSegments.lastOrNull ?? '';
    if (_checking || code.isEmpty || !(m.features.contains('phone.cameras') && m.link == Link.connected)) return;
    _checking = _asked = true;
    try {
      final cameras = ((await _leaves())['cameras'] as List).whereType<Map>();
      if (!mounted) return;
      final here = cameras.any((c) => '${c['code'] ?? ''}' == code);
      if (here != leafHere || cameras.length != otherLeaves) {
        setState(() {
          leafHere = here;
          otherLeaves = cameras.length;
        });
      }
      if (!here) PhoneLog.add('share: the open garden has no leaf for this phone (${cameras.length} others)');
    } on ApiError catch (_) {
      // (not known: Start says what happens)
    } finally {
      _checking = false;
    }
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
    widget.model.removeListener(_airMoved);
    _clock?.cancel();
    pin.dispose();
    super.dispose();
  }

  void _use(CameraLink l) {
    leafHere = null;
    slot.use(l);
    unawaited(_checkLeaf());
  }

  Sending? _was;

  void _changed() {
    final now = sender?.state;
    if (now == Sending.failed && _was != Sending.failed) unawaited(_checkLeaf());
    if (now != null && now != Sending.off && now != Sending.failed) leafHere = null; // it reached SprigCast after all
    _was = now;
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
    if (mounted) setState(() => scanned = null);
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
      PhoneLog.add('share: linked to the leaf in "${camera['bloom'] ?? ''}"');
      await keeper.save(l);
      _use(l);
    } on ApiError catch (e) {
      if (mounted) setState(() => note = e.message);
    }
  }

  Future<void> _scan() async {
    var got = false; // the camera sees the code several times: only the first one closes the scanner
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
              if (raw == null || got) return;
              got = true;
              Navigator.pop(context, raw);
            },
          ),
        ),
      ),
    );
    if (text == null || !mounted) return;
    final l = CameraLink.fromQr(text);
    setState(() {
      scanned = l;
      note = l == null ? t("That isn't a Phone Camera sprig's code.") : t('Now type the 6-digit code under it.');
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
      if (mounted) setState(() => note = e.message);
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
    final pcHere = widget.model.link == Link.connected;
    // linked to SprigCast after the tab opened: ask once now
    if (pcHere && !_asked && !_checking) WidgetsBinding.instance.addPostFrameCallback((_) => _checkLeaf());
    return LayoutBuilder(
      builder: (context, box) {
        // sideways (a Flip's cover screen is as short but too narrow for side by side)
        final flat = box.maxHeight < 420 && box.maxWidth >= 480;
        final finder = _finder(s, sending, time);
        final controls = Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ?widget.modes,
            SizedBox(height: small(context) ? 6 : 14),
            _controls(s, sending),
            SizedBox(height: small(context) ? 8 : 12),
            Text(
              _said(s, sending, time),
              key: const Key('shareNote'),
              textAlign: TextAlign.center,
              maxLines: 3,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: s.state == Sending.failed || !sending && leafHere == false || _offAir != null
                    ? Canopy.warn
                    : Canopy.text,
                fontSize: 14.5,
                fontWeight: FontWeight.w800,
              ),
            ),
            if (!sending && leafHere == false) ?_leafFix(),
            // (a warning with no button under it keeps the same room above the bottom edge)
            if (_offAir != null && !(!sending && leafHere == false)) SizedBox(height: small(context) ? 6 : 10),
            if (!screen && !pcHere)
              _AwayRow(
                model: widget.model,
                code: link?.url.pathSegments.lastOrNull ?? '',
                sending: sending,
                back: s.back,
              ),
          ],
        );
        if (flat) {
          return Padding(
            padding: const EdgeInsets.all(8),
            child: Row(
              children: [
                Expanded(child: finder),
                const SizedBox(width: 10),
                SizedBox(
                  width: 236,
                  child: Center(child: SingleChildScrollView(child: controls)),
                ),
              ],
            ),
          );
        }
        return Column(
          children: [
            Expanded(
              child: Padding(padding: const EdgeInsets.fromLTRB(10, 8, 10, 0), child: finder),
            ),
            Padding(
              padding: EdgeInsets.fromLTRB(14, small(context) ? 8 : 14, 14, small(context) ? 8 : 16),
              child: ConstrainedBox(
                constraints: BoxConstraints(maxHeight: box.maxHeight * 0.55, maxWidth: 560),
                child: SingleChildScrollView(child: controls),
              ),
            ),
          ],
        );
      },
    );
  }

  /// One line under the button: what a tap does, or how the share is going.
  String _said(CameraSender s, bool sending, String? time) {
    if (!sending && leafHere == false) {
      return otherLeaves > 0
          ? t("This phone's sprig isn't in the garden open in SprigCast.")
          : screen
          ? t('The garden open in SprigCast has no Phone Screen sprig.')
          : t('The garden open in SprigCast has no Phone Camera sprig.');
    }
    final off = _offAir;
    if (off != null && !sending && s.state != Sending.failed) return t("{0} isn't on air right now.", [off]);
    if (off != null && s.state == Sending.live && !s.paused && !(screen && s.phoneSound == false && s.mic)) {
      return t("Sending to {0}, which isn't on air.", [off]);
    }
    return !sending && s.state != Sending.failed
        ? t('Tap To Send To Your PC')
        : screen && s.phoneSound == false && sending && s.mic
        ? t("{0}\nPhone sound didn't start (it needs Android 10 or later).", [s.note])
        : s.paused
        ? t('Paused. Tap Resume when you are ready.')
        : s.direct && s.state == Sending.live
        ? t('You can leave the app now. Your screen keeps going to SprigCast.')
        : s.state == Sending.live && s.note == t('Live in SprigCast') && time != null
        ? t('Live in SprigCast for {0}', [time])
        : s.note;
  }

  /// The big picture, like a camera app's: where it goes at the top left, its settings at the top right.
  Widget _finder(CameraSender s, bool sending, String? time) => Container(
    clipBehavior: Clip.antiAlias,
    foregroundDecoration: BoxDecoration(
      borderRadius: BorderRadius.circular(22),
      border: Border.all(color: Canopy.sectionEdge),
    ),
    decoration: BoxDecoration(color: const Color(0xFF16211C), borderRadius: BorderRadius.circular(22)),
    child: Stack(
      children: [
        Positioned.fill(
          child: screen || !sending
              ? _still(s, sending)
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
              : RTCVideoView(s.preview, mirror: !s.back, objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover),
        ),
        if (s.paused)
          Positioned.fill(
            child: ColoredBox(
              color: Canopy.lens.withValues(alpha: 0.86),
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
        Positioned(
          left: 12,
          right: 12,
          top: 12,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    _goesTo(sending),
                    if (s.state == Sending.live) ...[
                      const SizedBox(height: 8),
                      // PAUSED while Privacy Pause holds it; else ON AIR while a live/recorded bloom shows this leaf
                      // (Root's tally), else IN SPRIGCAST
                      OnAirPill(
                        label:
                            '${s.paused ? t('PAUSED') : (widget.model.slotOnAir(slot) ? t('ON AIR') : t('IN SPRIGCAST'))}${time == null ? '' : ' · $time'}',
                        filled: !s.paused,
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(width: 8),
              _Round(
                key: const Key('shareOptions'),
                icon: Icons.tune_rounded,
                tip: t('Share Settings'),
                onTap: () => _options(s),
              ),
              if (sending && s.canPause) ...[
                const SizedBox(width: 8),
                // Privacy Pause: one tap hides the phone from SprigCast without ending the share
                _Round(
                  key: const Key('sharePause'),
                  icon: s.paused ? Icons.play_arrow_rounded : Icons.pause_rounded,
                  tip: s.paused ? t('Resume') : t('Pause'),
                  color: s.paused ? Canopy.save.fill : Canopy.standBy,
                  onTap: () => s.pause(!s.paused),
                ),
              ],
            ],
          ),
        ),
        Positioned(
          left: 12,
          right: 12,
          bottom: 12,
          child: ValueListenableBuilder<double?>(
            valueListenable: s.level,
            builder: (context, level, _) => level == null || !s.mic || !sending
                ? const SizedBox.shrink()
                : SoundMeter(
                    label: screen ? t('Phone Sound') : t('Mic'),
                    icon: screen ? Icons.volume_up_rounded : Icons.mic_rounded,
                    mutedIcon: screen ? Icons.volume_off_rounded : Icons.mic_off_rounded,
                    level: level,
                    muted: s.muted,
                    onTap: s.canMute ? () => s.mute(!s.muted) : null,
                  ),
          ),
        ),
      ],
    ),
  );

  /// Before the camera opens (it stays off until you send), and for the whole time a screen goes out.
  Widget _still(CameraSender s, bool sending) {
    const ink = Color(0xFFCFE3D8);
    final apple = Theme.of(context).platform == TargetPlatform.iOS;
    final words = !screen
        ? (wifiHint ?? t('The camera turns on when you send.'))
        : !sending
        ? (wifiHint ?? t('Viewers see everything on your screen.'))
        : s.phoneSound == true && !apple
        ? t('Phone speaker is muted while you share. Your volume comes back when you stop.')
        : null;
    return Center(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 54, 24, 14),
        child: FittedBox(
          fit: BoxFit.scaleDown,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 300),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                // a Flip's cover screen has room for the words only
                if (!Shape.of(MediaQuery.of(context)).short) ...[
                  Image.asset('assets/pip/${sending ? 'live' : 'idle'}.png', height: 150),
                  const SizedBox(height: 12),
                ],
                Text(
                  screen
                      ? (sending ? t('Your screen is going to SprigCast') : t('Your phone screen'))
                      : s.back
                      ? t('Back camera')
                      : t('Front camera'),
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w800),
                ),
                if (words != null) ...[
                  const SizedBox(height: 4),
                  Text(
                    words,
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: ink, fontSize: 14.5, fontWeight: FontWeight.w700, height: 1.35),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _tapSound(CameraSender s) async {
    final why = await s.tapSound();
    if (why == null || !mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(why)));
  }

  /// Mic, the big send button, and Flip (or Pop-ups for a screen).
  Widget _controls(CameraSender s, bool sending) {
    final tight = small(context);
    final side = tight ? 50.0 : 58.0;
    final sound = s.soundOn;
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceEvenly,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (!screen || !s.iPhone)
          ActionDisc(
            key: const Key('shareMic'),
            color: Canopy.button,
            icon: screen
                ? (sound ? Icons.volume_up_rounded : Icons.volume_off_rounded)
                : (sound ? Icons.mic_rounded : Icons.mic_off_rounded),
            // Muted (the word on the sound meter above) while it could be heard again; Off when it isn't sent at all
            label: screen
                ? (sound ? t('Sound On') : (s.muted ? t('Sound Muted') : t('Sound Off')))
                : (sound ? t('Mic On') : (s.muted ? t('Mic Muted') : t('Mic Off'))),
            ring: sound ? null : Canopy.remove.fill,
            iconColor: sound ? Canopy.accent : Canopy.bad,
            size: side,
            // before a share: picks the sound for it. While sharing: mutes and unmutes, like the sound meter
            onTap: sending ? () => _tapSound(s) : () => setState(() => s.mic = !s.mic),
          )
        else
          SizedBox(width: side),
        Semantics(
          button: true,
          label: sending
              ? t('Stop')
              : s.state == Sending.failed
              ? t('Again') // after a share that ended on its own: one tap starts it again
              : screen
              ? t('Share')
              : t('Start'),
          excludeSemantics: true,
          child: GestureDetector(
            key: const Key('shareGo'),
            onTap: () {
              Buzz.mediumImpact();
              sending ? s.stop() : _go(s).catchError((_) {});
            },
            child: Container(
              width: tight ? 66 : 82,
              height: tight ? 66 : 82,
              padding: const EdgeInsets.all(5),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(color: Canopy.pickRing, width: 4),
              ),
              child: DecoratedBox(
                decoration: RaisedLook(sending ? Canopy.remove : Canopy.save),
                child: Icon(
                  sending
                      ? Icons.stop_rounded
                      : s.state == Sending.failed
                      ? Icons.replay_rounded
                      : Icons.play_arrow_rounded,
                  size: tight ? 30 : 38,
                  color: sending ? Canopy.remove.ink : Canopy.save.ink,
                ),
              ),
            ),
          ),
        ),
        if (!screen)
          ActionDisc(
            key: const Key('shareFlip'),
            icon: Icons.cameraswitch_rounded,
            label: t('Flip'), // (said "Back", which reads as go back; the picture says which camera it is)
            color: Canopy.button,
            iconColor: Canopy.bright,
            size: side,
            onTap: s.flip,
          )
        else if (!s.iPhone)
          ActionDisc(
            key: const Key('shareQuiet'),
            icon: slot.hidePopups ? Icons.notifications_off_rounded : Icons.notifications_rounded,
            label: slot.hidePopups ? t('Pop-ups Off') : t('Pop-ups On'),
            color: slot.hidePopups ? Canopy.apply.fill : Canopy.button,
            iconColor: slot.hidePopups ? Canopy.apply.ink : Canopy.bright,
            size: side,
            onTap: () => slot.setHidePopups(!slot.hidePopups),
          )
        else
          SizedBox(width: side),
      ],
    );
  }

  /// Everything set once in a while: sharpness, Camera From Anywhere, the chat bubble.
  Future<void> _options(CameraSender s) => showKitSheet<void>(
    context,
    (context) => ListenableBuilder(
      listenable: Listenable.merge([slot, widget.model]),
      builder: (context, _) {
        final sending = s.state != Sending.off && s.state != Sending.failed;
        final apple = Theme.of(context).platform == TargetPlatform.iOS;
        return KitSheet(
          title: t('Share Settings'),
          closeLabel: t('Done'),
          children: [
            Group(
              label: sending ? t('Picture · stop first to change it') : t('Picture'),
              keep: true,
              child: Picks<int>(
                key: const Key('shareQuality'),
                items: const [(720, '720p'), (1080, '1080p')],
                value: s.height >= 1080 ? 1080 : 720,
                onPick: sending
                    ? null
                    : (h) {
                        s.height = h;
                        _changed();
                        (context as Element).markNeedsBuild();
                      },
              ),
            ),
            if (!screen)
              _AwayRow(
                model: widget.model,
                code: link?.url.pathSegments.lastOrNull ?? '',
                sending: sending,
                back: s.back,
              ),
            if (screen && widget.bubble != null) BubbleRow(feed: widget.bubble!),
            if (screen)
              Text(
                apple
                    // only an older SprigCast without the direct share really goes without sound
                    ? (s.direct || !sending
                          ? t(
                              "Your iPhone's sound goes too. Hear it twice? Turn off Monitor for this sprig in SprigCast. Apple Music can't be shared.",
                            )
                          : t(
                              'Update SprigCast on your PC to send your phone sound too. Stop any time from the red sign at the top of your iPhone.',
                            ))
                    : t(
                        "The phone's sound goes to SprigCast and the phone stays quiet (Android 10 or later). Android shows a notification while you share.",
                      ),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w600, height: 1.35),
              ),
          ],
        );
      },
    ),
  );

  /// Where this tab sends to: the bloom its leaf sits in. A tap picks another.
  Widget _goesTo(bool sending) {
    final m = widget.model;
    final code = link?.url.pathSegments.lastOrNull ?? '';
    final name = m.leafNames[code] ?? '', bloom = m.leafBlooms[code] ?? '';
    final to = bloom.isNotEmpty ? bloom : name.replaceAll('-', '\u2011'); // "Wi-Fi" never splits at its hyphen
    return Material(
      color: const Color(0xB3000000),
      shape: const StadiumBorder(),
      child: InkWell(
        key: const Key('changeLeaf'),
        customBorder: const StadiumBorder(),
        onTap: sending ? null : _pickBloom, // Stop first: changing ends the share
        child: Padding(
          padding: const EdgeInsets.fromLTRB(10, 7, 12, 7),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.eco_rounded, color: Color(0xFF63DD96), size: 20),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  to.isEmpty ? t('Goes to SprigCast') : t('Goes to {0}', [to]),
                  key: const Key('goesTo'),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(color: Colors.white, fontSize: 14.5, fontWeight: FontWeight.w800),
                ),
              ),
              if (!sending) ...[
                const SizedBox(width: 4),
                const Icon(Icons.expand_more_rounded, color: Colors.white, size: 20),
              ],
            ],
          ),
        ),
      ),
    );
  }

  /// The bloom this tab's leaf sits in, when SprigCast says it isn't on air (in neither shape): what's sent there
  /// doesn't show (Hawthorn, 2026-12-26: a leaf added to "SprigCast Tour" said Live while nothing showed it). Null when
  /// it is on air, or isn't known.
  String? get _offAir {
    _airMoved();
    if (!_airFresh) return null;
    final code = link?.url.pathSegments.lastOrNull ?? '';
    final name = widget.model.leafBlooms[code] ?? '';
    if (name.isEmpty) return null;
    final bloom = widget.model.blooms.where((b) => b.name == name).firstOrNull;
    return bloom != null && bloom.onAir.isEmpty ? name : null;
  }

  String? _air;
  bool _airFresh = false;

  /// The blooms on air changed since SprigCast last said where the leaf is: ask again, and warn about nothing until
  /// it answers (a leaf in two blooms is listed under the one on air: Hawthorn, 2026-12-26).
  void _airMoved() {
    final air = [
      for (final b in widget.model.blooms)
        if (b.onAir.isNotEmpty) b.name,
    ].join('\n');
    if (air == _air) return;
    _air = air;
    _airFresh = false;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_readWhere());
    });
  }

  /// Asks SprigCast where the leaf is now (phone.cameras names its bloom, one on air first).
  Future<void> _readWhere() async {
    final asked = _air;
    final m = widget.model;
    if (m.features.contains('phone.cameras') && m.link == Link.connected && link != null) {
      try {
        await _leaves();
      } on ApiError catch (_) {
        return; // (not known: no warning)
      }
    }
    if (mounted && asked == _air) setState(() => _airFresh = true);
  }

  /// Start with no leaf for this phone in the open garden: look once more (it may be open again), and only start
  /// when it's there, instead of three tries that can't reach SprigCast.
  Future<void> _go(CameraSender s) async {
    if (leafHere == false) {
      await _checkLeaf();
      if (leafHere == false) {
        PhoneLog.add('share: Start held, the open garden has no leaf for this phone');
        return;
      }
    }
    await s.start();
  }

  /// The open garden has no leaf for this phone: pick one of its leaves, or have SprigCast add one.
  Widget? _leafFix() {
    final canAdd = widget.model.features.contains('phone.addLeaf');
    if (otherLeaves == 0 && !canAdd) return null;
    return Padding(
      padding: EdgeInsets.only(top: small(context) ? 6 : 10),
      child: Center(
        child: SmallButton(
          key: const Key('leafFix'),
          label: otherLeaves > 0
              ? t('Pick A Sprig')
              : adding
              ? t('Adding…')
              : (screen ? t('Add My Screen') : t('Add My Camera')),
          icon: otherLeaves > 0 ? Icons.eco_rounded : Icons.add_rounded,
          job: Canopy.save,
          onTap: adding ? null : (otherLeaves > 0 ? _pickBloom : () => _addLeaf()),
        ),
      ),
    );
  }

  /// Goes To: the phone leaves there are, and the blooms that have none yet (SprigCast adds one there).
  Future<void> _pickBloom() async {
    final m = widget.model;
    if (!(m.features.contains('phone.cameras') && m.link == Link.connected)) return _forget();
    listed = _leaves();
    final now = link?.url.pathSegments.lastOrNull ?? '';
    await showKitSheet<void>(
      context,
      (sheet) => FutureBuilder<Map<String, dynamic>>(
        future: listed,
        builder: (sheet, snap) {
          final leaves = ((snap.data?['cameras'] as List?) ?? const []).whereType<Map>().toList();
          final has = {for (final c in leaves) '${c['bloom'] ?? ''}'};
          final others = m.features.contains('phone.addLeaf')
              ? [
                  for (final b in m.blooms)
                    if (!has.contains(b.name)) b,
                ]
              : const <Bloom>[];
          return KitSheet(
            title: t('Goes To'),
            sub: t('Your phone shows up as a sprig in this bloom.'),
            closeLabel: t('Done'),
            children: [
              if (snap.connectionState != ConnectionState.done)
                Text(
                  t('Looking…'),
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
                )
              else if (snap.hasError)
                Text(
                  '${snap.error}',
                  style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700),
                )
              else ...[
                if (leaves.isNotEmpty)
                  ListCard(
                    children: [
                      for (final c in leaves)
                        KitRow(
                          key: Key('to-${c['code']}'),
                          leading: const KitTile(Icons.eco_rounded, Canopy.camera, size: 34),
                          title: '${c['bloom'] ?? ''}'.isEmpty ? '${c['name']}' : '${c['bloom']}',
                          sub: '${c['bloom'] ?? ''}'.isEmpty ? t('Not in a bloom yet') : '${c['name']}',
                          keepSub: true,
                          trailing: '${c['code']}' == now
                              ? Icon(Icons.check_rounded, color: Canopy.accent)
                              : const SizedBox.shrink(),
                          onTap: () {
                            Buzz.selectionClick();
                            Navigator.pop(sheet);
                            _pickFromSprigCast(c.cast<String, dynamic>());
                          },
                        ),
                    ],
                  ),
                if (others.isNotEmpty)
                  Group(
                    label: t('Add It To Another Bloom'),
                    keep: true,
                    child: ListCard(
                      children: [
                        for (final b in others)
                          KitRow(
                            key: Key('addTo-${b.id}'),
                            title: b.name,
                            trailing: Icon(Icons.add_circle_rounded, color: Canopy.add),
                            onTap: () {
                              Buzz.selectionClick();
                              Navigator.pop(sheet);
                              _addLeaf(b.id);
                            },
                          ),
                      ],
                    ),
                  ),
              ],
            ],
          );
        },
      ),
    );
  }

  bool adding = false;

  /// No leaf in the garden yet: SprigCast makes one in the bloom on air (phone.addLeaf) and this tab links to it.
  Future<void> _addLeaf([String? to]) async {
    setState(() {
      adding = true;
      note = null;
    });
    try {
      final got = await widget.model.client.ask('phone.addLeaf', {'kind': screen ? 'screen' : 'camera', 'bloom': ?to});
      final code = '${got['code'] ?? ''}', bloom = '${got['bloom'] ?? ''}';
      PhoneLog.add('share: SprigCast added a ${screen ? 'screen' : 'camera'} leaf for this phone in "$bloom"');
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
  bool auto = false; // the only leaf was picked by itself, once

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

  /// The PC didn't answer: say so and offer another look. Never "add a leaf": it may have one already.
  Widget _unread(Object why) => Group(
    keep: true,
    label: t("Your PC Didn't Answer"),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          t('{0} Look again in a moment.', [why]),
          style: TextStyle(color: Canopy.text, fontSize: 16, fontWeight: FontWeight.w600, height: 1.35),
        ),
        const SizedBox(height: 12),
        CanopyButton.job(
          Canopy.apply,
          key: const Key('lookAgain'),
          label: t('Look Again'),
          icon: Icons.refresh_rounded,
          onTap: () => setState(() => listed = null),
        ),
      ],
    ),
  );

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
    return Group(
      keep: true,
      label: canAdd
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
                  onTap: adding ? null : () => _addLeaf(),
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
    return EvenPage(
      spread: MainAxisAlignment.center,
      bottom: widget.modes,
      children: [
        Image.asset('assets/pip/idle.png', height: small(context) ? 90 : 170),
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
              if (!looking && snap.hasError) return _unread(snap.error!);
              if (!looking && cameras.isEmpty) return _noLeaf();
              if (!looking && cameras.length == 1 && !auto && slot.lostNote == null) {
                // one place it can go: nothing to pick, so straight to the picture
                auto = true;
                final only = cameras.single.cast<String, dynamic>();
                WidgetsBinding.instance.addPostFrameCallback((_) {
                  if (mounted) _pickFromSprigCast(only);
                });
              }
              return Group(
                keep: true,
                rows: !looking,
                label: screen ? t('Send Your Screen To') : t('Send Your Camera To'),
                trailing: ToolTile(
                  color: Canopy.apply.fill,
                  icon: Icons.refresh_rounded,
                  tip: t('Look Again'),
                  onTap: looking ? null : () => setState(() => listed = null),
                ),
                child: looking
                    ? Text(t('Looking…'), style: TextStyle(color: Canopy.muted))
                    : ListCard(
                        children: [
                          for (final c in cameras)
                            _LeafRow(
                              model: widget.model,
                              code: '${c['code'] ?? ''}',
                              bloom: '${c['bloom'] ?? ''}',
                              name: '${c['name']}',
                              screen: c['kind'] == 'screen' || (c['kind'] == null && screen),
                              onTap: () => _pickFromSprigCast(c.cast<String, dynamic>()),
                            ),
                        ],
                      ),
              );
            },
          )
        else
          Group(
            keep: true,
            label: t('Scan The Sprig'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  screen
                      ? t('In SprigCast, double-click your Phone Screen sprig. Its pop-up shows the code.')
                      : t('In SprigCast, double-click your Phone Camera sprig. Its pop-up shows the code.'),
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
                      fillColor: Canopy.field,
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(12),
                        borderSide: BorderSide(color: Canopy.fieldEdge),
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
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: max(PaneSide.of(context), 14), vertical: 9),
        child: Row(
          children: [
            SizedBox(
              width: screen ? w : (tight ? 58 : 84),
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
                          if (onAir) ...[OnAirPill(label: t('On Air'), filled: true, small: true), SizedBox(width: 6)],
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
        child: ListCard(
          children: [
            InkWell(
              key: const Key('awaySwitch'),
              onTap: () => model.setAway(code, !a.on).catchError((_) {}),
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: max(PaneSide.of(context), 14), vertical: 10),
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
          ],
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
            child: _Flat(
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
          child: _Flat(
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
                  onTap: () => Navigator.of(context, rootNavigator: true).push(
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

/// Words and a button on the pane itself, between two thin lines.
class _Flat extends StatelessWidget {
  const _Flat({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => ListCard(
    children: [
      Padding(
        padding: EdgeInsets.symmetric(horizontal: max(PaneSide.of(context), 14), vertical: 12),
        child: child,
      ),
    ],
  );
}

/// A dark round button over the picture.
class _Round extends StatelessWidget {
  const _Round({super.key, required this.icon, required this.tip, required this.onTap, this.color});
  final IconData icon;
  final String tip;
  final Color? color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: tip,
    child: Material(
      color: color ?? const Color(0xB3000000),
      shape: const CircleBorder(),
      child: InkWell(
        customBorder: const CircleBorder(),
        onTap: onTap,
        child: SizedBox(width: 40, height: 40, child: Icon(icon, color: Colors.white, size: 22)),
      ),
    ),
  );
}

/// "0:42", "12:05", "1:02:05": how long a share has been live.
String shareTime(Duration d) {
  final h = d.inHours, m = d.inMinutes % 60, sec = (d.inSeconds % 60).toString().padLeft(2, '0');
  return h > 0 ? '$h:${m.toString().padLeft(2, '0')}:$sec' : '$m:$sec';
}
