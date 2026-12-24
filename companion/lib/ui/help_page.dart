// Me > Help And Logs: Pip's tour again, the guide, and what to do when something is wrong: Send Logs, Report A
// Problem with a few words, and My Reports with the answers.
import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../report_upload.dart';
import '../whats_new.dart' show appVersion, buildLabel;
import 'kit.dart';
import 'theme.dart';
import 'tip.dart';
import 'tour.dart';

/// Help: the phone app's page on the SprigCast website.
final helpUrl = Uri.parse('https://sprigcast.slothbloom.com/companion');

/// How sending the logs went; [id] is the report number when the report inbox took them.
typedef LogsSent = ({bool ok, String words, String? id});

/// Sends the phone's log: to the report inbox (user 2026-12-19), else to the PC, else through the phone's Share.
/// [from] is the row that was tapped, so the iPad's Share pop-over points at it.
Future<LogsSent> sendLogs(BuildContext context, CompanionModel? model, {String note = '', RenderBox? from}) async {
  final platform = Theme.of(context).platform == TargetPlatform.iOS ? 'ios' : 'android';
  try {
    final id = await uploadPhoneLog(
      [...await PhoneLog.all(), ...await PhoneLog.screenShareLines()],
      platform: platform,
      note: note,
    );
    PhoneLog.add('logs sent to the report inbox as $id');
    return (ok: true, words: t('Logs Sent. Your Report Number Is {0}.', [id]), id: id);
  } catch (e) {
    PhoneLog.add('logs not sent to the report inbox: $e');
  }
  // the words can only go to the inbox: say so instead of dropping them
  if (note.trim().isNotEmpty) {
    return (ok: false, words: t("Couldn't Reach The Report Inbox. Check Your Connection And Try Again."), id: null);
  }
  if (model != null && model.link == Link.connected) {
    final said = await model.logs.sendNow();
    return (ok: said.ok, words: said.words, id: null);
  }
  try {
    final file = await PhoneLog.shareFile(buildLabel);
    final r = await SharePlus.instance.share(
      ShareParams(
        files: [XFile(file.path, mimeType: 'text/plain')],
        subject: t('SprigCast Companion logs'),
        sharePositionOrigin: from == null || !from.attached ? null : from.localToGlobal(Offset.zero) & from.size,
      ),
    );
    PhoneLog.add('logs shared from the phone (${r.status.name})');
    return (
      ok: r.status == ShareResultStatus.success,
      words: r.status == ShareResultStatus.dismissed
          ? (model == null ? t('Logs Not Shared.') : t('Not Connected To Your PC. Logs Not Shared.'))
          : (model == null ? t('Logs Shared.') : t('Not Connected To Your PC, So The Logs Went Through Share.')),
      id: null,
    );
  } catch (e) {
    PhoneLog.add('logs not shared: $e');
    return (ok: false, words: t("Couldn't Share The Logs: {0}", [e]), id: null);
  }
}

class HelpPage extends StatefulWidget {
  const HelpPage({super.key, this.model});
  final CompanionModel? model;

  @override
  State<HelpPage> createState() => _HelpPageState();
}

class _HelpPageState extends State<HelpPage> {
  bool _sending = false, _tip = false;
  LogsSent? _sent;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    tipAllowed(Theme.of(context).platform).then((yes) {
      if (mounted && yes != _tip) setState(() => _tip = yes);
    });
  }

  Future<void> _send(RenderBox? from) async {
    Buzz.lightImpact();
    setState(() {
      _sending = true;
      _sent = null;
    });
    final r = await sendLogs(context, widget.model, from: from);
    if (!mounted) return;
    r.ok ? Buzz.mediumImpact() : Buzz.heavyImpact();
    setState(() {
      _sending = false;
      _sent = r;
    });
  }

  Future<void> _report() async {
    final r = await showKitSheet<LogsSent>(context, (_) => ReportSheet(model: widget.model));
    if (r != null && mounted) setState(() => _sent = r);
  }

  @override
  Widget build(BuildContext context) {
    final tight = small(context);
    final tile = tight ? 30.0 : 36.0;
    return KitPage(
      title: t('Help And Logs'),
      child: EvenPage(
        rows: roomyRows(context),
        children: [
          Group(
            label: t('Learn'),
            child: ListCard(
              children: [
                if (tourHosts > 0)
                  KitRow(
                    key: const Key('replayTour'),
                    leading: KitTile(Icons.explore_rounded, Canopy.add, size: tile),
                    title: t('Replay The Tour'),
                    sub: t('Pip shows you around again'),
                    onTap: () {
                      Navigator.of(context).popUntil((r) => r.isFirst);
                      tourWanted.value++;
                    },
                  ),
                KitRow(
                  key: const Key('menuHelp'),
                  leading: KitTile(Icons.help_rounded, Canopy.details, size: tile),
                  title: t('Help Guide'),
                  sub: t('Opens slothbloom.com'),
                  onTap: () => launchUrl(helpUrl, mode: LaunchMode.externalApplication),
                ),
              ],
            ),
          ),
          Group(
            label: t('Something Wrong?'),
            rows: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                ListCard(
                  children: [
                    Builder(
                      builder: (row) => KitRow(
                        key: const Key('menuSendLogs'),
                        leading: KitTile(
                          _sending ? Icons.hourglass_top_rounded : Icons.description_rounded,
                          Canopy.logs,
                          size: tile,
                        ),
                        title: _sending ? t('Sending…') : t('Send Logs'),
                        sub: t('Sends what happened, nothing private'),
                        onTap: _sending ? null : () => _send(row.findRenderObject() as RenderBox?),
                      ),
                    ),
                    KitRow(
                      key: const Key('reportProblem'),
                      leading: KitTile(Icons.flag_rounded, Canopy.standBy, size: tile),
                      title: t('Report A Problem'),
                      sub: t('Tell us what went wrong'),
                      onTap: _sending ? null : _report,
                    ),
                    KitRow(
                      key: const Key('myReports'),
                      leading: KitTile(Icons.forum_rounded, Canopy.camera, size: tile),
                      title: t('My Reports'),
                      sub: t('See replies to what you sent'),
                      onTap: () => openPage(context, const MyReportsPage()),
                    ),
                  ],
                ),
                if (_sent case final r?) ...[const SizedBox(height: 8), SentLine(r)],
              ],
            ),
          ),
          if (_tip)
            ListCard(
              children: [
                KitRow(
                  leading: KitTile(Icons.favorite_rounded, Canopy.tip.$1, size: tile),
                  title: t('Tip SlothBloom'),
                  sub: t('Keeps SprigCast free'),
                  onTap: () => launchUrl(tipUrl, mode: LaunchMode.externalApplication),
                ),
              ],
            ),
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Image.asset('assets/pip/hello.png', height: tight ? 44 : 84),
              const SizedBox(width: 12),
              Flexible(
                child: Text(
                  '${t('Version {0}', [appVersion])}\n${t('Made with care by SlothBloom')}',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13.5, height: 1.4, color: Canopy.muted),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// How it went, and the report number with its Copy.
class SentLine extends StatefulWidget {
  const SentLine(this.sent, {super.key});
  final LogsSent sent;

  @override
  State<SentLine> createState() => _SentLineState();
}

class _SentLineState extends State<SentLine> {
  bool _copied = false;

  @override
  void didUpdateWidget(SentLine old) {
    super.didUpdateWidget(old);
    if (old.sent != widget.sent) _copied = false;
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.sent;
    return Row(
      key: const Key('logSendResult'),
      children: [
        Icon(
          r.ok ? Icons.check_circle_rounded : Icons.error_outline_rounded,
          size: 18,
          color: r.ok ? Canopy.add : Canopy.bad,
        ),
        const SizedBox(width: 6),
        Expanded(
          child: Text(
            _copied ? t('Copied {0}.', [r.id]) : r.words,
            style: TextStyle(color: Canopy.bright, fontSize: 14, fontWeight: FontWeight.w700),
          ),
        ),
        if (r.id case final id?)
          IconButton(
            key: const Key('copyReportId'),
            tooltip: t('Copy'),
            icon: Icon(Icons.copy_rounded, size: 20, color: Canopy.bright),
            onPressed: () {
              Buzz.selectionClick();
              Clipboard.setData(ClipboardData(text: id));
              setState(() => _copied = true);
            },
          ),
      ],
    );
  }
}

/// Report A Problem: a few words, sent with the logs; the answer shows in My Reports.
class ReportSheet extends StatefulWidget {
  const ReportSheet({super.key, this.model});
  final CompanionModel? model;

  @override
  State<ReportSheet> createState() => _ReportSheetState();
}

class _ReportSheetState extends State<ReportSheet> {
  final _words = TextEditingController();
  bool _sending = false;
  LogsSent? _failed;

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    setState(() {
      _sending = true;
      _failed = null;
    });
    final r = await sendLogs(context, widget.model, note: _words.text);
    if (!mounted) return;
    if (r.ok) return Navigator.pop(context, r);
    setState(() {
      _sending = false;
      _failed = r;
    });
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: _words,
    builder: (context, _) => KitSheet(
      title: t('Report A Problem'),
      bottom: BigButton(
        key: const Key('reportSend'),
        label: _sending ? t('Sending…') : t('Send'),
        job: Canopy.save,
        onTap: _sending || _words.text.trim().isEmpty ? null : _send,
      ),
      children: [
        TextField(
          key: const Key('reportWords'),
          controller: _words,
          minLines: 4,
          maxLines: 6,
          maxLength: 2000,
          textCapitalization: TextCapitalization.sentences,
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w600),
          decoration: kitBox(hint: t('What happened, and what were you doing?')),
        ),
        Text(
          t("The app's logs go with it. They never hold chat, names or keys."),
          style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
        ),
        if (_failed case final f?) SentLine(f),
      ],
    ),
  );
}

/// My Reports: what this phone sent, where each one is, and the answers.
class MyReportsPage extends StatefulWidget {
  const MyReportsPage({super.key});

  @override
  State<MyReportsPage> createState() => _MyReportsPageState();
}

class _MyReportsPageState extends State<MyReportsPage> {
  late Future<List<Map>> _all = _ask();

  static Future<List<Map>> _ask() async {
    final got = await askMyReports('');
    return [
      for (final r in got is List ? got : const [])
        if (r is Map) r,
    ];
  }

  void _again() => setState(() => _all = _ask());

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('My Reports'),
    child: FutureBuilder<List<Map>>(
      future: _all,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return Center(child: CircularProgressIndicator(color: Canopy.accent));
        }
        if (snap.hasError) {
          return PipNote(
            pip: 'garden-check',
            title: t("Couldn't Reach The Report Inbox"),
            action: BigButton(label: t('Try Again'), onTap: _again),
          );
        }
        final all = snap.data ?? const [];
        if (all.isEmpty) {
          return PipNote(
            pip: 'idle',
            title: t('Nothing Sent Yet'),
            text: t('Send Logs and Report A Problem show here, with our answers.'),
          );
        }
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            ListCard(
              children: [
                for (final r in all)
                  KitRow(
                    key: Key('report-${r['id']}'),
                    title: '${r['title'] ?? ''}'.isEmpty ? '${r['id']}' : '${r['title']}',
                    sub: '${r['id']} · ${r['date'] ?? ''}',
                    keepSub: true,
                    value: r['unread'] == true ? t('New Answer') : reportStatus('${r['status']}'),
                    onTap: () async {
                      await openPage(context, ReportPage(id: '${r['id']}'));
                      if (mounted) _again();
                    },
                  ),
              ],
            ),
          ],
        );
      },
    ),
  );
}

String reportStatus(String s) => switch (s) {
  'in_review' => t('In Review'),
  'answered' => t('Answered'),
  'fixed' => t('Fixed'),
  _ => t('Sent'),
};

/// One report: the messages back and forth, and a box to write back.
class ReportPage extends StatefulWidget {
  const ReportPage({super.key, required this.id});
  final String id;

  @override
  State<ReportPage> createState() => _ReportPageState();
}

class _ReportPageState extends State<ReportPage> {
  Map? _report;
  bool _busy = true, _failed = false;
  final _words = TextEditingController();

  @override
  void initState() {
    super.initState();
    _go();
  }

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  Future<void> _go({String? text}) async {
    setState(() {
      _busy = true;
      _failed = false;
    });
    try {
      final got = await askMyReports('/${widget.id}', text: text);
      if (!mounted) return;
      if (got is Map) _report = got;
      if (text != null) _words.clear();
    } catch (_) {
      _failed = true;
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final r = _report;
    final messages = [
      for (final m in (r?['messages'] as List?) ?? const [])
        if (m is Map) m,
    ];
    return KitPage(
      title: widget.id,
      bottom: r == null
          ? null
          : ListenableBuilder(
              listenable: _words,
              builder: (context, _) => TextField(
                key: const Key('reportReply'),
                controller: _words,
                minLines: 1,
                maxLines: 4,
                maxLength: 2000,
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w600),
                decoration: kitBox(
                  hint: t('Write back'),
                  counter: '',
                  suffix: IconButton(
                    tooltip: t('Send'),
                    icon: Icon(Icons.send_rounded, color: Canopy.accent),
                    onPressed: _busy || _words.text.trim().isEmpty ? null : () => _go(text: _words.text.trim()),
                  ),
                ),
              ),
            ),
      child: r == null
          ? _failed
                ? PipNote(
                    pip: 'garden-check',
                    title: t("Couldn't Reach The Report Inbox"),
                    action: BigButton(label: t('Try Again'), onTap: _go),
                  )
                : Center(child: CircularProgressIndicator(color: Canopy.accent))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(
                  '${reportStatus('${r['status']}')} · ${r['date'] ?? ''}',
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800, fontSize: 14),
                ),
                if (_failed) ...[
                  const SizedBox(height: 8),
                  Text(
                    t("Couldn't Send. Try Again."),
                    style: TextStyle(color: Canopy.bad, fontWeight: FontWeight.w800, fontSize: 14),
                  ),
                ],
                if (messages.isEmpty) ...[
                  const SizedBox(height: 12),
                  Text(
                    t('Your logs arrived. An answer shows here.'),
                    style: TextStyle(color: Canopy.text, fontSize: 15.5),
                  ),
                ],
                for (final m in messages) ...[
                  const SizedBox(height: 10),
                  Align(
                    alignment: m['from'] == 'you' ? Alignment.centerRight : Alignment.centerLeft,
                    child: ConstrainedBox(
                      constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.8),
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                        decoration: BoxDecoration(
                          color: m['from'] == 'you' ? Canopy.button : Canopy.section,
                          borderRadius: BorderRadius.circular(16),
                          border: Border.all(color: Canopy.sectionEdge),
                        ),
                        child: Text(
                          '${m['text'] ?? ''}',
                          style: TextStyle(color: Canopy.bright, fontSize: 15.5, height: 1.35),
                        ),
                      ),
                    ),
                  ),
                ],
              ],
            ),
    );
  }
}
