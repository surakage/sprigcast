// Pairing: scan the QR code SprigCast shows (or type the PC's address and the 6-digit code). The code is used
// once; the phone gets its own key, which Remove in SprigCast's Settings → Connections cuts off at once.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../api/pairing.dart';
import 'scanner_error.dart';
import 'form.dart';
import 'menu_sheet.dart';
import 'theme.dart';
import '../i18n.dart';

class PairScreen extends StatefulWidget {
  const PairScreen({super.key, required this.onPair, this.problem, this.camera = true, this.onGuest, this.onGoLive});
  final void Function(String host, int port, String code) onPair;

  /// Join someone else's stream as a guest (their Guest link), no pairing needed.
  final VoidCallback? onGuest;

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

  void _scanned(BarcodeCapture capture) {
    for (final b in capture.barcodes) {
      final link = PairLink.fromQr(b.rawValue ?? '');
      if (link != null) {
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
    widget.onPair(at.host, at.port, code.text);
  }

  @override
  Widget build(BuildContext context) {
    final showCamera = widget.camera && !kIsWeb && !typing;
    final message = note ?? widget.problem;
    return Scaffold(
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, box) => Stack(
            children: [
              ListView(
                padding: readablePadding(context, EdgeInsets.fromLTRB(24, 28, 24, 24), most: 560, width: box.maxWidth),
                children: [
                  Center(child: Image.asset(Canopy.logo, width: 64, height: 64)),
                  SizedBox(height: 14),
                  Text(
                    t('Connect To SprigCast'),
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 25, fontWeight: FontWeight.w800, color: Canopy.bright),
                  ),
                  SizedBox(height: 8),
                  Text.rich(
                    TextSpan(
                      children: [
                        TextSpan(text: t('On your PC, open ')),
                        TextSpan(
                          text: t('Tools → Phone Companion'),
                          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                        ),
                        TextSpan(text: t(' and point your camera at the code.')),
                      ],
                    ),
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Canopy.muted, fontSize: 16, height: 1.4),
                  ),
                  SizedBox(height: 18),
                  if (showCamera)
                    Center(
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(24),
                        child: SizedBox(
                          width: 260,
                          height: 260,
                          child: MobileScanner(onDetect: _scanned, errorBuilder: scannerError),
                        ),
                      ),
                    )
                  else ...[
                    _field(address, t('PC Address'), '192.168.1.20', TextInputType.url),
                    SizedBox(height: 10),
                    _field(code, t('6-Digit Code'), '123456', TextInputType.number, digits: true),
                    SizedBox(height: 14),
                    CanopyButton.job(Canopy.save, label: t('Connect'), onTap: _typed),
                  ],
                  if (message != null) ...[
                    SizedBox(height: 12),
                    Text(
                      message,
                      textAlign: TextAlign.center,
                      style: TextStyle(color: Canopy.warn, fontSize: 15),
                    ),
                  ],
                  // Real buttons, not plain words (user 2026-12-11: "so people know it can be clicked"), one colour per
                  // job: Type/Scan neutral, Guest blue (the menu's Join A Stream As A Guest), Phone Only pearl like Go Live.
                  if (widget.camera && !kIsWeb) ...[
                    SizedBox(height: 14),
                    CanopyButton(
                      key: const Key('typeInstead'),
                      icon: typing ? Icons.qr_code_scanner_rounded : Icons.keyboard_rounded,
                      label: typing ? t('Scan The Code Instead') : t('Type The Code Instead'),
                      onTap: () => setState(() => typing = !typing),
                    ),
                  ],
                  if (widget.onGuest != null || widget.onGoLive != null) ...[
                    SizedBox(height: 18),
                    Text(
                      t('Or, Without A PC'),
                      textAlign: TextAlign.center,
                      style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
                    ),
                  ],
                  if (widget.onGuest != null) ...[
                    SizedBox(height: 8),
                    CanopyButton.job(
                      Canopy.apply,
                      key: const Key('joinAsGuest'),
                      icon: Icons.group_add_rounded,
                      label: t('Join Someone\'s Stream As A Guest'),
                      onTap: widget.onGuest,
                    ),
                  ],
                  if (widget.onGoLive != null) ...[
                    SizedBox(height: 10),
                    CanopyButton(
                      key: const Key('goLiveOnPhone'),
                      icon: Icons.sensors_rounded,
                      // off-white like the PC's Go Live bubble; on the Light look it turns dark so it never blends in
                      fill: Canopy.dark ? Canopy.pearl : Canopy.pearlText,
                      ink: Canopy.dark ? Canopy.pearlText : Canopy.pearl,
                      edge: Canopy.dark ? Canopy.buttonEdge : Canopy.pearlText,
                      label: t('Go Live From This Phone Only'),
                      onTap: widget.onGoLive,
                    ),
                  ],
                  SizedBox(height: 14),
                  Text(
                    t('Home Wi-Fi only. No account, nothing leaves your network.'),
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Canopy.muted, fontSize: 13.5),
                  ),
                ],
              ),
              // the menu works before any PC is linked (user 2026-12-19: phone-only streamers need Updates + Send Logs)
              Positioned(
                top: 6,
                right: 6,
                child: IconButton(
                  key: const Key('pairMenu'),
                  tooltip: t('Menu'),
                  onPressed: () => showMenuSheet(context, null),
                  icon: const HeaderDisc(fill: Canopy.menu, icon: Icons.menu_rounded, iconColor: Colors.white),
                ),
              ),
            ],
          ),
        ),
      ),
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
            fillColor: Canopy.chrome,
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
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
