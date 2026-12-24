// Me > Updates: is this the newest copy (asked again each time the page opens), what's new, what the PC has, and
// whether to be told about new copies.
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../update_check.dart';
import '../whats_new.dart';
import 'kit.dart';
import 'raised.dart';
import 'theme.dart';

class UpdatesPage extends StatefulWidget {
  const UpdatesPage({super.key, this.model, this.check});
  final CompanionModel? model;

  /// Tests: the check (default: the store's).
  final Future<String?> Function(BuildContext)? check;

  @override
  State<UpdatesPage> createState() => _UpdatesPageState();
}

class _UpdatesPageState extends State<UpdatesPage> {
  bool _looking = false;
  String? _said;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _look());
  }

  Future<void> _look() async {
    if (_looking || !mounted) return;
    setState(() => _looking = true);
    final words = await (widget.check ?? (c) => checkForUpdateNow(c, platform: Theme.of(c).platform))(context);
    if (!mounted) return;
    setState(() {
      _looking = false;
      _said = words;
    });
  }

  static const _icons = [
    (Icons.star_rounded, Canopy.standBy),
    (Icons.sensors_rounded, Canopy.add),
    (Icons.lock_rounded, Canopy.logs),
  ];

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final newest = _said == t('You Have The Newest Version.');
    final m = widget.model;
    final note = whatsNew.first;
    return KitPage(
      title: t('Updates'),
      child: ListenableBuilder(
        listenable: Listenable.merge([feel, ?m]),
        builder: (context, _) => EvenPage(
          children: [
            Column(
              children: [
                KitTile(
                  _looking || newest ? Icons.system_update_rounded : Icons.info_rounded,
                  Canopy.apply.edge,
                  size: tight ? 46 : 72,
                ),
                SizedBox(height: tight ? 6 : 12),
                Text(
                  _looking
                      ? t('Looking…')
                      : newest
                      ? t("You're Up To Date")
                      : _said ?? t('Update Ready'),
                  key: const Key('updateSaid'),
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontWeight: FontWeight.w800,
                    fontSize: _looking || newest || _said == null ? 21 : 16.5,
                    color: Canopy.bright,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  buildLabel,
                  textAlign: TextAlign.center,
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, color: Canopy.muted),
                ),
              ],
            ),
            Group(
              label: t("What's New"),
              child: ListCard(
                children: [
                  for (final (i, line) in note.lines.take(tight ? 2 : 3).indexed)
                    KitRow(
                      leading: KitTile(_icons[i].$1, _icons[i].$2, size: tight ? 28 : 36),
                      title: line.split(': ').first.trim(),
                      sub: line.contains(': ') ? _capital(line.substring(line.indexOf(': ') + 2)) : null,
                    ),
                  KitRow(key: const Key('menuWhatsNew'), title: t('See All'), onTap: () => showWhatsNew(context)),
                ],
              ),
            ),
            Group(
              label: t('Your Setup'),
              child: ListCard(
                children: [
                  if (m != null)
                    KitRow(
                      title: t('My PC Has'),
                      value: m.link == Link.connected && m.pcVersion.isNotEmpty
                          ? (m.pcBuild.isEmpty ? m.pcVersion : m.pcBuild)
                          : t('Not Connected'),
                    ),
                  SwitchRow(
                    key: const Key('tellUpdates'),
                    title: t('Tell Me About Updates'),
                    value: feel.tellUpdates,
                    onChanged: (v) => feel.set(tellUpdates: v),
                  ),
                ],
              ),
            ),
            BigButton(
              key: const Key('menuUpdates'),
              label: _looking ? t('Looking…') : t('Check Again'),
              onTap: _looking ? null : _look,
            ),
          ],
        ),
      ),
    );
  }
}

/// The newest notes in a brand card sheet.
Future<void> showWhatsNew(BuildContext context) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  backgroundColor: Colors.transparent,
  builder: (context) => Container(
    constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85, maxWidth: widest),
    decoration: ShapeDecoration(color: Canopy.panel, shape: sheetShape),
    // the notes scroll; Got It always stays in sight, even on the 4-inch iPhone SE
    child: SafeArea(
      top: false,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Flexible(
            child: SingleChildScrollView(
              padding: EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    t("What's New"),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
                  ),
                  SizedBox(height: 4),
                  Text(buildLabel, style: TextStyle(color: Canopy.muted, fontSize: 13.5)),
                  for (final note in whatsNew.take(3)) ...[
                    SizedBox(height: 12),
                    Container(
                      padding: const EdgeInsets.only(top: 10),
                      decoration: BoxDecoration(
                        border: Border(top: BorderSide(color: Canopy.edge)),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            note.title,
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
                          ),
                          const SizedBox(height: 4),
                          for (final line in note.lines)
                            Padding(
                              padding: EdgeInsets.symmetric(vertical: 3),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Padding(
                                    padding: EdgeInsets.only(top: 2, right: 8),
                                    child: Icon(Icons.eco_rounded, size: 16, color: Canopy.save.fill),
                                  ),
                                  Expanded(
                                    child: Text(line, style: TextStyle(color: Canopy.text, fontSize: 15)),
                                  ),
                                ],
                              ),
                            ),
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
          Padding(
            padding: EdgeInsets.fromLTRB(16, 12, 16, 16),
            child: CanopyButton.job(Canopy.save, label: t('Got It'), onTap: () => Navigator.pop(context)),
          ),
        ],
      ),
    ),
  ),
);

String _capital(String s) => s.isEmpty ? s : '${s[0].toUpperCase()}${s.substring(1)}';
