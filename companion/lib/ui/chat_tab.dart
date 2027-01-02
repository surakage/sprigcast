// Chat: Twitch, YouTube and Kick in one feed with stream events (follows, subs, raids, cheers) as cards, and a reply
// bar that sends to All or one place, like SprigCast's own chat send menu. Built on the phone chat API (chat.recent,
// chat.received, chat.send) plus, when the PC has them (Linden PR 1654): emote pictures and badges (chat.parts),
// moderation (chat.moderate), Pin to Stream (chat.pin), each chat's state (chat.status) and viewers (viewers.counts).
// Look per Petal companion-ui-3 (chat, chatpress, chatban, chatlook).
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart';
import '../api/model.dart';
import '../golive/own_chat.dart' show OwnChat, ownChat, pcOnly;
import 'chat_look.dart';
import 'event_look.dart';
import 'bot_tab.dart' show botColor, modesOn, sendBotCommand;
import '../golive/phone_live.dart' show GoSetup, phoneLive;
import '../golive/setup.dart' show ReadAloudSwitch;
import 'critters_page.dart' show openCritters;
import 'kit.dart';
import 'me_tab.dart' show openCrittersSide;
import 'raised.dart';
import 'anywhere_ui.dart';
import 'theme.dart';
import '../log.dart';
import '../i18n.dart';

/// Chat Look, opened from Chat's gear in the header (Petal's layout 1); set while Chat is open.
Future<void> Function()? openChatLook;

/// Chat's gear (Petal's layout 1): Chat Look, Read Chat Aloud, Critter Catch and your critters as a viewer.
Future<void> showChatMore(BuildContext context, CompanionModel m) => showKitSheet<void>(
  context,
  (context) => ListenableBuilder(
    listenable: Listenable.merge([m, m.critters]),
    builder: (context, _) {
      final tile = small(context) ? 30.0 : 36.0;
      return KitSheet(
        title: t('Chat Settings'),
        closeLabel: t('Done'),
        children: [
          ListCard(
            children: [
              KitRow(
                key: const Key('chatLook'),
                leading: KitTile(Icons.tune_rounded, Canopy.menu, size: tile),
                title: t('Chat Look'),
                onTap: () {
                  Navigator.pop(context);
                  openChatLook?.call();
                },
              ),
              if (GoSetup.supported)
                ReadAloudSwitch(
                  key: const Key('readAloudSwitch'),
                  leading: KitTile(Icons.record_voice_over_rounded, Canopy.menu, size: tile),
                ),
            ],
          ),
          if (m.critters.here || openCrittersSide != null)
            ListCard(
              children: [
                if (m.critters.here)
                  KitRow(
                    key: const Key('meCritters'),
                    leading: KitTile(Icons.pets_rounded, Canopy.save.edge, size: tile),
                    title: 'Critter Catch',
                    onTap: () {
                      Navigator.pop(context);
                      openCritters(context, m);
                    },
                  ),
                // (not while this phone streams by itself: its Stop and Mute would be out of reach)
                if (openCrittersSide case final go? when !phoneLive.live && !phoneLive.starting)
                  KitRow(
                    key: const Key('meWatch'),
                    leading: KitTile(Icons.pets_rounded, Canopy.add, size: tile),
                    title: t('My Critters As A Viewer'),
                    onTap: () {
                      Navigator.pop(context);
                      go();
                    },
                  ),
              ],
            ),
        ],
      );
    },
  ),
);

class ChatTab extends StatefulWidget {
  const ChatTab({super.key, required this.model, this.me, this.keeper = const ChatLookKeeper(), this.own});
  final CompanionModel model;

  /// The chat readers used away from home (tests hand in their own).
  final OwnChat? own;

  /// The streamer's name as chat shows it, so lines that mention it are marked.
  final String? me;
  final ChatLookKeeper keeper;

  /// Where emote pictures come from (tests swap in a local picture).
  static ImageProvider Function(String url) emotePicture = NetworkImage.new;

  @override
  State<ChatTab> createState() => _ChatTabState();
}

class _ChatTabState extends State<ChatTab> {
  final text = TextEditingController();
  final typing = FocusNode();
  final scroll = ScrollController();
  String show = 'all';
  bool eventsOnly = false;
  String sendTo = 'all';
  bool sending = false;
  ChatLook look = const ChatLook();

  /// Scrolled up to read: the list holds still (these lines) and a "N new" pill takes you back down.
  List<ChatLine>? _held;
  final List<DateTime> _sent = [];
  String _lastSaid = '';

  CompanionModel get m => widget.model;

  @override
  void initState() {
    super.initState();
    openChatLook = _changeLook;
    scroll.addListener(_onScroll);
    widget.keeper.load().then((l) {
      if (mounted) setState(() => look = l);
    });
    // the status line: how each place's chat is doing, looked at again every 30 s while this tab is open; viewers
    // about once a minute while live (SprigCast reads them at most once a minute anyway)
    _look = Timer.periodic(const Duration(seconds: 30), (t) {
      // viewers and reading places are only shown here: out of sight, no asking the PC
      if (m.link != Link.connected || PhoneLog.away.value) return;
      m.refreshReading();
      if (t.tick.isEven) m.refreshViewers();
    });
    if (m.link == Link.connected) m.refreshViewers();
    m.addListener(_awayCheck);
    _awayCheck();
  }

  Timer? _look;

  /// Away from home (user 2027-01-01: chat on mobile data while the PC is live): the PC can't be reached, so this tab
  /// reads the PC's channels itself, as a guest, with the Go Live On Phone readers. Twitch and Kick; YouTube's chat only
  /// comes through the PC. Sending waits for home Wi-Fi. Stops the moment the PC answers again.
  OwnChat get _own => widget.own ?? ownChat;
  bool _awayOn = false;
  bool get _reading => _awayOn || (_own.on && m.link != Link.connected);

  Future<void> _awayCheck() async {
    final away = m.awayFromPc;
    if (away && !_awayOn && !_own.on) {
      final names = await m.awayChannels.read();
      if (!mounted || !m.awayFromPc || _awayOn || _own.on || names.isEmpty) return;
      _awayOn = true;
      PhoneLog.add('chat: away from the PC, reading ${names.keys.join(', ')} here');
      _own
        ..clear()
        ..start(names);
      setState(() => _held = null);
    } else if (!away && _awayOn) {
      _stopAway('the PC answers again');
    }
  }

  void _stopAway(String why, {bool closing = false}) {
    if (!_awayOn) return;
    _awayOn = false;
    _own.stop();
    PhoneLog.add('chat: away reading stopped ($why)');
    if (mounted && !closing) setState(() => _held = null);
  }

  @override
  void dispose() {
    if (openChatLook == _changeLook) openChatLook = null;
    m.removeListener(_awayCheck);
    _stopAway('chat closed', closing: true);
    _look?.cancel();
    _guardTimer?.cancel();
    scroll.dispose();
    typing.dispose();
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

  List<ChatLine> _shown() => (_reading ? _own.lines : m.chat)
      .where((l) => (show == 'all' || l.platform == show) && (!eventsOnly || l.isEvent))
      .toList();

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
    if (say == _lastSaid && _sent.isNotEmpty) return t('Already Sent');
    if (_sent.length >= 3) {
      final wait = (const Duration(seconds: 5) - now.difference(_sent.first)).inMilliseconds / 1000;
      return t('Sending Too Fast · Wait {0} s', [wait.ceil()]);
    }
    return null;
  }

  /// What the guard says above the send row, for a few seconds.
  String? _guard;
  Timer? _guardTimer;

  void _hold(String words) {
    setState(() => _guard = words);
    _guardTimer?.cancel();
    _guardTimer = Timer.periodic(const Duration(seconds: 1), (tick) {
      if (!mounted) return tick.cancel();
      final waiting = t('Sending Too Fast · Wait {0} s').split('{0}').first;
      final again = _guard != null && _guard!.startsWith(waiting) ? _tooFast('') : null;
      if (again == null || tick.tick >= 5) tick.cancel();
      setState(() => _guard = again);
    });
  }

  void _say(String words) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(words, style: TextStyle(color: Canopy.bright)),
          backgroundColor: Canopy.panel,
        ),
      );
  }

  Future<void> _send([String? quick]) async {
    final say = (quick ?? text.text).trim();
    if (say.isEmpty || sending) return;
    final wait = _tooFast(say);
    if (wait != null) return _hold(wait);
    setState(() => sending = true);
    try {
      await m.client.ask('chat.send', {'text': say, 'platform': sendTo});
      _sent.add(DateTime.now());
      _lastSaid = say;
      if (quick == null) text.clear();
    } on ApiError catch (e) {
      _say(e.message);
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> _pickTarget() async {
    final picked = await _placeSheet(t('Send To'), sendTo, sending: true);
    if (picked != null && mounted) setState(() => sendTo = picked);
  }

  Future<void> _pickShow() async {
    final picked = await _placeSheet(t('Show Chat From'), show);
    if (picked != null && mounted) {
      setState(() {
        show = picked;
        _held = null;
      });
    }
  }

  /// Each place's chat in full words (the line above the feed shows only logos).
  Future<void> _healthSheet(ChatHealth health) => showModalBottomSheet<void>(
    context: context,
    backgroundColor: Canopy.panel,
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
    builder: (context) => SafeArea(
      child: Column(
        key: const Key('chatHealthSheet'),
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: EdgeInsets.all(14),
            child: Text(
              t('Chat By Place'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
            ),
          ),
          for (final p in health.live)
            ListTile(
              leading: PlatformMark(platform: p, size: 22),
              title: Text(
                t('{0}: Chat Connected', [Canopy.platformName(p)]),
                style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
              ),
            ),
          for (final o in health.other)
            ListTile(
              leading: PlatformMark(platform: o.$1, size: 22),
              title: Text(
                o.$2,
                style: TextStyle(fontWeight: FontWeight.w800, color: o.$3 ? Canopy.bad : Canopy.bright),
              ),
            ),
          SizedBox(height: 8),
        ],
      ),
    ),
  );

  Future<String?> _placeSheet(String title, String now, {bool sending = false}) => showModalBottomSheet<String>(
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
              title,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
            ),
          ),
          for (final p in ['all', ...(sending ? m.sendPlatforms : m.chatPlatforms)])
            ListTile(
              leading: p == 'all'
                  ? Icon(Icons.forum_outlined, color: Canopy.bright)
                  : PlatformMark(platform: p, size: 22),
              title: Text(
                Canopy.platformName(p),
                style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
              ),
              trailing: p == now ? Icon(Icons.check_rounded, color: Canopy.bright) : null,
              onTap: () => Navigator.pop(context, p),
            ),
        ],
      ),
    ),
  );

  Future<void> _changeLook() async {
    final next = await showChatLook(context, look);
    if (next == null || !mounted) return;
    setState(() => look = next);
    await widget.keeper.save(next);
  }

  bool _mentions(ChatLine line) {
    final me = widget.me;
    return me != null && me.isNotEmpty && line.text.toLowerCase().contains('@${me.toLowerCase()}');
  }

  // ---- long press: Reply, Copy, Read Aloud, Pin to Stream; Delete, Timeout, Ban (Petal chatpress) ----

  Future<void> _lineSheet(ChatLine line) async {
    Buzz.selectionClick();
    final mod = m.features.contains('chat.moderate') && line.userId.isNotEmpty;
    final pin = m.features.contains('chat.pin');
    final pinnedNow = m.pinned?.id == line.id && m.pinned?.platform == line.platform;
    Widget act(IconData icon, String label, String value, {bool red = false}) => ListTile(
      leading: Icon(icon, color: red ? Canopy.bad : Canopy.bright),
      title: Text(
        label,
        style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: red ? Canopy.bad : Canopy.bright),
      ),
      onTap: () => Navigator.pop(context, value),
    );
    final picked = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Canopy.panel,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (context) => SafeArea(
        child: SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(6, 12, 6, 8),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Padding(
                padding: EdgeInsets.fromLTRB(12, 0, 12, 6),
                child: _Line(line: line, look: look),
              ),
              act(Icons.reply_rounded, t('Reply'), 'reply'),
              act(Icons.content_copy_rounded, t('Copy'), 'copy'),
              act(Icons.record_voice_over_rounded, t('Read Aloud'), 'read'),
              if (pin) act(Icons.push_pin_outlined, pinnedNow ? t('Unpin From Stream') : t('Pin to Stream'), 'pin'),
              if (mod) ...[
                act(Icons.delete_outline_rounded, t('Delete'), 'delete', red: true),
                act(Icons.timer_outlined, t('Timeout ›'), 'timeout', red: true),
                act(Icons.block_rounded, t('Ban'), 'ban', red: true),
              ],
            ],
          ),
        ),
      ),
    );
    if (picked == null || !mounted) return;
    switch (picked) {
      case 'reply':
        if (!m.canSendTo(line.platform)) {
          _say(t('SprigCast On The PC Can\'t Send To {0} Yet', [Canopy.platformName(line.platform)]));
          return;
        }
        setState(() => sendTo = line.platform);
        text.text = '@${line.user} ';
        text.selection = TextSelection.collapsed(offset: text.text.length);
        typing.requestFocus();
      case 'copy':
        await Clipboard.setData(ClipboardData(text: line.text));
        _say(t('Copied'));
      case 'read':
        // said by SprigCast's Text to Speech on the PC, so it's heard on stream
        await _ask('tts.say', {'text': '${line.user} says ${line.text}'}, t('Reading It Aloud'));
      case 'pin':
        await (pinnedNow
            ? _ask('chat.unpin', {}, t('Unpinned'))
            : _ask('chat.pin', {'platform': line.platform, 'id': line.id}, t('Pinned to Stream')));
      case 'delete':
        await _ask('chat.delete', {'platform': line.platform, 'id': line.id}, t('Deleted'));
      case 'timeout':
        await _timeout(line);
      case 'ban':
        if (await _confirmBan(line) && mounted) {
          await banWithUndo(context, m, line.platform, line.userId, line.user, inChat: true);
        }
    }
  }

  Future<void> _ask(String action, Map<String, dynamic> data, String done) async {
    try {
      await m.client.ask(action, data);
      _say(done);
    } on ApiError catch (e) {
      _say(e.message);
    } catch (_) {
      _say(t("SprigCast didn't answer. Try again."));
    }
  }

  Future<void> _timeout(ChatLine line) async {
    final lengths = [(60, t('1 Minute')), (600, t('10 Minutes')), (3600, t('1 Hour')), (86400, t('1 Day'))];
    final seconds = await showModalBottomSheet<int>(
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
                t('Timeout {0}', [_short(line.user)]),
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
              ),
            ),
            for (final (s, words) in lengths)
              ListTile(
                leading: Icon(Icons.timer_outlined, color: Canopy.bad),
                title: Text(
                  words,
                  style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bright),
                ),
                onTap: () => Navigator.pop(context, s),
              ),
          ],
        ),
      ),
    );
    if (seconds == null) return;
    await _ask('chat.timeout', {
      'platform': line.platform,
      'userId': line.userId,
      'seconds': seconds,
    }, t('{0} Timed Out', [line.user]));
  }

  Future<bool> _confirmBan(ChatLine line) async {
    final yes = await showModalBottomSheet<bool>(
      context: context,
      backgroundColor: Canopy.panel,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (context) => SafeArea(
        child: Padding(
          padding: EdgeInsets.fromLTRB(18, 18, 18, 14),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                t('Ban {0}?', [_short(line.user)]),
                style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
              ),
              SizedBox(height: 4),
              Text(
                t("On {0}. They can't chat there until you unban them.", [Canopy.platformName(line.platform)]),
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15, color: Canopy.muted),
              ),
              SizedBox(height: 14),
              Row(
                children: [
                  Expanded(
                    child: CanopyButton(label: t('Cancel'), onTap: () => Navigator.pop(context, false)),
                  ),
                  SizedBox(width: 10),
                  Expanded(
                    child: CanopyButton.job(Canopy.remove, label: t('Ban'), onTap: () => Navigator.pop(context, true)),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
    return yes ?? false;
  }

  Widget _list(List<ChatLine> lines) {
    return lines.isEmpty
        ? Center(
            child: Padding(
              padding: EdgeInsets.all(16),
              child: Text(
                eventsOnly
                    ? t('Follows, subs and raids show here.')
                    // away with only YouTube named: nothing here can read it (Petal 2027-01-01)
                    : _reading && _own.reading.isNotEmpty && _own.reading.values.every((v) => v == pcOnly)
                    ? t('{0} chat needs SprigCast running on your PC', [Canopy.platformName('youtube')])
                    : t('Chat shows here as it comes in.'),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 16),
              ),
            ),
          )
        : _Faded(
            child: ListView.builder(
              key: const ValueKey('feed'),
              controller: scroll,
              reverse: true, // newest at the bottom, and it stays there as lines arrive
              padding: EdgeInsets.fromLTRB(12, 6, 12, 8),
              itemCount: lines.length,
              itemBuilder: (context, i) {
                final line = lines[lines.length - 1 - i];
                if (line.isEvent) return _EventCard(line: line, size: look.textSize);
                return GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onLongPress: () => _lineSheet(line),
                  child: _Line(line: line, look: look, mention: _mentions(line)),
                );
              },
            ),
          );
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([m, _own]),
      builder: (context, _) {
        final live = _shown();
        final lines = _held ?? live;
        final held = _held;
        final reading = _reading;
        final health = chatHealth(reading ? _own.reading : m.reading);
        final fresh = held == null
            ? 0
            : held.isEmpty
            ? live.length
            : live.length - 1 - live.lastIndexOf(held.last);
        final connected = m.link == Link.connected;
        final bot = m.chatBot;
        final botQuick = bot == null ? const <BotCommand>[] : m.botLayout.quickOf(bot.commands);
        final pinned = m.pinned;
        return LayoutBuilder(
          builder: (context, box) {
            // a short screen (small phone sideways, big text) keeps the feed: quick replies and the pinned card step aside
            final short = box.maxHeight < 330 * MediaQuery.textScalerOf(context).scale(1);
            return Column(
              children: [
                // which chat (All or one place) and Events Only; viewers and the live time are in the app's header
                Padding(
                  padding: EdgeInsets.fromLTRB(12, 10, 12, 6),
                  child: LayoutBuilder(
                    builder: (context, box) {
                      final narrow = box.maxWidth < 300;
                      return Row(
                        children: [
                          _PlaceChip(show: show, onTap: _pickShow),
                          SizedBox(width: 6),
                          Semantics(
                            button: true,
                            selected: eventsOnly,
                            label: t('Events Only'),
                            excludeSemantics: true,
                            child: _Pill(
                              icon: narrow ? null : Icons.filter_alt_outlined,
                              words: narrow ? t('Events') : t('Events Only'),
                              on: eventsOnly,
                              onTap: () => setState(() {
                                eventsOnly = !eventsOnly;
                                _held = null;
                              }),
                            ),
                          ),
                        ],
                      );
                    },
                  ),
                ),
                // (PC Offline and Switched Off say it beside this, on a tablet)
                if (!connected && !reading && !AnywhereStatePage.showsFor(m))
                  _StatusLine(
                    children: [
                      TextSpan(
                        text: t("Not connected to SprigCast. New chat shows once it's back."),
                        style: TextStyle(color: Canopy.bad),
                      ),
                    ],
                  ),
                if ((connected || reading) && !health.isEmpty)
                  // user 2026-12-15 (iPad): the long line was clipped, "best we shrink the wording or remove
                  // completly": a dot and one logo per place (bright = chat reads, dim = not yet, red ring = off),
                  // short words only while one is connecting or off; a tap tells each place's whole story
                  _StatusLine(
                    key: reading && !connected ? const Key('chatAway') : null,
                    dot: health.live.isEmpty ? null : Canopy.add,
                    words: health.words,
                    onTap: () => _healthSheet(health),
                    children: [
                      for (final p in health.live)
                        WidgetSpan(
                          alignment: PlaceholderAlignment.middle,
                          child: Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: PlatformMark(platform: p, size: 18),
                          ),
                        ),
                      for (final o in health.other)
                        WidgetSpan(
                          alignment: PlaceholderAlignment.middle,
                          child: Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: _DimMark(platform: o.$1, bad: o.$3),
                          ),
                        ),
                      if (health.short != null)
                        TextSpan(
                          text: health.short,
                          style: TextStyle(color: health.anyBad ? Canopy.bad : Canopy.muted),
                        ),
                      // away from the PC (Petal 2027-01-01): said once here, never beside "Connecting…"
                      if (health.short == null && reading && !connected)
                        TextSpan(
                          text: t('Away from your PC'),
                          style: TextStyle(color: Canopy.muted),
                        ),
                    ],
                  ),
                if (pinned != null)
                  _Pinned(pinned: pinned, look: look, onUnpin: () => _ask('chat.unpin', {}, t('Unpinned'))),
                if (held != null)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 2),
                    child: Text(
                      t('Paused · Scroll Down to Resume'),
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
                              label: fresh == 1
                                  ? t('1 new chat line, go to newest')
                                  : t('{0} new chat lines, go to newest', [fresh]),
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
                                        t('{0} New', [fresh > 99 ? '99+' : fresh]),
                                        style: TextStyle(
                                          color: Canopy.pickText,
                                          fontSize: 15,
                                          fontWeight: FontWeight.w800,
                                        ),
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
                if (modesOn(m).isNotEmpty && !short)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(14, 2, 14, 2),
                    child: Row(
                      children: [
                        Icon(Icons.tune_rounded, size: 16, color: Canopy.warn),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            modesOn(m).join(' · '),
                            key: const Key('modesOn'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(color: Canopy.warn, fontWeight: FontWeight.w800, fontSize: 13),
                          ),
                        ),
                      ],
                    ),
                  ),
                ValueListenableBuilder<BanNote?>(
                  valueListenable: banNote,
                  builder: (context, note, _) => note == null
                      ? const SizedBox.shrink()
                      : Container(
                          key: const Key('banNote'),
                          padding: const EdgeInsets.fromLTRB(14, 6, 10, 6),
                          decoration: BoxDecoration(
                            color: Canopy.panel,
                            border: Border(top: BorderSide(color: Canopy.edge)),
                          ),
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(
                                  note.words,
                                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 14),
                                ),
                              ),
                              if (note.undo case final undo?) ...[
                                const SizedBox(width: 10), // a long name never touches Undo (Petal)
                                SmallButton(key: const Key('banUndo'), label: t('Undo'), onTap: () => undo()),
                              ],
                            ],
                          ),
                        ),
                ),
                if ((look.quick.isNotEmpty || botQuick.isNotEmpty) && connected && !short)
                  SizedBox(
                    height: 44,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      padding: EdgeInsets.fromLTRB(12, 4, 12, 6),
                      children: [
                        // starred Chat Bot commands first (sent as the bot, Also Does too), then quick replies (sent
                        // as you); a reply that is also a starred command shows once
                        for (final c in botQuick)
                          Padding(
                            padding: const EdgeInsets.only(right: 7),
                            child: Semantics(
                              button: true,
                              label: t('Run {0}', [c.name]),
                              excludeSemantics: true,
                              child: _BotPill(
                                words: c.name,
                                job: botColor(m.botLayout, c),
                                onTap: () => sendBotCommand(context, m, c),
                              ),
                            ),
                          ),
                        for (final q in look.quick)
                          if (!botQuick.any((c) => c.name.toLowerCase() == q.trim().toLowerCase()))
                            Padding(
                              padding: const EdgeInsets.only(right: 7),
                              child: Semantics(
                                button: true,
                                label: t('Send {0}', [q]),
                                excludeSemantics: true,
                                child: _Pill(words: q, onTap: () => _send(q)),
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
                        key: const Key('sendTo'),
                        behavior: HitTestBehavior.opaque, // the gap between the logo and the arrow too
                        onTap: connected ? _pickTarget : null,
                        child: Container(
                          padding: EdgeInsets.symmetric(horizontal: 6, vertical: 11),
                          foregroundDecoration: connected
                              ? null
                              : BoxDecoration(color: Canopy.chrome.withValues(alpha: 0.45)),
                          child: Semantics(
                            button: true,
                            label: t('Send to {0}', [Canopy.platformName(sendTo)]),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                sendTo == 'all'
                                    ? Icon(Icons.forum_outlined, size: 22, color: Canopy.bright)
                                    : PlatformMark(platform: sendTo, size: 22),
                                const SizedBox(width: 4),
                                Icon(Icons.expand_more_rounded, size: 18, color: Canopy.muted),
                              ],
                            ),
                          ),
                        ),
                      ),
                      SizedBox(width: 8),
                      Expanded(
                        // away from the PC (Petal 2027-01-01): the box dims, its hint stays readable
                        child: TextField(
                          controller: text,
                          focusNode: typing,
                          enabled: connected,
                          textInputAction: TextInputAction.send,
                          onSubmitted: (_) => _send(),
                          maxLength: CompanionModel.sendMax(sendTo),
                          style: TextStyle(color: Canopy.bright, fontSize: 16),
                          decoration: InputDecoration(
                            isDense: true,
                            counterText: '',
                            hintText: !connected && reading ? null : t('Say something…'),
                            // the longer away hint shrinks a little rather than being cut on a small phone
                            hint: !connected && reading
                                ? OneLine(
                                    t("Send on your PC's Wi-Fi"),
                                    least: 0.7,
                                    style: TextStyle(color: Canopy.muted, fontSize: 16),
                                  )
                                : null,
                            hintStyle: TextStyle(color: Canopy.muted),
                            filled: true,
                            fillColor: connected ? Canopy.field : Canopy.field.withValues(alpha: 0.5),
                            contentPadding: EdgeInsets.symmetric(horizontal: 12, vertical: 12),
                            enabledBorder: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                              borderSide: BorderSide(color: Canopy.fieldEdge),
                            ),
                            disabledBorder: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                              borderSide: BorderSide(color: Canopy.fieldEdge),
                            ),
                            focusedBorder: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                              borderSide: BorderSide(color: Canopy.pickEdge, width: 1.5),
                            ),
                          ),
                        ),
                      ),
                      SizedBox(width: 8),
                      Opacity(
                        opacity: connected ? 1 : 0.55,
                        child: Raised(
                          job: Canopy.save,
                          onTap: connected && !sending ? _send : null,
                          child: SizedBox(
                            width: 44,
                            height: 44,
                            child: Icon(Icons.send_rounded, color: Canopy.save.ink, size: 22),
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
      },
    );
  }
}

/// A small rounded pill: a quick reply, a filter.
/// A starred Chat Bot command above the chat box: its key colour and a bolt, so it reads apart from quick replies.
class _BotPill extends StatelessWidget {
  const _BotPill({required this.words, required this.job, required this.onTap});
  final String words;
  final Job job;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => GestureDetector(
    onTap: onTap,
    child: Container(
      padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: job.fill,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: job.edge, width: 1.5),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.smart_toy_rounded, size: 16, color: job.ink),
          SizedBox(width: 5),
          Text(
            words,
            maxLines: 1,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: job.ink),
          ),
        ],
      ),
    ),
  );
}

class _Pill extends StatelessWidget {
  const _Pill({this.icon, required this.words, this.on = false, this.onTap});
  final IconData? icon;
  final String words;
  final bool on;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final ink = on ? Canopy.pickText : Canopy.text;
    final pill = Container(
      padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: on ? Canopy.pick : Canopy.button,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[Icon(icon, size: 17, color: ink), SizedBox(width: 5)],
          Text(
            words,
            maxLines: 1,
            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: ink),
          ),
        ],
      ),
    );
    return onTap == null ? pill : GestureDetector(onTap: onTap, child: pill);
  }
}

/// All, or one place's logo and name: which chat the feed shows. Tap to pick.
class _PlaceChip extends StatelessWidget {
  const _PlaceChip({required this.show, required this.onTap});
  final String show;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: t('Showing {0}', [Canopy.platformName(show)]),
      excludeSemantics: true,
      child: GestureDetector(
        onTap: onTap,
        child: Container(
          padding: EdgeInsets.fromLTRB(10, 6, 6, 6),
          decoration: BoxDecoration(
            color: Canopy.pick,
            borderRadius: BorderRadius.circular(999),
            border: Border.all(color: Canopy.pickEdge, width: 1.5),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (show == 'all')
                Text(
                  t('All'),
                  style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.pickText),
                )
              else
                PlatformMark(platform: show, size: 18),
              const SizedBox(width: 5),
              Icon(Icons.expand_more_rounded, size: 17, color: Canopy.pickText),
            ],
          ),
        ),
      ),
    );
  }
}

/// A chatter's badge: its picture when the PC sends one, else a small coloured square with its first letter.
class _Badge extends StatelessWidget {
  const _Badge(this.badge, this.size);
  final ChatBadge badge;
  final double size;

  static Color colour(String id) => switch (id) {
    'broadcaster' || 'owner' => Canopy.live,
    'moderator' => Canopy.add,
    'vip' => Canopy.clip.fill,
    'subscriber' || 'founder' || 'member' => Canopy.twitch,
    'verified' || 'partner' || 'staff' => Canopy.apply.edge,
    'og' => Canopy.edit,
    _ => Canopy.muted,
  };

  @override
  Widget build(BuildContext context) {
    final box = Container(
      width: size,
      height: size,
      alignment: Alignment.center,
      decoration: BoxDecoration(color: colour(badge.id), borderRadius: BorderRadius.circular(size * 0.27)),
      child: Text(
        badge.id == 'vip' ? 'V' : (badge.title.isEmpty ? '?' : badge.title.characters.first.toUpperCase()),
        style: TextStyle(fontSize: size * 0.62, height: 1, fontWeight: FontWeight.w900, color: Colors.white),
      ),
    );
    return Tooltip(
      message: badge.title,
      child: Padding(
        padding: const EdgeInsets.only(right: 3),
        child: badge.url.isEmpty
            ? box
            : Image(image: ChatTab.emotePicture(badge.url), width: size, height: size, errorBuilder: (_, _, _) => box),
      ),
    );
  }
}

class _Line extends StatelessWidget {
  const _Line({required this.line, required this.look, this.mention = false, this.maxLines});
  final ChatLine line;
  final ChatLook look;
  final bool mention;
  final int? maxLines;

  @override
  Widget build(BuildContext context) {
    final size = look.textSize;
    final marks = look.marks(line.text);
    final word = mention || marks.isNotEmpty;
    final band = line.first ? Canopy.firstBand : (word ? Canopy.wordBand : null);
    final bar = line.first ? Canopy.add : (word ? Canopy.edit : null);
    final bubbles = look.style == ChatStyle.bubbles;
    final back = band ?? (bubbles ? Canopy.card : null);
    // contrast against what shows through: the band is see-through over the page
    final name = readable(line.color ?? Canopy.platform(line.platform), Color.alphaBlend(back ?? Canopy.bg, Canopy.bg));
    final body = TextStyle(
      color: line.notice ? Canopy.muted : (line.action ? name : Canopy.text),
      fontStyle: line.action || line.notice ? FontStyle.italic : FontStyle.normal,
    );
    final emote = size * 1.4;
    final spans = <InlineSpan>[
      for (final b in line.badges.where((b) => b.id != 'first'))
        WidgetSpan(alignment: PlaceholderAlignment.middle, child: _Badge(b, size * 0.95)),
      if (line.user.isNotEmpty)
        TextSpan(
          text: _short(line.user),
          style: TextStyle(fontWeight: FontWeight.w800, color: name),
        ),
      if (line.first)
        WidgetSpan(
          alignment: PlaceholderAlignment.middle,
          child: Container(
            margin: EdgeInsets.only(left: 5),
            padding: EdgeInsets.symmetric(horizontal: 5, vertical: 1),
            decoration: BoxDecoration(color: Canopy.add, borderRadius: BorderRadius.circular(6)),
            child: Text(
              t('First Chat'),
              style: TextStyle(fontSize: size * 0.72, fontWeight: FontWeight.w900, color: Canopy.save.ink),
            ),
          ),
        ),
      if (line.user.isNotEmpty) TextSpan(text: line.action ? ' ' : '  '),
      ..._body(body, marks, emote),
    ];
    final words = Text.rich(
      TextSpan(children: spans),
      maxLines: maxLines,
      overflow: maxLines == null ? null : TextOverflow.ellipsis,
      style: TextStyle(fontSize: size, height: look.style == ChatStyle.compact ? 1.25 : 1.35),
    );
    final row = Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: EdgeInsets.only(top: size * 0.15),
          child: PlatformMark(platform: line.platform, size: size * 1.15),
        ),
        SizedBox(width: 7),
        Expanded(child: words),
      ],
    );
    final gap = look.style == ChatStyle.compact ? 3.0 : 7.0;
    if (back == null) {
      return Padding(
        padding: EdgeInsets.only(bottom: gap),
        child: row,
      );
    }
    return Container(
      margin: EdgeInsets.only(bottom: gap),
      padding: EdgeInsets.fromLTRB(bar == null ? 9 : 7, 6, 9, 6),
      decoration: BoxDecoration(
        color: back,
        borderRadius: BorderRadius.circular(12),
        border: bar == null ? null : Border(left: BorderSide(color: bar, width: 3)),
      ),
      child: row,
    );
  }

  /// The words with emote pictures in their places (when on) and highlight words marked.
  List<InlineSpan> _body(TextStyle style, List<(int, int)> marks, double emote) {
    final parts = line.parts.isEmpty ? [ChatPart.words(line.text)] : line.parts;
    final out = <InlineSpan>[];
    var at = 0; // where this part starts in line.text (parts follow the text in order)
    for (final p in parts) {
      if (p.isEmote && look.emotes) {
        out.add(
          WidgetSpan(
            alignment: PlaceholderAlignment.middle,
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: 1),
              child: Semantics(
                label: p.text,
                child: Image(
                  image: ChatTab.emotePicture(p.url!),
                  height: emote,
                  width: p.h > 0 ? emote * p.w / p.h : emote,
                  fit: BoxFit.contain,
                  errorBuilder: (_, _, _) => Text(p.text, style: style),
                ),
              ),
            ),
          ),
        );
      } else {
        out.addAll(_marked(p.text, at, style, marks));
      }
      at += p.text.length;
    }
    return out;
  }

  List<InlineSpan> _marked(String piece, int start, TextStyle style, List<(int, int)> marks) {
    final end = start + piece.length;
    final here = marks.where((m) => m.$1 >= start && m.$2 <= end).toList();
    if (here.isEmpty) return [TextSpan(text: piece, style: style)];
    final out = <InlineSpan>[];
    var at = start;
    for (final (a, b) in here) {
      if (a < at) continue;
      if (a > at) out.add(TextSpan(text: piece.substring(at - start, a - start), style: style));
      out.add(
        TextSpan(
          text: piece.substring(a - start, b - start),
          style: style.copyWith(fontWeight: FontWeight.w900, backgroundColor: Canopy.edit.withValues(alpha: 0.33)),
        ),
      );
      at = b;
    }
    if (at < end) out.add(TextSpan(text: piece.substring(at - start), style: style));
    return out;
  }
}

/// A follow, sub, raid, cheer, gift, tip or redeem as a tinted card with an icon tile (Petal companion-ui-3).
class _EventCard extends StatelessWidget {
  const _EventCard({required this.line, required this.size});
  final ChatLine line;
  final double size;

  @override
  Widget build(BuildContext context) {
    final (:colours, :icon, :title, :more) = eventLook(line);
    final (fill, edge) = colours;
    return Semantics(
      label: [
        title,
        if (more.isNotEmpty) more,
        t('on {0}', [Canopy.platformName(line.platform)]),
      ].join(', '),
      excludeSemantics: true,
      child: Container(
        margin: EdgeInsets.only(bottom: 7),
        padding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        decoration: BoxDecoration(
          color: fill.withValues(alpha: Canopy.dark ? 0.14 : 0.12),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: fill, width: 1.2),
        ),
        child: Row(
          children: [
            Container(
              width: 30,
              height: 30,
              decoration: BoxDecoration(
                color: fill,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: edge),
              ),
              child: Icon(icon, size: 18, color: Colors.white),
            ),
            SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: TextStyle(fontSize: size * 0.95, fontWeight: FontWeight.w900, color: Canopy.bright),
                  ),
                  if (more.isNotEmpty)
                    Text(
                      more,
                      style: TextStyle(fontSize: size * 0.8, fontWeight: FontWeight.w700, color: Canopy.muted),
                    ),
                ],
              ),
            ),
            SizedBox(width: 6),
            PlatformMark(platform: line.platform, size: 16),
          ],
        ),
      ),
    );
  }
}

/// The line pinned on stream, with × to take it down.
class _Pinned extends StatelessWidget {
  const _Pinned({required this.pinned, required this.look, required this.onUnpin});
  final PinnedLine pinned;
  final ChatLook look;
  final VoidCallback onUnpin;

  @override
  Widget build(BuildContext context) {
    final line = pinned.line;
    return Container(
      margin: EdgeInsets.fromLTRB(12, 0, 12, 6),
      padding: EdgeInsets.fromLTRB(11, 7, 6, 7),
      decoration: BoxDecoration(
        color: Canopy.button,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Canopy.buttonEdge, width: 1.2),
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.push_pin_outlined, size: 15, color: Canopy.muted),
                    SizedBox(width: 4),
                    Text(
                      t('Pinned to Stream'),
                      style: TextStyle(fontSize: 13, fontWeight: FontWeight.w800, color: Canopy.muted),
                    ),
                  ],
                ),
                SizedBox(height: 2),
                if (line != null)
                  _Line(
                    line: line,
                    look: look.copy(style: ChatStyle.classic, size: 15),
                    maxLines: 2,
                  )
                else
                  Text(
                    t('A chat line'),
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: Canopy.text),
                  ),
              ],
            ),
          ),
          Semantics(
            button: true,
            label: t('Unpin From Stream'),
            excludeSemantics: true,
            child: IconButton(
              onPressed: onUnpin,
              icon: Icon(Icons.close_rounded, color: Canopy.bright, size: 20),
            ),
          ),
        ],
      ),
    );
  }
}

class PlatformMark extends StatelessWidget {
  const PlatformMark({super.key, required this.platform, this.size = 20, this.on = true});
  final String platform;
  final double size;

  /// Off: the same tile in grey at 45%, keeping its shape (as the PC's platform tiles, 2026-12-17).
  final bool on;

  static const known = {'twitch', 'youtube', 'kick', 'tiktok'};

  static const _grey = ColorFilter.matrix(<double>[
    0.2126, 0.7152, 0.0722, 0, 0, //
    0.2126, 0.7152, 0.0722, 0, 0, //
    0.2126, 0.7152, 0.0722, 0, 0, //
    0, 0, 0, 1, 0,
  ]);

  @override
  Widget build(BuildContext context) {
    if (!known.contains(platform)) {
      return Icon(Icons.forum_outlined, size: size, color: Canopy.muted);
    }
    // Official logos (shapes from Simple Icons, CC0) on their own brand colours: assets/brand/<platform>.png.
    final tile = Image.asset(
      'assets/brand/$platform.png',
      width: size,
      height: size,
      filterQuality: FilterQuality.medium,
    );
    if (on) return tile;
    return Opacity(
      opacity: 0.45,
      child: ColorFiltered(colorFilter: _grey, child: tile),
    );
  }
}

String _short(String name) => name.characters.length > 20 ? '${name.characters.take(19)}…' : name;

/// How each place's chat is doing, from chat.recent's reading (live, connecting, waiting: why, offline: why), for
/// the Chat tab's status line (Petal companion-ui-3): "Chat Connected ·" with the logos that read, then each place
/// that doesn't, in SprigCast's own words; red only when a place is off with a reason.
class ChatHealth {
  ChatHealth(this.live, this.other);
  final List<String> live;
  final List<(String platform, String words, bool bad)> other;

  bool get isEmpty => live.isEmpty && other.isEmpty;

  /// Whether a place's chat is off with a reason (red).
  bool get anyBad => other.any((o) => o.$3);

  /// The few words beside the logos: only while a place is off or connecting, never the long help (that sits
  /// behind a tap).
  String? get short {
    if (anyBad) {
      return t('Chat Off On {0}', [other.where((o) => o.$3).map((o) => Canopy.platformName(o.$1)).join(', ')]);
    }
    if (other.any((o) => o.$2.endsWith(t('Connecting…')))) return t('Connecting…');
    return null;
  }

  /// The whole line as words (screen readers, tests).
  String get words => [
    if (live.isNotEmpty) t('Chat Connected · {0}', [live.map(Canopy.platformName).join(', ')]),
    for (final o in other) o.$2,
  ].join(' · ');
}

ChatHealth chatHealth(Map<String, dynamic> reading) {
  final live = <String>[];
  final other = <(String, String, bool)>[];
  for (final p in const ['twitch', 'youtube', 'kick', 'tiktok']) {
    final state = reading[p];
    if (state is! String || state.isEmpty) continue;
    final name = Canopy.platformName(p);
    if (state == 'live') {
      live.add(p);
    } else if (state == 'connecting') {
      other.add((p, t('{0} Connecting…', [name]), false));
    } else if (state.startsWith('waiting:')) {
      other.add((p, '$name: ${state.substring(8).trim()}', false));
    } else if (state == pcOnly) {
      other.add((p, t('{0} chat needs SprigCast running on your PC', [name]), false));
    } else if (state.startsWith('unset:')) {
      other.add((p, t('{0}: Add Your Channel On The PC (Chat, Names)', [name]), false));
    } else if (state.startsWith('offline:')) {
      other.add((p, '$name: ${state.substring(8).trim()}', true));
    } else {
      other.add((p, '$name: $state', state == 'offline'));
    }
  }
  return ChatHealth(live, other);
}

class _StatusLine extends StatelessWidget {
  const _StatusLine({super.key, required this.children, this.dot, this.words, this.onTap});
  final List<InlineSpan> children;
  final Color? dot;
  final String? words;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final line = Padding(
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
          if (onTap != null) Icon(Icons.info_outline_rounded, color: Canopy.muted, size: 18),
        ],
      ),
    );
    if (onTap == null) return line;
    return InkWell(key: const Key('chatHealthLine'), onTap: onTap, child: line);
  }
}

/// A place's logo while its chat doesn't read yet: dim, with a red ring when it is off for a reason.
class _DimMark extends StatelessWidget {
  const _DimMark({required this.platform, required this.bad});
  final String platform;
  final bool bad;

  @override
  Widget build(BuildContext context) {
    final mark = PlatformMark(platform: platform, size: 18, on: false);
    if (!bad) return mark;
    return Container(
      padding: const EdgeInsets.all(1.5),
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        border: Border.all(color: Canopy.bad, width: 1.5),
      ),
      child: mark,
    );
  }
}

/// Messages scroll away under the header (user 2026-12-22): the top edge fades into the page, never a hard cut.
class _Faded extends StatelessWidget {
  const _Faded({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => Stack(
    children: [
      Positioned.fill(child: child),
      Positioned(
        left: 0,
        right: 0,
        top: 0,
        height: 40,
        child: IgnorePointer(
          child: DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [Canopy.bg, Canopy.bg, Canopy.bg.withValues(alpha: 0)],
                stops: const [0, 0.25, 1],
              ),
            ),
          ),
        ),
      ),
    ],
  );
}

/// Bans, then says so with an Undo for 8 seconds where the PC can undo it (features list chat.unban, PR 3233;
/// Petal's review 16). YouTube's undo needs the ban's id, which the ban's answer gives.
/// The last ban from Chat, on its own row between the chat and the quick replies for its 8 seconds (Petal: a
/// floating message covered the quick replies, and on a tablet Home's sound words).
class BanNote {
  BanNote(this.words, {this.undo});
  final String words;
  final Future<void> Function()? undo;
}

final banNote = ValueNotifier<BanNote?>(null);
Timer? _banGone;

Future<void> banWithUndo(
  BuildContext context,
  CompanionModel m,
  String platform,
  String userId,
  String name, {
  bool inChat = false,
}) async {
  final say = ScaffoldMessenger.of(context);
  void show(String words, {VoidCallback? undo}) {
    if (inChat) {
      _banGone?.cancel();
      banNote.value = BanNote(words, undo: undo == null ? null : () async => undo());
      _banGone = Timer(
        undo == null ? const Duration(seconds: 4) : const Duration(seconds: 8),
        () => banNote.value = null,
      );
      return;
    }
    say
      ..hideCurrentSnackBar()
      ..showSnackBar(
        undo == null
            ? SnackBar(
                content: Text(words, style: TextStyle(color: Canopy.bright)),
                backgroundColor: Canopy.panel,
                duration: const Duration(seconds: 4),
              )
            : noteWithButton(
                say,
                words,
                label: t('Undo'),
                time: const Duration(seconds: 8),
                onTap: undo,
                color: Canopy.bright,
                background: Canopy.panel,
              ),
      );
  }

  Map<String, dynamic> got;
  try {
    got = await m.client.ask('chat.ban', {'platform': platform, 'userId': userId});
  } on ApiError catch (e) {
    return show(e.message);
  } catch (_) {
    return show(t("SprigCast didn't answer. Try again."));
  }
  final canUndo = m.features.contains('chat.unban');
  PhoneLog.add('chat: banned on $platform${canUndo ? ', undo offered' : ''}');
  show(
    t('{0} Banned', [name]),
    undo: !canUndo
        ? null
        : () async {
            try {
              await m.client.ask('chat.unban', {
                'platform': platform,
                'userId': userId,
                if (got['banId'] != null) 'banId': '${got['banId']}',
              });
              PhoneLog.add('chat: ban undone on $platform');
              show(t('{0} Unbanned', [name]));
            } on ApiError catch (e) {
              show(e.message);
            } catch (_) {
              show(t("SprigCast didn't answer. Try again."));
            }
          },
  );
}
