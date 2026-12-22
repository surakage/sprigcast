import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'theme.dart';
import '../i18n.dart';

/// What the QR box shows when the scanner can't start (no camera, camera blocked, simulator): our own short words,
/// centred with room around them, the same on Android and iPhone.
Widget scannerError(BuildContext context, MobileScannerException error) => scannerErrorFor(
  blocked: t('SprigCast may not use the camera. Type the code instead.'),
  none: t('No camera here. Type the code instead.'),
)(context, error);

/// The same, with this page's own way around a missing camera.
Widget Function(BuildContext, MobileScannerException) scannerErrorFor({
  required String blocked,
  required String none,
}) => (context, error) {
  final denied = error.errorCode == MobileScannerErrorCode.permissionDenied;
  return ColoredBox(
    color: Canopy.chrome,
    child: Center(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Text(
          denied ? blocked : none,
          textAlign: TextAlign.center,
          style: TextStyle(color: Canopy.bright, fontSize: 16, fontWeight: FontWeight.w700, height: 1.4),
        ),
      ),
    ),
  );
};
