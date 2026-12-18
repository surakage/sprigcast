// How the Chat tab looks and what it marks (Petal companion-ui-3 "Chat Look"): Classic / Bubbles / Compact / Big
// Text, the text size, emote pictures on or off, words to highlight, and the quick reply chips above the send row.
// Kept on the phone only.
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import 'menu_sheet.dart' show CanopyToggle;
import 'theme.dart';
import '../i18n.dart';

enum ChatStyle { classic, bubbles, compact, big }

extension ChatStyleName on ChatStyle {
  String get title => switch (this) {
    ChatStyle.classic => t('Classic'),
    ChatStyle.bubbles => t('Bubbles'),
    ChatStyle.compact => t('Compact'),
    ChatStyle.big => t('Big Text'),
  };
}

class ChatLook {
  const ChatLook({
    this.style = ChatStyle.classic,
    this.size = 16,
    this.emotes = true,
    this.words = const [],
    this.quick = defaultQuick,
  });

  static const defaultQuick = ['!discord', '!socials', 'BRB'];
  static const smallest = 13.0, biggest = 26.0;

  final ChatStyle style;
  final double size;
  final bool emotes;

  /// Words that mark a line yellow (a giveaway, the streamer's name...), matched as whole words, any case.
  final List<String> words;

  /// Quick replies: tap one to send it.
  final List<String> quick;

  /// The size lines are drawn at: Big Text adds a step, Compact takes one away.
  double get textSize => switch (style) {
    ChatStyle.big => size + 4,
    ChatStyle.compact => size - 1,
    _ => size,
  };

  ChatLook copy({ChatStyle? style, double? size, bool? emotes, List<String>? words, List<String>? quick}) => ChatLook(
    style: style ?? this.style,
    size: size ?? this.size,
    emotes: emotes ?? this.emotes,
    words: words ?? this.words,
    quick: quick ?? this.quick,
  );

  Map<String, dynamic> toJson() => {
    'style': style.name,
    'size': size,
    'emotes': emotes,
    'words': words,
    'quick': quick,
  };

  static ChatLook fromJson(Object? raw) {
    if (raw is! Map) return const ChatLook();
    List<String> list(Object? v, List<String> or) => v is List ? [for (final s in v) '$s'] : or;
    return ChatLook(
      style: ChatStyle.values.where((s) => s.name == raw['style']).firstOrNull ?? ChatStyle.classic,
      size: ((raw['size'] as num?)?.toDouble() ?? 16).clamp(smallest, biggest),
      emotes: raw['emotes'] != false,
      words: list(raw['words'], const []),
      quick: list(raw['quick'], defaultQuick),
    );
  }

  /// Where [text] has a highlight word: the spans to mark, in order. Empty: none.
  List<(int, int)> marks(String text) {
    if (words.isEmpty) return const [];
    final found = <(int, int)>[];
    for (final w in words) {
      if (w.trim().isEmpty) continue;
      final re = RegExp('(?<![\\w])${RegExp.escape(w.trim())}(?![\\w])', caseSensitive: false);
      for (final m in re.allMatches(text)) {
        found.add((m.start, m.end));
      }
    }
    found.sort((a, b) => a.$1.compareTo(b.$1));
    return found;
  }
}

class ChatLookKeeper {
  const ChatLookKeeper();
  static const _s = FlutterSecureStorage();

  Future<ChatLook> load() async {
    try {
      final raw = await _s.read(key: 'chatLook');
      return raw == null ? const ChatLook() : ChatLook.fromJson(jsonDecode(raw));
    } catch (_) {
      return const ChatLook();
    }
  }

  Future<void> save(ChatLook look) => _s.write(key: 'chatLook', value: jsonEncode(look.toJson()));
}

/// The Chat Look sheet. Returns the new look on Done (null: closed without Done).
Future<ChatLook?> showChatLook(BuildContext context, ChatLook start) => showModalBottomSheet<ChatLook>(
  context: context,
  isScrollControlled: true,
  backgroundColor: Canopy.panel,
  shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
  builder: (context) => _LookSheet(start: start),
);

class _LookSheet extends StatefulWidget {
  const _LookSheet({required this.start});
  final ChatLook start;

  @override
  State<_LookSheet> createState() => _LookSheetState();
}

class _LookSheetState extends State<_LookSheet> {
  late ChatLook look = widget.start;

  Future<void> _editList(String title, String hint, List<String> now, ValueChanged<List<String>> done) async {
    final box = TextEditingController(text: now.join(', '));
    final saved = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(
          title,
          style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
        ),
        content: TextField(
          controller: box,
          autofocus: true,
          style: TextStyle(color: Canopy.bright),
          decoration: InputDecoration(
            hintText: hint,
            hintStyle: TextStyle(color: Canopy.muted),
            helperText: t('Split them with commas'),
            helperStyle: TextStyle(color: Canopy.muted),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(
              t('Cancel'),
              style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w800),
            ),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, box.text),
            child: Text(
              t('Save'),
              style: TextStyle(color: Canopy.save.fill, fontWeight: FontWeight.w800),
            ),
          ),
        ],
      ),
    );
    box.dispose();
    if (saved != null) {
      done([
        for (final w in saved.split(','))
          if (w.trim().isNotEmpty) w.trim(),
      ]);
    }
  }

  @override
  Widget build(BuildContext context) {
    final label = TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright);
    return SafeArea(
      child: SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(18, 12, 18, 16),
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
            Text(
              t('Chat Look'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
            ),
            SizedBox(height: 12),
            Row(
              children: [
                for (final (i, s) in ChatStyle.values.indexed) ...[
                  if (i > 0) SizedBox(width: 8),
                  Expanded(
                    child: _StyleTile(
                      style: s,
                      on: look.style == s,
                      onTap: () => setState(() => look = look.copy(style: s)),
                    ),
                  ),
                ],
              ],
            ),
            SizedBox(height: 16),
            Row(
              children: [
                Text(t('Text Size'), style: label),
                Expanded(
                  child: Slider(
                    value: look.size,
                    min: ChatLook.smallest,
                    max: ChatLook.biggest,
                    divisions: (ChatLook.biggest - ChatLook.smallest).round(),
                    activeColor: Canopy.save.fill,
                    inactiveColor: Canopy.button,
                    label: '${look.size.round()}',
                    onChanged: (v) => setState(() => look = look.copy(size: v)),
                  ),
                ),
                SizedBox(
                  width: 28,
                  child: Text('${look.size.round()}', style: label, textAlign: TextAlign.end),
                ),
              ],
            ),
            SizedBox(height: 4),
            Semantics(
              toggled: look.emotes,
              label: t('Show Emotes'),
              child: InkWell(
                onTap: () => setState(() => look = look.copy(emotes: !look.emotes)),
                child: Padding(
                  padding: EdgeInsets.symmetric(vertical: 6),
                  child: Row(
                    children: [
                      Expanded(child: Text(t('Show Emotes'), style: label)),
                      CanopyToggle(value: look.emotes),
                    ],
                  ),
                ),
              ),
            ),
            _ListRow(
              title: t('Highlight Words'),
              now: look.words,
              empty: t('None'),
              onTap: () => _editList(
                'Highlight Words',
                t('giveaway, sloth'),
                look.words,
                (w) => setState(() => look = look.copy(words: w)),
              ),
            ),
            _ListRow(
              title: t('Quick Replies'),
              now: look.quick,
              empty: t('None'),
              onTap: () => _editList(
                'Quick Replies',
                t('!discord, !socials, BRB'),
                look.quick,
                (w) => setState(() => look = look.copy(quick: w)),
              ),
            ),
            SizedBox(height: 14),
            CanopyButton.job(Canopy.save, label: t('Done'), onTap: () => Navigator.pop(context, look)),
          ],
        ),
      ),
    );
  }
}

class _ListRow extends StatelessWidget {
  const _ListRow({required this.title, required this.now, required this.empty, required this.onTap});
  final String title, empty;
  final List<String> now;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: EdgeInsets.symmetric(vertical: 10),
          child: Row(
            children: [
              Text(
                title,
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
              ),
              SizedBox(width: 12),
              Expanded(
                child: Text(
                  '${now.isEmpty ? empty : now.join(', ')} ›',
                  textAlign: TextAlign.end,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 14, color: Canopy.muted),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _StyleTile extends StatelessWidget {
  const _StyleTile({required this.style, required this.on, required this.onTap});
  final ChatStyle style;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ink = on ? Canopy.pickText : Canopy.text;
    Widget bar(double w, double h, {double r = 3}) => Container(
      margin: EdgeInsets.only(top: 4),
      width: w,
      height: h,
      decoration: BoxDecoration(color: ink.withValues(alpha: 0.45), borderRadius: BorderRadius.circular(r)),
    );
    final preview = switch (style) {
      ChatStyle.classic => [bar(44, 5), bar(32, 5)],
      ChatStyle.bubbles => [bar(42, 10, r: 6), bar(30, 10, r: 6)],
      ChatStyle.compact => [bar(44, 3), bar(44, 3), bar(30, 3)],
      ChatStyle.big => [bar(44, 9), bar(28, 9)],
    };
    return Semantics(
      button: true,
      selected: on,
      label: style.title,
      excludeSemantics: true,
      child: GestureDetector(
        onTap: onTap,
        child: Container(
          height: 74,
          padding: EdgeInsets.fromLTRB(8, 8, 8, 6),
          decoration: BoxDecoration(
            color: on ? Canopy.pick : Canopy.button,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  style.title,
                  maxLines: 1,
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13.5, color: ink),
                ),
              ),
              const Spacer(),
              ...preview,
            ],
          ),
        ),
      ),
    );
  }
}
