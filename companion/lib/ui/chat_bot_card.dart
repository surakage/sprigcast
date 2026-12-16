// The Chat Bot card on the Live tab (Chat Bot upgrade 10, user "all of them" 2026-12-16): run the PC's Chat Bot from
// the phone. Fire any command (its reply goes out as the bot's, its Also Does runs), pause or resume the timers, and
// turn Auto Mod on or off. Over the same phone link (chatbot.list / chatbot.run / chatbot.timers / automod.set);
// shown only when the PC says "chatbot.phone".
import 'package:flutter/services.dart' show HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart';
import '../api/model.dart';
import 'menu_sheet.dart' show CanopyToggle;
import 'theme.dart';

/// Commands shown on the card itself; the rest are one tap away in All Commands.
const cardCommands = 8;

class ChatBotCard extends StatefulWidget {
  const ChatBotCard({super.key, required this.model});
  final CompanionModel model;

  @override
  State<ChatBotCard> createState() => _ChatBotCardState();
}

class _ChatBotCardState extends State<ChatBotCard> {
  CompanionModel get m => widget.model;
  final Set<String> _busy = {};

  void _say(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text), backgroundColor: Canopy.panel));

  Future<void> _run(BotCommand c) async {
    if (_busy.contains(c.name)) return;
    setState(() => _busy.add(c.name));
    HapticFeedback.lightImpact();
    try {
      final r = await m.client.ask('chatbot.run', {'command': c.name});
      if (!mounted) return;
      _say(r['sent'] == false ? '${r['why'] ?? '${c.name} was not sent.'}' : 'Sent ${c.name}');
    } on ApiError catch (e) {
      if (mounted) _say(e.message);
    } finally {
      if (mounted) setState(() => _busy.remove(c.name));
    }
  }

  Future<void> _timers(ChatBot bot) async {
    final want = !bot.timersPaused;
    setState(() => bot.timersPaused = want); // shows at once; the PC's answer (and chatbot.changed) settles it
    try {
      final r = await m.client.ask('chatbot.timers', {'paused': want});
      if (r['paused'] is bool) bot.timersPaused = r['paused'] == true;
    } on ApiError catch (e) {
      bot.timersPaused = !want;
      if (mounted) _say(e.message);
    }
    if (mounted) setState(() {});
  }

  Future<void> _automod(ChatBot bot) async {
    final want = !bot.automodOn;
    setState(() => bot.automodOn = want);
    try {
      await m.client.ask('automod.set', {'on': want});
    } on ApiError catch (e) {
      bot.automodOn = !want;
      if (mounted) _say(e.message);
    }
    if (mounted) setState(() {});
  }

  Future<void> _all(ChatBot bot) => showModalBottomSheet<void>(
    context: context,
    backgroundColor: Canopy.panel,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (context) => _AllCommands(commands: bot.commands.where((c) => c.on).toList(), run: _run),
  );

  @override
  Widget build(BuildContext context) {
    final bot = m.chatBot;
    if (bot == null) return const SizedBox.shrink();
    final connected = m.link == Link.connected;
    final on = bot.commands.where((c) => c.on).toList();
    return Section(
      title: 'Chat Bot',
      actions: [
        if (on.length > cardCommands)
          ToolTile(
            key: const Key('botAll'),
            color: Canopy.menu,
            icon: Icons.list_rounded,
            tip: 'All Commands',
            onTap: connected ? () => _all(bot) : null,
          ),
      ],
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          LayoutBuilder(
            builder: (context, box) {
              // side by side when there's room, one above the other on a narrow phone or with big text
              final timers = _Switch(
                key: const Key('botTimers'),
                icon: bot.timersPaused ? Icons.pause_circle_rounded : Icons.schedule_rounded,
                iconColor: bot.timersPaused ? Canopy.standBy : Canopy.muted,
                label: 'Timers',
                sub: bot.timers == 0
                    ? 'None set'
                    : bot.timersPaused
                    ? 'Paused'
                    : '${bot.timers} running',
                value: !bot.timersPaused,
                onTap: connected && bot.timers > 0 ? () => _timers(bot) : null,
              );
              final automod = _Switch(
                key: const Key('botAutoMod'),
                icon: Icons.shield_rounded,
                iconColor: bot.automodOn ? Canopy.save.fill : Canopy.muted,
                label: 'Auto Mod',
                sub: bot.automodOn ? 'On' : 'Off',
                value: bot.automodOn,
                onTap: connected ? () => _automod(bot) : null,
              );
              if (box.maxWidth < 420) {
                return Column(children: [timers, const SizedBox(height: 9), automod]);
              }
              return Row(
                children: [
                  Expanded(child: timers),
                  const SizedBox(width: 9),
                  Expanded(child: automod),
                ],
              );
            },
          ),
          const SizedBox(height: 14),
          if (on.isEmpty)
            Text(
              'No commands yet. Add them in SprigCast under Tools > Chat Bot.',
              style: TextStyle(color: Canopy.muted, fontSize: 15),
            )
          else
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final c in on.take(cardCommands))
                  _CommandChip(c, busy: _busy.contains(c.name), onTap: connected ? () => _run(c) : null),
                if (on.length > cardCommands)
                  _MoreChip(more: on.length - cardCommands, onTap: connected ? () => _all(bot) : null),
              ],
            ),
        ],
      ),
    );
  }
}

/// A row with an icon, a name and what it's doing now, and a switch (the whole row taps).
class _Switch extends StatelessWidget {
  const _Switch({
    super.key,
    required this.icon,
    required this.iconColor,
    required this.label,
    required this.sub,
    required this.value,
    required this.onTap,
  });
  final IconData icon;
  final Color iconColor;
  final String label, sub;
  final bool value;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    toggled: value,
    label: '$label, $sub',
    excludeSemantics: true,
    child: Opacity(
      opacity: onTap == null ? 0.55 : 1,
      child: Material(
        color: Canopy.button,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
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
                CanopyToggle(value: value),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}

/// One command: tap sends it. Lime like every other chat send; a small tag says Mods or Subs, a bolt says it also
/// does something (clip, marker, sound, bloom).
class _CommandChip extends StatelessWidget {
  const _CommandChip(this.c, {required this.busy, required this.onTap});
  final BotCommand c;
  final bool busy;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tag = switch (c.level) {
      'mods' => 'Mods',
      'subs' => 'Subs',
      _ => null,
    };
    return Semantics(
      button: true,
      label: [
        'Send ${c.name}',
        if (tag != null) '$tag only',
        if (c.alsoDoes.isNotEmpty) 'also ${c.alsoDoes.join(', ')}',
      ].join(', '),
      excludeSemantics: true,
      child: Opacity(
        opacity: onTap == null ? 0.55 : (busy ? 0.7 : 1),
        child: Material(
          color: Canopy.chat.fill,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(999),
            side: BorderSide(color: Canopy.chat.edge, width: 1.5),
          ),
          child: InkWell(
            borderRadius: BorderRadius.circular(999),
            onTap: onTap,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 44),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (c.alsoDoes.isNotEmpty) ...[
                      Icon(Icons.bolt_rounded, size: 18, color: Canopy.chat.ink),
                      const SizedBox(width: 3),
                    ],
                    Text(
                      c.name,
                      style: TextStyle(color: Canopy.chat.ink, fontWeight: FontWeight.w800, fontSize: 15),
                    ),
                    if (tag != null) ...[
                      const SizedBox(width: 6),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
                        decoration: BoxDecoration(
                          color: Canopy.chat.ink.withValues(alpha: 0.16),
                          borderRadius: BorderRadius.circular(999),
                        ),
                        child: Text(
                          tag,
                          style: TextStyle(color: Canopy.chat.ink, fontWeight: FontWeight.w800, fontSize: 11),
                        ),
                      ),
                    ],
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

class _MoreChip extends StatelessWidget {
  const _MoreChip({required this.more, required this.onTap});
  final int more;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Opacity(
    opacity: onTap == null ? 0.55 : 1,
    child: Material(
      color: Canopy.button,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(999),
        side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 44),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            child: Text(
              '$more More',
              style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800, fontSize: 15),
            ),
          ),
        ),
      ),
    ),
  );
}

/// Every command, with a search box once there are many; tap one to send it (the sheet stays open).
class _AllCommands extends StatefulWidget {
  const _AllCommands({required this.commands, required this.run});
  final List<BotCommand> commands;
  final Future<void> Function(BotCommand) run;

  @override
  State<_AllCommands> createState() => _AllCommandsState();
}

class _AllCommandsState extends State<_AllCommands> {
  String find = '';

  @override
  Widget build(BuildContext context) {
    final words = find.trim().toLowerCase();
    final shown = [
      for (final c in widget.commands)
        if (words.isEmpty || c.name.toLowerCase().contains(words) || c.about.toLowerCase().contains(words)) c,
    ]..sort((a, b) => a.name.toLowerCase().compareTo(b.name.toLowerCase()));
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.75, maxWidth: 640),
        child: Padding(
          padding: EdgeInsets.fromLTRB(16, 0, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'All Commands',
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w800, fontSize: 19),
              ),
              const SizedBox(height: 4),
              Text('Tap one to send it in chat.', style: TextStyle(color: Canopy.muted, fontSize: 14)),
              if (widget.commands.length > 12) ...[
                const SizedBox(height: 10),
                TextField(
                  key: const Key('botFind'),
                  onChanged: (v) => setState(() => find = v),
                  decoration: InputDecoration(
                    hintText: 'Find a command',
                    prefixIcon: const Icon(Icons.search_rounded),
                    filled: true,
                    fillColor: Canopy.card,
                    border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
                  ),
                ),
              ],
              const SizedBox(height: 12),
              Flexible(
                child: SingleChildScrollView(
                  child: shown.isEmpty
                      ? Text('Nothing called that.', style: TextStyle(color: Canopy.muted))
                      : Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [for (final c in shown) _CommandChip(c, busy: false, onTap: () => widget.run(c))],
                        ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
