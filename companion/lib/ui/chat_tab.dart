// Chat: Twitch, YouTube and Kick in one list (or one place), and a reply bar that sends to All or one place,
// like SprigCast's own chat send menu. Built on the phone chat API (chat.recent, chat.received, chat.send).
import 'dart:async';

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

  /// Scrolled up to read: the list holds still (these lines) and a "N new" pill takes you back down.
  List<ChatLine>? _held;
  final List<DateTime> _sent = [];
  String _lastSaid = '';

  CompanionModel get m => widget.model;

  @override
  void initState() {
    super.initState();
    scroll.addListener(_onScroll);
    // the status line: how each place's chat is doing, looked at again every 30 s while this tab is open
    _look = Timer.periodic(const Duration(seconds: 30), (_) {
      if (m.link == Link.connected) m.refreshReading();
    });
  }

  Timer? _look;

  @override
  void dispose() {
    _look?.cancel();
    _guardTimer?.cancel();
    scroll.dispose();
    text.dispose();
    super.dispose();
  }

  void _onScroll() {
    // the list is upside down: 0 is the newest line at the bottom
    final up = scroll.hasClients && scroll.offset > 48;
    if (up && _held == null) {
      setState(() => _held = List.of(_shown()));
    } else if (!up && _held != null && scroll.offset <= 4) {
      setState(() => _held = null);
    }
  }

  List<ChatLine> _shown() => show == 'all' ? m.chat : m.chat.where((l) => l.platform == show).toList();

  void _backDown() {
    setState(() => _held = null);
    if (scroll.hasClients) {
      scroll.animateTo(0, duration: const Duration(milliseconds: 280), curve: Curves.easeOutCubic);
    }
  }

  /// A guard against sending the same line twice by accident, or a burst that the places would drop.
  String? _tooFast(String say) {
    final now = DateTime.now();
    _sent.removeWhere((t) => now.difference(t) > const Duration(seconds: 5));
    if (say == _lastSaid && _sent.isNotEmpty) return 'Already Sent';
    if (_sent.length >= 3) {
      final wait = (const Duration(seconds: 5) - now.difference(_sent.first)).inMilliseconds / 1000;
      return 'Sending Too Fast · Wait ${wait.ceil()} s';
    }
    return null;
  }

  /// What the guard says above the send row, for a few seconds.
  String? _guard;
  Timer? _guardTimer;

  void _hold(String words) {
    setState(() => _guard = words);
    _guardTimer?.cancel();
    _guardTimer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) return t.cancel();
      final again = _guard != null && _guard!.startsWith('Sending') ? _tooFast('') : null;
      if (again == null || t.tick >= 5) t.cancel();
      setState(() => _guard = again);
    });
  }

  Future<void> _send() async {
    final say = text.text.trim();
    if (say.isEmpty || sending) return;
    final wait = _tooFast(say);
    if (wait != null) return _hold(wait);
    setState(() => sending = true);
    try {
      await m.client.ask('chat.send', {'text': say, 'platform': sendTo});
      _sent.add(DateTime.now());
      _lastSaid = say;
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

  Widget _list(List<ChatLine> lines) {
    return lines.isEmpty
        ? Center(
            child: Text('Chat shows here as it comes in.', style: TextStyle(color: Canopy.muted, fontSize: 16)),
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
          );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: m,
      builder: (context, _) {
        final live = _shown();
        final lines = _held ?? live;
        final held = _held;
        final health = chatHealth(m.reading);
        final fresh = held == null
            ? 0
            : held.isEmpty
            ? live.length
            : live.length - 1 - live.lastIndexOf(held.last);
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
                      child: Chip2(
                        label: Canopy.platformName(p),
                        on: show == p,
                        onTap: () => setState(() {
                          show = p;
                          _held = null;
                        }),
                      ),
                    ),
                  ],
                ],
              ),
            ),
            if (!connected)
              _StatusLine(
                children: [
                  TextSpan(
                    text: "Not connected to SprigCast. New chat shows once it's back.",
                    style: TextStyle(color: Canopy.bad),
                  ),
                ],
              )
            else if (!health.isEmpty)
              _StatusLine(
                dot: health.live.isEmpty ? null : Canopy.add,
                words: health.words,
                children: [
                  if (health.live.isNotEmpty) ...[
                    const TextSpan(text: 'Chat Connected · '),
                    for (final p in health.live)
                      WidgetSpan(
                        alignment: PlaceholderAlignment.middle,
                        child: Padding(
                          padding: const EdgeInsets.only(right: 5),
                          child: _PlatformMark(platform: p, size: 18),
                        ),
                      ),
                  ],
                  for (final (i, o) in health.other.indexed)
                    TextSpan(
                      text: '${i > 0 || health.live.isNotEmpty ? ' · ' : ''}${o.$2}',
                      style: TextStyle(color: o.$3 ? Canopy.bad : Canopy.muted),
                    ),
                ],
              ),
            if (held != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 2),
                child: Text(
                  'Paused · Scroll Down to Resume',
                  style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w800),
                ),
              ),
            Expanded(
              child: Stack(
                children: [
                  Positioned.fill(child: _list(lines)),
                  if (held != null && fresh > 0)
                    Positioned(
                      bottom: 10,
                      left: 0,
                      right: 0,
                      child: Center(
                        child: Semantics(
                          button: true,
                          label: '$fresh new chat ${fresh == 1 ? 'line' : 'lines'}, go to newest',
                          child: GestureDetector(
                            onTap: _backDown,
                            child: Container(
                              padding: EdgeInsets.symmetric(horizontal: 14, vertical: 7),
                              decoration: BoxDecoration(
                                color: Canopy.pick,
                                borderRadius: BorderRadius.circular(20),
                                border: Border.all(color: Canopy.pickEdge, width: 1.5),
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Text(
                                    '${fresh > 99 ? '99+' : fresh} New',
                                    style: TextStyle(color: Canopy.chat.ink, fontSize: 15, fontWeight: FontWeight.w800),
                                  ),
                                  const SizedBox(width: 4),
                                  Icon(Icons.arrow_downward_rounded, size: 18, color: Canopy.pickText),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
            if (_guard != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 2, 16, 6),
                child: Row(
                  children: [
                    Icon(Icons.schedule_rounded, size: 18, color: Canopy.warn),
                    const SizedBox(width: 6),
                    Expanded(
                      child: Text(
                        _guard!,
                        style: TextStyle(color: Canopy.warn, fontSize: 15, fontWeight: FontWeight.w800),
                      ),
                    ),
                  ],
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
                      padding: EdgeInsets.symmetric(horizontal: 6, vertical: 11),
                      child: Semantics(
                        button: true,
                        label: 'Send to ${Canopy.platformName(sendTo)}',
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            sendTo == 'all'
                                ? Icon(Icons.forum_outlined, size: 22, color: Canopy.bright)
                                : _PlatformMark(platform: sendTo, size: 22),
                            Icon(Icons.expand_more_rounded, size: 18, color: Canopy.muted),
                          ],
                        ),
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

/// How each place's chat is doing, from chat.recent's reading (live, connecting, waiting: why, offline: why), for
/// the Chat tab's status line (Petal companion-ui-3): "Chat Connected ·" with the logos that read, then each place
/// that doesn't, in SprigCast's own words; red only when a place is off with a reason.
class ChatHealth {
  ChatHealth(this.live, this.other);
  final List<String> live;
  final List<(String platform, String words, bool bad)> other;

  bool get isEmpty => live.isEmpty && other.isEmpty;

  /// The whole line as words (screen readers, tests).
  String get words => [
    if (live.isNotEmpty) 'Chat Connected · ${live.map(Canopy.platformName).join(', ')}',
    for (final o in other) o.$2,
  ].join(' · ');
}

ChatHealth chatHealth(Map<String, dynamic> reading) {
  final live = <String>[];
  final other = <(String, String, bool)>[];
  for (final p in const ['twitch', 'youtube', 'kick']) {
    final state = reading[p];
    if (state is! String || state.isEmpty) continue;
    final name = Canopy.platformName(p);
    if (state == 'live') {
      live.add(p);
    } else if (state == 'connecting') {
      other.add((p, '$name Connecting…', false));
    } else if (state.startsWith('waiting:')) {
      other.add((p, '$name: ${state.substring(8).trim()}', false));
    } else if (state.startsWith('offline:')) {
      other.add((p, '$name: ${state.substring(8).trim()}', true));
    } else {
      other.add((p, '$name: $state', state == 'offline'));
    }
  }
  return ChatHealth(live, other);
}

class _StatusLine extends StatelessWidget {
  const _StatusLine({required this.children, this.dot, this.words});
  final List<InlineSpan> children;
  final Color? dot;
  final String? words;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 6),
      child: Row(
        children: [
          if (dot != null) ...[
            Container(
              width: 9,
              height: 9,
              decoration: BoxDecoration(color: dot, shape: BoxShape.circle),
            ),
            const SizedBox(width: 8),
          ],
          Expanded(
            child: Semantics(
              label: words,
              excludeSemantics: words != null,
              child: Text.rich(
                TextSpan(children: children),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w800),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
