// The Tip button: opens slothbloom.com/tip (the same page as SprigCast's Support pop-up) in the phone's browser.
// App Store rules allow an outside tip link only on the US storefront, so on iPhone it shows only there
// (Hawthorn's "sprigcast/storefront" channel answers the storefront's country, or null when unknown).
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'theme.dart';

final tipUrl = Uri.parse('https://slothbloom.com/tip');

const _storefront = MethodChannel('sprigcast/storefront');

Future<bool> tipAllowed(TargetPlatform platform) async {
  if (platform == TargetPlatform.android) return true;
  if (platform != TargetPlatform.iOS) return false;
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
          ? IconButton(
              tooltip: 'Tip',
              icon: Icon(Icons.favorite_border_rounded, color: Canopy.muted),
              onPressed: () => launchUrl(tipUrl, mode: LaunchMode.externalApplication),
            )
          : const SizedBox.shrink(),
    );
  }
}
