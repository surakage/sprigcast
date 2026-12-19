// How a stream event (follow, sub, resub, gift, cheer, raid, redeem, tip) reads and looks: its job colours, icon,
// title line and the small line under it. One place for the Chat tab's event cards and Go Live's chat and pop-up.
import 'package:material_ui/material_ui.dart';

import '../api/model.dart' show ChatLine;
import 'theme.dart';
import '../i18n.dart';

String shortName(String name) => name.characters.length > 20 ? '${name.characters.take(19)}…' : name;

({(Color, Color) colours, IconData icon, String title, String more}) eventLook(ChatLine line) {
  final who = line.user.isEmpty ? t('Someone') : shortName(line.user);
  final n = line.amount;
  final whole = n == n.roundToDouble() ? '${n.round()}' : '$n';
  final tier = line.tier.isEmpty ? '' : ' · ${line.tier.startsWith('Tier') ? line.tier : t('Tier {0}', [line.tier])}';
  final (colours, icon, title, more) = switch (line.alert) {
    'follow' => (Canopy.follow, Icons.favorite_rounded, t('{0} followed', [who]), ''),
    'sub' => (Canopy.sub, Icons.star_rounded, t('{0} subscribed{1}', [who, tier]), line.text),
    'resub' => (
      Canopy.sub,
      Icons.star_rounded,
      t('{0} subscribed{1}', [who, tier]),
      [
        if (n > 0) t('{0} months', [whole]),
        if (line.text.isNotEmpty) '"${line.text}"',
      ].join(' · '),
    ),
    'gift' => (
      Canopy.sub,
      Icons.redeem_rounded,
      n == 1 || n <= 0 ? t('{0} gifted a sub', [who]) : t('{0} gifted {1} subs', [who, whole]),
      '',
    ),
    'raid' => (Canopy.raid, Icons.groups_rounded, t('{0} raided with {1}', [who, whole]), ''),
    'redeem' => (
      Canopy.cheer,
      Icons.auto_awesome_rounded,
      line.reward.isEmpty ? t('{0} redeemed a reward', [who]) : t('{0} redeemed {1}', [who, line.reward]),
      line.text,
    ),
    _ when line.money.isNotEmpty => (
      Canopy.tip,
      Icons.card_giftcard_rounded,
      t('{0} tipped {1}', [who, line.money]),
      line.text,
    ),
    _ => (
      Canopy.cheer,
      Icons.diamond_outlined,
      line.platform == 'kick' ? t('{0} cheered {1} Kicks', [who, whole]) : t('{0} cheered {1} bits', [who, whole]),
      line.text,
    ),
  };
  return (colours: colours, icon: icon, title: title, more: more);
}
