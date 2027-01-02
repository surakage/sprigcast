// The pop-ups over Places and Go Live: Title And Category, one place, My Own Place, and YouTube's own page.
import 'dart:async';
import 'dart:math' show min;

import 'package:flutter/services.dart' show Clipboard;
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../log.dart';
import '../ui/details_sheet.dart' show StreamDetails;
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'phone_live.dart';
import 'setup.dart' show showKeySheet;
import 'sign_in_again.dart';
import 'titles.dart';

/// Title And Category for [places]: one editor for Places, Go Live, On Air and a place's own sheet (Petal's
/// review 6). All Places first; a logo tab shows only that place. Saving under All Places puts the same title on every
/// place (it asks first if that replaces a place's own); saving on a logo tab gives that place its own.
Future<void> showTitleSheet(BuildContext context, Titles titles, List<String> places, {String? start}) =>
    showKitSheet<void>(context, (_) => TitleSheet(titles: titles, places: places, start: start));

class TitleSheet extends StatefulWidget {
  const TitleSheet({super.key, required this.titles, required this.places, this.start});
  final Titles titles;
  final List<String> places;

  /// The tab it opens on: null is All Places.
  final String? start;

  @override
  State<TitleSheet> createState() => _TitleSheetState();
}

class _TitleSheetState extends State<TitleSheet> {
  Titles get titles => widget.titles;
  late String? _tab = widget.places.length > 1 && !widget.places.contains(widget.start)
      ? null
      : widget.start ?? widget.places.first;
  late final _title = TextEditingController(text: _titleNow);
  late final _about = TextEditingController(text: _aboutNow);
  final _search = TextEditingController();
  Map<String, dynamic>? _picked;
  String? _privacy;
  List<Map<String, dynamic>> _found = [];
  Timer? _wait;
  bool _saving = false, _searching = false;
  List<String> _said = [];

  /// The places this tab saves to.
  List<String> get _places => _tab == null ? widget.places : [_tab!];

  /// The places with a category: the first one is searched.
  List<String> get _games => [
    for (final p in _places)
      if (p != 'youtube') p,
  ];

  static int _max(Titles titles, String p) => titles.read[p]?.titleMax ?? (p == 'twitch' ? 140 : 100);

  /// The letter limit: the lowest of the places in use, so every place takes the whole title.
  int get _most => _places.map((p) => _max(titles, p)).reduce(min);

  String get _titleNow => _tab == null ? titles.anyTitle(widget.places) : titles.titleOf(_tab!);
  String get _aboutNow => '${titles.read['youtube']?.raw['description'] ?? ''}';

  @override
  void dispose() {
    _wait?.cancel();
    _title.dispose();
    _about.dispose();
    _search.dispose();
    super.dispose();
  }

  void _show(String? tab) {
    if (tab == _tab) return;
    Buzz.selectionClick();
    setState(() {
      _tab = tab;
      _title.text = _titleNow;
      _about.text = _aboutNow;
      _picked = null;
      _privacy = null;
      _found = [];
      _said = [];
      _search.clear();
    });
  }

  void _look(String words) {
    _wait?.cancel();
    final q = words.trim();
    if (q.length < 2) {
      return setState(() {
        _found = [];
        _searching = false;
      });
    }
    _wait = Timer(const Duration(milliseconds: 350), () async {
      setState(() => _searching = true);
      var got = <Map<String, dynamic>>[];
      try {
        got = await titles.search(_games.first, q);
      } catch (_) {}
      if (!mounted || _search.text.trim() != q) return;
      setState(() {
        _found = got;
        _searching = false;
      });
    });
  }

  /// Places with a title of their own that an All Places save would replace.
  List<String> get _ownTitles {
    if (_tab != null || goSetup.sameTitle) return const [];
    // the shared title is the first place's; a place with another one has its own
    final shared = titles.anyTitle(widget.places), now = _title.text.trim();
    return [
      for (final p in widget.places)
        if (titles.titleOf(p).isNotEmpty && titles.titleOf(p) != shared && titles.titleOf(p) != now) p,
    ];
  }

  Future<void> _save() async {
    final own = _ownTitles;
    if (own.isNotEmpty) {
      final names = own.map(platformTitle).join(t(' and '));
      final yes = await showKitSheet<bool>(
        context,
        (context) => KitSheet(
          title: t("Replace {0}'s Own Title?", [names]),
          bottom: BigButton(
            key: const Key('titleReplace'),
            label: t('Save To All Places'),
            job: Canopy.save,
            onTap: () => Navigator.pop(context, true),
          ),
          children: [
            Text(
              t('Every place gets this title.'),
              style: TextStyle(color: Canopy.text, fontSize: 15.5, fontWeight: FontWeight.w600, height: 1.35),
            ),
          ],
        ),
      );
      if (yes != true || !mounted) return;
    }
    Buzz.lightImpact();
    setState(() {
      _saving = true;
      _said = [];
    });
    final now = _title.text.trim();
    final said = await titles.saveAll(
      _places,
      title: _places.any((p) => titles.titleOf(p) != now) ? now : null,
      category: _picked,
      from: _games.firstOrNull ?? '',
    );
    if (_tab == 'youtube') {
      final data = {
        if (_about.text.trim() != _aboutNow.trim()) 'description': _about.text.trim(),
        if (_privacy != null && _privacy != titles.read['youtube']?.privacy) 'privacy': _privacy,
      };
      if (data.isNotEmpty) {
        try {
          await titles.save('youtube', data);
        } catch (e) {
          said.add(t("Couldn't Save: {0}", [e]));
        }
      }
    }
    // All Places is the same title everywhere; a place's own tab gives it its own (Same On Every Place goes)
    if (widget.places.length > 1 || _tab != null) {
      if (_tab == null) {
        goSetup.setSameTitle(true);
      } else if (widget.places.length > 1 && widget.places.any((p) => p != _tab && titles.titleOf(p) != now)) {
        goSetup.setSameTitle(false);
      }
    }
    PhoneLog.add('titles: saved from the ${_tab ?? 'all places'} tab');
    if (!mounted) return;
    if (said.isEmpty) return Navigator.pop(context);
    Buzz.heavyImpact();
    setState(() {
      _saving = false;
      _said = said;
    });
  }

  Widget _tabs() {
    final tight = small(context);
    Widget one(String? tab, Widget child, {int flex = 1}) => Expanded(
      flex: flex,
      child: Semantics(
        button: true,
        selected: tab == _tab,
        label: tab == null ? null : platformTitle(tab),
        child: GestureDetector(
          key: Key('titleTab-${tab ?? 'all'}'),
          behavior: HitTestBehavior.opaque,
          onTap: () => _show(tab),
          child: Container(
            height: tight ? 38 : 44,
            alignment: Alignment.center,
            padding: const EdgeInsets.symmetric(horizontal: 6),
            decoration: BoxDecoration(
              color: tab == _tab ? Canopy.pick : Colors.transparent,
              borderRadius: BorderRadius.circular(9),
            ),
            child: child,
          ),
        ),
      ),
    );
    return Container(
      padding: const EdgeInsets.all(3),
      decoration: BoxDecoration(
        color: Canopy.button,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Canopy.buttonEdge),
      ),
      child: Row(
        children: [
          one(
            null,
            flex: 2,
            FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                t('All Places'),
                style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 15.5,
                  color: _tab == null ? Canopy.pickText : Canopy.text,
                ),
              ),
            ),
          ),
          for (final p in widget.places) one(p, ExcludeSemantics(child: PlaceLogo(p, size: tight ? 24 : 28))),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final games = _games;
    final has = titles.anyCategory(games);
    final rows = _found.isNotEmpty
        ? _found.take(small(context) ? 3 : 5).toList()
        : [
            if (_picked != null) _picked! else if (has.isNotEmpty) {'id': '', 'name': has},
          ];
    final most = _most;
    final yt = _tab == 'youtube' ? titles.read['youtube'] : null;
    return KitSheet(
      title: games.isEmpty && _tab != null && widget.places.length == 1 ? t('Title') : t('Title And Category'),
      bottom: BigButton(
        key: const Key('titleSave'),
        label: _saving
            ? t('Saving…')
            : _tab == null
            ? t('Save To All Places')
            : t('Save To {0}', [platformTitle(_tab!)]),
        job: Canopy.save,
        onTap: _saving ? null : _save,
      ),
      children: [
        if (widget.places.length > 1) _tabs(),
        Group(
          label: t('Title'),
          keep: true,
          child: TextField(
            key: const Key('titleField'),
            controller: _title,
            maxLength: most,
            minLines: 1,
            maxLines: 2,
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
            decoration: kitBox(hint: t('What are you streaming?'), counter: '${_title.text.length} / $most'),
            onChanged: (_) => setState(() {}),
          ),
        ),
        if (games.isNotEmpty)
          Group(
            label: games.length == _places.length && _tab != null
                ? t('Category')
                : t('Category · {0}', [games.map(platformTitle).join(t(' and '))]),
            keep: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  key: const Key('categoryField'),
                  controller: _search,
                  style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                  decoration: kitBox(
                    hint: t('Search games'),
                    prefix: _searching
                        ? const Padding(
                            padding: EdgeInsets.all(14),
                            child: SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
                          )
                        : Icon(Icons.search_rounded, color: Canopy.muted),
                  ),
                  onChanged: _look,
                ),
                if (rows.isNotEmpty) ...[
                  const SizedBox(height: 9),
                  ListCard(
                    children: [
                      for (final c in rows)
                        KitRow(
                          key: Key('category-${c['id']}'),
                          title: '${c['name']}',
                          trailing: (_picked == null ? _found.isEmpty : _picked!['name'] == c['name'])
                              ? Icon(Icons.check_rounded, color: Canopy.accent)
                              : const SizedBox.shrink(),
                          onTap: _found.isEmpty
                              ? null
                              : () {
                                  Buzz.selectionClick();
                                  FocusScope.of(context).unfocus();
                                  setState(() {
                                    _wait?.cancel();
                                    _picked = c;
                                    _found = [];
                                    _searching = false;
                                    _search.clear();
                                  });
                                },
                        ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        if (yt != null) ...[
          Group(
            label: t('Description'),
            keep: true,
            child: TextField(
              key: const Key('titleAbout'),
              controller: _about,
              maxLength: 5000,
              minLines: 1,
              maxLines: 4,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
              decoration: kitBox(counter: ''),
            ),
          ),
          Group(
            label: t('Who Can Watch'),
            keep: true,
            child: Picks<String>(
              items: [('public', t('Public')), ('unlisted', t('Unlisted')), ('private', t('Private'))],
              value: _privacy ?? yt.privacy,
              onPick: (v) => setState(() => _privacy = v),
            ),
          ),
          ListCard(
            children: [
              KitRow(
                key: const Key('youtubeRow'),
                title: t('YouTube Settings'),
                onTap: () => openPage(context, YouTubePage(titles: titles)),
              ),
            ],
          ),
        ],
        if (_tab == 'twitch')
          ListCard(
            children: [
              KitRow(
                key: const Key('titleTags'),
                title: t('Tags'),
                sub: (titles.read['twitch']?.tags ?? const <String>[]).isEmpty
                    ? t('None yet')
                    : titles.read['twitch']!.tags.join(', '),
                onTap: () => showTagsSheet(context, titles, 'twitch'),
              ),
            ],
          ),
        for (final s in _said)
          Text(
            s,
            style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w700),
          ),
      ],
    );
  }
}

/// One place of a phone stream: its account and key, whether to go live there, and what's only its own.
Future<void> showPlaceSheet(BuildContext context, GoSetup setup, String place, Titles titles) => showKitSheet<void>(
  context,
  (context) => ListenableBuilder(
    listenable: Listenable.merge([setup, titles]),
    builder: (context, _) {
      final name = goPlace(place).name;
      final signed = setup.signInFor(place) != null;
      final out = signed && setup.ranOut.contains(place);
      final who = setup.chatNames[place] ?? '';
      final tags = titles.read[place]?.tags ?? const <String>[];
      return KitSheet(
        leading: PlaceLogo(place, size: 36),
        title: name,
        closeLabel: t('Done'),
        bottom: BigButton(
          key: const Key('placeOut'),
          label: signed ? t('Sign Out Of {0}', [name]) : t('Remove This Key'),
          job: Canopy.remove,
          onTap: () {
            setup.saveKey(place, '', null);
            Navigator.pop(context);
          },
        ),
        children: [
          if (out)
            SignInAgain(
              key: const Key('again'),
              setup: setup,
              place: place,
              done: () => titles.load([place], again: true),
            ),
          ListCard(
            children: [
              KitRow(
                title: who.isEmpty || who.startsWith('channel/') ? name : who,
                sub: out
                    ? t('Sign-In Ran Out')
                    : signed
                    ? t('Signed in')
                    : t('Stream key only'),
                subColor: out
                    ? Canopy.warn
                    : signed
                    ? Canopy.accent
                    : null,
                keepSub: true,
              ),
              KitRow(
                key: const Key('placeKey'),
                title: t('Stream Key'),
                sub: signed ? t('Got from your account') : t('Pasted by you'),
                onTap: () => showKeySheet(context, setup, place),
              ),
              if (signed && !out)
                SignInAgain(
                  key: const Key('again'),
                  setup: setup,
                  place: place,
                  row: true,
                  done: () => titles.load([place], again: true),
                ),
              SwitchRow(
                key: const Key('placeHere'),
                title: t('Go Live Here'),
                value: setup.on.contains(place),
                onChanged: (v) => setup.setOn(place, v),
              ),
            ],
          ),
          if (signed)
            Group(
              label: t('Just For {0}', [name]),
              keep: true,
              child: ListCard(
                children: [
                  // the one editor, on this place's tab (Petal's review 6)
                  KitRow(
                    key: const Key('ownTitle'),
                    title: t('Title And Category'),
                    sub: titles.titleOf(place),
                    keepSub: true,
                    onTap: () => showTitleSheet(
                      context,
                      titles,
                      setup.detailsPlaces.contains(place) ? setup.detailsPlaces : [place],
                      start: place,
                    ),
                  ),
                  // Kick has no tags the phone can set for viewers to see
                  if (place == 'twitch')
                    KitRow(
                      key: const Key('placeTags'),
                      title: t('Tags'),
                      sub: tags.isEmpty ? t('None yet') : tags.join(', '),
                      onTap: () => showTagsSheet(context, titles, place),
                    ),
                ],
              ),
            ),
        ],
      );
    },
  ),
);

/// Tags for one place: tap one to take it away, type to add.
Future<void> showTagsSheet(BuildContext context, Titles titles, String place) =>
    showKitSheet<void>(context, (_) => _TagsSheet(titles: titles, place: place));

class _TagsSheet extends StatefulWidget {
  const _TagsSheet({required this.titles, required this.place});
  final Titles titles;
  final String place;

  @override
  State<_TagsSheet> createState() => _TagsSheetState();
}

class _TagsSheetState extends State<_TagsSheet> {
  late List<String> tags = [...?widget.titles.read[widget.place]?.tags];
  final _new = TextEditingController();
  bool _saving = false;
  String? _why;

  @override
  void dispose() {
    _new.dispose();
    super.dispose();
  }

  void _add() {
    final d = widget.titles.read[widget.place];
    final tag = _new.text.replaceAll('#', '').trim();
    if (tag.isEmpty) return;
    final why = d == null ? null : tagProblem(d, tags, tag);
    setState(() {
      _why = why;
      if (why == null) {
        tags.add(tag);
        _new.clear();
      }
    });
  }

  Future<void> _save() async {
    if (_new.text.trim().isNotEmpty) _add();
    if (_why != null) return;
    setState(() => _saving = true);
    final said = <String>[];
    try {
      await widget.titles.save(widget.place, {'tags': tags});
    } catch (e) {
      said.add('$e');
    }
    if (!mounted) return;
    if (said.isEmpty) return Navigator.pop(context);
    setState(() {
      _saving = false;
      _why = said.first;
    });
  }

  @override
  Widget build(BuildContext context) => KitSheet(
    title: t('Tags'),
    bottom: BigButton(
      key: const Key('tagsSave'),
      label: _saving ? t('Saving…') : t('Save To {0}', [platformTitle(widget.place)]),
      job: Canopy.save,
      onTap: _saving ? null : _save,
    ),
    children: [
      if (tags.isNotEmpty)
        Wrap(
          spacing: 7,
          runSpacing: 7,
          children: [
            for (final tag in tags)
              InputChip(
                label: Text(tag),
                labelStyle: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                backgroundColor: Canopy.button,
                side: BorderSide(color: Canopy.buttonEdge),
                deleteIconColor: Canopy.text,
                onDeleted: () => setState(() => tags.remove(tag)),
              ),
          ],
        ),
      TextField(
        key: const Key('tagField'),
        controller: _new,
        textInputAction: TextInputAction.done,
        onSubmitted: (_) => _add(),
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
        decoration: kitBox(
          hint: t('Add a tag'),
          suffix: IconButton(
            tooltip: t('Add Tag'),
            icon: Icon(Icons.add_circle_rounded, color: Canopy.add),
            onPressed: _add,
          ),
        ),
      ),
      if (_why != null)
        Text(
          _why!,
          style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w700),
        ),
    ],
  );
}

/// Why [tag] can't be added to [tags] on [d]'s place, or null.
String? tagProblem(StreamDetails d, List<String> tags, String tag) {
  if (d.tagsMax != null && tags.length >= d.tagsMax!) return t('Up to {0} Tags', [d.tagsMax]);
  if (d.tagLength != null && tag.length > d.tagLength!) return t('Tags Are Up to {0} Letters', [d.tagLength]);
  if (d.tagLetters != null && [...tags, tag].fold<int>(0, (n, x) => n + x.length) > d.tagLetters!) {
    return t('Tags Are Up to {0} Letters in All', [d.tagLetters]);
  }
  if (tags.any((x) => x.toLowerCase() == tag.toLowerCase())) return t('Already Added');
  return null;
}

/// My Own Place: a name, the server link (rtmp or rtmps) and its key.
Future<void> showOwnSheet(BuildContext context, GoSetup setup) =>
    showKitSheet<void>(context, (_) => OwnSheet(setup: setup));

class OwnSheet extends StatefulWidget {
  const OwnSheet({super.key, required this.setup});
  final GoSetup setup;

  @override
  State<OwnSheet> createState() => _OwnSheetState();
}

class _OwnSheetState extends State<OwnSheet> {
  GoSetup get s => widget.setup;
  bool get _kept => s.keys.containsKey(ownPlace.id);
  late final name = TextEditingController(text: _kept && ownPlace.name != ownPlaceName ? ownPlace.name : '');
  late final server = TextEditingController(text: s.servers[ownPlace.id] ?? '');
  late final key = TextEditingController(text: s.keys[ownPlace.id] ?? '');
  bool show = false;

  @override
  void dispose() {
    for (final c in [name, server, key]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _paste() async {
    final got = (await Clipboard.getData('text/plain'))?.text?.trim() ?? '';
    if (got.isNotEmpty) key.text = got;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: Listenable.merge([name, server, key]),
    builder: (context, _) {
      final link = server.text.trim();
      final bad = link.isNotEmpty && !goodServer(link);
      final style = TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700);
      return KitSheet(
        leading: PlaceLogo(ownPlace.id, size: 36),
        title: t('My Own Place'),
        bottom: BigButton(
          key: const Key('ownSave'),
          label: t('Save'),
          job: Canopy.save,
          onTap: !goodServer(link) || key.text.trim().isEmpty
              ? null
              : () {
                  s.saveOwn(name: name.text, server: link, key: key.text);
                  Navigator.pop(context);
                },
        ),
        children: [
          Group(
            label: t('Name'),
            keep: true,
            child: TextField(
              key: const Key('ownName'),
              controller: name,
              maxLength: 24,
              style: style,
              decoration: kitBox(hint: t('My Server'), counter: ''),
            ),
          ),
          Group(
            label: t('Server Link'),
            keep: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  key: const Key('ownServer'),
                  controller: server,
                  autocorrect: false,
                  keyboardType: TextInputType.url,
                  style: style,
                  decoration: kitBox(hint: 'rtmps://live.example.com/app', bad: bad),
                ),
                if (bad)
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Text(
                      t('Use an rtmp:// or rtmps:// link'),
                      key: const Key('ownBad'),
                      style: TextStyle(color: Canopy.bad, fontSize: 14, fontWeight: FontWeight.w800),
                    ),
                  ),
              ],
            ),
          ),
          Group(
            label: t('Stream Key'),
            keep: true,
            child: TextField(
              key: const Key('ownKey'),
              controller: key,
              obscureText: !show,
              autocorrect: false,
              enableSuggestions: false,
              style: style,
              decoration: kitBox(
                suffix: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    SmallButton(label: show ? t('Hide') : t('Show'), onTap: () => setState(() => show = !show)),
                    const SizedBox(width: 6),
                    SmallButton(label: t('Paste'), job: Canopy.save, onTap: _paste),
                    const SizedBox(width: 8),
                  ],
                ),
              ),
            ),
          ),
          ListCard(
            children: [
              KitRow(title: t("Chat From Here Doesn't Show"), sub: t('SprigCast only sends your stream there')),
              if (_kept)
                KitRow(
                  key: const Key('ownRemove'),
                  title: t('Remove This Place'),
                  titleColor: Canopy.bad,
                  trailing: const SizedBox.shrink(),
                  onTap: () {
                    s.saveOwn(name: '', server: '', key: '');
                    Navigator.pop(context);
                  },
                ),
            ],
          ),
        ],
      );
    },
  );
}

/// YouTube's own settings. Each change saves when you leave the row, through the same details.set as the title.
class YouTubePage extends StatefulWidget {
  const YouTubePage({super.key, required this.titles});
  final Titles titles;

  @override
  State<YouTubePage> createState() => _YouTubePageState();
}

class _YouTubePageState extends State<YouTubePage> {
  Titles get titles => widget.titles;
  String? _why;
  bool _saving = false;

  Future<void> _set(Map<String, dynamic> data) async {
    setState(() {
      _saving = true;
      _why = null;
    });
    try {
      await titles.save('youtube', data);
    } catch (e) {
      _why = t("Couldn't Save: {0}", [e]);
    }
    if (mounted) setState(() => _saving = false);
  }

  Future<void> _words(String title, String now, {required int most, int lines = 1, required String field}) async {
    final c = TextEditingController(text: now);
    final got = await showKitSheet<String>(
      context,
      (context) => ListenableBuilder(
        listenable: c,
        builder: (context, _) => KitSheet(
          title: title,
          bottom: BigButton(
            key: const Key('wordsSave'),
            label: t('Save To {0}', ['YouTube']),
            job: Canopy.save,
            onTap: () => Navigator.pop(context, c.text.trim()),
          ),
          children: [
            TextField(
              key: const Key('wordsField'),
              controller: c,
              maxLength: most,
              minLines: lines,
              maxLines: lines == 1 ? 2 : 8,
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
              decoration: kitBox(counter: '${c.text.length} / $most'),
            ),
          ],
        ),
      ),
    );
    if (got != null && got != now) await _set({field: got});
  }

  Future<T?> _choose<T>(String title, List<(T, String, String?)> all, T? now) => showKitSheet<T>(
    context,
    (context) => KitSheet(
      title: title,
      children: [
        ListCard(
          children: [
            for (final (v, name, sub) in all)
              KitRow(
                title: name,
                sub: sub,
                keepSub: true,
                trailing: RadioDot(on: v == now),
                onTap: () {
                  Buzz.selectionClick();
                  Navigator.pop(context, v);
                },
              ),
          ],
        ),
      ],
    ),
  );

  List<Widget> _extras(StreamDetails d) {
    final topics = [
      for (final c in (d.raw['videoCategories'] as List?) ?? const [])
        if (c is Map) ('${c['id']}', '${c['name']}', null as String?),
    ];
    final topic = topics.where((x) => x.$1 == d.videoCategoryId).firstOrNull?.$2;
    return [
      KitRow(
        key: const Key('ytTags'),
        title: t('Tags'),
        sub: d.tags.isEmpty ? t('None yet') : d.tags.join(', '),
        onTap: () => showTagsSheet(context, titles, 'youtube'),
      ),
      if (topics.isNotEmpty)
        KitRow(
          key: const Key('ytTopic'),
          title: t('YouTube Topic'),
          sub: topic == null ? t("YouTube's own list") : t("{0} · YouTube's own list", [topic]),
          onTap: () async {
            final v = await _choose<String>(t('YouTube Topic'), topics, d.videoCategoryId);
            if (v != null && v != d.videoCategoryId) _set({'videoCategoryId': v});
          },
        ),
    ];
  }

  @override
  Widget build(BuildContext context) => KitPage(
    title: 'YouTube',
    action: _saving
        ? SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Canopy.accent))
        : const PlaceLogo('youtube', size: 32),
    child: ListenableBuilder(
      listenable: titles,
      builder: (context, _) {
        final d = titles.read['youtube'];
        if (d == null) {
          return titles.loading
              ? Center(child: CircularProgressIndicator(color: Canopy.accent))
              : PipNote(
                  pip: 'garden-check',
                  title: titles.problems['youtube'] ?? t("Couldn't Read YouTube"),
                  action: BigButton(label: t('Try Again'), onTap: () => titles.load(['youtube'], again: true)),
                );
        }
        final tight = small(context);
        final latency = {'normal': t('Normal'), 'low': t('Low'), 'ultraLow': t('Ultra Low')};
        return EvenPage(
          rows: roomyRows(context),
          children: [
            Group(
              label: t('What Viewers See'),
              child: ListCard(
                children: [
                  KitRow(
                    key: const Key('ytTitle'),
                    title: t('Title'),
                    sub: titles.titleOf('youtube'),
                    keepSub: true,
                    onTap: () => _words(t('Title'), titles.titleOf('youtube'), most: d.titleMax, field: 'title'),
                  ),
                  KitRow(
                    key: const Key('ytDescription'),
                    title: t('Description'),
                    sub: '${d.raw['description'] ?? ''}'.split('\n').first,
                    keepSub: true,
                    onTap: () => _words(
                      t('Description'),
                      '${d.raw['description'] ?? ''}',
                      most: 5000,
                      lines: 4,
                      field: 'description',
                    ),
                  ),
                ],
              ),
            ),
            Group(
              label: t('Who Can Watch'),
              keep: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Picks<String>(
                    items: [('public', t('Public')), ('unlisted', t('Unlisted')), ('private', t('Private'))],
                    value: d.privacy,
                    onPick: (v) => v == d.privacy ? null : _set({'privacy': v}),
                  ),
                  if (d.kids != null) ...[
                    const SizedBox(height: 9),
                    ListCard(
                      children: [
                        SwitchRow(
                          title: t('Made For Kids'),
                          sub: d.kids!
                              ? t('YouTube turns off chat and comments')
                              : t('YouTube asks this for every stream'),
                          keepSub: true,
                          value: d.kids!,
                          onChanged: (v) => _set({'madeForKids': v}),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
            if (d.latency != null || d.dvr != null)
              Group(
                label: t('Stream'),
                child: ListCard(
                  children: [
                    if (d.latency != null)
                      KitRow(
                        title: t('Delay'),
                        value: latency[d.latency],
                        onTap: () async {
                          final v = await _choose<String>(t('Delay'), [
                            (
                              'normal',
                              latency['normal']!,
                              t('Best picture and fewest stalls. Chat sees you the latest.'),
                            ),
                            ('low', latency['low']!, t('Chat sees you sooner, with a little more risk of stalls.')),
                            (
                              'ultraLow',
                              latency['ultraLow']!,
                              t('Talk with chat almost live. Most likely to stall on slow mobile data.'),
                            ),
                          ], d.latency);
                          if (v != null && v != d.latency) _set({'latency': v});
                        },
                      ),
                    if (d.dvr != null)
                      SwitchRow(title: t('Let Viewers Rewind'), value: d.dvr!, onChanged: (v) => _set({'dvr': v})),
                    if (tight)
                      KitRow(
                        title: t('More YouTube Settings'),
                        sub: t('Tags and topic'),
                        keepSub: true,
                        onTap: () => showKitSheet<void>(
                          context,
                          (context) => ListenableBuilder(
                            listenable: titles,
                            builder: (context, _) => KitSheet(
                              title: t('More YouTube Settings'),
                              closeLabel: t('Done'),
                              children: [ListCard(children: _extras(titles.read['youtube'] ?? d))],
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            if (!tight || (d.latency == null && d.dvr == null))
              Group(
                label: t('Extras'),
                child: ListCard(children: _extras(d)),
              ),
            if (_why != null)
              Text(
                _why!,
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.warn, fontSize: 14, fontWeight: FontWeight.w700),
              )
            else if (d.raw['waiting'] == false)
              Text(
                t('No YouTube stream is scheduled yet. Save makes one.'),
                textAlign: TextAlign.center,
                style: TextStyle(color: Canopy.muted, fontSize: 13.5, fontWeight: FontWeight.w700),
              ),
          ],
        );
      },
    ),
  );
}
