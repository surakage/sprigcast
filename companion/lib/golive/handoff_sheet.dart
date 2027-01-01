// The phone's side of Move To This Phone (handoff.dart): the places it will go live on, Hold To Move, the countdown
// with Cancel, then the phone's own live screen once the PC's stream has ended.
import 'package:material_ui/material_ui.dart';

import '../api/client.dart' show Link;
import '../api/model.dart';
import '../i18n.dart';
import '../ui/kit.dart';
import '../ui/theme.dart';
import 'go_sheet.dart';
import 'handoff.dart';
import 'phone_live.dart';

/// Shown on a PC that can hand its stream over, while it's live, where the phone can go live itself.
bool canHandOff(CompanionModel m) =>
    GoSetup.supported && m.live && m.link == Link.connected && m.features.contains('phone.handoff');

Future<void> showHandoff(BuildContext context, CompanionModel m, {GoSetup? setup, PhoneLive? live}) =>
    showKitSheet<void>(context, (_) => HandoffSheet(model: m, setup: setup, live: live));

class HandoffSheet extends StatefulWidget {
  const HandoffSheet({super.key, required this.model, this.setup, this.live, this.handoff});
  final CompanionModel model;
  final GoSetup? setup;
  final PhoneLive? live;

  /// Tests: a hand-off already made.
  final Handoff? handoff;

  @override
  State<HandoffSheet> createState() => _HandoffSheetState();
}

class _HandoffSheetState extends State<HandoffSheet> {
  CompanionModel get m => widget.model;
  GoSetup get setup => widget.setup ?? goSetup;
  PhoneLive get live => widget.live ?? phoneLive;
  late final Handoff h = widget.handoff ?? Handoff(ask: m.client.ask, pcLive: () => m.live, pc: m, setup: setup);
  bool practice = false, _started = false;
  String? problem;

  @override
  void initState() {
    super.initState();
    h.addListener(_changed);
    setup.addListener(_changed);
  }

  @override
  void dispose() {
    h.removeListener(_changed);
    setup.removeListener(_changed);
    // closed while moving: the stream stays on the PC (never half moved)
    if (h.running) h.cancel();
    if (widget.handoff == null) h.dispose();
    super.dispose();
  }

  void _changed() {
    if (!mounted) return;
    setState(() {});
    if (h.step == HandoffStep.goLive && !_started) {
      _started = true;
      WidgetsBinding.instance.addPostFrameCallback((_) => _goLive());
    }
  }

  Future<void> _goLive() async {
    if (!mounted) return;
    setup.setMode('phone');
    final why = await goLiveOnPhone(context, setup: setup, live: live, model: m);
    h.started(why);
    if (why != null && mounted) setState(() => problem = why.isEmpty ? t('This phone didn\'t start.') : why);
  }

  Future<void> _hold() async {
    // the phone's camera or screen is allowed first: once the PC has ended, there's no time to ask
    final missing = await live.allow(setup.source);
    if (!mounted) return;
    if (missing != null) return setState(() => problem = missing);
    setState(() => problem = null);
    await h.start(practice: practice);
  }

  @override
  Widget build(BuildContext context) {
    final step = h.step;
    if (step == HandoffStep.ready || (step == HandoffStep.cancelled)) return _ready(context);
    final moving = h.running;
    return KitSheet(
      key: const Key('handoffMoving'),
      title: switch (step) {
        HandoffStep.practiceDone => t('Test Run Done'),
        HandoffStep.failed => t('Nothing Moved'),
        _ when problem != null => t('Nothing Moved'),
        _ => t('Moving To This Phone'),
      },
      closeLabel: moving ? t('Cancel') : t('Done'),
      onClose: moving ? h.cancel : null,
      bottom: moving
          ? BigButton(
              key: const Key('handoffCancel'),
              label: t('Stay Live On My PC'),
              icon: Icons.desktop_windows_rounded,
              onTap: () => h.cancel(),
            )
          : null,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: EvenWords(switch (step) {
            HandoffStep.asking => t('Asking your PC…'),
            HandoffStep.countdown =>
              h.practice
                  ? t('Be Right Back is on. Test run: your PC stays live.')
                  : t('Be Right Back is on. Your PC ends its stream in {0} s.', [h.left]),
            HandoffStep.waiting => t('Waiting for your PC to end its stream…'),
            HandoffStep.goLive => problem ?? t('Starting on this phone…'),
            HandoffStep.practiceDone => t('Your PC stayed live, and its bloom is back.'),
            _ => h.problem ?? problem ?? '',
          }),
        ),
      ],
    );
  }

  Widget _ready(BuildContext context) {
    final places = h.places;
    final twitch = places.any((p) => p.id == 'twitch');
    return KitSheet(
      key: const Key('handoffReady'),
      title: t('Move To This Phone?'),
      sub: places.isEmpty ? null : t('Viewers see Be Right Back, then a short break.'),
      bottom: places.isEmpty
          ? null
          : HoldButton(
              key: const Key('handoffHold'),
              label: t('Hold To Move'),
              icon: Icons.phone_android_rounded,
              job: Canopy.save,
              onHeld: m.link == Link.connected && m.live ? _hold : null,
            ),
      children: [
        if (places.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: EvenWords(t('No stream keys on this phone yet. Send them from your PC while you are home.')),
          )
        else
          ListCard(
            children: [
              for (final p in places)
                KitRow(
                  key: Key('handoffPlace-${p.id}'),
                  title: p.name,
                  trailing: Icon(Icons.check_rounded, color: Canopy.accent),
                ),
            ],
          ),
        if (problem != null)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: EvenWords(problem!, color: Canopy.bad),
          ),
        // trial builds only (the hand-off test, 2027-01-01): never in a store build
        if (trialBuild && places.isNotEmpty)
          ListCard(
            children: [
              SwitchRow(
                key: const Key('handoffPractice'),
                title: t('Test Run'),
                sub: t('Your PC stays live and nothing starts here'),
                value: practice,
                onChanged: (v) => setState(() => practice = v),
              ),
              if (twitch)
                SwitchRow(
                  key: const Key('handoffTwitchTest'),
                  title: t('Twitch Test Only'),
                  sub: t('Twitch takes the stream and shows it to nobody'),
                  value: setup.twitchTest,
                  onChanged: setup.setTwitchTest,
                ),
            ],
          ),
      ],
    );
  }
}

/// Centered words, lines of even length.
class EvenWords extends StatelessWidget {
  const EvenWords(this.text, {super.key, this.color});
  final String text;
  final Color? color;

  @override
  Widget build(BuildContext context) => Text(
    text,
    textAlign: TextAlign.center,
    textWidthBasis: TextWidthBasis.longestLine,
    style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w600, color: color ?? Canopy.bright, height: 1.35),
  );
}
