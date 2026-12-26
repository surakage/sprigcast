// Pairing: scan the QR code SprigCast shows (or type the PC's address and the 6-digit code). The code is used
// once; the phone gets its own key, which Remove in SprigCast's Settings → Connections cuts off at once.
import 'dart:math' show min;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../api/pairing.dart';
import '../golive/go_sheet.dart' show showSlowUpload;
import '../golive/net_check.dart';
import '../golive/phone_live.dart';
import '../golive/place_sheets.dart' show showOwnSheet;
import '../golive/setup.dart' show showKeySheet;
import 'kit.dart';
import 'scanner_error.dart';
import 'form.dart';
import 'me_tab.dart';
import 'theme.dart';
import '../i18n.dart';

/// One question per screen (Petal phone v2 setup).
enum _Ask { how, pc, places, shows, ready }

class PairScreen extends StatefulWidget {
  const PairScreen({
    super.key,
    required this.onPair,
    this.problem,
    this.camera = true,
    this.onGuest,
    this.onGoLive,
    this.onBack,
  });
  final void Function(String host, int port, String code) onPair;

  /// Join someone else's stream as a guest (their Guest link), no pairing needed.
  final VoidCallback? onGuest;

  /// Back to the app's first question (I Stream or I Watch).
  final VoidCallback? onBack;

  /// Go Live On Phone: stream from this phone alone with your own keys, no PC needed.
  final VoidCallback? onGoLive;
  final String? problem;
  final bool camera;

  @override
  State<PairScreen> createState() => _PairScreenState();
}

class _PairScreenState extends State<PairScreen> {
  final address = TextEditingController();
  final code = TextEditingController();
  bool typing = false;
  String? note;

  /// A code was handed over. The camera sees it several times a second until this page is gone, and a code works once.
  bool _sent = false;

  void _scanned(BarcodeCapture capture) {
    if (_sent) return;
    for (final b in capture.barcodes) {
      final link = PairLink.fromQr(b.rawValue ?? '');
      if (link != null) {
        _sent = true;
        widget.onPair(link.host, link.port, link.code);
        return;
      }
    }
    setState(() => note = t("That isn't a SprigCast code."));
  }

  void _typed() {
    final at = parseAddress(address.text);
    if (at == null) return setState(() => note = t('Type the address SprigCast shows, like 192.168.1.20.'));
    if (!isCode(code.text)) return setState(() => note = t('The code is 6 digits.'));
    if (_sent) return; // tapped twice: the code works once
    _sent = true;
    widget.onPair(at.host, at.port, code.text);
  }

  /// The one question on screen: how you stream, then either the PC's code or the phone's own three.
  late _Ask ask = widget.problem == null && !_pcOnly ? _Ask.how : _Ask.pc;

  /// Pair Another PC: nothing to ask, straight to the code.
  bool get _pcOnly => widget.onGuest == null && widget.onGoLive == null;

  @override
  void initState() {
    super.initState();
    if (GoSetup.supported) goSetup.load();
  }

  @override
  void dispose() {
    address.dispose();
    code.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(PairScreen old) {
    super.didUpdateWidget(old);
    if (widget.problem != null && widget.problem != old.problem) {
      ask = _Ask.pc;
      _sent = false;
    }
  }

  void _to(_Ask next) => setState(() {
    ask = next;
    note = null;
    if (next == _Ask.ready) netCheck.run();
  });

  void _back() => _to(switch (ask) {
    _Ask.shows => _Ask.places,
    _Ask.ready => _Ask.shows,
    _ => _Ask.how,
  });

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: ask == _Ask.how && widget.onBack == null || (_pcOnly && ask == _Ask.pc),
    onPopInvokedWithResult: (popped, _) {
      if (!popped) ask == _Ask.how ? widget.onBack?.call() : _back();
    },
    child: Scaffold(
      body: SafeArea(
        child: ListenableBuilder(
          listenable: Listenable.merge([goSetup, netCheck]),
          builder: (context, _) => Column(
            children: [
              _top(context),
              Expanded(
                child: switch (ask) {
                  _Ask.how => _how(context),
                  _Ask.pc => _pc(context),
                  _Ask.places => _places(context),
                  _Ask.shows => _shows(context),
                  _Ask.ready => _ready(context),
                },
              ),
            ],
          ),
        ),
      ),
    ),
  );

  /// Back and how far along; on the first question, the menu (user 2026-12-19: phone-only streamers need Updates and
  /// Send Logs before any PC is linked).
  Widget _top(BuildContext context) {
    final step = switch (ask) {
      _Ask.places => 2,
      _Ask.shows => 3,
      _Ask.ready => 4,
      _ => 0,
    };
    return Padding(
      padding: const EdgeInsets.fromLTRB(6, 4, 6, 0),
      child: SizedBox(
        height: ask == _Ask.how && bigScreen() ? 60 : 48,
        child: Row(
          children: [
            if (ask == _Ask.how) ...[
              if (widget.onBack != null)
                IconButton(
                  key: const Key('pairBack'),
                  tooltip: MaterialLocalizations.of(context).backButtonTooltip,
                  icon: Icon(Icons.arrow_back_rounded, color: Canopy.bright),
                  onPressed: widget.onBack,
                ),
              const Spacer(),
            ] else ...[
              IconButton(
                key: const Key('setupBack'),
                tooltip: MaterialLocalizations.of(context).backButtonTooltip,
                icon: Icon(Icons.arrow_back_rounded, color: Canopy.bright),
                onPressed: _pcOnly ? () => Navigator.maybePop(context) : _back,
              ),
              Expanded(
                child: step == 0
                    ? const SizedBox.shrink()
                    : Semantics(
                        label: t('Step {0} of 4', [step]),
                        child: Row(
                          children: [
                            for (var i = 1; i <= 4; i++)
                              Expanded(
                                child: Container(
                                  height: 6,
                                  margin: const EdgeInsets.symmetric(horizontal: 3),
                                  decoration: BoxDecoration(
                                    color: i <= step ? Canopy.save.fill : Canopy.button,
                                    borderRadius: BorderRadius.circular(3),
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
              ),
            ],
            if (ask == _Ask.how)
              IconButton(
                key: const Key('pairMenu'),
                tooltip: t('Menu'),
                padding: EdgeInsets.zero,
                onPressed: () => openMe(context, null),
                icon: HeaderDisc(
                  fill: Canopy.menu,
                  icon: Icons.menu_rounded,
                  iconColor: Colors.white,
                  size: bigScreen() ? 56 : 44,
                ),
              )
            else
              const SizedBox(width: 48),
          ],
        ),
      ),
    );
  }

  Widget _title(BuildContext context, String title, String? under, {Widget? top}) => Column(
    children: [
      if (top != null) ...[top, SizedBox(height: small(context) ? 8 : 18)],
      Text(
        title,
        textAlign: TextAlign.center,
        style: TextStyle(fontSize: small(context) ? 22 : 27, fontWeight: FontWeight.w800, color: Canopy.bright),
      ),
      if (under != null) ...[
        const SizedBox(height: 4),
        Text(
          under,
          textAlign: TextAlign.center,
          style: TextStyle(color: Canopy.muted, fontSize: 15.5, fontWeight: FontWeight.w700, height: 1.35),
        ),
      ],
    ],
  );

  Widget _how(BuildContext context) {
    final tight = small(context);
    // a shorter phone (iPhone SE): Pip gives up height and the page its extra line, so every way in stays in sight
    final media = MediaQuery.of(context);
    final room = media.size.height - media.padding.vertical;
    final short = !tight && room < 792;
    final close = tight || short;
    Widget way(Key key, IconData icon, Color color, String title, String sub, VoidCallback onTap) => KitRow(
      key: key,
      big: !close,
      leading: KitTile(icon, color, size: close ? 38 : 46),
      title: title,
      sub: sub,
      onTap: onTap,
    );
    final canScan = widget.camera && !kIsWeb;
    void link({required bool type}) {
      typing = type;
      _to(_Ask.pc);
    }

    final scan = BigButton(
      key: const Key('withPc'),
      icon: Icons.qr_code_scanner_rounded,
      label: t('Scan The Code'),
      job: Canopy.save,
      onTap: () => link(type: false),
    );
    final type = BigButton(
      key: const Key('withPcType'),
      icon: Icons.keyboard_rounded,
      label: t('Type The Code'),
      onTap: () => link(type: true),
    );
    // everything a new phone can start with, one tap each (user 2026-12-22: "scan qr code, or type code, or go live
    // only option")
    return EvenPage(
      spread: MainAxisAlignment.center,
      gap: short ? 12 : 26,
      children: [
        _title(
          context,
          top: Image.asset('assets/pip/hello.png', height: tight ? 72 : (room - 555).clamp(72, 170)),
          t("Let's Get Started"),
          close ? null : t('Pick one. You can change it any time.'),
        ),
        Group(
          keep: true,
          label: t('With SprigCast On My PC'),
          child: ListCard(
            children: [
              Builder(
                builder: (context) => Padding(
                  padding: EdgeInsets.fromLTRB(PaneSide.of(context), close ? 10 : 14, PaneSide.of(context), 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        t('On your PC, open Tools > Phone Companion. It shows a code.'),
                        style: TextStyle(color: Canopy.muted, fontSize: 14.5, fontWeight: FontWeight.w700, height: 1.3),
                      ),
                      SizedBox(height: close ? 8 : 12),
                      if (canScan) ...[scan, SizedBox(height: close ? 6 : 10)],
                      type,
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
        if (widget.onGoLive != null || widget.onGuest != null)
          Group(
            keep: true,
            label: t('Without A PC'),
            child: ListCard(
              children: [
                if (widget.onGoLive != null)
                  way(
                    const Key('goLiveOnPhone'),
                    Icons.sensors_rounded,
                    Canopy.save.edge,
                    !tabletScreen()
                        ? t('Go Live From This Phone')
                        : defaultTargetPlatform == TargetPlatform.iOS
                        ? t('Go Live From This iPad')
                        : t('Go Live From This Tablet'),
                    t('Its camera or its screen'),
                    // set up already: straight to its Go Live page
                    () => goSetup.picked.isEmpty ? _to(_Ask.places) : widget.onGoLive!(),
                  ),
                if (widget.onGuest != null)
                  way(
                    const Key('joinAsGuest'),
                    Icons.group_add_rounded,
                    Canopy.camera,
                    t("Join A Friend's Stream"),
                    t('Your camera and mic in their stream'),
                    widget.onGuest!,
                  ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _pc(BuildContext context) {
    final showCamera = widget.camera && !kIsWeb && !typing;
    final message = note ?? widget.problem;
    return EvenPage(
      spread: MainAxisAlignment.center,
      gap: 26,
      bottom: widget.camera && !kIsWeb
          ? BigButton(
              key: const Key('typeInstead'),
              icon: typing ? Icons.qr_code_scanner_rounded : Icons.keyboard_rounded,
              label: typing ? t('Scan The Code Instead') : t('Type The Code Instead'),
              onTap: () => setState(() => typing = !typing),
            )
          : null,
      children: [
        _title(context, t('Connect To SprigCast'), t('On your PC, open Tools > Phone Companion. It shows a code.')),
        if (showCamera)
          ScanFrame(onDetect: _scanned)
        else
          Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _field(address, t('PC Address'), '192.168.1.20', TextInputType.url),
              const SizedBox(height: 12),
              _field(code, t('6-Digit Code'), '123456', TextInputType.number, digits: true),
              const SizedBox(height: 16),
              BigButton(label: t('Connect'), job: Canopy.save, onTap: _typed),
            ],
          ),
        if (message != null)
          Text(
            message,
            textAlign: TextAlign.center,
            style: TextStyle(color: Canopy.warn, fontSize: 15, fontWeight: FontWeight.w700),
          ),
        ListCard(
          children: [
            KitRow(
              leading: KitTile(Icons.wifi_rounded, Canopy.apply.edge, size: small(context) ? 30 : 38),
              title: t('Same Wi-Fi As Your PC'),
              sub: t('Nothing leaves your network'),
            ),
          ],
        ),
      ],
    );
  }

  Widget _places(BuildContext context) {
    final tight = small(context);
    return EvenPage(
      spread: MainAxisAlignment.center,
      gap: 26,
      bottom: BigButton(
        key: const Key('setupNext'),
        label: t('Next'),
        job: Canopy.save,
        onTap: goSetup.picked.isEmpty ? null : () => _to(_Ask.shows),
      ),
      children: [
        _title(
          context,
          top: KitTile(Icons.sensors_rounded, Canopy.save.edge, size: tight ? 52 : 84),
          t('Where Do You Stream?'),
          t('Pick up to three, plus one place of your own.'),
        ),
        _Together([
          for (final p in [...goPlaces, ownPlace])
            Builder(
              builder: (context) {
                final has = goSetup.keys.containsKey(p.id);
                final own = p.id == ownPlace.id;
                return PickCard(
                  key: Key('setup-${p.id}'),
                  leading: PlaceLogo(p.id, size: tight ? 32 : 40),
                  title: p.name,
                  text: has
                      ? t('Ready')
                      : own
                      ? t('Server link and stream key')
                      : t('Tap to add it'),
                  picked: has && goSetup.on.contains(p.id),
                  onTap: () => has
                      ? goSetup.setOn(p.id, !goSetup.on.contains(p.id))
                      : own
                      ? showOwnSheet(context, goSetup)
                      : showKeySheet(context, goSetup, p.id),
                );
              },
            ),
        ]),
      ],
    );
  }

  Widget _shows(BuildContext context) {
    final tight = small(context);
    return EvenPage(
      spread: MainAxisAlignment.center,
      gap: 26,
      bottom: BigButton(key: const Key('setupNext'), label: t('Next'), job: Canopy.save, onTap: () => _to(_Ask.ready)),
      children: [
        _title(
          context,
          top: KitTile(Icons.videocam_rounded, Canopy.camera, size: tight ? 52 : 84),
          t('What Do Viewers See?'),
          t('You can switch before each stream.'),
        ),
        _Together([
          for (final (id, icon, title, text) in [
            ('camera', Icons.videocam_rounded, t('Camera'), t('You, front or back camera')),
            ('screen', Icons.stay_current_portrait_rounded, t('Screen'), t('Your game or any app')),
            if (GoSetup.bothAllowed)
              ('both', Icons.picture_in_picture_rounded, t('Both'), t('Your screen with your face in a bubble')),
            if (GoSetup.twoCameras)
              ('cameras', Icons.switch_camera_rounded, t('Two Cams'), t('Front and back camera together')),
          ])
            PickCard(
              key: Key('show-$id'),
              leading: Icon(icon, color: Canopy.camera, size: tight ? 30 : 36),
              title: title,
              text: text,
              picked: goSetup.source == id,
              onTap: () => goSetup.setSource(id),
            ),
        ]),
      ],
    );
  }

  Widget _ready(BuildContext context) {
    final up = netCheck.mbps;
    final q = goQuality(goSetup.quality);
    return EvenPage(
      spread: MainAxisAlignment.center,
      gap: 26,
      bottom: BigButton(key: const Key('setupDone'), label: t('Done'), job: Canopy.save, onTap: widget.onGoLive),
      children: [
        _title(
          context,
          top: Image.asset('assets/pip/live.png', height: small(context) ? 110 : 200),
          t("You're Ready"),
          t("You're not live yet. That's one more button, when you want it."),
        ),
        ListCard(
          children: [
            KitRow(
              leading: Icon(Icons.sensors_rounded, color: Canopy.text),
              title: t('Go Live On'),
              value: [for (final p in goSetup.picked) p.name].join(', '),
            ),
            KitRow(
              leading: Icon(Icons.hd_rounded, color: Canopy.text),
              title: t('Picture'),
              value: '${q.label} · ${q.fps} fps',
            ),
            KitRow(
              leading: Icon(Icons.speed_rounded, color: Canopy.text),
              title: t('Upload'),
              value: netCheck.running
                  ? t('Testing…')
                  : up == null
                  ? t('Not Tested')
                  : '${decimal(up, up >= 10 ? 0 : 1)} Mbps',
              trailing: Icon(
                Icons.circle,
                size: 13,
                color: up == null
                    ? Canopy.muted
                    : up >= needsMbps(q.kbps, goSetup.picked.length)
                    ? Canopy.save.edge
                    : Canopy.warn,
              ),
              onTap: () => showSlowUpload(context, goSetup),
            ),
          ],
        ),
      ],
    );
  }

  Widget _field(TextEditingController c, String label, String hint, TextInputType type, {bool digits = false}) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright, fontSize: 15),
        ),
        SizedBox(height: 6),
        TextField(
          controller: c,
          keyboardType: type,
          maxLength: digits ? 6 : null,
          inputFormatters: digits ? [FilteringTextInputFormatter.digitsOnly] : null,
          style: TextStyle(color: Canopy.bright, fontSize: 18, fontWeight: FontWeight.w700),
          decoration: InputDecoration(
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
          ),
        ),
      ],
    );
  }
}

/// Choices that belong together: close to each other, whatever the page's own spacing.
class _Together extends StatelessWidget {
  const _Together(this.children);
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      for (final (i, c) in children.indexed) ...[if (i > 0) SizedBox(height: small(context) ? 7 : 12), c],
    ],
  );
}

/// The camera in a square with bright corners, for any code.
class ScanFrame extends StatelessWidget {
  const ScanFrame({super.key, required this.onDetect});
  final void Function(BarcodeCapture) onDetect;

  @override
  Widget build(BuildContext context) {
    final screen = MediaQuery.sizeOf(context);
    // seven tenths of the screen, with the words and the button still in sight
    final side = small(context) ? 190.0 : min(min(screen.width, 560) * 0.7, screen.height * 0.4);
    return Center(
      child: Container(
        width: side,
        height: side,
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(color: Canopy.section, borderRadius: BorderRadius.circular(26)),
        foregroundDecoration: BoxDecoration(
          borderRadius: BorderRadius.circular(26),
          border: Border.all(color: Canopy.save.fill, width: 3),
        ),
        child: MobileScanner(onDetect: onDetect, errorBuilder: scannerError),
      ),
    );
  }
}
