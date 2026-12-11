// Go Live On Phone setup (Petal companion-ui-4 golsetup/golkey/golboth): the With My PC / Phone Only pick, the places
// with their keys, and what the stream shows and how sharp it is.
import 'package:flutter/services.dart' show Clipboard, HapticFeedback;
import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/client.dart' show ApiError;
import '../log.dart';
import '../ui/theme.dart';
import 'net_check.dart';
import 'phone_live.dart';
import 'sign_in.dart';
import 'stand_by.dart';

/// The network test's result and the best settings for it, with Use Best Settings and Test Again.
class NetworkCard extends StatefulWidget {
  const NetworkCard({super.key, required this.setup, required this.net});
  final GoSetup setup;
  final NetCheck net;

  @override
  State<NetworkCard> createState() => _NetworkCardState();
}

class _NetworkCardState extends State<NetworkCard> {
  @override
  void initState() {
    super.initState();
    widget.net.run();
  }

  static (IconData, String) _kind(String network) => switch (network) {
    'wifi' => (Icons.wifi_rounded, 'Wi-Fi'),
    'mobile' => (Icons.signal_cellular_alt_rounded, 'Mobile Data'),
    'ethernet' => (Icons.settings_ethernet_rounded, 'Cable'),
    'none' => (Icons.wifi_off_rounded, 'No Connection'),
    _ => (Icons.public_rounded, 'Connection'),
  };

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([widget.net, widget.setup]),
    builder: (context, _) {
      final net = widget.net, setup = widget.setup;
      final places = setup.picked.isEmpty ? 1 : setup.picked.length;
      final (icon, name) = _kind(net.network);
      final up = net.mbps;
      final best = up == null ? null : bestFor(up, places, net.network);
      final current = goQuality(setup.quality);
      final words = TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 14.5);
      final quiet = TextStyle(color: Canopy.muted, fontWeight: FontWeight.w600, fontSize: 13.5);
      final placesWord = places == 1 ? '1 place' : '$places places';
      String label(GoQuality q) => '${q.label} ${q.fps} fps';
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(icon, size: 22, color: net.network == 'none' ? Canopy.bad : Canopy.bright),
              SizedBox(width: 10),
              Expanded(
                child: Text(name, style: words.copyWith(fontSize: 16, fontWeight: FontWeight.w800)),
              ),
              Text(
                key: const Key('netSpeed'),
                net.running
                    ? 'Testing…'
                    : up != null
                    ? '${up.toStringAsFixed(1)} Mbps up'
                    : net.done
                    ? "Couldn't Test"
                    : '',
                style: words,
              ),
            ],
          ),
          if (best != null && !net.running) ...[
            SizedBox(height: 8),
            Text(
              key: const Key('netBest'),
              best.fits
                  ? 'Best for $placesWord: ${label(best.quality)}'
                  : 'Too slow for $placesWord, even at ${label(best.quality)}. Try fewer places'
                        '${net.network == 'mobile' ? ' or Wi-Fi' : ' or move closer to the router'}.',
              style: words.copyWith(color: best.fits ? Canopy.bright : Canopy.warn),
            ),
            if (net.network == 'mobile')
              Padding(
                padding: EdgeInsets.only(top: 4),
                child: Text(
                  'Mobile data: about ${gbPerHour(best.quality.kbps, places).toStringAsFixed(1)} GB an hour.',
                  style: quiet,
                ),
              ),
          ] else if (net.done && !net.running && net.network != 'none') ...[
            SizedBox(height: 8),
            Text("The upload test didn't finish. You can still go live; Ready Check tests again.", style: quiet),
          ],
          SizedBox(height: 10),
          Row(
            children: [
              if (best != null && best.quality.id != current.id && !net.running) ...[
                Expanded(
                  child: CanopyButton.job(
                    Canopy.apply,
                    key: const Key('netUseBest'),
                    label: 'Use Best Settings',
                    onTap: () {
                      HapticFeedback.selectionClick();
                      setup.setQuality(best.quality.id);
                    },
                  ),
                ),
                SizedBox(width: 9),
              ],
              Expanded(
                child: CanopyButton(
                  key: const Key('netAgain'),
                  label: net.running ? 'Testing…' : 'Test Again',
                  onTap: net.running ? null : () => net.run(force: true),
                ),
              ),
            ],
          ),
        ],
      );
    },
  );
}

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
        color: Canopy.chrome,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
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
                      border: value == id ? Border.all(color: Canopy.pickEdge, width: 1.5) : null,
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

/// A place's official logo in a rounded square.
class PlaceLogo extends StatelessWidget {
  const PlaceLogo(this.place, {super.key, this.size = 30});
  final String place;
  final double size;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(size * 0.24),
    child: Image.asset('assets/brand/$place.png', width: size, height: size),
  );
}

/// The setup: Places and Stream cards, then Next (to the Ready Check).
class GoLiveSetup extends StatelessWidget {
  const GoLiveSetup({super.key, required this.setup, required this.onNext, this.askPc, this.net});
  final GoSetup setup;
  final VoidCallback onNext;

  /// The network test shown first (default: the app's one [netCheck]).
  final NetCheck? net;

  /// Asks the linked PC for its saved stream keys (phone.streamKeys: {waiting: true} until the streamer answers the
  /// PC's pop-up, then {places}). Null hides
  /// Get Keys From My PC: no PC linked, or a PC that can't send them.
  final Future<Map<String, dynamic>> Function()? askPc;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: setup,
      builder: (context, _) {
        final tight = snug(context);
        final gap = tight ? 8.0 : 12.0;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            // before anything: Wi-Fi or mobile, the upload, and the best settings for it (user 2026-12-10)
            _card(context, tight, 'Network', NetworkCard(setup: setup, net: net ?? netCheck)),
            SizedBox(height: gap),
            _places(context, tight),
            SizedBox(height: gap),
            _stream(context, tight),
            if (setup.source == 'camera') ...[
              SizedBox(height: gap),
              _card(context, tight, 'Stand By Card', StandByPicker(setup: setup)),
            ],
            SizedBox(height: gap + 6),
            CanopyButton.job(
              Canopy.save,
              key: const Key('goNext'),
              label: 'Next',
              big: true,
              onTap: setup.picked.isEmpty ? null : onNext,
            ),
            if (setup.picked.isEmpty) ...[
              SizedBox(height: 8),
              Text(
                'Add a key for at least one place.',
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 14, fontWeight: FontWeight.w600),
              ),
            ],
          ],
        );
      },
    );
  }

  Widget _card(BuildContext context, bool tight, String title, Widget child) {
    // small phones (320): the card titles go (Petal), the cards still read on their own
    return Container(
      padding: tight ? EdgeInsets.fromLTRB(12, 10, 12, 12) : EdgeInsets.fromLTRB(16, 14, 16, 16),
      decoration: BoxDecoration(
        color: Canopy.section,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: Canopy.sectionEdge, width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (!tight) ...[
            Text(
              title,
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
            ),
            SizedBox(height: 10),
          ],
          child,
        ],
      ),
    );
  }

  Widget _places(BuildContext context, bool tight) {
    return _card(
      context,
      tight,
      'Places',
      Column(
        children: [
          for (final p in goPlaces)
            Padding(
              padding: EdgeInsets.symmetric(vertical: tight ? 4 : 6),
              child: Row(
                children: [
                  PlaceLogo(p.id, size: tight ? 28 : 32),
                  SizedBox(width: 12),
                  Expanded(
                    child: GestureDetector(
                      // tap the name to change or remove a saved key
                      onTap: setup.keys.containsKey(p.id) ? () => showKeySheet(context, setup, p.id) : null,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            p.name,
                            style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16.5, color: Canopy.bright),
                          ),
                          if (!tight)
                            Text(
                              setup.keys.containsKey(p.id) ? 'Key Saved' : 'No Key',
                              style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: Canopy.muted),
                            ),
                        ],
                      ),
                    ),
                  ),
                  if (setup.keys.containsKey(p.id))
                    Switch(
                      key: Key('on-${p.id}'),
                      value: setup.on.contains(p.id),
                      onChanged: (v) {
                        HapticFeedback.selectionClick();
                        setup.setOn(p.id, v);
                      },
                    )
                  else
                    _AddKey(key: Key('add-${p.id}'), onTap: () => showKeySheet(context, setup, p.id)),
                ],
              ),
            ),
          if (askPc != null) ...[
            SizedBox(height: tight ? 6 : 10),
            _FromPc(key: const Key('keysFromPc'), setup: setup, ask: askPc!),
          ],
        ],
      ),
    );
  }

  Widget _stream(BuildContext context, bool tight) {
    final q = goQuality(setup.quality);
    final count = setup.picked.length;
    final need = needsMbps(q.kbps, count);
    final up = lastUploadMbps;
    final dot = up == null
        ? Canopy.muted
        : up >= need
        ? Canopy.save.edge
        : up >= need * 0.75
        ? Canopy.warn
        : Canopy.bad;
    final kbpsText = '${(q.kbps ~/ 1000)},${(q.kbps % 1000).toString().padLeft(3, '0')} kbps';
    final sources = [
      ('camera', 'Camera', Icons.videocam_outlined),
      ('screen', 'Screen', Icons.smartphone_rounded),
      if (GoSetup.bothAllowed) ('both', 'Both', Icons.picture_in_picture_alt_rounded),
    ];
    return _card(
      context,
      tight,
      'Stream',
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              for (final (i, (id, label, icon)) in sources.indexed) ...[
                if (i > 0) SizedBox(width: 8),
                Expanded(
                  child: _Tile(
                    key: Key('source-$id'),
                    on: setup.source == id,
                    onTap: () => setup.setSource(id),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(icon, size: 18, color: setup.source == id ? Canopy.pickText : Canopy.bright),
                        SizedBox(width: 6),
                        Flexible(
                          child: FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Text(label, maxLines: 1, style: _tileWords(setup.source == id)),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
          SizedBox(height: 8),
          Row(
            children: [
              for (final (i, g) in goQualities.indexed) ...[
                if (i > 0) SizedBox(width: 8),
                Expanded(
                  child: _Tile(
                    key: Key('quality-${g.id}'),
                    on: setup.quality == g.id,
                    onTap: () => setup.setQuality(g.id),
                    child: Column(
                      children: [
                        Text(g.label, maxLines: 1, style: _tileWords(setup.quality == g.id)),
                        Text(
                          '${g.fps} fps',
                          maxLines: 1,
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: (setup.quality == g.id ? Canopy.pickText : Canopy.muted),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
          if (setup.on.contains('youtube') && setup.youtubeSignIn != null) ...[
            SizedBox(height: 10),
            _YoutubeTitle(setup: setup),
          ],
          SizedBox(height: 10),
          Row(
            children: [
              Container(
                width: 9,
                height: 9,
                decoration: BoxDecoration(color: dot, shape: BoxShape.circle),
              ),
              SizedBox(width: 7),
              Expanded(
                child: Text(
                  '$kbpsText · Needs $need Mbps Upload',
                  style: TextStyle(color: Canopy.text, fontSize: 13.5, fontWeight: FontWeight.w700),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  static TextStyle _tileWords(bool on) =>
      TextStyle(fontWeight: FontWeight.w800, fontSize: 15, color: on ? Canopy.pickText : Canopy.bright);
}

/// A pick tile: silver when picked, the plain button colour otherwise.
class _Tile extends StatelessWidget {
  const _Tile({super.key, required this.on, required this.onTap, required this.child});
  final bool on;
  final VoidCallback onTap;
  final Widget child;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Container(
        padding: EdgeInsets.symmetric(vertical: 9, horizontal: 6),
        decoration: BoxDecoration(
          color: on ? Canopy.pick : Canopy.button,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: 1.5),
        ),
        child: child,
      ),
    ),
  );
}

/// The small green Add Key button.
class _AddKey extends StatelessWidget {
  const _AddKey({super.key, required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: Canopy.save.fill,
    shape: RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(10),
      side: BorderSide(color: Canopy.save.edge, width: 1.5),
    ),
    child: InkWell(
      borderRadius: BorderRadius.circular(10),
      onTap: onTap,
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: 10, vertical: 7),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.add_rounded, size: 17, color: Canopy.save.ink),
            SizedBox(width: 4),
            Text(
              'Add Key',
              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.save.ink),
            ),
          ],
        ),
      ),
    ),
  );
}

/// Get Keys From My PC: the PC shows "Send your stream keys?" and answers with the keys of its places.
class _FromPc extends StatefulWidget {
  const _FromPc({super.key, required this.setup, required this.ask});
  final GoSetup setup;
  final Future<Map<String, dynamic>> Function() ask;

  @override
  State<_FromPc> createState() => _FromPcState();
}

class _FromPcState extends State<_FromPc> {
  bool waiting = false;

  Future<void> _get() async {
    setState(() => waiting = true);
    String said;
    try {
      // the PC asks "Send Your Stream Keys?" and answers {waiting: true} until the streamer picks (Linden: poll every
      // 2 s; Don't Send or 60 s without an answer = "declined"). Keys are never logged.
      var answer = await widget.ask();
      final until = DateTime.now().add(const Duration(seconds: 75));
      while (answer['waiting'] == true && mounted) {
        if (DateTime.now().isAfter(until)) throw ApiError('declined', 'Not Sent');
        await Future<void>.delayed(const Duration(seconds: 2));
        answer = await widget.ask();
      }
      final got = widget.setup.takeFromPc(answer['places'] as List? ?? const []);
      said = got == 0
          ? 'No Twitch, YouTube or Kick Keys on Your PC'
          : got == 1
          ? '1 Key Saved'
          : '$got Keys Saved';
      if (got > 0) HapticFeedback.mediumImpact();
    } on ApiError catch (e) {
      said = e.code == 'declined' ? 'Not Sent' : e.message;
    } catch (e) {
      said = '$e';
    }
    if (!mounted) return;
    setState(() => waiting = false);
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(said), backgroundColor: Canopy.panel));
  }

  @override
  Widget build(BuildContext context) {
    return CanopyButton.job(
      Canopy.apply,
      icon: Icons.computer_rounded,
      label: waiting ? 'Answer on Your PC' : 'Get Keys From My PC',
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
    shape: RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(22))),
    builder: (context) => KeySheet(setup: setup, place: place),
  );
}

/// Where each place shows its stream key, and what to tap there (Get My Key: no PC needed).
const keyPages = {
  'twitch': ('https://dashboard.twitch.tv/settings/stream', 'Tap Copy beside Primary Stream Key, then come back.'),
  'youtube': ('https://studio.youtube.com/channel/UC/livestreaming', 'Tap Copy beside Stream Key, then come back.'),
  'kick': ('https://kick.com/dashboard/settings/stream', 'Open Stream URL & Key, tap Copy on the key, then come back.'),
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
    HapticFeedback.selectionClick();
    setState(() {
      fetching = true;
      fetched = null;
    });
    await launchUrl(Uri.parse(page.$1), mode: LaunchMode.externalApplication).catchError((_) => false);
  }

  /// Back from the key page: fills in the copied key, or says what to do.
  Future<void> takeCopiedKey() async {
    fetching = false;
    String? t;
    try {
      t = (await Clipboard.getData('text/plain'))?.text?.trim();
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      if (t != null && looksLikeKey(widget.place, t)) {
        key.text = t;
        fetched = (ok: true, words: 'Key Added From Your Copy. Tap Save.');
        HapticFeedback.mediumImpact();
      } else {
        fetched = (ok: false, words: 'No ${p.name} key was copied. Tap Get My Key and copy the key there.');
      }
    });
  }

  /// Signs in to the place on this phone (the same sign-ins as SprigCast on the PC) and fills in its key.
  Future<void> _signIn() async {
    HapticFeedback.selectionClick();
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
      HapticFeedback.mediumImpact();
      setState(() {
        signedIn = got;
        key.text = got.key;
        if (got.chat != null) chatName.text = got.chat!;
        if (got.server != null && got.server != p.server) {
          ownServer = true;
          server.text = got.server!;
        }
        fetched = (ok: true, words: 'Signed In As ${got.account}. Key Saved.');
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => fetched = (ok: false, words: '$e'));
    } finally {
      if (mounted) setState(() => signingIn = null);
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
    if (t != null && t.isNotEmpty) setState(() => key.text = t);
  }

  Future<void> _scan() async {
    final got = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const _ScanKey()));
    if (got != null && got.trim().isNotEmpty) setState(() => key.text = got.trim());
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
                    '${p.name} Key',
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 19, color: Canopy.bright),
                  ),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label('Stream Key'),
            TextField(
              key: const Key('keyField'),
              controller: key,
              obscureText: !show,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, letterSpacing: show ? 0 : 2),
              decoration: _box(
                hint: 'Paste or type your key',
                suffix: IconButton(
                  tooltip: show ? 'Hide The Key' : 'Show The Key',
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
                label: signingIn != null ? 'Waiting for ${p.name}…' : 'Sign In and Get My Key',
                onTap: signingIn != null ? null : _signIn,
              ),
              if (signingIn != null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    onPressed: () => signingIn?.cancel(),
                    child: Text(
                      'Cancel',
                      style: TextStyle(color: Canopy.text, fontWeight: FontWeight.w800),
                    ),
                  ),
                )
              else
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton(
                    key: const Key('getMyKey'),
                    onPressed: _getMyKey,
                    style: TextButton.styleFrom(padding: EdgeInsets.symmetric(horizontal: 2)),
                    child: Text(
                      'Or open the ${p.name} key page and copy it',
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
                  child: CanopyButton(label: 'Paste', onTap: _paste),
                ),
                SizedBox(width: 9),
                Expanded(
                  child: CanopyButton(label: 'Scan QR', onTap: _scan),
                ),
              ],
            ),
            SizedBox(height: 14),
            _label('Server'),
            GestureDetector(
              key: const Key('serverPick'),
              onTap: () => setState(() => ownServer = !ownServer),
              child: Container(
                padding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                decoration: BoxDecoration(
                  color: Canopy.chrome,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Canopy.sectionEdge, width: 1.5),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        ownServer ? 'My Own Server' : 'Default',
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
            _label('Channel For Chat'),
            TextField(
              key: const Key('chatName'),
              controller: chatName,
              autocorrect: false,
              enableSuggestions: false,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
              decoration: _box(
                hint: switch (widget.place) {
                  'youtube' => '@handle (Sign In fills it in)',
                  _ => 'Your ${p.name} name',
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
                    'Remove This Key',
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
                      'Cancel',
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
                      label: 'Save',
                      onTap: key.text.trim().isEmpty
                          ? null
                          : () {
                              widget.setup.saveKey(widget.place, key.text, ownServer ? server.text : null);
                              widget.setup.setChatName(widget.place, chatName.text);
                              // the sign-in stays with its key: Stream Details (and YouTube's Go Live) use it
                              if (signedIn != null && key.text.trim() == signedIn!.key) {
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
      appBar: AppBar(title: Text('Scan The Key')),
      body: MobileScanner(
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
  fillColor: Canopy.chrome,
  hintText: hint,
  hintStyle: TextStyle(color: Canopy.muted),
  suffixIcon: suffix,
  contentPadding: EdgeInsets.symmetric(horizontal: 14, vertical: 12),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.sectionEdge, width: 1.5),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(12),
    borderSide: BorderSide(color: Canopy.accent, width: 1.5),
  ),
);

/// The title a YouTube stream made at Go Live gets. Shown only while YouTube is on with a phone sign-in.
class _YoutubeTitle extends StatefulWidget {
  const _YoutubeTitle({required this.setup});
  final GoSetup setup;
  @override
  State<_YoutubeTitle> createState() => _YoutubeTitleState();
}

class _YoutubeTitleState extends State<_YoutubeTitle> {
  late final text = TextEditingController(text: widget.setup.title);

  @override
  void dispose() {
    text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
    key: const Key('youtubeTitle'),
    controller: text,
    maxLength: 100,
    textCapitalization: TextCapitalization.sentences,
    style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
    decoration: goBox(hint: 'YouTube Title (Empty = Your Last One)').copyWith(counterText: ''),
    onChanged: widget.setup.setTitle,
  );
}

/// The Stand By card a camera pause shows on stream (stand_by.dart): the style (or Surprise Me) and the bottom
/// line (a new joke each time, the streamer's own, or none). User 2026-12-11: "these options should be available
/// in the mobile going live part".
class StandByPicker extends StatefulWidget {
  const StandByPicker({super.key, required this.setup});
  final GoSetup setup;

  @override
  State<StandByPicker> createState() => _StandByPickerState();
}

class _StandByPickerState extends State<StandByPicker> {
  late final _own = TextEditingController(text: widget.setup.standByOwn);

  @override
  void dispose() {
    _own.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final setup = widget.setup;
    final lines = [('joke', 'Joke'), ('own', 'My Own'), ('none', 'None')];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Pause the camera and viewers see this. Your mic stays on, so you can keep talking.',
          style: TextStyle(color: Canopy.text, fontSize: 13.5, fontWeight: FontWeight.w600),
        ),
        SizedBox(height: 10),
        SizedBox(
          height: 96,
          child: ListView(
            key: const Key('standByStyles'),
            scrollDirection: Axis.horizontal,
            children: [
              for (final (i, id) in [surprise, ...standByStyles].indexed) ...[
                if (i > 0) SizedBox(width: 8),
                _StandByThumb(
                  key: Key('standBy-$id'),
                  style: id,
                  on: setup.standByStyle == id,
                  onTap: () => setup.setStandBy(style: id),
                ),
              ],
            ],
          ),
        ),
        SizedBox(height: 10),
        Row(
          children: [
            for (final (i, (id, label)) in lines.indexed) ...[
              if (i > 0) SizedBox(width: 8),
              Expanded(
                child: _Tile(
                  key: Key('standByLine-$id'),
                  on: setup.standByLine == id,
                  onTap: () => setup.setStandBy(line: id),
                  child: Center(
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(label, maxLines: 1, style: GoLiveSetup._tileWords(setup.standByLine == id)),
                    ),
                  ),
                ),
              ),
            ],
          ],
        ),
        if (setup.standByLine == 'own') ...[
          SizedBox(height: 10),
          TextField(
            key: const Key('standByOwn'),
            controller: _own,
            maxLength: standByLineMost,
            textCapitalization: TextCapitalization.sentences,
            decoration: goBox(hint: 'Your line, like "Be right back, hiding the mess"'),
            onChanged: (t) => setup.setStandBy(own: t),
          ),
        ] else if (setup.standByLine == 'joke')
          Padding(
            padding: EdgeInsets.only(top: 6),
            child: Text(
              'A different joke each pause, like "${standByJokes[1]}".',
              style: TextStyle(color: Canopy.muted, fontSize: 13, fontWeight: FontWeight.w600),
            ),
          ),
      ],
    );
  }
}

/// One style: a small copy of the real card (drawn at 320 x 180 and scaled down), its name under it.
class _StandByThumb extends StatelessWidget {
  const _StandByThumb({super.key, required this.style, required this.on, required this.onTap});
  final String style;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    label: standByNames[style],
    child: GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: SizedBox(
        width: 112,
        child: Column(
          children: [
            Container(
              width: 112,
              height: 63,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(9),
                border: Border.all(color: on ? Canopy.pickEdge : Canopy.buttonEdge, width: on ? 3 : 1.5),
              ),
              clipBehavior: Clip.antiAlias,
              child: style == surprise
                  ? Container(
                      color: Canopy.button,
                      alignment: Alignment.center,
                      child: Icon(Icons.shuffle_rounded, size: 30, color: Canopy.bright),
                    )
                  : RepaintBoundary(
                      child: FittedBox(
                        fit: BoxFit.fill,
                        child: SizedBox(width: 320, height: 180, child: CustomPaint(painter: _StandByPainter(style))),
                      ),
                    ),
            ),
            SizedBox(height: 5),
            Text(
              standByNames[style] ?? style,
              maxLines: 1,
              overflow: TextOverflow.fade,
              softWrap: false,
              style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800, color: on ? Canopy.bright : Canopy.muted),
            ),
          ],
        ),
      ),
    ),
  );
}

class _StandByPainter extends CustomPainter {
  _StandByPainter(this.style);
  final String style;

  @override
  void paint(Canvas canvas, Size size) => drawStandBy(canvas, style, '', size.width, size.height);

  @override
  bool shouldRepaint(_StandByPainter old) => old.style != style;
}
