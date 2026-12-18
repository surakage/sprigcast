// The Tip button: opens slothbloom.com/tip (the same page as SprigCast's Support pop-up) in the phone's browser.
// App Store rules allow an outside tip link only on the US storefront, so on iPhone it shows only there
// (Hawthorn's "sprigcast/storefront" channel answers the storefront's country, or null when unknown). The Google
// Play copy and the App Store upload (v1, user's choice) have no Tip heart.
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'theme.dart';
import '../i18n.dart';

final tipUrl = Uri.parse('https://slothbloom.com/tip');

const _storefront = MethodChannel('sprigcast/storefront');

/// Which copy this is: 'play' for the Google Play bundle (CI --dart-define=STORE=play), 'appstore' for App Store /
/// TestFlight uploads (--dart-define=STORE=appstore), empty for the website APK and builds from the Mac.
const store = String.fromEnvironment('STORE');

Future<bool> tipAllowed(TargetPlatform platform) async {
  // Google Play's payment rules don't clearly allow an outside tip link, so the Play copy leaves it out
  if (platform == TargetPlatform.android) return store != 'play';
  if (platform != TargetPlatform.iOS) return false;
  // The first App Store review goes without a tip link (Apple turned down a US tip link in Aug 2026)
  if (store == 'appstore') return false;
  try {
    return await _storefront.invokeMethod<String>('countryCode') == 'USA';
  } catch (_) {
    return false; // unknown: hide it
  }
}

class TipButton extends StatefulWidget {
  const TipButton({super.key});

  @override
  State<TipButton> createState() => _TipButtonState();
}

class _TipButtonState extends State<TipButton> {
  Future<bool>? allowed;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    allowed ??= tipAllowed(Theme.of(context).platform);
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<bool>(
      future: allowed,
      builder: (context, snap) => snap.data == true
          ? Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4),
              child: Tooltip(
                message: t('Tip'),
                child: InkWell(
                  customBorder: const CircleBorder(),
                  onTap: () => launchUrl(tipUrl, mode: LaunchMode.externalApplication),
                  // No job colour on the sheet yet, so a plain pearl disc (never pink: that's On Air).
                  child: const HeaderDisc(
                    fill: Canopy.pearl,
                    icon: Icons.favorite_border_rounded,
                    iconColor: Canopy.pearlText,
                  ),
                ),
              ),
            )
          : const SizedBox.shrink(),
    );
  }
}
