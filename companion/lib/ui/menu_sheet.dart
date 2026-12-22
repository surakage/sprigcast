// The violet Menu button's sheet (user 2026-12-12 overhaul): which PC and the Dark Mode toggle, then one round icon
// button per job (Guest green, Send Logs indigo, What's New violet, Updates sky blue, Tip gold, Help blue), the Save Logs On My PC Too
// toggle, and Forget PC on its own in red.
import 'package:flutter/services.dart' show Clipboard, ClipboardData, HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../log.dart';
import '../report_upload.dart';
import '../update_check.dart' show checkForUpdateNow;
import '../main.dart' show look;
import '../whats_new.dart';

import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import 'action_disc.dart';
import 'guest_screen.dart';
import 'theme.dart';
import 'tip.dart';
import '../i18n.dart';

/// Help: the phone app's page on the SprigCast website.
final helpUrl = Uri.parse('https://sprigcast.slothbloom.com/companion');

/// Opens the menu from the bottom of the screen. [onForget] runs after the sheet closes. [model] is null on a phone
/// with no PC linked (user 2026-12-19: phone-only streamers were locked out of Updates and Send Logs): the menu still
/// opens, logs go out through the phone's Share sheet, and the PC-only rows (Save Logs On My PC Too, Forget PC) are left out.
Future<void> showMenuSheet(BuildContext context, CompanionModel? model, [VoidCallback? onForget]) async {
  final forget = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => MenuSheet(model: model),
  );
  if (forget == true) onForget?.call();
}

class MenuSheet extends StatefulWidget {
  const MenuSheet({super.key, this.model});

  /// The linked PC, or null when none is linked.
  final CompanionModel? model;

  @override
  State<MenuSheet> createState() => _MenuSheetState();
}

class _MenuSheetState extends State<MenuSheet> {
  bool sending = false;
  ({bool ok, String words})? sent;

  /// The report number the inbox gave the last Send Logs (shown with a Copy button), or null.
  String? reportId;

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
    widget.model?.logs.arm();
    setState(() {});
  }

  /// The answer shows in the sheet itself (a SnackBar would land behind it). Away from the PC, the logs open in the
  /// phone's Share sheet instead (email, Discord, Drive), so they can still be sent.
  Future<void> _sendNow([RenderBox? from]) async {
    HapticFeedback.lightImpact();
    setState(() {
      sending = true;
      sent = null;
      reportId = null;
    });
    // first straight to the report inbox (user 2026-12-19), so the support team can pull it by its number
    final platform = Theme.of(context).platform == TargetPlatform.iOS ? 'ios' : 'android';
    try {
      final id = await uploadPhoneLog([
        ...await PhoneLog.all(),
        ...await PhoneLog.screenShareLines(),
      ], platform: platform);
      PhoneLog.add('logs sent to the report inbox as $id');
      if (!mounted) return;
      HapticFeedback.mediumImpact();
      setState(() {
        sending = false;
        sent = (ok: true, words: t('Logs Sent. Your Report Number Is {0}.', [id]));
        reportId = id;
      });
      return;
    } catch (e) {
      PhoneLog.add('logs not sent to the report inbox: $e');
      if (!mounted) return;
    }
    final model = widget.model;
    if (model == null || model.link != Link.connected) {
      final said = await _shareLogs(from);
      if (!mounted) return;
      setState(() {
        sending = false;
        sent = said;
      });
      return;
    }
    final said = await model.logs.sendNow();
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

  /// [from] is the Send Logs button, so the iPad's Share pop-over points at it (else the whole sheet).
  Future<({bool ok, String words})> _shareLogs([RenderBox? from]) async {
    final box = from ?? context.findRenderObject() as RenderBox?;
    try {
      final file = await PhoneLog.shareFile(buildLabel);
      final r = await SharePlus.instance.share(
        ShareParams(
          files: [XFile(file.path, mimeType: 'text/plain')],
          subject: t('SprigCast Companion logs'),
          sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size,
        ),
      );
      PhoneLog.add('logs shared from the phone (${r.status.name})');
      return (
        ok: r.status != ShareResultStatus.unavailable,
        words: r.status == ShareResultStatus.dismissed
            ? (widget.model == null ? t('Logs Not Shared.') : t('Not Connected To Your PC. Logs Not Shared.'))
            : (widget.model == null
                  ? t('Logs Shared.')
                  : t('Not Connected To Your PC, So The Logs Went Through Share.')),
      );
    } catch (e) {
      PhoneLog.add('logs not shared: $e');
      return (ok: false, words: t("Couldn't Share The Logs: {0}", [e]));
    }
  }

  bool looking = false;

  /// Menu > Updates: looks right away; a newer copy opens the pop-up, anything else answers here.
  Future<void> _checkUpdates() async {
    HapticFeedback.lightImpact();
    setState(() {
      looking = true;
      sent = null;
    });
    final words = await checkForUpdateNow(context, platform: Theme.of(context).platform);
    if (!mounted) return;
    setState(() {
      looking = false;
      if (words != null) sent = (ok: words == t('You Have The Newest Version.'), words: words);
    });
  }

  Future<bool>? tip;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    tip ??= tipAllowed(Theme.of(context).platform);
  }

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    final gap = SizedBox(height: tight ? 10 : 14);
    final pc = widget.model;
    final link = pc?.link ?? Link.unpaired;
    final linkWords = switch (link) {
      Link.connected => t('My PC · Connected'),
      Link.connecting => t('My PC · Connecting…'),
      Link.reconnecting when pc?.pcClosed ?? false => t("My PC · SprigCast Isn't Open"),
      Link.reconnecting => t('My PC · Trying Again…'),
      Link.needsWifi => t('My PC · Needs Wi-Fi'),
      _ => t('No PC Paired'),
    };
    final disc = tight ? 50.0 : 56.0;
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
              SizedBox(height: 12),
              // which PC, and the Dark Mode toggle beside it
              Row(
                children: [
                  Icon(
                    Icons.desktop_windows_rounded,
                    size: 22,
                    color: link == Link.connected ? Canopy.accent : Canopy.muted,
                  ),
                  SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      linkWords,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                    ),
                  ),
                  Semantics(
                    toggled: _dark,
                    label: t('Dark Mode'),
                    excludeSemantics: true,
                    child: Tooltip(
                      message: t('Dark Mode'),
                      child: InkWell(
                        key: const Key('darkMode'),
                        borderRadius: BorderRadius.circular(18),
                        onTap: () => _setDark(!_dark),
                        child: Padding(
                          padding: EdgeInsets.all(4),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                _dark ? Icons.dark_mode_rounded : Icons.light_mode_rounded,
                                color: Canopy.bright,
                                size: 22,
                              ),
                              SizedBox(width: 8),
                              CanopyToggle(value: _dark),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
              gap,
              // one round button per job (user 2026-12-12: icons instead of text, SprigCast colour code)
              FutureBuilder<bool>(
                future: tip,
                builder: (context, snap) {
                  final jobs = <Widget>[
                    ActionDisc(
                      key: const Key('menuGuest'),
                      icon: Icons.group_add_rounded,
                      label: t('Guest'),
                      color: Canopy.save.edge,
                      size: disc,
                      onTap: () {
                        final nav = Navigator.of(context);
                        nav.pop();
                        nav.push(MaterialPageRoute(builder: (_) => const GuestScreen()));
                      },
                    ),
                    Builder(
                      builder: (button) => ActionDisc(
                        key: const Key('menuSendLogs'),
                        icon: sending ? Icons.hourglass_top_rounded : Icons.description_rounded,
                        label: sending ? t('Sending…') : t('Send Logs'),
                        color: Canopy.logs,
                        size: disc,
                        onTap: sending ? null : () => _sendNow(button.findRenderObject() as RenderBox?),
                      ),
                    ),
                    ActionDisc(
                      key: const Key('menuWhatsNew'),
                      icon: Icons.auto_awesome_rounded,
                      label: t("What's New"),
                      color: Canopy.menu,
                      size: disc,
                      onTap: () => showWhatsNew(context),
                    ),
                    ActionDisc(
                      key: const Key('menuUpdates'),
                      icon: looking ? Icons.hourglass_top_rounded : Icons.system_update_rounded,
                      label: looking ? t('Looking…') : t('Updates'),
                      color: Canopy.apply.fill,
                      size: disc,
                      onTap: looking ? null : _checkUpdates,
                    ),
                    if (snap.data == true)
                      ActionDisc(
                        key: const Key('menuTip'),
                        icon: Icons.favorite_rounded,
                        label: t('Tip'),
                        color: Canopy.tip.$1,
                        size: disc,
                        onTap: () => launchUrl(tipUrl, mode: LaunchMode.externalApplication),
                      ),
                    ActionDisc(
                      key: const Key('menuHelp'),
                      icon: Icons.help_rounded,
                      label: t('Help'),
                      color: Canopy.details,
                      size: disc,
                      onTap: () => launchUrl(helpUrl, mode: LaunchMode.externalApplication),
                    ),
                  ];
                  // even rows (one was left alone on a second row): all in one where they fit, else two
                  return LayoutBuilder(
                    builder: (context, box) {
                      final across = box.maxWidth >= jobs.length * 80 ? jobs.length : (jobs.length / 2).ceil();
                      return Column(
                        children: [
                          for (var i = 0; i < jobs.length; i += across) ...[
                            if (i > 0) const SizedBox(height: 8),
                            DiscRow(children: jobs.skip(i).take(across).toList()),
                          ],
                        ],
                      );
                    },
                  );
                },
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
                    // the number to give support (Discord, email): one tap copies it
                    if (reportId case final id?)
                      SizedBox(
                        width: 44,
                        height: 44,
                        child: IconButton(
                          key: const Key('copyReportId'),
                          tooltip: t('Copy'),
                          padding: EdgeInsets.zero,
                          icon: Icon(Icons.copy_rounded, size: 20, color: Canopy.bright),
                          onPressed: () {
                            HapticFeedback.selectionClick();
                            Clipboard.setData(ClipboardData(text: id));
                            setState(() => sent = (ok: true, words: t('Copied {0}.', [id])));
                          },
                        ),
                      ),
                  ],
                ),
              ],
              if (pc != null) ...[
                gap,
                Section(
                  child: _ToggleRow(
                    icon: Icons.upload_file_rounded,
                    label: t('Save Logs On My PC Too'),
                    note: t('Helps fix problems. Off unless you turn it on.'),
                    value: PhoneLog.sendToPc.value,
                    onChanged: _setSendLogs,
                  ),
                ),
              ],
              gap,
              Section(child: _LanguageRow(onPicked: () => setState(() {}))),
              gap,
              // Forget sits on its own, in red, so it is never hit by mistake
              if (pc != null) ...[
                Center(
                  child: ActionDisc(
                    key: const Key('menuForget'),
                    icon: Icons.link_off_rounded,
                    label: t('Forget PC'),
                    color: Canopy.remove.fill,
                    size: disc,
                    onTap: () => Navigator.pop(context, true),
                  ),
                ),
                SizedBox(height: 8),
              ],
              Text(
                buildLabel,
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// An icon, a Title Case label with a short muted line under it, and the brand toggle at the end.
/// Language: the phone's own (the default, user 2026-12-18) or English, Español, Français. Takes effect at once.
class _LanguageRow extends StatelessWidget {
  const _LanguageRow({required this.onPicked});
  final VoidCallback onPicked;

  static String _name(String pick) => pick == 'system' ? t("Phone's Language") : appLanguages[pick] ?? pick;

  Future<void> _choose(BuildContext context) async {
    final picked = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Canopy.panel,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final pick in ['system', ...appLanguages.keys])
              ListTile(
                key: Key('lang_$pick'),
                leading: Icon(
                  pick == langPick ? Icons.check_circle_rounded : Icons.circle_outlined,
                  color: pick == langPick ? Canopy.add : Canopy.muted,
                ),
                title: Text(
                  _name(pick),
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                ),
                subtitle: pick == 'system'
                    ? Text(
                        appLanguages[phoneLanguage()] ?? 'English',
                        style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                      )
                    : null,
                onTap: () => Navigator.pop(context, pick),
              ),
            SizedBox(height: 8),
          ],
        ),
      ),
    );
    if (picked == null || picked == langPick) return;
    await pickLanguage(picked);
    onPicked();
  }

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: '${t('Language')}, ${_name(langPick)}',
      excludeSemantics: true,
      child: InkWell(
        key: const Key('menuLanguage'),
        borderRadius: BorderRadius.circular(12),
        onTap: () => _choose(context),
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: 4),
          child: Row(
            children: [
              Icon(Icons.translate_rounded, color: Canopy.bright, size: 24),
              SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      t('Language'),
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                    ),
                    Text(
                      _name(langPick),
                      style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                    ),
                  ],
                ),
              ),
              Icon(Icons.chevron_right_rounded, color: Canopy.muted),
            ],
          ),
        ),
      ),
    );
  }
}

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
                    t("What's New"),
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
            child: CanopyButton.job(Canopy.save, label: t('Got It'), onTap: () => Navigator.pop(context)),
          ),
        ],
      ),
    ),
  ),
);
