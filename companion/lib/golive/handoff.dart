// Move the stream to this phone (user 2027-01-01, Honeysuckle's hand-off; PC half = phone_actions.py handoff.start).
// The PC puts Be Right Back on air and ends its stream 5 s later; only then does the phone start its own, since
// Twitch, Kick, YouTube and TikTok take one stream per key (HANDOFF-TEST-PLAN.md). Viewers see Be Right Back, then
// a short gap, then the phone.
// Titles: Twitch's and Kick's stay on the channel when the PC's stream ends, so nothing is sent there. YouTube's new
// stream is made by the phone at Go Live, so the PC's YouTube title, description, tags and privacy are kept here for
// it (no call to YouTube until Go Live, so the PC's stream is never touched while it's still on).
// Test run (trial builds only): the PC shows Be Right Back and brings its bloom back; nothing ends, nothing starts.
import 'dart:async';

import 'package:flutter/foundation.dart';

import '../i18n.dart';
import '../log.dart';
import '../ui/form.dart' show onDevice;
import 'phone_live.dart';

typedef HandoffAsk = Future<Map<String, dynamic>> Function(String action, [Map<String, dynamic> data, bool held]);

enum HandoffStep {
  ready,
  asking,

  /// Be Right Back is on; the PC's stream ends in [Handoff.left] s.
  countdown,

  /// The countdown ran out: waiting for the PC to say its stream ended.
  waiting,

  /// The PC's stream ended: the phone starts its own now.
  goLive,
  practiceDone,
  cancelled,
  failed,
}

class Handoff extends ChangeNotifier {
  Handoff({
    required this.ask,
    required this.pcLive,
    required this.pc,
    required this.setup,
    required Set<String> moving,
    this.waitMore = 20,
  }) : moving = Set.unmodifiable(moving);

  /// The places the PC was sending to when the move was asked: the phone goes live on these only, never more.
  final Set<String> moving;
  final HandoffAsk ask;
  final ValueGetter<bool> pcLive;

  /// Tells when the PC's stream changes.
  final Listenable pc;
  final GoSetup setup;

  /// Seconds past the countdown to wait for the PC to say it ended, before giving up (the phone never starts while
  /// the PC may still send on the same key).
  final int waitMore;

  HandoffStep step = HandoffStep.ready;
  int left = 0;
  bool practice = false;
  String? problem;
  Timer? _tick, _giveUp;
  final _clock = Stopwatch();

  /// What handoff.start said the PC's stream really sends to (PR 3228's "live"); null before it answered.
  Set<String>? _pcLive;

  /// Places the phone will go live on: picked ones with a key here, of those the PC was live on (and, once it
  /// answered, that it says it really sends to).
  List<GoPlace> get places => [
    for (final p in setup.picked)
      if (moving.contains(p.id) && (_pcLive == null || _pcLive!.contains(p.id) || p.id == ownPlace.id && _ownLive)) p,
  ];

  /// My Own Place carries TikTok or a server of the streamer's own: live when the PC says one of those is.
  bool get _ownLive => _pcLive!.any((id) => !goPlaces.any((g) => g.id == id));

  String get _twitchWords =>
      places.any((p) => p.id == 'twitch') ? ', twitch test ${setup.twitchTest ? 'on' : 'off'}' : '';

  bool get running => step == HandoffStep.asking || step == HandoffStep.countdown || step == HandoffStep.waiting;

  Future<void> start({bool practice = false}) async {
    if (running) return;
    if (places.isEmpty) {
      PhoneLog.add('hand-off: nothing to move (the PC is live on ${moving.join(', ')}), nothing asked');
      return _fail(t('Nothing moved. Try again.'));
    }
    setup.only = moving;
    this.practice = practice;
    problem = null;
    _set(HandoffStep.asking);
    _clock
      ..reset()
      ..start();
    PhoneLog.add(
      'hand-off: asked the PC${practice ? ' (test run)' : ''}, moving ${places.map((p) => p.id).join(', ')}'
      '$_twitchWords',
    );
    final Map<String, dynamic> got;
    try {
      got = await ask('handoff.start', {if (practice) 'dry': true}, true);
    } catch (e) {
      PhoneLog.add('hand-off: the PC said no ($e)');
      return _fail('$e');
    }
    if (step != HandoffStep.asking) return; // closed meanwhile
    // the PC names the platforms its stream really sends to; none named (an older PC) = start nothing here
    final said = got['live'];
    _pcLive = {
      if (said is List)
        for (final id in said) '$id'.toLowerCase(),
    };
    PhoneLog.add('hand-off: the PC says it is live on ${_pcLive!.isEmpty ? 'nothing it named' : _pcLive!.join(', ')}');
    // the PC says whether its Twitch is Test Only (hidden): a hidden stream never moves here in public, so the phone
    // follows it to Test Only; it never turns its own Test Only off by itself (Dew, 2027-01-01). An older PC says
    // nothing and the phone's own switch stands.
    if (got['twitchTest'] == true && _pcLive!.contains('twitch') && !setup.twitchTest) {
      PhoneLog.add('hand-off: the PC\'s Twitch is Test Only, this phone follows it');
      setup.setTwitchTest(true);
    } else if (got['twitchTest'] == false && setup.twitchTest && _pcLive!.contains('twitch')) {
      PhoneLog.add('hand-off: the PC\'s Twitch is public, this phone keeps its own Twitch Test Only on');
    }
    if (places.isEmpty) {
      PhoneLog.add('hand-off: none of those is on this phone, nothing will start here; staying on the PC');
      _fail(t('Nothing moved. Try again.'));
      try {
        await ask('handoff.cancel');
      } catch (_) {}
      return;
    }
    final details = got['details'];
    final kept = details is List ? keep(setup, details) : 0;
    PhoneLog.add(
      'hand-off: Be Right Back ${got['bloom'] != null ? 'on air' : 'not set on the PC'}, '
      '${details is List ? '${details.length} places\' details, $kept kept for this phone' : 'no details'}, '
      '${_clock.elapsedMilliseconds} ms',
    );
    left = got['endsIn'] is num ? (got['endsIn'] as num).toInt() : 5;
    _set(HandoffStep.countdown);
    pc.addListener(_pcChanged);
    _tick = Timer.periodic(const Duration(seconds: 1), (_) {
      if (left > 0) left--;
      if (left > 0) return notifyListeners();
      _tick?.cancel();
      if (this.practice) {
        PhoneLog.add('hand-off: test run done after ${_clock.elapsedMilliseconds} ms, the PC stays live');
        return _done(HandoffStep.practiceDone);
      }
      _set(HandoffStep.waiting);
      _giveUp = Timer(Duration(seconds: waitMore), () {
        PhoneLog.add('hand-off: the PC didn\'t end its stream in time, nothing started here');
        _fail(
          onDevice(
            t('Your PC is still live, so this phone didn\'t start.'),
            ipad: t('Your PC is still live, so this iPad didn\'t start.'),
            tablet: t('Your PC is still live, so this tablet didn\'t start.'),
          ),
        );
      });
    });
    _pcChanged();
  }

  void _pcChanged() {
    if (practice || (step != HandoffStep.countdown && step != HandoffStep.waiting) || pcLive()) return;
    // checked once more right before the start: only the places asked for, or nothing
    setup.only = {for (final p in places) p.id};
    final going = setup.picked.map((p) => p.id).toList();
    if (going.isEmpty || going.any((id) => !places.any((p) => p.id == id))) {
      PhoneLog.add('hand-off: the PC ended but the places changed (${going.join(', ')}), nothing started here');
      return _fail(t('Nothing moved. Try again.'));
    }
    PhoneLog.add(
      'hand-off: the PC ended its stream ${_clock.elapsedMilliseconds} ms after the ask, starting here on '
      '${going.join(', ')}$_twitchWords',
    );
    _done(HandoffStep.goLive);
  }

  /// Stay live on the PC (only before it ends).
  Future<void> cancel() async {
    if (!running) return;
    final was = step;
    _done(HandoffStep.cancelled);
    if (was == HandoffStep.asking) return; // nothing started on the PC that the answer won't show
    PhoneLog.add('hand-off: cancelled on the phone, the stream stays on the PC');
    try {
      await ask('handoff.cancel');
    } catch (e) {
      PhoneLog.add('hand-off: cancel not taken ($e)');
    }
  }

  /// The phone's live screen started (or didn't): the gap is the PC's end line to this one.
  void started(String? why) {
    PhoneLog.add(
      why == null
          ? 'hand-off: this phone\'s stream starting ${_clock.elapsedMilliseconds} ms after the ask'
          : 'hand-off: this phone didn\'t start ($why)',
    );
    _clock.stop();
  }

  void _fail(String why) {
    problem = why;
    _done(HandoffStep.failed);
  }

  void _done(HandoffStep s) {
    _tick?.cancel();
    _giveUp?.cancel();
    pc.removeListener(_pcChanged);
    _set(s);
  }

  void _set(HandoffStep s) {
    step = s;
    notifyListeners();
  }

  @override
  void dispose() {
    _tick?.cancel();
    _giveUp?.cancel();
    pc.removeListener(_pcChanged);
    super.dispose();
  }

  /// What the phone keeps of the PC's details (details.get's shape, one per platform): YouTube's, for the stream
  /// Go Live makes. Answers how many places' details were kept.
  static int keep(GoSetup setup, List details) {
    var kept = 0;
    for (final d in details) {
      if (d is! Map || d['platform'] != 'youtube' || !setup.picked.any((p) => p.id == 'youtube')) continue;
      final tags = d['tags'];
      setup.setYoutubeDetails(
        title: '${d['title'] ?? setup.title}',
        description: d['description'] as String? ?? setup.ytDescription,
        privacy: d['privacy'] as String?,
        category: d['videoCategoryId'] as String?,
        tags: tags is List ? [for (final t in tags) '$t'] : null,
        latency: d['latency'] as String?,
      );
      kept++;
    }
    return kept;
  }
}
