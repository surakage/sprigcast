// Pairing: scan the QR code SprigCast shows (or type the PC's address and the 6-digit code). The code is used
// once; the phone gets its own key, which Remove in SprigCast's Settings → Connections cuts off at once.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../api/pairing.dart';
import 'scanner_error.dart';
import 'theme.dart';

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
    setState(() => note = "That isn't a SprigCast code.");
  }

  void _typed() {
    final at = parseAddress(address.text);
    if (at == null) return setState(() => note = 'Type the address SprigCast shows, like 192.168.1.20.');
    if (!isCode(code.text)) return setState(() => note = 'The code is 6 digits.');
    widget.onPair(at.host, at.port, code.text);
  }

  @override
  Widget build(BuildContext context) {
    final showCamera = widget.camera && !kIsWeb && !typing;
    final message = note ?? widget.problem;
    return Scaffold(
      body: SafeArea(
        child: ListView(
          padding: EdgeInsets.fromLTRB(24, 28, 24, 24),
          children: [
            Center(child: Image.asset(Canopy.logo, width: 64, height: 64)),
            SizedBox(height: 14),
            Text(
              'Connect To SprigCast',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 25, fontWeight: FontWeight.w800, color: Canopy.bright),
            ),
            SizedBox(height: 8),
            Text.rich(
              TextSpan(
                children: [
                  TextSpan(text: 'On your PC, open '),
                  TextSpan(
                    text: 'Tools → Phone Companion',
                    style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                  ),
                  TextSpan(text: ' and point your camera at the code.'),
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
              _field(address, 'PC Address', '192.168.1.20', TextInputType.url),
              SizedBox(height: 10),
              _field(code, '6-Digit Code', '123456', TextInputType.number, digits: true),
              SizedBox(height: 14),
              CanopyButton.job(Canopy.save, label: 'Connect', onTap: _typed),
            ],
            if (message != null) ...[
              SizedBox(height: 12),
              Text(
                message,
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.warn, fontSize: 15),
              ),
            ],
            SizedBox(height: 12),
            if (widget.camera && !kIsWeb)
              TextButton(
                onPressed: () => setState(() => typing = !typing),
                child: Text(
                  typing ? 'Scan The Code Instead' : 'Type The Code Instead',
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
                ),
              ),
            if (widget.onGuest != null)
              TextButton(
                key: const Key('joinAsGuest'),
                onPressed: widget.onGuest,
                child: Text(
                  'Join Someone\'s Stream As A Guest',
                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                ),
              ),
            if (widget.onGoLive != null)
              TextButton(
                key: const Key('goLiveOnPhone'),
                onPressed: widget.onGoLive,
                child: Text(
                  'Go Live From This Phone Only',
                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                ),
              ),
            SizedBox(height: 6),
            Text(
              'Home Wi-Fi only. No account, nothing leaves your network.',
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 13.5),
            ),
          ],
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
