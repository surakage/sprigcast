// The chat bubble over games (Android 14+, ChatBubble.kt): a lime disc over the game you share, with the last chat
// lines a tap away. Only the streamer sees it: it shows only while the share is "a single app" (that app's window is
// all Android sends), and hides itself when the entire screen is shared (user 2026-12-10).
import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';

import '../api/model.dart';
import '../golive/own_chat.dart' show ownChat;
import 'chat_tab.dart' show ChatTab;
import 'menu_sheet.dart' show CanopyToggle;
import 'theme.dart';

/// What the phone says about the bubble right now.
class BubbleState {
  const BubbleState({
    this.possible = false,
    this.allowed = false,
    this.sharing = false,
    this.oneApp = false,
    this.showing = false,
    this.masked = false,
  });
  final bool possible, allowed, sharing, oneApp, showing;

  /// Go Live On Phone covers the bubble in its own stream, so it shows with the entire screen too.
  final bool masked;

  static BubbleState from(Object? raw) => raw is Map
      ? BubbleState(
          possible: raw['possible'] == true,
          allowed: raw['allowed'] == true,
          sharing: raw['sharing'] == true,
          oneApp: raw['oneApp'] == true,
          showing: raw['showing'] == true,
          masked: raw['masked'] == true,
        )
      : const BubbleState();
}

/// Keeps the bubble's lines fed from chat while it's wanted. One per app.
class ChatBubbleFeed extends ChangeNotifier {
  ChatBubbleFeed(this.model, {MethodChannel? channel, FlutterSecureStorage? storage})
    : _ch = channel ?? const MethodChannel('sprigcast/bubble'),
      _store = storage ?? const FlutterSecureStorage();

  final CompanionModel model;
  final MethodChannel _ch;
  final FlutterSecureStorage _store;

  bool wanted = false;
  BubbleState state = const BubbleState();
  int _seen = 0, _ownSeen = 0;
  bool? _ownOn; // which chat the bubble showed last: the phone's own (a phone stream) or the PC's
  Timer? _soon;

  bool get android => defaultTargetPlatform == TargetPlatform.android;

  Future<void> start() async {
    if (!android) return;
    wanted = await _store.read(key: 'chatBubble') == 'on';
    await look();
    if (wanted) _wire(true);
  }

  Future<void> look() async {
    if (!android) return;
    try {
      state = BubbleState.from(await _ch.invokeMethod('state'));
      notifyListeners();
    } catch (_) {}
  }

  Future<void> setWanted(bool on) async {
    wanted = on;
    notifyListeners();
    await _store.write(key: 'chatBubble', value: on ? 'on' : 'off');
    await look();
    if (on && state.possible && !state.allowed) {
      // Android's "Display over other apps" page; the user comes back and the tab looks again
      try {
        await _ch.invokeMethod('allow');
      } catch (_) {}
    }
    _wire(on);
  }

  /// Back in the app (from Android's settings page, or a share's picker): look again; turn on once allowed.
  Future<void> recheck() async {
    await look();
    if (wanted && state.allowed) _wire(true);
  }

  void _wire(bool on) {
    model.removeListener(_changed);
    ownChat.removeListener(_changed);
    if (on) {
      _seen = model.chat.length;
      _ownSeen = ownChat.lines.length;
      _ownOn = ownChat.on;
      model.addListener(_changed);
      ownChat.addListener(_changed); // a phone stream's own chat (own_chat.dart)
      _send(0);
    }
    _ch.invokeMethod('want', {'on': on}).catchError((_) {});
  }

  void _changed() {
    // the phone's own chat started or stopped (another account than the PC's, user 2026-12-11: the bubble kept
    // the PC's old Twitch lines): the bubble swaps its whole list at once
    if (_ownOn != ownChat.on) {
      _ownOn = ownChat.on;
      _seen = model.chat.length;
      _ownSeen = ownChat.lines.length;
      _send(0, fresh: true);
      return;
    }
    if (_soon != null) return;
    // a burst of lines is sent once
    _soon = Timer(const Duration(milliseconds: 300), () {
      _soon = null;
      final now = model.chat.length, own = ownChat.lines.length;
      final added = ownChat.on ? (own > _ownSeen ? own - _ownSeen : 0) : (now > _seen ? now - _seen : 0);
      _seen = now;
      _ownSeen = own;
      if (added > 0) _send(added);
    });
  }

  /// Lines the bubble's card keeps (it scrolls).
  static const keep = 40;

  void _send(int added, {bool fresh = false}) {
    final last = (ownChat.on ? ownChat.lines : model.chat).where((l) => !l.isEvent && l.text.isNotEmpty).toList();
    _ch
        .invokeMethod('lines', {
          'added': added,
          if (fresh) 'fresh': true,
          'lines': [
            for (final l in last.skip(last.length > keep ? last.length - keep : 0))
              {
                'user': l.user,
                'text': l.text,
                'emotes': emoteSpots(l),
                'color': readable(l.color ?? Canopy.platform(l.platform), const Color(0xFF0A0E0C)).toARGB32(),
              },
          ],
        })
        .catchError((_) {});
  }

  @override
  void dispose() {
    _soon?.cancel();
    model.removeListener(_changed);
    ownChat.removeListener(_changed);
    super.dispose();
  }
}

/// The Screen tab's "Chat Bubble Over Games" switch and what it's doing now (Android 14+ only).
class BubbleRow extends StatefulWidget {
  const BubbleRow({super.key, required this.feed});
  final ChatBubbleFeed feed;

  @override
  State<BubbleRow> createState() => _BubbleRowState();
}

class _BubbleRowState extends State<BubbleRow> with WidgetsBindingObserver {
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    widget.feed.look();
    // while a share runs, the single-app answer comes a moment after it starts
    _poll = Timer.periodic(const Duration(seconds: 2), (_) {
      if (widget.feed.wanted) widget.feed.look();
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    // back from Android's "Display over other apps" page
    if (s == AppLifecycleState.resumed) widget.feed.recheck();
  }

  @override
  void dispose() {
    _poll?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.feed,
      builder: (context, _) {
        final f = widget.feed;
        final s = f.state;
        if (!f.android || !s.possible) return const SizedBox.shrink();
        final note = !f.wanted
            ? 'Only you see it. Pick A Single App (your game) when you share.'
            : !s.allowed
            ? 'Allow "Display over other apps" for SprigCast Companion to show it.'
            : !s.sharing
            ? 'Pick A Single App (your game) when you share, so only you see the bubble.'
            : s.oneApp
            ? 'Showing over your game. Viewers never see it.'
            : s.masked
            ? 'Showing over the entire screen. Your stream covers it with a blur, so viewers can\'t read it.'
            : 'Hidden: the entire screen is shared, so viewers would see it.';
        return Semantics(
          toggled: f.wanted,
          label: 'Chat Bubble Over Games',
          child: InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: () => f.setWanted(!f.wanted),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(
                children: [
                  Icon(Icons.chat_bubble_rounded, color: Canopy.chat.fill, size: 24),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Chat Bubble Over Games',
                          style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Canopy.bright),
                        ),
                        Text(
                          note,
                          style: TextStyle(
                            fontWeight: FontWeight.w600,
                            fontSize: 13.5,
                            color: f.wanted && s.sharing && !s.oneApp ? Canopy.warn : Canopy.muted,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  CanopyToggle(value: f.wanted),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

/// Where each emote picture sits in a line's text, for the bubble: {from, to, url} (UTF-16 offsets, as Android's).
/// Empty when the parts don't spell the text (an older PC).
List<Map<String, Object>> emoteSpots(ChatLine l) {
  if (l.parts.isEmpty || l.parts.map((p) => p.text).join() != l.text) return const [];
  final out = <Map<String, Object>>[];
  var at = 0;
  for (final p in l.parts) {
    if (p.isEmote) out.add({'from': at, 'to': at + p.text.length, 'url': p.url!});
    at += p.text.length;
  }
  return out;
}

/// A line's words with its emote pictures in place ([size] tall), for small chat glances.
List<InlineSpan> chatPieces(ChatLine l, {double size = 20, TextStyle? style}) {
  if (l.parts.isEmpty) return [TextSpan(text: l.text, style: style)];
  return [
    for (final p in l.parts)
      if (p.isEmote)
        WidgetSpan(
          alignment: PlaceholderAlignment.middle,
          child: Image(
            image: ChatTab.emotePicture(p.url!),
            height: size,
            width: p.h > 0 ? size * p.w / p.h : size,
            fit: BoxFit.contain,
            semanticLabel: p.text,
            errorBuilder: (_, _, _) => Text(p.text, style: style),
          ),
        )
      else
        TextSpan(text: p.text, style: style),
  ];
}
