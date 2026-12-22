// Join As A Guest: paste or scan the streamer's guest link, check the camera and mic, join. One guest per link.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../guest/guest_call.dart';
import 'scanner_error.dart';
import 'form.dart';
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
  bool scanning = false;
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
    final c = widget.makeCall?.call(room) ?? GuestCall(room, pass: widget.pass);
    if (widget.away) c.back = widget.back;
    c.addListener(_changed);
    setState(() {
      call = c;
      scanning = false;
      linkNote = null;
    });
    if (widget.makeCall == null && !kIsWeb) {
      await renderer.initialize();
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
    SystemChrome.setPreferredOrientations(const [DeviceOrientation.portraitUp]);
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
    return Scaffold(
      appBar: AppBar(
        backgroundColor: Canopy.chrome,
        foregroundColor: Canopy.bright,
        title: Text(
          widget.away ? t('Send From Anywhere') : t('Join As A Guest'),
          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
        ),
      ),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, box) => ListView(
            padding: readablePadding(
              context,
              snug(context) ? EdgeInsets.all(12) : EdgeInsets.fromLTRB(18, 16, 18, 24),
              width: box.maxWidth,
            ),
            children: c == null ? _askLink() : _greenRoom(c),
          ),
        ),
      ),
    );
  }

  List<Widget> _askLink() => [
    Text(
      t(
        "Paste the guest link the streamer sent you, or scan its code. Your camera and mic go straight to the streamer's SprigCast.",
      ),
      style: TextStyle(color: Canopy.muted, fontSize: 16, height: 1.4),
    ),
    SizedBox(height: 14),
    TextField(
      key: const Key('guestLink'),
      controller: link,
      keyboardType: TextInputType.url,
      onSubmitted: _useLink,
      style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w700),
      decoration: _box('guest.slothbloom.com/g/…'),
    ),
    SizedBox(height: 10),
    Row(
      children: [
        Expanded(
          child: CanopyButton.job(Canopy.apply, label: t('Paste'), icon: Icons.content_paste_rounded, onTap: _paste),
        ),
        SizedBox(width: 10),
        Expanded(
          child: CanopyButton.job(Canopy.save, label: t('Next'), onTap: () => _useLink(link.text)),
        ),
      ],
    ),
    if (widget.camera && !kIsWeb) ...[
      SizedBox(height: 10),
      if (scanning)
        Center(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(24),
            child: SizedBox(
              width: 240,
              height: 240,
              child: MobileScanner(onDetect: _scanned, errorBuilder: scannerError),
            ),
          ),
        ),
      TextButton(
        onPressed: () => setState(() => scanning = !scanning),
        child: Text(
          scanning ? t('Stop Scanning') : t('Scan A Code Instead'),
          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
        ),
      ),
    ],
    if (linkNote != null) ...[
      SizedBox(height: 8),
      Text(
        linkNote!,
        textAlign: TextAlign.center,
        style: TextStyle(color: Canopy.warn, fontSize: 15),
      ),
    ],
  ];

  /// The camera sends an upright picture (the phone is held upright).
  bool get tallCamera => rendererReady && renderer.videoHeight > renderer.videoWidth && renderer.videoWidth > 0;

  List<Widget> _greenRoom(GuestCall c) {
    final joined = c.inCall;
    final live = c.state == GuestState.live;
    final bad = c.state == GuestState.failed;
    return [
      ClipRRect(
        borderRadius: BorderRadius.circular(18),
        child: AspectRatio(
          aspectRatio: 16 / 9,
          child: Container(
            color: Colors.black,
            child: Stack(
              fit: StackFit.expand,
              children: [
                if (rendererReady && c.stream != null)
                  // the whole camera picture, as the streamer gets it (user 2026-12-15: "does not use the full camera
                  // it crops it so hard to be centered"); an upright phone shows dark sides
                  RTCVideoView(
                    renderer,
                    key: const Key('guestPreview'),
                    mirror: !c.back,
                    objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                  )
                else
                  Center(child: Icon(Icons.videocam_rounded, color: Colors.white54, size: 40)),
                if (live)
                  Positioned(
                    left: 10,
                    top: 10,
                    child: Container(
                      padding: EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                      decoration: BoxDecoration(color: Canopy.live, borderRadius: BorderRadius.circular(999)),
                      child: Text(
                        widget.away ? t('IN SPRIGCAST') : t('ON WITH THE STREAMER'),
                        style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800, fontSize: 12),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
      if (tallCamera) ...[
        SizedBox(height: 8),
        Row(
          key: const Key('guestTurnHint'),
          children: [
            Icon(Icons.screen_rotation_rounded, size: 18, color: Canopy.muted),
            SizedBox(width: 8),
            Expanded(
              child: Text(
                t('Turn Your Phone Sideways For A Wide Picture'),
                style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
              ),
            ),
          ],
        ),
      ],
      SizedBox(height: 10),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          Chip2(label: c.back ? t('Back Camera') : t('Front Camera'), on: true, onTap: c.flip),
          Chip2(label: c.mic ? t('Mic On') : t('Mic Off'), on: c.mic, onTap: c.toggleMic),
        ],
      ),
      SizedBox(height: 12),
      if (!joined && !widget.away) ...[
        TextField(
          key: const Key('guestName'),
          controller: name,
          maxLength: 40,
          textCapitalization: TextCapitalization.words,
          style: TextStyle(color: Canopy.bright, fontSize: 17, fontWeight: FontWeight.w700),
          decoration: _box(t('Your Name')),
        ),
        SizedBox(height: 6),
      ],
      Text(
        c.note,
        key: const Key('guestNote'),
        textAlign: TextAlign.center,
        style: TextStyle(color: bad ? Canopy.bad : Canopy.bright, fontSize: 15.5, fontWeight: FontWeight.w700),
      ),
      if (c.tips) ...[
        SizedBox(height: 6),
        for (final t in c.tipLines)
          Padding(
            padding: EdgeInsets.only(top: 3),
            child: Text('• $t', style: TextStyle(color: Canopy.muted, fontSize: 14.5)),
          ),
      ],
      SizedBox(height: 12),
      if (joined)
        CanopyButton.job(Canopy.remove, label: widget.away ? t('Stop') : t('Leave'), big: true, onTap: c.leave)
      else
        CanopyButton.job(
          Canopy.save,
          label: widget.away
              ? (c.state == GuestState.idle ? t('Send Camera') : t('Send Again'))
              : (c.state == GuestState.idle ? t('Join') : t('Join Again')),
          big: true,
          onTap: c.state == GuestState.starting ? null : () => c.join(widget.away ? (widget.leaf ?? '') : name.text),
        ),
      SizedBox(height: 10),
      Text(
        widget.away
            ? t(
                'Your camera goes to {0} in SprigCast over mobile data or any Wi-Fi. If it won\'t connect, try your hotspot or another network.',
                [widget.leaf ?? t('your Phone Camera leaf')],
              )
            : t('One guest per link. The streamer sees and hears you; you watch their stream to see them.'),
        textAlign: TextAlign.center,
        style: TextStyle(color: Canopy.muted, fontSize: 13.5),
      ),
    ];
  }

  InputDecoration _box(String hint) => InputDecoration(
    hintText: hint,
    counterText: '',
    hintStyle: TextStyle(color: Canopy.muted),
    filled: true,
    fillColor: Canopy.chrome,
    enabledBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
    ),
    focusedBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(12),
      borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
    ),
  );
}
