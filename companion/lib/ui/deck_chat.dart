// Chat over the Deck (user 2026-12-17: "chat as an overlay option for the stream deck ... so it can minimize and
// maximize and still allow u to use the stream deck"). Off by default; the Deck's top bar button turns it on.
// Mini: a round chat button in a corner with how many new lines came in.
// Small: the last few lines in a see-through strip that lets taps through to the keys under it.
// Big: a taller chat window floating down one side over the keys (they keep their size; user 2026-12-17 "i prefer
// it this way than sharing the screen"); taps outside it still press keys, and it moves to the other side in a tap.
// One tap goes bigger or smaller; the size and side are kept on the phone.
// Only on this phone's screen: nothing here goes to the stream.
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import 'chat_bubble.dart' show chatPieces;
import 'chat_tab.dart' show PlatformMark;
import 'event_look.dart';
import 'theme.dart';
import '../i18n.dart';

enum DeckChatSize { off, mini, small, big }

/// The Deck's chat overlay setting, kept on the phone.
class DeckChatSetting extends ChangeNotifier {
  DeckChatSetting({FlutterSecureStorage? storage}) : _s = storage ?? const FlutterSecureStorage();
  final FlutterSecureStorage _s;

  DeckChatSize size = DeckChatSize.off;

  /// Big chat on the left (else the right).
  bool left = false;
  bool _read = false;

  Future<void> load() async {
    if (_read) return;
    _read = true;
    final saved = await _s.read(key: 'deck.chat');
    size = DeckChatSize.values.where((v) => v.name == saved).firstOrNull ?? DeckChatSize.off;
    left = await _s.read(key: 'deck.chatSide') == 'left';
    notifyListeners();
  }

  /// The newest line when chat went Mini: what came after it counts as new.
  ChatLine? seen;

  void set(DeckChatSize to, {List<ChatLine>? chat}) {
    if (to == DeckChatSize.mini) seen = (chat == null || chat.isEmpty) ? null : chat.last;
    size = to;
    _s.write(key: 'deck.chat', value: to.name);
    notifyListeners();
  }

  /// The top bar button: on (small) or off.
  void flip() => set(size == DeckChatSize.off ? DeckChatSize.small : DeckChatSize.off);

  /// Lines that came in since chat went Mini (99 at most).
  int unread(List<ChatLine> chat) {
    final at = seen == null ? -1 : chat.lastIndexOf(seen!);
    if (seen != null && at < 0) return chat.length.clamp(0, 99);
    return (chat.length - at - 1).clamp(0, 99);
  }

  /// Tests: back to off and unread, as on a fresh phone.
  void reset() {
    size = DeckChatSize.off;
    left = false;
    seen = null;
    _read = false;
  }

  void swapSide() {
    left = !left;
    _s.write(key: 'deck.chatSide', value: left ? 'left' : 'right');
    notifyListeners();
  }
}

final deckChat = DeckChatSetting();

/// Mini and Small, laid over the Deck's keys in a Stack (Big sits beside the keys: [DeckChatPanel]).
class DeckChat extends StatelessWidget {
  const DeckChat({super.key, required this.model});
  final CompanionModel model;

  static const smallLines = 3;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([deckChat, model]),
    builder: (context, _) => LayoutBuilder(
      builder: (context, box) => switch (deckChat.size) {
        DeckChatSize.small => _small(box),
        DeckChatSize.mini => _mini(),
        _ => const SizedBox.shrink(),
      },
    ),
  );

  Widget _small(BoxConstraints box) {
    final lines = model.chat.length > smallLines ? model.chat.sublist(model.chat.length - smallLines) : model.chat;
    final width = (box.maxWidth * 0.5).clamp(240.0, 420.0).toDouble();
    return Stack(
      children: [
        Positioned(
          left: deckChat.left ? 8 : null,
          right: deckChat.left ? null : 8,
          bottom: 8,
          width: width,
          // the bigger / minimize buttons sit inside the strip's edge, so the overlay covers no more of the keys
          // than the strip itself (on a full Deck they sat on a key); the lines and the strip let taps through
          child: Stack(
            children: [
              Positioned.fill(
                child: IgnorePointer(
                  child: DecoratedBox(
                    decoration: BoxDecoration(color: DeckChatLine.strip, borderRadius: BorderRadius.circular(14)),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(6),
                child: Row(
                  textDirection: deckChat.left ? TextDirection.ltr : TextDirection.rtl,
                  children: [
                    Expanded(
                      child: IgnorePointer(
                        child: Padding(
                          key: const Key('deckChatSmall'),
                          padding: const EdgeInsets.fromLTRB(5, 2, 5, 2),
                          child: lines.isEmpty
                              ? Text(
                                  t('Chat shows here'),
                                  textDirection: TextDirection.ltr,
                                  style: TextStyle(color: Colors.white70, fontSize: 13, fontWeight: FontWeight.w700),
                                )
                              : Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    for (final l in lines)
                                      Directionality(
                                        textDirection: TextDirection.ltr,
                                        child: DeckChatLine(line: l, maxLines: 1, onDark: true),
                                      ),
                                  ],
                                ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        _Round(
                          key: const Key('deckChatBigger'),
                          icon: Icons.open_in_full_rounded,
                          tip: t('Bigger Chat'),
                          onTap: () => deckChat.set(DeckChatSize.big),
                        ),
                        const SizedBox(height: 5),
                        _Round(
                          key: const Key('deckChatMinimize'),
                          icon: Icons.remove_rounded,
                          tip: t('Minimize Chat'),
                          onTap: () => deckChat.set(DeckChatSize.mini, chat: model.chat),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _mini() {
    final count = deckChat.unread(model.chat);
    return Stack(
      children: [
        Positioned(
          left: deckChat.left ? 8 : null,
          right: deckChat.left ? null : 8,
          bottom: 8,
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              _Round(
                key: const Key('deckChatMini'),
                icon: Icons.chat_bubble_rounded,
                tip: count == 0 ? t('Show Chat') : t('Show Chat, {0} New', [count]),
                onTap: () => deckChat.set(DeckChatSize.small),
              ),
              if (count > 0)
                Positioned(
                  top: -5,
                  right: -5,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                    constraints: const BoxConstraints(minWidth: 20),
                    decoration: BoxDecoration(
                      color: Canopy.panel,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: Canopy.chat.fill, width: 1.5),
                    ),
                    child: Text(
                      count >= 99 ? '99+' : '$count',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: Canopy.bright, fontSize: 11, fontWeight: FontWeight.w900),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Big chat: a window floating down one side of the Deck, over the keys (they keep their size).
class DeckChatPanel extends StatelessWidget {
  const DeckChatPanel({super.key, required this.model});
  final CompanionModel model;

  /// How wide Big chat is in a Deck [deckWidth] wide.
  static double widthIn(double deckWidth) => (deckWidth * 0.4).clamp(240.0, 420.0).toDouble();

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: model,
    builder: (context, _) {
      final lines = model.chat.reversed.take(50).toList();
      return Container(
        key: const Key('deckChatBig'),
        margin: const EdgeInsets.all(6),
        decoration: BoxDecoration(
          color: Canopy.panel.withValues(alpha: 0.97),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: Canopy.sectionEdge, width: 1.5),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 2, 2, 0),
              child: Row(
                children: [
                  Icon(Icons.chat_bubble_rounded, size: 18, color: Canopy.chat.fill),
                  const SizedBox(width: 7),
                  Expanded(
                    child: Text(
                      t('Chat'),
                      style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 16),
                    ),
                  ),
                  IconButton(
                    key: const Key('deckChatSide'),
                    tooltip: deckChat.left ? t('Move To The Right') : t('Move To The Left'),
                    onPressed: deckChat.swapSide,
                    icon: Icon(Icons.swap_horiz_rounded, color: Canopy.text),
                  ),
                  IconButton(
                    key: const Key('deckChatSmaller'),
                    tooltip: t('Smaller Chat'),
                    onPressed: () => deckChat.set(DeckChatSize.small),
                    icon: Icon(Icons.close_fullscreen_rounded, color: Canopy.text),
                  ),
                ],
              ),
            ),
            Divider(height: 1, color: Canopy.edge),
            Expanded(
              child: lines.isEmpty
                  ? Center(
                      child: Text(t('No chat yet.'), style: TextStyle(color: Canopy.muted, fontSize: 15)),
                    )
                  : ListView.builder(
                      reverse: true, // newest at the bottom, like the Chat tab
                      padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
                      itemCount: lines.length,
                      itemBuilder: (context, i) => Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: DeckChatLine(line: lines[i]),
                      ),
                    ),
            ),
          ],
        ),
      );
    },
  );
}

/// One chat line: place tile, name in its colour, words with emotes. Events show their title.
class DeckChatLine extends StatelessWidget {
  const DeckChatLine({super.key, required this.line, this.maxLines, this.onDark = false});
  final ChatLine line;
  final int? maxLines;

  /// On the see-through dark strip (white words) rather than the panel.
  final bool onDark;

  /// The Small strip: dark enough that empty slots' "+" don't show through the words.
  static final strip = Colors.black.withValues(alpha: 0.8);

  @override
  Widget build(BuildContext context) {
    // names and events judged against what the eye sees: the strip over the page, or the panel
    final back = onDark ? Color.alphaBlend(strip, Canopy.bg) : Canopy.panel;
    final words = onDark ? Colors.white : Canopy.text;
    final mark = PlatformMark.known.contains(line.platform)
        ? WidgetSpan(
            alignment: PlaceholderAlignment.middle,
            child: Padding(
              padding: const EdgeInsets.only(right: 5),
              child: PlatformMark(platform: line.platform, size: 15),
            ),
          )
        : null;
    final List<InlineSpan> spans;
    if (line.isEvent) {
      final look = eventLook(line);
      spans = [
        ?mark,
        WidgetSpan(
          alignment: PlaceholderAlignment.middle,
          child: Padding(
            padding: const EdgeInsets.only(right: 4),
            child: Icon(look.icon, size: 15, color: readable(look.colours.$1, back)),
          ),
        ),
        TextSpan(
          text: look.more.isEmpty ? look.title : '${look.title} · ${look.more}',
          style: TextStyle(color: readable(look.colours.$1, back), fontWeight: FontWeight.w800),
        ),
      ];
    } else {
      spans = [
        ?mark,
        TextSpan(
          text: '${line.user}  ',
          style: TextStyle(
            color: readable(line.color ?? Canopy.platform(line.platform), back),
            fontWeight: FontWeight.w800,
          ),
        ),
        ...chatPieces(line, size: 17, style: TextStyle(color: words)),
      ];
    }
    return Text.rich(
      TextSpan(children: spans),
      maxLines: maxLines,
      overflow: maxLines == null ? null : TextOverflow.ellipsis,
      style: TextStyle(color: words, fontSize: 14, fontWeight: FontWeight.w600, height: 1.3),
    );
  }
}

class _Round extends StatelessWidget {
  const _Round({super.key, required this.icon, required this.tip, required this.onTap});
  final IconData icon;
  final String tip;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: tip,
    child: Material(
      color: Canopy.chat.fill,
      shape: CircleBorder(side: BorderSide(color: Canopy.chat.edge, width: 1.5)),
      child: InkWell(
        customBorder: const CircleBorder(),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(6),
          child: Icon(icon, size: 18, color: Canopy.chat.ink),
        ),
      ),
    ),
  );
}
