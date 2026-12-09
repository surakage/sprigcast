// Pairing: scan the QR code SprigCast shows (or type the PC's address and the 6-digit code). The code is used
// once; the phone gets its own key, which Remove in SprigCast's Settings → Connections cuts off at once.
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../api/pairing.dart';
import 'theme.dart';

class PairScreen extends StatefulWidget {
  const PairScreen({super.key, required this.onPair, this.problem, this.camera = true});
  final void Function(String host, int port, String code) onPair;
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
          padding: const EdgeInsets.fromLTRB(24, 28, 24, 24),
          children: [
            Center(child: Image.asset('assets/brand/logo.png', width: 64, height: 64)),
            const SizedBox(height: 14),
            const Text(
              'Connect To SprigCast',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, color: Canopy.bright),
            ),
            const SizedBox(height: 8),
            const Text.rich(
              TextSpan(
                children: [
                  TextSpan(text: 'On your PC, open '),
                  TextSpan(
                    text: 'Tools → Phone Chat',
                    style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
                  ),
                  TextSpan(text: ' and point your camera at the code.'),
                ],
              ),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 15, height: 1.4),
            ),
            const SizedBox(height: 18),
            if (showCamera)
              Center(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(24),
                  child: SizedBox(width: 260, height: 260, child: MobileScanner(onDetect: _scanned)),
                ),
              )
            else ...[
              _field(address, 'PC Address', '192.168.1.20', TextInputType.url),
              const SizedBox(height: 10),
              _field(code, '6-Digit Code', '123456', TextInputType.number, digits: true),
              const SizedBox(height: 14),
              CanopyButton(
                label: 'Connect',
                onTap: _typed,
                fill: Canopy.accent,
                ink: Canopy.accentText,
                edge: Canopy.accent,
              ),
            ],
            if (message != null) ...[
              const SizedBox(height: 12),
              Text(
                message,
                textAlign: TextAlign.center,
                style: const TextStyle(color: Canopy.warn, fontSize: 14),
              ),
            ],
            const SizedBox(height: 12),
            if (widget.camera && !kIsWeb)
              TextButton(
                onPressed: () => setState(() => typing = !typing),
                child: Text(
                  typing ? 'Scan The Code Instead' : 'Type The Code Instead',
                  style: const TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
                ),
              ),
            const SizedBox(height: 6),
            const Text(
              'Home Wi-Fi only. No account, nothing leaves your network.',
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 12.5),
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
          style: const TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright, fontSize: 14),
        ),
        const SizedBox(height: 6),
        TextField(
          controller: c,
          keyboardType: type,
          maxLength: digits ? 6 : null,
          inputFormatters: digits ? [FilteringTextInputFormatter.digitsOnly] : null,
          style: const TextStyle(color: Canopy.bright, fontSize: 17, fontWeight: FontWeight.w700),
          decoration: InputDecoration(
            hintText: hint,
            counterText: '',
            hintStyle: const TextStyle(color: Canopy.muted),
            filled: true,
            fillColor: Canopy.chrome,
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Canopy.sectionEdge, width: 1.5),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(12),
              borderSide: const BorderSide(color: Canopy.pickEdge, width: 1.5),
            ),
          ),
        ),
      ],
    );
  }
}
