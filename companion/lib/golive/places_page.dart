// Places (Me > Places): where you go live, the title and category there, and whether your upload keeps up. With the
// PC running the stream these are SprigCast's own places; with This Phone Only they're the phone's, with My Own Place.
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../feel.dart';
import '../i18n.dart';
import '../ui/form.dart' show onDevice;
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'net_check.dart';
import 'phone_details.dart';
import 'phone_live.dart';
import 'picture.dart' show netWords;
import 'place_sheets.dart';
import 'setup.dart' show KeysFromPc, offerKeysFromPc, showKeySheet;
import 'titles.dart';

/// The PC runs the stream (the phone is its remote).
bool pcRuns(CompanionModel? m) => m != null && !(GoSetup.supported && goSetup.mode == 'phone');

/// "Twitch, YouTube, +1" for Me's Places row.
String? placesWords(CompanionModel? m) {
  final names = pcRuns(m)
      ? [
          for (final p in pcPlaces.list)
            if (p.on) p.name,
        ]
      : [for (final p in goSetup.picked) p.name];
  if (names.isEmpty) return pcRuns(m) ? null : t('None yet');
  return names.length <= 2 ? names.join(', ') : '${names.take(2).join(', ')}, +${names.length - 2}';
}

/// A place in SprigCast on the PC (places.list).
class PcPlace {
  PcPlace(Map m)
    : id = '${m['id']}',
      service = '${m['service'] ?? ''}'.toLowerCase(),
      name = '${m['name'] ?? m['service'] ?? ''}',
      vertical = m['shape'] == 'vertical',
      on = m['on'] == true,
      ready = m['ready'] != false,
      problem = '${m['problem'] ?? ''}';
  final String id, service, name, problem;
  final bool vertical, on, ready;
}

/// The PC's places, asked for when a page needs them (they change rarely, so nothing polls).
class PcPlaces extends ChangeNotifier {
  List<PcPlace> list = [];

  bool loaded = false;

  /// The PC these came from: another PC's places are never shown as this one's.
  WeakReference<CompanionModel>? _from;
  bool _others(CompanionModel m) => _from != null && !identical(_from!.target, m);

  /// Not read from this PC yet.
  bool missing(CompanionModel m) => !loaded || _others(m);

  Future<void> load(CompanionModel m) async {
    if (m.link != Link.connected) return;
    if (_others(m)) {
      list = [];
      loaded = false;
    }
    _from = WeakReference(m);
    try {
      final r = await m.client.ask('places.list');
      if (_others(m)) return;
      list = [
        for (final p in (r['places'] as List?) ?? const [])
          if (p is Map) PcPlace(p),
      ];
      loaded = true;
      notifyListeners();
    } catch (_) {}
  }

  Future<void> set(CompanionModel m, String id, bool on) async {
    await m.client.ask('place.set', {'place': id, 'on': on});
    await load(m);
  }

  @visibleForTesting
  void clear() {
    list = [];
    loaded = false;
    _from = null;
  }
}

final pcPlaces = PcPlaces();

/// Reads titles the way this phone goes live now: through the PC's sign-ins, or its own.
Titles titlesFor(CompanionModel? m) => Titles(
  pcRuns(m) && m!.link == Link.connected && m.features.contains('details.edit')
      ? m.client.ask
      : PhoneDetails(goSetup).ask,
);

/// The places whose title can be changed: signed in, on the PC or here.
List<String> titlePlaces(CompanionModel? m) => pcRuns(m)
    ? {
        for (final p in pcPlaces.list)
          if (p.on && const {'twitch', 'youtube', 'kick'}.contains(p.service)) p.service,
      }.toList()
    : goSetup.detailsPlaces;

class PlacesPage extends StatefulWidget {
  const PlacesPage({super.key, this.model});
  final CompanionModel? model;

  @override
  State<PlacesPage> createState() => _PlacesPageState();
}

class _PlacesPageState extends State<PlacesPage> {
  CompanionModel? get m => widget.model;
  bool get pc => pcRuns(m);
  late Titles titles = titlesFor(m);

  @override
  void initState() {
    super.initState();
    goSetup.addListener(_read);
    if (pc && m!.link != Link.connected) m!.addListener(_connected);
    if (pc) {
      pcPlaces.load(m!).then((_) => _read());
    } else {
      netCheck.run();
      _read();
    }
  }

  /// Opened before the PC answered: its places and titles come in once it does.
  void _connected() {
    if (m!.link != Link.connected) return;
    m!.removeListener(_connected);
    setState(() {
      titles.dispose();
      titles = titlesFor(m);
    });
    pcPlaces.load(m!).then((_) => _read());
  }

  void _read() {
    if (mounted) titles.load(titlePlaces(m));
  }

  @override
  void dispose() {
    goSetup.removeListener(_read);
    m?.removeListener(_connected);
    titles.dispose();
    super.dispose();
  }

  Future<void> _flip(PcPlace p, bool on) async {
    // turning a place on goes live there next time: one tap by mistake shouldn't do that (user's test 2027-01-01)
    if (on) {
      final yes = await showKitSheet<bool>(
        context,
        (context) => KitSheet(
          title: t('Go Live On {0}?', [p.name]),
          bottom: BigButton(
            key: const Key('placeOnYes'),
            label: t('Turn On {0}', [p.name]),
            job: Canopy.save,
            onTap: () => Navigator.pop(context, true),
          ),
          children: [
            Text(
              t('SprigCast on your PC goes live there too, next time you go live.'),
              style: TextStyle(color: Canopy.text, fontSize: 15.5, fontWeight: FontWeight.w600, height: 1.35),
            ),
          ],
        ),
      );
      if (yes != true || !mounted) return;
    }
    try {
      await pcPlaces.set(m!, p.id, on);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e')));
      }
    }
  }

  Widget _signIn(String place) => SmallButton(
    key: Key('signIn-$place'),
    label: t('Sign In'),
    job: Canopy.save,
    onTap: () => showKeySheet(context, goSetup, place),
  );

  Widget _switch(String place, bool on) => Semantics(
    toggled: on,
    child: GestureDetector(
      key: Key('on-$place'),
      behavior: HitTestBehavior.opaque,
      onTap: () {
        Buzz.selectionClick();
        goSetup.setOn(place, !on);
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: CanopyToggle(value: on),
      ),
    ),
  );

  List<Widget> _phonePlaces(double logo) => [
    for (final p in goPlaces)
      if (goSetup.keys.containsKey(p.id))
        KitRow(
          key: Key('place-${p.id}'),
          leading: PlaceLogo(p.id, size: logo),
          title: p.name,
          sub: goSetup.on.contains(p.id) || goSetup.ranOut.contains(p.id) ? _who(p.id) : t('Off'),
          subColor: goSetup.ranOut.contains(p.id)
              ? Canopy.warn
              : goSetup.signInFor(p.id) != null && goSetup.on.contains(p.id)
              ? Canopy.accent
              : null,
          keepSub: true,
          trailing: _switch(p.id, goSetup.on.contains(p.id)),
          onTap: () => showPlaceSheet(context, goSetup, p.id, titles),
        )
      else
        KitRow(
          key: Key('place-${p.id}'),
          leading: PlaceLogo(p.id, size: logo),
          title: p.name,
          sub: t('Not signed in'),
          keepSub: true,
          trailing: _signIn(p.id),
          onTap: () => showKeySheet(context, goSetup, p.id),
        ),
    KitRow(
      key: const Key('place-own'),
      leading: PlaceLogo(ownPlace.id, size: logo),
      title: ownPlace.name,
      sub: goSetup.keys.containsKey(ownPlace.id)
          ? Uri.tryParse(goSetup.servers[ownPlace.id] ?? '')?.host
          : t('Server link and stream key'),
      keepSub: true,
      trailing: goSetup.keys.containsKey(ownPlace.id)
          ? _switch(ownPlace.id, goSetup.on.contains(ownPlace.id))
          : Icon(Icons.add_circle_rounded, color: Canopy.add, size: 28),
      onTap: () => showOwnSheet(context, goSetup),
    ),
  ];

  static String _who(String place) {
    final who = goSetup.chatNames[place] ?? '';
    if (goSetup.signInFor(place) == null) return t('Stream key only');
    if (goSetup.ranOut.contains(place)) return t('Sign-In Ran Out');
    return who.isEmpty || who.startsWith('channel/') ? t('Signed in') : who;
  }

  List<Widget> _pcRows(double logo) => [
    for (final p in pcPlaces.list)
      SwitchRow(
        key: Key('place-${p.id}'),
        leading: PlaceLogo(p.service, size: logo),
        title: p.name,
        sub: !p.ready
            ? (p.service == 'tiktok'
                  ? t('Set it up on your PC') // (the phone has no TikTok sign-in or key)
                  : p.problem.isEmpty
                  ? t('Finish setting it up on your PC')
                  : p.problem)
            : !p.on
            ? t('Off')
            : p.vertical
            ? t('Vertical')
            : t('Ready'),
        keepSub: !p.ready,
        value: p.on,
        onChanged: m!.link == Link.connected && !m!.live && (p.ready || p.on) ? (v) => _flip(p, v) : null,
      ),
  ];

  @override
  Widget build(BuildContext context) => KitPage(
    title: t('Places'),
    child: ListenableBuilder(
      listenable: Listenable.merge([goSetup, titles, netCheck, pcPlaces, ?m]),
      builder: (context, _) {
        final tight = small(context);
        final logo = tight ? 30.0 : 38.0;
        final where = titlePlaces(m);
        final games = [
          for (final p in where)
            if (p != 'youtube') p,
        ];
        final need = needsMbps(goQuality(goSetup.quality).kbps, goSetup.picked.length);
        final up = netCheck.mbps;
        final upWord = netCheck.running || up == null
            ? null
            : up >= need
            ? (t('Good|signal'), Canopy.accent)
            : (t('Slow|signal'), Canopy.warn);
        if (pc && !pcPlaces.loaded) {
          return m!.link == Link.connected
              ? Center(child: CircularProgressIndicator(color: Canopy.accent))
              : PipNote(
                  pip: 'garden-check',
                  title: t('Not Connected To Your PC'),
                  text: t('Your places show here when SprigCast is open.'),
                );
        }
        if (pc && pcPlaces.list.isEmpty) {
          return PipNote(
            pip: 'idle',
            title: t('No Places Yet'),
            text: t('Add Twitch, YouTube or Kick in SprigCast on your PC and they show here.'),
          );
        }
        return EvenPage(
          rows: roomyRows(context),
          children: [
            // whose places these are, with a picture (Petal's review 3)
            Group(
              key: const Key('placesWhose'),
              keep: true,
              icon: pc ? Icons.desktop_windows_outlined : Icons.smartphone_rounded,
              label: pc
                  ? t('On My PC')
                  : onDevice(t('On This Phone'), ipad: t('On This iPad'), tablet: t('On This Tablet')),
              child: ListCard(children: pc ? _pcRows(logo) : _phonePlaces(logo)),
            ),
            if (where.isNotEmpty)
              Group(
                label: t('Title And Category'),
                child: ListCard(
                  children: [
                    if (goSetup.sameTitle) ...[
                      KitRow(
                        key: const Key('titleRow'),
                        title: t('Stream Title'),
                        sub: _title(titles.anyTitle(where)),
                        keepSub: true,
                        onTap: titles.loading ? null : () => showTitleSheet(context, titles, where),
                      ),
                      if (games.isNotEmpty)
                        KitRow(
                          key: const Key('categoryRow'),
                          title: t('Category'),
                          sub: titles.anyCategory(games).isEmpty
                              ? t('{0} only', [games.map(platformTitle).join(t(' and '))])
                              : t('{0} · {1} only', [
                                  titles.anyCategory(games),
                                  games.map(platformTitle).join(t(' and ')),
                                ]),
                          keepSub: true,
                          onTap: titles.loading ? null : () => showTitleSheet(context, titles, where),
                        ),
                      if (where.contains('youtube'))
                        KitRow(
                          key: const Key('youtubeRow'),
                          title: t('YouTube Settings'),
                          sub: t('Description, who can watch and more'),
                          onTap: () => openPage(context, YouTubePage(titles: titles)),
                        ),
                    ],
                    if (where.length > 1)
                      SwitchRow(
                        key: const Key('sameTitle'),
                        title: t('Same On Every Place'),
                        sub: goSetup.sameTitle
                            ? t('Off lets each place have its own')
                            : t('Off: each place has its own'),
                        value: goSetup.sameTitle,
                        onChanged: goSetup.setSameTitle,
                      ),
                    if (!goSetup.sameTitle)
                      for (final p in where)
                        KitRow(
                          key: Key('title-$p'),
                          leading: PlaceLogo(p, size: logo * 0.85),
                          title: _title(titles.titleOf(p)),
                          sub:
                              titles.problems[p] ??
                              (p == 'youtube'
                                  ? t('Title and description')
                                  : titles.categoryOf(p).isEmpty
                                  ? t('No category')
                                  : titles.categoryOf(p)),
                          keepSub: true,
                          onTap: () => p == 'youtube'
                              ? openPage(context, YouTubePage(titles: titles))
                              : showTitleSheet(context, titles, [p]),
                        ),
                  ],
                ),
              ),
            if (!pc && where.isEmpty)
              Group(
                label: t('Title And Category'),
                child: ListCard(
                  children: [
                    KitRow(
                      key: const Key('titleSignIn'),
                      title: t('Stream Title'),
                      sub: t('Sign in to a place to change it from here'),
                      keepSub: true,
                      onTap: () => showKeySheet(
                        context,
                        goSetup,
                        goSetup.picked.where((p) => p.id != ownPlace.id).firstOrNull?.id ?? 'twitch',
                      ),
                    ),
                  ],
                ),
              ),
            if (!pc)
              Group(
                label: t('Upload'),
                child: ListCard(
                  children: [
                    KitRow(
                      key: const Key('uploadRow'),
                      title: t('Upload Speed'),
                      sub: netWords(netCheck),
                      keepSub: true,
                      trailing: upWord == null
                          ? const SizedBox.shrink()
                          : Text(
                              upWord.$1,
                              style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14.5, color: upWord.$2),
                            ),
                    ),
                    KitRow(
                      key: const Key('netAgain'),
                      title: netCheck.running ? t('Testing…') : t('Test Again'),
                      sub: t('Takes a few seconds and sends 3 MB'),
                      onTap: netCheck.running ? null : () => netCheck.run(force: true),
                    ),
                  ],
                ),
              ),
            // a linked PC can send the keys it has (it asks there first), in either mode: they're for going live from
            // this phone, and for moving a stream here (user 2027-01-01: "make it easier")
            if (offerKeysFromPc(m))
              KeysFromPc(key: const Key('keysFromPc'), setup: goSetup, ask: () => m!.client.ask('phone.streamKeys')),
            Text(
              pc
                  ? (m!.live
                        ? t('You can switch places when the stream ends.')
                        : t('Keys and sign-ins stay on your PC.'))
                  : t('Tap a place for its own key or to sign out.'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
            ),
          ],
        );
      },
    ),
  );

  String _title(String s) => s.isNotEmpty
      ? s
      : titles.loading
      ? t('Reading…')
      : t('No title yet');
}
