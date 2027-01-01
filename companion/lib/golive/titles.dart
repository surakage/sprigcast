// The stream's title and category on each place, read and saved through one ask: the linked PC's sign-ins, or the
// phone's own (PhoneDetails). Twitch and Kick have a category; YouTube has a title and description instead.
import 'dart:async';

import 'package:flutter/foundation.dart' show ChangeNotifier;

import '../i18n.dart';
import '../log.dart';
import '../ui/details_sheet.dart' show Ask, DetailsSheetState, StreamDetails, detailsPlatforms;

String platformTitle(String id) => detailsPlatforms.where((p) => p.$1 == id).firstOrNull?.$2 ?? id;

class Titles extends ChangeNotifier {
  Titles(this.ask);
  final Ask ask;
  final Map<String, StreamDetails> read = {};
  final Map<String, String> problems = {};
  bool loading = false;
  bool _gone = false;

  void _tell() {
    if (!_gone) notifyListeners();
  }

  @override
  void dispose() {
    _gone = true;
    for (final d in read.values) {
      d.dispose();
    }
    super.dispose();
  }

  /// Reads [places] that aren't read yet ([again]: all of them).
  Future<void> load(List<String> places, {bool again = false}) async {
    final want = [
      for (final p in places)
        if (again || !read.containsKey(p)) p,
    ];
    if (want.isEmpty) return;
    loading = true;
    _tell();
    await Future.wait([
      for (final p in want)
        () async {
          try {
            final r = await ask('details.get', {'platform': p}).timeout(const Duration(seconds: 20));
            if (_gone) return;
            read.remove(p)?.dispose();
            read[p] = StreamDetails({'platform': p, ...r});
            problems.remove(p);
          } catch (e) {
            if (_gone) return;
            problems[p] = DetailsSheetState.words(e, platformTitle(p));
            PhoneLog.add('titles: $p not read');
          }
        }(),
    ]);
    loading = false;
    _tell();
  }

  String titleOf(String place) => '${read[place]?.raw['title'] ?? ''}';
  String categoryOf(String place) => '${read[place]?.category?['name'] ?? ''}';

  /// The first title there is, in the places' own order.
  String anyTitle(Iterable<String> places) => places.map(titleOf).where((x) => x.isNotEmpty).firstOrNull ?? '';
  String anyCategory(Iterable<String> places) => places.map(categoryOf).where((x) => x.isNotEmpty).firstOrNull ?? '';

  Future<List<Map<String, dynamic>>> search(String place, String query) async {
    final r = await ask('details.categories', {'platform': place, 'query': query}).timeout(const Duration(seconds: 15));
    return [
      for (final c in (r['categories'] as List?) ?? const [])
        if (c is Map) Map<String, dynamic>.from(c),
    ];
  }

  /// Saves [data] on one place and keeps what it answered.
  Future<void> save(String place, Map<String, dynamic> data) async {
    final r = await ask('details.set', {'platform': place, ...data}).timeout(const Duration(seconds: 20));
    if (_gone) return;
    read.remove(place)?.dispose();
    read[place] = StreamDetails({'platform': place, ...r});
    PhoneLog.add('titles: saved on $place (${data.keys.join(', ')})');
    _tell();
  }

  /// Saves one title, and one category by name, on every place in [places]. A place without that category keeps its
  /// own, and the answer says so. Empty answer: all saved.
  Future<List<String>> saveAll(
    List<String> places, {
    String? title,
    Map<String, dynamic>? category,
    String from = '',
  }) async {
    final said = <String>[];
    for (final p in places) {
      final data = <String, dynamic>{};
      final most = read[p]?.titleMax ?? (p == 'youtube' ? 100 : 140);
      if (title != null) data['title'] = title.length > most ? title.substring(0, most) : title;
      try {
        if (category != null && p != 'youtube') {
          if (p == from) {
            data['categoryId'] = '${category['id']}';
          } else {
            final name = '${category['name']}'.toLowerCase();
            final same = (await search(p, '${category['name']}')).where((c) => '${c['name']}'.toLowerCase() == name);
            if (same.isEmpty) {
              said.add(t('{0} has no category called {1}, so it keeps its own.', [platformTitle(p), category['name']]));
            } else {
              data['categoryId'] = '${same.first['id']}';
            }
          }
        }
        if (data.isNotEmpty) await save(p, data);
      } catch (e) {
        said.add(t("Couldn't save on {0}: {1}", [platformTitle(p), DetailsSheetState.words(e, platformTitle(p))]));
      }
    }
    return said;
  }
}
