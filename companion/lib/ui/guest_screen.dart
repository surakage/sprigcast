// Join As A Guest: paste or scan the streamer's guest link, check the camera and mic, join. One guest per link.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../guest/guest_call.dart';
import 'action_disc.dart';
import 'form.dart' show restOrientation;
import 'kit.dart';
import 'pair_screen.dart' show ScanFrame;
import 'theme.dart';
import '../i18n.dart';

class GuestScreen extends StatefulWidget {
  const GuestScreen({super.key, this.room, this.makeCall, this.camera = true, this.pass, this.leaf, this.back = false});

  /// Camera From Anywhere (lib/guest/away.dart): this phone's own room and pass, sending to its leaf [leaf].
  final String? pass;
  final String? leaf;

  /// Away: start on the camera the Camera tab used.
  final bool back;
  bool get away => pass != null;

  /// A room already known (a link the app was opened with); null asks for the link.
  final String? room;

  /// Tests hand in their own call.
  final GuestCall Function(String room)? makeCall;
  final bool camera;

  @override
  State<GuestScreen> createState() => _GuestScreenState();
}

class _GuestScreenState extends State<GuestScreen> {
  final link = TextEditingController();
  final name = TextEditingController();
  final renderer = RTCVideoRenderer();
  bool rendererReady = false;
  bool scanning = true;
  String? linkNote;
  GuestCall? call;

  @override
  void initState() {
    super.initState();
    // a guest may turn the phone sideways for a wide picture (user 2026-12-15: the camera was cropped)
    SystemChrome.setPreferredOrientations(const [
      DeviceOrientation.portraitUp,
      DeviceOrientation.landscapeLeft,
      DeviceOrientation.landscapeRight,
    ]);
    renderer.onResize = () {
      if (mounted) setState(() {});
    };
    final r = widget.room;
    if (r != null) _open(r);
  }

  Future<void> _open(String room) async {
    if (call != null) return; // the camera reads the same code several times before the page changes
    final c = widget.makeCall?.call(room) ?? GuestCall(room, pass: widget.pass);
    if (widget.away) c.back = widget.back;
    c.addListener(_changed);
    setState(() {
      call = c;
      linkNote = null;
    });
    if (widget.makeCall == null && !kIsWeb) {
      await renderer.initialize();
      if (!mounted) {
        renderer.dispose(); // closed meanwhile
        return;
      }
      rendererReady = true;
      if (await c.preview() && mounted) setState(() => renderer.srcObject = c.stream);
      // away: tapping Send From Anywhere already said so, so it starts at once (one tap, not two)
      if (widget.away && mounted && c.stream != null && c.state == GuestState.idle) c.join(widget.leaf ?? '');
    }
  }

  void _changed() {
    if (!mounted) return;
    if (rendererReady && call?.stream != null && renderer.srcObject != call!.stream) renderer.srcObject = call!.stream;
    setState(() {});
  }

  void _useLink(String text) {
    final room = guestRoom(text);
    if (room == null) {
      setState(() => linkNote = t("That isn't a SprigCast guest link. It looks like guest.slothbloom.com/g/…"));
      return;
    }
    _open(room);
  }

  Future<void> _paste() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final text = data?.text ?? '';
    link.text = text;
    _useLink(text);
  }

  void _scanned(BarcodeCapture capture) {
    for (final b in capture.barcodes) {
      final room = guestRoom(b.rawValue ?? '');
      if (room != null) {
        _open(room);
        return;
      }
    }
    setState(() => linkNote = t("That code isn't a SprigCast guest link."));
  }

  @override
  void dispose() {
    restOrientation();
    call?.removeListener(_changed);
    call?.dispose();
    if (rendererReady) {
      renderer.srcObject = null;
      renderer.dispose();
    }
    link.dispose();
    name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = call;
    return KitPage(
      title: widget.away ? t('Send From Anywhere') : t('Join A Friend'),
      child: c == null ? _askLink() : _greenRoom(c),
    );
  }

  Widget _askLink() {
    final camera = widget.camera && !kIsWeb;
    final scan = camera && scanning;
    final tight = small(context);
    return EvenPage(
      spread: scan ? MainAxisAlignment.center : MainAxisAlignment.start, // the link box starts under the title
      gap: 26,
      bottom: camera
          ? BigButton(
              key: const Key('guestType'),
              icon: scan ? Icons.link_rounded : Icons.qr_code_scanner_rounded,
              label: scan ? t('Use A Link Instead') : t('Scan A Code Instead'),
              onTap: () => setState(() => scanning = !scanning),
            )
          : null,
      children: [
        Column(
          children: [
            Text(
              t("Join A Friend's Stream"),
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: tight ? 21 : 26, fontWeight: FontWeight.w800, color: Canopy.bright),
            ),
            const SizedBox(height: 4),
            Text(
              scan
                  ? t('Your friend opens Tools > Phone & Guests > Guest Link in SprigCast and shows you its code.')
                  : t('Paste the guest link your friend sent you.'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 15.5, fontWeight: FontWeight.w700, height: 1.35),
            ),
          ],
        ),
        if (scan)
          ScanFrame(onDetect: _scanned)
        else
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextField(
                key: const Key('guestLink'),
                controller: link,
                keyboardType: TextInputType.url,
                onSubmitted: _useLink,
                style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w700),
                decoration: _box('guest.slothbloom.com/g/…'),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: BigButton(label: t('Paste'), icon: Icons.content_paste_rounded, onTap: _paste),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: BigButton(label: t('Next'), job: Canopy.save, onTap: () => _useLink(link.text)),
                  ),
                ],
              ),
            ],
          ),
        if (linkNote != null)
          Text(
            linkNote!,
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.warn, fontSize: 15, fontWeight: FontWeight.w700),
          ),
        ListCard(
          children: [
            KitRow(
              leading: KitTile(Icons.videocam_rounded, Canopy.camera, size: tight ? 30 : 38),
              title: t('Check Your Camera And Mic First'),
              sub: t('They go straight to your friend, only after you join'),
            ),
            KitRow(
              leading: KitTile(Icons.waving_hand_rounded, Canopy.warn, size: tight ? 30 : 38),
              title: t('Leave Any Time'),
              sub: t('Tap Leave or close the app'),
            ),
          ],
        ),
      ],
    );
  }

  /// The camera sends an upright picture (the phone is held upright).
  bool get tallCamera => rendererReady && renderer.videoHeight > renderer.videoWidth && renderer.videoWidth > 0;

  Widget _greenRoom(GuestCall c) {
    final joined = c.inCall;
    final live = c.state == GuestState.live;
    final bad = c.state == GuestState.failed;
    final tight = small(context);
    return EvenPage(
      bottom: joined
          ? BigButton(job: Canopy.remove, label: widget.away ? t('Stop') : t('Leave'), onTap: c.leave)
          : BigButton(
              job: Canopy.save,
              label: widget.away
                  ? (c.state == GuestState.idle ? t('Send Camera') : t('Send Again'))
                  : (c.state == GuestState.idle ? t('Join') : t('Join Again')),
              onTap: c.state == GuestState.starting
                  ? null
                  : () => c.join(widget.away ? (widget.leaf ?? '') : name.text),
            ),
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: ConstrainedBox(
                // as big as the page allows, with the words and buttons still in sight
                constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * (tallCamera ? 0.42 : 0.5)),
                child: AspectRatio(
                  aspectRatio: tallCamera ? 3 / 4 : (tight ? 16 / 9 : 4 / 3),
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(22),
                    child: ColoredBox(
                      color: Colors.black,
                      child: Stack(
                        fit: StackFit.expand,
                        children: [
                          if (rendererReady && c.stream != null)
                            // the whole camera picture, as the streamer gets it (user 2026-12-15: "does not use the full
                            // camera it crops it so hard to be centered"); an upright phone shows dark sides
                            RTCVideoView(
                              renderer,
                              key: const Key('guestPreview'),
                              mirror: !c.back,
                              objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                            )
                          else
                            const Center(child: Icon(Icons.videocam_rounded, color: Colors.white54, size: 40)),
                          if (live)
                            Positioned(
                              left: 10,
                              top: 10,
                              child: Container(
                                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                                decoration: BoxDecoration(color: Canopy.live, borderRadius: BorderRadius.circular(999)),
                                child: Text(
                                  widget.away ? t('IN SPRIGCAST') : t('ON WITH THE STREAMER'),
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontWeight: FontWeight.w800,
                                    fontSize: 12,
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
            if (tallCamera) ...[
              const SizedBox(height: 8),
              Row(
                key: const Key('guestTurnHint'),
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.screen_rotation_rounded, size: 18, color: Canopy.muted),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      t('Turn Your Phone Sideways For A Wide Picture'),
                      style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
                    ),
                  ),
                ],
              ),
            ],
            SizedBox(height: tight ? 10 : 18),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
              children: [
                ActionDisc.pearl(
                  key: const Key('guestMic'),
                  icon: c.mic ? Icons.mic_rounded : Icons.mic_off_rounded,
                  iconColor: c.mic ? Canopy.save.edge : Canopy.remove.fill,
                  ring: c.mic ? null : Canopy.remove.fill,
                  label: c.mic ? t('Mic On') : t('Mic Off'),
                  size: tight ? 50 : 60,
                  onTap: c.toggleMic,
                ),
                ActionDisc(
                  key: const Key('guestFlip'),
                  icon: Icons.cameraswitch_rounded,
                  color: Canopy.camera,
                  label: c.back ? t('Back Camera') : t('Front Camera'),
                  size: tight ? 50 : 60,
                  onTap: c.flip,
                ),
              ],
            ),
          ],
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!joined && !widget.away) ...[
              TextField(
                key: const Key('guestName'),
                controller: name,
                maxLength: 40,
                textCapitalization: TextCapitalization.words,
                style: TextStyle(color: Canopy.bright, fontSize: 17, fontWeight: FontWeight.w700),
                decoration: _box(t('Your Name')),
              ),
              SizedBox(height: tight ? 8 : 14),
            ],
            Text(
              c.note,
              key: const Key('guestNote'),
              textAlign: TextAlign.center,
              style: TextStyle(color: bad ? Canopy.bad : Canopy.bright, fontSize: 15.5, fontWeight: FontWeight.w800),
            ),
            if (c.tips) ...[
              const SizedBox(height: 6),
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  for (final t in c.tipLines)
                    Padding(
                      padding: const EdgeInsets.only(top: 3),
                      child: Text('• $t', style: TextStyle(color: Canopy.muted, fontSize: 14.5)),
                    ),
                ],
              ),
            ],
          ],
        ),
        Text(
          widget.away
              ? t(
                  'Your camera goes to {0} in SprigCast over mobile data or any Wi-Fi. If it won\'t connect, try your hotspot or another network.',
                  [widget.leaf ?? t('your Phone Camera sprig')],
                )
              : t('One guest per link. The streamer sees and hears you; you watch their stream to see them.'),
          textAlign: TextAlign.center,
          style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w600),
        ),
      ],
    );
  }

  InputDecoration _box(String hint) => InputDecoration(
    hintText: hint,
    counterText: '',
    hintStyle: TextStyle(color: Canopy.muted),
    filled: true,
    fillColor: Canopy.field,
    enabledBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide(color: Canopy.fieldEdge),
    ),
    focusedBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
    ),
  );
}
