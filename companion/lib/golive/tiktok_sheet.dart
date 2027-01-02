// TikTok on the phone (Petal's board 9; user 2027-01-01 "is it possible to set a tiktok sign in, with the url set and
// all they have to do is pull the key from sprigcast", "its hard to type it on the phone so if we could carry it over
// it be easier when saved in sprigcast"). TikTok has no sign-in that hands out keys to SprigCast, and no fixed address,
// so its own place takes the link and the key the PC already has: one tap on Get From My PC, after Send on the PC,
// and every place saved there comes over. Paste It Instead is there for a phone with no PC. Keys are never logged.
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError, Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'phone_live.dart';
import 'setup.dart' show showKeySheet;

/// Whether this phone can ask the PC for its keys now: the home link only (the PC never sends keys through the room).
bool canGetFromPc(CompanionModel? m) =>
    m != null && m.link == Link.connected && !m.viaAnywhere && m.features.contains('phone.streamKeys');

Future<void> showTikTokSheet(BuildContext context, GoSetup setup, CompanionModel? model) =>
    showKitSheet<void>(context, (_) => TikTokSheet(setup: setup, model: model));

class TikTokSheet extends StatefulWidget {
  const TikTokSheet({super.key, required this.setup, this.model, this.ask});
  final GoSetup setup;
  final CompanionModel? model;

  /// Tests: phone.streamKeys's answers.
  final Future<Map<String, dynamic>> Function()? ask;

  @override
  State<TikTokSheet> createState() => _TikTokSheetState();
}

class _TikTokSheetState extends State<TikTokSheet> {
  GoSetup get s => widget.setup;
  bool waiting = false, pasting = false;
  String? said;

  /// What came over, place by place: Ready, or no key in SprigCast (shown once, after Get From My PC).
  List<(String, bool)>? came;

  Future<Map<String, dynamic>> _ask() =>
      widget.ask?.call() ?? widget.model!.client.ask('phone.streamKeys').then((r) => Map<String, dynamic>.from(r));

  Future<void> _get() async {
    Buzz.selectionClick();
    setState(() {
      waiting = true;
      said = null;
      came = null;
    });
    try {
      // the PC asks "Send Your Stream Keys?" and answers {waiting: true} until the streamer picks
      var answer = await _ask();
      final until = DateTime.now().add(const Duration(seconds: 75));
      while (answer['waiting'] == true && mounted) {
        if (DateTime.now().isAfter(until)) throw ApiError('declined', t('Not Sent'));
        await Future<void>.delayed(const Duration(seconds: 2));
        answer = await _ask();
      }
      final places = answer['places'] as List? ?? const [];
      s.takeFromPc(places);
      final sent = {
        for (final p in places)
          if (p is Map) '${p['service'] ?? ''}'.toLowerCase(),
      };
      came = [
        for (final p in [...goPlaces, tiktokPlace]) (p.id, sent.contains(p.id) && s.keys.containsKey(p.id)),
      ];
      if (s.keys.containsKey(tiktokPlace.id)) {
        s.setFromPc(tiktokPlace.id);
        Buzz.mediumImpact();
      }
      PhoneLog.add(
        'tiktok: keys from the PC (${s.keys.containsKey(tiktokPlace.id) ? 'tiktok saved' : 'no tiktok on the PC'})',
      );
    } on ApiError catch (e) {
      said = e.code == 'declined' ? t('Not Sent') : e.message;
    } catch (e) {
      said = '$e';
    }
    if (mounted) setState(() => waiting = false);
  }

  Widget _note(String text) => Text(
    text,
    textAlign: TextAlign.center,
    style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([s, widget.model]), // the PC can come back while this is open
    builder: (context, _) {
      final saved = s.keys.containsKey(tiktokPlace.id);
      final refused = s.refused.contains(tiktokPlace.id);
      final fromPc = canGetFromPc(widget.model) || widget.ask != null;
      if (pasting) return _Paste(setup: s, onDone: () => Navigator.pop(context));
      if (waiting) {
        return KitSheet(
          leading: PlaceLogo(tiktokPlace.id, size: 30),
          title: 'TikTok',
          closeLabel: t('Cancel'),
          children: [
            const SizedBox(height: 8),
            Icon(Icons.desktop_windows_outlined, size: 52, color: Canopy.accent),
            Text(
              t('Press Send On Your PC'),
              textAlign: TextAlign.center,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
            ),
            _note(t('SprigCast is asking there now.')),
            const SizedBox(height: 8),
          ],
        );
      }
      if (came case final list?) {
        return KitSheet(
          title: t('From My PC'),
          closeLabel: t('Done'),
          children: [
            ListCard(
              children: [
                for (final (id, ready) in list)
                  KitRow(
                    key: Key('came-$id'),
                    leading: PlaceLogo(id, size: 26),
                    title: goPlace(id).name,
                    sub: ready ? null : t('No key in SprigCast'),
                    value: ready ? t('Ready') : null,
                    trailing: ready || id == tiktokPlace.id
                        ? null
                        : SmallButton(label: t('Sign In'), onTap: () => showKeySheet(context, s, id)),
                  ),
              ],
            ),
          ],
        );
      }
      return KitSheet(
        leading: PlaceLogo(tiktokPlace.id, size: 30),
        title: 'TikTok',
        closeLabel: saved ? t('Done') : t('Cancel'),
        children: [
          if (saved) ...[
            ListCard(
              children: [
                SwitchRow(
                  key: const Key('tiktokOn'),
                  leading: Icon(Icons.sensors_rounded, color: Canopy.text),
                  title: t('Go Live Here'),
                  value: s.on.contains(tiktokPlace.id),
                  onChanged: (v) => s.setOn(tiktokPlace.id, v),
                ),
                KitRow(
                  key: const Key('tiktokSaved'),
                  leading: refused
                      ? Icon(Icons.key_rounded, color: Canopy.warn)
                      : Icon(Icons.check_circle_outline_rounded, color: Canopy.accent),
                  title: refused ? t('New Key Needed') : t('Link And Key Saved'),
                  titleColor: refused ? Canopy.warn : null,
                  sub: s.fromPc.contains(tiktokPlace.id) ? t('From My PC') : null,
                  trailing: fromPc
                      ? SmallButton(key: const Key('tiktokAgain'), label: t('Get Again'), onTap: _get)
                      : SmallButton(
                          key: const Key('tiktokPasteAgain'),
                          label: t('Paste It Instead'),
                          onTap: () => setState(() => pasting = true),
                        ),
                ),
              ],
            ),
            Text(
              t('New key from TikTok? Save it in SprigCast, then tap Get Again.'),
              style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
            ),
          ] else ...[
            if (fromPc) ...[
              BigButton(
                key: const Key('tiktokGet'),
                icon: Icons.desktop_windows_rounded,
                label: t('Get From My PC'),
                job: Canopy.save,
                onTap: _get,
              ),
              _note(t('Brings the link and key you saved in SprigCast.')),
            ] else if (widget.model != null && widget.model!.link != Link.connected)
              _note(t('Open SprigCast on your PC to bring the key over.')),
            ListCard(
              children: [
                KitRow(
                  key: const Key('tiktokPaste'),
                  leading: Icon(Icons.edit_rounded, color: Canopy.text),
                  title: t('Paste It Instead'),
                  onTap: () => setState(() => pasting = true),
                ),
              ],
            ),
          ],
          if (said != null)
            Text(
              said!,
              key: const Key('tiktokSaid'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w800),
            ),
        ],
      );
    },
  );
}

/// Paste It Instead: TikTok's server link and stream key, as TikTok LIVE Studio shows them.
class _Paste extends StatefulWidget {
  const _Paste({required this.setup, required this.onDone});
  final GoSetup setup;
  final VoidCallback onDone;

  @override
  State<_Paste> createState() => _PasteState();
}

class _PasteState extends State<_Paste> {
  late final server = TextEditingController(text: widget.setup.servers[tiktokPlace.id] ?? '');
  late final key = TextEditingController(text: widget.setup.keys[tiktokPlace.id] ?? '');

  @override
  void dispose() {
    server.dispose();
    key.dispose();
    super.dispose();
  }

  Future<void> _paste(TextEditingController into) async {
    final got = (await Clipboard.getData('text/plain'))?.text?.trim() ?? '';
    if (got.isNotEmpty) into.text = got;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([server, key]),
    builder: (context, _) {
      final link = server.text.trim();
      final bad = link.isNotEmpty && !goodServer(link);
      final style = TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700);
      Widget pasteButton(TextEditingController c) => IconButton(
        tooltip: t('Paste'),
        icon: Icon(Icons.content_paste_rounded, color: Canopy.text),
        onPressed: () => _paste(c),
      );
      return KitSheet(
        leading: PlaceLogo(tiktokPlace.id, size: 30),
        title: 'TikTok',
        bottom: BigButton(
          key: const Key('tiktokSave'),
          label: t('Save'),
          job: Canopy.save,
          onTap: !goodServer(link) || key.text.trim().isEmpty
              ? null
              : () {
                  widget.setup.saveKey(tiktokPlace.id, key.text, link);
                  widget.setup.setFromPc(tiktokPlace.id, false);
                  PhoneLog.add('tiktok: link and key pasted');
                  widget.onDone();
                },
        ),
        children: [
          Group(
            label: t('Server Link'),
            keep: true,
            child: TextField(
              key: const Key('tiktokServer'),
              controller: server,
              autocorrect: false,
              keyboardType: TextInputType.url,
              style: style,
              decoration: kitBox(hint: t('Paste it here'), bad: bad, suffix: pasteButton(server)),
            ),
          ),
          Group(
            label: t('Stream Key'),
            keep: true,
            child: TextField(
              key: const Key('tiktokKey'),
              controller: key,
              autocorrect: false,
              enableSuggestions: false,
              obscureText: true,
              style: style,
              decoration: kitBox(hint: t('Paste it here'), suffix: pasteButton(key)),
            ),
          ),
        ],
      );
    },
  );
}
