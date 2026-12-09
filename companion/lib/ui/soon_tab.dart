import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// A tab whose job comes in a later build: says plainly what it will do.
class SoonTab extends StatelessWidget {
  const SoonTab({super.key, required this.icon, required this.title, required this.text});
  final IconData icon;
  final String title, text;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 56, color: Canopy.muted),
            const SizedBox(height: 14),
            Text(
              title,
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: Canopy.bright),
            ),
            const SizedBox(height: 8),
            Text(
              text,
              textAlign: TextAlign.center,
              style: const TextStyle(color: Canopy.muted, fontSize: 15, height: 1.4),
            ),
          ],
        ),
      ),
    );
  }
}
