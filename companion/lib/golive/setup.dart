// Pieces of Go Live On Phone: the key and sign-in sheet of each place, keys from the PC, Read Chat Aloud, and the
// cards' pictures and names.
import 'dart:ui' as ui;
import 'dart:io' show File;

import 'package:flutter/services.dart' show Clipboard;
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:url_launcher/url_launcher.dart';

import '../feel.dart';
import '../api/client.dart' show ApiError, Link;
import '../api/model.dart' show CompanionModel;
import '../log.dart';
import '../ui/kit.dart';
import '../ui/scanner_error.dart';
import '../ui/raised.dart' show sheetShape;
import '../ui/theme.dart';
import 'phone_live.dart';
import 'read_aloud.dart';
import 'sign_in.dart';
import 'privacy_card.dart';
import 'stand_by.dart';
import '../i18n.dart';

export '../ui/kit.dart' show PlaceLogo;

/// A row of silver picks in a dark well (the Live tab's With My PC / Phone Only).
class GoPick extends StatelessWidget {
  const GoPick({super.key, required this.options, required this.value, required this.onChanged});
  final List<(String, String)> options;
  final String value;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Canopy.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.sectionEdge),
      ),
      child: Row(
        children: [
          for (final (id, label) in options)
            Expanded(
              child: Semantics(
                button: true,
                selected: value == id,
                child: GestureDetector(
                  key: Key('pick-$id'),
                  onTap: () => onChanged(id),
                  child: Container(
                    padding: EdgeInsets.symmetric(vertical: 8),
                    decoration: BoxDecoration(
                      color: value == id ? Canopy.pick : Colors.transparent,
                      borderRadius: BorderRadius.circular(9),
                      border: value == id ? Border.all(color: Canopy.pickEdge) : null,
                    ),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        label,
                        maxLines: 1,
                        style: TextStyle(
                          fontWeight: FontWeight.w800,
                          fontSize: 14.5,
                          color: value == id ? Canopy.pickText : Canopy.bright,
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Whether to offer Get Keys From My PC: on the home link (the PC never sends keys through the room), the PC can send
/// them, this phone can go live by itself, and it lacks a Twitch, YouTube or Kick key.
bool offerKeysFromPc(CompanionModel? m, [GoSetup? setup]) =>
    m != null &&
    GoSetup.supported &&
    m.link == Link.connected &&
    !m.viaAnywhere &&
    m.features.contains('phone.streamKeys') &&
    goPlaces.any((p) => !(setup ?? goSetup).keys.containsKey(p.id));

/// Get Keys From My PC: the PC shows "Send your stream keys?" and answers with the keys of its places.
class KeysFromPc extends StatefulWidget {
  const KeysFromPc({super.key, required this.setup, required this.ask, this.again = false, this.quiet = false});
  final GoSetup setup;
  final Future<Map<String, dynamic>> Function() ask;

  /// A small Get Again for a row, once keys are in (Get Ready, Petal).
  final bool again;

  /// No note once saved: the page shows the keys itself (Get Ready, Petal). Problems still say so.
  final bool quiet;

  @override
  State<KeysFromPc> createState() => KeysFromPcState();
}

class KeysFromPcState extends State<KeysFromPc> {
  bool waiting = false;

  Future<void> _get() async {
    setState(() {
      waiting = true;
      saved = false;
    });
    String said;
    try {
      // the PC asks "Send Your Stream Keys?" and answers {waiting: true} until the streamer picks (Linden: poll every
      // 2 s; Don't Send or 60 s without an answer = "declined"). Keys are never logged.
      var answer = await widget.ask();
      final until = DateTime.now().add(const Duration(seconds: 75));
      while (answer['waiting'] == true && mounted) {
        if (DateTime.now().isAfter(until)) throw ApiError('declined', t('Not Sent'));
        await Future<void>.delayed(const Duration(seconds: 2));
        answer = await widget.ask();
      }
      final got = widget.setup.takeFromPc(answer['places'] as List? ?? const []);
      said = got == 0
          ? t('No Twitch, YouTube or Kick Keys on Your PC')
          : got == 1
          ? t('1 Key Saved')
          : t('{0} Keys Saved', [got]);
      if (got > 0) Buzz.mediumImpact();
      saved = got > 0;
    } on ApiError catch (e) {
      said = e.code == 'declined' ? t('Not Sent') : e.message;
    } catch (e) {
      said = '$e';
    }
    if (!mounted) return;
    setState(() => waiting = false);
    if (widget.quiet && saved) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(said)));
  }

  bool saved = false;

  @override
  Widget build(BuildContext context) {
    if (widget.again) {
      return SmallButton(label: waiting ? t('Answer on Your PC') : t('Get Again'), onTap: waiting ? null : _get);
    }
    return CanopyButton.job(
      Canopy.apply,
      icon: Icons.computer_rounded,
      label: waiting ? t('Answer on Your PC') : t('Get Keys From My PC'),
      onTap: waiting ? null : _get,
    );
  }
}

/// The Add Key sheet: the stream key (hidden until the eye is tapped), Paste, Scan QR, and the server.
Future<void> showKeySheet(BuildContext context, GoSetup setup, String place) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Canopy.panel,
    shape: sheetShape,
    builder: (context) => KeySheet(setup: setup, place: place),
  );
}

/// Where each place shows its stream key, and what to tap there (Get My Key: no PC needed).
Map<String, (String, String)> get keyPages => {
  'twitch': ('https://dashboard.twitch.tv/settings/stream', t('Tap Copy beside Primary Stream Key, then come back.')),
  'youtube': ('https://studio.youtube.com/channel/UC/livestreaming', t('Tap Copy beside Stream Key, then come back.')),
  'kick': (
    'https://kick.com/dashboard/settings/stream',
    t('Open Stream URL & Key, tap Copy on the key, then come back.'),
  ),
};

/// Whether [text] looks like [place]'s stream key (so Get My Key only fills in a real key from the clipboard).
bool looksLikeKey(String place, String text) {
  final t = text.trim();
  if (t.isEmpty || t.contains(RegExp(r'\s')) || t.length < 10 || t.length > 200) return false;
  return switch (place) {
    'twitch' => RegExp(r'^live_[A-Za-z0-9_]+$').hasMatch(t),
    'youtube' => RegExp(r'^[A-Za-z0-9]{4}(-[A-Za-z0-9]{4}){3,4}$').hasMatch(t),
    'kick' => RegExp(r'^sk_[A-Za-z0-9_.-]+$').hasMatch(t),
    _ => !t.contains('://'),
  };
}

class KeySheet extends StatefulWidget {
  const KeySheet({super.key, required this.setup, required this.place, this.signIn});
  final GoSetup setup;
  final String place;

  /// Tests: makes the sign-in (default: the real one).
  final KeySignIn Function()? signIn;

  @override
  State<KeySheet> createState() => _KeySheetState();
}

class _KeySheetState extends State<KeySheet> with WidgetsBindingObserver {
  late final key = TextEditingController(text: widget.setup.keys[widget.place] ?? '');

  /// The last sign-in here: YouTube's is kept on Save when its key is the one saved.
  Fetched? signedIn;
  late final server = TextEditingController(text: widget.setup.servers[widget.place] ?? '');
  late final chatName = TextEditingController(text: widget.setup.chatNames[widget.place] ?? '');
  bool show = false, ownServer = false;

  /// Get My Key opened the place's key page: on coming back, take a copied key from the clipboard.
  bool fetching = false;
  ({bool ok, String words})? fetched;

  /// Sign In and Get My Key: the sign-in that's running (null when none).
  KeySignIn? signingIn;

  GoPlace get p => goPlace(widget.place);

  @override
  void initState() {
    super.initState();
    ownServer = widget.setup.servers.containsKey(widget.place);
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && fetching) takeCopiedKey();
  }

  Future<void> _getMyKey() async {
    final page = keyPages[widget.place];
    if (page == null) return;
    Buzz.selectionClick();
    setState(() {
      fetching = true;
      fetched = null;
    });
    await launchUrl(Uri.parse(page.$1), mode: LaunchMode.externalApplication).catchError((_) => false);
  }

  /// Back from the key page: fills in the copied key, or says what to do.
  Future<void> takeCopiedKey() async {
    fetching = false;
    String? copied;
    try {
      copied = (await Clipboard.getData('text/plain'))?.text?.trim();
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      if (copied != null && looksLikeKey(widget.place, copied)) {
        key.text = copied;
        fetched = (ok: true, words: t('Key Added From Your Copy. Tap Save.'));
        Buzz.mediumImpact();
      } else {
        fetched = (ok: false, words: t('No {0} key was copied. Tap Get My Key and copy the key there.', [p.name]));
      }
    });
  }

  /// Signs in to the place on this phone (the same sign-ins as SprigCast on the PC) and fills in its key.
  /// Tapped while one is waiting: that one stops and a new one starts (closing the sign-in page by its own X never
  /// tells the app, so the button must not stay grey until the 5 minutes run out; iPhone, user 2026-12-23).
  Future<void> _signIn() async {
    Buzz.selectionClick();
    signingIn?.cancel();
    final run = widget.signIn?.call() ?? KeySignIn();
    setState(() {
      signingIn = run;
      fetched = null;
      fetching = false;
    });
    try {
      final got = await run.fetch(widget.place, saved: widget.setup.keys[widget.place]);
      // Saved at once, even while the app is still behind the sign-in page or the sheet was closed (S26 2026-12-11:
      // Twitch finished in 5 s while the app was paused and looked like it failed)
      final s = widget.setup;
      s.saveKey(widget.place, got.key, got.server != null && got.server != p.server ? got.server : null);
      if (got.chat != null) s.setChatName(widget.place, got.chat!);
      s.keepSignIn(widget.place, got.refresh);
      PhoneLog.add('${widget.place} key: saved from sign-in');
      if (!mounted) return;
      Buzz.mediumImpact();
      setState(() {
        signedIn = got;
        key.text = got.key;
        if (got.chat != null) chatName.text = got.chat!;
        if (got.server != null && got.server != p.server) {
          ownServer = true;
          server.text = got.server!;
        }
        fetched = (ok: true, words: t('Signed In As {0}. Key Saved.', [got.account]));
      });
    } catch (e) {
      if (!mounted || signingIn != run) return; // a newer try took over
      setState(() => fetched = (ok: false, words: '$e'));
    } finally {
      if (mounted && signingIn == run) setState(() => signingIn = null);
    }
  }

  @override
  void dispose() {
    signingIn?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    key.dispose();
    server.dispose();
    chatName.dispose();
    super.dispose();
  }

  Future<void> _paste() async {
    final c = await Clipboard.getData('text/plain');
    final t = c?.text?.trim();
    if (t != null && t.isNotEmpty && mounted) setState(() => key.text = t);
  }

  Future<void> _scan() async {
    final got = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const _ScanKey()));
    if (got != null && got.trim().isNotEmpty && mounted) setState(() => key.text = got.trim());
  }

  InputDecoration _box({Widget? suffix, String? hint}) => goBox(suffix: suffix, hint: hint);

  Widget _label(String text) => Padding(
    padding: EdgeInsets.only(bottom: 6),
    child: Text(
      text,
      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.bright),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final saved = widget.setup.keys.containsKey(widget.place);
    return Padding(
      padding: EdgeInsets.fromLTRB(16, 10, 16, 16 + MediaQuery.viewInsetsOf(context).bottom),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                decoration: BoxDecoration(color: Canopy.sectionEdge, borderRadius: BorderRadius.circular(9)),
              ),
            ),
            SizedBox(height: 14),
            Row(
              children: [
                PlaceLogo(p.id, size: 28),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    t('{0} Key', [p.name]),
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
                  ),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label(t('Stream Key')),
            TextField(
              key: const Key('keyField'),
              controller: key,
              obscureText: !show,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, letterSpacing: show ? 0 : 2),
              decoration: _box(
                hint: t('Paste your key'),
                suffix: IconButton(
                  tooltip: show ? t('Hide The Key') : t('Show The Key'),
                  icon: Icon(show ? Icons.visibility_off_outlined : Icons.visibility_outlined, color: Canopy.text),
                  onPressed: () => setState(() => show = !show),
                ),
              ),
            ),
            if (keyPages[widget.place] case final page?) ...[
              SizedBox(height: 10),
              // No PC needed: sign in here and the key fills in (the sign-in is kept for Stream Details)
              CanopyButton.job(
                Canopy.apply,
                key: const Key('signInKey'),
                icon: Icons.login_rounded,
                label: signingIn != null ? t('Try Again') : t('Sign In and Get My Key'),
                onTap: _signIn,
              ),
              if (signingIn != null)
                Row(
                  children: [
                    SizedBox(width: 2),
                    Expanded(
                      child: Text(
                        t('Waiting for {0}…', [p.name]),
                        style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700, fontSize: 14),
                      ),
                    ),
                    TextButton(
                      key: const Key('stopSignIn'),
                      onPressed: () => signingIn?.cancel(),
                      child: Text(
                        t('Stop Waiting'),
                        style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800),
                      ),
                    ),
                  ],
                )
              else
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    key: const Key('getMyKey'),
                    onPressed: _getMyKey,
                    style: TextButton.styleFrom(padding: EdgeInsets.symmetric(horizontal: 2)),
                    child: Text(
                      t('Or open the {0} key page and copy it', [p.name]),
                      style: TextStyle(color: Canopy.accent, fontWeight: FontWeight.w800, fontSize: 14),
                    ),
                  ),
                ),
              if (fetching)
                Text(
                  page.$2,
                  style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13.5),
                ),
            ],
            if (fetched case final f?) ...[
              SizedBox(height: 8),
              Row(
                key: const Key('getMyKeyResult'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    f.ok ? Icons.check_circle_rounded : Icons.error_outline_rounded,
                    size: 18,
                    color: f.ok ? Canopy.add : Canopy.warn,
                  ),
                  SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      f.words,
                      style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 14),
                    ),
                  ),
                ],
              ),
            ],
            SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: CanopyButton(label: t('Paste'), onTap: _paste),
                ),
                SizedBox(width: 9),
                Expanded(
                  child: CanopyButton(label: t('Scan QR'), onTap: _scan),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label(t('Server')),
            GestureDetector(
              key: const Key('serverPick'),
              onTap: () => setState(() => ownServer = !ownServer),
              child: Container(
                padding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                decoration: BoxDecoration(
                  color: Canopy.card,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Canopy.sectionEdge),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        ownServer ? t('My Own Server') : t('Default'),
                        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                      ),
                    ),
                    Icon(Icons.expand_more_rounded, color: Canopy.text),
                  ],
                ),
              ),
            ),
            if (ownServer) ...[
              SizedBox(height: 8),
              TextField(
                controller: server,
                autocorrect: false,
                keyboardType: TextInputType.url,
                style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                decoration: _box(hint: p.server),
              ),
            ],
            SizedBox(height: 14),
            // a phone stream reads its own chat from this channel (Sign In fills it in)
            _label(t('Channel For Chat')),
            TextField(
              key: const Key('chatName'),
              controller: chatName,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
              decoration: _box(
                hint: switch (widget.place) {
                  'youtube' => t('@handle (Sign In fills it in)'),
                  _ => t('Your {0} name', [p.name]),
                },
              ),
            ),
            if (saved)
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton(
                  onPressed: () {
                    widget.setup.saveKey(widget.place, '', null);
                    Navigator.pop(context);
                  },
                  child: Text(
                    t('Remove This Key'),
                    style: TextStyle(color: Canopy.remove.fill, fontWeight: FontWeight.w800),
                  ),
                ),
              ),
            SizedBox(height: 10),
            Row(
              children: [
                Expanded(
                  child: TextButton(
                    onPressed: () => Navigator.pop(context),
                    child: Text(
                      t('Cancel'),
                      style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800, fontSize: 16),
                    ),
                  ),
                ),
                SizedBox(width: 9),
                Expanded(
                  child: ListenableBuilder(
                    listenable: key,
                    builder: (context, _) => CanopyButton.job(
                      Canopy.save,
                      key: const Key('saveKey'),
                      label: t('Save'),
                      onTap: key.text.trim().isEmpty
                          ? null
                          : () {
                              widget.setup.saveKey(widget.place, key.text, ownServer ? server.text : null);
                              widget.setup.setChatName(widget.place, chatName.text);
                              // the sign-in stays with its key: Stream Details (and YouTube's Go Live) use it
                              // (already kept when it finished; by now it may have been swapped for a newer one)
                              if (signedIn != null &&
                                  key.text.trim() == signedIn!.key &&
                                  widget.setup.signInFor(widget.place) == null) {
                                widget.setup.keepSignIn(widget.place, signedIn!.refresh);
                              }
                              Navigator.pop(context);
                            },
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Scan a stream key shown as a QR code (some places show one on their dashboard).
class _ScanKey extends StatefulWidget {
  const _ScanKey();

  @override
  State<_ScanKey> createState() => _ScanKeyState();
}

class _ScanKeyState extends State<_ScanKey> {
  bool done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t('Scan The Key'))),
      body: MobileScanner(
        errorBuilder: scannerErrorFor(
          blocked: t('SprigCast may not use the camera. Paste the key instead.'),
          none: t('No camera here. Paste the key instead.'),
        ),
        onDetect: (capture) {
          final v = capture.barcodes.firstOrNull?.rawValue;
          if (done || v == null || v.isEmpty) return;
          done = true;
          Navigator.pop(context, v);
        },
      ),
    );
  }
}

/// A Go Live text box (the key sheet's look).
InputDecoration goBox({Widget? suffix, String? hint}) => InputDecoration(
  filled: true,
  fillColor: Canopy.field,
  hintText: hint,
  hintStyle: TextStyle(color: Canopy.muted),
  suffixIcon: suffix,
  contentPadding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.fieldEdge),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.accent, width: 1.5),
  ),
);

/// How a kept picture is shown in the picker (tests read the bytes at once: a file read on the test clock never ends).
ImageProvider Function(File) myPictureImage = (f) => FileImage(f);

/// A drawn look's name, whichever card it's for.
String cardName(String style) => standByNames[style] ?? privacyNames[style] ?? deadZoneNames[style] ?? style;

/// A card as viewers get it: its look and its words.
class CardPainter extends CustomPainter {
  CardPainter(this.style, {this.words = '', this.art});
  final String style, words;

  /// A privacy look's picture ([privacyPicture]).
  final ui.Image? art;

  @override
  void paint(Canvas canvas, Size size) {
    if (standByStyles.contains(style)) return drawStandBy(canvas, style, words, size.width, size.height);
    final dead = deadZoneStyles.contains(style);
    drawPrivacy(canvas, style, words, size.width, size.height, locked: !dead, micOn: false, deadZone: dead, art: art);
  }

  @override
  bool shouldRepaint(CardPainter old) => old.style != style || old.words != words || old.art != art;
}

/// One of a card's jokes, for its picture in the app.
String cardJoke(String card) => switch (card) {
  'privacy' => privacyJokes[0],
  'deadzone' => deadZoneJokes[0],
  _ => standByJokes[1],
};

/// Read Chat Aloud before going live: rows for Me > Look > While Live (while live it's a chip on the live screen).
/// Test Voice (S26 2026-12-13: nothing was heard all stream): one line said now, before going live.
class ReadAloudSwitch extends StatefulWidget {
  const ReadAloudSwitch({super.key, this.leading});

  /// An icon before the switch, where the rows around it have one (Chat's gear).
  final Widget? leading;

  @override
  State<ReadAloudSwitch> createState() => _ReadAloudSwitchState();
}

class _ReadAloudSwitchState extends State<ReadAloudSwitch> {
  String? said;

  /// Asked after a test line plays: "Did You Hear It?" (user 2026-12-15).
  bool asking = false;

  Future<void> _test() async {
    Buzz.selectionClick();
    final words = await readAloud.test();
    if (!mounted) return;
    setState(() {
      said = words;
      asking = words == t('Playing A Test Line');
    });
  }

  Future<void> _heard(bool yes) async {
    Buzz.selectionClick();
    final words = await readAloud.heard(yes);
    if (!mounted) return;
    setState(() {
      said = words;
      asking = !yes && words == t('Trying Another Way. Listen Again');
    });
  }

  /// Between rows, as [ListCard] draws it.
  Widget get _line => Container(height: 1, margin: const EdgeInsets.symmetric(horizontal: 14), color: Canopy.edge);

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: readAloud,
    builder: (context, _) {
      final r = readAloud;
      final warn = r.on && (!r.headphones || r.silent);
      final note = !r.on
          ? t('Off · Reads chat into your headphones')
          : !r.headphones
          ? t('On · Connect headphones')
          : r.silent
          ? t('On · Phone volume is at 0')
          : t('On · Headphones in');
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SwitchRow(
            leading: widget.leading,
            title: t('Read Chat Aloud'),
            sub: note,
            subColor: warn ? Canopy.warn : null,
            keepSub: r.on, // while on, a small phone also says whether it can be heard
            value: r.on,
            onChanged: (_) => r.toggle(),
          ),
          if (r.on && r.headphones) ...[
            _line,
            KitRow(
              key: const Key('readAloudTest'),
              title: t('Test Voice'),
              sub: r.silent ? null : said,
              keepSub: true,
              onTap: _test,
            ),
            if (asking) ...[
              _line,
              KitRow(
                title: t('Did You Hear It?'),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    SmallButton(key: const Key('readAloudHeardYes'), label: t('Yes'), onTap: () => _heard(true)),
                    const SizedBox(width: 8),
                    SmallButton(key: const Key('readAloudHeardNo'), label: t('No'), onTap: () => _heard(false)),
                  ],
                ),
              ),
            ],
          ],
        ],
      );
    },
  );
}
