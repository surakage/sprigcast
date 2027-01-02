// The Bot tab (Chat Bot upgrade 10; user 2026-12-16 "a separate tab for chatbot ... like a deck ... organized ... 3-5
// shown on the chat page", "with mod capabilities as well"). Two sides:
//  - Commands: a key per Chat Bot command the streamer made on the PC (new ones appear by themselves). Tap sends it as
//    the bot (its Also Does runs too); a command that needs a name or words asks first. Organize: hold and drag to
//    move, tap for Show On Chat (up to 5, shown above the chat box) or Hide. Timers pause/resume up top.
//  - Mod: chat modes per place (Slow, Followers, Subs, Emotes; Shield held 1 s), Auto Mod with Recent Bans and Undo,
//    and Find A Chatter (recent chatters: Timeout, Ban after a yes).
// All over the phone link; each part shows only when the PC offers it (chatbot.phone, chat.modes, automod.bans,
// chat.moderate). The layout is kept on the phone.
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../api/client.dart';
import '../api/model.dart';
import 'chat_tab.dart' show PlatformMark, banWithUndo;
import 'kit.dart' show CanopyToggle, SmallButton;
import 'raised.dart';
import 'theme.dart';
import '../i18n.dart';

/// A key's colour says its job, like every button in SprigCast (colour sheet: one colour, one job): Chat lime for a
/// command that sends chat, Clip magenta when it also makes a clip. Not picked per key, so colours never mix jobs.
Job botColor(BotLayout layout, BotCommand c) => c.clips ? Canopy.clip : Canopy.chat;

final Set<String> _sending = {};

/// Send a command from anywhere (a key, the Chat page's row): asks for a name or words first when it needs them,
/// ignores a second tap while the first is on its way, and says Sent or why not.
Future<void> sendBotCommand(BuildContext context, CompanionModel m, BotCommand c) async {
  if (_sending.contains(c.name)) return;
  final messenger = ScaffoldMessenger.of(context);
  String? args;
  if (c.asks.isNotEmpty) {
    args = await _askArgs(context, c);
    if (args == null || args.trim().isEmpty) return;
  }
  _sending.add(c.name);
  Buzz.lightImpact();
  try {
    final said = await m.runBot(c, args: args?.trim());
    messenger.showSnackBar(SnackBar(content: Text(said)));
  } finally {
    _sending.remove(c.name);
  }
}

Future<String?> _askArgs(BuildContext context, BotCommand c) {
  final words = TextEditingController();
  final who = c.asks == 'user';
  return showDialog<String>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(
        who ? t('{0}: Who?', [c.name]) : t('{0}: What Words?', [c.name]),
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
      ),
      content: TextField(
        key: const Key('botArgs'),
        controller: words,
        autofocus: true,
        textInputAction: TextInputAction.send,
        onSubmitted: (v) => Navigator.pop(context, v),
        decoration: InputDecoration(hintText: who ? t('Their name') : t('Words to add')),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(t('Cancel'))),
        CanopyButton.job(Canopy.save, label: t('Send'), onTap: () => Navigator.pop(context, words.text)),
      ],
    ),
  );
}

class BotTab extends StatefulWidget {
  const BotTab({super.key, required this.model});
  final CompanionModel model;

  @override
  State<BotTab> createState() => _BotTabState();
}

class _BotTabState extends State<BotTab> {
  CompanionModel get m => widget.model;
  bool mod = false;
  bool organize = false;
  String group = '';
  String find = '';

  bool get hasMod =>
      m.features.contains('chat.modes') || m.features.contains('automod.bans') || m.features.contains('chat.moderate');

  void _say(String text) {
    if (!mounted) return; // the PC answered after this page closed
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  @override
  Widget build(BuildContext context) {
    final bot = m.chatBot;
    if (bot == null) return const SizedBox.shrink();
    final pad = snug(context) ? 10.0 : 14.0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (hasMod)
          Padding(
            padding: EdgeInsets.fromLTRB(pad, pad, pad, 0),
            child: _Halves(
              left: t('Commands'),
              right: t('Mod'),
              rightPicked: mod,
              onPick: (r) => setState(() {
                mod = r;
                organize = false;
              }),
            ),
          ),
        Expanded(child: mod ? ModSide(model: m) : _commands(bot, pad)),
      ],
    );
  }

  Widget _commands(ChatBot bot, double pad) {
    final connected = m.link == Link.connected;
    final layout = m.botLayout;
    final all = layout.sorted(bot.commands.where((c) => c.on).toList());
    final groups = {
      for (final c in all)
        if (c.group.isNotEmpty) c.group,
    }.toList()..sort();
    final words = find.trim().toLowerCase();
    final shown = [
      for (final c in all)
        if ((organize || !layout.hidden.contains(c.name)) &&
            (group.isEmpty || c.group == group) &&
            (words.isEmpty || c.name.toLowerCase().contains(words) || c.about.toLowerCase().contains(words)))
          c,
    ];
    return CustomScrollView(
      slivers: [
        SliverPadding(
          padding: EdgeInsets.fromLTRB(pad, pad, pad, 0),
          sliver: SliverList.list(
            children: [
              // Timed Messages on its own row, Find beside a named Organize (Petal's review 13)
              _timers(bot, connected),
              const SizedBox(height: 10),
              Row(
                children: [
                  if (all.length > 12)
                    Expanded(
                      child: TextField(
                        key: const Key('botFind'),
                        onChanged: (v) => setState(() => find = v),
                        decoration: InputDecoration(
                          isDense: true,
                          hintText: t('Find'),
                          prefixIcon: const Icon(Icons.search_rounded),
                          filled: true,
                          fillColor: Canopy.field,
                          border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
                          enabledBorder: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(14),
                            borderSide: BorderSide(color: Canopy.fieldEdge),
                          ),
                        ),
                      ),
                    )
                  else
                    const Spacer(),
                  const SizedBox(width: 9),
                  organize
                      ? CanopyButton.job(
                          Canopy.save,
                          key: const Key('botDone'),
                          label: t('Done'),
                          onTap: () => setState(() => organize = false),
                        )
                      : SmallButton(
                          key: const Key('botOrganize'),
                          icon: Icons.edit_rounded,
                          label: t('Organize'),
                          onTap: all.isEmpty ? null : () => setState(() => organize = true),
                        ),
                ],
              ),
              if (organize) ...[
                const SizedBox(height: 10),
                Text(
                  t('Hold a key and drag it to move it. Tap a key to star it for the Chat page or hide it.'),
                  style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
                ),
              ],
              if (groups.isNotEmpty) ...[
                const SizedBox(height: 10),
                SizedBox(
                  height: 34,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    children: [
                      for (final g in ['', ...groups])
                        Padding(
                          padding: const EdgeInsets.only(right: 7),
                          child: Chip2(
                            label: g.isEmpty ? t('All') : g,
                            on: group == g,
                            onTap: () => setState(() => group = g),
                          ),
                        ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 12),
              if (all.isEmpty)
                Text(
                  t('No commands yet. Make them in SprigCast under Tools > Chat Bot, and they show here.'),
                  style: TextStyle(color: Canopy.muted, fontSize: 15),
                )
              else if (shown.isEmpty)
                Text(t('Nothing called that.'), style: TextStyle(color: Canopy.muted, fontSize: 15)),
            ],
          ),
        ),
        SliverPadding(
          padding: EdgeInsets.fromLTRB(pad, 0, pad, pad),
          sliver: SliverLayoutBuilder(
            builder: (context, box) {
              // like the Deck's keys: about 118 points each, two across on a cover screen, up to eight on a tablet
              final across = (box.crossAxisExtent / 118).floor().clamp(2, 8);
              return SliverGrid(
                gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                  crossAxisCount: across,
                  mainAxisSpacing: 9,
                  crossAxisSpacing: 9,
                  mainAxisExtent: 92,
                ),
                delegate: SliverChildBuilderDelegate(
                  childCount: shown.length,
                  (context, i) => _key(shown[i], all, connected),
                ),
              );
            },
          ),
        ),
      ],
    );
  }

  /// Each timed message: its words, how often and where (changed on the PC, under Tools > Chat Bot).
  Future<void> _timerSheet(ChatBot bot) => showModalBottomSheet<void>(
    context: context,
    backgroundColor: Canopy.panel,
    isScrollControlled: true,
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
    builder: (context) => SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.7),
        child: ListView(
          key: const Key('botTimerSheet'),
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 8),
          children: [
            Text(
              t('Timed Messages'),
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 17, color: Canopy.bright),
            ),
            const SizedBox(height: 4),
            Text(
              bot.timersPaused ? t('All paused right now.') : t('Each is said only where you are live.'),
              style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 10),
            for (final t in bot.timerList) BotTimerRow(timer: t, paused: bot.timersPaused),
            Text(
              t('Change them in SprigCast under Tools > Chat Bot.'),
              style: TextStyle(color: Canopy.muted, fontSize: 13),
            ),
          ],
        ),
      ),
    ),
  );

  Widget _timers(ChatBot bot, bool connected) => BotSwitch(
    key: const Key('botTimers'),
    icon: bot.timersPaused ? Icons.pause_circle_rounded : Icons.schedule_rounded,
    iconColor: bot.timersPaused ? Canopy.standBy : Canopy.muted,
    label: t('Timed Messages'),
    sub: bot.timers == 0
        ? t('None set')
        : bot.timersPaused
        ? t('Paused')
        : t('{0} running', [bot.timers]),
    value: !bot.timersPaused,
    onTap: connected && bot.timers > 0 ? () => _flipTimers(bot) : null,
    // a tap on the row opens the list; the switch pauses them (Petal's review 13)
    onOpen: bot.timerList.isNotEmpty && !organize ? () => _timerSheet(bot) : null,
  );

  Future<void> _flipTimers(ChatBot bot) async {
    final want = !bot.timersPaused;
    setState(() => bot.timersPaused = want);
    try {
      final r = await m.client.ask('chatbot.timers', {'paused': want});
      if (r['paused'] is bool) bot.timersPaused = r['paused'] == true;
    } on ApiError catch (e) {
      bot.timersPaused = !want;
      _say(e.message);
    }
    if (mounted) setState(() {});
  }

  Widget _key(BotCommand c, List<BotCommand> all, bool connected) {
    final layout = m.botLayout;
    final key = BotKey(
      c,
      job: botColor(layout, c),
      starred: layout.quick.contains(c.name),
      hidden: layout.hidden.contains(c.name),
      organizing: organize,
      onTap: organize ? () => _settings(c) : (connected ? () => sendBotCommand(context, m, c) : null),
    );
    if (!organize) return key;
    return DragTarget<String>(
      onWillAcceptWithDetails: (d) => d.data != c.name,
      onAcceptWithDetails: (d) => _move(d.data, c.name, all),
      builder: (context, over, _) => LongPressDraggable<String>(
        data: c.name,
        delay: const Duration(milliseconds: 250),
        onDragStarted: Buzz.selectionClick,
        feedback: SizedBox(
          width: 110,
          height: 88,
          child: Material(color: Colors.transparent, child: key),
        ),
        childWhenDragging: Opacity(opacity: 0.3, child: key),
        child: AnimatedScale(scale: over.isEmpty ? 1 : 0.94, duration: const Duration(milliseconds: 120), child: key),
      ),
    );
  }

  /// Put the dragged key where the key it was dropped on is (that one and the rest move along).
  void _move(String from, String to, List<BotCommand> all) {
    final order = [for (final c in all) c.name]..remove(from);
    order.insert(order.indexOf(to).clamp(0, order.length), from);
    final was = m.botLayout;
    m.saveBotLayout(BotLayout(order: order, hidden: {...was.hidden}, quick: [...was.quick], colors: {...was.colors}));
  }

  Future<void> _settings(BotCommand c) async {
    await showModalBottomSheet<void>(
      context: context,
      backgroundColor: Canopy.panel,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (context) => _KeySheet(model: m, command: c),
    );
    if (mounted) setState(() {});
  }
}

/// Two halves picked like the Share tab's Camera | Screen.
class _Halves extends StatelessWidget {
  const _Halves({required this.left, required this.right, required this.rightPicked, required this.onPick});
  final String left, right;
  final bool rightPicked;
  final ValueChanged<bool> onPick;

  @override
  Widget build(BuildContext context) {
    Widget half(String words, bool picked, bool isRight) => Expanded(
      child: Semantics(
        button: true,
        selected: picked,
        child: GestureDetector(
          onTap: () => onPick(isRight),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 160),
            height: 44,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: picked ? Canopy.pick : Colors.transparent,
              borderRadius: BorderRadius.circular(999),
              border: Border.all(color: picked ? Canopy.pickEdge : Colors.transparent),
            ),
            child: Text(
              words,
              style: TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 16,
                color: picked ? Canopy.pickText : Canopy.text,
              ),
            ),
          ),
        ),
      ),
    );
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: Canopy.section,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: Canopy.sectionEdge),
      ),
      child: Row(children: [half(left, !rightPicked, false), half(right, rightPicked, true)]),
    );
  }
}

/// A row with an icon, a name and what it's doing now, and a switch (the whole row taps).
class BotSwitch extends StatelessWidget {
  const BotSwitch({
    super.key,
    required this.icon,
    required this.iconColor,
    required this.label,
    required this.sub,
    required this.value,
    required this.onTap,
    this.onOpen,
  });
  final IconData icon;
  final Color iconColor;
  final String label, sub;
  final bool value;
  final VoidCallback? onTap;

  /// A tap on the row (not the switch) opens what it is about; the switch alone flips it.
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) => Semantics(
    toggled: value,
    label: '$label, $sub',
    excludeSemantics: true,
    child: Opacity(
      opacity: onTap == null && onOpen == null ? 0.55 : 1,
      child: Material(
        color: Canopy.button,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: BorderSide(color: Canopy.buttonEdge),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onOpen ?? onTap,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
            child: Row(
              children: [
                Icon(icon, size: 26, color: iconColor),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        label,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 16),
                      ),
                      Text(
                        sub,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 13),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                if (onOpen == null)
                  CanopyToggle(value: value)
                else ...[
                  GestureDetector(
                    key: const Key('botSwitchFlip'),
                    behavior: HitTestBehavior.opaque,
                    onTap: onTap,
                    child: Opacity(
                      opacity: onTap == null ? 0.55 : 1,
                      child: CanopyToggle(value: value),
                    ),
                  ),
                  const SizedBox(width: 4),
                  Icon(Icons.chevron_right_rounded, color: Canopy.muted),
                ],
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

/// One command key, Deck-style: its colour, the name, a Mods or Subs tag, a bolt when it also does something, a star
/// when it's on the Chat page. Hidden keys show (dimmed, eye off) only while organizing.
class BotKey extends StatelessWidget {
  const BotKey(
    this.c, {
    super.key,
    required this.job,
    required this.starred,
    required this.hidden,
    required this.organizing,
    required this.onTap,
  });
  final BotCommand c;
  final Job job;
  final bool starred, hidden, organizing;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tag = switch (c.level) {
      'mods' => t('Mods'),
      'subs' => t('Subs'),
      _ => null,
    };
    return Semantics(
      button: true,
      label: [
        organizing ? t('Change {0}', [c.name]) : t('Send {0}', [c.name]),
        if (tag != null) t('{0} only', [tag]),
        if (c.places.isNotEmpty) t('says it on {0}', [c.places.map(Canopy.platformName).join(', ')]),
        if (c.alsoDoes.isNotEmpty) t('also {0}', [c.alsoDoes.join(', ')]),
        if (starred) t('on the Chat page'),
        if (hidden) t('hidden'),
      ].join(', '),
      excludeSemantics: true,
      child: Opacity(
        opacity: onTap == null || hidden ? 0.5 : 1,
        child: Raised(
          job: job,
          radius: 18,
          ring: organizing ? job.edge : null,
          ringWidth: 2.5,
          onTap: onTap,
          child: Stack(
            children: [
              Positioned.fill(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(8, 8, 8, 8),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          if (c.alsoDoes.isNotEmpty) Icon(Icons.bolt_rounded, size: 17, color: job.ink),
                          if (c.asks.isNotEmpty) Icon(Icons.person_add_alt_rounded, size: 16, color: job.ink),
                          if (c.places.isNotEmpty) ...[
                            if (c.alsoDoes.isNotEmpty || c.asks.isNotEmpty) const SizedBox(width: 4),
                            for (final p in c.places)
                              Padding(
                                padding: const EdgeInsets.symmetric(horizontal: 1),
                                child: PlatformMark(platform: p, size: 14),
                              ),
                          ],
                        ],
                      ),
                      FittedBox(
                        fit: BoxFit.scaleDown,
                        child: Text(
                          c.name,
                          maxLines: 1,
                          style: TextStyle(color: job.ink, fontWeight: FontWeight.w900, fontSize: 17),
                        ),
                      ),
                      if (tag != null)
                        Container(
                          margin: const EdgeInsets.only(top: 3),
                          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 1),
                          decoration: BoxDecoration(
                            color: job.ink.withValues(alpha: 0.16),
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Text(
                            tag,
                            style: TextStyle(color: job.ink, fontWeight: FontWeight.w800, fontSize: 11),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
              if (starred) Positioned(top: 6, right: 7, child: Icon(Icons.star_rounded, size: 18, color: job.ink)),
              if (organizing)
                Positioned(
                  top: 6,
                  left: 7,
                  child: Icon(
                    hidden ? Icons.visibility_off_rounded : Icons.drag_indicator_rounded,
                    size: 18,
                    color: job.ink.withValues(alpha: 0.8),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A key's settings while organizing: Show On Chat (up to 5; when full, pick one to swap out) and Hide.
class _KeySheet extends StatefulWidget {
  const _KeySheet({required this.model, required this.command});
  final CompanionModel model;
  final BotCommand command;

  @override
  State<_KeySheet> createState() => _KeySheetState();
}

class _KeySheetState extends State<_KeySheet> {
  CompanionModel get m => widget.model;
  BotCommand get c => widget.command;
  bool swapping = false;

  void _save(void Function(BotLayout l) change) {
    final next = m.botLayout.copy();
    change(next);
    m.saveBotLayout(next);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final layout = m.botLayout;
    final starred = layout.quick.contains(c.name);
    final all = m.chatBot?.commands ?? const [];
    // only the ones on the Chat page: a command deleted or turned off on the PC doesn't take a place
    final quick = layout.quickOf(all);
    final full = !starred && quick.length >= BotLayout.mostQuick;
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              c.name,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 20),
            ),
            if (c.about.isNotEmpty) Text(c.about, style: TextStyle(color: Canopy.muted, fontSize: 14)),
            const SizedBox(height: 14),
            BotSwitch(
              key: const Key('botStar'),
              icon: starred ? Icons.star_rounded : Icons.star_outline_rounded,
              iconColor: starred ? Canopy.edit : Canopy.muted,
              label: t('Show On Chat'),
              sub: starred ? t('Above the chat box') : t('{0} of {1} picked', [quick.length, BotLayout.mostQuick]),
              value: starred,
              onTap: () {
                if (starred) {
                  _save((l) => l.quick.remove(c.name));
                } else if (full) {
                  setState(() => swapping = true);
                } else {
                  final shown = {for (final q in quick) q.name};
                  _save(
                    (l) => l.quick
                      ..removeWhere((n) => !shown.contains(n))
                      ..add(c.name),
                  );
                }
              },
            ),
            if (swapping && full) ...[
              const SizedBox(height: 10),
              Text(
                t('The Chat page holds {0}. Tap one to swap out for {1}:', [BotLayout.mostQuick, c.name]),
                style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w700, fontSize: 14),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final q in quick)
                    Chip2(
                      label: q.name,
                      on: false,
                      onTap: () {
                        swapping = false;
                        _save((l) => l.quick[l.quick.indexOf(q.name)] = c.name);
                      },
                    ),
                ],
              ),
            ],
            const SizedBox(height: 16),
            BotSwitch(
              key: const Key('botHide'),
              icon: Icons.visibility_off_rounded,
              iconColor: Canopy.muted,
              label: t('Hide This Key'),
              sub: layout.hidden.contains(c.name) ? t('Hidden until you show it again') : t('Shown'),
              value: layout.hidden.contains(c.name),
              onTap: () => _save((l) => l.hidden.contains(c.name) ? l.hidden.remove(c.name) : l.hidden.add(c.name)),
            ),
            const SizedBox(height: 16),
            CanopyButton.job(Canopy.save, label: t('Done'), onTap: () => Navigator.pop(context)),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------------------------------------------
// Mod side: Modes | Auto Mod | Chatters, one at a time so the phone never gets a long stacked page.

class ModSide extends StatefulWidget {
  const ModSide({super.key, required this.model});
  final CompanionModel model;

  @override
  State<ModSide> createState() => _ModSideState();
}

class _ModSideState extends State<ModSide> {
  CompanionModel get m => widget.model;
  late String part = _parts.first;
  String place = '';
  List<Map<String, dynamic>> bans = [];
  bool bansRead = false;

  List<String> get _parts => [
    if (m.features.contains('chat.modes')) 'Modes',
    'Auto Mod',
    if (m.features.contains('chat.moderate')) 'Chatters',
    if (m.features.contains('chatbot.unfollows')) 'Unfollows',
  ];

  @override
  void initState() {
    super.initState();
    m.loadChatModes().catchError((_) {});
    _readBans();
  }

  Future<void> _readBans() async {
    if (!m.features.contains('automod.bans')) return;
    try {
      final r = await m.client.ask('automod.bans');
      bans = ((r['bans'] as List?) ?? const []).whereType<Map>().map((b) => b.cast<String, dynamic>()).toList();
    } catch (_) {}
    if (mounted) setState(() => bansRead = true);
  }

  void _say(String text) {
    if (!mounted) return; // the PC answered after this page closed
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  void _pick(String p) {
    setState(() => part = p);
    if (p == 'Unfollows') _readUnfollows();
  }

  Future<void> _readUnfollows([Map<String, dynamic> change = const {}]) async {
    try {
      await m.loadUnfollows(change);
    } on ApiError catch (e) {
      _say(e.message);
    } catch (_) {
      _say(t("SprigCast didn't answer. Try again."));
    }
    if (mounted) setState(() {});
  }

  Future<bool> _ask(String action, Map<String, dynamic> data, String done) async {
    try {
      await m.client.ask(action, data);
      _say(done);
      return true;
    } on ApiError catch (e) {
      _say(e.message);
    } catch (_) {
      _say(t("SprigCast didn't answer. Try again."));
    }
    return false;
  }

  @override
  Widget build(BuildContext context) {
    final pad = snug(context) ? 10.0 : 14.0;
    final parts = _parts;
    if (!parts.contains(part)) part = parts.first;
    return ListView(
      padding: EdgeInsets.all(pad),
      children: [
        // one row that shares the width: every tab in sight without sliding, on an SE in French too (Hawthorn's
        // iPhone pictures, Petal 2027-01-01)
        Row(
          key: const Key('modTabs'),
          children: [
            for (final (i, p) in parts.indexed) ...[
              if (i > 0) const SizedBox(width: 6),
              Flexible(
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Chip2(label: t(p), on: part == p, onTap: () => _pick(p)),
                ),
              ),
            ],
          ],
        ),
        const SizedBox(height: 12),
        ...switch (part) {
          'Modes' => _modes(),
          'Chatters' => _chatters(),
          'Unfollows' => _unfollows(),
          _ => _automod(),
        },
      ],
    );
  }

  // ---- chat modes, per place: only what that place can do ----

  List<Widget> _modes() {
    final places = m.chatModes.keys.toList();
    if (places.isEmpty) {
      return [Text(t('No chat is connected on the PC yet.'), style: TextStyle(color: Canopy.muted, fontSize: 15))];
    }
    if (!places.contains(place)) place = places.first;
    final now = m.chatModes[place]!;
    final connected = m.link == Link.connected;
    Future<void> set(Map<String, dynamic> change, String done) async {
      Buzz.selectionClick();
      if (await _ask('chat.modes.set', {'place': place, ...change}, done)) {
        await m.loadChatModes().catchError((_) {});
      }
    }

    Widget flip(String key, String label, String onWords, IconData icon, {Object on = true, Object off = false}) {
      final value = now[key];
      final isOn = value is bool ? value : (value is num && value > 0);
      return Padding(
        padding: const EdgeInsets.only(bottom: 9),
        child: BotSwitch(
          key: Key('mode-$key'),
          icon: icon,
          iconColor: isOn ? Canopy.warn : Canopy.muted,
          label: label,
          sub: isOn ? onWords : t('Off'),
          value: isOn,
          onTap: connected
              ? () => set({key: isOn ? off : on}, isOn ? t('{0} Off', [label]) : t('{0} On', [label]))
              : null,
        ),
      );
    }

    return [
      if (places.length > 1) ...[
        Wrap(
          spacing: 8,
          children: [
            for (final p in places)
              Chip2(label: Canopy.platformName(p), on: place == p, onTap: () => setState(() => place = p)),
          ],
        ),
        const SizedBox(height: 10),
      ],
      if (now.containsKey('slow'))
        flip(
          'slow',
          t('Slow Mode'),
          t('{0} seconds between messages', [now['slow']]),
          Icons.hourglass_bottom_rounded,
          on: 30,
          off: 0,
        ),
      if (now.containsKey('followersOnly'))
        flip(
          'followersOnly',
          t('Followers Only'),
          (now['followersOnly'] as num? ?? 0) > 0
              ? t('Followed {0} minutes or more', [now['followersOnly']])
              : t('Any follower'),
          Icons.favorite_rounded,
          on: 10,
          off: -1,
        ),
      if (now.containsKey('subsOnly'))
        flip('subsOnly', t('Subs Only'), t('Only subscribers can chat'), Icons.star_rounded),
      if (now.containsKey('emoteOnly'))
        flip('emoteOnly', t('Emotes Only'), t('Only emotes in chat'), Icons.mood_rounded),
      if (now.containsKey('shield')) ...[
        const SizedBox(height: 6),
        _Shield(
          on: now['shield'] == true,
          onChange: connected ? (v) => set({'shield': v}, v ? t('Shield Mode On') : t('Shield Mode Off')) : null,
        ),
      ],
    ];
  }

  // ---- Auto Mod and its recent bans ----

  List<Widget> _automod() {
    final bot = m.chatBot;
    final connected = m.link == Link.connected;
    final open = bans.where((b) => b['undone'] != true).toList();
    return [
      if (bot != null)
        BotSwitch(
          key: const Key('botAutoMod'),
          icon: Icons.shield_rounded,
          iconColor: bot.automodOn ? Canopy.save.fill : Canopy.muted,
          label: t('Auto Mod'),
          sub: bot.automodOn ? t('On: spam and bots are handled for you') : t('Off'),
          value: bot.automodOn,
          onTap: connected ? () => _flipAutomod(bot) : null,
        ),
      if (m.features.contains('automod.bans')) ...[
        const SizedBox(height: 16),
        Text(
          t('Recent Bans'),
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 17),
        ),
        const SizedBox(height: 8),
        if (bansRead && open.isEmpty)
          Text(t('Nobody banned by Auto Mod lately.'), style: TextStyle(color: Canopy.muted, fontSize: 15)),
        for (final b in open.take(20))
          _Row(
            platform: '${b['platform'] ?? ''}',
            name: '${b['user'] ?? ''}',
            why: '${b['rule'] ?? ''}',
            action: t('Undo'),
            onTap: connected ? () => _undo(b) : null,
          ),
      ],
    ];
  }

  Future<void> _flipAutomod(ChatBot bot) async {
    final want = !bot.automodOn;
    setState(() => bot.automodOn = want);
    try {
      await m.client.ask('automod.set', {
        'settings': {'on': want},
      });
    } on ApiError catch (e) {
      bot.automodOn = !want;
      _say(e.message);
    }
    if (mounted) setState(() {});
  }

  Future<void> _undo(Map<String, dynamic> ban) async {
    if (await _ask('automod.unban', {'ban': '${ban['id']}'}, t('{0} Unbanned', [ban['user']]))) await _readBans();
  }

  // ---- Find A Chatter: the people who chatted lately, newest first ----

  List<Widget> _chatters() {
    final seen = <String>{};
    final people = <ChatLine>[];
    for (final l in m.chat.reversed) {
      if (l.isEvent || l.userId.isEmpty) continue;
      if (seen.add('${l.platform}/${l.userId}')) people.add(l);
      if (people.length >= 30) break;
    }
    final connected = m.link == Link.connected;
    if (people.isEmpty) {
      return [Text(t('Nobody has chatted yet.'), style: TextStyle(color: Canopy.muted, fontSize: 15))];
    }
    return [
      for (final p in people)
        _Row(
          platform: p.platform,
          name: p.user,
          why: p.text,
          // (TikTok's chat is read through TikFinity: nothing can be done to a chatter there, and it says so)
          action: p.platform == 'tiktok' ? t('Reading only') : t('Moderate'),
          onTap: connected && p.platform != 'tiktok' ? () => _chatter(p) : null,
        ),
    ];
  }

  // ---- Twitch Unfollows: who stopped following, from a look at the follower list every 30 minutes ----

  List<Widget> _unfollows() {
    final u = m.unfollows;
    final connected = m.link == Link.connected;
    if (u == null) {
      return [Text(t('Reading…'), style: TextStyle(color: Canopy.muted, fontSize: 15))];
    }
    final checked = u.checked == 0
        ? (u.on ? t('First look in about a minute.') : t('Not tracking yet.'))
        : t('Looked {0}{1}: {2} followers.', [
            ago(u.checked),
            u.login.isEmpty ? '' : t(' at {0}', [u.login]),
            u.followers,
          ]);
    return [
      BotSwitch(
        key: const Key('unfollowTrack'),
        icon: Icons.person_remove_rounded,
        iconColor: Canopy.platform('twitch'),
        label: t('Track Unfollows'),
        sub: t('Twitch only, kept private on your PC'),
        value: u.on,
        onTap: connected ? () => _readUnfollows({'track': !u.on}) : null,
      ),
      const SizedBox(height: 10),
      Row(
        children: [
          Expanded(
            child: Text(
              checked,
              style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w700),
            ),
          ),
          const SizedBox(width: 8),
          CanopyButton.job(
            Canopy.apply,
            key: const Key('unfollowCheck'),
            label: t('Check Now'),
            onTap: connected && u.on
                ? () async {
                    await _readUnfollows({'checkNow': true});
                    _say(t('Looking at your followers now…'));
                  }
                : null,
          ),
        ],
      ),
      if (u.problem.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text(
          u.problem,
          style: TextStyle(color: Canopy.bad, fontSize: 14, fontWeight: FontWeight.w700),
        ),
      ],
      const SizedBox(height: 12),
      if (u.lines.isEmpty)
        Text(
          u.on ? t('Nobody has unfollowed since tracking started.') : t('Turn it on to see who stops following.'),
          style: TextStyle(color: Canopy.muted, fontSize: 15),
        )
      else ...[
        for (final l in u.lines)
          _Row(
            platform: 'twitch',
            name: l.name,
            why: l.back > 0
                ? t('Left {0}, followed again {1}', [ago(l.left), ago(l.back)])
                : t('Left {0}', [ago(l.left)]),
            tag: l.back > 0 ? t('Came Back') : null,
            action: t('Forget'),
            onTap: connected ? () => _readUnfollows({'forget': l.id}) : null,
          ),
        Align(
          alignment: Alignment.centerRight,
          child: TextButton(
            key: const Key('unfollowForgetAll'),
            onPressed: connected ? _forgetAll : null,
            child: Text(
              t('Forget All'),
              style: TextStyle(color: Canopy.bad, fontWeight: FontWeight.w800),
            ),
          ),
        ),
      ],
    ];
  }

  Future<void> _forgetAll() async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(t('Forget every unfollow?')),
        content: Text(t('The list empties. Tracking stays on.')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(t('Cancel'))),
          CanopyButton.job(Canopy.remove, label: t('Forget All'), onTap: () => Navigator.pop(context, true)),
        ],
      ),
    );
    if (yes == true) await _readUnfollows({'forget': 'all'});
  }

  Future<void> _chatter(ChatLine p) async {
    final lengths = [(60, t('Timeout 1 Minute')), (600, t('Timeout 10 Minutes')), (3600, t('Timeout 1 Hour'))];
    final picked = await showModalBottomSheet<int>(
      context: context,
      backgroundColor: Canopy.panel,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.all(14),
              child: Text(
                t('{0} on {1}', [p.user, Canopy.platformName(p.platform)]),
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
            ListTile(
              leading: Icon(Icons.block_rounded, color: Canopy.bad),
              title: Text(
                t('Ban…'),
                style: TextStyle(fontWeight: FontWeight.w800, color: Canopy.bad),
              ),
              onTap: () => Navigator.pop(context, -1),
            ),
          ],
        ),
      ),
    );
    if (picked == null || !mounted) return;
    if (picked > 0) {
      await _ask('chat.timeout', {
        'platform': p.platform,
        'userId': p.userId,
        'seconds': picked,
      }, t('{0} Timed Out', [p.user]));
      return;
    }
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(
          t('Ban {0}?', [p.user]),
          style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800),
        ),
        content: Text(t("On {0}. They can't chat there until you unban them.", [Canopy.platformName(p.platform)])),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(t('Cancel'))),
          CanopyButton.job(Canopy.remove, label: t('Ban'), onTap: () => Navigator.pop(context, true)),
        ],
      ),
    );
    if (yes == true && mounted) await banWithUndo(context, m, p.platform, p.userId, p.user);
  }
}

/// A person row: platform logo, name, a short why or their last line, and one action.
class _Row extends StatelessWidget {
  const _Row({
    required this.platform,
    required this.name,
    required this.why,
    required this.action,
    this.tag,
    this.onTap,
  });
  final String platform, name, why, action;
  final String? tag;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 8),
    child: Container(
      padding: const EdgeInsets.fromLTRB(12, 8, 8, 8),
      decoration: BoxDecoration(
        color: Canopy.button,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Canopy.buttonEdge),
      ),
      child: Row(
        children: [
          PlatformMark(platform: platform, size: 20),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(
                      child: Text(
                        name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 15),
                      ),
                    ),
                    if (tag != null) ...[
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 1),
                        decoration: BoxDecoration(
                          color: Canopy.save.fill,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: Canopy.save.edge),
                        ),
                        child: Text(
                          tag!,
                          style: TextStyle(color: Canopy.save.ink, fontWeight: FontWeight.w800, fontSize: 11),
                        ),
                      ),
                    ],
                  ],
                ),
                if (why.isNotEmpty)
                  Text(
                    why,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          TextButton(
            onPressed: onTap,
            child: Text(action, style: const TextStyle(fontWeight: FontWeight.w800)),
          ),
        ],
      ),
    ),
  );
}

/// Shield Mode (Twitch): red, held 1 s to turn on so it never goes on by a slip; one tap turns it off.
class _Shield extends StatefulWidget {
  const _Shield({required this.on, required this.onChange});
  final bool on;
  final ValueChanged<bool>? onChange;

  @override
  State<_Shield> createState() => _ShieldState();
}

class _ShieldState extends State<_Shield> with SingleTickerProviderStateMixin {
  late final AnimationController hold = AnimationController(vsync: this, duration: const Duration(seconds: 1))
    ..addStatusListener((s) {
      if (s == AnimationStatus.completed) {
        Buzz.heavyImpact();
        widget.onChange?.call(true);
        hold.reset();
      }
    });

  @override
  void dispose() {
    hold.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final can = widget.onChange != null;
    return Semantics(
      button: true,
      toggled: widget.on,
      label: widget.on ? t('Shield Mode on. Tap to turn off') : t('Shield Mode. Hold for one second to turn on'),
      excludeSemantics: true,
      child: Opacity(
        opacity: can ? 1 : 0.55,
        child: Listener(
          // held 1 s to turn on (the ring fills); let go early and nothing happens. On: one tap turns it off.
          onPointerDown: can && !widget.on ? (_) => hold.forward() : null,
          onPointerUp: can && !widget.on ? (_) => hold.isCompleted ? null : hold.reverse() : null,
          onPointerCancel: can && !widget.on ? (_) => hold.reset() : null,
          child: GestureDetector(
            onTap: can && widget.on ? () => widget.onChange!(false) : null,
            child: AnimatedBuilder(
              animation: hold,
              builder: (context, _) => Container(
                padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    colors: [Canopy.remove.fill, Canopy.remove.fill, Canopy.button, Canopy.button],
                    stops: [0, widget.on ? 1 : hold.value, widget.on ? 1 : hold.value, 1],
                  ),
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: Canopy.remove.edge),
                ),
                child: Row(
                  children: [
                    Icon(Icons.security_rounded, size: 26, color: widget.on ? Canopy.remove.ink : Canopy.bad),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            widget.on ? t('Shield Mode Is On') : t('Shield Mode'),
                            style: TextStyle(
                              color: widget.on ? Canopy.remove.ink : Canopy.bright,
                              fontWeight: FontWeight.w800,
                              fontSize: 16,
                            ),
                          ),
                          Text(
                            widget.on ? t('Tap to turn it off') : t('For raids or hate. Hold 1 second to turn on'),
                            style: TextStyle(
                              color: widget.on ? Canopy.remove.ink.withValues(alpha: 0.85) : Canopy.muted,
                              fontWeight: FontWeight.w700,
                              fontSize: 13,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Modes that are on, in short words for the Chat page ("Subs Only on Twitch"), so none is forgotten.
List<String> modesOn(CompanionModel m) => [
  for (final e in m.chatModes.entries)
    for (final (key, words) in [
      ('shield', t('Shield Mode')),
      ('subsOnly', t('Subs Only')),
      ('emoteOnly', t('Emotes Only')),
      ('followersOnly', t('Followers Only')),
      ('slow', t('Slow Mode')),
    ])
      if (e.value[key] == true || (e.value[key] is num && (e.value[key] as num) > 0))
        t('{0} on {1}', [words, Canopy.platformName(e.key)]),
];

/// "5 min ago", "3 h ago", "2 days ago" from the PC's epoch seconds.
String ago(int epoch, {DateTime? now}) {
  final d = (now ?? DateTime.now()).difference(DateTime.fromMillisecondsSinceEpoch(epoch * 1000));
  if (d.inMinutes < 1) return t('just now');
  if (d.inMinutes < 60) return t('{0} min ago', [d.inMinutes]);
  if (d.inHours < 24) return t('{0} h ago', [d.inHours]);
  final days = d.inDays;
  return days == 1 ? t('yesterday') : t('{0} days ago', [days]);
}

/// One timed message in the Timed Messages sheet: words, every N minutes, place tiles, on or off.
class BotTimerRow extends StatelessWidget {
  const BotTimerRow({super.key, required this.timer, required this.paused});
  final BotTimer timer;
  final bool paused;

  @override
  Widget build(BuildContext context) {
    final running = timer.on && !paused;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Container(
        padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
        decoration: BoxDecoration(
          color: Canopy.button,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Canopy.buttonEdge),
        ),
        child: Row(
          children: [
            Icon(
              running ? Icons.schedule_rounded : Icons.pause_circle_rounded,
              size: 20,
              color: running ? Canopy.muted : Canopy.standBy,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    timer.name,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 15),
                  ),
                  if (timer.everyMin > 0 || !timer.on)
                    Text(
                      [
                        if (timer.everyMin > 0) t('Every {0} min', [timer.everyMin]),
                        if (!timer.on) t('Off'),
                      ].join(' · '),
                      style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 13),
                    ),
                ],
              ),
            ),
            for (final p in timer.places)
              Padding(
                padding: const EdgeInsets.only(left: 3),
                child: PlatformMark(platform: p, size: 18),
              ),
          ],
        ),
      ),
    );
  }
}
