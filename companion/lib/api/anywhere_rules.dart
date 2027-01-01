// What an away phone may ask, as the PC judges it (src/sprigcast/control/anywhere.py, rule() and hotkey_rule()): the
// phone uses the same lists, so a home-only key leaves an empty slot and a hold key opens the hold sheet instead of
// asking and being refused. Made by tool/anywhere_rules.py; test/anywhere_rules_test.dart checks the PC's answers.

enum AwayRule { allowed, hold, homeOnly }

const _allowedPrefixes = [
  'break.',
  'end.',
  'timer.',
  'countdown.',
  'wordbloom.',
  'walkers.',
  'media.',
  'away.',
  'poll.',
  'prediction.',
  'giveaway.',
  'roll.',
  'bet.',
];
const _allowed = {
  'alerts.settings',
  'app.actions',
  'app.info',
  'app.protocol',
  'app.stats',
  'bingo.get',
  'bingo.mark',
  'bloom.current',
  'bloom.show',
  'bloom.shown',
  'blooms.list',
  'chat.checkNow',
  'chat.delete',
  'chat.modes.get',
  'chat.modes.set',
  'chat.pin',
  'chat.recent',
  'chat.send',
  'chat.status',
  'chat.timeout',
  'chat.unban',
  'chat.unpin',
  'details.categories',
  'details.get',
  'group.state',
  'groups.list',
  'handoff.cancel',
  'hotkey.list',
  'item.hide',
  'item.show',
  'item.status',
  'item.toggle',
  'items.list',
  'lights.color',
  'lights.list',
  'lights.set',
  'memes.show',
  'memes.skip',
  'needs.allow',
  'needs.list',
  'needs.skip',
  'peek.get',
  'phone.cameras',
  'phone.log',
  'phone.tally',
  'places.list',
  'places.names',
  'places.ready',
  'places.status',
  'plugins.enabled',
  'plugins.list',
  'record.chapter',
  'record.pause',
  'record.resume',
  'record.start',
  'record.status',
  'record.togglePause',
  'record.toggle_pause',
  'reward.pause',
  'reward.resume',
  'reward.toggle',
  'rewards.list',
  'sound.mute',
  'sound.toggle',
  'sound.volume',
  'sounds.list',
  'sprig.state',
  'sprigs.list',
  'sprouts.list',
  'sprouts.stop',
  'stream.marker',
  'stream.status',
  'tts.pause',
  'tts.resume',
  'tts.skip',
  'viewers.counts',
};
const _needsHold = {
  'chat.ban',
  'chat.clear',
  'handoff.start',
  'place.bandwidth_test',
  'record.stop',
  'record.toggle',
  'stream.start',
  'stream.stop',
  'stream.toggle',
};
const _neverPrefixes = [
  'screenshot.',
  'away.settings',
  'phone.streamKeys',
  'phone.cameraKey',
  'phone.link',
  'phone.away',
  'phone.anywhere',
  'automod.',
  'chatbot.',
  'places.',
  'place.set',
  'app.broadcast',
  'app.checkUpdates',
  'app.optimize',
  'source.',
  'filter.',
  'garden.',
  'path.',
  'leaf.record',
  'clip.save',
  'chat.',
];
const _hotkeyHold = {'toggle_record', 'toggle_stream'};
const _hotkeyAllowed = {'away_toggle', 'chapter_mark', 'mute_all', 'pause_record'};
const _hotkeyAllowedPrefixes = ['scene:', 'sound:', 'media:', 'state:', 'stand-by:'];

/// How the PC treats [action] from a phone linked from anywhere ([hotkey] for hotkey.run).
AwayRule awayRule(String action, {String? hotkey}) {
  if (action == 'hotkey.run') {
    final h = hotkey ?? '';
    if (h.isEmpty) return AwayRule.homeOnly;
    if (_hotkeyHold.contains(h)) return AwayRule.hold;
    if (_hotkeyAllowed.contains(h) || _hotkeyAllowedPrefixes.any(h.startsWith)) return AwayRule.allowed;
    return AwayRule.homeOnly;
  }
  if (action.isEmpty) return AwayRule.homeOnly;
  if (_needsHold.contains(action)) return AwayRule.hold;
  if (_allowed.contains(action)) return AwayRule.allowed;
  if (_neverPrefixes.any(action.startsWith)) return AwayRule.homeOnly;
  if (_allowedPrefixes.any(action.startsWith)) return AwayRule.allowed;
  return AwayRule.homeOnly;
}
