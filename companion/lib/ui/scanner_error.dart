import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'theme.dart';
import '../i18n.dart';

/// What the QR box shows when the scanner can't start (no camera, camera blocked, simulator): our own short words,
/// centred with room around them, the same on Android and iPhone.
Widget scannerError(BuildContext context, MobileScannerException error) {
  final blocked = error.errorCode == MobileScannerErrorCode.permissionDenied;
  return ColoredBox(
    color: Canopy.chrome,
    child: Center(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Text(
          blocked
              ? t('SprigCast may not use the camera. Type the code instead.')
              : t('No camera here. Type the code instead.'),
          textAlign: TextAlign.center,
          style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w700, height: 1.4),
        ),
      ),
    ),
  );
}
