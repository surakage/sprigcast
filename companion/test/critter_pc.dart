// Critter Catch on the pretend PC: SprigCast's own guide and pictures, with made-up viewers.
import 'dart:convert';
import 'dart:io';

import 'fake_sprigcast.dart';

const _art = '../src/sprigcast/store/assets/critters';

final List<Map<String, dynamic>> critterGuide = () {
  final village = jsonDecode(File('$_art/village.json').readAsStringSync()) as List;
  final facts = jsonDecode(File('$_art/facts.json').readAsStringSync()) as Map;
  return [
    for (final (i, r) in village.cast<List>().indexed)
      <String, dynamic>{
        'number': r[0],
        'name': r[1],
        'rarity': r[2],
        'types': '${r[3]}'.split(' / '),
        'stage': r[4],
        'entry': r[5],
        'kind': (facts['${r[0]}'] as Map)['kind'],
        'home': (facts['${r[0]}'] as Map)['home'],
        'snack': (facts['${r[0]}'] as Map)['snack'],
        'strong': ['Moss', 'Spirit'],
        'weak': ['Brook', 'Night'],
        'growsFrom': r[4] == 'Bloomed' || r[4] == 'Elder' ? i : null,
        'growsInto': r[4] == 'Sprout' || r[4] == 'Bloomed' && i % 3 == 1 ? i + 2 : null,
        'growsAt': r[4] == 'Sprout' || r[4] == 'Bloomed' && i % 3 == 1 ? 36 : null,
      },
  ];
}();

Map<String, dynamic> _keeper(int i, String name, int caught, int level, int partner, String title, int month) => {
  'keeperId': 'k$i',
  'keeper': name,
  'place': const ['twitch', 'youtube', 'kick'][i % 3],
  'caught': caught,
  'glimmers': caught ~/ 30,
  'month': month,
  'title': title,
  'partner': partner == 0 ? null : {'number': partner, 'glimmer': i == 2, 'level': level},
};

final critterKeepers = [
  _keeper(0, 'acornqueen', 104, 38, 3, 'Forest Keeper', 31),
  _keeper(1, 'MossyMika', 67, 33, 5, 'Grove Keeper', 24),
  _keeper(2, 'WWWWWWWWWWWWWWWWWWWWWWWWW', 52, 29, 8, 'Grove Keeper', 19), // Twitch's longest name
  _keeper(3, 'fernweh_tom', 31, 21, 2, 'Sprout Keeper', 12),
  _keeper(4, 'puddle_jumper', 18, 14, 7, '', 9),
  _keeper(5, 'BrambleBea', 9, 9, 4, '', 6),
  _keeper(6, 'lanternlou', 3, 6, 1, '', 3),
  for (var i = 7; i < 60; i++) _keeper(i, 'viewer_$i', 2, 6, 1 + i, '', 0),
  _keeper(60, 'JustJoined', 0, 0, 0, '', 0),
];

/// As crittercatch.shop sends them.
const critterItems = [
  {'id': 'jar', 'name': 'Basket', 'kind': 'basket', 'does': 'A plain woven Basket.', 'points': 50},
  {
    'id': 'honey',
    'name': 'Honey Basket',
    'kind': 'basket',
    'does': 'Sticky: 1.5 times the catch chance.',
    'points': 150,
  },
  {
    'id': 'moon',
    'name': 'Moon Basket',
    'kind': 'basket',
    'does': 'Glowing: 2.5 times the catch chance.',
    'points': 400,
  },
  {
    'id': 'dewberry',
    'name': 'Dewberry',
    'kind': 'healing',
    'does': "Heals half of your partner's health.",
    'points': 60,
  },
  {
    'id': 'sunpetal',
    'name': 'Sunpetal Tonic',
    'kind': 'healing',
    'does': 'Heals your partner all the way.',
    'points': 150,
  },
  {
    'id': 'zestroot',
    'name': 'Zestroot',
    'kind': 'energy',
    'does': 'Refills every move your partner knows.',
    'points': 90,
  },
];

/// [pc] has Critter Catch added, with a critter on stream while [out].
void addCritters(FakeSprigCast pc, {bool out = true}) {
  pc.answers['crittercatch.get'] = critterVisit(out: out, live: out);
  pc.answers['crittercatch.guide'] = {'critters': critterGuide, 'pictures': 'a1'};
  pc.replies['crittercatch.keepers'] = (ask) {
    final words = '${ask['search'] ?? ''}'.toLowerCase();
    final found = [
      for (final k in critterKeepers)
        if ('${k['keeper']}'.toLowerCase().contains(words) && (ask['sort'] != 'month' || k['month'] as int > 0)) k,
    ];
    final from = ask['offset'] as int? ?? 0;
    return {'keepers': found.skip(from).take(ask['limit'] as int? ?? 50).toList(), 'total': found.length};
  };
  pc.replies['crittercatch.keeper'] = (ask) {
    final k = critterKeepers.firstWhere((k) => k['keeperId'] == ask['keeperId']);
    final some = [
      for (var n = 1; n <= 151; n++)
        if ((n * 7 + 3) % 16 < 7) n,
    ].take(k['caught'] as int).toList();
    return {
      ...k,
      if (k['partner'] != null)
        'partner': {
          ...(k['partner'] as Map),
          'xp': 440,
          'xpNeeded': 1000,
          'growsAt': k['keeperId'] == 'k0' ? null : 36,
          'health': 0.62,
          'fullHealth': 156,
          'effect': k['keeperId'] == 'k1' ? 'Singed' : '',
        },
      'items': [
        for (final (i, item) in critterItems.indexed)
          if (i < 5)
            {
              ...item,
              'count': k['keeperId'] == 'k60' ? 0 : const [12, 3, 0, 2, 1][i],
            },
      ],
      'numbers': some,
      'glimmerNumbers': some.skip(3).take(k['glimmers'] as int).toList(),
      'levels': {for (final n in some.skip(1)) '$n': 6 + (n * 5) % 27},
    };
  };
  pc.answers['crittercatch.shop'] = {'open': true, 'items': critterItems};
  pc.replies['crittercatch.critter'] = (ask) => {
    'number': ask['num'],
    'count': ask['num'] == 5 ? 12 : 0,
    'keepers': [
      if (ask['num'] == 5)
        for (final k in critterKeepers.take(6)) {...k, 'caughtLevel': k['keeperId'] == 'k3' ? 0 : 27},
    ],
  };
  pc.replies['crittercatch.picture'] = (ask) {
    final name = '${critterGuide[(ask['num'] as int) - 1]['name']}'.toLowerCase();
    final file = File('$_art/$name${ask['glimmer'] == true ? '-glimmer' : ''}.webp');
    return {'webp': base64Encode(file.readAsBytesSync())};
  };
}

Map<String, dynamic> critterVisit({bool out = true, bool paused = false, bool live = true}) => {
  'critter': out
      ? {
          'name': 'Bellowhound',
          'number': 5,
          'rarity': 'rare',
          'glimmer': false,
          'level': 24,
          'secondsLeft': 41,
          'caughtBy': <String>[],
          'types': ['Ember', 'Spirit'],
          'health': 0.62,
        }
      : null,
  'paused': paused,
  'nextInSeconds': out ? null : 185,
  'top': <Map>[],
  'keepers': critterKeepers.length,
  'live': live,
  'visits': 9,
  'caught': 14,
  'glimmers': 1,
};
