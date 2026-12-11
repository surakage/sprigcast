// How a stream event (follow, sub, resub, gift, cheer, raid, redeem, tip) reads and looks: its job colours, icon,
// title line and the small line under it. One place for the Chat tab's event cards and Go Live's chat and pop-up.
import 'package:material_ui/material_ui.dart';

import '../api/model.dart' show ChatLine;
import 'theme.dart';

String shortName(String name) => name.characters.length > 20 ? '${name.characters.take(19)}…' : name;

({(Color, Color) colours, IconData icon, String title, String more}) eventLook(ChatLine line) {
  final who = line.user.isEmpty ? 'Someone' : shortName(line.user);
  final n = line.amount;
  final whole = n == n.roundToDouble() ? '${n.round()}' : '$n';
  final tier = line.tier.isEmpty ? '' : ' · ${line.tier.startsWith('Tier') ? line.tier : 'Tier ${line.tier}'}';
  final (colours, icon, title, more) = switch (line.alert) {
    'follow' => (Canopy.follow, Icons.favorite_rounded, '$who followed', ''),
    'sub' => (Canopy.sub, Icons.star_rounded, '$who subscribed$tier', line.text),
    'resub' => (
      Canopy.sub,
      Icons.star_rounded,
      '$who subscribed$tier',
      [if (n > 0) '$whole months', if (line.text.isNotEmpty) '"${line.text}"'].join(' · '),
    ),
    'gift' => (Canopy.sub, Icons.redeem_rounded, '$who gifted ${n > 0 ? whole : 'a'} sub${n == 1 ? '' : 's'}', ''),
    'raid' => (Canopy.raid, Icons.groups_rounded, '$who raided with $whole', ''),
    'redeem' => (
      Canopy.cheer,
      Icons.auto_awesome_rounded,
      '$who redeemed ${line.reward.isEmpty ? 'a reward' : line.reward}',
      line.text,
    ),
    _ when line.money.isNotEmpty => (Canopy.tip, Icons.card_giftcard_rounded, '$who tipped ${line.money}', line.text),
    _ => (
      Canopy.cheer,
      Icons.diamond_outlined,
      '$who cheered $whole ${line.platform == 'kick' ? 'Kicks' : 'bits'}',
      line.text,
    ),
  };
  return (colours: colours, icon: icon, title: title, more: more);
}
