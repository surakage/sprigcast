// Stream Details from the phone: title, category and tags for Twitch, YouTube and Kick, the same way for each. The
// linked PC does the asking with its own Settings > Accounts sign-ins (Control API details.get / details.set /
// details.categories, feature "details.edit"), so the phone never signs in anywhere. Limits match the PC's card:
// titles Twitch 140, YouTube 100, Kick 100; Twitch 10 tags of 25 letters; YouTube 500 letters of tags; Kick none.
import 'dart:async';

import 'package:flutter/services.dart' show HapticFeedback;
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show ApiError;
import '../golive/setup.dart' show GoPick, PlaceLogo;
import '../log.dart';
import 'theme.dart';

typedef Ask = Future<Map<String, dynamic>> Function(String action, [Map<String, dynamic> data]);

const detailsPlatforms = [('twitch', 'Twitch'), ('youtube', 'YouTube'), ('kick', 'Kick')];

Future<void> showDetailsSheet(BuildContext context, Ask ask, {String platform = 'twitch'}) =>
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => DetailsSheet(ask: ask, platform: platform),
    );

/// One platform's details as the PC answered them, plus what the streamer has changed so far.
class StreamDetails {
  StreamDetails(this.raw)
    : title = TextEditingController(text: '${raw['title'] ?? ''}'),
      description = TextEditingController(text: '${raw['description'] ?? ''}'),
      category = raw['category'] is Map ? Map<String, dynamic>.from(raw['category'] as Map) : null,
      tags = [for (final t in (raw['tags'] as List? ?? const [])) '$t'],
      privacy = '${raw['privacy'] ?? 'public'}',
      videoCategoryId = raw['videoCategoryId'] == null ? null : '${raw['videoCategoryId']}',
      kids = raw['madeForKids'] as bool?,
      latency = raw['latency'] as String?,
      dvr = raw['dvr'] as bool?;

  final Map<String, dynamic> raw;
  final TextEditingController title, description;
  Map<String, dynamic>? category;
  List<String> tags;
  String privacy;
  String? videoCategoryId;

  /// YouTube's audience, stream delay and rewind: only when the details carry them (the phone's own; the PC's
  /// details.get doesn't), so null hides the row.
  bool? kids, dvr;
  String? latency;

  Map<String, dynamic> get limits => Map<String, dynamic>.from(raw['limits'] as Map? ?? const {});
  int get titleMax => (limits['title'] as num?)?.toInt() ?? 140;
  int? get tagsMax => (limits['tags'] as num?)?.toInt();
  int? get tagLength => (limits['tagLength'] as num?)?.toInt();
  int? get tagLetters => (limits['tagLetters'] as num?)?.toInt();
  bool get canTags => raw['canTags'] == true;
  bool get canCategory => raw['canCategory'] != false;
  bool get youtube => raw['platform'] == 'youtube';

  /// Only the fields that changed (details.set leaves the rest alone).
  Map<String, dynamic> changes() {
    final out = <String, dynamic>{};
    if (title.text.trim() != '${raw['title'] ?? ''}') out['title'] = title.text.trim();
    final was = raw['category'] is Map ? '${(raw['category'] as Map)['id']}' : '';
    final now = category == null ? '' : '${category!['id']}';
    if (!youtube && now != was) out['categoryId'] = now;
    final oldTags = [for (final t in (raw['tags'] as List? ?? const [])) '$t'];
    if (canTags && tags.join('\n') != oldTags.join('\n')) out['tags'] = tags;
    if (youtube) {
      if (description.text != '${raw['description'] ?? ''}') out['description'] = description.text;
      if (privacy != '${raw['privacy'] ?? 'public'}') out['privacy'] = privacy;
      final oldVideo = raw['videoCategoryId'] == null ? null : '${raw['videoCategoryId']}';
      if (videoCategoryId != oldVideo && videoCategoryId != null) out['videoCategoryId'] = videoCategoryId;
      if (kids != null && kids != raw['madeForKids']) out['madeForKids'] = kids;
      if (latency != null && latency != raw['latency']) out['latency'] = latency;
      if (dvr != null && dvr != raw['dvr']) out['dvr'] = dvr;
    }
    return out;
  }

  void dispose() {
    title.dispose();
    description.dispose();
  }
}

class DetailsSheet extends StatefulWidget {
  const DetailsSheet({super.key, required this.ask, this.platform = 'twitch', this.platforms, this.onNext});
  final Ask ask;
  final String platform;

  /// The places to show (default all three); Go Live On Phone shows only the signed-in ones.
  final List<(String, String)>? platforms;

  /// Go Live On Phone's step (user 2026-12-11): a Next button under Save (it saves what changed first), and no
  /// handle or Close.
  final VoidCallback? onNext;

  @override
  State<DetailsSheet> createState() => DetailsSheetState();
}

class DetailsSheetState extends State<DetailsSheet> {
  late String platform = widget.platforms?.first.$1 ?? widget.platform;
  List<(String, String)> get _platforms => widget.platforms ?? detailsPlatforms;
  bool nexting = false;
  final Map<String, StreamDetails> loaded = {};
  final Map<String, String> problem = {};
  bool loading = false, saving = false;
  ({bool ok, String words})? result;

  final tagField = TextEditingController();
  final search = TextEditingController();
  List<Map<String, dynamic>> found = [];
  bool searching = false;
  Timer? _searchTimer;

  @override
  void initState() {
    super.initState();
    _load(platform);
  }

  @override
  void dispose() {
    _searchTimer?.cancel();
    tagField.dispose();
    search.dispose();
    for (final d in loaded.values) {
      d.dispose();
    }
    super.dispose();
  }

  static String words(Object e, String name) {
    if (e is ApiError) {
      if (e.extra['reason'] == 'not_signed_in') {
        return 'Sign In to $name on Your PC First: SprigCast > Settings > Accounts.';
      }
      return e.message;
    }
    if (e is TimeoutException) return "Your PC Didn't Answer. Check SprigCast Is Open.";
    return '$e';
  }

  String get _name => detailsPlatforms.firstWhere((p) => p.$1 == platform).$2;

  /// Next: what changed on each loaded place is saved first; a place that didn't save stays on screen.
  Future<void> _next() async {
    setState(() => nexting = true);
    for (final MapEntry(key: which, value: d) in loaded.entries.toList()) {
      if (d.changes().isEmpty) continue;
      if (which != platform) setState(() => platform = which);
      await _save(d);
      if (!mounted) return;
      if (result?.ok != true) {
        setState(() => nexting = false);
        return;
      }
    }
    if (!mounted) return;
    setState(() => nexting = false);
    widget.onNext!();
  }

  Future<void> _load(String which, {bool again = false}) async {
    if (loaded.containsKey(which) && !again) return;
    setState(() {
      loading = true;
      problem.remove(which);
    });
    try {
      final r = await widget.ask('details.get', {'platform': which}).timeout(const Duration(seconds: 20));
      if (!mounted) return;
      loaded.remove(which)?.dispose();
      loaded[which] = StreamDetails({'platform': which, ...r});
    } catch (e) {
      if (!mounted) return;
      problem[which] = words(e, detailsPlatforms.firstWhere((p) => p.$1 == which).$2);
      PhoneLog.add('details: $which not read: ${problem[which]}');
    }
    if (mounted) setState(() => loading = false);
  }

  void _pick(String which) {
    HapticFeedback.selectionClick();
    setState(() {
      platform = which;
      result = null;
      found = [];
      search.clear();
      tagField.clear();
    });
    _load(which);
  }

  void _searchChanged(String text) {
    _searchTimer?.cancel();
    final q = text.trim();
    if (q.length < 2) {
      setState(() => found = []);
      return;
    }
    _searchTimer = Timer(const Duration(milliseconds: 350), () async {
      final which = platform;
      setState(() => searching = true);
      try {
        final r = await widget.ask('details.categories', {'platform': which, 'query': q});
        if (!mounted || which != platform || search.text.trim() != q) return;
        found = [
          for (final c in (r['categories'] as List? ?? const []))
            if (c is Map) Map<String, dynamic>.from(c),
        ];
      } catch (_) {
        found = [];
      }
      if (mounted) setState(() => searching = false);
    });
  }

  /// A tag as the PC cleans it: no #, no spaces at the ends, cut to the letter limit.
  String? _tagProblem(StreamDetails d, String tag) {
    if (d.tagsMax != null && d.tags.length >= d.tagsMax!) return 'Up to ${d.tagsMax} Tags';
    if (d.tagLength != null && tag.length > d.tagLength!) return 'Tags Are Up to ${d.tagLength} Letters';
    if (d.tagLetters != null) {
      final used = [...d.tags, tag].fold<int>(0, (n, t) => n + t.length);
      if (used > d.tagLetters!) return 'Tags Are Up to ${d.tagLetters} Letters in All';
    }
    if (d.tags.any((t) => t.toLowerCase() == tag.toLowerCase())) return 'Already Added';
    return null;
  }

  void _addTag(StreamDetails d) {
    final tag = tagField.text.replaceAll('#', '').trim();
    if (tag.isEmpty) return;
    final why = _tagProblem(d, tag);
    if (why != null) {
      setState(() => result = (ok: false, words: why));
      return;
    }
    setState(() {
      d.tags = [...d.tags, tag];
      tagField.clear();
      result = null;
    });
  }

  Future<void> _save(StreamDetails d) async {
    final changes = d.changes();
    if (changes.isEmpty) {
      setState(() => result = (ok: true, words: 'Nothing Changed'));
      return;
    }
    HapticFeedback.lightImpact();
    setState(() {
      saving = true;
      result = null;
    });
    try {
      final r = await widget
          .ask('details.set', {'platform': platform, ...changes})
          .timeout(const Duration(seconds: 20));
      if (!mounted) return;
      final which = platform;
      loaded.remove(which)?.dispose();
      loaded[which] = StreamDetails({'platform': which, ...r});
      HapticFeedback.mediumImpact();
      result = (ok: true, words: 'Saved on $_name');
      PhoneLog.add('details: saved on $platform (${changes.keys.join(', ')})');
    } catch (e) {
      if (!mounted) return;
      HapticFeedback.heavyImpact();
      result = (ok: false, words: "Couldn't Save: ${words(e, _name)}");
      PhoneLog.add('details: not saved on $platform: ${words(e, _name)}');
    }
    if (mounted) setState(() => saving = false);
  }

  InputDecoration _box({String? hint, Widget? suffix, String? counter}) => InputDecoration(
    filled: true,
    fillColor: Canopy.chrome,
    hintText: hint,
    hintStyle: TextStyle(color: Canopy.muted),
    suffixIcon: suffix,
    counterText: counter,
    counterStyle: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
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

  Widget _label(String text) => Padding(
    padding: EdgeInsets.only(bottom: 6),
    child: Text(
      text,
      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 14, color: Canopy.bright),
    ),
  );

  Widget _note(String text, {bool bad = false, Key? key}) => Row(
    key: key,
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Icon(
        bad ? Icons.error_outline_rounded : Icons.check_circle_rounded,
        size: 18,
        color: bad ? Canopy.remove.fill : Canopy.add,
      ),
      SizedBox(width: 6),
      Expanded(
        child: Text(
          text,
          style: TextStyle(color: Canopy.bright, fontSize: 14, fontWeight: FontWeight.w700),
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final tight = snug(context);
    final gap = SizedBox(height: tight ? 10 : 14);
    final d = loaded[platform];
    final why = problem[platform];
    return SafeArea(
      top: false,
      child: Container(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.92, maxWidth: 560),
        margin: EdgeInsets.fromLTRB(8, 0, 8, 8 + MediaQuery.viewInsetsOf(context).bottom),
        decoration: BoxDecoration(
          color: Canopy.card,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: Canopy.sectionEdge, width: 1.5),
        ),
        child: SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(tight ? 12 : 16, 10, tight ? 12 : 16, tight ? 12 : 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (widget.onNext == null) ...[
                Center(
                  child: Container(
                    width: 40,
                    height: 5,
                    decoration: BoxDecoration(color: Canopy.edge, borderRadius: BorderRadius.circular(3)),
                  ),
                ),
                SizedBox(height: 10),
              ],
              Row(
                children: [
                  const HeaderDisc(fill: Canopy.edit, icon: Icons.edit_rounded, iconColor: Color(0xFF2B2405), size: 34),
                  SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Stream Details',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 20, color: Canopy.bright),
                    ),
                  ),
                  if (widget.onNext == null)
                    IconButton(
                      tooltip: 'Close',
                      onPressed: () => Navigator.pop(context),
                      icon: Icon(Icons.close_rounded, color: Canopy.text),
                    ),
                ],
              ),
              gap,
              if (_platforms.length > 1) ...[GoPick(options: _platforms, value: platform, onChanged: _pick), gap],
              if (why != null) ...[
                _note(why, bad: true, key: const Key('detailsProblem')),
                SizedBox(height: 10),
                CanopyButton(label: 'Try Again', onTap: () => _load(platform, again: true)),
              ] else if (d == null || loading && d.raw['platform'] != platform)
                Padding(
                  padding: EdgeInsets.symmetric(vertical: 24),
                  child: Center(child: CircularProgressIndicator(color: Canopy.accent)),
                )
              else
                ..._form(d, gap),
              if (widget.onNext != null) ...[
                gap,
                CanopyButton.job(
                  Canopy.apply,
                  key: const Key('detailsNext'),
                  icon: Icons.arrow_forward_rounded,
                  label: nexting ? 'Saving…' : 'Next: Ready Check',
                  onTap: nexting || saving ? null : _next,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _form(StreamDetails d, Widget gap) => [
    Row(
      children: [
        PlaceLogo(platform, size: 24),
        SizedBox(width: 8),
        Expanded(child: _label('Title')),
      ],
    ),
    TextField(
      key: const Key('detailsTitle'),
      controller: d.title,
      maxLength: d.titleMax,
      minLines: 1,
      maxLines: 3,
      style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
      decoration: _box(hint: 'What are you streaming?', counter: '${d.title.text.length}/${d.titleMax}'),
      onChanged: (_) => setState(() => result = null),
    ),
    if (d.canCategory && !d.youtube) ...[
      gap,
      _label('Category'),
      if (d.category != null)
        Container(
          key: const Key('detailsCategory'),
          padding: EdgeInsets.fromLTRB(14, 6, 4, 6),
          decoration: BoxDecoration(
            color: Canopy.pick,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: Canopy.pickEdge, width: 1.5),
          ),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  '${d.category!['name']}',
                  style: TextStyle(color: Canopy.pickText, fontWeight: FontWeight.w800, fontSize: 15),
                ),
              ),
              IconButton(
                tooltip: 'No Category',
                icon: Icon(Icons.close_rounded, color: Canopy.pickText),
                onPressed: () => setState(() {
                  d.category = null;
                  result = null;
                }),
              ),
            ],
          ),
        ),
      SizedBox(height: 8),
      TextField(
        key: const Key('detailsSearch'),
        controller: search,
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
        decoration: _box(
          hint: d.category == null ? 'Search for a category' : 'Search to change it',
          suffix: searching
              ? Padding(
                  padding: EdgeInsets.all(12),
                  child: SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Canopy.accent),
                  ),
                )
              : Icon(Icons.search_rounded, color: Canopy.text),
        ),
        onChanged: _searchChanged,
      ),
      for (final c in found)
        InkWell(
          key: Key('category-${c['id']}'),
          onTap: () => setState(() {
            HapticFeedback.selectionClick();
            d.category = c;
            found = [];
            search.clear();
            result = null;
          }),
          child: Padding(
            padding: EdgeInsets.symmetric(horizontal: 6, vertical: 10),
            child: Text(
              '${c['name']}',
              style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700, fontSize: 15),
            ),
          ),
        ),
    ],
    if (d.youtube && d.raw['videoCategories'] is List) ...[
      gap,
      _label('Category'),
      Container(
        padding: EdgeInsets.symmetric(horizontal: 14),
        decoration: BoxDecoration(
          color: Canopy.chrome,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: Canopy.sectionEdge, width: 1.5),
        ),
        child: DropdownButtonHideUnderline(
          child: DropdownButton<String>(
            key: const Key('detailsVideoCategory'),
            isExpanded: true,
            value: d.videoCategoryId,
            dropdownColor: Canopy.chrome,
            // the theme's font (Nunito), not the dropdown's own default
            style: (Theme.of(context).textTheme.bodyLarge ?? const TextStyle()).copyWith(
              color: Canopy.bright,
              fontWeight: FontWeight.w700,
              fontSize: 15,
            ),
            items: [
              for (final c in d.raw['videoCategories'] as List)
                if (c is Map) DropdownMenuItem(value: '${c['id']}', child: Text('${c['name']}')),
            ],
            onChanged: (v) => setState(() {
              d.videoCategoryId = v;
              result = null;
            }),
          ),
        ),
      ),
    ],
    if (d.canTags) ...[
      gap,
      _label(
        d.tagsMax != null
            ? 'Tags (${d.tags.length} of ${d.tagsMax})'
            : d.tagLetters != null
            ? 'Tags (${d.tags.fold<int>(0, (n, t) => n + t.length)} of ${d.tagLetters} Letters)'
            : 'Tags',
      ),
      if (d.tags.isNotEmpty) ...[
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final t in d.tags)
              InputChip(
                key: Key('tag-$t'),
                label: Text(t),
                labelStyle: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
                backgroundColor: Canopy.chrome,
                side: BorderSide(color: Canopy.sectionEdge, width: 1.5),
                deleteIconColor: Canopy.text,
                onDeleted: () => setState(() {
                  d.tags = [...d.tags]..remove(t);
                  result = null;
                }),
              ),
          ],
        ),
        SizedBox(height: 8),
      ],
      TextField(
        key: const Key('detailsTag'),
        controller: tagField,
        maxLength: d.tagLength,
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w700),
        textInputAction: TextInputAction.done,
        onSubmitted: (_) => _addTag(d),
        decoration: _box(
          hint: 'Add a tag',
          counter: '',
          suffix: IconButton(
            key: const Key('detailsAddTag'),
            tooltip: 'Add Tag',
            icon: Icon(Icons.add_circle_rounded, color: Canopy.add),
            onPressed: () => _addTag(d),
          ),
        ),
      ),
    ] else if (!d.youtube && platform == 'kick') ...[
      gap,
      Text(
        'Kick has no tags.',
        style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
      ),
    ],
    if (d.youtube) ...[
      gap,
      _label('Description'),
      TextField(
        key: const Key('detailsDescription'),
        controller: d.description,
        minLines: 2,
        maxLines: 5,
        style: TextStyle(color: Canopy.bright, fontWeight: FontWeight.w600),
        decoration: _box(hint: 'Tell viewers about the stream'),
        onChanged: (_) => setState(() => result = null),
      ),
      gap,
      _label('Who Can Watch'),
      GoPick(
        options: const [('public', 'Public'), ('unlisted', 'Unlisted'), ('private', 'Private')],
        value: d.privacy,
        onChanged: (v) => setState(() {
          d.privacy = v;
          result = null;
        }),
      ),
      if (d.kids != null) ...[
        gap,
        _label('Made for Kids'),
        GoPick(
          key: const Key('detailsKids'),
          options: const [('no', 'No'), ('yes', 'Yes')],
          value: d.kids! ? 'yes' : 'no',
          onChanged: (v) => setState(() {
            d.kids = v == 'yes';
            result = null;
          }),
        ),
        if (d.kids!) ...[
          SizedBox(height: 6),
          Text(
            'YouTube turns off chat and comments on streams made for kids.',
            style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
          ),
        ],
      ],
      if (d.latency != null) ...[
        gap,
        _label('Stream Delay'),
        GoPick(
          key: const Key('detailsLatency'),
          options: const [('normal', 'Normal'), ('low', 'Low'), ('ultraLow', 'Ultra Low')],
          value: d.latency!,
          onChanged: (v) => setState(() {
            d.latency = v;
            result = null;
          }),
        ),
        SizedBox(height: 6),
        Text(switch (d.latency) {
          'normal' => 'Best picture and fewest stalls. Chat sees you the latest.',
          'low' => 'Chat sees you sooner, with a little more risk of stalls.',
          _ => 'Talk with chat almost live. Most likely to stall on slow mobile data.',
        }, style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700)),
      ],
      if (d.dvr != null) ...[
        gap,
        _label('Let Viewers Rewind'),
        GoPick(
          key: const Key('detailsDvr'),
          options: const [('on', 'On'), ('off', 'Off')],
          value: d.dvr! ? 'on' : 'off',
          onChanged: (v) => setState(() {
            d.dvr = v == 'on';
            result = null;
          }),
        ),
      ],
      if (d.raw['waiting'] == false) ...[
        SizedBox(height: 10),
        Text(
          'No YouTube stream is scheduled yet. Save makes one.',
          style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
        ),
      ],
    ],
    if (d.raw['note'] != null) ...[
      SizedBox(height: 10),
      Text(
        '${d.raw['note']}',
        style: TextStyle(color: Canopy.muted, fontWeight: FontWeight.w700),
      ),
    ],
    gap,
    CanopyButton.job(
      Canopy.save,
      key: const Key('detailsSave'),
      icon: Icons.check_rounded,
      label: saving ? 'Saving…' : 'Save to $_name',
      onTap: saving ? null : () => _save(d),
    ),
    if (result case final r?) ...[SizedBox(height: 8), _note(r.words, bad: !r.ok, key: const Key('detailsResult'))],
  ];
}
