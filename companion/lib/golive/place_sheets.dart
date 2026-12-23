// The pop-ups over Places and Go Live: Title And Category, one place, My Own Place, and YouTube's own page.
import 'dart:async';

import 'package:flutter/services.dart' show Clipboard;
import 'package:material_ui/material_ui.dart';

import '../feel.dart';
import '../i18n.dart';
import '../ui/details_sheet.dart' show StreamDetails;
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'phone_live.dart';
import 'setup.dart' show showKeySheet;
import 'sign_in_again.dart';
import 'titles.dart';

/// Title And Category for [places] together, or for one place alone.
Future<void> showTitleSheet(BuildContext context, Titles titles, List<String> places) =>
    showKitSheet<void>(context, (_) => TitleSheet(titles: titles, places: places));

class TitleSheet extends StatefulWidget {
  const TitleSheet({super.key, required this.titles, required this.places});
  final Titles titles;
  final List<String> places;

  @override
  State<TitleSheet> createState() => _TitleSheetState();
}

class _TitleSheetState extends State<TitleSheet> {
  late final _title = TextEditingController(text: widget.titles.anyTitle(widget.places));
  final _search = TextEditingController();
  Map<String, dynamic>? _picked;
  List<Map<String, dynamic>> _found = [];
  Timer? _wait;
  bool _saving = false, _searching = false;
  List<String> _said = [];

  /// The places with a category: the first one is searched.
  late final _games = [
    for (final p in widget.places)
      if (p != 'youtube') p,
  ];
  late final int _most = widget.places
      .map((p) => widget.titles.read[p]?.titleMax ?? (p == 'twitch' ? 140 : 100))
      .reduce((a, b) => a > b ? a : b);

  bool get _all => widget.places.length > 1;

  @override
  void dispose() {
    _wait?.cancel();
    _title.dispose();
    _search.dispose();
    super.dispose();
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
        got = await widget.titles.search(_games.first, q);
      } catch (_) {}
      if (!mounted || _search.text.trim() != q) return;
      setState(() {
        _found = got;
        _searching = false;
      });
    });
  }

  Future<void> _save() async {
    Buzz.lightImpact();
    setState(() {
      _saving = true;
      _said = [];
    });
    final now = _title.text.trim();
    final said = await widget.titles.saveAll(
      widget.places,
      title: widget.places.any((p) => widget.titles.titleOf(p) != now) ? now : null,
      category: _picked,
      from: _games.firstOrNull ?? '',
    );
    if (!mounted) return;
    if (said.isEmpty) return Navigator.pop(context);
    Buzz.heavyImpact();
    setState(() {
      _saving = false;
      _said = said;
    });
  }

  @override
  Widget build(BuildContext context) {
    final has = widget.titles.anyCategory(_games);
    final rows = _found.isNotEmpty
        ? _found.take(small(context) ? 3 : 5).toList()
        : [
            if (_picked != null) _picked! else if (has.isNotEmpty) {'id': '', 'name': has},
          ];
    final short = [
      for (final p in widget.places)
        if (_title.text.length > (widget.titles.read[p]?.titleMax ?? 140)) p,
    ];
    return KitSheet(
      title: _games.isEmpty ? t('Title') : t('Title And Category'),
      bottom: BigButton(
        key: const Key('titleSave'),
        label: _saving
            ? t('Saving…')
            : _all
            ? t('Save To All Places')
            : t('Save To {0}', [platformTitle(widget.places.first)]),
        job: Canopy.save,
        onTap: _saving ? null : _save,
      ),
      children: [
        Group(
          label: _all ? t('Stream Title · All Places') : t('Stream Title'),
          keep: true,
          child: TextField(
            key: const Key('titleField'),
            controller: _title,
            maxLength: _most,
            minLines: 1,
            maxLines: 2,
            style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
            decoration: kitBox(hint: t('What are you streaming?'), counter: '${_title.text.length} / $_most'),
            onChanged: (_) => setState(() {}),
          ),
        ),
        for (final p in short)
          Text(
            t('{0} keeps the first {1} letters.', [platformTitle(p), widget.titles.read[p]!.titleMax]),
            style: TextStyle(color: Canopy.warn, fontSize: 13.5, fontWeight: FontWeight.w700),
          ),
        if (_games.isNotEmpty)
          Group(
            label: t('Category · {0}', [_games.map(platformTitle).join(t(' and '))]),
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
                  SwitchRow(
                    key: const Key('ownTitle'),
                    title: t('Own Title'),
                    sub: setup.sameTitle ? t('Off: uses the title on every place') : titles.titleOf(place),
                    value: !setup.sameTitle,
                    onChanged: (v) => setup.setSameTitle(!v),
                  ),
                  if (!setup.sameTitle || place == 'youtube')
                    KitRow(
                      title: place == 'youtube' ? t('YouTube Settings') : t('Title And Category'),
                      onTap: () => place == 'youtube'
                          ? openPage(context, YouTubePage(titles: titles))
                          : showTitleSheet(context, titles, [place]),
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
                side: BorderSide(color: Canopy.buttonEdge, width: 1.5),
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
