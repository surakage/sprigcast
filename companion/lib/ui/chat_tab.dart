// Chat: Twitch, YouTube and Kick in one list (or one place), and a reply bar that sends to All or one place,
// like SprigCast's own chat send menu. Built on the phone chat API (chat.recent, chat.received, chat.send).
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import 'theme.dart';

class ChatTab extends StatefulWidget {
  const ChatTab({super.key, required this.model, this.me});
  final CompanionModel model;

  /// The streamer's name as chat shows it, so lines that mention it are tinted.
  final String? me;

  @override
  State<ChatTab> createState() => _ChatTabState();
}

class _ChatTabState extends State<ChatTab> {
  final text = TextEditingController();
  final scroll = ScrollController();
  String show = 'all';
  String sendTo = 'all';
  bool sending = false;

  CompanionModel get m => widget.model;

  Future<void> _send() async {
    final say = text.text.trim();
    if (say.isEmpty || sending) return;
    setState(() => sending = true);
    try {
      await m.client.ask('chat.send', {'text': say, 'platform': sendTo});
      text.clear();
    } on ApiError catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message), backgroundColor: Canopy.panel));
      }
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> _pickTarget() async {
    final picked = await showModalBottomSheet<String>(
      context: context,
      backgroundColor: Canopy.panel,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: EdgeInsets.all(14),
              child: Text(
                'Send To',
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
              ),
            ),
            for (final p in ['all', ...m.chatPlatforms])
              ListTile(
                leading: p == 'all'
                    ? Icon(Icons.forum_outlined, color: Canopy.bright)
                    : _PlatformMark(platform: p, size: 22),
                title: Text(
                  Canopy.platformName(p),
                  style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
                ),
                trailing: p == sendTo ? Icon(Icons.check_rounded, color: Canopy.bright) : null,
                onTap: () => Navigator.pop(context, p),
              ),
          ],
        ),
      ),
    );
    if (picked != null) setState(() => sendTo = picked);
  }

  bool _mentions(ChatLine line) {
    final me = widget.me;
    return me != null && me.isNotEmpty && line.text.toLowerCase().contains('@${me.toLowerCase()}');
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: m,
      builder: (context, _) {
        final lines = show == 'all' ? m.chat : m.chat.where((l) => l.platform == show).toList();
        final connected = m.link == Link.connected;
        return Column(
          children: [
            // All plus each place share one row evenly, so none is cut off on small phones
            Padding(
              padding: EdgeInsets.fromLTRB(14, 10, 14, 6),
              child: Row(
                children: [
                  for (final (i, p) in ['all', ...m.chatPlatforms].indexed) ...[
                    if (i > 0) SizedBox(width: 6),
                    Expanded(
                      flex: Canopy.platformName(p).length + 4, // longer names get more room, so all read the same size
                      child: Chip2(label: Canopy.platformName(p), on: show == p, onTap: () => setState(() => show = p)),
                    ),
                  ],
                ],
              ),
            ),
            Expanded(
              child: lines.isEmpty
                  ? Center(
                      child: Text(
                        'Chat shows here as it comes in.',
                        style: TextStyle(color: Canopy.muted, fontSize: 16),
                      ),
                    )
                  : ListView.builder(
                      controller: scroll,
                      reverse: true, // newest at the bottom, and it stays there as lines arrive
                      padding: EdgeInsets.fromLTRB(14, 6, 14, 8),
                      itemCount: lines.length,
                      itemBuilder: (context, i) {
                        final line = lines[lines.length - 1 - i];
                        return _Line(line: line, tinted: _mentions(line));
                      },
                    ),
            ),
            Container(
              padding: EdgeInsets.fromLTRB(14, 10, 14, 10),
              decoration: BoxDecoration(
                color: Canopy.chrome,
                border: Border(top: BorderSide(color: Canopy.edge)),
              ),
              child: Row(
                children: [
                  GestureDetector(
                    onTap: _pickTarget,
                    child: Container(
                      padding: EdgeInsets.symmetric(horizontal: 10, vertical: 11),
                      decoration: BoxDecoration(
                        color: Canopy.button,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(color: Canopy.buttonEdge, width: 1.5),
                      ),
                      child: Text(
                        '${Canopy.platformName(sendTo)} ▾',
                        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: Canopy.bright),
                      ),
                    ),
                  ),
                  SizedBox(width: 8),
                  Expanded(
                    child: TextField(
                      controller: text,
                      enabled: connected,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => _send(),
                      maxLength: 500,
                      style: TextStyle(color: Canopy.bright, fontSize: 16),
                      decoration: InputDecoration(
                        isDense: true,
                        counterText: '',
                        hintText: 'Say something…',
                        hintStyle: TextStyle(color: Canopy.muted),
                        filled: true,
                        fillColor: Canopy.chrome,
                        contentPadding: EdgeInsets.symmetric(horizontal: 12, vertical: 12),
                        enabledBorder: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(12),
                          borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
                        ),
                        disabledBorder: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(12),
                          borderSide: BorderSide(color: Canopy.edge, width: 1.5),
                        ),
                        focusedBorder: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(12),
                          borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
                        ),
                      ),
                    ),
                  ),
                  SizedBox(width: 8),
                  // Send is Chat's job colour (lime), not Go green
                  Material(
                    color: Canopy.chat.fill,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                      side: BorderSide(color: Canopy.chat.edge, width: 1.5),
                    ),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: connected && !sending ? _send : null,
                      child: SizedBox(
                        width: 44,
                        height: 44,
                        child: Icon(Icons.send_rounded, color: Canopy.chat.ink, size: 22),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}

class _PlatformMark extends StatelessWidget {
  const _PlatformMark({required this.platform, this.size = 20});
  final String platform;
  final double size;

  @override
  Widget build(BuildContext context) {
    const known = {'twitch', 'youtube', 'kick'};
    if (!known.contains(platform)) {
      return Icon(Icons.forum_outlined, size: size, color: Canopy.muted);
    }
    // Official logos (shapes from Simple Icons, CC0) on their own brand colours: assets/brand/<platform>.png.
    return Image.asset('assets/brand/$platform.png', width: size, height: size, filterQuality: FilterQuality.medium);
  }
}

class _Line extends StatelessWidget {
  const _Line({required this.line, required this.tinted});
  final ChatLine line;
  final bool tinted;

  @override
  Widget build(BuildContext context) {
    final name = readable(line.color ?? Canopy.platform(line.platform), tinted ? Canopy.selectSoft : Canopy.bg);
    return Container(
      margin: EdgeInsets.only(bottom: 8),
      padding: tinted ? EdgeInsets.symmetric(horizontal: 8, vertical: 6) : EdgeInsets.zero,
      decoration: tinted ? BoxDecoration(color: Canopy.selectSoft, borderRadius: BorderRadius.circular(10)) : null,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: EdgeInsets.only(top: 2),
            child: _PlatformMark(platform: line.platform),
          ),
          SizedBox(width: 8),
          Expanded(
            child: Text.rich(
              TextSpan(
                children: [
                  if (line.user.isNotEmpty)
                    TextSpan(
                      text: line.action ? '${_short(line.user)} ' : '${_short(line.user)}  ',
                      style: TextStyle(fontWeight: FontWeight.w800, color: name),
                    ),
                  TextSpan(
                    text: line.text,
                    style: TextStyle(
                      color: line.notice ? Canopy.muted : (line.action ? name : Canopy.text),
                      fontStyle: line.action || line.notice ? FontStyle.italic : FontStyle.normal,
                    ),
                  ),
                ],
              ),
              style: TextStyle(fontSize: 16, height: 1.35),
            ),
          ),
        ],
      ),
    );
  }
}

/// A very long name is cut with "…" so it never breaks across lines mid-word (iPhone check 2026-12-09).
String _short(String name) => name.characters.length > 20 ? '${name.characters.take(19)}…' : name;
