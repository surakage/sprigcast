// The violet Menu button's sheet, in the SprigCast V1 look: titled cards with visible edges, one colour per job
// (green for on, blue for "do it now", red for Forget), Title Case words, and a plain Dark Mode toggle.
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../log.dart';
import '../main.dart' show look;
import '../whats_new.dart';
import 'guest_screen.dart';
import 'theme.dart';

/// Opens the menu from the bottom of the screen. [onForget] runs after the sheet closes.
Future<void> showMenuSheet(BuildContext context, CompanionModel model, VoidCallback onForget) async {
  final forget = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => MenuSheet(model: model),
  );
  if (forget == true) onForget();
}

class MenuSheet extends StatefulWidget {
  const MenuSheet({super.key, required this.model});
  final CompanionModel model;

  @override
  State<MenuSheet> createState() => _MenuSheetState();
}

class _MenuSheetState extends State<MenuSheet> {
  bool sending = false;
  ({bool ok, String words})? sent;

  /// Dark now: the saved pick, or the phone's own look until one is picked.
  bool get _dark => look.value == 'system'
      ? WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark
      : look.value == 'dark';

  void _setDark(bool on) {
    HapticFeedback.selectionClick();
    look.value = on ? 'dark' : 'light';
    setState(() {});
  }

  void _setSendLogs(bool on) {
    HapticFeedback.selectionClick();
    PhoneLog.sendToPc.value = on;
    if (on) PhoneLog.unsent.addAll(PhoneLog.recent);
    widget.model.logs.arm();
    setState(() {});
  }

  /// The answer shows in the sheet itself (a SnackBar would land behind it).
  Future<void> _sendNow() async {
    HapticFeedback.lightImpact();
    setState(() {
      sending = true;
      sent = null;
    });
    final said = await widget.model.logs.sendNow();
    if (!mounted) return;
    if (said.ok) {
      HapticFeedback.mediumImpact();
    } else {
      HapticFeedback.heavyImpact();
    }
    setState(() {
      sending = false;
      sent = said;
    });
  }

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    final gap = SizedBox(height: tight ? 10 : 12);
    return SafeArea(
      top: false,
      child: Container(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.9, maxWidth: 560),
        margin: EdgeInsets.fromLTRB(8, 0, 8, 8),
        decoration: BoxDecoration(
          color: Canopy.chrome,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: Canopy.sectionEdge, width: 1.5),
        ),
        child: SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(tight ? 12 : 16, 10, tight ? 12 : 16, tight ? 12 : 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  width: 40,
                  height: 5,
                  decoration: BoxDecoration(color: Canopy.edge, borderRadius: BorderRadius.circular(3)),
                ),
              ),
              SizedBox(height: 10),
              Row(
                children: [
                  const HeaderDisc(fill: Canopy.menu, icon: Icons.menu_rounded, iconColor: Colors.white, size: 34),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Menu',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Close',
                    onPressed: () => Navigator.pop(context),
                    icon: Icon(Icons.close_rounded, color: Canopy.text),
                  ),
                ],
              ),
              gap,
              Section(
                title: 'Look',
                child: _ToggleRow(
                  icon: _dark ? Icons.dark_mode_rounded : Icons.light_mode_rounded,
                  label: 'Dark Mode',
                  note: _dark ? 'Night Canopy' : 'Morning Canopy',
                  value: _dark,
                  onChanged: _setDark,
                ),
              ),
              gap,
              Section(
                title: 'Logs',
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _ToggleRow(
                      icon: Icons.upload_file_rounded,
                      label: 'Send Logs to My PC',
                      note: 'Helps fix problems. Off unless you turn it on.',
                      value: PhoneLog.sendToPc.value,
                      onChanged: _setSendLogs,
                    ),
                    SizedBox(height: 10),
                    CanopyButton.job(
                      Canopy.apply,
                      label: sending ? 'Sending…' : 'Send Logs Now',
                      onTap: sending ? null : _sendNow,
                    ),
                    if (sent case final r?) ...[
                      SizedBox(height: 8),
                      Row(
                        key: const Key('logSendResult'),
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(
                            r.ok ? Icons.check_circle_rounded : Icons.error_outline_rounded,
                            size: 18,
                            color: r.ok ? Canopy.add : Canopy.remove.fill,
                          ),
                          SizedBox(width: 6),
                          Expanded(
                            child: Text(
                              r.words,
                              style: TextStyle(color: Canopy.bright, fontSize: 14, fontWeight: FontWeight.w700),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
              gap,
              Section(
                title: 'About',
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      buildLabel,
                      style: TextStyle(color: Canopy.text, fontSize: 14.5, fontWeight: FontWeight.w700),
                    ),
                    SizedBox(height: 10),
                    CanopyButton.job(Canopy.apply, label: "What's New", onTap: () => showWhatsNew(context)),
                  ],
                ),
              ),
              gap,
              CanopyButton.job(
                Canopy.apply,
                label: 'Join A Stream As A Guest',
                onTap: () {
                  final nav = Navigator.of(context);
                  nav.pop();
                  nav.push(MaterialPageRoute(builder: (_) => const GuestScreen()));
                },
              ),
              gap,
              CanopyButton.job(Canopy.remove, label: 'Forget This PC', onTap: () => Navigator.pop(context, true)),
            ],
          ),
        ),
      ),
    );
  }
}

/// An icon, a Title Case label with a short muted line under it, and the brand toggle at the end.
class _ToggleRow extends StatelessWidget {
  const _ToggleRow({required this.icon, required this.label, this.note, required this.value, required this.onChanged});
  final IconData icon;
  final String label;
  final String? note;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      toggled: value,
      label: label,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () => onChanged(!value),
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: 4),
          child: Row(
            children: [
              Icon(icon, color: Canopy.bright, size: 24),
              SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                    ),
                    if (note != null)
                      Text(
                        note!,
                        style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                      ),
                  ],
                ),
              ),
              SizedBox(width: 10),
              CanopyToggle(value: value),
            ],
          ),
        ),
      ),
    );
  }
}

/// The on/off pill: green (the "keep" job colour) with the knob right when on, the button colour when off.
class CanopyToggle extends StatelessWidget {
  const CanopyToggle({super.key, required this.value});
  final bool value;

  @override
  Widget build(BuildContext context) {
    return AnimatedContainer(
      duration: const Duration(milliseconds: 180),
      curve: Curves.easeOut,
      width: 54,
      height: 32,
      padding: EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: value ? Canopy.save.fill : Canopy.button,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: value ? Canopy.save.edge : Canopy.buttonEdge, width: 1.5),
      ),
      child: AnimatedAlign(
        duration: const Duration(milliseconds: 180),
        curve: Curves.easeOut,
        alignment: value ? Alignment.centerRight : Alignment.centerLeft,
        child: Container(
          width: 23,
          height: 23,
          decoration: BoxDecoration(color: value ? Canopy.save.ink : Canopy.bright, shape: BoxShape.circle),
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
  builder: (context) => SafeArea(
    top: false,
    child: Container(
      constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85, maxWidth: 560),
      margin: EdgeInsets.fromLTRB(8, 0, 8, 8),
      decoration: BoxDecoration(
        color: Canopy.chrome,
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      // the notes scroll; Got It always stays in sight, even on the 4-inch iPhone SE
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
                    "What's New",
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
                  ),
                  SizedBox(height: 4),
                  Text(buildLabel, style: TextStyle(color: Canopy.muted, fontSize: 13.5)),
                  for (final note in whatsNew.take(3)) ...[
                    SizedBox(height: 12),
                    Section(
                      title: note.title,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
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
            child: CanopyButton.job(Canopy.save, label: 'Got It', onTap: () => Navigator.pop(context)),
          ),
        ],
      ),
    ),
  ),
);
